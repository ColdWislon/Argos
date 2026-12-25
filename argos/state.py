"""What has been shown on the current version of the design and of the environment. Any change starts from zero."""
import json
import os
import time

from . import links
from .cfg import Stop
from .ledger import Ledger, today
from .sim import Sim, read_evidence
from .timing import Aims, Evidence


class State(object):
    def __init__(self, cfg, quiet=True):
        self.cfg, self.sim, self.led = cfg, Sim(cfg, quiet), Ledger(cfg)
        self.stamp = self.sim.prepare("plain")[1] if cfg.bench() else "no test bench yet"
        self.path = os.path.join(cfg.work, "evidence", self.stamp + ".json")
        self.runs, self.ev, self.trained, self.links = {}, Evidence(), None, {}
        if os.path.exists(self.path):
            d = json.load(open(self.path))
            self.runs, self.ev, self.trained = d["runs"], Evidence.load(d["ev"]), d.get("trained")
            self.links = d.get("links")
            if self.links is None:                               # written by an earlier Argos
                self.links = links.recover(cfg.work, self.runs, self.split)
                self.save()

    def save(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w") as f:
            json.dump({"runs": self.runs, "ev": self.ev.dump(), "trained": self.trained, "links": self.links}, f)
        os.replace(tmp, self.path)

    def add(self, test, seed, run, extra=""):
        key = "%s/%s%s" % (test, seed, " " + extra if extra else "")
        if key in self.runs:
            return
        self.runs[key] = dict(run.short(), cycles=run.cycles, pins=run.pins)
        if run.status == "pass":                                 # a failing run proves nothing about the rest
            ev = read_evidence(os.path.join(run.dir, "evidence.txt"))
            if self.ev.add(ev):
                links.note(self.links, test, ev)

    @staticmethod
    def split(key):
        """'test/seed extra arguments' -> (test, seed, extra)"""
        t, _, x = key.partition(" ")
        test, _, seed = t.rpartition("/")
        return test, seed, x

    @classmethod
    def replay(cls, key):
        test, seed, extra = cls.split(key)
        return "argos run %s --seed %s%s" % (test, seed, ' --args "%s"' % extra if extra else "")

    def pool(self):
        """The runs that passed on this version: [(test, seed, extra, pins)], one of each test in turn, then the longer
        runs that aim at rare crossings. The faults are measured with them, so the result speaks of the regression that
        has just passed, and of nothing else."""
        by, out = {}, []
        for k, r in sorted(self.runs.items()):
            if r["status"] == "pass" and r.get("pins"):
                t, s, x = self.split(k)
                by.setdefault((t, x), []).append((t, int(s), x, r["pins"]))
        if not by and not self.runs:                             # a new version: the regression comes first
            self.sim.farm.note("no run on this version yet: the regression comes first")
            got, _, c = self.regress()
            if c["pass"] < len(got):
                raise Stop("%d of %d run(s) do not pass on this version: argos triage" % (len(got) - c["pass"], len(got)))
            return self.pool()
        if not by:
            raise Stop("no run has passed on this version: argos triage")
        for aimed in (False, True):
            part = [k for k in sorted(by) if bool(k[1]) == aimed]
            while any(by[k] for k in part):
                out += [by[k].pop(0) for k in part if by[k]]
        return out

    def count(self):
        c = {"pass": 0, "fail": 0, "hang": 0, "none": 0}
        for r in self.runs.values():
            c[r["status"]] += 1
        return c

    def signatures(self):
        """Failures of this version: signature -> [first message, runs, known bug]."""
        bugs = dict((b["sig"], b["id"]) for b in self.led.load("bugs") if b["status"] in ("claimed", "confirmed"))
        out = {}
        for k, r in sorted(self.runs.items()):
            if r["status"] in ("fail", "hang"):
                out.setdefault(r["sig"], [r["msg"], [], bugs.get(r["sig"])])[1].append(k)
        return out

    def regress(self, scale=1.0, only=None):
        """All the tests with new seeds, the runs that aim at rare crossings, and the test of every past bug."""
        tests, runs = self.cfg.tests(), []
        n = len([h for h in self.led.load("history") if h.get("what") == "regression"]) + 1
        for t in sorted(tests):
            if only and t not in only:
                continue
            for i in range(max(1, int(round(tests[t] * scale)))):
                runs.append((t, 1000 * n + i, ""))
        runs += [r for r in Aims(self.cfg).runs(n) if not only or r[0] in only]
        for b in self.led.load("bugs"):
            if b["status"] == "fixed" or b.get("masked"):
                runs.append((b["test"], b["seed"], b.get("extra", "")))
        runs = sorted(set(runs))
        self.sim.build_or_stop("plain")
        base = os.path.join(self.cfg.work, "regress")
        t0 = time.time()
        got = self.sim.run("plain", [(os.path.join(base, "%s.%s%s" % (t, s, ".x" if x else "")), t, s, x) for t, s, x in runs],
                           "regression")
        for (t, s, x), r in zip(runs, got):
            self.add(t, s, r, x)
        self.save()
        c = {"pass": 0, "fail": 0, "hang": 0, "none": 0}
        for r in got:
            c[r.status] += 1
        self.led.add("history", {"what": "regression", "date": today(), "time": int(time.time()), "runs": len(got),
                                 "pass": c["pass"], "fail": c["fail"] + c["hang"], "none": c["none"],
                                 "signatures": len(set(r.sig for r in got if r.sig)), "cycles": sum(r.cycles for r in got),
                                 "seconds": int(time.time() - t0), "stamp": self.stamp[:10]})
        return got, runs, c
