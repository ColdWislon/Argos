"""The case: for each requirement, the evidence that exists and the evidence that is missing. Computed, never typed."""
from .campaign import DETECTED
from .ledger import Ledger
from .req import Requirements, implemented
from .state import State
from .timing import Crossings, count, split

OPEN_BUG = ("claimed", "confirmed")


def times(n, what):
    return "%d %s%s" % (n, what, "" if n == 1 else "s")


class Case(object):
    def __init__(self, cfg):
        self.cfg, self.led, self.rq, self.st, self.cr = cfg, Ledger(cfg), Requirements(cfg), State(cfg), Crossings(cfg)
        from .spec_audit import audit
        self.audit = audit(self.rq)
        self.findings = {}
        for f in self.audit["findings"]:
            if not f["resolved"]:
                for ref in f["sources"]:
                    key = ref.get("req") or (ref["doc"], ref["unit"])
                    self.findings.setdefault(key, {})[f["id"]] = f
        self.code = implemented(cfg)
        self.faults = self.led.load("faults")
        self.trained = self.st.trained == "yes" and all(self.st.current_fault(f) for f in self.faults)
        self.bugs, self.questions = self.led.load("bugs"), self.led.load("questions")
        self.stale = set(r["id"] for r in self.rq.stale())
        self.table = self.cr.table(self.st.ev) if self.cr.events else {}
        self.min_checks = cfg.num("crossings", "min_hits", 3)
        self.min_configs = cfg.num("crossings", "min_configs", 3)

    def events_of(self, r):
        names = set(r.get("events", []))
        return names | set(self.cr.events[n]["of"] for n in list(names) if self.cr.events.get(n, {}).get("of"))

    def crossings_of(self, r):
        names = self.events_of(r)
        return dict((c, v) for c, v in self.table.items() if any(e in names for e in split(c)[:-1]))

    def judge(self, r):
        """The evidence for one requirement, and the list of what is missing."""
        i, ev, miss = r["id"], self.st.ev, []
        checks = ev.checks.get(i, {})
        n, bad = sum(c[0] for c in checks.values()), sum(c[1] for c in checks.values())
        cfgs = ev.req_cfg.get(i, {})
        has_cfg = len(set(g for x in ev.req_cfg.values() for g in x)) > 1
        cross = count(self.crossings_of(r)) if r.get("events") else None
        own = self.crossings_of(r) if r.get("events") else {}
        near = len([1 for c, k in ev.req_cell.get(i, {}).items() if k and own.get(c, "impossible") != "impossible"])
        caught = [f for f in self.faults if f["status"] == DETECTED and f.get("req") == i and self.st.current_fault(f)]
        viol = [f for f in self.faults if f.get("kind") == "violation" and f.get("req") == i and self.st.current_fault(f)]
        bugs = [b for b in self.bugs if b["req"] == i]
        qs = [q for q in self.questions if q["status"] == "open" and q.get("req") == i]
        affected = dict(self.findings.get(i, {}))
        for unit in r.get("units", []):
            affected.update(self.findings.get((r.get("doc"), unit), {}))
        for f in affected.values():
            miss.append("specification finding %s needs %s" % (f["id"], "a correction" if f["fix"] else "an answer"))
            if f["question"] and not f["answer"] and not any(q["id"] == f["question"] for q in qs):
                qs.append({"id": f["question"]})
        if i in self.stale:
            miss.append("clause %s changed since this requirement was written" % r["clause"])
        if r.get("recheck"):
            miss.append("the requirement changed and its check was not reviewed since")
        if i not in self.code:
            miss.append("no check in the environment names it")
        elif n < self.min_checks:
            miss.append("verified only %s on this version" % times(n, "time"))
        if cross and cross["missing"] + cross["thin"]:
            miss.append("%d of the %d crossings of its events missing, or seen too rarely" % (cross["missing"] + cross["thin"], cross["possible"]))
        if cross and cross["wrong"]:
            miss.append("%s declared impossible and seen all the same" % times(cross["wrong"], "crossing"))
        if has_cfg and i in self.code and n and len(cfgs) < self.min_configs:
            miss.append("verified in only %s" % times(len(cfgs), "configuration"))
        if not caught:
            miss.append("no violation of it has ever been detected: would a mistake be seen?")
        lost = [f for f in viol if f["status"] != DETECTED and not f.get("settled")]
        if lost:
            miss.append("%s of it went unnoticed" % times(len(lost), "deliberate violation"))
        if r.get("example") and not r.get("reading"):
            miss.append("no second reading yet")
        if r.get("reading") and not r["reading"]["agrees"] and any(q.get("id") == r["reading"].get("question") and
                                                                   q["status"] == "open" for q in self.questions):
            miss.append("the two readers disagree")
        for b in bugs:
            if b["status"] in OPEN_BUG:
                miss.append("%s is open" % b["id"])
        if qs:
            miss.append("%s waits for an answer" % ", ".join(q["id"] for q in qs))
        return {"id": i, "checks": checks, "n": n, "bad": bad, "configs": len(cfgs), "cross": cross, "near": near,
                "caught": len(caught), "violations": [len([f for f in viol if f["status"] == DETECTED]), len(viol)],
                "bugs": [b["id"] for b in bugs], "questions": [q["id"] for q in qs], "missing": miss,
                "state": "open" if bad or any(b["status"] in OPEN_BUG for b in bugs) else "verified" if not miss else "partial" if n else "none"}
