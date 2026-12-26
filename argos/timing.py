"""Crossing events in time.

Verifying a configuration or an event once is not enough: bugs hide in what happens just before, just after and in
the same cycle. A crossing is an ordered pair of events and a distance:  a=b  same cycle,  a>b:1  b one cycle after a,
a>b:2,  a>b:3-5. The environment counts them at the pins. This module says which ones are still missing."""
import fnmatch
import hashlib
from itertools import combinations, permutations
import os
import re

from .cfg import Stop
from .ledger import Ledger
from .sim import read_evidence

SPANS = ("1", "2", "3-5")


class Evidence(object):
    """The evidence of many runs, added up."""

    def __init__(self):
        self.checks, self.cells, self.cell_runs = {}, {}, {}
        self.req_cell, self.req_cfg, self.state, self.moves, self.applied = {}, {}, {}, {}, {}
        self.runs, self.cycles = 0, 0

    def add(self, path):
        ev = read_evidence(path) if isinstance(path, str) else path
        if not ev:
            return False
        self.runs += 1
        self.cycles += ev["N"]
        for r, c, n, bad in ev["C"]:
            x = self.checks.setdefault(r, {}).setdefault(c, [0, 0])
            x[0] += int(n)
            x[1] += int(bad)
        for c, n in ev["X"]:
            self.cells[c] = self.cells.get(c, 0) + int(n)
            self.cell_runs[c] = self.cell_runs.get(c, 0) + 1
        for r, c, n in ev["R"]:
            x = self.req_cell.setdefault(r, {})
            x[c] = x.get(c, 0) + int(n)
        for r, g, n in ev["G"]:
            x = self.req_cfg.setdefault(r, {})
            x[g] = x.get(g, 0) + int(n)
        for name, key in (("state", "S"), ("moves", "T"), ("applied", "A")):
            x = getattr(self, name)
            for k, n in ev[key]:
                x[k] = x.get(k, 0) + int(n)
        return True

    def dump(self):
        return dict((k, getattr(self, k)) for k in ("checks", "cells", "cell_runs", "req_cell", "req_cfg", "state",
                                                     "moves", "applied", "runs", "cycles"))

    @classmethod
    def load(cls, d):
        e = cls()
        e.__dict__.update(d)
        return e


def same(a, b):
    return "%s=%s" % ((a, b) if a < b else (b, a))


def split(cell):
    """Return all participating events followed by the distance, including '=' for triples."""
    if "=" in cell:
        return tuple(cell.split("=")) + ("=",)
    a, rest = cell.split(">")
    b, s = rest.split(":")
    return a, b, s


class Crossings(object):
    def __init__(self, cfg):
        self.cfg, self.led = cfg, Ledger(cfg)
        self.e = self.led.events()
        self.events, self.states = self.e["events"], self.e["states"]
        self.ports = self.e.get("ports", {})
        if cfg.get("crossings", "triples", "no").lower() not in ("yes", "true", "1", "on", "no", "false", "0", "off"):
            raise Stop("[crossings] triples must be yes or no")
        self.triples = cfg.flag("crossings", "triples")
        self.need = cfg.num("crossings", "min_hits", 3)
        self.need_runs = cfg.num("crossings", "min_runs", 2)

    def validate(self, e):
        bad = []
        for n, v in e.get("events", {}).items():
            if not re.match(r"^\w+$", n):
                bad.append("event name '%s': letters, digits and _ only" % n)
            if not isinstance(v, dict) or not v.get("says"):
                bad.append('event %s needs {"says": "what is seen at the pins", "port": "..."}' % n)
            elif v.get("port") and v["port"] not in e.get("ports", {}):
                bad.append("event %s: port %s is not declared" % (n, v["port"]))
            elif v.get("of") and v["of"] not in e["events"]:
                bad.append("event %s: unknown event '%s'" % (n, v["of"]))
        for n, v in e.get("ports", {}).items():
            if not isinstance(v, dict) or not isinstance(v.get("gap"), int) or not v.get("why"):
                bad.append('port %s needs {"gap": cycles between two of its events, "why": "..."}' % n)
        for n, v in e.get("states", {}).items():
            if not isinstance(v, list) or len(v) < 2:
                bad.append("state %s needs the list of its values" % n)
        for x in e.get("impossible", []):
            if not x.get("cells") or len(str(x.get("why", "")).split()) < 3:
                bad.append('each "impossible" needs {"cells": "pattern", "why": "...", "clause": "..."}')
            for p in str(x.get("cells", "")).split():
                if not re.match(r"^[\w@*?]+((?:=[\w@*?]+){1,2}|>[\w@*?]+(:(1|2|3-5|\*))?)$", p):
                    bad.append("cannot read the pattern %s. Examples: reset=*  reset>@apb:1  push>pop_empty:2" % p)
        return bad

    def port(self, n):
        v = self.events.get(n, {})
        return v.get("port") or (self.port(v["of"]) if v.get("of") else None)

    def why_not(self, a, b, span):
        """The declared reason why this crossing cannot happen, or None."""
        far = {"=": 0, "1": 1, "2": 2, "3-5": 5}[span]
        pa, pb = self.port(a), self.port(b)
        if pa and pa == pb:
            own = self.events[b].get("gap")                      # some events take longer to come than others
            if own and far < own:
                return "%s: %s" % (b, self.events[b].get("why") or self.ports[pa]["why"])
            if far < self.ports[pa]["gap"] and not (span == "=" and self.together(a, b)):
                return "%s: %s" % (pa, self.ports[pa]["why"])
        for x in self.e["impossible"]:
            for p in x["cells"].split():
                if self.match(p, a, b, span) or (span == "=" and self.match(p, b, a, span)):
                    return x["why"]
        return None

    def together(self, a, b):
        """Events that one single transfer can cause: a write to a register with several fields."""
        x, y = (self.events[n].get("transfer", "").split() for n in (a, b))
        return bool(set(x) & set(y))

    def match(self, pattern, a, b, span):
        """reset=*   reset>@apb:1   *>flush:3-5   where @apb stands for any event of this port"""
        m = re.match(r"^([\w@*?]+)([=>])([\w@*?]+)(?::([\d\-*]+))?$", pattern)
        if not m or (m.group(2) == "=") != (span == "="):
            return False

        def one(p, n):
            return self.port(n) == p[1:] if p.startswith("@") else fnmatch.fnmatchcase(n, p)
        return one(m.group(1), a) and one(m.group(3), b) and (span == "=" or fnmatch.fnmatchcase(span, m.group(4) or "*"))

    def wanted(self, names=None):
        """All the crossings between events (derived events are left out): cell -> reason when impossible."""
        base = sorted(n for n, v in self.events.items() if not v.get("of"))
        out = {}
        same_reasons = {(a, b): self.why_not(a, b, "=") for a, b in combinations(base, 2)}
        for a in base:
            for b in base:
                if names and a not in names and b not in names:
                    continue
                if a < b:
                    out[same(a, b)] = same_reasons[a, b]
                for s in SPANS:
                    out["%s>%s:%s" % (a, b, s)] = self.why_not(a, b, s)
        if self.triples:
            exclusions = [(pattern.split("="), rule["why"]) for rule in self.e["impossible"]
                          for pattern in rule["cells"].split() if pattern.count("=") == 2]
            for group in combinations(base, 3):
                if names and not any(n in names for n in group):
                    continue
                why = next((same_reasons[p] for p in combinations(group, 2) if same_reasons[p]), None)
                if not why:
                    for pattern, reason in exclusions:
                        if any(all(self.port(n) == p[1:] if p.startswith("@") else fnmatch.fnmatchcase(n, p)
                                   for n, p in zip(order, pattern)) for order in permutations(group)):
                            why = reason
                            break
                out["=".join(group)] = why
        return out

    def priorities(self, table, ev):
        """Unseen, high-risk targets first. Break ties with independent run and hit counts."""
        high = {n for r in self.led.load("requirements") if r.get("risk") == "high" for n in r.get("events", [])}

        def rank(cell):
            events = split(cell)[:-1]
            return (table[cell] != "missing", -len(high.intersection(events)), -len(events),
                    ev.cell_runs.get(cell, 0), ev.cells.get(cell, 0), cell)
        return sorted((k for k, v in table.items() if v in ("missing", "thin")), key=rank)

    def table(self, ev, names=None, req=None):
        """Status of each crossing: done, thin (seen, not enough), missing, impossible, wrong (declared impossible, seen).
        With req: only what was seen while this requirement was being verified counts."""
        out = {}
        seen = ev.req_cell.get(req, {}) if req else ev.cells
        for cell, why in self.wanted(names).items():
            n = seen.get(cell, 0)
            if why:
                out[cell] = "wrong" if ev.cells.get(cell, 0) else "impossible"
            elif n >= self.need and (req or ev.cell_runs.get(cell, 0) >= self.need_runs):
                out[cell] = "done"
            else:
                out[cell] = "thin" if n else "missing"
        return out

    def of_requirement(self, r, ev):
        names = set(r.get("events", []))
        if not names:
            return {}
        names |= set(self.events[n]["of"] for n in list(names) if n in self.events and self.events[n].get("of"))
        return self.table(ev, names, r["id"])


class Aims(object):
    """Lists of crossings that random traffic does not reach. Each list is kept in the ledger with the number of runs
    that aimed at it: from then on, these runs belong to every regression."""

    def __init__(self, cfg):
        self.dir, self.led = os.path.join(cfg.ledger, "aims"), Ledger(cfg)

    def write(self, cells):
        text = "\n".join(sorted(cells)) + "\n"
        ident = "A" + hashlib.sha1(text.encode()).hexdigest()[:6]
        os.makedirs(self.dir, exist_ok=True)
        with open(os.path.join(self.dir, ident + ".txt"), "w") as f:
            f.write(text)
        return ident

    @staticmethod
    def arg(ident):
        return "+ARGOS_WANT={ledger}/aims/%s.txt" % ident

    def by_hand(self, cfg, text):
        """'push=flush push>flush:1' typed by somebody who wants to see these crossings now."""
        cells, known = [], Crossings(cfg).events
        for c in re.split(r"[\s,]+", text.strip()):
            if re.fullmatch(r"\w+=\w+=\w+", c):
                group = sorted(c.split("="))
                if not cfg.flag("crossings", "triples"):
                    raise Stop("enable triples = yes in [crossings] before requesting a triple")
                if len(set(group)) != 3 or not all(n in known for n in group):
                    raise Stop("a triple needs three distinct declared events")
                cells.append("=".join(group))
                continue
            m = re.match(r"^(\w+)(?:=(\w+)|>(\w+):(1|2|3-5))$", c)
            if not m:
                raise Stop("cannot read the crossing '%s'. Examples: push=flush  push>flush:1  push>flush:3-5" % c)
            for e in (m.group(1), m.group(2) or m.group(3)):
                if e not in known:
                    raise Stop("unknown event %s. See: argos events list" % e)
            cells.append(same(m.group(1), m.group(2)) if m.group(2) else c)
        return self.arg(self.write(cells))

    def keep(self, ident, test, runs, cells):
        rows = [r for r in self.led.load("aims") if r["id"] != ident]
        self.led.save("aims", rows + [{"id": ident, "test": test, "runs": runs, "cells": cells}])

    def drop(self, ident):
        os.remove(os.path.join(self.dir, ident + ".txt"))

    def runs(self, turn):
        """The runs of one regression, each time with other seeds."""
        out = []
        for a in self.led.load("aims"):
            out += [(a["test"], 500000 + 1000 * turn + len(out) + i, self.arg(a["id"])) for i in range(a["runs"])]
        return out


def count(table):
    c = {"done": 0, "thin": 0, "missing": 0, "impossible": 0, "wrong": 0}
    for v in table.values():
        c[v] += 1
    c["possible"] = c["done"] + c["thin"] + c["missing"]
    return c


def merge(runs):
    e = Evidence()
    for r in runs:
        if r.status in ("pass", "fail"):
            e.add(os.path.join(r.dir, "evidence.txt"))
    return e
