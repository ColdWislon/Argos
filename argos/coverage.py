"""Read exported coverage counts. Keep each scope separate, including parents."""
import csv
import hashlib
import io
import json
import os
import re
import tempfile

from .cfg import Stop
from .ledger import today

METRICS = ("block", "branch", "statement", "line", "toggle", "expression", "fsm", "assertion",
           "functional", "covergroup", "coverpoint", "cross")
ALIASES = {"expr": "expression", "stmt": "statement", "functional coverage": "functional",
           "covergroups": "covergroup", "assert": "assertion"}


def metric(name):
    key = name.strip().lower()
    key = ALIASES.get(key, key)
    if key not in METRICS:
        raise Stop("unknown coverage metric %r" % name)
    return key


def parse(data):
    """Long CSV or a wide table with one column per metric, e.g. '75% (3/4)'."""
    reader = csv.reader(io.StringIO(data.decode("utf-8-sig")), strict=True)
    header = [s.strip().lower() for s in next(reader, [])]
    header = ["scope" if h in ("instance", "hierarchy") else h for h in header]
    if "scope" not in header or len(header) < 2 or len(set(header)) != len(header):
        raise Stop("coverage needs a CSV header with scope and unique metric columns")
    long = "metric" in header
    if long and not {"covered", "total"}.issubset(header):
        raise Stop("expected scope,metric,covered,total")
    columns = {} if long else {h: metric(h) for h in header if h != "scope"}
    seen, rows = set(), []
    for values in reader:
        if not values:
            continue
        if len(values) != len(header):
            raise Stop("wrong column count on coverage line %d" % reader.line_num)
        row = dict(zip(header, (v.strip() for v in values)))
        scope = row["scope"]
        if not scope or not scope.isprintable():
            raise Stop("invalid scope on coverage line %d" % reader.line_num)
        counts = []
        if long:
            counts.append((metric(row["metric"]), row["covered"], row["total"]))
        else:
            for h, key in columns.items():
                if row[h].lower() in ("n/a", "-", ""):
                    continue
                m = re.fullmatch(r"(?:\d+(?:\.\d+)?\s*%\s*)?(\()?\s*(\d+)\s*/\s*(\d+)\s*(?(1)\))", row[h])
                if not m:
                    raise Stop("expected covered/total for %s on line %d" % (key, reader.line_num))
                counts.append((key, m.group(2), m.group(3)))
        for key, a, b in counts:
            if not all(re.fullmatch(r"[0-9]{1,15}", x) for x in (a, b)) or int(a) > int(b) or not int(b):
                raise Stop("invalid counts for %s on line %d" % (key, reader.line_num))
            if (scope, key) in seen:
                raise Stop("duplicate %s coverage for %s" % (key, scope))
            seen.add((scope, key))
            rows.append(dict(scope=scope, metric=key, covered=int(a), total=int(b)))
    if not rows:
        raise Stop("coverage export contains no measurements")
    return rows


def import_file(cfg, path, stamp):
    from .state import State
    if not stamp or stamp != State(cfg).stamp:
        raise Stop("coverage stamp mismatch. Use the stamp recorded before the measurement")
    try:
        with open(path, "rb") as f:
            data = f.read()
        parse(data)
    except (OSError, UnicodeError, csv.Error) as error:
        raise Stop("cannot read coverage export: %s" % error)
    record = dict(stamp=stamp, source=os.path.basename(path), sha256=hashlib.sha256(data).hexdigest(),
                  date=today(), export=data.decode("utf-8"))
    os.makedirs(cfg.work, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=cfg.work, delete=False) as f:
        json.dump(record, f)
    os.replace(f.name, os.path.join(cfg.work, "coverage.json"))


def current(cfg, stamp):
    path = os.path.join(cfg.work, "coverage.json")
    record = {}
    if os.path.isfile(path):
        try:
            with open(path) as f:
                record = json.load(f)
        except (ValueError, OSError) as error:
            raise Stop("cannot read coverage.json: %s" % error)
        if not isinstance(record, dict) or not isinstance(record.get("stamp"), str):
            raise Stop("invalid coverage metadata. Import the original export again")
    active = record.get("stamp") == stamp
    rows = []
    if active:
        data = record.get("export")
        if not isinstance(data, str) or hashlib.sha256(data.encode()).hexdigest() != record.get("sha256"):
            raise Stop("coverage export changed on disk. Import the original export again")
        rows = parse(data.encode())
    goals = {}
    if cfg.p.has_section("coverage"):
        for name, value in cfg.p.items("coverage"):
            if not value.isdecimal() or not 1 <= int(value) <= 100:
                raise Stop("[coverage] %s needs a percentage from 1 to 100" % name)
            key = metric(name)
            if key in goals:
                raise Stop("duplicate coverage target for %s" % key)
            goals[key] = int(value)
    missing = sorted(set(goals) - {r["metric"] for r in rows})
    for r in rows:
        goal = goals.get(r["metric"])
        r.update(goal=goal, below=bool(goal and 100 * r["covered"] < goal * r["total"]))
    return dict(rows=rows, goals=goals, missing=missing, stale=bool(record and not active),
                source=record.get("source"), date=record.get("date"), sha256=record.get("sha256"),
                stamp=record.get("stamp"))
