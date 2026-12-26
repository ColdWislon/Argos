"""What a person must accept, because a mistake of an agent would stay invisible there:

requirements   everything else is built on them
impossible     a crossing that is declared impossible is never looked for
settled        an injected fault that is declared harmless is not a hole any more

An approval holds for one exact text. If an agent changes a word of it, the item comes back."""
import getpass
import hashlib
import json
import os
import random
import re
import sys

from .cfg import Stop, say
from .ledger import Ledger, today
from .timing import Crossings

GATES = ("requirements", "impossible", "settled")
TITLE = {"requirements": ("requirement", "requirements"), "impossible": ("situation declared impossible", "situations declared impossible"),
         "settled": ("injected fault declared harmless", "injected faults declared harmless")}


def person(by=None):
    """Only somebody at a keyboard can pass. Returns the name to record."""
    if os.environ.get("CLAUDECODE") or not sys.stdin.isatty():
        raise Stop("this decision belongs to a person: type the command yourself, in a terminal of your own")
    code = "".join(random.choice("abcdefghkmnpqrstuvwxyz") for _ in range(4))
    sys.stdout.write("Type %s to confirm: " % code)
    sys.stdout.flush()
    if sys.stdin.readline().strip() != code:
        raise Stop("not confirmed, nothing was recorded")
    user = getpass.getuser()
    return "%s (%s)" % (by, user) if by and by != user else user


class Approvals(object):
    def __init__(self, cfg):
        self.cfg, self.led = cfg, Ledger(cfg)
        self.last = {}                                           # (gate, item) -> latest decision
        for d in self.led.load("approvals"):
            self.last[(d["gate"], d["item"])] = d

    def items(self, gate):
        """item -> (lines for the person, hash of what is approved)"""
        out = {}
        if gate == "requirements":
            for r in self.led.load("requirements"):
                q = r["quote"] if isinstance(r["quote"], list) else [r["quote"]]
                t = r.get("latency")
                lines = ["clause %s: \"%s\"" % (r["clause"], " ... ".join(q)), "reads as: " + r["says"]]
                if r.get("scope"):
                    lines.append("scope: " + r["scope"])
                if t:
                    lines.append("timing: from %s to %s, %s to %s cycles" % (t.get("from"), t.get("to"), t.get("min"), t.get("max")))
                out[r["id"]] = (lines, [r.get(k) for k in ("quote", "says", "kind", "latency", "events", "states", "example")] + ([r["scope"]] if r.get("scope") else []))
        elif gate == "impossible":
            cr = Crossings(self.cfg)
            count, triples = {}, {}
            for cell, why in cr.wanted().items():
                if why:
                    count[why] = count.get(why, 0) + 1
                    if cell.count("=") == 2:
                        triples.setdefault(why, []).append(cell)
            from .spec import Spec
            text = dict((c["clause"], c["hash"]) for d in Spec(self.cfg).docs.values() for c in d["clauses"])

            def cited(*where):                                   # the content of the clauses, so that a change comes back
                return [text[n] for w in where for n in re.findall(r"\d+(?:\.\d+)*", str(w or "")) if n in text]

            def reason(what, why, key, h, clauses):
                # A pair-only decision cannot silently waive additional triples.
                ident = "X" + hashlib.sha1(json.dumps(h, sort_keys=True).encode()).hexdigest()[:6]
                evidence = [h, clauses]
                if key in triples:
                    evidence.append(sorted(triples[key]))
                out[ident] = ([what, "excludes %d crossing(s): %s" % (count.get(key, 0), why)], evidence)

            for x in cr.e["impossible"]:
                reason("%s   (clause %s)" % (x["cells"], x.get("clause", "not given")), x["why"], x["why"],
                       [x["cells"], x["why"]], cited(x.get("clause")))
            for p, v in cr.ports.items():
                reason("two events of port %s less than %d cycles apart" % (p, v["gap"]), v["why"],
                       "%s: %s" % (p, v["why"]), [p, v], cited(*re.findall(r"\d+\.\d+", v["why"])))
            for e, v in cr.events.items():
                if v.get("gap"):
                    why = v.get("why") or cr.ports.get(cr.port(e), {}).get("why", "no reason")
                    reason("%s less than %d cycles after another event of its port" % (e, v["gap"]), why,
                           "%s: %s" % (e, why), [e, v["gap"], why], cited(*re.findall(r"\d+\.\d+", why)))
        elif gate == "settled":
            for f in self.led.load("faults"):
                if f.get("settled"):
                    out[f["key"]] = (["%s line %s: %s  ->  %s" % (f["file"], f["line"], f["old"][:90], f["new"][:90]),
                                      "%s, says %s: %s" % (f["settled"], f.get("settled_by"), f.get("reason"))],
                                     [f["old"], f["new"], f["settled"], f.get("reason")])
        else:
            raise Stop("choose one of: " + ", ".join(GATES))
        return dict((k, (l, hashlib.sha1(json.dumps(h, sort_keys=True).encode()).hexdigest()[:12])) for k, (l, h) in out.items())

    def state(self, gate, item, stamp):
        d = self.last.get((gate, item))
        if not d:
            return "new"
        return d["decision"] if d["hash"] == stamp else "changed"

    def waiting(self, gate):
        """Not decided yet, or changed since: [(item, lines, state)]"""
        out = []
        for k, (lines, h) in sorted(self.items(gate).items()):
            s = self.state(gate, k, h)
            if s in ("new", "changed"):
                out.append((k, lines, s))
        return out

    def rejected(self, gate):
        """Refused by a person, and not corrected yet: [(item, reason)]"""
        return [(k, self.last[(gate, k)]["why"]) for k, (_, h) in sorted(self.items(gate).items())
                if self.state(gate, k, h) == "rejected"]

    def open(self, gate):
        return len(self.waiting(gate)) + len(self.rejected(gate))

    def decide(self, gate, names, decision, by, why=""):
        have = self.items(gate)
        if names == ["all"]:
            names = [k for k, _, _ in self.waiting(gate)]
        unknown = [n for n in names if n not in have]
        if unknown or not names:
            raise Stop("nothing to decide" if not names else "%s: not in %s" % (", ".join(unknown), gate))
        if decision == "rejected" and len(why.split()) < 3:
            raise Stop("say why in a few words: the agent who corrects it reads this")
        for n in names:
            d = {"gate": gate, "item": n, "hash": have[n][1], "decision": decision, "by": by, "why": why, "date": today()}
            self.led.add("approvals", d)
            self.last[(gate, n)] = d
            if gate == "settled" and decision == "rejected":     # the fault counts as unnoticed again
                rows = self.led.load("faults")
                for f in rows:
                    if f["key"] == n:
                        for k in ("settled", "reason", "settled_by"):
                            f.pop(k, None)
                        f["refused"] = why
                self.led.save("faults", rows)
        return names


def show(cfg, gate=None):
    a = Approvals(cfg)
    if not gate:
        for g in GATES:
            say("  %-13s %d %s to look at, %d refused and not corrected yet" % (g, len(a.waiting(g)), TITLE[g][len(a.waiting(g)) != 1], len(a.rejected(g))))
        return say("", "argos approve <gate>              shows them",
                   "argos approve <gate> <item> ..    accepts them ('all' for all those shown)",
                   'argos reject <gate> <item> --why "..."')
    for k, lines, s in a.waiting(gate):
        say("%s%s" % (k, "   (it changed since it was approved, or its clause did)" if s == "changed" else ""), *["    " + l for l in lines])
    for k, why in a.rejected(gate):
        say("%s   refused: %s" % (k, why))
    if not a.open(gate):
        say("Nothing is waiting.")
