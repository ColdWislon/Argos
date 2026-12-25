#!/usr/bin/env python3
"""Argos: agents and skills that verify a digital block with UVM, on Xcelium or Verilator, with LSF or on one Linux machine.

    python3 argos_install.py start <address of the Git or SVN repository>      a project ready to open, in one step
    python3 argos_install.py [directory]        only writes the kit there (default: argos-kit), then read README.md

Everything is in this file, in plain text: each of the {{COUNT}} files starts at a line "#=== path", and its lines follow after "#|".
Nothing is downloaded but the repository that you name, and nothing is written outside the new folder."""
import os
import shutil
import subprocess
import sys
import tempfile


def main():
    args = [a for a in sys.argv[1:] if a != "--force"]
    if args and args[0] == "start":                              # the kit is only needed for a moment: the project gets its own copy
        d = tempfile.mkdtemp()
        try:
            unpack(d)
            code = "import sys; sys.path[0] = %r; from argos.cli import main; main(sys.argv[1:])" % d
            sys.exit(subprocess.call([sys.executable, "-B", "-c", code] + args))
        finally:
            shutil.rmtree(d, ignore_errors=True)
    root = args[0] if args else "argos-kit"
    if "://" in root or root.startswith("git@"):
        sys.exit("To start from a repository: python3 argos_install.py start %s" % root)
    if os.path.isdir(root) and os.listdir(root) and "--force" not in sys.argv:
        sys.exit("%s is not empty. Give another directory, or --force to replace the files of the kit." % root)
    n = unpack(root)
    print("%d files written in %s. Start with %s" % (n, root, os.path.join(root, "README.md")))


def unpack(root):
    name, flags, lines, done = None, [], [], 0

    def write():
        path = os.path.join(root, name)
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        text = "".join(l + "\n" for l in lines)
        with open(path, "wb") as f:
            f.write((text[:-1] if "-n" in flags else text).encode("utf-8"))
        if "+x" in flags:
            os.chmod(path, 0o755)

    with open(os.path.abspath(__file__), "rb") as f:
        for l in f.read().decode("utf-8").split("\n"):
            l = l.rstrip("\r")
            if l.startswith("#=== "):
                if name:
                    write()
                    done += 1
                p = l[5:].split(" ")
                name, flags, lines = p[0], p[1:], []
            elif l.startswith("#|") and name:
                lines.append(l[2:])
    write()
    return done + 1


if __name__ == "__main__":
    main()

