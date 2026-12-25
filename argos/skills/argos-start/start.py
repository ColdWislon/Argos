#!/usr/bin/env python3
"""Puts the Argos of this plugin in the current folder:  python3 start.py [--update] [--for copilot|claude]
Or starts a project from a repository, Git or SVN:     python3 start.py <address> [--block <folder>] [..]"""
import filecmp
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def kit():
    """The scripts that came with the plugin."""
    d = HERE
    for _ in range(5):
        for p in (os.path.join(d, "kit", "argos"), os.path.join(d, "argos")):
            if os.path.exists(os.path.join(p, "wall.py")):
                return p
        d = os.path.dirname(d)
    sys.exit("the scripts of Argos are not next to this file: install the plugin again")


def version(d):
    m = re.search(r'__version__ = "([^"]+)"', open(os.path.join(d, "__init__.py"), encoding="utf-8").read())
    return m.group(1) if m else "?"


def differ(a, b):
    c = filecmp.dircmp(a, b, ignore=["__pycache__"])
    return bool(c.left_only or c.right_only or c.diff_files or any(differ(os.path.join(a, x), os.path.join(b, x)) for x in c.common_dirs))


def main(args):
    src, dst = kit(), os.path.abspath("argos")
    if args and not args[0].startswith("--"):
        code = "import sys; sys.path[0] = %r; from argos.cli import main; main(sys.argv[1:])" % os.path.dirname(src)
        sys.exit(subprocess.call([sys.executable, "-B", "-c", code, "start"] + args, env=dict(os.environ, ARGOS_PLUGIN="1")))
    tool = args[args.index("--for") + 1] if "--for" in args else "copilot"
    if os.path.realpath(src) == os.path.realpath(dst):
        sys.exit("this is the folder of the plugin. Go to the folder of your project first")
    if os.path.exists(dst) and not os.path.exists(os.path.join(dst, "wall.py")):
        sys.exit("a folder 'argos' that is something else is already here: choose another place")
    if os.path.exists(dst):
        if not differ(src, dst):
            print("Argos %s is already here, and up to date. Next: python3 -m argos config" % version(dst))
            return
        if "--update" not in args:
            print("Argos %s is already here, and this plugin holds %s. Nothing was changed.\nTo replace the scripts: the same command with --update. "
                  "Your data, your configuration and your test bench stay as they are." % (version(dst), version(src)))
            return
        old = dst + ".before"
        if os.path.exists(old):
            sys.exit("%s exists from an earlier update: remove it first" % old)
        os.rename(dst, old)
        print("the old scripts are in argos.before/")
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__"))
    print("Argos %s copied in %s\n" % (version(dst), dst))
    sys.stdout.flush()
    sys.exit(subprocess.call([sys.executable, "-m", "argos", "setup", "--for", tool] + (["--force"] if "--update" in args else []),
                             env=dict(os.environ, ARGOS_PLUGIN="1")))


if __name__ == "__main__":
    main(sys.argv[1:])
