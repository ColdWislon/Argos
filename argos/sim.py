"""Builds, runs and verdicts. A run passes only if it proves that it passed."""
import hashlib
import json
import os
import re
import shutil

from .cfg import Stop, say
from .farm import Farm
from .pins import expand_ports

HERE = os.path.dirname(os.path.abspath(__file__))

UVM_MESSAGE = re.compile(r"^[ \t]*(?:#[ \t]*)?UVM_(?:INFO|WARNING|ERROR|FATAL)\b", re.M)
ASSERTIONS = [re.compile(p, re.M) for p in (
    r"^\S*xmsim: \*E,ASRTST \((?P<where>[^)\n]*)\): (?:\(time [^)\n]*\) )?Assertion (?P<id>\S+) (?P<msg>.*)$",
    r"^(?:\[\d+\] )?%Error: (?P<where>\S+): Assertion failed in (?P<id>\S+?):? (?P<msg>.*)$",
)]
# First match wins. Group 'id' names the checker, 'msg' says what happened.
FAILURES = [
    re.compile(r"^(?P<uvm>UVM_(?:ERROR|FATAL))(?![ \t]*:)[ \t]+(?:(?:.*?[ \t]+)?\[(?P<id>[^\]\n]+)\][ \t]+)?(?P<msg>\S.*)$", re.M),
    *ASSERTIONS,
    re.compile(r"^(?:\S*xm\w+): \*(?P<id>[EF],\w+) ?(?P<msg>.*)$", re.M),
    re.compile(r"^(?:\[\d+\] )?%Error(?:-(?P<id>\w+))?: (?P<msg>.*)$", re.M),
    re.compile(r"^(?P<id>Killed|Aborted)(?P<msg>.*)$", re.M),
]
# A run with an injected fault stops at its first error: that error is its result. Read by argos::tick().
FIRST_ERROR = "+ARGOS_FIRST_ERROR"
INFRA = re.compile(r"licen[cs]e.*(?:denied|expired|unavailable|not available|failed|checkout)|no (?:valid )?licen[cs]e|\*F,(?:NOLICN|LICERR)|"
                   r"No space left on device|Stale file handle|Cannot allocate memory|"
                   r"\*F,INTERR|internal (?:compiler|simulator) error|segmentation fault|TERM_(?:MEMLIMIT|RUNLIMIT|OWNER)|"
                   r"(?P<generic>internal error|job (?:lost|evicted)|host (?:lost|unavailable))", re.I)
SETUP = re.compile(r"^(?:NOCOMP|CONFIG|SETUP|INVTST|BDTYP|NO_DPI|NOVIF|VIF|UVM/CONFIG_DB)(?:/|$)", re.I)


def run_name(test, seed, extra):
    """Keep distinct arguments apart even for the same test and seed."""
    name = "%s.%s" % (test, seed)
    if os.path.basename(name) != name or name in (".", ".."):
        raise Stop("invalid simulation name: %s" % name)
    if extra:
        name += "." + hashlib.sha256(extra.encode()).hexdigest()[:16]
    return name


class Run(object):
    """What one simulation showed. status: pass, fail, hang or none (no verdict: it proves nothing)."""

    def __init__(self, d):
        self.dir, self.status, self.why = d, "none", ""
        self.id = self.msg = self.sig = None
        self.instances = []
        self.check_failed = False
        self.uvm_failure = None
        self.timeout = self.repeated_timeout = False
        self.checks, self.pins, self.seen, self.cycles, self.moves = {}, None, [], 0, {}

    def short(self):
        data = {"status": self.status, "id": self.id, "sig": self.sig, "msg": (self.msg or "")[:300], "why": self.why}
        if self.instances:
            data["dut_instances"] = self.instances
        if hasattr(self, "monitor"):
            data["monitor"] = self.monitor
        return data

    def fault_verdict(self, reference_passed=False):
        """A simulator failure alone cannot establish that the bench caught a fault."""
        if self.status == "fail" and self.check_failed:
            return "detected"
        if reference_passed and ((self.status == "fail" and self.uvm_failure) or self.repeated_timeout):
            return "detected"
        if self.status == "pass" and self.pins:
            return "pass"
        return "noresult"


def signature(ident, msg):
    """The same failure at another time, address or seed must give the same signature."""
    msg = re.sub(r"; rules applied before it: .*$|^\[[\w.\-/]+\] ", "", msg or "")
    m = re.sub(r"0x[0-9a-fA-F]+|\b\d+'[sS]?[bodhBODH][0-9a-fA-FxXzZ_]+", "#", msg or "")
    m = re.sub(r"\b[0-9a-fA-F]*\d[0-9a-fA-F]*\b", "#", m)
    m = re.sub(r"\s+", " ", m).strip()[:160]
    return "%s-%s" % (re.sub(r"\W+", "_", ident or "?")[:40], hashlib.sha1(m.encode()).hexdigest()[:4])


def read_evidence(path):
    """The file written by argos::finish(). None if it is missing or incomplete."""
    if not os.path.exists(path):
        return None
    widths = {"C": 4, "X": 2, "S": 2, "T": 2, "R": 3, "G": 3, "A": 2, "N": 1}
    ev = {k: [] for k in widths}
    ev["N"] = None
    seen = set()
    with open(path, errors="replace") as f:
        for line in f:
            line = line.rstrip()
            if line == "END":
                return ev if ev["N"] is not None and not f.read().strip() else None
            kind, _, value = line.partition(" ")
            if kind not in widths:
                continue
            fields = value.split("|")
            if len(fields) != widths[kind]:
                return None
            counters = fields[-2:] if kind == "C" else fields[-1:]
            if not all(n.isdecimal() and len(n) <= 20 for n in counters):
                return None
            # finish() writes one aggregate per key. A repeated row would
            # make a single simulation count as several independent runs.
            names = fields[:-len(counters)]
            key = (kind, tuple(names))
            if key in seen or any(not item.strip() for item in names):
                return None
            seen.add(key)
            if kind == "C" and int(fields[3]) > int(fields[2]):
                return None
            if kind != "N" and not int(counters[0]):
                return None
            if kind in ("R", "X") and not re.fullmatch(r"[^=>:]+(?:(?:=[^=>:]+){1,2}|>[^=>:]+:[^=>:]+)", fields[-2]):
                return None
            if kind == "N":
                ev["N"] = int(value)
            else:
                ev[kind].append(fields)
    return None


def pin_signature(text):
    """Only a complete, unambiguous hexadecimal signature can be compared."""
    values = set(re.findall(r"^ARGOS_PINS[ \t]+(.*)$", text, re.M))
    if len(values) == 1:
        value = values.pop().strip()
        if re.fullmatch(r"[0-9a-fA-F]+", value):
            return value.lower()
    return None


def infrastructure_problem(text, complete=False):
    """A completed run can mention outages in multiline messages or plain bench output."""
    for match in INFRA.finditer(text):
        if complete and match.group("generic"):
            continue  # Still check the rest of the log for explicit outage diagnostics.
        start = text.rfind("\n", 0, match.start()) + 1
        if UVM_MESSAGE.match(text, start) or any(p.match(text, start) for p in ASSERTIONS):
            continue
        return match.group(0)


def verdict(d, code, need_evidence=True, bench=None):
    r = Run(d)
    log = os.path.join(d, "run.log")
    if not os.path.exists(log):
        log = os.path.join(d, "run.out")
    try:
        text = open(log, errors="replace").read()
    except OSError:
        text = ""
    if code is None:
        try:
            r.why = "the job was lost: " + open(os.path.join(d, "lost")).read().strip()
        except OSError:
            r.why = "the job was lost"
        return r
    r.seen = [int(x) for x in re.findall(r"^ARGOS_SEEN (\d+)", text, re.M)]
    r.moves = dict((int(i), int(n)) for i, n in re.findall(r"^ARGOS_MOVES (\d+) (\d+)", text, re.M))
    r.pins = pin_signature(text)
    r.instances = sorted(set(re.findall(r"^ARGOS_DUT[ \t]+(\S+)\.argos_pin_end_i\s*$", text, re.M)))
    ev = read_evidence(os.path.join(d, "evidence.txt"))
    if ev:
        r.cycles = ev["N"]
        for key in ev["C"]:
            name = "|".join(key[:2])
            count, bad = r.checks.get(name, (0, 0))
            r.checks[name] = (count + int(key[2]), bad + int(key[3]))
    summary = re.findall(r"^(UVM_FATAL|UVM_ERROR)[ \t]*:[ \t]*(\d+)[ \t]*$", text, re.M)
    has_summary = {name for name, _ in summary} == {"UVM_ERROR", "UVM_FATAL"}
    problem = infrastructure_problem(text, complete=code == 0 and has_summary and r.pins is not None)
    if problem:
        r.why = "tool or farm problem: " + problem
        return r
    if code in (137, 139, -9, -11):
        r.why = "simulator killed or crashed"
        return r
    first = None
    for p in FAILURES:
        for m in p.finditer(text):
            if first is None or m.start() < first[0]:
                g = m.groupdict()
                msg = (g.get("msg") or "").strip()
                # The assertion patterns capture a source location. Argos UVM
                # checks prefix their message with the requirement identifier.
                check = bool(g.get("where") or (g.get("uvm") and re.match(r"\[REQ-[\w.\-/]+\]", msg)))
                first = (m.start(), g.get("id") or g.get("uvm") or "ERROR", msg, check, g.get("uvm"))
            break
    if first:
        r.status, r.id, r.msg, r.check_failed = "fail", first[1], first[2], first[3]
        if first[4] and not SETUP.match(r.id) and not r.msg.startswith("[SETUP]"):
            r.uvm_failure = first[4]
        r.sig = signature(r.id, r.msg)
        return r
    if code == 124:
        r.timeout = True
        r.status, r.id, r.msg, r.sig = "hang", "HANG", "stopped after the time limit", "HANG"
        return r
    if code != 0:
        r.status, r.id, r.msg = "fail", "EXIT_%d" % code, "the simulator stopped with code %d" % code
        r.sig = r.id
        return r
    for name, (_, bad) in r.checks.items():
        if bad:
            req, r.id = name.split("|", 1)
            r.status, r.msg = "fail", "[%s] evidence records %d failed checks" % (req, bad)
            r.check_failed = True
            r.sig = signature(r.id, r.msg)
            return r
    for name, count in summary:
        if count.lstrip("0"):
            r.status, r.id = "fail", name
            r.msg = "UVM summary reports %s %s" % (count, name)
            r.sig = name
            return r
    if not has_summary:
        r.why = "no UVM summary: the test did not reach its end"
        return r
    if need_evidence and ev is None:
        r.why = "missing or incomplete evidence file: call argos::finish() in the report_phase of the base test"
        return r
    if need_evidence and not sum(a for a, _ in r.checks.values()):
        r.why = "the test ended without a single check"
        return r
    if bench and not any(p.startswith((bench + ".", "TOP." + bench + ".")) for p in r.instances):
        r.why = "no DUT instance observed under test bench %s. Check the module instantiation and bind file" % bench
        return r
    r.status = "pass"
    return r


def digest(paths, root=None):
    """The fingerprint of some files: what they contain and their names, not the place of the checkout. The evidence of
    one workspace is then good in another one that holds the same files."""
    h = hashlib.sha1()
    for p in paths:
        near = os.path.relpath(p, root) if root else p
        far = near.startswith(os.pardir) or os.path.isabs(near) or os.path.realpath(p).startswith(os.path.realpath(HERE))
        h.update((os.path.basename(p) if far else near).encode())
        try:
            h.update(open(p, "rb").read())
        except (IOError, OSError):
            h.update(b"?")
    return h.hexdigest()[:10]


class Sim(object):
    def __init__(self, cfg, quiet=False):
        self.cfg, self.farm = cfg, Farm(cfg, quiet)
        from .monitor import settings
        self.monitor = settings(cfg)
        from .tools import simulation_top
        self.bench_top = cfg.get("project", "tb_top", "") or simulation_top(cfg.get("sim", "build", ""))
        self.need_evidence = cfg.flag("sim", "evidence", True)
        self.limit = cfg.num("sim", "timeout_s", 1800)
        self._list = None

    # -- the design under test: a copy of the RTL with the temporary fixes of the ledger
    def rtl(self):
        """original path -> path to use. Fixes are applied to copies: the design repository is never touched."""
        files = self.cfg.rtl_files()
        fixes = os.path.join(self.cfg.ledger, "fixes")
        patches = sorted(os.path.join(fixes, f) for f in os.listdir(fixes)) if os.path.isdir(fixes) else []
        patches = [p for p in patches if p.endswith(".json")]
        out = dict((f, f) for f in files)
        if not patches:
            return out
        d = os.path.join(self.cfg.work, "rtl_fixed", digest(files + patches, self.cfg.root))
        text = {}
        for p in patches:
            fix = json.load(open(p))
            for e in fix["edits"]:
                hit = [f for f in files if f.endswith(e["file"])]
                if len(hit) != 1:
                    raise Stop("%s: file %s not found in the RTL" % (p, e["file"]))
                t = text.setdefault(hit[0], open(hit[0]).read())
                if t.count(e["old"]) != 1:
                    raise Stop("%s no longer applies: the RTL changed there. If the designer fixed %s, run "
                               "'argos bug %s fixed'" % (os.path.basename(p), fix["bug"], fix["bug"]))
                text[hit[0]] = t.replace(e["old"], e["new"])
        os.makedirs(d, exist_ok=True)
        for f, t in text.items():
            out[f] = os.path.join(d, os.path.basename(f))
            with open(out[f], "w") as o:
                o.write(t)
        return out

    def listing(self):
        if self._list is None:
            self._list = self.cfg.file_list()
        return self._list

    def bind_file(self, ports, path):
        """One observer per port, bound to the top: the design is not modified."""
        c = self.cfg
        valid = dict(c.p.items("valid")) if c.p.has_section("valid") else {}
        names = {p[key] for p in ports for key in ("name", "root") if key in p}
        unknown = sorted(set(valid) - names)
        if unknown:
            raise Stop("[valid]: %s is not a pin of %s" % (unknown[0], c.top))
        with open(path, "w") as f:
            f.write("// generated: observes every pin of %s\n" % c.top)
            for i, p in enumerate(ports):
                gate = valid.get(p["name"], valid.get(p.get("root")))
                value = "(%s) ? %s : '0" % (gate, p["name"]) if gate else p["name"]
                f.write("bind %s argos_pin #(.IDX(%d), .W($bits(%s)), .OUT(%d)) argos_pin_%d (.clk(%s), .v(%s));\n" % (
                    c.top, i, p["name"], p["dir"] == "output", i, c.clock, value))
            f.write("bind %s argos_pin_end argos_pin_end_i ();\n" % c.top)

    def top_ports(self):
        from .svread import Reader
        for f in self.cfg.rtl_files():
            for m in Reader(open(f, errors="replace").read(), self.cfg.words("project", "defines")).modules:
                if m.name == self.cfg.top:
                    return expand_ports(self.cfg, m.ports)
        raise Stop("module %s not found in the RTL files" % self.cfg.top)

    def prepare(self, name, replace=None):
        """A build directory with its file list. replace: original RTL file -> file to compile instead."""
        d = os.path.join(self.cfg.work, "build", name)
        os.makedirs(d, exist_ok=True)
        current = self.rtl()
        use = dict((k, (replace or {}).get(k, v)) for k, v in current.items())
        self.bind_file(self.top_ports(), os.path.join(d, "argos_pins.sv"))
        lines, seen, last = [os.path.join(HERE, "sv", "argos_mut_pkg.sv")], set(), None
        for k, v in self.listing():
            if k == "file":
                real = os.path.normpath(v)
                hit = [f for f in use if os.path.realpath(f) == os.path.realpath(real)]
                lines.append(use[hit[0]] if hit else real)
                if hit:
                    seen.add(hit[0])
                    last = len(lines)
            else:
                lines.append(v)
        missing = [f for f in use if f not in seen]
        if missing:
            raise Stop("these RTL files are not in the file list, so nothing would be tested on them:\n  " +
                       "\n  ".join(missing[:10]))
        lines.insert(last, os.path.join(d, "argos_pins.sv"))
        with open(os.path.join(d, "files.f"), "w") as f:
            f.write("\n".join(lines) + "\n")
        stamp = digest([l for l in lines if os.path.exists(l)], self.cfg.root) + digest([os.path.join(d, "argos_pins.sv")], d)
        # A define or the order of include directories can change the binary
        # even if every explicitly listed source is unchanged.
        options = [(i, v.replace(self.cfg.root + os.sep, "{root}/").replace(HERE + os.sep, "{argos}/"))
                   for i, (k, v) in enumerate(self.listing()) if k == "opt"]
        build = [self.cfg.get("sim", "build"), self._includes(), options]
        stamp += hashlib.sha256(json.dumps(build).encode()).hexdigest()[:16]
        return d, stamp

    def _includes(self):
        """Included files count too: a change in a .svh must rebuild."""
        paths = []
        for k, v in self.listing():
            if k != "opt":
                continue
            if v.startswith("-v "):
                paths.append(v[3:])
            if v.startswith(("+incdir+", "-incdir ", "-y ")):
                dirs = v[8:].split("+") if v.startswith("+incdir+") else [v.split(" ", 1)[1]]
                for d in dirs:
                    if d and os.path.isdir(d):
                        paths += [os.path.join(d, f) for f in sorted(os.listdir(d)) if f.endswith((".svh", ".vh", ".h", ".inc", ".sv", ".v"))]
        return digest(paths, self.cfg.root)

    def build(self, wanted, quiet=False):
        """wanted: list of (name, replace). Returns {name: None or error text}. Unchanged builds are reused."""
        if self.bench_top == self.cfg.top:
            raise Stop("the simulator top must be a test bench instantiating the DUT %s" % self.cfg.top)
        jobs, names, out, stamps = [], [], {}, {}
        for name, replace in wanted:
            d, stamp = self.prepare(name, replace)
            stamps[name] = stamp
            ok = os.path.join(d, "ok")
            if os.path.exists(ok) and open(ok).read() == stamp:
                out[name] = None
                continue
            if os.path.exists(ok):
                os.remove(ok)
            names.append(name)
            jobs.append((d, self.cfg.command("sim", "build", files="-f " + os.path.join(d, "files.f"), build=d)))
        codes = self.farm.run(jobs, "build", self.cfg.num("sim", "build_timeout_s", 7200),
                              at_once=self.cfg.num("farm", "max_builds", 4)) if jobs else []
        for name, (d, _), code in zip(names, jobs, codes):
            text = ""
            for f in ("run.out", "build.log"):
                p = os.path.join(d, f)
                if os.path.exists(p):
                    text += open(p, errors="replace").read()
            if code == 0:
                with open(os.path.join(d, "ok"), "w") as f:
                    f.write(stamps[name])
                out[name] = None
            else:
                out[name] = text or "the build was lost"
        return out

    def build_or_stop(self, name="plain", replace=None):
        err = self.build([(name, replace)])[name]
        if err is not None:
            bad = [l for l in err.splitlines() if re.search(r"\*[EF],|^%Error|error:|Killed", l)][:12] or err.splitlines()[-12:]
            raise Stop("the build failed. Full log: %s\n  %s" % (
                os.path.join(self.cfg.work, "build", name, "build.log"), "\n  ".join(bad)))
        return os.path.join(self.cfg.work, "build", name)

    # -- simulations
    def command(self, name, d, test, seed, extra=""):
        args = "+UVM_TESTNAME=%s +ARGOS_EVIDENCE=%s %s" % (test, os.path.join(d, "evidence.txt"),
                                                           extra.replace("{ledger}", self.cfg.ledger))
        if self.cfg.flag("crossings", "triples"):
            args += " +ARGOS_TRIPLES"
        return self.cfg.command("sim", "run", build=os.path.join(self.cfg.work, "build", name), dir=d,
                                log=os.path.join(d, "run.log"), test=test, seed=seed, args=args)

    def run(self, name, runs, label="run", keep=True, typical_s=None, limit=None):
        """runs: list of (directory, test, seed, extra arguments). Returns Run objects in the same order."""
        jobs, positions, out = [], [], []
        for d, test, seed, extra in runs:
            if os.path.isdir(d):
                shutil.rmtree(d)
            os.makedirs(d)
            # The UVM driver silently falls back to random traffic if its target file is absent.
            target = re.search(r"(?:^|\s)\+ARGOS_WANT=\{ledger\}/(aims/\S+)", extra)
            if target and not os.path.isfile(os.path.join(self.cfg.ledger, target.group(1))):
                missing = Run(d)
                missing.why = "missing crossing target: restore " + target.group(1) + " in the ledger"
                out.append(missing)
                continue
            jobs.append((d, self.command(name, d, test, seed, extra)))
            positions.append(len(out))
            out.append(None)
        codes = self.farm.run(jobs, label, limit or self.limit, typical_s)
        if len(codes) != len(jobs):
            raise Stop("incomplete %s batch: expected %d return codes, received %d" % (label, len(jobs), len(codes)))
        for pos, (d, _), code in zip(positions, jobs, codes):
            out[pos] = verdict(d, code, self.need_evidence, self.bench_top)
            if self.monitor is not None:
                from .monitor import apply
                apply(out[pos])
        if not keep:
            for r in out:
                if r.fault_verdict() != "noresult":
                    shutil.rmtree(r.dir, ignore_errors=True)
        return out


def last_events(path, msg, n=18):
    """The events that lead to a failure: those around the cycles where a rule was applied, and the last ones of each kind.
    Returns [(cycle, name, detail)]."""
    m = re.search(r"\(cycle (\d+)\)", msg or "")
    if not m or not os.path.exists(path):
        return []
    end, rows, last = int(m.group(1)), [], {}
    for l in open(path):
        p = l.rstrip().split(None, 2)
        if p and int(p[0]) <= end:
            rows.append((int(p[0]), p[1], p[2] if len(p) > 2 else ""))
    near = [int(c) for c in re.findall(r"in cycle (\d+)", msg)[:3]]
    keep = set(i for i, r in enumerate(rows) if any(-2 <= r[0] - c <= 1 for c in near[:1]) or r[0] in near)
    for i in range(len(rows) - 1, -1, -1):
        last[rows[i][1]] = last.get(rows[i][1], 0) + 1
        if last[rows[i][1]] <= 2 and len(keep) < n:
            keep.add(i)
    return [rows[i] for i in sorted(keep)]


def show(r, test, seed):
    """The short answer an agent reads instead of the log."""
    say("%-5s %s seed %s%s" % (r.status.upper(), test, seed, "  (%d checks, %d cycles)" % (
        sum(a for a, _ in r.checks.values()), r.cycles) if r.checks else ""))
    if r.status in ("fail", "hang"):
        say("  %s: %s" % (r.id, r.msg), "  signature %s" % r.sig)
        ev = last_events(os.path.join(r.dir, "events.txt"), r.msg)
        if ev:
            say("  the events that lead to it (cycle, event):", *["    %d %s %s" % e for e in ev])
    if r.status == "none":
        say("  " + r.why, "  A run without a verdict proves nothing.")
    say("  log %s" % os.path.join(r.dir, "run.log"))
