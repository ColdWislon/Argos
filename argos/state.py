"""What has been shown on the current version of the design and of the environment. Any change starts from zero."""
import hashlib
import json
import os
import shlex
import time

from . import links
from .cfg import Stop
from .ledger import Ledger, today
from .sim import Run, Sim, digest, read_evidence, run_name
from .spec import Spec
from .timing import Aims, Evidence


class State(object):
    def __init__(self, cfg, quiet=True):
        self.cfg, self.sim, self.led = cfg, Sim(cfg, quiet), Ledger(cfg)
        build = self.sim.prepare("plain")[1] if cfg.bench() else "no test bench yet"
        inputs = [build, cfg.get("sim", "run", ""), self.sim.need_evidence, digest(Spec(cfg).sources(), cfg.root)]
        if self.sim.bench_top:
            inputs.append(["test bench", self.sim.bench_top])
        if cfg.flag("crossings", "triples"):
            inputs.append("ARGOS_TRIPLES")
        if self.sim.monitor is not None:
            from .monitor import VERSION
            monitor = self.sim.monitor
            inputs.append(["monitor", VERSION, monitor["required"], digest(monitor["sources"], cfg.root)])
        self.stamp = hashlib.sha256(json.dumps(inputs).encode()).hexdigest()
        self.path = os.path.join(cfg.work, "evidence", self.stamp + ".json")
        self.runs, self.ev, self.trained, self.links = {}, Evidence(), None, {}
        self.next_regression = 1
        self._version = self._file_version()
        if self._version is not None:
            try:
                with open(self.path) as f:
                    d = json.load(f)
                self.runs, self.ev, self.trained = d["runs"], Evidence.load(d["ev"]), d.get("trained")
                self.next_regression = d.get("next_regression", 1)
                if any(r["status"] not in ("pass", "fail", "hang", "none") for r in self.runs.values()):
                    raise ValueError("unknown simulation verdict")
            except (ValueError, KeyError, TypeError, AttributeError) as error:
                raise Stop("invalid evidence in %s: %s. Restore this file or move it aside and run argos regress" % (self.path, error))
            self.links = d.get("links")
            if self.links is None:                               # written by an earlier Argos
                self.links = links.recover(cfg.work, self.runs, self.split)
                self.save()

    def _file_version(self):
        try:
            info = os.stat(self.path)
            return info.st_ino, info.st_mtime_ns, info.st_size
        except FileNotFoundError:
            return None

    def save(self):
        # A second agent may have finished while the farm ran. Never replace
        # newer evidence with an older snapshot, including between batches.
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path + ".lock", "a") as lock:
            if os.name == "posix":
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX)
            if self._file_version() != self._version:
                raise Stop("another process updated the simulation evidence. Check argos triage before retrying")
            tmp = self.path + ".tmp"
            with open(tmp, "w") as f:
                json.dump({"runs": self.runs, "ev": self.ev.dump(), "trained": self.trained, "links": self.links,
                           "next_regression": self.next_regression}, f)
            os.replace(tmp, self.path)
            self._version = self._file_version()

    @staticmethod
    def key(test, seed, extra):
        return "%s/%s%s" % (test, seed, " " + extra if extra else "")

    def add(self, test, seed, run, extra=""):
        key = self.key(test, seed, extra)
        # A later failure must block sign-off, even for a seed that passed once.
        # Repeated passes contribute coverage only once. Lost jobs prove nothing.
        previous = self.runs.get(key, {}).get("status")
        if previous in ("fail", "hang") or previous == "pass" and run.status not in ("fail", "hang"):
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
        return cls.run_command(test, seed, extra)

    @staticmethod
    def run_command(test, seed, extra=""):
        command = "argos run %s --seed %s" % (shlex.quote(test), seed)
        if extra:
            command += " --args=" + shlex.quote(extra)
        return command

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

    def current_fault(self, row):
        return row.get("stamp") == self.stamp and row["status"] != "noresult"

    def signatures(self):
        """Failures of this version: signature -> [first message, runs, known bug]."""
        bugs = dict((b["sig"], b["id"]) for b in self.led.load("bugs") if b["status"] in ("claimed", "confirmed"))
        out = {}
        for k, r in sorted(self.runs.items()):
            if r["status"] in ("fail", "hang"):
                out.setdefault(r["sig"], [r["msg"], [], bugs.get(r["sig"])])[1].append(k)
        return out

    def _batch(self, runs, label):
        base = os.path.join(self.cfg.work, label)
        jobs = [(os.path.join(base, run_name(*run)),) + run for run in runs]
        self.sim.build_or_stop("plain")
        # Persist the exact plan before dispatch. A stopped process leaves the
        # unfinished batches available to retry, including their original seeds.
        for directory, test, seed, extra in jobs:
            pending = Run(directory)
            pending.why = "awaiting a verdict from " + label
            key = self.key(test, seed, extra)
            if key not in self.runs:
                self.add(test, seed, pending, extra)
        self.save()
        started, got = time.time(), []
        counts = {"pass": 0, "fail": 0, "hang": 0, "none": 0}
        size = max(16, 4 * self.sim.farm.jobs)
        for i in range(0, len(jobs), size):
            batch = jobs[i:i + size]
            results = self.sim.run("plain", batch, label)
            if len(results) != len(batch):
                raise Stop("incomplete simulation batch: argos retry")
            for (_, test, seed, extra), result in zip(batch, results):
                self.add(test, seed, result, extra)
                counts[result.status] += 1
            got.extend(results)
            self.save()
        return got, counts, int(time.time() - started)

    def retry(self):
        """Replay only the unresolved runs of this version, preserving seeds and arguments."""
        runs = [self.split(key) for key, run in sorted(self.runs.items()) if run["status"] == "none"]
        if not runs:
            return
        _, counts, _ = self._batch(runs, "retry")
        return counts

    def regress(self, scale=1.0, only=None):
        """All the tests with new seeds, the runs that aim at rare crossings, and the test of every past bug."""
        tests, runs = self.cfg.tests(), []
        n = max(self.next_regression, len([h for h in self.led.load("history") if h.get("what") == "regression"]) + 1)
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
        if not runs:
            raise Stop("no tests selected for regression: check [tests] and --test")
        self.next_regression = n + 1
        got, c, seconds = self._batch(runs, "regress")
        self.led.add("history", {"what": "regression", "date": today(), "time": int(time.time()), "runs": len(got),
                                 "pass": c["pass"], "fail": c["fail"] + c["hang"], "none": c["none"],
                                 "signatures": len(set(r.sig for r in got if r.sig)), "cycles": sum(r.cycles for r in got),
                                 "seconds": seconds, "stamp": self.stamp[:10]})
        return got, runs, c
