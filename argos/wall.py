#!/usr/bin/env python3
"""The wall between the roles, run as a PreToolUse hook:  python3 argos/wall.py <role>

Whoever writes a check must not see the RTL, or the check ends up describing the design instead of the
specification. Whoever plants faults must not see the environment. A rule in a prompt gets forgotten; this one refuses
the tool call. It understands the payloads of Claude Code and of Copilot. In doubt, it refuses."""
import json
import os
import re
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from argos.cfg import Config, Stop  # noqa: E402
from argos.heard import HOME  # noqa: E402

RAW = r"(?:^|[\s;|&(/])(xrun|irun|xmsim|xmvlog|xmelab|imc|vmanager|vsim|vcs|verilator|jg|jaspergold|bsub|bkill|bmod)\b"
# subcommands of argos that show neither the RTL nor who is who in a question
BLIND = {"reader": ("spec", "req", "question", "help", "events", "next"),
         "spec-reviewer": ("spec", "question", "help"),
         "second-reader": ("spec", "req", "help"),
         "oracle": ("spec", "req", "question", "help", "events", "ask", "answer", "run", "regress", "cross", "next", "hunt"),
         "saboteur": ("spec", "req", "help", "sabotage", "next")}
READ = re.compile(r"read|view|open|list|^ls$|glob|grep|search|find|fetch|usages|symbol", re.I)
WRITE = re.compile(r"edit|write|create|replace|insert|patch|delete|rename|move|notebook", re.I)
EXEC = re.compile(r"bash|terminal|shell|exec|run|command|task", re.I)


def strings(x):
    if isinstance(x, str):
        yield x
    elif isinstance(x, dict):
        for v in x.values():
            for s in strings(v):
                yield s
    elif isinstance(x, list):
        for v in x:
            for s in strings(v):
                yield s


def stores(d):
    """The .git and .svn folders above a folder."""
    out, d = [], os.path.realpath(d)
    while d != os.path.dirname(d):
        out += [os.path.join(d, x) for x in (".git", ".svn") if os.path.exists(os.path.join(d, x))]
        d = os.path.dirname(d)
    return out


class Wall(object):
    def __init__(self, cfg, role):
        self.cfg, self.role = cfg, role
        w, l = cfg.work, cfg.ledger
        monitors = [cfg.dir(p) for p in cfg.words("monitor", "sources")]
        tb = [cfg.dir(p) for p in cfg.words("wall", "environment", "tb")] + monitors
        dirs = sorted(set(os.path.dirname(f) for f in cfg.rtl_files()))
        store = sorted(set(x for d in dirs for x in stores(d)))      # Git and SVN keep a copy of the design there
        dirs = [d for d in dirs if not self.holds(d, tb + cfg.spec_files() + [cfg.path])]       # a flat repository: close the files, not the folder
        rtl = dirs + cfg.rtl_files()
        self.checks = [cfg.dir(p) for p in cfg.words("wall", "checks", "")] + monitors
        secret = [os.path.join(w, "sealed"), os.path.join(l, "sealed")]
        copies = [os.path.join(w, x) for x in ("injected", "rtl_fixed", "build", "ask", "campaign")]
        about_rtl = [os.path.join(l, x) for x in ("faults.jsonl", "hunts.jsonl", "bugs.jsonl", "fixes", "exams.jsonl")]
        about_rtl.append(os.path.join(w, "coverage.json"))
        automatic = os.path.join(w, "auto")
        self.never_read = list(secret)
        if role != "lead":
            self.never_read.append(automatic)                     # simulation logs may disclose the design or the checks
        if role == "second-reader":
            self.never_read += [l] + tb
        if role == "spec-reviewer":
            self.never_read += tb + [w] + [os.path.join(l, x) for x in ("requirements.jsonl", "questions.jsonl")]
        if role in ("reader", "second-reader", "oracle", "spec-reviewer"):
            self.never_read += rtl + store + copies + about_rtl
        if role == "saboteur":
            self.never_read += tb + [w] + about_rtl
        if role == "skeptic":
            self.never_read += [os.path.join(l, "hunts.jsonl")]
        here = os.path.dirname(os.path.abspath(__file__))
        self.never_write = rtl + [cfg.path, l, here, automatic, os.path.join(w, "coverage.json"), os.path.join(w, "auto-lead.json"),
                                  os.path.join(w, "cards"), HOME] + cfg.spec_files()
        self.dependencies = []
        # A Git dependency belongs to its own project, including any bench bundled with it.
        if os.path.isfile(os.path.join(cfg.root, ".gitmodules")):
            from argos.sources import listed
            self.dependencies = [s.dir(cfg.root) for s in listed(cfg) if s.kind == "git"]
            self.never_write += self.dependencies
        if role != "oracle":
            self.never_write += self.checks
        if role in ("reader", "second-reader", "skeptic", "saboteur", "lead", "guide"):
            self.never_write += tb

    @staticmethod
    def inside(p, roots):
        p = os.path.realpath(p)
        return any(p == os.path.realpath(r) or p.startswith(os.path.realpath(r) + os.sep) for r in roots)

    @staticmethod
    def holds(p, roots):
        p = os.path.realpath(p)
        return any(os.path.realpath(r).startswith(p.rstrip(os.sep) + os.sep) for r in roots)

    def paths(self, args, cwd):
        for k, v in args.items() if isinstance(args, dict) else []:
            if re.search(r"path|file|uri|dir|folder|include", k, re.I):
                for s in strings(v):
                    s = re.sub(r"^file://", "", s)
                    yield k, s if os.path.isabs(s) else os.path.join(cwd, s)

    def judge(self, tool, args, cwd):
        """None when allowed, otherwise the reason."""
        if re.search(r"^(task|agent)$|subagent", tool, re.I):
            return None if self.role in ("lead", "none") else "only the lead starts agents"
        got = list(self.paths(args, cwd))
        if EXEC.search(tool) and not WRITE.search(tool) and not re.search(r"^read|^view", tool, re.I):
            cmd = " ".join(strings(args.get("command", args) if isinstance(args, dict) else args))
            return self.command(cmd)
        if WRITE.search(tool):
            if self.role == "spec-reviewer":
                return "record findings with argos spec audit --questions or argos question add"
            text = " ".join(strings(args))
            for f in re.findall(r"\*\*\* (?:Update|Add|Delete) File: (.+)", text):
                got.append(("patch", f if os.path.isabs(f) else os.path.join(cwd, f)))
            if self.role == "second-reader":
                paths = [os.path.realpath(p) for _, p in got]
                if not paths or any(os.path.dirname(p) != os.path.realpath(self.cfg.root) or os.path.exists(p) or
                                    not re.fullmatch(r"argos-answers-\d+\.json", os.path.basename(p)) for p in paths):
                    return "the second reader can only create a new argos-answers-<number>.json in the project root"
            for _, p in got:
                if self.inside(p, self.never_write):
                    return self.reason(p, "write")
                if self.inside(p, self.never_read):
                    return self.reason(p, "read")
            return None
        if READ.search(tool):
            for _, p in got:
                p = p.split("*")[0].rstrip("/") or "/"
                if self.inside(p, self.never_read):
                    return self.reason(p, "read")
            wide = re.search(r"glob|grep|search|find|usages|symbol", tool, re.I)
            if wide and self.role in BLIND:
                if not got:
                    return "as %s, give the folder to search: a search everywhere would show what you must not see" % self.role
                for _, p in got:
                    if self.holds(p.split("*")[0], self.never_read):
                        return "as %s, search a smaller folder: this one holds files you must not see" % self.role
        return None

    def command(self, cmd):
        if re.search(r"\bargos\b.*\bcoverage\s+import\b", cmd):
            return "external measurements must be imported by the user or CI"
        if self.role != "lead" and re.search(r"\bargos(?:\s+(?:-q|--quiet|(?:-c|--config)\s+\S+))*\s+(?:bg\s+)?auto\b", cmd):
            return "only the lead runs the verification plan"
        if re.search(r"argos(?:\.\w+)?(?:\s+-c\s+\S+|\s+-q|\s+--quiet)*\s+(?:approve\s+\S+\s+[^\s;|&]|reject\b|question\s+answer\b)", cmd):
            return "this decision belongs to a person. Leave it, and go on with the tasks that do not depend on it"
        if re.search(r"argos\b.*\sdecide\b|\bheard\.py\b|\.argos\b", cmd):
            return "this decision belongs to a person, who types it in a terminal"
        if self.role not in ("guide", "none") and re.search(r"argos(?:\.\w+)?(?:\s+-\S+(?:\s+\S+)?)*\s+(?:card|heard)\b", cmd):
            return "only the agent 'guide' talks to the person about decisions"
        if self.role not in ("guide", "none") and re.search(r"argos\b.*\sconfig\s+[\w.]+\s+\S", cmd):
            return "the configuration belongs to the person. Say what should change, and why"
        if self.role != "oracle" and re.search(r"argos\b.*\sreq\s+checked\b", cmd):
            return "only the oracle, who writes the checks, can say that a check fits"
        if self.role in BLIND:
            m = re.match(r"^\s*(?:cd \S+ && )?(?:python3?(?:\.\d+)? -m argos|(?:\./|\S*/)?argos)\s+(?:-c \S+ )?(\S+)[^;&|`$<>\n]*$", cmd)
            if m and m.group(1) in BLIND[self.role]:
                if self.role == "second-reader" and re.search(r"\bspec\s+audit\b", cmd):
                    return "audit includes answers from the first reader"
                if self.role == "spec-reviewer" and not re.match(r"(?:spec\s+(?:show|diff|search|audit)|question\s+(?:list|add)|help)\b", cmd[m.start(1):]):
                    return "only inspect the specification and raise questions"
                if self.role == "second-reader" and not re.search(r"\bargos\b.*\s(spec\s|req\s+(quiz|grade)\b|help)", cmd):
                    return "the answers of the first reader are closed to you: use argos spec, argos req quiz and argos req grade"
                if self.role == "oracle" and re.search(r"\shunt\s+(?!close\b)", cmd):
                    return "as oracle, only 'argos hunt close' is open to you: the rest quotes the RTL"
                return None
            return "as %s, the only commands are: python3 -m argos %s" % (self.role, " | ".join(BLIND[self.role]))
        m = re.search(RAW, cmd)
        if m:
            return "do not call %s directly: argos runs it with the right limits and reads the result. See 'argos help'" % m.group(1)
        for w in re.findall(r"[^\s'\"=;|&<>()]+", cmd):
            p = w if os.path.isabs(w) else os.path.join(self.cfg.root, w)
            if self.inside(p, self.never_read):
                return self.reason(p, "read")
        for w in re.findall(r"(?:>>?|\btee(?: -a)?|\brm(?: -\w+)*|\bmv|\bcp|\bsed -i\S*|\bpatch|\btruncate)\s+([^;|&]+)", cmd):
            for x in w.split():
                p = x if os.path.isabs(x) else os.path.join(self.cfg.root, x)
                if self.inside(p, self.never_write):
                    return self.reason(p, "write")
        return None

    def reason(self, p, what):
        r = os.path.relpath(p, self.cfg.root)
        if what == "write":
            if self.inside(p, [self.cfg.ledger]):
                return "%s is written by argos only: use its commands, they check what you record" % r
            if self.inside(p, self.dependencies):
                return ("%s belongs to a read-only Git submodule. Work on the parent project's tb/ copy. "
                        "If missing, ask the owner to copy the bench and update files and [wall].") % r
            if self.checks and self.inside(p, self.checks):
                return "%s holds the checks: only the oracle, who has not seen the RTL, may change them" % r
            return "%s must not be changed by an agent" % r
        return {"spec-reviewer": "audit the specification independently: %s is closed to you",
                "reader": "you read the specification, not the design: %s is closed to you",
                "second-reader": "you answer from the specification alone: %s is closed to you",
                "oracle": "the checks come from the specification alone: %s is closed to you",
                "saboteur": "you must not know how the environment looks for faults: %s is closed to you",
                "skeptic": "form your own opinion first: %s is closed to you"}.get(self.role, "%s is sealed") % r


def note(cfg, role, tool, why):
    """A trace of each call, so that 'argos guard' can tell whether the wall is really there."""
    try:
        os.makedirs(cfg.work, exist_ok=True)
        with open(os.path.join(cfg.work, "wall.log"), "a") as f:
            f.write("%d %s %s %s\n" % (time.time(), role, tool, "refused, " + why if why else "ok"))
    except OSError:
        pass


def last_seen(cfg):
    """Seconds since the wall was last asked, or None."""
    try:
        with open(os.path.join(cfg.work, "wall.log")) as f:
            return time.time() - int(f.readlines()[-1].split()[0])
    except (OSError, IndexError, ValueError):
        return None


def guard_receipt(cfg, role, tool, args, session):
    """Issue a single-use receipt for the specific guard or auto command."""
    if not EXEC.search(tool) or role not in ("lead", "guide") or not isinstance(args, dict):
        return
    cmd = args.get("command", "")
    if not isinstance(cmd, str):
        return
    match = re.fullmatch(r"\s*(?:cd [^;&|\n]+ && )?(?:python3?(?:\.\d+)? -m argos|(?:\S*/)?argos)"
                         r"(?:\s+(?:-q|--quiet|(?:-c|--config)\s+\S+))*\s+"
                         r"(?:guard\s+--agent(?:\s+(lead|guide))?|(?:bg\s+)?(auto))\s*", cmd)
    if not match or (match.group(1) or "lead") != role:
        return
    os.makedirs(cfg.work, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=cfg.work, delete=False) as f:
        json.dump({"time": time.time(), "session": session, "config": os.path.realpath(cfg.path)}, f)
    os.replace(f.name, os.path.join(cfg.work, (match.group(2) or "guard") + "-" + role + ".json"))


def consume_guard(cfg, role, action="guard"):
    """Consume once, even if two processes try to check the same receipt."""
    path = os.path.join(cfg.work, action + "-" + role + ".json")
    try:
        with tempfile.TemporaryDirectory(dir=cfg.work) as tmp:
            consumed = os.path.join(tmp, "receipt")
            os.replace(path, consumed)
            with open(consumed) as f:
                data = json.load(f)
        session = os.environ.get("CLAUDE_CODE_SESSION_ID") or os.environ.get("COPILOT_SESSION_ID")
        return (0 <= time.time() - data["time"] <= 60 and data["config"] == os.path.realpath(cfg.path)
                and (not session or data["session"] == session))
    except (OSError, ValueError, KeyError, TypeError):
        return False


def seen(cfg, role, seconds):
    """Has the wall seen this role in the last seconds?"""
    try:
        with open(os.path.join(cfg.work, "wall.log")) as f:
            return any(len(parts) == 4 and parts[1] == role and parts[3] == "ok" and 0 <= time.time() - int(parts[0]) <= seconds
                       for parts in (line.split() for line in f.readlines()[-40:]))
    except (OSError, IndexError, ValueError):
        return False


def main(argv, stdin):
    role, judged = argv[1] if len(argv) > 1 else "none", False
    try:
        d = json.load(stdin)
        tool = d.get("tool_name") or d.get("toolName") or ""
        args = d.get("tool_input") if "tool_input" in d else d.get("toolArgs", {})
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except ValueError:
                args = {"command": args}
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        path = os.environ.get("ARGOS_CONFIG") or os.path.join(root, "argos.cfg")
        if role == "guide" and not os.path.exists(path):         # not installed yet: nothing to protect, and somebody needs help
            return 0
        cfg = Config(path)
        try:
            w = Wall(cfg, role)
        except Stop:
            if role != "guide":
                raise
            w = Wall.__new__(Wall)                               # argos.cfg is not finished, and the guide helps to finish it
            w.cfg, w.role, w.checks, w.never_read, w.dependencies = cfg, role, [], [], []
            w.never_write = [HOME, os.path.dirname(os.path.abspath(__file__))]
        why = w.judge(tool, args or {}, d.get("cwd") or os.getcwd())
        if not why:
            guard_receipt(cfg, role, tool, args, d.get("session_id") or d.get("sessionId"))
        judged = True
        note(cfg, role, tool, why)
    except SystemExit as x:
        why = str(x)
    except Exception as x:                                       # in doubt, refuse
        why = "the wall could not read this call (%s: %s)" % (type(x).__name__, x)
    if not why:
        return 0
    why = "Argos: " + why
    print(json.dumps({"permissionDecision": "deny", "permissionDecisionReason": why,
                      "hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                             "permissionDecisionReason": why}}))
    sys.stderr.write(why + "\n")
    return 0 if judged and argv[2:] == ["copilot"] else 2        # Copilot shows the agent the reason only with 0


if __name__ == "__main__":
    sys.exit(main(sys.argv, sys.stdin))
