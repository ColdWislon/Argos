"""Bugs: claimed with a failing test, challenged by a sceptic, then hidden by a temporary fix so that the next bug
behind it can be found. The design repository is never modified."""
import json
import os

from .cfg import Stop
from .ledger import Ledger, today
from .sim import Sim, last_events, show

OPEN = ("claimed", "confirmed")


class Bugs(object):
    def __init__(self, cfg):
        self.cfg, self.led, self.sim = cfg, Ledger(cfg), Sim(cfg, True)

    def replay(self, test, seed, extra="", n=1, tag="", build="plain"):
        base = os.path.join(self.cfg.work, "runs")
        self.sim.build_or_stop(build)
        out = self.sim.run(build, [(os.path.join(base, "%s.%s%s%s" % (test, seed, tag, ".%d" % i if i else "")), test, seed, extra)
                                   for i in range(n)], "run")
        for i, r in enumerate(out):
            with open(os.path.join(r.dir, "result.json"), "w") as f:
                json.dump(dict(r.short(), test=test, seed=seed), f)
        return out

    def claim(self, req, test, seed, title, unit=None, angle=None, by="hunter", extra=""):
        """A bug exists when the same test and seed fail twice in the same way, against a requirement."""
        r = [x for x in self.led.load("requirements") if x["id"] == req]
        if not r:
            raise Stop("unknown requirement %s: a bug violates a requirement. If the specification is silent, use "
                       "'argos question add'" % req)
        where = os.path.join(self.cfg.work, "claim_events.txt")
        a, b = self.replay(test, seed, (extra + " +ARGOS_EVENTS=" + where).strip(), 2, ".claim")
        events = last_events(where, a.msg)
        if a.status == "pass" and b.status == "pass":
            raise Stop("REFUSED: %s seed %s passes. A bug needs a test that fails" % (test, seed))
        if a.status not in ("fail", "hang") or a.sig != b.sig:
            raise Stop("REFUSED: the two runs do not agree (%s %s, then %s %s). Make the test reproducible first" % (
                a.status, a.sig, b.status, b.sig))
        for x in self.led.load("bugs"):
            if x["title"] == title and x["req"] == req and x["status"] in OPEN:    # the environment changed: new signature
                x["log"].append([today(), "seen again by %s in %s seed %s" % (by, test, seed)])
                return self.led.update("bugs", x["id"], events=events, sig=a.sig, check=a.id, msg=(a.msg or "")[:300], test=test, seed=seed,
                                       extra=extra, log=x["log"])
            if x["sig"] == a.sig and x["status"] in OPEN and x["test"] == test:
                raise Stop("REFUSED: same signature as %s (%s)" % (x["id"], x["title"]))
        bug = {"id": self.led.next_id("bugs", "BUG"), "title": title, "req": req, "test": test, "seed": seed, "extra": extra,
               "sig": a.sig, "check": a.id, "msg": (a.msg or "")[:300], "status": "claimed", "by": by, "unit": unit, "events": events,
               "angle": angle, "date": today(), "log": [[today(), "claimed by %s" % by]]}
        self.led.add("bugs", bug)
        return bug

    def change(self, ident, status, why, who):
        b = self.led.find("bugs", ident)
        if len(why.split()) < 5:
            raise Stop("give the reason in a sentence, with the clause")
        b["log"].append([today(), "%s by %s: %s" % (status, who, why)])
        return self.led.update("bugs", ident, status=status, log=b["log"], why=why)

    def fix(self, ident, edits):
        """A temporary fix on the copy used for the simulations. It must cure the test that shows the bug."""
        b = self.led.find("bugs", ident)
        if b["status"] not in ("confirmed", "claimed"):
            raise Stop("%s is %s" % (ident, b["status"]))
        d = os.path.join(self.cfg.ledger, "fixes")
        os.makedirs(d, exist_ok=True)
        path = os.path.join(d, ident + ".json")
        if not edits:
            raise Stop("a temporary fix needs at least one edit")
        for e in edits:
            if not all(e.get(k) for k in ("file", "old", "new")):
                raise Stop('each edit needs "file", "old" and "new"')
        kept = self._read_fix(path)
        try:
            self._write_fix(path, json.dumps({"bug": ident, "edits": edits}, indent=1).encode())
            r = self.replay(b["test"], b["seed"], b.get("extra", ""), 1, ".fix")[0]
            if r.status != "pass":
                raise Stop("REFUSED: the test must pass with the temporary fix (%s: %s)" % (r.status, r.why or r.msg or r.sig))
            b["log"].append([today(), "temporary fix in place, the hunt goes on behind it"])
            self.led.update("bugs", ident, masked=True, log=b["log"], fix=edits)
        except BaseException:                                   # also Stop and Ctrl-C
            self._write_fix(path, kept)
            raise
        return r

    @staticmethod
    def _read_fix(path):
        if os.path.exists(path):
            with open(path, "rb") as f:
                return f.read()

    @staticmethod
    def _write_fix(path, data):
        if data is None:
            if os.path.exists(path):
                os.remove(path)
            return
        with open(path + ".tmp", "wb") as f:
            f.write(data)
        os.replace(path + ".tmp", path)

    def fixed(self, ident, who):
        """The designer has corrected the RTL: checked without the temporary fix."""
        b = self.led.find("bugs", ident)
        path = os.path.join(self.cfg.ledger, "fixes", ident + ".json")
        kept = self._read_fix(path)
        try:
            self._write_fix(path, None)
            r = self.replay(b["test"], b["seed"], b.get("extra", ""), 1, ".fixed")[0]
            if r.status != "pass":
                show(r, b["test"], b["seed"])
                raise Stop("REFUSED: %s seed %s still does not pass on the RTL of the designer" % (b["test"], b["seed"]))
            b["log"].append([today(), "fixed in the RTL, checked by %s" % who])
            return self.led.update("bugs", ident, status="fixed", masked=False, log=b["log"], closed=today())
        except BaseException:
            self._write_fix(path, kept)
            raise
