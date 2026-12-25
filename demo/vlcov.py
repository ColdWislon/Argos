#!/usr/bin/env python3
"""Merges Verilator coverage files and prints line and functional coverage of the demo.
On a Cadence installation use IMC instead."""
import collections
import re
import sys


def merge(files):
    hits = collections.Counter()
    for f in files:
        for l in open(f, errors="replace"):
            if l.startswith("C '"):
                key, n = l[3:].rsplit("' ", 1)
                hits[key] += int(n)
    return hits


def fields(key):
    return dict(p.split("\x02", 1) for p in key.split("\x01") if "\x02" in p)


def summary(files, rtl="/rtl/"):
    line, func, miss = [0, 0], [0, 0], []
    for k, n in merge(files).items():
        f = fields(k)
        page = f.get("page", "")
        if page.startswith("v_covergroup") or "covergroup" in page or f.get("t") == "covergroup":
            func[1] += 1
            func[0] += n > 0
            if not n:
                miss.append("bin " + f.get("h", "") + " " + f.get("o", f.get("bin", "")))
        elif rtl in f.get("f", "") and (page.startswith("v_line") or page.startswith("v_branch")):
            line[1] += 1
            line[0] += n > 0
            if not n:
                miss.append("%s:%s %s" % (re.sub(".*/", "", f["f"]), f.get("l"), f.get("o", "")))
    return line, func, miss


if __name__ == "__main__":
    line, func, miss = summary(sys.argv[1:])
    print("line and branch %d/%d = %.1f %%" % (line[0], line[1], 100.0 * line[0] / max(1, line[1])))
    print("functional      %d/%d = %.1f %%" % (func[0], func[1], 100.0 * func[0] / max(1, func[1])))
    for m in miss:
        print("  not covered:", m)
