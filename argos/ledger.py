"""The memory of the project: small JSON files under argos_data/, kept in Git.

Agents never edit them. They call argos, which checks what they say before writing it."""
import json
import math
import os
import re
import time

from .cfg import Stop

FILES = ("requirements", "questions", "answers", "faults", "exams", "hunts", "bugs", "crossings", "history", "readings", "aims", "approvals", "dropped")


def today():
    return time.strftime("%Y-%m-%d")


def upgrade_fault(row):
    """Older campaigns credited simulator exits and timeouts as detections."""
    if row.get("status") != "detected" or (row.get("msg") or "").startswith("["):
        return
    by = row.get("by") or ""
    if row.get("proof") in ("UVM_ERROR", "UVM_FATAL") or (by == "HANG" and row.get("proof") == "repeated timeout"):
        return
    if re.fullmatch(r"HANG|EXIT_-?\d+|Segmentation fault|Killed|Aborted|[EF],\w+|ERROR|UVM_(ERROR|FATAL)", by):
        row.update(status="noresult", why=by)


class Ledger(object):
    def __init__(self, cfg):
        self.dir = cfg.ledger
        os.makedirs(self.dir, exist_ok=True)

    def path(self, name):
        return os.path.join(self.dir, name + ".jsonl")

    def load(self, name):
        out = []
        if os.path.exists(self.path(name)):
            with open(self.path(name)) as f:
                for n, l in enumerate(f, 1):
                    if l.strip():
                        try:
                            row = json.loads(l)
                            if name == "faults":
                                upgrade_fault(row)
                            out.append(row)
                        except ValueError:
                            raise Stop("%s line %d is not valid JSON (a merge conflict?)" % (self.path(name), n))
        return out

    def save(self, name, rows):
        tmp = self.path(name) + ".tmp"
        with open(tmp, "w") as f:
            for r in rows:
                f.write(json.dumps(r, sort_keys=True, ensure_ascii=False) + "\n")
        os.replace(tmp, self.path(name))

    def add(self, name, row):
        with open(self.path(name), "a") as f:
            f.write(json.dumps(row, sort_keys=True, ensure_ascii=False) + "\n")
        return row

    def completed_exams(self):
        """Older ledgers can contain exams for which no fault produced a verdict."""
        return [exam for exam in self.load("exams") if exam.get("n", 0) > 0]

    def next_id(self, name, prefix):
        n = 0
        for r in self.load(name):
            i = str(r.get("id", ""))
            if i.startswith(prefix + "-") and i[len(prefix) + 1:].isdigit():
                n = max(n, int(i[len(prefix) + 1:]))
        return "%s-%03d" % (prefix, n + 1)

    def find(self, name, ident):
        for r in self.load(name):
            if r.get("id") == ident or r.get("key") == ident:
                return r
        raise Stop("%s not found in %s" % (ident, self.path(name)))

    def update(self, name, ident, **kw):
        rows = self.load(name)
        for r in rows:
            if r.get("id") == ident or r.get("key") == ident:
                r.update(kw)
                self.save(name, rows)
                return r
        raise Stop("%s not found in %s" % (ident, self.path(name)))

    # the events and states crossed in time
    def events(self):
        p = os.path.join(self.dir, "events.json")
        if not os.path.exists(p):
            return {"events": {}, "states": {}, "impossible": []}
        try:
            e = json.load(open(p))
        except ValueError as x:
            raise Stop("%s: %s" % (p, x))
        for k, v in (("events", {}), ("states", {}), ("impossible", [])):
            e.setdefault(k, v)
        return e

    def save_events(self, e):
        with open(os.path.join(self.dir, "events.json"), "w") as f:
            json.dump(e, f, indent=1, sort_keys=True, ensure_ascii=False)
            f.write("\n")


def lower_bound(hits, n, level=0.95):
    """One-sided lower confidence bound of a rate (Clopper-Pearson), without scipy."""
    if not n or not hits:
        return 0.0

    def at_least(p):                         # P(X >= hits) for X ~ Bin(n, p)
        if p <= 0:
            return 0.0
        if p >= 1:
            return 1.0
        s = 0.0
        for k in range(hits, n + 1):
            s += math.exp(math.lgamma(n + 1) - math.lgamma(k + 1) - math.lgamma(n - k + 1) +
                          k * math.log(p) + (n - k) * math.log(1 - p))
        return s
    lo, hi = 0.0, hits / float(n)
    for _ in range(60):
        mid = (lo + hi) / 2
        if at_least(mid) < 1 - level:
            lo = mid
        else:
            hi = mid
    return lo
