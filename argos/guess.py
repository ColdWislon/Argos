"""Looks at a project and fills argos.cfg as far as it can. What it could not find stays marked CHECK."""
import os
import re
import shutil

from .cfg import Config, Stop, say
from .tools import choose, cores, present

HERE = os.path.dirname(os.path.abspath(__file__))
SKIP = {".git", ".svn", "argos", "argos_data", "argos-kit", "argos-copilot", "work", "node_modules", "xcelium.d", "INCA_libs", "obj_dir", "build", "__pycache__"}
TB = re.compile(r"uvm_|\brun_test\b|\$finish\b|^\s*class\s|\bprogram\b", re.M)
PLACE = re.compile(r"(^|/)(tb|tests?|testbench|sim|dv|bench|uvm)(/|$)", re.I)


def walk(root, base, depth=9):
    """The files under root, named from base."""
    for d, ds, fs in os.walk(root):
        rel = os.path.relpath(d, root)
        ds[:] = [] if rel.count(os.sep) >= depth else sorted(x for x in ds if x not in SKIP and not x.startswith("."))
        for f in sorted(fs):
            yield os.path.relpath(os.path.join(d, f), base).replace(os.sep, "/")


def plain(text):
    return re.sub(r"//[^\n]*|/\*.*?\*/|\"(?:\\.|[^\"\\\n])*\"", " ", text, flags=re.S)


def look(base="."):
    """What the project holds. The design is often next to this folder, not in it."""
    g = search(base, base)
    if not g["count"] and os.path.basename(os.path.dirname(os.path.abspath(base))):
        up = search(os.path.join(base, os.pardir), base)
        g = up if up["count"] else g
    return g


def search(roots, base):
    """roots: one folder, or several when the design, the specification and the test bench live apart."""
    roots = [roots] if isinstance(roots, str) else roots
    files = [f for r in roots for f in walk(r, base)]
    src = dict((f, plain(open(os.path.join(base, f), errors="replace").read())) for f in files if re.search(r"\.(sv|v|svh|vh)$", f))
    bench = set(f for f, t in src.items() if TB.search(t) or PLACE.search(os.path.dirname(f)))
    rtl = [f for f, t in src.items() if f not in bench and re.search(r"\.(sv|v)$", f) and re.search(r"^\s*(module|package)\s", t, re.M)]
    where = {}
    for f in src:
        for m in re.findall(r"^\s*module\s+(?:automatic\s+|static\s+)?(\w+)", src[f], re.M):
            where[m] = f
    uses = dict((m, set()) for m in where)
    if where:
        call = re.compile(r"\b(%s)\s*(?:#\s*\(|\w+\s*(?:\[[^\]]*\]\s*)?\()" % "|".join(sorted(map(re.escape, where), key=len, reverse=True)))
        for f, t in src.items():
            for part in re.split(r"(?=^\s*module\s)", t, flags=re.M):
                h = re.match(r"\s*module\s+(?:automatic\s+|static\s+)?(\w+)", part)
                if h and h.group(1) in uses:
                    uses[h.group(1)] |= set(x for x in call.findall(part[h.end():]) if x != h.group(1))
    design = [m for m, f in where.items() if f in rtl]

    def below(m, seen=()):
        return len(set(uses[m])) + sum(below(x, seen + (m,)) for x in uses[m] if x not in seen + (m,))
    alone = [m for m in design if not any(m in uses[x] for x in design)]
    from_tb = [m for m in alone if any(m in uses[x] for x in where if where[x] in bench)]
    top = (sorted(from_tb or alone, key=lambda m: (-below(m), m)) or [None])[0]
    clock = None
    if top:
        head = re.search(r"module\s+%s\b.*?;" % re.escape(top), src[where[top]], re.S)
        ports = re.findall(r"\b(\w+)\s*(?=[,)\n;])", head.group(0)) if head else []
        clock = ([p for p in ports if re.match(r"^(i_)?(p|h|a|sys_|core_)?(clk|clock)(_i|_in)?$", p, re.I)] or [p for p in ports if re.search(r"clk|clock", p, re.I)] or [None])[0]
    kids = [(a, b) for f in src for a, b in re.findall(r"^\s*class\s+(\w+)(?:\s*#\([^)]*\))?\s+extends\s+(\w+)", src[f], re.M)]
    parents, tests = dict(kids), []
    for a, b in kids:
        up = a
        while up in parents and up != "uvm_test":
            up = parents[up] if parents[up] != up else "uvm_test"
        if up == "uvm_test" and a not in parents.values():
            tests.append(a)
    lists = [f for f in files if f.endswith((".f", ".flist"))]

    # Prefer the entry point over a nested bench list that names more source files.
    scores, nested = {}, {}
    for path in lists:
        with open(os.path.join(base, path), errors="replace") as f:
            text = f.read()
        scores[path] = sum(os.path.basename(s) in text for s in src) + (3 if any(os.path.basename(b) in text for b in bench) else 0)
        names = re.findall(r"(?:^|\s)-[fF]\s+(\S+)", text)
        nested[path] = {os.path.normpath(os.path.join(os.path.dirname(path), name)) for name in names}
    included = set().union(*nested.values())

    def rank(path):
        return scores[path] + sum(scores.get(child, 0) for child in nested[path])

    lists.sort(key=lambda f: (f in included, -rank(f), f))
    lists = [f for f in lists if rank(f)] or lists
    where_from = best_base(lists[0], base) if lists else "."
    spec = [f for f in files if f.lower().endswith((".docx", ".pdf", ".md")) and not re.search(r"(^|/)(readme|changelog|license|contributing|agents|claude)", f, re.I) and
            (re.search(r"spec|datasheet|requirement", f, re.I) or re.search(r"(^|/)(docs?|documentation)/", f, re.I))]
    named = [f for f in spec if re.search(r"spec|datasheet|requirement", f, re.I)]
    dirs = sorted(set((os.path.dirname(f) or ".", os.path.splitext(f)[1]) for f in rtl))
    env = sorted(set(os.path.dirname(f) or "." for f in bench))
    env = [d for d in env if not any(d != e and d.startswith(e + "/") for e in env)]
    checks = sorted(f for f in bench if re.search(r"scoreboard|_sb\b|predict|ref_?model|check|_env\b|assert|_sva", os.path.basename(f), re.I))
    tops = [m for m, f in where.items() if f in bench and re.search(r"\brun_test\b|\$finish\b", src[f]) and not any(m in uses[x] for x in where)]
    return {"name": re.sub(r"_top$", "", top) if top else os.path.basename(os.path.abspath(roots[0])), "top": top, "clock": clock,
            "rtl": ["%s/*%s" % (d, e) if d != "." else "*" + e for d, e in dirs], "count": len(rtl), "files": lists[:1], "lists": lists, "spec": named or spec,
            "tests": sorted(set(tests)), "environment": env, "checks": checks, "tb_top": (sorted(tops) or [None])[0],
            "farm": "lsf" if shutil.which("bsub") else "local", "sim": present(), "uvm": None, "tops": sorted(alone),
            "files_base": where_from, "places": dict((m, os.path.dirname(where[m]) or ".") for m in alone)}


def best_base(path, base):
    """The folder from which the paths of a file list are written: the simulator starts there, and nothing says it."""
    text = re.sub(r"(//|#|(?m:^)\s*--\s).*", " ", re.sub(r"/\*.*?\*/", " ", open(os.path.join(base, path), errors="replace").read(), flags=re.S))
    names = [w for w in text.split() if w[0] not in "+-$" and not os.path.isabs(w)]
    names += [d for w in text.split() if w.startswith("+incdir+") for d in w[8:].split("+") if d and d[0] != "$" and not os.path.isabs(d)]
    tries, d = ["."], os.path.dirname(path)
    while d and d not in (".", "..") and os.path.basename(d) != "..":
        tries.append(d)
        d = os.path.dirname(d)
    return max(tries, key=lambda t: sum(os.path.exists(os.path.join(base, t, n)) for n in names)) if names else "."


def setting(text, section, key, value, comment=""):
    """Replaces one value of argos.cfg, continuation lines included, and leaves the rest of the text alone."""
    m = re.search(r"^\[%s\]\n(.*?)(?=^\[|\Z)" % re.escape(section), text, re.S | re.M)
    if not m:
        return text.rstrip("\n") + "\n\n[%s]\n%s = %s\n" % (section, key, value)
    body = m.group(1)
    line = "%s = %s%s\n" % (key.ljust(6), value, "   ; " + comment if comment else "")
    old = re.search(r"^%s[ \t]*=[^\n]*\n(?:[ \t]+[^\n]*\n)*" % re.escape(key), body, re.M)
    body = body[:old.start()] + line + body[old.end():] if old else body.rstrip("\n") + "\n" + line + "\n"
    return text[:m.start(1)] + body + text[m.end(1):]


def fill(text, g):
    def put(section, key, value, sure=True):
        nonlocal text
        if value:
            text = setting(text, section, key, value, "" if sure else "CHECK")
    text = text.replace("my_ip", g["name"])
    put("project", "top", g["top"] or "CHECK_THE_TOP_MODULE", bool(g["top"]) and len(g["tops"]) == 1)
    put("project", "clock", g["clock"] or "clk", bool(g["clock"]))
    put("project", "rtl", "\n         ".join(g["rtl"]), True)
    put("project", "files", g["files"][0] if g["files"] else "tb/files.f", len(g["lists"]) == 1)
    if g.get("files_base", ".") != ".":
        text = setting(text, "project", "files_base", g["files_base"], "the paths of the file list start here")
    put("project", "spec", "\n         ".join(g["spec"]), len(g["spec"]) == 1)
    put("project", "work", "${WORK:-work}/argos/" + g["name"], g["farm"] == "local")          # a farm needs a shared disk
    if g["tests"]:
        body = "\n".join("%s = %d" % (t, 5 if "long" in t else 20) for t in g["tests"])
        text = re.sub(r"(^\[tests\]\n(?:#[^\n]*\n)*)(?:[^\[\n][^\n]*\n)+", lambda m: m.group(1) + body + "\n", text, count=1, flags=re.M)
        put("crossings", "test", ([t for t in g["tests"] if "cross" in t or "rand" in t] or g["tests"])[0], False)
    if g["tb_top"]:
        text = text.replace("-top tb_top", "-top " + g["tb_top"])
    text = choose(text, "sim", g["sim"] or "xcelium", g["uvm"])
    text = choose(text, "farm", g["farm"])
    put("wall", "environment", " ".join(g["environment"]))
    put("wall", "checks", " ".join(g["checks"]), False)
    return text


def report(g):
    """What was found, for the person to correct."""
    def line(name, value, note=""):
        say("  %-15s %s%s" % (name, value or "not found", "   " + note if note and value else ""))
    say("Found in this project")
    line("design", "%d files in %s" % (g["count"], ", ".join(g["rtl"])) if g["count"] else "")
    line("top module", g["top"], "others: " + ", ".join(t for t in g["tops"] if t != g["top"]) if len(g["tops"]) > 1 else "")
    line("clock", g["clock"])
    line("file list", (g["files"] or [""])[0], "others: " + ", ".join(g["lists"][1:4]) if len(g["lists"]) > 1 else "")
    line("specification", ", ".join(g["spec"][:4]))
    line("tests", ", ".join(g["tests"][:8]))
    line("checks", ", ".join(g["checks"][:6]))
    line("simulator", {"xcelium": "Xcelium", "verilator": "Verilator" + ("" if g["uvm"] else ", but its UVM library was not found")}.get(g["sim"], ""))
    line("simulations on", "LSF" if g["farm"] == "lsf" else "this machine, %d at a time" % cores())


# ---------------------------------------------------------------- argos config

def show(path):
    text = open(path, encoding="utf-8").read()
    left = [(n, l.split(";")[0].strip(), l.split("CHECK", 1)[1].strip()) for n, l in enumerate(text.splitlines(), 1)
            if "CHECK" in l and not l.lstrip().startswith("#")]
    if left:
        say("To check in %s:" % os.path.basename(path), *["  line %d  %s%s" % (n, l, "   (%s)" % c if c else "") for n, l, c in left])
        say("", 'When it is right: argos config <section>.<key> "<value>", or edit the file and remove the word CHECK.')
    else:
        say("No line is left to check in %s." % os.path.basename(path))
    try:
        c = Config(path)
        say("", "design: %d files   specification: %d   tests: %s" % (len(c.rtl_files()), len(c.spec_files()), ", ".join(c.tests()) or "none"))
        if not any(k == "file" and os.path.basename(f) == "argos_pkg.sv" for k, f in c.file_list()):
            say("The file list does not hold argos_pkg.sv yet. Add this line before your own packages: %s" % os.path.join(HERE, "sv", "argos_pkg.sv"))
    except Stop as x:
        say("", str(x))
    say("Then: argos doctor")


def change(path, name, value):
    if name in ("sim", "farm"):                                  # all the lines of a simulator, or of a farm, at once
        text = choose(open(path, encoding="utf-8").read(), name, value)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return say("[%s] is written for %s" % (name, value), "")
    if not re.match(r"^\w+\.\w+$", name):
        raise Stop('argos config <section>.<key> "<value>", for example: argos config project.top "my_ip_top"')
    section, key = name.split(".")
    text = open(path, encoding="utf-8").read()
    known = re.findall(r"^\[(\w+)\]", open(os.path.join(HERE, "argos.cfg.example"), encoding="utf-8").read(), re.M)
    if section not in known:
        raise Stop("no section [%s] in argos.cfg. The sections: %s" % (section, ", ".join(known)))
    with open(path, "w", encoding="utf-8") as f:
        f.write(setting(text, section, key, value))
    say("[%s] %s = %s" % (section, key, value))
