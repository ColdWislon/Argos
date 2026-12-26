"""From the address of a repository to a folder that is ready to open:  python3 -m argos start <address> [..]"""
import argparse
import glob
import os
import re
import shutil
import subprocess
import sys

from . import guess
from .cfg import Config, Stop, say
from .sources import fetch, link, parse, revision
from .tools import UVM, library, uvm

HERE = os.path.dirname(os.path.abspath(__file__))


def argos(root, *args):
    """A command of the scripts that were just copied, run in the project. Returns (code, text)."""
    p = subprocess.run([sys.executable, "-m", "argos"] + list(args), cwd=root, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, universal_newlines=True, env=dict((k, v) for k, v in os.environ.items() if k != "PYTHONPATH"))
    return p.returncode, p.stdout.strip()


def copy_bench(root, got, found, text):
    """Keep the upstream list and checkout intact. Compile the editable copy in the parent."""
    git = ["sources/" + s.name + "/" for s in got if s.kind == "git"]
    dirs = [d for d in found["environment"] if any(d.startswith(p) for p in git)]
    if not dirs:
        return text
    notice = "Copy the bench separately to tb/ and adjust [project] files and [wall] before editing checks."
    # Never copy a mixed source tree, a second checkout or links to design files.
    moves = {}
    for d in dirs:
        _, repo, relative = d.split("/", 2)
        match = guess.PLACE.search(relative)
        if not match:
            say("No dedicated bench directory found in " + d + ". " + notice)
            return text
        parent = "sources/%s/%s" % (repo, relative[:match.end(2)])
        moves[parent] = "tb"
    if len(moves) > 1:
        moves = {p: "tb/" + p[len("sources/"):] for p in moves}
    for p in moves:
        if any(f.startswith(p + "/") for f in found["rtl"]):
            say("Mixed bench and RTL in " + p + ". " + notice)
            return text
        for path, folders, files in os.walk(os.path.join(root, p)):
            if (".git" in folders + files or any(x.lower() in ("rtl", "design") for x in folders)
                    or any(os.path.islink(os.path.join(path, x)) for x in folders + files)):
                say("Unsafe to copy " + p + ". " + notice)
                return text

    def moved(path):
        for old, new in moves.items():
            if path == old or path.startswith(old + "/"):
                return new + path[len(old):]
        return path

    if found["files"]:
        try:
            entries = Config(os.path.join(root, "argos.cfg")).file_list(keep_env=True)
        except Stop as e:
            say(str(e), notice)
            return text

        def portable(path):
            if path.startswith(HERE + "/"):
                return "$ARGOS_HOME" + path[len(HERE):]
            if path == root or path.startswith(root + "/"):
                return "$ARGOS_ROOT/" + moved(os.path.relpath(path, root))
            return path

        lines = []
        for kind, value in entries:
            if kind == "file":
                value = portable(value)
            elif value.startswith("+incdir+"):
                value = "+incdir+" + "+".join(portable(d) for d in value[8:].split("+"))
            elif " " in value:
                option, path = value.split(" ", 1)
                value = option + " " + portable(path)
            lines.append(value)
        with open(os.path.join(root, "argos.f"), "w", encoding="utf-8") as f:
            f.write("// Parent bench and pinned sources, in original compile order.\n" + "\n".join(lines) + "\n")
        found["files"] = ["argos.f"]
        text = guess.setting(text, "project", "files", "argos.f", "CHECK compile order and paths")
    for old, new in moves.items():
        shutil.copytree(os.path.join(root, old), os.path.join(root, new))
        say("Copied %s to %s/ for editing. Commit the copy with the parent and review upstream bench changes separately." % (old, new))
    # Roles denied access to the bench must also stay out of the bundled original.
    found["environment"] = sorted(set(found["environment"]) - set(dirs) | set(moves.values()))
    found["checks"] = [moved(x) for x in found["checks"]]
    text = guess.setting(text, "wall", "environment", " ".join(found["environment"] + sorted(moves)), "CHECK")
    if found["checks"]:
        text = guess.setting(text, "wall", "checks", " ".join(found["checks"]), "CHECK")
    return text


def design_only(cfg):
    """Recognize a design list without guessing what an unresolved list contains."""
    try:
        rtl = set(cfg.rtl_files())
        entries = cfg.file_list(keep_env=True)
    except Stop:
        return False
    files = {path for kind, path in entries if kind == "file"}
    files.discard(os.path.join(HERE, "sv", "argos_pkg.sv"))
    return bool(files) and files <= rtl


def configure(root, got, block, sim=None, farm=None):
    """Writes argos.cfg from what the repositories hold."""
    places = [s.dir(root) for s in got if not library(s.dir(root))]               # UVM itself is not the block
    if not places:
        raise Stop("this is the UVM library. Give the address of your block too")
    if block:
        first = os.path.join(places[0], block)
        if not os.path.isdir(first):
            raise Stop("there is no folder %s in %s" % (block, got[0].name))
        found = guess.search([first] + places[1:], root)
        if not found["spec"] or not found["lists"]:              # these may live elsewhere in the same repository
            whole, word = guess.search(places, root), os.path.basename(first).lower()
            names = [os.path.basename(f) for pat in found["rtl"] for f in glob.glob(os.path.join(root, pat))]
            if not found["spec"]:
                found["spec"] = [f for f in whole["spec"] if word in f.lower()]
            if not found["lists"]:                               # only a list that speaks of this block
                found["lists"] = [f for f in whole["lists"] if any(n in open(os.path.join(root, f), errors="replace").read() for n in names)]
                found["files"] = found["lists"][:1]
                found["files_base"] = guess.best_base(found["files"][0], root) if found["files"] else "."
        if found["name"] == os.path.basename(first):
            found["name"] = re.sub(r"\W", "_", os.path.basename(block.rstrip("/")))
    else:
        found = guess.search(places, root)
    if not found["top"]:
        found["name"] = got[0].name
    found["sim"], found["farm"], found["uvm"] = sim or found["sim"], farm or found["farm"], uvm(root, got)
    text = guess.fill(open(os.path.join(HERE, "argos.cfg.example"), encoding="utf-8").read(), found)
    have = open(os.path.join(root, found["files"][0]), errors="replace").read() if found["files"] else ""
    lists = found["files"][:]
    check_lists = len(found["lists"]) != 1
    if have and "argos_pkg.sv" not in have:
        rtl = sorted(set(os.path.relpath(f, root) for pat in found["rtl"] for f in glob.glob(os.path.join(root, pat))))
        alone = not any(os.path.basename(f) in have or re.search(r"(^|\s)-[fF]\s", have) for f in rtl)         # the design lives elsewhere: its list too
        rtl.sort(key=lambda f: not re.search(r"^\s*package\s", open(os.path.join(root, f), errors="replace").read(), re.M))
        with open(os.path.join(root, "argos.f"), "w", encoding="utf-8") as f:
            f.write("// Compiled before your own list, which stays as it is.\n$ARGOS_HOME/sv/argos_pkg.sv\n")
            if alone:
                f.write("// Your list does not name the design. The packages come first: check the order.\n" + "".join("$ARGOS_ROOT/%s\n" % x for x in rtl))
        lists.insert(0, "argos.f")
        check_lists = check_lists or alone
    comment = "CHECK" if check_lists else ""
    if lists:
        text = guess.setting(text, "project", "files", "\n         ".join(lists), comment)
    for s in got:
        text = guess.setting(text, "sources", s.name, s.line())
    with open(os.path.join(root, "argos.cfg"), "w", encoding="utf-8") as f:
        f.write(text)
    updated = copy_bench(root, got, found, text)
    if lists and found["rtl"] and not found["environment"] and design_only(Config(os.path.join(root, "argos.cfg"))):
        lists.append("tb/files.f")
        updated = guess.setting(text, "project", "files", "\n         ".join(lists), comment)
        say("The list contains only the design. Add the bench in tb/files.f with paths from $ARGOS_ROOT.")
    if updated != text:
        with open(os.path.join(root, "argos.cfg"), "w", encoding="utf-8") as f:
            f.write(updated)
    return found


def block_of(folder):
    """ip/dma for ip/dma/rtl"""
    return re.sub(r"(?<=[^/])/(rtl|src|hdl|design|verilog|sv)(/.*)?$", "", folder)


def inside(places):
    """A repository where somebody has already put Argos."""
    for p in places:
        for d, ds, fs in os.walk(p):
            ds[:] = [x for x in ds if not x.startswith(".") and x != "work"] if os.path.relpath(d, p).count(os.sep) < 3 else []
            if "argos.cfg" in fs and "argos" in ds:
                return d
    return None


def start(argv):
    q = argparse.ArgumentParser(prog="argos start", description="Starts a project from the repository of a block, Git or SVN.")
    q.add_argument("address", nargs="+", help="a Git or SVN address, or a folder. '#<branch, tag, revision>' after an address for one version")
    q.add_argument("--block", help="the folder of the block, when the repository holds several")
    q.add_argument("--to", help="the folder to make. Default: <name>-argos")
    q.add_argument("--for", dest="tool", default="copilot", choices=("copilot", "claude"))
    q.add_argument("--sim", choices=("xcelium", "verilator"), help="the simulator. Default: the one of this machine")
    q.add_argument("--farm", choices=("lsf", "local"), help="where simulations run. Default: LSF if bsub is here, else this machine")
    kind = q.add_mutually_exclusive_group()
    kind.add_argument("--git", dest="kind", action="store_const", const="git", help="the address is a Git repository, whatever it looks like")
    kind.add_argument("--svn", dest="kind", action="store_const", const="svn")
    a = q.parse_args(argv)
    got = []
    for x in a.address:
        s = parse(x, a.kind)
        while s.name in [y.name for y in got] or s.name in ("argos", "work"):
            s.name += "_2"
        got.append(s)
    name = re.sub(r"\W", "_", os.path.basename(a.block.rstrip("/"))) if a.block else got[0].name
    root = os.path.abspath(a.to or name + "-argos")
    if os.path.exists(os.path.join(root, "argos.cfg")):
        raise Stop("%s is already there. Go in it: 'python3 -m argos' says where it stands, 'python3 -m argos sources update' fetches what is new" % root)
    if os.path.isdir(root) and set(os.listdir(root)) - {".git"}:
        raise Stop("%s is not empty. Choose another folder with --to" % root)
    fresh = not os.path.isdir(root)
    for s in got:
        if s.kind == "folder":                                   # written from the project, so that both can move together
            s.url = os.path.relpath(s.url, root)
    os.makedirs(root, exist_ok=True)
    try:
        for s in got:
            fetch(s, root)
        there = inside([s.dir(root) for s in got])
        if there:
            say("", "Argos is already in this repository. Open this folder and go on from there:", "  " + there, "", "Then: python3 -m argos")
            return
        link(root, got)
        if any(s.kind == "git" for s in got):
            with open(os.path.join(root, ".gitignore"), "a") as ignore:
                for s in got:
                    if s.kind == "svn":
                        ignore.write("/sources/" + s.name + "/\n")
        shutil.copytree(HERE, os.path.join(root, "argos"), ignore=shutil.ignore_patterns("__pycache__"))
        example = os.path.join(HERE, os.pardir, "demo", "tb")
        if os.path.isdir(example) and not os.path.isdir(os.path.join(root, "argos", "example")):
            shutil.copytree(example, os.path.join(root, "argos", "example"))
        found = configure(root, got, a.block, a.sim, a.farm)
    except (SystemExit, KeyboardInterrupt):
        if fresh:                                                # so that the same command can be tried again
            shutil.rmtree(root, ignore_errors=True)
        raise
    code, out = argos(root, "setup", "--for", a.tool, *([] if os.environ.get("ARGOS_PLUGIN") else ["--guide"]))
    if code:
        raise Stop("the agents could not be installed:\n" + out)
    say("", "%s is ready, from %s" % (os.path.relpath(root), ", ".join("%s %s" % (s.name, revision(s, root)) for s in got)), "")
    guess.report(found)
    many = found["tops"]
    if len(many) > 1 and not a.block:
        say("", "This repository holds several designs, and %s was taken. For another one, remove the folder and start again with its place:" % found["top"],
            *["  --block %s   (%s)" % (block_of(os.path.relpath(os.path.join(root, found["places"][t]), got[0].dir(root))), t)
              for t in many[:8] if t != found["top"]])
    if found["sim"] == "verilator" and not found["uvm"]:
        say("", "Verilator has no UVM of its own. Fetch the library once, and tell where it is:", "  git clone " + UVM, "  export UVM_HOME=<that folder>")
    if found["spec"]:
        code, out = argos(root, "spec", "import")
        say("", *["  " + l for l in out.splitlines()])
    say("", "-" * 60, argos(root)[1].replace("\n\nAll the commands: python3 -m argos help", ""), "-" * 60)
    say("", "Open the folder %s in %s, and trust it when you are asked." % (os.path.relpath(root), "your editor" if a.tool == "copilot" else "Claude Code"),
        "To see this again at any time: cd %s, then python3 -m argos" % os.path.relpath(root))
