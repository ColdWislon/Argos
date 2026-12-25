"""The page that shows how each requirement is verified. One HTML file, no network, every number computed."""
import json
import os
import re
import time

from . import links, result, sources
from .approve import GATES
from .campaign import DETECTED, Campaign
from .cards import CLOSE, describe, groups, words
from .faults import KINDS
from .hunt import ANGLES, Hunt
from .ledger import today
from .result import Result, moment, replay, seen, ticket

HERE = os.path.dirname(os.path.abspath(__file__))


def text_of_the_spec(rq):
    """Every piece of the specification, with the requirements that quote it, or the reason why there is none."""
    aside = dict((s["unit"], s["why"]) for s in rq.led.load("readings") if s.get("what") == "aside")
    used = {}
    for r in rq.all:
        for u in r.get("units", []):
            used.setdefault((r.get("doc"), u), []).append(r["id"])
    return [{"doc": doc, "clause": c["clause"], "title": c["title"], "units": [
        {"id": u["id"], "kind": u["kind"], "text": u["text"], "reqs": used.get((doc, u["id"]), []),
         "aside": aside.get("%s:%s" % (doc, u["id"]))} for u in c["units"]]}
        for doc, d in rq.spec.docs.items() for c in d["clauses"]]


def decisions(cfg, s):
    """The same cards as in the chat, and what was refused and not corrected yet."""
    out, have = [], dict((g, s.ap.items(g)) for g in GATES)
    for kind, shared, items in groups(cfg, True):
        if kind == "question":
            q = [x for x in s.questions if x["id"] == items[0]][0]
            out.append({"kind": kind, "about": q["clause"], "items": [{"id": q["id"], "lines": [q["text"]]}]})
        else:
            out.append({"kind": kind, "about": shared, "close": CLOSE[kind], "items": [
                {"id": k, "lines": [re.sub(r"^- ", "", l) for l in describe(cfg, kind, k, have[kind][k][0], s.ap.state(kind, k, have[kind][k][1]), len(items) == 1)]}
                for k in items]})
    back = [{"kind": g, "id": k, "why": why} for g in GATES for k, why in s.ap.rejected(g)]
    return out, back


def collect(cfg):
    s = Result(cfg)
    c = s.case
    cr, ev, led, st = c.cr, c.st.ev, c.led, c.st
    base = sorted(n for n, v in cr.events.items() if not v.get("of"))
    cells = sorted(c.table)
    at = dict((n, i) for i, n in enumerate(cells))
    why, reasons = cr.wanted() if cr.events else {}, []
    for n in cells:
        if why.get(n) and why[n] not in reasons:
            reasons.append(why[n])
    reqs = []
    for r, j in zip(c.rq.all, s.judged):
        q = r["quote"] if isinstance(r["quote"], list) else [r["quote"]]
        around = ev.req_cell.get(r["id"], {})
        reqs.append({
            "id": r["id"], "state": j["state"], "clause": r["clause"], "kind": r["kind"], "risk": r.get("risk", "medium"), "says": r["says"], "quote": q,
            "tag": r.get("tag"), "how": r.get("how"), "latency": r.get("latency"), "reading": r.get("reading"), "bugs": j["bugs"], "questions": j["questions"],
            "steps": s.steps(r, j), "stale": [m for m in j["missing"] if "changed" in m], "n": j["n"],
            "checks": sorted(((k, v[0]) for k, v in j["checks"].items()), key=lambda t: -t[1])[:8],
            "code": c.code.get(r["id"], [])[:12], "events": [e for e in r.get("events", []) if e in base],
            "seen": [y for k in sorted(around) if k in at for y in (at[k], around[k])]})
    states = {}
    for k, n in ev.state.items():
        cell, _, state = k.partition("@")
        if cell in at:
            states.setdefault(state, []).extend((at[cell], n))
    kinds = {}
    for f in c.faults:
        k = kinds.setdefault(f["kind"], {"detected": 0, "unnoticed": 0, "settled": 0})
        k["settled" if f.get("settled") else "detected" if f["status"] == DETECTED else "unnoticed"] += 1
    h = Hunt(cfg)
    board, hc = h.board(), s.hunts
    snap = {"what": "snapshot", "date": today(), "time": int(time.time()), "requirements": len(reqs),
            "verified": len([j for j in s.judged if j["state"] == "verified"]), "crossed": s.cross["done"], "possible": s.cross["possible"],
            "detected": s.faults["detected"], "counted": s.faults["counted"], "attacks": hc["once"], "attacks_all": hc["cells"],
            "bugs": len([b for b in c.bugs if b["status"] != "rejected"]), "closed": len([b for b in c.bugs if b["status"] == "fixed"]),
            "questions": len(s.questions)}
    past = led.load("history")
    old = [x for x in past if x.get("what") == "snapshot"]
    if not old or any(old[-1].get(n) != snap[n] for n in snap if n not in ("time", "date")):
        led.add("history", snap)
        old.append(snap)
    pool, skipped = Campaign(cfg, True).pool()
    cards, back = decisions(cfg, s)
    runs = []
    for k, r in sorted(st.runs.items()):
        test, seed, extra = st.split(k)
        runs.append([test, seed, r["status"], r.get("cycles", 0), extra, (r.get("msg") or r.get("why") or "") if r["status"] != "pass" else ""])
    bugs = [dict(b, moment=moment(b)[0], seen=seen(b), replay=replay(b), ticket=ticket(cfg, b, c.rq.all, cr.events),
                 clause=([r["clause"] for r in reqs if r["id"] == b["req"]] or [""])[0]) for b in c.bugs]
    return {
        "name": cfg.name, "date": time.strftime("%d %B %Y, %H:%M").lstrip("0"), "top": cfg.top,
        "versions": [["Specification", "%s, %s" % (d["source"], d["revision"])] for d in c.rq.spec.docs.values()] +
                    [["Design and test bench", st.stamp[:10]]] + [[x.name, sources.revision(x, cfg.root)] for x in sources.listed(cfg)],
        "title": s.title, "why": s.why, "holds": s.holds, "proof": s.proof, "left": s.left, "groups": result.GROUPS, "summary": s.markdown(),
        "tone": "good" if s.title.startswith("Ready") else "bad" if s.open or s.strange else "warn",
        "stepnames": result.STEPS, "spec": text_of_the_spec(c.rq), "reqs": reqs,
        "cards": cards, "back": back, "decided": s.decisions - s.decide, "decisions": s.decisions,
        "events": dict((n, v["says"]) for n, v in cr.events.items()), "base": base,
        "cells": {"names": cells, "count": [ev.cells.get(n, 0) for n in cells], "status": [c.table[n][0] for n in cells],
                  "why": [reasons.index(why[n]) if why.get(n) else -1 for n in cells]}, "reasons": reasons,
        "cross": s.cross, "need": [cr.need, cr.need_runs], "states": cr.states, "in_state": states, "moves": sorted(ev.moves.items()),
        "runs": runs, "counts": s.runs, "cycles": ev.cycles, "checks": sum(j["n"] for j in s.judged),
        "strange": [{"sig": k, "msg": v[0], "runs": len(v[1]), "bug": v[2], "replay": "python3 -m " + st.replay(v[1][0])} for k, v in st.signatures().items()],
        "regressions": [x for x in past if x.get("what") == "regression"][-30:],
        "kinds": kinds, "fault_text": KINDS, "faults": s.faults, "pool": len(pool), "trained": st.trained == "yes",
        "silent": ([x.get("silent") for x in past if x.get("what") == "training"] or [None])[-1],
        "unread": [[os.path.relpath(f, cfg.root), l] for f, l, _ in skipped],
        "settled": [dict((x, f.get(x)) for x in ("key", "file", "line", "kind", "old", "new", "settled", "reason", "settled_by"))
                    for f in c.faults if f.get("settled")],
        "weak": [dict((x, f.get(x)) for x in ("key", "file", "line", "kind", "old", "new", "status", "req", "was"))
                 for f in c.faults if f["status"] != DETECTED and not f.get("settled")],
        "links": links.collect(cfg, c, base), "exams": [dict(e, current=e.get("stamp") == st.stamp) for e in s.exams],
        "bugs": bugs, "questions": c.questions,
        "hunts": {"units": [{"id": u["id"], "where": "%s, lines %d to %d" % (u["file"], u["from"], u["to"]) if u["to"] else u["file"],
                             "angles": dict((a, [x["result"] for x in board.get((u["id"], a), [])]) for a in u["angles"])}
                            for u in h.units()], "angles": ANGLES, "cover": hc, "list": led.load("hunts")},
        "history": old[-60:], "valid": cfg.p.items("valid") if cfg.p.has_section("valid") else [],
        "masked": [b["id"] for b in c.bugs if b.get("masked") and b["status"] in ("claimed", "confirmed")],
        "impossible": [dict(x, words=words(x["cells"]) if re.search(r"[=>]", str(x.get("cells", ""))) else None) for x in led.events()["impossible"]],
    }, s


def write(cfg):
    d, s = collect(cfg)
    page = open(os.path.join(HERE, "report.html"), encoding="utf-8").read()
    data = json.dumps(d, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/").replace("\u2028", " ").replace("\u2029", " ")
    page = page.replace("/*DATA*/null", data).replace("{{TITLE}}", re.sub(r"[<>&]", "", d["name"]) + ", how it was verified")
    out = os.path.join(cfg.work, "report", "index.html")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        f.write(page)
    result.write(cfg, os.path.dirname(out), s)
    return out, s
