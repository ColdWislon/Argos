"""Injected faults: small, plausible mistakes made on a copy of the RTL, one at a time.

Every fault is written into the same copy and switched on at run time, so one build serves hundreds of them.
Two copies are generated:
  screen   nothing is changed, but each fault reports the runs in which it would have changed a value
  live     +ARGOS_FAULT=<n> switches fault n on. With +ARGOS_FIRST_ERROR the run stops as soon as a check complains"""
import difflib
import hashlib
import re

from .svread import PLAIN, Expr, Reader, Unreadable

# kind -> what a designer would have done wrong. The temporal kinds are reported on their own.
KINDS = {
    "priority": "two events in the same cycle: the wrong one wins",
    "late": "an event is seen one cycle late",
    "stale": "the value of the previous update is used",
    "stretched": "an event is taken for two cycles instead of one",
    "back-to-back": "the second of two events in a row is lost",
    "missed-update": "a register is not updated",
    "missed-case": "one case does nothing",
    "missing-reset": "a register is not reset",
    "missing-term": "a condition forgets one of its terms",
    "never": "a condition is never true",
    "always": "a condition is always true",
    "and-or": "and / or confused",
    "compare": "wrong comparison",
    "off-by-one": "off by one",
    "arith": "add / subtract confused",
    "constant": "wrong constant",
    "wrong-bit": "one bit of a value is wrong",
    "wrong-signal": "a neighbouring signal is used instead",
    "wrong-state": "wrong state or wrong named constant",
    "branches": "wrong branch of a ?:",
    "invert": "an inversion is missing",
}
TEMPORAL = ("priority", "late", "stale", "stretched", "back-to-back")
# how often each kind is drawn when the pool is larger than the sample
WEIGHT = {"priority": 5, "late": 4, "stale": 4, "stretched": 4, "back-to-back": 4, "wrong-bit": 1, "missed-update": 3, "missed-case": 3, "missing-term": 3,
          "missing-reset": 2, "compare": 2, "off-by-one": 3, "wrong-signal": 2, "wrong-state": 2, "constant": 1,
          "and-or": 1, "arith": 1, "branches": 1, "invert": 1, "never": 1, "always": 2}

_CMP = {"==": ["!="], "!=": ["=="], "===": ["!=="], "!==": ["==="], "<": ["<=", ">="], "<=": ["<", ">"],
        ">": [">=", "<="], ">=": [">", "<"]}
_SWAP = {"&&": "||", "||": "&&", "&": "|", "|": "&", "+": "-", "-": "+", "<<": ">>", ">>": "<<"}


class Fault(object):
    __slots__ = ("key", "num", "file", "module", "line", "kind", "old", "new", "unit", "site")

    def public(self):
        return {k: getattr(self, k) for k in ("key", "num", "file", "module", "line", "kind", "old", "new", "unit")}


class Site(object):
    """A place in the source where faults can be made."""

    def __init__(self, how, a, b, line, unit):
        self.how, self.a, self.b, self.line, self.unit = how, a, b, line, unit     # offsets in the text
        self.flat = None
        self.alts = []                   # (kind, new text, old text shown, fault, helper)


def bump(num, delta):
    """'8'd12' + 1 -> "8'd13", same base and size. None when it makes no sense."""
    m = re.match(r"^((?:\d[\d_]*)?)\s*'([sS]?)([bodhBODH])\s*([0-9a-fA-F_]+)$", num)
    if m:
        size, sg, base, digits = m.groups()
        radix = {"b": 2, "o": 8, "d": 10, "h": 16}[base.lower()]
        try:
            v = int(digits.replace("_", ""), radix) + delta
        except ValueError:
            return None
        if size:
            top = 1 << int(size.replace("_", ""))
            if top == 2 and v not in (0, 1):
                v %= 2
            if not 0 <= v < top:
                return None
        if v < 0:
            return None
        text = {2: "{:b}", 8: "{:o}", 10: "{:d}", 16: "{:X}"}[radix].format(v)
        return "%s'%s%s%s" % (size, sg, base, text)
    if re.match(r"^\d+$", num):
        v = int(num) + delta
        return str(v) if v >= 0 else None
    return {"'0": "'1", "'1": "'0"}.get(num) if delta == 1 else None


def connections(r, a, ports):
    """{port: names of the nets connected to it} for the instance whose list of connections starts at token a."""
    out, i, e, n, t = {}, a + 1, r.match(a), 0, r.t
    while i < e:
        k = min(e, r._comma(i, e))
        if t[i].t == "." and t[i + 1].t != "*":
            names = [x.t for x in t[i + 3:k - 1] if x.k == "id"] if t[i + 2].t == "(" else [t[i + 1].t]
            out[t[i + 1].t] = names
        elif t[i].t.startswith("."):                             # .* connects every port to the net of the same name
            for p in ports:
                out.setdefault(p["name"], [p["name"]])
        elif n < len(ports):
            out[ports[n]["name"]] = [x.t for x in t[i:k] if x.k == "id"]
        i, n = k + 1, n + 1
    return out


def edges(readers):
    """module -> the signals whose edge starts something: clocks, asynchronous resets, enables of latches, and what makes
    them through logic, followed through the hierarchy. On these a change matters even when it lasts no time."""
    mods, out = {}, {}
    for r in readers:
        for m in r.modules:
            mods[m.name], s = (r, m), out.setdefault(m.name, set())
            for u in m.units:
                t = r.t
                if u.head:
                    s |= set(t[i + 1].t for i in range(u.head[0], u.head[1]) if t[i].t in ("posedge", "negedge"))
                if u.kind == "always_latch" and u.stmts and u.stmts[0] is not None:
                    x = u.stmts[0]
                    while x.k == "block" and x.body:
                        x = x.body[0]
                    if x.k == "if":
                        s |= set(t[i].t for i in range(x.cond[0], x.cond[1] + 1) if t[i].k == "id")
    moved = True
    while moved:
        moved = False
        for name, (r, m) in mods.items():
            new = set()
            for u in m.units:
                if u.kind in ("assign", "always_comb", "always") and not (u.head and any(r.t[i].t in ("posedge", "negedge") for i in range(u.head[0], u.head[1]))):
                    if out[name] & written(r, u):
                        new |= set(r.t[i].t for i in range(u.a, u.b + 1) if r.t[i].k == "id" and r.t[i].t in m.names)
            for kind, a in m.wired:
                if kind not in mods:
                    continue
                child = mods[kind][1]
                try:
                    wires = connections(r, a, child.ports)
                except (Unreadable, IndexError):
                    continue
                for p in child.ports:
                    nets = wires.get(p["name"], [])
                    if p["name"] in out[kind]:
                        new |= set(nets)
                    if p["dir"] != "input" and out[name] & set(nets) and p["name"] not in out[kind]:
                        out[kind].add(p["name"])
                        moved = True
            if new - out[name]:
                out[name] |= new
                moved = True
    return out


def written(r, u):
    """The names that a process writes."""
    out = set()

    def visit(s):
        if s is None:
            return
        if s.k == "assign":
            a, b = s.lhs
            out.update([r.t[i].t for i in range(a, b + 1) if r.t[i].k == "id"] if r.t[a].t == "{" else [r.t[a].t])
        for x in (s.body if isinstance(s.body, list) else [s.body]) + [s.other] + [i[1] for i in (s.items or [])]:
            visit(x)
    for s in u.stmts:
        visit(s)
    return out


class Maker(object):
    """A mutation that is switched off must be silent: not one event more in the copy than in the design, not even one that
    lasts no time. So a combinational process never reads a signal that it did not read before, unless its mutation is on,
    and the logic that makes a clock or an asynchronous reset (sharp, see edges) is left alone."""

    def __init__(self, path, text, defines=(), sharp=None):
        self.path, self.text, self.sharp = path, text, sharp or {}
        self.r = Reader(text, defines)
        self.sites, self.units, self.helpers = [], [], {}
        for m in self.r.modules:
            self._module(m)

    # -- helpers on tokens
    def flat(self, a, b):
        """Tokens a..b on one line, without comments."""
        out, t = [], self.r.t
        for i in range(a, b + 1):
            if i > a and t[i].a != t[i - 1].b:
                out.append(" ")
            out.append(t[i].t.replace("\n", " "))
        return "".join(out)

    def ids(self, a, b):
        t = self.r.t
        return [t[i].t for i in range(a, b + 1) if t[i].k == "id" and (i == 0 or t[i - 1].t not in (".", "::"))]

    def _module(self, m):
        r = self.r
        self.m = m
        self.clocks, regs = set(), set()
        for u in m.units:
            if u.head:
                self.clocks |= set(x for x in self.ids(*u.head) if x not in ("posedge", "negedge", "or", "iff"))
                if self._clock(u):
                    for s in u.stmts:
                        regs |= set(self._written(s))
        clocks = set(filter(None, (self._clock(u) for u in m.units)))
        self.clock = clocks.pop() if len(clocks) == 1 else None                 # the only clock of this module
        # a swapped signal taken from these cannot create a combinational loop
        self.safe = regs | set(p["name"] for p in m.ports if p["dir"] == "input")
        for u in m.units:
            u.file, u.writes, u.conds, u.sites = self.path, [], [], []
            self.u = u
            self.clk = self._clock(u)
            if u.kind == "function" and self._is_constant_function(m, u.name):
                self.r.skipped.append((r.line(u.a), "function %s is used in a constant" % u.name))
                continue
            if not self.clk and u.kind != "function" and self.sharp.get(m.name, set()) & written(r, u):
                self.r.skipped.append((r.line(u.a), "it drives a clock, an asynchronous reset or a latch"))
                continue
            for s in u.stmts:
                self._stmt(s, [], first=True)
            for x in u.sites:
                self._silence(x)
            self.units.append(u)

    def _silence(self, x):
        """Marks what would make a combinational process read a new signal: ('wire', name, text with \1 in its place) or
        ('shadow',). It goes through a wire that does not move while the mutation is off, see render."""
        for alt in x.alts:
            near = alt.pop() if len(alt) > 5 else None
            alt.append(None)
            if self.clk or x.how == "wrap":
                continue
            u = self.u
            if near and near[0] not in set(self.ids(*x.span) if u.kind == "assign" else self.ids(u.a, u.b)):
                alt[5] = ("wire",) + near
            elif alt[1] is None:
                alt[5] = ("shadow",)
            if alt[5] and (u.kind == "function" or not self._module_level(*x.span)):
                alt[0] = None                                    # it cannot be moved out of the process
        x.alts = [alt for alt in x.alts if alt[0]]

    def _is_constant_function(self, m, name):
        body = re.sub(r"//[^\n]*|/\*.*?\*/", " ", self.text, flags=re.S)
        n = re.escape(name)
        return bool(re.search(r"\b(localparam|parameter)\b[^;]*\b%s\s*\(" % n, body) or
                    re.search(r"\[[^\]\n]*\b%s\s*\([^\]\n]*:" % n, body))

    def _clock(self, u):
        if not u.head:
            return None
        t = self.r.t
        for i in range(u.head[0], u.head[1] + 1):
            if t[i].t in ("posedge", "negedge"):
                return "%s %s" % (t[i].t, t[i + 1].t)
        return None

    def _written(self, s):
        if s is None:
            return
        if s.k == "assign":
            t = self.r.t[s.lhs[0]]
            if t.t == "{":
                for x in self.ids(*s.lhs):
                    yield x
            else:
                yield t.t
        for x in (s.body if isinstance(s.body, list) else [s.body]) + [s.other] + [i[1] for i in (s.items or [])]:
            for y in self._written(x):
                yield y

    def _is_reset(self, s):
        """The first if of a clocked block that only looks at a reset."""
        ids = set(self.ids(*s.cond))
        edges = set(self.ids(*self.u.head)) if self.u.head else set()
        clk = self.clk.split()[1] if self.clk else None
        return bool(ids) and all((x in edges and x != clk) or re.search(r"rst|reset", x, re.I) for x in ids)

    # -- statements
    def _stmt(self, s, path, first=False, reset=False):
        if s is None or s.k in ("null", "opaque"):
            return
        if s.k == "block":
            before = None
            for x in s.body:
                self._stmt(x, path, first and x is s.body[0], reset)
                self._collision(before, x)
                before = x if x.k == "if" and x.other is None else None
        elif s.k == "if":
            if first and self.clk and self._is_reset(s):
                self._stmt(s.body, path, reset=True)
                self._stmt(s.other, path)
                return
            text = self.flat(*s.cond)
            if not reset:
                nxt = s.other if s.other is not None and s.other.k == "if" else None
                self._cond(s, nxt)
            self.u.conds.append(text)
            self._stmt(s.body, path + [text], reset=reset)
            self._stmt(s.other, path + ["!(%s)" % text], reset=reset)
        elif s.k == "case":
            for lab, body in s.items:
                name = self.flat(*lab) if lab else "default"
                if body.k == "block" and len(body.body) > 1 and not reset:
                    self._wrap(body, "missed-case", name + ": ...")
                self._stmt(body, path + ["%s == %s" % (self.flat(*s.cond), name)], reset=reset)
        elif s.k == "loop":
            self._stmt(s.body, path, reset=reset)
        elif s.k == "assign":
            self._assign(s, path, reset)
        elif s.k == "return":
            self._rhs(s.rhs, s, reset)

    def _site(self, how, a, b):
        x = Site(how, self.r.t[a].a, self.r.t[b].b, self.r.line(a), self.u)
        x.span = (a, b)
        self.sites.append(x)
        self.u.sites.append(x)
        return x

    def _wrap(self, s, kind, shown, test=None):
        x = self._site("wrap", s.a, s.b)
        x.alts.append([kind, "", shown, None, test])

    def _cond(self, s, nxt):
        a, b = s.cond
        x = self._site("cond", a, b)
        x.flat = self.flat(a, b)
        x.alts += [[k, new, old, None, None, near] for k, new, old, near in self._mutate(a, b, True)]
        x.alts.append(["never", "1'b0", x.flat, None, None])
        if nxt is not None and not self._exclusive(s.cond, nxt.cond):
            other = self.flat(*nxt.cond)
            x.alts.append(["priority", "(%s) && !(%s)" % (x.flat, other), "%s before %s" % (x.flat, other), None, None])
        if self.clk and self.u.kind != "function" and self._module_level(a, b):
            self._in_time(x, self.clk)

    @staticmethod
    def _in_time(x, clock):
        """The same event, one cycle late, one cycle too long, or lost when it follows another one."""
        for k in ("late", "stretched", "back-to-back"):
            x.alts.append([k, None, x.flat, None, clock])

    def _module_level(self, a, b, module=None):
        return all(i in (module or self.m).names for i in self.ids(a, b) if not i.startswith("$")) and self.ids(a, b)

    def _collision(self, one, two):
        """if (a) x <= ..; if (b) x <= ..;  the last one wins: let the first one win instead."""
        if one is None or two is None or two.k != "if":
            return
        if set(self._written(one)) & set(self._written(two)) and not self._exclusive(one.cond, two.cond):
            for x in self.u.sites:
                if x.how == "cond" and x.a == self.r.t[two.cond[0]].a:
                    first = self.flat(*one.cond)
                    x.alts.append(["priority", "(%s) && !(%s)" % (x.flat, first),
                                   "%s after %s" % (x.flat, first), None, None])

    def _exclusive(self, c1, c2):
        """a == 1 and a == 2 cannot collide."""
        def eqs(c):
            out = {}
            try:
                for e in self.r.expr(c).walk():
                    if e.k == "bin" and e.op in ("==", "==="):
                        out[self.flat(e.c[0].a, e.c[0].b)] = self.flat(e.c[1].a, e.c[1].b)
            except (Unreadable, IndexError):
                pass
            return out
        x, y = eqs(c1), eqs(c2)
        return any(k in y and y[k] != v for k, v in x.items())

    def _assign(self, s, path, reset):
        lhs = self.flat(*s.lhs)
        name = self.r.t[s.lhs[0]].t
        self.u.writes.append({"to": lhs, "when": " && ".join(path) or "always", "line": self.r.line(s.a),
                              "reset": reset})
        if self.u.kind == "assign" and self.r.t[self.u.a].t != "assign":        # wire x = expr;
            self._rhs(s.rhs, s, reset)
            return
        simple = s.op in ("=", "<=")
        if self.u.kind != "assign" and simple:
            self._wrap(s, "missing-reset" if reset else "missed-update", "%s %s %s" % (lhs, s.op, self.flat(*s.rhs)),
                       None if name == "{" else "((%s) | 128'd0) !== ((%s) | 128'd0)" % (lhs, self.flat(*s.rhs)))
        x = self._rhs(s.rhs, s, reset)
        d = self.m.names.get(name) or {}
        plain = d.get("type") in PLAIN and not d.get("signed") and s.lhs[0] == s.lhs[1]
        if x is not None and plain and self.ids(*s.rhs) and simple and not reset:
            if d.get("packed") and not d.get("unpacked"):
                bit = int(hashlib.sha1((self.m.name + lhs + x.flat).encode()).hexdigest()[:4], 16) % 64
                x.alts.append(["wrong-bit", "(%s) ^ (1 << (%d %% $bits(%s)))" % (x.flat, bit, name), x.flat, None, None])
            elif self.u.kind == "assign" and self.clock and not d.get("packed") and self._module_level(*s.rhs):
                self._in_time(x, self.clock)
        if (x is not None and not reset and s.op == "<=" and self.ids(*s.rhs) and d.get("type") in PLAIN and
                not d.get("signed") and
                self.u.kind != "function" and self._module_level(*s.rhs)):
            x.alts.append(["stale", None, x.flat, None, "update"])

    def _rhs(self, rng, s, reset):
        a, b = rng
        if b < a:
            return None
        x = self._site("rhs", a, b)
        x.flat = self.flat(a, b)
        x.alts += [[k, new, old, None, None, near] for k, new, old, near in self._mutate(a, b, False)]
        return x

    # -- expressions
    def _mutate(self, a, b, cond):
        try:
            e = Expr(self.r.t, a, b + 1).parse()
        except (Unreadable, IndexError) as why:
            self.r.skipped.append((self.r.line(a), "expression: %s" % why))
            return []
        out, seen, t = [], set(), self.r.t
        signed = any((self.m.names.get(i) or {}).get("signed") for i in self.ids(a, b)) or \
            any(t[i].t in ("$signed", "signed", ">>>", "<<<") for i in range(a, b + 1))

        def whole(n, new):
            left = self.flat(a, n.a - 1) if n.a > a else ""
            right = self.flat(n.b + 1, b) if n.b < b else ""
            sep = lambda i, j: " " if t[i].b != t[j].a else ""
            return left + (sep(n.a - 1, n.a) if left else "") + new + (sep(n.b, n.b + 1) if right else "") + right

        def put(kind, n, new, old=None):
            if new is None:
                return
            text = whole(n, new)
            if text not in seen:
                seen.add(text)
                out.append((kind, text, old or self.flat(n.a, n.b), (new, whole(n, "\1")) if kind == "wrong-signal" else None))

        def txt(n):
            return self.flat(n.a, n.b)

        def strip(n):
            while n.k == "paren":
                n = n.c[0]
            return n

        def visit(n, inside_select=False, depth=0):
            if n.k == "bin":
                l, r, op = n.c[0], n.c[1], n.op
                if op in ("&&", "||"):
                    put("missing-term", n, txt(l), "%s %s ..." % ("...", txt(r)) if False else txt(r))
                    put("missing-term", n, txt(r), txt(l))
                    put("and-or", n, "%s %s %s" % (txt(l), _SWAP[op], txt(r)))
                elif op in ("&", "|"):
                    if op == "|":                                   # (a & ~clear) | set
                        q = strip(l)
                        if q.k == "bin" and q.op == "&":
                            for i in (0, 1):
                                if q.c[i].k == "un" and q.c[i].op in ("~", "!"):
                                    put("priority", n, "((%s | %s) & %s)" % (txt(q.c[1 - i]), txt(r), txt(q.c[i])),
                                        "set wins over clear in %s" % txt(n))
                    put("missing-term", n, txt(l), txt(r))
                    put("missing-term", n, txt(r), txt(l))
                    put("and-or", n, "%s %s %s" % (txt(l), _SWAP[op], txt(r)))
                elif op in _CMP:
                    for o in _CMP[op]:
                        put("compare", n, "%s %s %s" % (txt(l), o, txt(r)))
                    if r.k == "num" and not signed:
                        for d in (1, -1):
                            v = bump(txt(r), d)
                            if v:
                                put("off-by-one", r, v)
                elif op in ("+", "-"):
                    if strip(r).k == "num" or strip(r).k == "cast":
                        put("off-by-one", n, txt(l))
                        if r.k == "num" and not signed:
                            put("off-by-one", r, bump(txt(r), 1))
                    else:
                        put("arith", n, "%s %s %s" % (txt(l), _SWAP[op], txt(r)))
                        put("missing-term", n, txt(l), txt(r))
                elif op in ("<<", ">>") and not signed:
                    put("arith", n, "%s %s %s" % (txt(l), _SWAP[op], txt(r)))
                for c in n.c:
                    visit(c, inside_select, depth + 1)
                return
            if n.k == "un":
                if n.op in ("!", "~"):
                    put("invert", n, txt(n.c[0]))
                elif n.op == "&":
                    put("and-or", n, "(|%s)" % txt(n.c[0]))
                elif n.op == "|":
                    put("and-or", n, "(&%s)" % txt(n.c[0]))
                visit(n.c[0], inside_select, depth + 1)
                return
            if n.k == "tern":
                put("branches", n, "%s ? %s : %s" % (txt(n.c[0]), txt(n.c[2]), txt(n.c[1])))
                put("never", n.c[0], "1'b0")
                put("always", n.c[0], "1'b1")
                for c in n.c:
                    visit(c, inside_select, depth + 1)
                return
            if n.k in ("paren", "concat"):
                for c in n.c:
                    visit(c, inside_select, depth + 1)
                return
            if n.k == "sel":
                if n.op == "bit" and len(n.c) > 1:
                    i = n.c[1]
                    if i.k == "num" and re.match(r"^\d+$", txt(i)) and int(txt(i)) > 0:
                        put("off-by-one", i, str(int(txt(i)) - 1))
                    else:
                        visit(i, True, depth + 1)
                self._names(n.c[0], put)
                return
            if n.k == "num" and not inside_select and not signed:
                put("constant", n, bump(txt(n), 1) or bump(txt(n), -1))
                return
            if n.k == "id":
                self._names(n, put)

        visit(e)
        if cond and e.k in ("id", "sel", "un", "call"):
            put("always", e, "1'b1")
        return out

    def _names(self, n, put):
        if n.k != "id" or n.a != n.b:
            return
        name = self.r.t[n.a].t
        for group in self.r.enums:
            if name in group and len(group) > 1:
                put("wrong-state", n, group[(group.index(name) + 1) % len(group)])
                return
        d = self.m.names.get(name)
        if not d or name in self.clocks:
            return
        if d["kind"] == "param":                                  # another constant of the same family
            fam = [k for k, v in self.m.names.items() if v["kind"] == "param" and k != name and "_" in name and
                   k.split("_")[0] == name.split("_")[0]]
            if fam:
                put("wrong-state", n, difflib.get_close_matches(name, fam, 1, 0)[0])
            return
        if d.get("type") not in PLAIN or d.get("unpacked"):
            return
        like = [k for k, v in self.m.names.items()
                if k != name and k in self.safe and k not in self.clocks and v.get("type") in PLAIN and
                not v.get("unpacked") and v.get("packed", "") == d.get("packed", "") and
                bool(v.get("signed")) == bool(d.get("signed"))]
        for best in difflib.get_close_matches(name, like, 2, 0.45):
            put("wrong-signal", n, best)

    # -- the list of faults
    def faults(self):
        out, count = [], {}
        for s in self.sites:
            for alt in s.alts:
                kind, new, old = alt[0], alt[1], alt[2]
                f = Fault()
                f.file, f.module, f.line, f.kind, f.site = self.path, s.unit.module.name, s.line, kind, (s, alt)
                f.unit = "%s:%d" % (s.unit.module.name, self.r.line(s.unit.a))
                f.old = old
                f.new = {"missed-update": "(not done)", "missing-reset": "(not reset)", "missed-case": "(does nothing)",
                         "late": "(one cycle later)", "stale": "(previous value)", "stretched": "(one cycle longer)",
                         "back-to-back": "(only the first of a series)"}.get(kind, new)
                whole = s.flat or old
                base = "|".join((f.module, s.how, kind, whole, str(new), old))
                count[base] = count.get(base, 0) + 1
                f.key = "F" + hashlib.sha1((base + "#%d" % count[base]).encode()).hexdigest()[:6]
                alt[3] = f
                out.append(f)
        return out

    # -- the instrumented copy. Never adds a line, so messages still point at the original lines.
    def render(self, chosen, screen):
        """chosen: the faults to write, each with its number."""
        nums = dict((id(f), f.num) for f in chosen)
        cuts, before_unit = [], {}

        def test(n, differs):
            if screen:
                return "argos_mut_pkg::seen(%d, %s)" % (n, differs)
            return "(argos_mut_pkg::id == %d)" % n

        for s in self.sites:
            live = [alt for alt in s.alts if alt[3] is not None and id(alt[3]) in nums]
            if not live:
                continue
            if s.how == "wrap":
                n = nums[id(live[0][3])]
                cuts.append((s.a, s.a, 0, "begin if (!%s) " % test(n, live[0][4] or "1'b1")))
                cuts.append((s.b, s.b, 1, " end"))
                continue
            text, after = "", ""
            for kind, new, old, f, helper, apart in live:
                n, decl = nums[id(f)], ""
                on = "" if screen else "if (argos_mut_pkg::id == %d) " % n                   # nothing moves while it is off
                if kind in TEMPORAL and new is None:
                    sh = "argos_sh_%d" % n
                    decl = "logic [$bits(%s)-1:0] %s; " % (s.flat, sh)
                    if kind == "stale":
                        after += " %s%s <= %s;" % (on, sh, s.flat)
                    else:
                        decl += "always @(%s) %s%s <= %s; " % (helper, on, sh, s.flat)
                    new = {"stretched": "(%s) || (|%s)" % (s.flat, sh), "back-to-back": "(%s) && !(|%s)" % (s.flat, sh)}.get(kind, sh)
                elif apart and not screen:
                    decl = "wire [$bits(%s)-1:0] argos_in_%d; assign argos_in_%d = (argos_mut_pkg::id == %d) ? %s : {$bits(%s){1'b0}}; " % (
                        apart[1], n, n, n, apart[1], apart[1])
                    new = apart[2].replace("\1", "argos_in_%d" % n)
                differs = "((%s) | 128'd0) !== ((%s) | 128'd0)" % (new, s.flat)
                if screen and (apart or s.unit.kind == "assign" and self._module_level(*s.span, module=s.unit.module)):
                    # watched from outside: the process itself stays as it is
                    decl += "wire argos_ob_%d; assign argos_ob_%d = %s; " % (n, n, test(n, differs))
                else:
                    text += "%s ? (%s) : " % (test(n, differs), new)
                if decl:
                    before_unit.setdefault(id(s.unit), [s.unit, ""])[1] += decl
            if text:
                cuts.append((s.a, s.b, 0, "(" + text + "(" + self.text[s.a:s.b] + "))"))
            if after:                                              # the shadow register follows the assignment
                semi = self.text.index(";", s.b) + 1
                cuts.append((semi, semi, 0, after + " end"))
                start = self._stmt_start(s)
                cuts.append((start, start, 0, "begin "))
        for u, decl in before_unit.values():
            a = self.r.t[u.a].a
            cuts.append((a, a, -1, decl))
        out, pos = [], 0
        for a, b, _, new in sorted(cuts, key=lambda c: (c[0], c[1], c[2])):
            out.append(self.text[pos:a])
            out.append(new)
            pos = b
        out.append(self.text[pos:])
        return "".join(out)

    def _stmt_start(self, s):
        """Offset of the first token of the assignment that holds this right-hand side."""
        for x in s.unit.sites:
            if x.how == "wrap" and x.a <= s.a and x.b >= s.b and self.text[x.a:s.a].count(";") == 0 and \
                    not self.text[x.a:x.a + 5] == "begin":
                return x.a
        raise Unreadable("assignment not found")
