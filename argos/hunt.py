"""The hunt: every piece of logic is attacked from every angle that applies to it, and the account is kept."""
import json
import os
import re

from .cfg import Stop, say
from .faults import Maker
from .ledger import Ledger, today

# angle -> (when it applies, what to look for). The skill rtl-attack holds the details.
ANGLES = {
    "collision": "two conditions that write the same register are true in the same cycle: who wins, and what does the "
                 "specification say?",
    "boundary": "first, last, zero, one, full minus one, full, wrap-around, a size that is not a power of two",
    "interrupted": "reset, disable, flush, abort or a new configuration in the middle of the operation: what is left behind?",
    "stall": "the other side is not ready, for one cycle, for a hundred, and at every step of the transfer",
    "order": "the same events in an unusual order, or with no idle cycle between them",
    "stale": "a value is captured one cycle too early or too late, or kept after its source has changed",
    "fsm": "a state with no way out, a missing transition, two transitions possible at once, an unreachable state",
    "register": "byte strobes, reserved bits, write-1-to-clear, read side effects, access while the block is busy",
    "width": "truncation, overflow of an intermediate result, signed and unsigned mixed, wrong slice",
    "reset": "a register that is not reset, an output that glitches, a reset that arrives in the middle of something",
    "crossing": "two clocks: a bus that is not synchronised as a whole, a pulse that is missed, reset release",
    "longrun": "what only shows after many operations: counter wrap, lost credit, entry never freed",
    "silence": "what the RTL does and the specification does not say, and what the specification says and the RTL does not do",
}


def angles_of(u, src):
    low = src.lower()
    regs = {}
    for w in u.writes:
        if not w["reset"]:
            regs.setdefault(w["to"], set()).add(w["when"])
    out = []
    if len(set(u.conds)) > 1 or re.search(r"&\s*~.*\|", src):
        out.append("collision")
    if re.search(r"[+\-]|<=? |>=? |\b(full|empty|last|count|cnt|ptr|level|max|depth)", low):
        out.append("boundary")
    clocked = u.kind == "always_ff" or (u.head and "posedge" in low)
    if clocked:
        out += ["interrupted", "stale"]
    if re.search(r"ready|valid|stall|wait|busy|full|empty|\back|\breq|gnt|grant|enable", low):
        out.append("stall")
    if len(set(u.conds)) > 2:
        out.append("order")
    if re.search(r"\bcase[zx]?\b", low) and re.search(r"state|fsm|\bst_|_st\b|_cs\b|_ns\b", low):
        out.append("fsm")
    if re.search(r"wdata|rdata|strb|addr|\bbe\b|wstrb", low):
        out.append("register")
    if re.search(r"\$signed|>>|<<|'\(|\{.*,.*\}|\[[^\]]*:[^\]]*\]", src) and re.search(r"[+\-*]|>>|<<", src):
        out.append("width")
    if clocked and not all(any(x["to"] == r and x["reset"] for x in u.writes) for r in regs):
        out.append("reset")
    if re.search(r"sync|meta|gray|_cdc|async", low):
        out.append("crossing")
    if clocked and re.search(r"\+ ?(\d+'d)?1|\+ ?1'b1", low):
        out.append("longrun")
    return out


class Hunt(object):
    def __init__(self, cfg):
        self.cfg, self.led = cfg, Ledger(cfg)
        self._units = None

    def units(self):
        """Every piece of logic of the RTL, neighbouring assignments grouped together."""
        if self._units is not None:
            return self._units
        from .sim import Sim
        out = []
        for orig, path in Sim(self.cfg, True).rtl().items():
            m = Maker(orig, open(path, errors="replace").read(), self.cfg.words("project", "defines"))
            rel, group = os.path.relpath(orig, self.cfg.root), None
            for u in m.units:
                a, b = m.r.line(u.a), m.r.line(u.b)
                if u.kind == "assign" and group and group["module"] == u.module.name and a - group["to"] <= 4 and \
                        b - group["from"] < 40:
                    group["to"] = b
                    group["parts"].append(u)
                    group["src"] += "\n" + m.r.src(u.a, u.b)
                    continue
                x = {"file": rel, "module": u.module.name, "from": a, "to": b, "kind": u.kind, "parts": [u],
                     "src": m.r.src(u.a, u.b)}
                group = x if u.kind == "assign" else None
                out.append(x)
            for mod in m.r.modules:
                out.append({"file": rel, "module": mod.name, "from": 1, "to": 0, "kind": "module", "parts": [], "src": "",
                            "angles": ["silence"]})
        for x in out:
            x["id"] = "%s:%s" % (x["module"], x["from"] if x["kind"] != "module" else "all")
            if "angles" not in x:
                a = []
                for u in x["parts"]:
                    a += [k for k in angles_of(u, x["src"]) if k not in a]
                x["angles"] = a
            x["terms"] = sum(len(u.sites) for u in x["parts"])
        self._units = out
        return out

    def board(self):
        """(unit, angle) -> hunts already made."""
        done = {}
        for h in self.led.load("hunts"):
            done.setdefault((h["unit"], h["angle"]), []).append(h)
        return done

    def ranked(self):
        """What to attack first: no hunt yet, complex logic, and logic where injected faults go unnoticed."""
        weak = {}
        for f in self.led.load("faults"):
            if f["status"] != "detected" and not f.get("settled"):
                weak[f["unit"]] = weak.get(f["unit"], 0) + 1
        bugs = {}
        for b in self.led.load("bugs"):
            if b.get("unit"):
                bugs[b["unit"]] = bugs.get(b["unit"], 0) + 1
        done, out = self.board(), []
        for u in self.units():
            w = sum(weak.get("%s:%d" % (u["module"], p.module and self._line(u, p)), 0) for p in u["parts"])
            for i, a in enumerate(u["angles"]):
                n = len(done.get((u["id"], a), []))
                score = min(u["terms"], 20) + 3 * w + 10 * bugs.get(u["id"], 0) - 25 * n - 2 * i
                score += 6 if a in ("collision", "interrupted", "stale", "order") else 0
                out.append((n, -score, u, a, w))
        out.sort(key=lambda x: (x[0], x[1], x[2]["id"], x[3]))
        return out

    def _line(self, u, p):
        return u["from"] if len(u["parts"]) == 1 else u["from"] + u["src"][:max(0, u["src"].find(";"))].count("\n")

    def sheet(self, u, angle, weak):
        """What the hunter receives: one place, one angle, and the facts a script can give."""
        say("ATTACK %s from the angle '%s'" % (u["id"], angle),
            "  %s, lines %d to %d" % (u["file"], u["from"], u["to"]) if u["to"] else "  %s, module %s" % (u["file"], u["module"]),
            "  %s: %s" % (angle, ANGLES[angle]))
        regs = {}
        for p in u["parts"]:
            for w in p.writes:
                regs.setdefault(w["to"], []).append(w)
        for r, ws in regs.items():
            say("  %s is written when" % r)
            for w in ws:
                say("    line %-4d %s%s" % (w["line"], "[reset] " if w["reset"] else "", w["when"][:150]))
        if angle in ("collision", "order", "interrupted"):
            pairs = [alt[2] for p in u["parts"] for s in p.sites for alt in s.alts if alt[0] == "priority"]
            if pairs:
                say("  who wins today, when both are true in the same cycle:")
                for t in pairs[:8]:
                    say("    " + t.replace(" before ", "   wins over   ").replace(" after ", "   wins over   ")[:170])
        if weak:
            say("  %d injected fault(s) here go unnoticed: the environment is weak on this logic" % weak)
        for h in self.board().get((u["id"], angle), []):
            say("  already hunted by %s on %s: %s" % (h["by"], h["date"], h["result"]))

    def log(self, h):
        """Records a hunt. A hypothesis refuted by simulation must cite runs that really finished."""
        for k in ("unit", "angle", "by", "hypotheses"):
            if not h.get(k):
                raise Stop("the hunt needs '%s'" % k)
        u = [x for x in self.units() if x["id"] == h["unit"]]
        if not u:
            raise Stop("unknown unit %s. 'argos hunt list' shows them" % h["unit"])
        if h["angle"] not in ANGLES:
            raise Stop("unknown angle %s. Use one of: %s" % (h["angle"], ", ".join(ANGLES)))
        for i, y in enumerate(h["hypotheses"], 1):
            if not y.get("says") or y.get("result") not in ("bug", "refuted", "open"):
                raise Stop('hypothesis %d needs "says" and "result": bug, refuted or open' % i)
            if y["result"] == "bug" and not str(y.get("bug", "")).startswith("BUG-"):
                raise Stop("hypothesis %d is a bug: record it first with 'argos claim', then give its id in \"bug\"" % i)
            if y["result"] == "bug":
                self.led.find("bugs", y["bug"])
            if y["result"] == "refuted":
                if y.get("runs"):
                    for r in y["runs"]:
                        p = os.path.join(self.cfg.work, "runs", r.replace("/", "."), "result.json")
                        if not os.path.exists(p):
                            raise Stop("hypothesis %d: run %s does not exist. Use test/seed of an 'argos run'" % (i, r))
                        if json.load(open(p))["status"] not in ("pass", "fail"):
                            raise Stop("hypothesis %d: run %s gave no verdict, it refutes nothing" % (i, r))
                    y["how"] = "simulation"
                elif len(str(y.get("why", "")).split()) >= 8:
                    y["how"] = "reading"
                else:
                    raise Stop("hypothesis %d: refuted needs \"runs\", or a \"why\" that quotes the lines that prevent it" % i)
        kinds = [y["result"] for y in h["hypotheses"]]
        h.update({"id": self.led.next_id("hunts", "HUNT"), "date": today(),
                  "result": "bug" if "bug" in kinds else "open" if "open" in kinds else "nothing found"})
        self.led.add("hunts", h)
        return h

    def undecided(self):
        """Suspicions left open by a hunter, until somebody closes them."""
        return [(h, i, y) for h in self.led.load("hunts") for i, y in enumerate(h["hypotheses"], 1)
                if y["result"] == "open" and not y.get("closed")]

    def close(self, ident, n, why):
        h = self.led.find("hunts", ident)
        if not 1 <= n <= len(h["hypotheses"]) or h["hypotheses"][n - 1]["result"] != "open":
            raise Stop("%s has no open hypothesis %d" % (ident, n))
        if len(why.split()) < 5:
            raise Stop("say how it was decided: the check that was added, the bug that was claimed, or the question")
        h["hypotheses"][n - 1]["closed"] = why
        self.led.update("hunts", ident, hypotheses=h["hypotheses"])

    def coverage(self):
        done = self.board()
        cells = [(u["id"], a) for u in self.units() for a in u["angles"]]
        return {"cells": len(cells), "once": len([c for c in cells if done.get(c)]),
                "twice": len([c for c in cells if len(set(h["by"] for h in done.get(c, []))) > 1])}
