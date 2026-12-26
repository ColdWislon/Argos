"""Measures what the environment can detect, by injecting faults.

training   a sample of faults the agents may look at, to find the blind spots and close them
exam       a fresh sample nobody has seen, drawn at the time of the exam: the number to show to others"""
import os
import random
import re
import shutil
import time

from .cfg import Stop
from .faults import TEMPORAL, WEIGHT, Maker, edges
from .ledger import Ledger, lower_bound, today
from .sim import FIRST_ERROR, Sim, digest, run_name
from .svread import Reader

DETECTED, VISIBLE, ABSORBED, UNEXERCISED = "detected", "visible", "absorbed", "unexercised"
SETTLED = ("equivalent", "tolerated")        # dispositions that need a reason


def caught_requirement(row):
    """For a sealed violation, req names the target, caught_req names the actual check."""
    return row.get("caught_req") if row.get("sealed") or row.get("kind") == "violation" else row.get("req")


def mutation_runs(sim, name, jobs, label, typical, limit):
    """Replay only timeouts, once with the same build, arguments, seed and deadline."""
    def run(batch):
        got = sim.run(name, batch, label, keep=False, typical_s=typical, limit=limit)
        if len(got) != len(batch):
            raise Stop("incomplete %s batch: check the simulator logs" % label)
        return got

    got = run(jobs)
    retry = [i for i, x in enumerate(got) if x.timeout]
    if retry:
        batch = [(jobs[i][0] + ".retry",) + jobs[i][1:] for i in retry]
        for i, replay in zip(retry, run(batch)):
            if replay.timeout:
                replay.repeated_timeout = True
                replay.msg = "simulation timed out twice at %d s" % limit
            elif replay.status == "pass":
                got[i].why = "timeout did not reproduce"
                continue
            got[i] = replay
    return got


def record_fault(result, key, reference, run, req_field="req"):
    """Keep the first proven detection. A lost comparison leaves a miss uncertain."""
    previous = result.get(key, {}).get("status")
    if previous == DETECTED:
        return
    test, seed, extra, pins = reference
    row = {"test": test, "seed": seed, "extra": extra}
    verdict = run.fault_verdict(reference_passed=bool(pins))
    if verdict == DETECTED:
        match = re.match(r"\[(REQ-[\w.\-/]+)\]", run.msg or "")
        row.update(status=DETECTED, by=run.id, msg=(run.msg or "")[:160])
        row[req_field] = match.group(1) if match else None
        if run.repeated_timeout:
            row["proof"] = "repeated timeout"
        elif run.uvm_failure and not run.check_failed:
            row["proof"] = run.uvm_failure
    elif previous == "noresult":
        return
    elif verdict == "noresult":
        row.update(status="noresult", why=run.why or run.id or "missing pin data")
    elif previous == VISIBLE:
        return
    else:
        row["status"] = VISIBLE if run.pins != pins else ABSORBED
    result[key] = row
    return verdict == DETECTED


class Campaign(object):
    def __init__(self, cfg, quiet=False):
        self.cfg, self.sim, self.led, self.silent = cfg, Sim(cfg, quiet), Ledger(cfg), None
        self.seeds = cfg.num("faults", "seeds", 3)
        self.tries = cfg.num("faults", "tries", 12)

    # -- the pool
    def pool(self):
        """All the faults that can be made in the current RTL, and what could not be read."""
        self.makers, faults, skipped, defines = {}, [], [], self.cfg.words("project", "defines")
        texts = dict((orig, open(path, errors="replace").read()) for orig, path in self.sim.rtl().items())
        sharp = edges([Reader(t, defines) for t in texts.values()])
        for orig, text in texts.items():
            m = Maker(orig, text, defines, sharp)
            self.makers[orig] = m
            faults += m.faults()
            skipped += [(orig, l, w) for l, w in m.r.skipped]
        return faults, skipped

    @staticmethod
    def draw(faults, n, seed):
        """A weighted draw without replacement: the kinds that look like real bugs come more often."""
        rnd = random.Random(seed)
        keyed = [(rnd.random() ** (1.0 / WEIGHT.get(f.kind, 1)), f.key, f) for f in faults]
        return [f for _, _, f in sorted(keyed, key=lambda k: (-k[0], k[1]))[:n]]

    # -- builds
    def _write(self, name, chosen, screen):
        d = os.path.join(self.cfg.work, "injected", name)
        if os.path.isdir(d):
            shutil.rmtree(d)
        os.makedirs(d)
        out = {}
        for orig, m in self.makers.items():
            mine = [f for f in chosen if f.file == orig]
            out[orig] = os.path.join(d, "%s.%s" % (digest([orig])[:4], os.path.basename(orig)))
            with open(out[orig], "w") as f:
                f.write(m.render(mine, screen))
        return out

    def build(self, chosen, tag):
        """Builds the screening and the live copy. Faults that do not compile are dropped, and counted."""
        dropped = []
        for f, n in zip(chosen, range(1, len(chosen) + 1)):
            f.num = n
        for attempt in range(8):
            names = [("%sscreen" % tag, self._write(tag + "screen", chosen, True)),
                     ("%slive" % tag, self._write(tag + "live", chosen, False))]
            errs = self.sim.build(names)
            bad = set()
            for name, files in names:
                if errs[name] is None:
                    continue
                back = dict((os.path.basename(p), o) for o, p in files.items())
                for l in errs[name].splitlines():
                    if not re.search(r"\*[EF],|^%Error|error", l):
                        continue
                    for m in re.finditer(r"([\w.\-]+\.s?vh?)[,:](\d+)", l):
                        if m.group(1) in back:
                            bad |= set(id(f) for f in chosen if f.file == back[m.group(1)] and
                                       abs(f.line - int(m.group(2))) <= (0 if attempt < 4 else 2))
            if not any(errs[n] for n, _ in names):
                return chosen, dropped
            if not bad:
                k = 0 if errs[names[0][0]] else 1
                self.sim.build_or_stop(*names[k])
            dropped += [f for f in chosen if id(f) in bad]
            chosen = [f for f in chosen if id(f) not in bad]
            self.sim.farm.note("%d fault(s) do not compile, dropped" % len(bad))
        raise Stop("the copy with faults still does not compile, see %s/build" % self.cfg.work)

    # -- the measure
    def screening(self, tag, runs):
        """Runs the copy with every fault switched off. It says which faults matter in which run (number -> runs), and
        its pins must be those of the design: otherwise the copy is not faithful."""
        t0 = time.time()
        got = self.sim.run(tag + "screen", [(os.path.join(self.base, "screen", self.name(r)), r[0], r[1], r[2]) for r in runs],
                           "screening")
        if len(got) != len(runs):
            raise Stop("incomplete screening batch: check the simulator logs")
        self.typical = max(0.2, (time.time() - t0) * min(self.sim.farm.jobs, len(runs)) / len(runs))
        seen = {}
        for r, x in zip(runs, got):
            if x.status == "none":
                raise Stop("screening %s seed %s gave no verdict: %s" % (r[0], r[1], x.why))
            if x.status != "pass" or r[3] != x.pins:
                raise Stop("%s seed %d: the copy does not behave like the design with every fault off. "
                           "This is a defect of the tool, please report it." % r[:2])
            for n in x.seen:
                seen.setdefault(n, []).append(r)
        return seen

    def silence(self, tag, runs):
        """With every fault off, does each pin change as often as in the design?  The changes that last no time count too:
        they are what a different number of delta cycles would show. Returns [(pin, in the design, in the copy)]."""
        first = {}
        for r in runs:
            first.setdefault(r[0], r)
        runs, seen = sorted(first.values()), []
        for build in ("plain", tag + "live", tag + "screen"):
            seen.append([x.moves for x in self.sim.run(build, [(os.path.join(self.base, "silence", build, self.name(r)), r[0], r[1],
                         (r[2] + " +ARGOS_MOVES").strip()) for r in runs], "silence", keep=False)])
        names, out = [p["name"] for p in self.sim.top_ports()], {}
        for copy in seen[1:]:
            for a, b in zip(seen[0], copy):
                for i in a:
                    if b and a[i] != b.get(i) and abs(a[i] - b.get(i, 0)) > abs(out.get(names[i], (0, 0))[1] - out.get(names[i], (0, 0))[0]):
                        out[names[i]] = (a[i], b.get(i, 0))
        self.silent = sorted((p, a, b) for p, (a, b) in out.items()) if all(seen[0]) else None
        return self.silent

    @staticmethod
    def name(r):
        return run_name(*r[:3])

    def measure(self, chosen, tag):
        """Would the regression that has just passed have noticed each of these faults?  First with a few runs of each
        test, then, for what is left, with all the others."""
        from .state import State
        pool = State(self.cfg, self.sim.farm.quiet).pool()
        chosen, dropped = self.build(chosen, tag)
        self.base = os.path.join(self.cfg.work, "campaign", tag or "train")
        if os.path.isdir(self.base):
            shutil.rmtree(self.base)
        plain = [r for r in pool if not r[2]]
        few = min(len(pool), self.seeds * len(set(r[0] for r in plain)), len(plain) or len(pool))
        self.sim.build_or_stop("plain")
        if self.silence(tag, pool):
            self.sim.farm.note("with every fault off, the copy changes more often than the design, for no time: %s" %
                               ", ".join("%s %d instead of %d" % (p, b, a) for p, a, b in self.silent[:6]))
        result, kills, used, total = {}, {}, {}, 0
        for look, runs in enumerate((pool[:few], pool[few:max(few, self.cfg.num("faults", "runs", 200))])):
            left = set(f.num for f in chosen if result.get(f.num, {}).get("status") != DETECTED)
            if not left:
                break
            if not runs:
                continue
            total += len(runs)
            seen = dict((n, l) for n, l in self.screening(tag, runs).items() if n in left)
            for f in chosen:
                if f.num in seen:
                    random.Random(f.key).shuffle(seen[f.num])
                    used[f.num] = used.get(f.num, 0) + len(seen[f.num])
            self.waves(tag, seen, (1, 3, self.tries) if look == 0 else (3, self.tries), result, kills)
        rows = []
        for f in sorted(chosen, key=lambda f: f.num):
            row = f.public()
            row["file"] = os.path.relpath(f.file, self.cfg.root)
            row.update(result.get(f.num) or {"status": "noresult" if f.num in used else UNEXERCISED})
            row["runs"] = used.get(f.num, 0)
            row["date"] = today()
            del row["num"]
            rows.append(row)
        return rows, dropped, total

    def waves(self, tag, left, sizes, result, kills):
        """Switches the faults on, one at a time, only in runs where they matter. Most are seen at the first try."""
        done = dict((n, 0) for n in left)
        for size in sizes:
            jobs, who = [], []
            for n in sorted(left):
                left[n].sort(key=lambda r: -kills.get(r[0], 0))
                take = left[n][:max(0, min(size, self.tries) - done[n])]
                left[n] = left[n][len(take):]
                done[n] += len(take)
                for r in take:
                    jobs.append((os.path.join(self.base, "live", "%d" % n, self.name(r)), r[0], r[1],
                                 ("%s +ARGOS_FAULT=%d %s" % (r[2], n, FIRST_ERROR)).strip()))
                    who.append((n, r))
            if not jobs:
                continue
            got = mutation_runs(self.sim, tag + "live", jobs, "faults", self.typical, max(15, int(20 * self.typical)))
            for (n, r), x in zip(who, got):
                if record_fault(result, n, r, x):
                    kills[r[0]] = kills.get(r[0], 0) + 1
            for n in list(left):
                if result.get(n, {}).get("status") == DETECTED or not left[n]:
                    del left[n]

    # -- training
    def train(self, sample=None, only=None):
        from .state import State
        stamp = State(self.cfg).stamp
        faults, skipped = self.pool()
        known = dict((r["key"], r) for r in self.led.load("faults"))
        sample = sample or self.cfg.num("faults", "sample", 300)
        here = dict((f.key, f) for f in faults)
        if only:
            chosen = [here[k] for k in only if k in here]
            if not chosen:
                raise Stop("none of these faults exists in the current RTL")
        else:
            chosen = [here[k] for k in known if k in here]
            chosen += self.draw([f for f in faults if f.key not in known], max(0, sample - len(chosen)), len(known) + 1)
        rows, dropped, runs = self.measure(chosen, "")
        if State(self.cfg).stamp != stamp:
            raise Stop("inputs changed during training: run argos train again")
        for fault in dropped:
            known.pop(fault.key, None)
        lost = []
        for r in rows:
            r["stamp"] = stamp
            old = known.get(r["key"], {})
            if old.get("status") == DETECTED and r["status"] not in (DETECTED, "noresult"):
                r["was"] = "%s in %s/%s" % (old.get("by"), old.get("test"), old.get("seed"))
                lost.append(r)
            keep_settlement(r, old)
            known[r["key"]] = r
        self.led.save("faults", [r for k, r in sorted(known.items()) if k in here or r.get("sealed")])
        s = summary([r for r in known.values() if r["key"] in here])
        s.update({"what": "training", "date": today(), "pool": len(faults), "dropped": len(dropped), "runs": runs,
                  "unread": len(skipped), "time": int(time.time()), "silent": self.silent})
        if not only:
            self.led.add("history", s)
        return rows, s, lost, skipped

    def exam(self, n):
        """Faults that were never shown to anyone. The result is a rate; the misses then join the training set."""
        from .approve import GATES, Approvals
        from .state import State
        if n <= 0:
            raise Stop("exam -n needs a positive number of faults")
        from .spec import Spec
        spec = Spec(self.cfg)
        if spec.docs and spec.outdated():
            raise Stop("the imported specification is out of date: argos spec import")
        from .req import Requirements
        from .spec_audit import audit
        findings = audit(Requirements(self.cfg))
        if findings["pending"]:
            raise Stop("resolve specification findings first: argos spec audit --questions")
        approvals = Approvals(self.cfg)
        left = [g for g in GATES if approvals.open(g)]
        if left:
            raise Stop("a person has not accepted everything yet (%s): argos approve" % ", ".join(left))
        if any(q["status"] == "open" for q in self.led.load("questions")):
            raise Stop("a person must answer the open questions first: argos decide questions")
        state = State(self.cfg)
        from .monitor import summary
        profile = summary(self.cfg, state.runs)
        if profile and profile["missing"]:
            raise Stop("missing monitor scenarios: " + ", ".join(profile["missing"]))
        counts = state.count()
        if counts["fail"] or counts["hang"]:
            raise Stop("resolve failures and timeouts before the exam: argos triage")
        if counts["none"]:
            raise Stop("simulations without a verdict must be retried first: argos retry")
        faults, _ = self.pool()
        known = dict((r["key"], r) for r in self.led.load("faults"))
        fresh = [f for f in faults if f.key not in known]
        if len(fresh) < 20:
            raise Stop("only %d unseen fault(s) left in this RTL: too few for an exam" % len(fresh))
        chosen = self.draw(fresh, n, "%s%s" % (time.time(), os.getpid()))
        rows, dropped, runs = self.measure(chosen, "exam_")
        if State(self.cfg).stamp != state.stamp:
            raise Stop("inputs changed during the exam: no exam recorded")
        good = [r for r in rows if r["status"] == DETECTED]
        ok = [r for r in rows if r["status"] != "noresult"]
        exam = {"id": self.led.next_id("exams", "EXAM"), "date": today(), "stamp": state.stamp,
                "n": len(ok), "detected": len(good),
                "at_least": round(lower_bound(len(good), len(ok)), 4), "runs": runs, "unseen_pool": len(fresh),
                "temporal": [len([r for r in good if r["kind"] in TEMPORAL]), len([r for r in ok if r["kind"] in TEMPORAL])],
                "missed": [r["key"] for r in ok if r["status"] != DETECTED], "time": int(time.time())}
        for r in rows:
            r["stamp"] = state.stamp
            if ok and len(ok) == len(rows):
                r["exam"] = exam["id"]
            known[r["key"]] = r
        self.led.save("faults", [r for _, r in sorted(known.items())])
        if not ok:
            raise Stop("no fault produced a verdict, no exam recorded")
        if len(ok) != len(rows):
            raise Stop("some faults produced no verdict, no exam recorded")
        self.led.add("exams", exam)
        return exam, rows


def keep_settlement(row, old):
    """Keep a previous disposition only while the measurement supports it."""
    if row["status"] in (DETECTED, "noresult") or (row["status"] == VISIBLE and old.get("settled") == "equivalent"):
        return
    for key in ("settled", "reason", "settled_by"):
        if key in old:
            row[key] = old[key]


def summary(rows):
    c = {}
    for r in rows:
        k = "noresult" if r["status"] == "noresult" else r.get("settled") or r["status"]
        c[k] = c.get(k, 0) + 1
    counted = sum(c.get(k, 0) for k in (DETECTED, VISIBLE, ABSORBED, UNEXERCISED))
    t = [r for r in rows if r["kind"] in TEMPORAL and not r.get("settled") and r["status"] != "noresult"]
    return {"counts": c, "counted": counted, "detected": c.get(DETECTED, 0),
            "unattributed": sum(r["status"] == DETECTED and not r.get("settled") and not caught_requirement(r) for r in rows),
            "temporal": [len([r for r in t if r["status"] == DETECTED]), len(t)]}
