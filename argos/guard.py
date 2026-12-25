"""What must not have changed, and the ways in which a check gets weaker without anyone noticing."""
import json
import os
import re

from .farm import sh
from .ledger import Ledger
from .req import Requirements, implemented
from .svread import Reader

WEAK = (
    (r"\buvm_report_catcher\b", "a report catcher can hide errors"),
    (r"\bset_report_(?:severity|id)\w*override\b|\bset_report_severity_id_action\b|\bset_report_id_action\b", "a severity is overridden"),
    (r"\$assert(?:off|kill|control)\b", "assertions are switched off"),
    (r"\bset_report_max_quit_count\b", "the number of errors is limited"),
    (r"\bforce\b\s+\w|\buvm_hdl_(?:deposit|force)\b", "the environment forces a signal of the design"),
)


def modified(p):
    """Does this file differ from the repository it comes from, Git or SVN?"""
    d = os.path.dirname(os.path.realpath(p))
    while d != os.path.dirname(d) and not os.path.exists(os.path.join(d, ".git")) and not os.path.isdir(os.path.join(d, ".svn")):
        d = os.path.dirname(d)
    if os.path.isdir(os.path.join(d, ".svn")):
        code, out = sh(["svn", "status", "--non-interactive", p], 30)
        return code == 0 and out[:1] in ("M", "C", "R", "D", "!", "~")
    code, out = sh(["git", "-C", os.path.dirname(p), "status", "--porcelain", "--", p], 30)
    return code == 0 and bool(out.strip()) and not out.startswith("??")


def guard(cfg):
    bad = []
    # the design and the specification belong to others
    for what, paths in (("the design", cfg.rtl_files()), ("the specification", cfg.spec_files())):
        for p in paths:
            if modified(p):
                bad.append("%s was modified: %s" % (what, os.path.relpath(p, cfg.root)))
    led = Ledger(cfg)
    for n in ("requirements", "questions", "faults", "bugs", "hunts", "exams"):
        led.load(n)                                              # stops if a file is damaged
    allowed = cfg.words("wall", "allowed", "")
    rtl = set(os.path.realpath(f) for f in cfg.rtl_files())
    internal = _internal_names(cfg)
    checks = [os.path.realpath(cfg.dir(p)) for p in cfg.words("wall", "checks", "")]
    for f in environment(cfg):
        if os.path.realpath(f) in rtl:
            continue
        rel = os.path.relpath(f, cfg.root)
        text = re.sub(r"//[^\n]*|/\*.*?\*/", lambda m: "\n" * m.group().count("\n"), open(f, errors="replace").read(), flags=re.S)
        for n, l in enumerate(text.splitlines(), 1):
            for pat, why in WEAK:
                if re.search(pat, l) and rel not in allowed:
                    bad.append("%s:%d %s: %s" % (rel, n, why, l.strip()[:80]))
            m = re.search(r"\b(?:%s)\b(?:\.\w+)+" % "|".join(internal["instances"]), l) if internal["instances"] else None
            if m and rel not in allowed:
                bad.append("%s:%d looks inside the design (%s): checks use the pins only" % (rel, n, m.group()))
        if os.path.realpath(f) in checks:                        # names that only somebody who read the RTL can know
            words = set(re.findall(r"\b[a-z]\w*_\w+\b", text))
            leak = sorted(words & internal["names"])
            if leak:
                bad.append("%s uses names that exist only inside the RTL: %s. Was it written from the specification?" % (
                    rel, ", ".join(leak[:8])))
    # a requirement whose check disappeared
    code = implemented(cfg)
    before = os.path.join(cfg.work, "guard.json")
    old = json.load(open(before)) if os.path.exists(before) else {}
    for r in Requirements(cfg).all:
        if old.get(r["id"]) and r["id"] not in code:
            bad.append("%s was checked and is not any more" % r["id"])
    if not bad:
        os.makedirs(cfg.work, exist_ok=True)
        with open(before, "w") as f:
            json.dump(dict((k, len(v)) for k, v in code.items()), f)
    return bad


def environment(cfg):
    out, rtl = [], set(os.path.realpath(f) for f in cfg.rtl_files())
    here = os.path.dirname(os.path.abspath(__file__))
    for k, v in cfg.bench():
        if k == "file" and os.path.realpath(v) not in rtl and not os.path.realpath(v).startswith(here):
            out.append(v)
        if k == "opt" and v.startswith("+incdir+"):
            for d in v[8:].split("+"):
                if d and os.path.isdir(d) and os.path.realpath(d).startswith(os.path.realpath(cfg.root)):
                    out += [os.path.join(d, f) for f in sorted(os.listdir(d)) if f.endswith((".svh", ".vh"))]
    return [f for f in out if os.path.realpath(f).startswith(os.path.realpath(cfg.root))]


def _internal_names(cfg):
    """Signals and instances that appear neither at the pins nor in the specification."""
    names, pins, inst = set(), set(), set()
    for f in cfg.rtl_files():
        for m in Reader(open(f, errors="replace").read(), cfg.words("project", "defines")).modules:
            names |= set(n for n, v in m.names.items() if v.get("kind") in ("var", "port"))
            inst |= set(i for _, i in m.insts)
            if m.name == cfg.top:
                pins |= set(p["name"] for p in m.ports)
    from .spec import Spec
    text = " ".join(u["text"] for _, _, u in Spec(cfg).units())
    known = set(re.findall(r"\b\w+\b", text))
    return {"names": set(n for n in names if "_" in n and n not in pins and n not in known and n.lower() not in
                         set(k.lower() for k in known)), "instances": sorted(inst)}
