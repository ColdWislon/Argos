"""A small SystemVerilog reader: just enough to find the logic of an RTL file.

It understands continuous assignments, always blocks and functions. What it does not understand it leaves
alone and reports, so nothing is skipped in silence. Positions are offsets in the original text."""
import re

_TOKEN = re.compile(r'''
   (?P<ws>\s+|//[^\n]*|/\*.*?\*/)
  |(?P<attr>\(\*(?!\s*\)).*?\*\))
  |(?P<str>"(?:\\.|[^"\\])*")
  |(?P<dir>`[A-Za-z_]\w*)
  |(?P<num>(?:\d[\d_]*\s*)?'[sS]?[bodhBODH]\s*[0-9a-fA-FxXzZ?_]+|'[01xXzZ](?!\w)|\d[\d_]*(?:\.\d[\d_]*)?(?:[eE][+-]?\d+)?(?:[munpf]?s\b)?)
  |(?P<id>\\\S+|\$?[A-Za-z_][\w$]*)
  |(?P<op><<<=|>>>=|<<=|>>=|===|!==|==\?|!=\?|<<<|>>>|->>|<->|\|->|\|=>|::|\+:|-:|\+\+|--|\+=|-=|\*=|/=|%=|&=|\|=|\^=
        |<<|>>|<=|>=|==|!=|&&|\|\||~&|~\||~\^|\^~|\*\*|->|=>|.)
''', re.X | re.S)

_LINE_DIRECTIVES = ("`include", "`timescale", "`default_nettype", "`undef", "`line", "`pragma", "`resetall",
                    "`celldefine", "`endcelldefine", "`begin_keywords", "`end_keywords", "`unconnected_drive",
                    "`nounconnected_drive")
_TYPES = {"logic", "reg", "bit", "wire", "tri", "int", "integer", "byte", "shortint", "longint", "genvar", "var",
          "wand", "wor", "uwire", "supply0", "supply1", "real", "time", "string", "event"}
PLAIN = {"logic", "reg", "bit", "wire", "tri", "uwire", "var"}      # types whose copies are safe to declare


class Tok(object):
    __slots__ = ("k", "t", "a", "b")

    def __init__(self, k, t, a, b):
        self.k, self.t, self.a, self.b = k, t, a, b

    def __repr__(self):
        return self.t


class Unreadable(Exception):
    pass


def lex(text, defines=()):
    """Tokens of the active code. Regions switched off by `ifdef are dropped."""
    out, stack, defs, i, n = [], [], set(defines), 0, len(text)

    def active():
        return all(s[0] for s in stack)

    while i < n:
        m = _TOKEN.match(text, i)
        k, t = m.lastgroup, m.group()
        a, i = i, m.end()
        if k in ("ws", "attr"):
            continue
        if k == "dir":
            word = re.compile(r"\s*([A-Za-z_]\w*)")
            if t in ("`ifdef", "`ifndef", "`elsif"):
                w = word.match(text, i)
                i = w.end()
                on = (w.group(1) in defs) != (t == "`ifndef")
                if t == "`elsif" and stack:
                    taken = stack[-1][1]
                    stack[-1] = [on and not taken, taken or on]
                else:
                    stack.append([on, on])
                continue
            if t == "`else":
                if stack:
                    stack[-1] = [not stack[-1][1], True]
                continue
            if t == "`endif":
                if stack:
                    stack.pop()
                continue
            if t == "`define" or t in _LINE_DIRECTIVES:
                if t == "`define" and active():
                    defs.add(word.match(text, i).group(1))
                while i < n:                                     # to the end of the line, with \ continuations
                    e = text.find("\n", i)
                    e = n if e < 0 else e
                    more = text[i:e].rstrip().endswith("\\")
                    i = e + 1 if more else e
                    if not more:
                        break
                continue
            j = re.compile(r"\s*\(").match(text, i)              # a macro call keeps its arguments
            if j:
                depth, p = 0, j.end() - 1
                while p < n:
                    q = _TOKEN.match(text, p)
                    if q.group() == "(":
                        depth += 1
                    elif q.group() == ")":
                        depth -= 1
                    p = q.end()
                    if not depth:
                        break
                # `FOO (a) could also be `WIDTH followed by a parenthesis: only glue when there is no space
                if j.group() == "(":
                    i = p
                    t = text[a:i]
        if active():
            out.append(Tok(k, t, a, i))
    return out


# ---------------------------------------------------------------- expressions

_BIN = {}
for _lvl, _ops in enumerate((("->", "<->"), (), ("||",), ("&&",), ("|",), ("^", "~^", "^~"), ("&",),
                             ("==", "!=", "===", "!==", "==?", "!=?"), ("<", "<=", ">", ">=", "inside"),
                             ("<<", ">>", "<<<", ">>>"), ("+", "-"), ("*", "/", "%"), ("**",))):
    for _o in _ops:
        _BIN[_o] = _lvl
_UN = {"!", "~", "&", "|", "^", "~&", "~|", "~^", "^~", "+", "-"}


class Ex(object):
    """An expression node. a and b are the first and last token indexes."""
    __slots__ = ("k", "op", "c", "a", "b", "at")

    def __init__(self, k, a, b, op=None, c=(), at=None):
        self.k, self.a, self.b, self.op, self.c, self.at = k, a, b, op, list(c), at

    def walk(self):
        yield self
        for x in self.c:
            for y in x.walk():
                yield y


class Expr(object):
    """Pratt parser on tokens[i:end)."""

    def __init__(self, toks, i, end):
        self.t, self.i, self.end = toks, i, end

    def peek(self, d=0):
        return self.t[self.i + d].t if self.i + d < self.end else None

    def parse(self):
        e = self.tern()
        if self.i != self.end:
            raise Unreadable("unexpected %s" % self.peek())
        return e

    def tern(self):
        c = self.binary(0)
        if self.peek() == "?":
            at = self.i
            self.i += 1
            x = self.tern()
            if self.peek() != ":":
                raise Unreadable("?: without :")
            self.i += 1
            y = self.tern()
            return Ex("tern", c.a, y.b, "?", [c, x, y], at)
        return c

    def binary(self, lvl):
        left = self.unary()
        while True:
            op = self.peek()
            if op not in _BIN or _BIN[op] < lvl:
                return left
            at = self.i
            self.i += 1
            if op == "inside":
                a = self.i
                self.group("{", "}")
                right = Ex("other", a, self.i - 1)
            else:
                right = self.binary(_BIN[op] + 1)
            left = Ex("bin", left.a, right.b, op, [left, right], at)

    def unary(self):
        if self.peek() in _UN:
            a = self.i
            op = self.peek()
            self.i += 1
            x = self.unary()
            return Ex("un", a, x.b, op, [x], a)
        return self.postfix(self.primary())

    def group(self, o, c):
        if self.peek() != o:
            raise Unreadable("expected %s" % o)
        depth = 0
        while self.i < self.end:
            t = self.peek()
            depth += (t == o) - (t == c)
            self.i += 1
            if not depth:
                return
        raise Unreadable("unbalanced %s" % o)

    def primary(self):
        if self.i >= self.end:
            raise Unreadable("expression ends too early")
        a, tk = self.i, self.t[self.i]
        if tk.t == "(":
            self.i += 1
            x = self.tern()
            if self.peek() != ")":
                raise Unreadable("missing )")
            self.i += 1
            return Ex("paren", a, self.i - 1, "(", [x])
        if tk.t == "{":
            return self.concat()
        if tk.t == "'":
            self.i += 1
            self.group("{", "}")
            return Ex("other", a, self.i - 1)
        if tk.k in ("num", "str", "dir"):
            self.i += 1
            if tk.k == "dir" and self.i < self.end and self.t[self.i].k == "num" and self.peek()[0] == "'":
                self.i += 1                                      # `WIDTH'd0
            return Ex(tk.k, a, self.i - 1)
        if tk.k == "id":
            self.i += 1
            return Ex("id", a, a)
        raise Unreadable("unexpected %s" % tk.t)

    def concat(self):
        a = self.i
        self.i += 1
        if self.peek() in ("<<", ">>"):                          # streaming operator
            self.i = a
            self.group("{", "}")
            return Ex("other", a, self.i - 1)
        parts, kind = [], "concat"
        while True:
            parts.append(self.tern())
            if self.peek() == "{" and len(parts) == 1:
                parts, kind = [self.concat()], "repl"
            if self.peek() == ",":
                self.i += 1
                continue
            if self.peek() == "}":
                self.i += 1
                return Ex(kind, a, self.i - 1, "{", parts)
            raise Unreadable("bad concatenation")

    def postfix(self, x):
        while True:
            t = self.peek()
            if t in (".", "::") and self.i + 1 < self.end:
                self.i += 2
                x = Ex("id", x.a, self.i - 1)
            elif t == "[":
                at = self.i
                self.i += 1
                d, rng, s = 0, False, self.i
                while self.i < self.end:
                    q = self.peek()
                    if q == "]" and not d:
                        break
                    d += (q in "([{") - (q in ")]}") if len(q) == 1 else 0
                    rng = rng or (q in (":", "+:", "-:") and not d)
                    self.i += 1
                idx = [] if rng else [Expr(self.t, s, self.i).parse()]
                self.i += 1
                x = Ex("sel", x.a, self.i - 1, "range" if rng else "bit", [x] + idx, at)
            elif t == "(" and x.k == "id":
                self.group("(", ")")
                x = Ex("call", x.a, self.i - 1)
            elif t == "'" and self.peek(1) == "(":
                self.i += 1
                self.group("(", ")")
                x = Ex("cast", x.a, self.i - 1)
            elif t == "'" and self.peek(1) == "{":
                self.i += 1
                self.group("{", "}")
                x = Ex("other", x.a, self.i - 1)
            else:
                return x


# ---------------------------------------------------------------- statements

class St(object):
    """A statement: if, case, assign, block, loop or opaque. a and b are token indexes (inclusive)."""
    __slots__ = ("k", "a", "b", "cond", "body", "other", "items", "lhs", "op", "rhs", "chain")

    def __init__(self, k, a, b=None, **kw):
        self.k, self.a, self.b = k, a, b
        for s in ("cond", "body", "other", "items", "lhs", "op", "rhs", "chain"):
            setattr(self, s, kw.get(s))


class Unit(object):
    """One piece of logic: an always block, a continuous assignment or a function."""

    def __init__(self, kind, a, b, head, stmts, module):
        self.kind, self.a, self.b, self.head, self.stmts, self.module = kind, a, b, head, stmts, module


class Module(object):
    def __init__(self, name):
        self.name, self.ports, self.names, self.units, self.end, self.insts, self.wired = name, [], {}, [], None, [], []
        self.first = 0


class Reader(object):
    def __init__(self, text, defines=()):
        self.text, self.t = text, lex(text, defines)
        self.n, self.skipped, self.modules, self.enums = len(self.t), [], [], []
        starts, p = [0], text.find("\n")
        while p >= 0:
            starts.append(p + 1)
            p = text.find("\n", p + 1)
        self._starts = starts
        self._modules()

    def line(self, i):
        import bisect
        return bisect.bisect_right(self._starts, self.t[i].a)

    def src(self, a, b):
        return self.text[self.t[a].a:self.t[b].b]

    def match(self, i, o="(", c=")"):
        d = 0
        while i < self.n:
            d += (self.t[i].t == o) - (self.t[i].t == c)
            if not d:
                return i
            i += 1
        raise Unreadable("unbalanced " + o)

    def until(self, i, stops):
        """First index >= i whose token is in stops, outside any bracket."""
        d = 0
        while i < self.n:
            t = self.t[i].t
            if not d and t in stops:
                return i
            d += (t in ("(", "[", "{")) - (t in (")", "]", "}"))
            i += 1
        raise Unreadable("expected one of %s" % (stops,))

    # -- modules
    def _modules(self):
        i = 0
        while i < self.n:
            if self.t[i].t in ("module", "macromodule"):
                i = self._module(i)
            elif self.t[i].t in ("interface", "class", "program", "checker"):
                word = "end" + self.t[i].t
                j = i + 1
                while j < self.n and self.t[j].t != word:
                    j += 1
                i = j + 1
            else:
                if self.t[i].t == "enum":
                    self._enum(i)
                i += 1

    def _enum(self, i):
        try:
            a = self.until(i, ("{",))
            b = self.match(a, "{", "}")
        except Unreadable:
            return
        names, j = [], a + 1
        while j < b:
            if self.t[j].k == "id":
                names.append(self.t[j].t)
            j = self.until(j, (",",)) + 1 if any(self.t[x].t == "," for x in range(j, b)) else b
        self.enums.append(names)

    def _module(self, i):
        j = i + 1
        while self.t[j].t in ("automatic", "static"):
            j += 1
        m = Module(self.t[j].t)
        m.first = j
        self.modules.append(m)
        j += 1
        while self.t[j].t == "import":
            j = self.until(j, (";",)) + 1
        if self.t[j].t == "#":
            e = self.match(j + 1)
            self._params(m, j + 2, e)
            j = e + 1
        if self.t[j].t == "(":
            e = self.match(j)
            self._ports(m, j + 1, e)
            j = e + 1
        j += 1                                                   # ;
        while j < self.n and self.t[j].t != "endmodule":
            try:
                j = self._item(m, j)
            except (Unreadable, IndexError) as x:
                self.skipped.append((self.line(min(j, self.n - 1)), "not understood: %s" % x))
                try:
                    j = self.until(j, (";",)) + 1
                except Unreadable:
                    j += 1
        m.end = j
        return j + 1

    def _params(self, m, a, b):
        for i in range(a, b):
            if self.t[i].t == "=" and self.t[i - 1].k == "id":
                m.names[self.t[i - 1].t] = {"kind": "param"}

    def _ports(self, m, a, b):
        i, last = a, None
        while i < b:
            try:
                e = self.until(i, (",",))
            except Unreadable:
                e = b
            e = min(e, b)
            p = self._decl_one(i, e, last)
            if p:
                m.ports.append(p)
                m.names[p["name"]] = p
                last = p
            i = e + 1

    def _decl_one(self, i, e, last):
        """One port. Returns name, dir, type, packed and unpacked dimensions."""
        d = {"dir": None, "type": None, "packed": "", "unpacked": "", "signed": False, "kind": "port"}
        explicit = False
        while i < e:
            t = self.t[i]
            if t.t in ("input", "output", "inout", "ref"):
                d["dir"], explicit = t.t, True
            elif t.t in ("signed", "unsigned"):
                d["signed"] = t.t == "signed"
            elif t.t == "[":
                j = self.match(i, "[", "]")
                key = "unpacked" if d.get("name") else "packed"
                d[key] += self.src(i, j)
                i = j
                explicit = explicit or key == "packed"
            elif t.t in _TYPES:
                d["type"], explicit = t.t if t.t != "var" else d["type"], True
            elif t.t == "=":
                break
            elif t.k == "id":
                nxt = self.t[i + 1].t if i + 1 < e else None
                if nxt == "::" or nxt == ".":
                    d["type"], explicit = "user", True
                    i += 2
                elif i + 1 < e and (self.t[i + 1].k == "id" or nxt == "["):
                    end = i + 1
                    while end < e and self.t[end].t == "[":
                        end = self.match(end, "[", "]") + 1
                    if nxt == "[" and (end >= e or self.t[end].t == "="):
                        d["name"] = t.t
                    else:
                        d["type"], explicit = "user", True
                else:
                    d["name"] = t.t
            i += 1
        if not d.get("name"):
            return None
        if not explicit and last:
            for k in ("dir", "type", "packed", "signed"):
                d[k] = last[k]
        if not d["dir"]:
            d["dir"] = "interface" if d["type"] == "user" or not last else last["dir"]
        d["type"] = d["type"] or "logic"
        return d

    # -- module items
    def _item(self, m, i):
        t = self.t[i]
        if t.t == "assign":
            return self._assign(m, i)
        if t.t in ("always_ff", "always_comb", "always_latch", "always"):
            return self._always(m, i)
        if t.t == "function":
            return self._function(m, i)
        if t.t in ("task", "covergroup", "property", "sequence", "specify", "clocking", "class", "generate", "table"):
            if t.t == "generate":
                return i + 1
            j = i
            while self.t[j].t != "end" + ("group" if t.t == "covergroup" else t.t):
                j += 1
            if t.t == "task":
                self.skipped.append((self.line(i), "task"))
            return j + 1
        if t.t in ("initial", "final"):
            _, j = self.stmt(i + 1)
            return j
        if t.t in ("typedef", "localparam", "parameter", "import", "export", "defparam", "let", "bind", "nettype",
                   "timeunit", "timeprecision", "assert", "assume", "cover", "restrict", "default", "global", "alias"):
            if t.t in ("localparam", "parameter"):
                e = self.until(i, (";",))
                self._params(m, i, e)
                return e + 1
            if t.t == "typedef" and self.t[i + 1].t == "enum":
                self._enum(i + 1)
            return self.until(i, (";",)) + 1
        if t.t == "enum":
            self._enum(i)
            e = self.until(i, (";",))
            j = self.match(self.until(i, ("{",)), "{", "}") + 1
            for q in range(j, e):
                if self.t[q].k == "id":
                    m.names[self.t[q].t] = {"kind": "var", "type": "enum", "packed": "", "unpacked": "", "signed": False}
            return e + 1
        if t.t in ("begin", "end", "endgenerate", ";", "else", "unique", "priority"):
            return i + (3 if t.t in ("begin", "end") and self.t[i + 1].t == ":" else 1)
        if t.t in ("if", "for", "case"):                         # generate constructs
            return self.match(i + 1) + 1
        if t.t == "endcase":
            return i + 1
        if t.k == "id" and self.t[i + 1].t == ":" or t.t == "default":
            return i + 2
        if t.t in ("input", "output", "inout"):
            e = self.until(i, (";",))
            last, j = None, i
            while j < e:
                k = min(e, self._comma(j, e))
                p = self._decl_one(j, k, last)
                if p:
                    old = m.names.get(p["name"])
                    m.names[p["name"]] = p
                    if old in m.ports:
                        m.ports[m.ports.index(old)] = p
                    last = p
                j = k + 1
            return e + 1
        if t.k in ("id", "dir") or t.t in _TYPES or t.t == "struct" or t.t == "union":
            return self._decl_or_inst(m, i)
        return i + 1

    def _comma(self, i, e):
        try:
            return self.until(i, (",",))
        except Unreadable:
            return e

    def _decl_or_inst(self, m, i):
        if self.t[i].k == "dir":                                 # a macro used as an item
            self.skipped.append((self.line(i), "macro %s" % self.t[i].t.split("(")[0]))
            j = self.match(i + 1) + 1 if self.t[i + 1].t == "(" else i + 1
            return j + (self.t[j].t == ";")
        e = self.until(i, (";",))
        if self.t[i].t not in _TYPES and self.t[i].t not in ("struct", "union"):
            j = i + 1                                            # instance: name [#(..)] name [dims] (
            if self.t[j].t == "#":
                j = self.match(j + 1) + 1 if self.t[j + 1].t == "(" else j + 2
            if self.t[j].k == "id" and any(self.t[x].t == "(" for x in range(j + 1, min(e, j + 2))):
                m.insts.append((self.t[i].t, self.t[j].t))
                m.wired.append((self.t[i].t, j + 1))
                return e + 1
            if self.t[j].k == "id" and self.t[j + 1].t == "[" and self.t[self.match(j + 1, "[", "]") + 1].t == "(":
                m.insts.append((self.t[i].t, self.t[j].t))
                m.wired.append((self.t[i].t, self.match(j + 1, "[", "]") + 1))
                return e + 1
        last, j = None, i
        while j < e:
            k = min(e, self._comma(j, e))
            stop, d = k, 0
            for x in range(j, k):                                # leave the initial value out
                d += (self.t[x].t in "([{") - (self.t[x].t in ")]}") if len(self.t[x].t) == 1 else 0
                if self.t[x].t == "=" and not d:
                    stop = x
                    break
            p = self._decl_one(j, stop, last or {"dir": "var", "type": "logic", "packed": "", "signed": False})
            if p:
                p["kind"] = "var"
                m.names.setdefault(p["name"], p)
                last = p
                if stop < k and self.t[i].t in ("wire", "tri"):  # wire x = expr; is a continuous assignment
                    m.units.append(Unit("assign", i, e, None, [St("assign", stop - 1, k, lhs=(stop - 1, stop - 1),
                                                                  op="=", rhs=(stop + 1, k - 1))], m))
            j = k + 1
        return e + 1

    def _assign(self, m, i):
        j = i + 1
        if self.t[j].t == "(":
            j = self.match(j) + 1
        if self.t[j].t == "#":
            j = self.match(j + 1) + 1 if self.t[j + 1].t == "(" else j + 2
        e, sts = self.until(j, (";",)), []
        while j < e:
            k = min(e, self._comma(j, e))
            q = self.until(j, ("=",))
            sts.append(St("assign", j, k - 1, lhs=(j, q - 1), op="=", rhs=(q + 1, k - 1)))
            j = k + 1
        m.units.append(Unit("assign", i, e, None, sts, m))
        return e + 1

    def _always(self, m, i):
        j, head = i + 1, None
        if self.t[j].t == "@":
            if self.t[j + 1].t == "(":
                k = self.match(j + 1)
            else:
                k = j + 1
            head = (j, k)
            j = k + 1
        st, j = self.stmt(j)
        m.units.append(Unit(self.t[i].t, i, j - 1, head, [st], m))
        return j

    def _function(self, m, i):
        j = i
        while self.t[j].t != "endfunction":
            j += 1
        k = self.until(i, (";", "("))
        name = self.t[k - 1].t
        if self.t[k].t == "(":
            k = self.until(self.match(k) + 1, (";",))
        sts, p = [], k + 1
        try:
            while p < j:
                s, p = self.stmt(p)
                sts.append(s)
        except Unreadable as x:
            self.skipped.append((self.line(i), "function %s: %s" % (name, x)))
            return j + 1
        u = Unit("function", i, j, None, sts, m)
        u.name = name
        m.units.append(u)
        return j + 1 + (2 if self.t[j + 1].t == ":" else 0)

    # -- statements
    def stmt(self, i):
        t = self.t[i]
        if t.t == ";":
            return St("null", i, i), i + 1
        if t.k == "id" and self.t[i + 1].t == ":" and t.t not in ("begin", "fork"):
            s, j = self.stmt(i + 2)
            return s, j
        if t.t == "begin" or t.t == "fork":
            j = i + 1
            if self.t[j].t == ":":
                j += 2
            body = []
            while self.t[j].t not in ("end", "join", "join_any", "join_none"):
                s, j = self.stmt(j)
                body.append(s)
            e = j
            if self.t[j + 1].t == ":":
                e = j + 2
            return St("block", i, e, body=body), e + 1
        if t.t in ("unique", "unique0", "priority"):
            s, j = self.stmt(i + 1)
            s.a = i
            return s, j
        if t.t == "if":
            e = self.match(i + 1)
            body, j = self.stmt(e + 1)
            other = None
            if j < self.n and self.t[j].t == "else":
                other, j = self.stmt(j + 1)
            return St("if", i, j - 1, cond=(i + 2, e - 1), body=body, other=other), j
        if t.t in ("case", "casez", "casex"):
            e = self.match(i + 1)
            j, items = e + 1, []
            if self.t[j].t in ("inside", "matches"):
                j += 1
            while self.t[j].t != "endcase":
                if self.t[j].t == "default":
                    lab, j = None, j + (2 if self.t[j + 1].t == ":" else 1)
                else:
                    k = self.until(j, (":",))
                    lab, j = (j, k - 1), k + 1
                s, j = self.stmt(j)
                items.append((lab, s))
            return St("case", i, j, cond=(i + 2, e - 1), items=items), j + 1
        if t.t in ("for", "foreach", "while", "repeat"):
            e = self.match(i + 1)
            body, j = self.stmt(e + 1)
            return St("loop", i, j - 1, body=body), j
        if t.t in ("forever", "do"):
            body, j = self.stmt(i + 1)
            if t.t == "do":
                j = self.until(j, (";",)) + 1
            return St("loop", i, j - 1, body=body), j
        if t.t in ("@", "#"):
            j = self.match(i + 1) + 1 if self.t[i + 1].t == "(" else i + 2
            return self.stmt(j)
        if t.t in ("assert", "assume", "cover", "wait", "disable", "return", "break", "continue", "->", "automatic",
                   "static", "localparam", "typedef", "const", "expect") or t.t in _TYPES:
            if t.t == "return" and self.t[i + 1].t != ";":
                e = self.until(i, (";",))
                return St("return", i, e, rhs=(i + 1, e - 1)), e + 1
            if t.t in ("assert", "assume", "cover"):
                p = self.until(i, ("(",))
                p = self.match(p) + 1
                if self.t[p].t == ";":
                    return St("opaque", i, p), p + 1
                if self.t[p].t != "else":
                    _, p = self.stmt(p)
                if self.t[p].t == "else":
                    _, p = self.stmt(p + 1)
                return St("opaque", i, p - 1), p
            e = self.until(i, (";",))
            return St("opaque", i, e), e + 1
        if t.k == "dir":
            j = i + 1
            if self.t[j].t not in ("=", "<=", "[", ".", "+=", "-="):
                self.skipped.append((self.line(i), "macro %s" % t.t.split("(")[0]))
                j = self.match(j) + 1 if self.t[j].t == "(" else j
                return St("opaque", i, j - 1), j + (self.t[j].t == ";")
        # assignment or call
        e = self.until(i, (";",))
        d = 0
        for j in range(i, e):
            q = self.t[j].t
            if not d and q in ("=", "<=", "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=", "<<=", ">>=", "<<<=", ">>>="):
                if j > i and self.t[j - 1].k == "id" and j - 1 > i and self.t[j - 2].k == "id":
                    return St("opaque", i, e), e + 1            # a local declaration with a user type
                k = j + 1
                if self.t[k].t == "#":                           # intra-assignment delay
                    k = self.match(k + 1) + 1 if self.t[k + 1].t == "(" else k + 2
                return St("assign", i, e, lhs=(i, j - 1), op=q, rhs=(k, e - 1)), e + 1
            d += (q in ("(", "[", "{")) - (q in (")", "]", "}"))
        return St("opaque", i, e), e + 1

    def expr(self, rng):
        return Expr(self.t, rng[0], rng[1] + 1).parse()
