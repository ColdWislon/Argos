"""Deliberate violations: for each requirement, a small change of the RTL that breaks exactly that requirement.

The saboteur does not see the environment, and the environment's authors do not see the sabotage. The change is written
with `ON, which is true only when the fault is switched on:   old: "if (flush)"   new: "if (flush && !(`ON && push))" """
import base64
import json
import os
import re
import time
import zlib

from .campaign import DETECTED, Campaign
from .cfg import Stop, say
from .ledger import Ledger, today
from .req import Requirements
from .sim import FIRST_ERROR


class Sabotage(object):
    def __init__(self, cfg, quiet=True):
        self.cfg, self.led, self.camp = cfg, Ledger(cfg), Campaign(cfg, quiet)
        self.dir = os.path.join(cfg.ledger, "sealed")

    def load(self):
        out = []
        if os.path.isdir(self.dir):
            for f in sorted(os.listdir(self.dir)):
                if f.endswith(".json"):
                    d = json.load(open(os.path.join(self.dir, f)))
                    x = json.loads(zlib.decompress(base64.b64decode(d["sealed"])).decode())
                    x["key"], x["file"] = f[:-5], os.path.normpath(os.path.join(self.cfg.root, x["file"]))
                    out.append(x)
        return out

    def missing(self):
        have = {}
        for s in self.load():
            have[s["req"]] = have.get(s["req"], 0) + 1
        return [(r, have.get(r["id"], 0)) for r in Requirements(self.cfg).all]

    def edit(self, text, edits, on):
        for e in edits:
            if text.count(e["old"]) != 1:
                raise Stop("\"%s\" is found %d time(s), it must be exactly one" % (e["old"][:80], text.count(e["old"])))
            text = text.replace(e["old"], e["new"].replace("`ON", on))
        return text

    def add(self, rows):
        """Checks each violation: it applies, it compiles, and it changes nothing while it is off."""
        reqs, rtl, done = Requirements(self.cfg).by_id(), self.camp.sim.rtl(), []
        for r in rows:
            for k in ("req", "file", "edits", "breaks"):
                if not r.get(k):
                    raise Stop("a violation needs \"req\", \"file\", \"edits\" [{old, new}] and \"breaks\" (what goes wrong, and when)")
            if r["req"] not in reqs:
                raise Stop("unknown requirement %s" % r["req"])
            hit = [p for p in rtl if p.endswith(r["file"])]
            if len(hit) != 1:
                raise Stop("file %s not found in the RTL" % r["file"])
            if not all("`ON" in e["new"] for e in r["edits"][:1]):
                raise Stop("write the change with `ON, so that it can be switched off")
            r["file"] = hit[0]
            self.edit(open(rtl[hit[0]]).read(), r["edits"], "1'b0")
        if not rows or not self.cfg.tests():
            raise Stop("sabotage needs at least one violation and one configured test")
        errs = self.build(rows, "sab_check")
        if errs:
            raise Stop("this does not compile:\n  " + "\n  ".join(errs))
        test = sorted(self.cfg.tests())[0]
        d = os.path.join(self.cfg.work, "sealed", "check")
        a = self.camp.sim.run("plain", [(d + ".a%d" % s, test, s, "") for s in (1, 2, 3)], "check")
        for i, _ in enumerate(self.groups(rows)):
            name = "sab_check" + (str(i) if i else "")
            b = self.camp.sim.run(name, [(d + ".b%d" % s, test, s, "") for s in (1, 2, 3)], "check")
            if len(a) != 3 or len(b) != 3 or any(x.status != "pass" or not x.pins for x in a + b):
                raise Stop("the design and each copy must pass with recorded pins before sealing a violation")
            if any(x.pins != y.pins for x, y in zip(a, b)):
                raise Stop("the design behaves differently while the violation is off: check where `ON stands")
        os.makedirs(self.dir, exist_ok=True)
        n = max([int(f[1:4]) for f in os.listdir(self.dir) if f[1:4].isdigit()] or [0])
        for r in rows:
            n += 1
            key = "V%03d" % n
            r["date"] = today()
            sealed = dict(r, file=os.path.relpath(r["file"], self.cfg.root))
            blob = base64.b64encode(zlib.compress(json.dumps(sealed).encode())).decode()
            with open(os.path.join(self.dir, key + ".json"), "w") as f:
                json.dump({"note": "a sealed violation: do not open it, the exam depends on it", "sealed": blob}, f)
            done.append(key)
        return done

    def groups(self, rows):
        """Violations that touch the same text go to different builds."""
        out = []
        for i, r in enumerate(rows):
            r["num"] = i + 1
            for g in out:
                if not any(o["file"] == r["file"] and any(x["old"] in y["old"] or y["old"] in x["old"] or self._touch(o, r)
                                                          for x in o["edits"] for y in r["edits"]) for o in g):
                    g.append(r)
                    break
            else:
                out.append([r])
        return out

    def _touch(self, a, b):
        t = open(self.camp.sim.rtl()[a["file"]]).read()
        for x in a["edits"]:
            for y in b["edits"]:
                i, j = t.find(x["old"]), t.find(y["old"])
                if i < j + len(y["old"]) and j < i + len(x["old"]):
                    return True
        return False

    def write(self, group, name):
        rtl, text = self.camp.sim.rtl(), {}
        for r in group:
            t = text.setdefault(r["file"], open(rtl[r["file"]]).read())
            text[r["file"]] = self.edit(t, r["edits"], "(argos_mut_pkg::id == %d)" % (100000 + r["num"]))
        d = os.path.join(self.cfg.work, "injected", name)
        os.makedirs(d, exist_ok=True)
        out = {}
        for f, t in text.items():
            out[f] = os.path.join(d, os.path.basename(f))
            with open(out[f], "w") as o:
                o.write(t)
        return out

    def build(self, rows, name):
        for i, g in enumerate(self.groups(rows)):
            n = name if i == 0 else "%s%d" % (name, i)
            err = self.camp.sim.build([("plain", None), (n, self.write(g, n))])
            for build, error in err.items():
                if error is not None:
                    return [l for l in error.splitlines() if "rror" in l or "*E" in l or "*F" in l][:8] or [build + " build failed"]
        return None

    def measure(self, only=None):
        """Runs every violation against the environment. Returns the rows of the ledger."""
        rows = [r for r in self.load() if not only or r["key"] in only]
        if not rows:
            return []
        live = []
        for r in rows:
            try:
                self.edit(open(self.camp.sim.rtl()[r["file"]]).read(), r["edits"], "1'b0")
                live.append(r)
            except (Stop, KeyError):
                say("  %s no longer applies to this RTL" % r["key"])
        groups = self.groups(live)
        from .state import State
        state = State(self.cfg)
        pool = state.pool()[:self.cfg.num("faults", "runs", 200)]
        if not pool:
            raise Stop("sabotage needs at least one simulation")
        result = {}
        for i, g in enumerate(groups):
            name = "sabotage%d" % i
            err = self.camp.sim.build([(name, self.write(g, name))])[name]
            if err:
                raise Stop("the violations do not compile any more, see %s/build/%s/build.log" % (self.cfg.work, name))
            t0 = time.time()                                     # everything off: same pins as the design, and the usual length
            x = self.camp.sim.run(name, [(os.path.join(self.cfg.work, "sealed", "off"),) + pool[0][:3]], "violations off")[0]
            if x.status != "pass" or not x.pins or x.pins != pool[0][3]:
                raise Stop("%s seed %s: the design behaves differently while the violations are off" % pool[0][:2])
            usual = max(0.2, time.time() - t0)
            left = dict((r["key"], list(pool)) for r in g)
            for wave in (2, 6, 24, 200):
                jobs, who = [], []
                for r in g:
                    if r["key"] in left:
                        take, left[r["key"]] = left[r["key"]][:wave], left[r["key"]][wave:]
                        for p in take:
                            jobs.append((os.path.join(self.cfg.work, "sealed", "run", r["key"], self.camp.name(p)), p[0], p[1],
                                         ("%s +ARGOS_FAULT=%d %s" % (p[2], 100000 + r["num"], FIRST_ERROR)).strip()))
                            who.append((r["key"], p))
                got = self.camp.sim.run(name, jobs, "violations", keep=False, typical_s=usual,
                                        limit=max(30, int(20 * usual))) if jobs else []
                for (k, p), x in zip(who, got):
                    old, at = result.get(k, {}), {"test": p[0], "seed": p[1], "extra": p[2]}
                    if old.get("status") == DETECTED:
                        continue
                    if x.status in ("fail", "hang"):
                        m = re.match(r"\[([\w.\-/]+)\]", x.msg or "")
                        result[k] = dict(at, status=DETECTED, by=x.id, caught_req=m.group(1) if m else None, msg=(x.msg or "")[:160])
                    elif x.status == "pass" and x.pins != p[3]:
                        result[k] = dict(at, status="visible")
                    elif x.status == "pass" and "status" not in old:
                        result[k] = dict(at, status="absorbed")
                left = dict((k, v) for k, v in left.items() if v and result.get(k, {}).get("status") != DETECTED)
                if not left:
                    break
        if State(self.cfg).stamp != state.stamp:
            raise Stop("inputs changed during the measurement: run argos sabotage run again")
        known = dict((r["key"], r) for r in self.led.load("faults"))
        out = []
        for r in live:
            row = {"key": r["key"], "kind": "violation", "stamp": state.stamp, "req": r["req"], "file": os.path.relpath(r["file"], self.cfg.root),
                   "module": "", "unit": "", "line": 0, "old": "", "new": "", "runs": len(pool), "date": today(), "sealed": True}
            row.update(result.get(r["key"], {"status": "noresult"}))
            old = known.get(r["key"], {})
            for k in ("settled", "reason", "settled_by"):
                if k in old:
                    row[k] = old[k]
            known[r["key"]] = row
            out.append(row)
        self.led.save("faults", [r for _, r in sorted(known.items())])
        return out
