"""What is linked to what: feature, requirement, test, checker, coverage, injected mistake.

The evidence adds all the runs up. Here the same figures are kept for each test, so that the page can be followed in any
direction: from a requirement to its tests, from a test to the mistakes that it noticed."""
import os
import re

from .sim import pin_signature, read_evidence, run_name
from .timing import split


def note(links, test, ev):
    """Adds one run that passed. links: test -> {"runs", "checks": {"REQ|CHK": [times, runs]}, "pairs", "values"}"""
    x = links.setdefault(test, {"runs": 0, "checks": {}, "pairs": {}, "values": {}})
    x["runs"] += 1
    for r, c, n, _ in ev["C"]:
        k = x["checks"].setdefault("%s|%s" % (r, c), [0, 0])
        k[0] += int(n)
        k[1] += 1
    for c, n in ev["X"]:
        k = pair(c)
        x["pairs"][k] = x["pairs"].get(k, 0) + int(n)
    for _, g, n in ev["G"]:
        for v in g.split(","):
            if "=" in v:
                x["values"][v] = x["values"].get(v, 0) + int(n)


def pair(cell):
    """The events of a crossing, whatever their order and distance."""
    return "&".join(sorted(split(cell)[:-1]))


def recover(work, runs, parts):
    """The links of the runs made before Argos kept them, read again in the directories that are still there.
    The pins say whether a directory still holds the same run."""
    links = {}
    for key, r in sorted(runs.items()):
        test, seed, extra = parts(key)
        if r["status"] != "pass":
            continue
        name = run_name(test, seed, extra)
        plain = run_name(test, seed, "")
        for folder, filename in (("retry", name), ("regress", name), ("regress", plain + ".x"),
                                 ("cross", plain), ("runs", plain)):
            d = os.path.join(work, folder, filename)
            try:
                log = open(os.path.join(d, "run.log"), errors="replace").read()
            except OSError:
                continue
            ev = read_evidence(os.path.join(d, "evidence.txt"))
            if ev and r.get("pins") and pin_signature(log) == r["pins"]:
                note(links, test, ev)
                break
    return links


DECLARED = re.compile(r'`argos_check\s*\([^,]+,\s*"(\w+)"|`argos_observe\s*\([^,]+,[^,]+,\s*"(\w+)"|`argos_property\s*\([^,]+,\s*(\w+)')


def where(cfg, names):
    """checker -> the lines of the test bench that name it. The checkers that never ran are there too."""
    from .guard import environment
    lines, names = [], set(names)
    for f in environment(cfg):
        try:
            text = open(f, errors="replace").read()
        except OSError:
            continue
        for n, l in enumerate(text.splitlines(), 1):
            if not l.strip().startswith("//"):
                lines.append((os.path.relpath(f, cfg.root), n, l.strip()[:200]))
                names |= set(x for m in DECLARED.findall(l) for x in m if x)
    out = dict((c, []) for c in names)
    for f, n, l in lines:
        for c in set(re.findall(r"\w+", l)) & names:
            if len(out[c]) < 6:
                out[c].append([f, n, l])
    return out


def flat(counts, at):
    """{name: n} -> [index, n, index, n ..], which is short in the page."""
    return [y for k, n in sorted(counts.items()) if k in at and n for y in (at[k], n)]


def collect(cfg, case, base):
    """The tables of the page. Everything refers to a test, a pair or a value by its place in the list."""
    from .campaign import DETECTED, caught_requirement
    st, ev, links = case.st, case.st.ev, case.st.links
    tests = sorted(set(st.split(k)[0] for k in st.runs) | set(cfg.tests()))
    pairs, values = {}, set(v for x in ev.req_cfg.values() for g in x for v in g.split(",") if "=" in v)
    for c, v in case.table.items():
        if all(n in base for n in split(c)[:-1]) and v != "impossible":
            p = pairs.setdefault(pair(c), [0, 0, 0])             # possible, seen often enough, never seen
            p[0] += 1
            p[1] += v in ("done", "wrong")
            p[2] += v == "missing"
    pn, vn = sorted(pairs), sorted(values)
    pat, vat = dict((k, i) for i, k in enumerate(pn)), dict((k, i) for i, k in enumerate(vn))
    checks = {}
    for t, x in links.items():
        for k, (n, runs) in x["checks"].items():
            checks.setdefault(k, []).extend((tests.index(t), n, runs))
    if not links:                                                # old evidence: the checks are known, not their tests
        for r, x in ev.checks.items():
            for c, (n, _) in x.items():
                checks["%s|%s" % (r, c)] = [-1, n, 0]
    around, under = {}, {}
    for r, x in ev.req_cell.items():
        k = around.setdefault(r, {})
        for c, n in x.items():
            k[pair(c)] = k.get(pair(c), 0) + n
    for r, x in ev.req_cfg.items():
        k = under.setdefault(r, {})
        for g, n in x.items():
            for v in g.split(","):
                k[v] = k.get(v, 0) + n
    names = set(k.split("|")[1] for k in checks) | set(f["by"] for f in case.faults if f.get("by"))
    kept = sum(x["runs"] for x in links.values())
    return {
        "tests": tests, "checks": [k.split("|") + [v] for k, v in sorted(checks.items())], "where": where(cfg, names),
        "pairs": [k.split("&") + pairs[k] for k in pn], "values": vn,
        "test_pairs": dict((t, flat(x["pairs"], pat)) for t, x in links.items()),
        "test_values": dict((t, flat(x["values"], vat)) for t, x in links.items()),
        "req_pairs": dict((r, flat(x, pat)) for r, x in around.items()),
        "req_values": dict((r, flat(x, vat)) for r, x in under.items()),
        "kept": [kept, len([1 for r in st.runs.values() if r["status"] == "pass"])],
        "faults": [[f["key"], f["file"], f["line"], f["kind"], f.get("old", ""), f.get("new", ""),
                    "noresult" if f["status"] == "noresult" else "harmless" if f.get("settled") else "noticed" if f["status"] == DETECTED else f["status"],
                    caught_requirement(f) if f["status"] == DETECTED else f.get("req"),
                    f.get("by"), f.get("test"), f.get("seed"), f.get("extra") or "", f.get("msg") or ""]
                   for f in sorted(case.faults, key=lambda f: (f["file"], f["line"], f["key"]))]}
