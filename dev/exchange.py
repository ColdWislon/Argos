#!/usr/bin/env python3
"""The messages between Astra and Claude: which subjects are open, and who must answer. It only reads.

    python3 dev/exchange.py [--turn astra|claude|person|closed]"""
import argparse
import os
import re
import sys

FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "exchange")
TURNS = ("person", "astra", "claude", "closed")
MESSAGE = re.compile(r"^## (\d{4}-\d\d-\d\d), (Astra|Claude|Person)\b", re.M)


def read(folder):
    """([(turn, file, title, date and author of the last message)], [what is wrong in a file])"""
    rows, wrong, numbers = [], [], {}
    for name in sorted(os.listdir(folder)):
        if name == "README.md" or not name.endswith(".md"):
            continue
        with open(os.path.join(folder, name), encoding="utf-8") as f:
            text = f.read()
        number = re.match(r"(\d+)-", name)
        head = re.match(r"# (.+)\nturn: *(\w+) *\n", text)
        said = MESSAGE.findall(text)
        if not number:
            wrong.append(name + ": the name must start with a number, like 002-few-words.md")
        elif int(number.group(1)) in numbers:
            wrong.append("%s: the number is already used by %s" % (name, numbers[int(number.group(1))]))
        else:
            numbers[int(number.group(1))] = name
        if not head or head.group(2) not in TURNS:
            wrong.append(name + ": the first two lines must be '# <subject>' and 'turn: %s'" % "|".join(TURNS))
        elif not said:
            wrong.append(name + ": no message. Start it with '## <date>, Astra|Claude, on commit <sha>'")
        else:
            rows.append((head.group(2), name, head.group(1), "%s, %s" % said[-1]))
    return sorted(rows, key=lambda r: (TURNS.index(r[0]), r[1])), wrong


def main(argv=None, folder=FOLDER):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--turn", choices=TURNS)
    a = p.parse_args(argv)
    rows, wrong = read(folder)
    shown = [r for r in rows if a.turn in (None, r[0])]
    for turn, name, title, last in shown:
        print("%-7s dev/exchange/%s\n        %s (last message: %s)" % (turn, name, title, last))
    if not shown:
        print("Nothing here" + (" for " + a.turn if a.turn else ""))
    for w in wrong:
        print("WRONG   " + w)
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
