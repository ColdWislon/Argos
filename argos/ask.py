"""What to do with a fault that nobody noticed.

If the pins changed and no check complained, the environment is blind there. The question is put to the
specification, not to the RTL: two devices got the same inputs and answered differently, which one is right? The
agent who answers does not know which one is the design. If it picks the wrong one, a real bug may have been found."""
import json
import os
import random

from .campaign import SETTLED, VISIBLE, Campaign, caught_requirement
from .cfg import Stop, say
from .ledger import Ledger, today


class Ask(object):
    def __init__(self, cfg):
        self.cfg, self.led = cfg, Ledger(cfg)
        self.sealed = os.path.join(cfg.work, "sealed", "questions.json")

    def _secrets(self):
        return json.load(open(self.sealed)) if os.path.exists(self.sealed) else {}

    def traces(self, f):
        """Runs the same test on the design and on the design with the fault, and reads every pin of both."""
        c = Campaign(self.cfg, True)
        c.pool()
        faults = [x for m in c.makers.values() for x in m.faults() if x.key == f["key"]]
        if not faults:
            raise Stop("%s no longer exists in the RTL. Run 'argos train' again" % f["key"])
        faults[0].num = 1
        files = c._write("one", faults, False)
        c.sim.build_or_stop("one", files)
        d = os.path.join(self.cfg.work, "ask", f["key"])
        args = "+ARGOS_TRACE=%s/%s/pins.txt +ARGOS_EVENTS=%s/%s/events.txt +ARGOS_FAULT=%d"
        runs = [(os.path.join(d, n), f["test"], f["seed"], (f.get("extra", "") + " " + args % (d, n, d, n, k)).strip())
                for n, k in (("ref", 0), ("alt", 1))]
        ref, alt = c.sim.run("one", runs, "traces")
        if ref.status != "pass":
            raise Stop("%s seed %s does not pass on the design any more" % (f["test"], f["seed"]))
        if alt.status != "pass" or not ref.pins or not alt.pins or ref.pins == alt.pins:
            raise Stop("the visible difference could not be reproduced. Run argos recheck %s" % f["key"])
        ports = [p for p in c.sim.top_ports()]
        return d, ports, alt

    @staticmethod
    def read(path):
        out = {}
        for l in open(path):
            c, i, v = l.split()
            out.setdefault(int(c), {})[int(i)] = v
        return out

    def first_difference(self, d, ports):
        ref, alt = self.read(os.path.join(d, "ref", "pins.txt")), self.read(os.path.join(d, "alt", "pins.txt"))
        outs = [i for i, p in enumerate(ports) if p["dir"] == "output"]
        a, b = {}, {}
        for c in sorted(set(ref) | set(alt)):
            a.update(ref.get(c, {}))
            b.update(alt.get(c, {}))
            diff = [i for i in outs if a.get(i) != b.get(i)]
            if diff:
                return c, diff, ref, alt
        return None, [], ref, alt

    def question(self, f):
        d, ports, _ = self.traces(f)
        c, diff, ref, alt = self.first_difference(d, ports)
        if c is None:
            raise Stop("%s does not reach the pins in this run" % f["key"])
        design = random.choice("AB")
        q = self.led.next_id("answers", "ASK")
        sec = self._secrets()
        sec[q] = {"design": design, "fault": f["key"]}
        os.makedirs(os.path.dirname(self.sealed), exist_ok=True)
        with open(self.sealed, "w") as o:
            json.dump(sec, o)
        lines = self.render(q, f, d, ports, c, diff, ref, alt, design)
        self.led.add("answers", {"id": q, "date": today(), "status": "open", "test": f["test"], "seed": f["seed"],
                                 "extra": f.get("extra", ""), "cycle": c,
                                 "pins": [ports[i]["name"] for i in diff], "text": lines})
        return q, lines

    def render(self, q, f, d, ports, c, diff, ref, alt, design):
        """The last events, then the pins cycle by cycle. The same history for both, then two different answers."""
        names = [p["name"] for p in ports]
        out = ["%s   test %s, seed %s, cycle %d" % (q, f["test"], f["seed"], c),
               "Two devices received exactly the same inputs. In cycle %d they stop behaving in the same way." % c, "",
               "Events seen at the pins before that:"]
        ev = [l.split(None, 1) for l in open(os.path.join(d, "ref", "events.txt"))]
        ev = [(int(a), b.strip()) for a, b in ev if int(a) <= c]
        out += ["  cycle %-6d %s" % (a, b) for a, b in ev[-26:]]
        out += ["", "Pins around the difference (only the changes; both devices are identical until cycle %d):" % c]
        a, b, first = {}, {}, max(0, c - 14)
        for k in sorted(set(x for x in list(ref) + list(alt) if x <= c + 1)):
            na, nb = ref.get(k, {}), alt.get(k, {})
            a.update(na)
            b.update(nb)
            if k < first:
                continue
            if k < c:
                txt = " ".join("%s=%s" % (names[i], v) for i, v in sorted(na.items()))
                out.append("  cycle %-6d %s" % (k, txt))
            else:
                same = [i for i in range(len(ports)) if a.get(i) == b.get(i)]
                txt = " ".join("%s=%s" % (names[i], a[i]) for i in same if i in na or k == c)
                x, y = (a, b) if design == "A" else (b, a)
                out.append("  cycle %-6d %s" % (k, txt))
                if not any(a.get(i) != b.get(i) for i in range(len(ports))):
                    continue
                for who, v in (("A", x), ("B", y)):
                    out.append("     device %s:  %s" % (who, " ".join("%s=%s" % (names[i], v.get(i)) for i in range(len(ports))
                                                                       if a.get(i) != b.get(i))))
        out += ["", "Which one does the specification require? Answer A, B, both (the specification allows both) or",
                "silent (it does not say):",
                "  argos answer %s <A|B|both|silent> --req REQ-xxx --why \"clause x.y says ...\"" % q]
        return out

    def answer(self, q, choice, req, why):
        a = self.led.find("answers", q)
        if a["status"] != "open":
            raise Stop("%s already has an answer" % q)
        if choice not in ("A", "B", "both", "silent"):
            raise Stop("answer A, B, both or silent")
        if len(why.split()) < 6:
            raise Stop("quote the clause that decides")
        if choice in "AB":
            if not req or not [r for r in self.led.load("requirements") if r["id"] == req]:
                raise Stop("give the requirement that decides, with --req")
        s = self._secrets().get(q)
        if not s:
            raise Stop("the secret of %s is lost (work was purged): ask again" % q)
        fault, right = s["fault"], choice == s["design"]
        if choice == "both":
            current = self.led.find("faults", fault)
            if current["status"] != VISIBLE:
                raise Stop("%s is no longer a visible fault. Review the latest measurement" % fault)
        self.led.update("answers", q, status="answered", choice=choice, req=req, why=why, fault=fault,
                        outcome="both" if choice == "both" else "silent" if choice == "silent" else
                        "design is right" if right else "design is wrong")
        if choice == "both":
            self.led.update("faults", fault, settled="tolerated", reason=why, settled_by="oracle " + q)
            return "tolerated: the specification accepts both behaviours. Listed in the report for a person to check."
        if choice == "silent":
            i = self.led.next_id("questions", "Q")
            self.led.add("questions", {"id": i, "date": today(), "status": "open", "source": q, "clause": "?", "req": req,
                                       "text": why})
            return "%s is open: the specification does not decide, a person must." % i
        if right:
            return ("Add a check for %s that would have seen this, then run:  argos recheck %s\n"
                    "The check comes from the clause, not from what the design does." % (req, fault))
        return ("Your reading of the specification contradicts the design under test. This may be a real bug.\n"
                "Write the check exactly as %s requires. The test %s seed %s will then fail on the design: claim it with\n"
                "  argos claim --req %s --test %s --seed %s --title \"...\"" % (
                    req, a["test"], a["seed"], req, a["test"], "%s%s" % (a["seed"], ' --args "%s"' % a["extra"] if a.get("extra") else "")))


def explain(cfg, key):
    """For the agents who may read the RTL: where the fault is and why nobody noticed it."""
    led = Ledger(cfg)
    f = led.find("faults", key)
    say("%s  %s" % (key, f["status"] + (", settled as %s" % f["settled"] if f.get("settled") else "")),
        "  %s line %d, %s" % (f["file"], f["line"], f["kind"]), "  design:  %s" % f["old"], "  fault:   %s" % f["new"])
    path = os.path.join(cfg.root, f["file"])
    if os.path.exists(path):
        ls = open(path, errors="replace").read().splitlines()
        for n in range(max(1, f["line"] - 4), min(len(ls), f["line"] + 4) + 1):
            say("  %s%4d  %s" % (">" if n == f["line"] else " ", n, ls[n - 1]))
    if f["status"] == "unexercised":
        say("  Never exercised in %s: no run brings the design to a point where this would matter." % "this campaign",
            "  Find the situation (state, events, distance in cycles) and make the environment produce it.")
    elif f["status"] == "absorbed":
        say("  Exercised in %d run(s), but the pins never changed. Either the effect is overwritten before anyone looks,"
            % f["runs"], "  or the two versions are equivalent. Read back sooner, or show the equivalence.")
    elif f["status"] == VISIBLE:
        say("  The pins changed in %s seed %s and no check complained: a blind spot.  argos ask %s" % (f["test"], f["seed"], key))
    elif f["status"] == "detected":
        say("  Caught by %s (%s) in %s seed %s: %s" % (f["by"], caught_requirement(f) or "no requirement", f["test"], f["seed"], f.get("msg", "")))
    elif f["status"] == "noresult":
        retry = "argos sabotage run" if f.get("sealed") else "argos recheck " + key
        say("  Incomplete measurement (%s). Check the simulator logs and retry with %s." % (f.get("why", "no verdict"), retry))


def settle(cfg, key, how, why, who):
    if how not in SETTLED:
        raise Stop("settle as equivalent or tolerated")
    if len(why.split()) < 10:
        raise Stop("a fault is settled with an argument a person can check: name the lines and the invariant")
    led = Ledger(cfg)
    f = led.find("faults", key)
    if f["status"] == "detected":
        raise Stop("%s is detected, there is nothing to settle" % key)
    if f["status"] == "noresult":
        raise Stop("%s has no verdict. Measure it again before settling it" % key)
    if f["status"] == VISIBLE and how == "equivalent":
        raise Stop("%s changes the pins, so it is not equivalent" % key)
    led.update("faults", key, settled=how, reason=why, settled_by=who)
