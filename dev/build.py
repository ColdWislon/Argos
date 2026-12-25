#!/usr/bin/env python3
"""Make the two generated files again: argos/report.html (from dev/page/) and argos_install.py (from the kit).

    python3 dev/build.py            writes them
    python3 dev/build.py --check    writes nothing, fails if one of them is out of date"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PAGE = "argos/report.html"
KIT = ("README.md", "argos", "demo", "tests")                       # what the installer carries


def read(*p):
    with open(os.path.join(*p), encoding="utf-8", newline="") as f:
        return f.read()


def page():
    css = read(HERE, "page", "font.css") + read(HERE, "page", "style.css")
    before, after = read(HERE, "page", "page.html").split("{{CSS}}")
    middle, end = after.split("{{JS}}")
    return before + css + middle + read(HERE, "page", "app.js") + end


def kit():
    out = []
    for top in KIT:
        if os.path.isfile(os.path.join(ROOT, top)):
            out.append(top)
        for d, dirs, files in os.walk(os.path.join(ROOT, top)):
            dirs[:] = [x for x in dirs if x != "__pycache__"]
            out += [os.path.relpath(os.path.join(d, f), ROOT).replace(os.sep, "/") for f in files if not f.endswith(".pyc")]
    return sorted(out, key=lambda p: (p != "README.md", not p.startswith("argos/"), p))


def installer(report):
    files = kit()
    out = [read(HERE, "installer_head.py").replace("{{COUNT}}", str(len(files)))]
    for p in files:
        text = report if p == PAGE else read(ROOT, p)
        if "\r" in text:
            sys.exit("%s has Windows line ends. The installer needs plain ones." % p)
        flags = " +x" if os.access(os.path.join(ROOT, p), os.X_OK) else ""
        if text.endswith("\n"):
            text = text[:-1]
        else:
            flags += " -n"
        out.append("#=== %s%s\n" % (p, flags) + "".join("#|%s\n" % l for l in text.split("\n")))
    return "".join(out)


def main():
    report = page()
    late = 0
    for p, text in ((PAGE, report), ("argos_install.py", installer(report))):
        path = os.path.join(ROOT, p)
        same = os.path.exists(path) and read(path) == text
        if not same and "--check" in sys.argv:
            late += 1
        elif not same:
            with open(path, "w", encoding="utf-8", newline="") as f:
                f.write(text)
        print("%-18s %s" % (p, "up to date" if same else "OUT OF DATE" if "--check" in sys.argv else "written"))
    sys.exit(1 if late else 0)


if __name__ == "__main__":
    main()
