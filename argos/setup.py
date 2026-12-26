"""Installs the agents and the skills for the tool in use:  python3 -m argos setup --for claude | copilot"""
import json
import os
import re
import shutil

from . import __version__
from .cfg import Stop, say
from .farm import sh

HERE = os.path.dirname(os.path.abspath(__file__))
CLAUDE = {"read": "Read", "search": "Grep, Glob", "edit": "Edit, Write", "execute": "Bash", "agent": "Agent", "ask": "AskUserQuestion"}
COPILOT = {"read": "read", "search": "search", "edit": "edit", "execute": "execute", "agent": "agent", "ask": "ask_user', 'vscode/askQuestions"}

PERSON = ("argos-results", "argos-decide", "argos-bug", "argos-help")              # the skills of the guide
START = "argos-start"                                            # only in the plugin: it brings Argos in a project

VERIFY = """---
name: argos-verify
description: Start or resume verification of this block with Argos
agent: lead
---
Run the Argos verification workflow from the current project state. Continue independent
work while decisions are pending. Leave approvals and sign-off to me. Summarize the
result, pending decisions and any blocker, with the HTML report path when available.
"""

FACTS = """# Argos

Facts that you cannot guess. For everything else, look in the files.

- `python3 -m argos next` says what to do and which agent does it. `python3 -m argos help` lists the commands.
- For a verification request, choose `lead`. Only lead runs `python3 -m argos auto`. People decide and sign.
- The specification decides what is right. The RTL never does. If the specification is silent: `python3 -m argos question add`.
- Simulations go through argos, which handles the simulator, LSF or this machine, and the verdict. Never call xrun, verilator, imc, jg or bsub yourself.
- `argos_data/` is the memory of the project. Only argos writes in it.
- Any number (runs, coverage, detection, bugs) comes from an argos command. Never from you.
- A test that passes proves nothing on its own. What counts: would it have failed if the design were wrong?
"""


PLUGIN_WALL = '''#!/usr/bin/env python3
"""A plugin runs its hooks from its own folder. This finds the project of the conversation, and asks the wall that is there."""
import glob
import json
import os
import subprocess
import sys

data = sys.stdin.read()
try:
    here = json.loads(data).get("cwd") or ""
except ValueError:
    here = ""
here = os.path.abspath(here or os.environ.get("COPILOT_PROJECT_DIR") or os.environ.get("CLAUDE_PROJECT_DIR") or ".")
found, up = [], here
while not found:
    found = glob.glob(os.path.join(up, "argos", "wall.py"))
    if up == os.path.dirname(up):
        break
    up = os.path.dirname(up)
for n in range(1, 5):
    found = found or sorted(glob.glob(os.path.join(here, *(["*"] * n + ["argos", "wall.py"]))))
if found:                                                        # without Argos in the project, there is nothing to protect
    p = subprocess.Popen([sys.executable, found[0]] + sys.argv[1:], stdin=subprocess.PIPE)
    p.communicate(data.encode("utf-8"))
    sys.exit(p.returncode)
'''

PLUGIN_README = """# Argos for Copilot

Argos verifies a digital block with agents, and shows why its result can be trusted. This plugin is your side of it: you ask, you
see the result, you decide. It holds everything, and it uses no MCP server.

## What you can ask

Choose the agent `guide` and write in your own words, or type a command.

| You want | You write | Command |
|---|---|---|
| to start | Verify https://server/ip/uart.git (or an SVN address). Or: put Argos in this project | `/argos-start` |
| to know where it stands | Can I sign? Why is REQ-012 not verified? | `/argos-results` |
| to take your decisions | What waits for me? | `/argos-decide` |
| to tell the designer | Explain BUG-001. Give me the ticket | `/argos-bug` |
| to understand | What is a crossing? The hooks do not run, why? | `/argos-help` |

The verification itself is the work of the agent `lead`, which `/argos-start` installs in the project.

## Install

1. VS Code: command "Chat: Install Plugin from Source", then the Git repository or the folder that holds these files.
   Copilot CLI: `copilot plugin marketplace add <owner/repository, or folder>`, then `copilot plugin install argos@argos`.
2. Open the folder of your project, and trust it when you are asked. Your answers are heard without that, but the wall that hides
   the RTL from the agent who writes the checks is not there, and Copilot does not say so.
3. Choose the agent `guide`: "Put Argos in this project".

It needs `python3`, 3.6 or later, and nothing else. Simulations need Xcelium or Verilator, on LSF or on one Linux machine.

## What happens to your answers

A hook (`scripts/heard.py`) keeps the question that was on your screen and what you answered. Argos records it only if the question
was its own text, word for word, with its own choices: the agent cannot report another answer. The line `[argos ...]` at the end of
a card links your answer to the card. You can change a decision later: ask for the item by its name.

In a terminal, `python3 -m argos decide` shows the same cards.

## What is in it

`com.github.copilot/agents/guide.agent.md` is the agent, `skills/` its five skills, `scripts/` the two hooks, `kit/argos/` the scripts that
`/argos-start` copies in a project. Written by `python3 -m argos plugin`. To update a project after a new version: `/argos-start`, "update".
"""


def split(path):
    text = open(path, encoding="utf-8").read()
    m = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.S)
    head = dict(l.split(": ", 1) for l in m.group(1).splitlines())
    return head, m.group(2)


def claude_agent(h, body):
    out = ["---", "name: " + h["name"], "description: " + h["description"],
           "tools: " + ", ".join(CLAUDE[t] for t in h["tools"].split())]
    if h.get("skills"):
        out += ["skills:"] + ["  - " + s for s in h["skills"].split()]
    out += ["hooks:", "  PreToolUse:", '    - matcher: "*"', "      hooks:", "        - type: command",
            "          command: 'python3 \"$CLAUDE_PROJECT_DIR\"/argos/wall.py %s'" % h["name"]]
    if h["name"] == "guide":
        out += ["  PostToolUse:", '    - matcher: "AskUserQuestion"', "      hooks:", "        - type: command",
                "          command: 'python3 \"$CLAUDE_PROJECT_DIR\"/argos/heard.py'"]
    return "\n".join(out + ["---", ""]) + body


def home(root):
    """Copilot runs hooks from the root of the repository: where is the project from there?"""
    code, out = sh(["git", "-C", root, "rev-parse", "--show-prefix"], 30)
    return out.strip().rstrip("/") if code == 0 else ""


def copilot_agent(h, body, where=""):
    out = ["---", "name: " + h["name"], "description: " + h["description"],
           "tools: [%s]" % ", ".join("'%s'" % COPILOT[t] for t in h["tools"].split())]
    if h["name"] not in ("lead", "guide"):                       # the lead calls the others: the person sees two names, not nine
        out.append("user-invocable: false")
    if h["name"] == "lead":
        from .auto import SPECIALISTS
        out.append("agents: [%s]" % ", ".join(SPECIALISTS))
    if h["name"] in ("second-reader", "spec-reviewer", "skeptic", "hunter"):
        out += ["# Give this agent another model than the reader and the oracle, from another vendor if you can:",
                "# model: ['<name in your model picker>']"]
    out += ["hooks:", "  PreToolUse:", "    - type: command", "      timeout: 60"]
    if where is None:                                            # in the plugin: the script looks for the project
        out.append("      command: 'python3 \"${PLUGIN_ROOT:-.}/scripts/wall.py\" guide copilot'")
    else:
        out.append("      command: 'd=\"%s\"; [ -f \"$d/argos/wall.py\" ] || d=.; python3 \"$d/argos/wall.py\" %s copilot'" % (where or ".", h["name"]))
        if h["name"] == "guide":
            out += ["  PostToolUse:", "    - type: command", '      matcher: "AskUserQuestion|ask_user|.*askQuestions"',
                    "      command: 'd=\"%s\"; [ -f \"$d/argos/heard.py\" ] || d=.; python3 \"$d/argos/heard.py\"'" % (where or ".")]
    return "\n".join(out + ["---", ""]) + body


def plugin(out):
    """The Copilot plugin, in the open format Agent Plugins 1.0: help, and the decisions of the person in the chat. No MCP."""
    h, body = split(os.path.join(HERE, "agents", "guide.md"))
    about = "Verification of digital blocks with agents: see whether it can be signed, take your decisions in the chat, send bugs to the designer."
    files = {"plugin.json": json.dumps({
        "$schema": "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json", "name": "argos", "version": __version__,
        "description": about}, indent=2) + "\n",
        "com.github.copilot/agents/guide.agent.md": copilot_agent(h, body, None),
        "com.github.copilot/hooks/hooks.json": json.dumps({"version": 1, "hooks": {"postToolUse": [{
            "type": "command", "matcher": "ask_user|AskUserQuestion|.*askQuestions", "timeoutSec": 30,
            "bash": 'python3 "${PLUGIN_ROOT}/scripts/heard.py"', "powershell": 'python "${PLUGIN_ROOT}/scripts/heard.py"'}]}}, indent=2) + "\n",
        "scripts/heard.py": open(os.path.join(HERE, "heard.py"), encoding="utf-8").read(), "scripts/wall.py": PLUGIN_WALL,
        ".github/plugin/marketplace.json": json.dumps({"name": "argos", "owner": {"name": "Your team"}, "plugins": [
            {"name": "argos", "source": "./", "version": __version__, "description": about}]}, indent=2) + "\n",
        "README.md": PLUGIN_README}
    for d, ds, fs in os.walk(HERE):
        ds[:] = [x for x in ds if x != "__pycache__"]
        for f in fs:
            p = os.path.join(d, f)
            name = os.path.relpath(p, HERE).replace(os.sep, "/")
            files["kit/argos/" + name] = open(p, encoding="utf-8").read()
            if name.startswith("skills/") and name.split("/")[1] in PERSON + (START,):
                files[name] = files["kit/argos/" + name]
    example = os.path.join(HERE, "example") if os.path.isdir(os.path.join(HERE, "example")) else os.path.join(HERE, os.pardir, "demo", "tb")
    for f in sorted(os.listdir(example)) if os.path.isdir(example) else []:
        files["kit/argos/example/" + f] = open(os.path.join(example, f), encoding="utf-8").read()
    for old in ("skills", "kit"):                                # nothing stays from an earlier version
        if os.path.exists(os.path.join(out, "plugin.json")) and os.path.isdir(os.path.join(out, old)):
            shutil.rmtree(os.path.join(out, old))
    for f, t in sorted(files.items()):
        write(os.path.join(out, f), t, True)
    say("written %s, %d files" % (out, len(files)), "", "VS Code:      command 'Chat: Install Plugin from Source', then this folder or its Git repository",
        "Copilot CLI:  copilot plugin marketplace add %s" % os.path.abspath(out), "              copilot plugin install argos@argos", "", "Then open your project, trust the folder, choose the agent 'guide' and write: put Argos in this project. Or: can I sign?")


def write(path, text, force):
    old = open(path, encoding="utf-8").read() if os.path.exists(path) else None
    if old is not None and old != text and not force:
        return "kept    " + path + "   (you changed it; --force replaces it)"
    model = re.search(r"^model:.*$", old or "", re.M)            # the model that a person gave to an agent survives an update
    if model and path.endswith(".md") and not re.search(r"^model:", text, re.M):
        text = re.sub(r"\A(---\n.*?\n)(---\n)", lambda m: m.group(1) + model.group(0) + "\n" + m.group(2), text, 1, re.S)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return "written " + path


def setup(tool, force=False, root=".", guide=False):
    done = []

    def tell(line):
        """One line for what was kept, a count for what was written."""
        if line.startswith("kept"):
            say(line)
        else:
            done.append(line)
    if tool not in ("claude", "copilot"):
        raise Stop("setup --for claude   or   setup --for copilot")
    if os.path.realpath(os.path.join(root, "argos")) != os.path.realpath(HERE):
        raise Stop("run this command from the directory that holds argos/, the one where argos.cfg goes")
    agents = [split(os.path.join(HERE, "agents", f)) for f in sorted(os.listdir(os.path.join(HERE, "agents"))) if f.endswith(".md")]
    if not guide and tool == "copilot":
        agents = [x for x in agents if x[0]["name"] != "guide"]
    for h, body in agents:
        if tool == "claude":
            tell(write(os.path.join(root, ".claude", "agents", h["name"] + ".md"), claude_agent(h, body), force))
        else:
            tell(write(os.path.join(root, ".github", "agents", h["name"] + ".agent.md"), copilot_agent(h, body, home(root)), force))
    base = os.path.join(root, ".claude" if tool == "claude" else ".github", "skills")
    for s in sorted(os.listdir(os.path.join(HERE, "skills"))):
        if s == START or s in PERSON and tool == "copilot" and not guide:
            continue
        for d, _, fs in os.walk(os.path.join(HERE, "skills", s)):
            for f in fs:
                p = os.path.join(d, f)
                out = os.path.join(base, os.path.relpath(p, os.path.join(HERE, "skills")))
                tell(write(out, open(p, encoding="utf-8").read(), force))
    say("written: %d agents, and %d files for their skills, in %s" % (len(agents), len(done) - len(agents) if len(done) > len(agents) else 0,
                                                                     ".claude/" if tool == "claude" else ".github/"))
    facts = os.path.join(root, "CLAUDE.md" if tool == "claude" else os.path.join(".github", "copilot-instructions.md"))
    if os.path.exists(facts) and "# Argos" not in open(facts, encoding="utf-8").read():
        with open(facts, "a", encoding="utf-8") as f:
            f.write("\n" + FACTS)
        say("added to " + facts)
    elif not os.path.exists(facts):
        say(write(facts, FACTS, force))
    cfg = os.path.join(root, "argos.cfg")
    if not os.path.exists(cfg):
        from .guess import fill, look, report
        found = look(root)
        say(write(cfg, fill(open(os.path.join(HERE, "argos.cfg.example"), encoding="utf-8").read(), found), force), "")
        report(found)
        say("", "The lines that need your eyes are marked CHECK: python3 -m argos config")
    ignore = os.path.join(root, ".gitignore")
    have = open(ignore).read() if os.path.exists(ignore) else ""
    if "__pycache__" not in have:
        with open(ignore, "a") as f:
            f.write("__pycache__/\nwork/\n")
    if tool == "copilot":
        say(write(os.path.join(root, ".github", "prompts", "argos-verify.prompt.md"), VERIFY, force))
        vs = os.path.join(root, ".vscode", "settings.json")
        want = '{\n  "chat.useHooks": true,\n  "chat.useCustomizationsInParentRepositories": true\n}\n'
        if not os.path.exists(vs):
            say(write(vs, want, force))
        else:
            try:
                with open(vs, encoding="utf-8") as f:
                    settings = json.load(f)
            except ValueError:                                  # VS Code also accepts comments and trailing commas
                settings = {}
            if not isinstance(settings, dict) or settings.get("chat.useHooks") is not True:
                say("Kept %s. Check that chat.useHooks is true in VS Code." % vs)
        tasks = [{"label": "Argos: my decisions", "type": "process", "command": "python3", "args": ["-m", "argos", "decide"],
                  "presentation": {"focus": True, "panel": "dedicated"}, "problemMatcher": []},
                 {"label": "Argos: write the report", "type": "process", "command": "python3", "args": ["-m", "argos", "report"],
                  "problemMatcher": []}]
        vs = os.path.join(root, ".vscode", "tasks.json")
        if not os.path.exists(vs):
            say(write(vs, json.dumps({"version": "2.0.0", "tasks": tasks}, indent=2) + "\n", force))
    say("", "The wall between the agents is a hook. Without it, the agent who writes the checks could read the RTL.")
    if tool == "copilot":
        say("Trust this folder when Copilot asks: in a folder that is not trusted, hooks are silently ignored.",
            "If your version of VS Code also offers chat.useCustomAgentHooks, enable it.",
            "In VS Code, type /argos-verify or choose 'lead' and ask it to verify this block.")
        if not guide and not os.environ.get("ARGOS_PLUGIN"):
            say("For help and for your decisions in the chat, install the plugin: python3 -m argos plugin",
                "If plugins are not allowed: python3 -m argos setup --for copilot --guide")
    else:
        say("Run 'claude' once here and accept the trust dialog: hooks do not run in a folder that is not trusted, nor",
            "with 'claude -p'. Then:  claude --agent lead")
    say("Lead checks its hook automatically. Preview the work with 'python3 -m argos auto --plan'.")
