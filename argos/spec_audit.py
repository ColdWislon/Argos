"""Conservative consistency checks on cited facts. No RTL, simulator or language model involved."""
import hashlib
import json
import os
import re
from collections import defaultdict

from .ledger import today
from .req import canon

NUMBER = r"(?:0x[0-9a-f]+|0b[01]+|[0-9]+'[hbd][0-9a-f]+|[0-9]+)"
NAME = r"[a-z_]\w*(?:\.\w+)*"
FIELDS = {"register": "name", "registre": "name", "name": "name", "nom": "name",
          "width": "width", "largeur": "width", "bits": "width", "width (bits)": "width",
          "offset": "address", "address": "address", "adresse": "address",
          "reset": "reset", "reset value": "reset", "valeur de reset": "reset",
          "scope": "scope", "mode": "mode", "bank": "bank", "target": "target",
          "from": "from", "to": "to", "min": "min", "max": "max", "unit": "unit"}


def number(s):
    s = s.lower().replace("_", "").strip()
    if not re.fullmatch(NUMBER, s) or len(s) > 128:
        return None
    try:
        if "'" in s:
            literal = s.split("'")[1]
            return int(literal[1:], {"b": 2, "h": 16, "d": 10}[literal[0]])
        return int(s, 0 if s.startswith(("0x", "0b")) else 10)
    except ValueError:
        return None


def conflicts(findings, requirements):
    """Index unresolved contradictions by the requirement or text unit they cite."""
    by_source = defaultdict(dict)
    for f in findings:
        if f["kind"] == "conflict" and not f["resolved"]:
            for ref in f["sources"]:
                key = ref.get("req") or (ref["doc"], ref["unit"])
                by_source[key][f["id"]] = f
    affected = {}
    for r in requirements:
        hits = dict(by_source.get(r["id"], {}))
        for unit in r.get("units", []):
            hits.update(by_source.get((r["doc"], unit), {}))
        if hits:
            affected[r["id"]] = list(hits.values())
    return affected


def figure_key(root, clause, unit):
    """A heading number and generated extraction filenames are not specification text."""
    path = os.path.realpath(os.path.join(root, unit.get("file", "")))
    digest = hashlib.sha256()
    try:
        if not os.path.isfile(path) or not re.search(r"\.(?:png|jpe?g|gif|webp|svg|bmp|tiff?|[ew]mf|eps|pdf)$", path, re.I):
            raise OSError()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                digest.update(chunk)
        image = digest.hexdigest()
    except OSError:
        image = "missing:" + os.path.basename(path)
    body = [clause["title"]]
    for u in clause["units"]:
        if u["kind"] == "figure" and not u["text"].startswith("Figure:"):
            body.append("Figure")
        else:
            body.append(u["text"])
    return [image, body, clause["units"].index(unit)]


def audit(rq, questions=False):
    issues, facts, bounds, examples, priority = {}, {}, {}, {}, {}
    registers = defaultdict(dict)
    counts = defaultdict(int)
    decisions = {q["audit_id"]: q for q in rq.led.load("questions") if q.get("audit_id")}

    def flag(code, message, *refs, review=False, identity=None):
        sources = []
        for ref in refs:
            if ref not in sources:
                sources.append(ref)
        key = json.dumps([code, message, identity if identity is not None else sources], sort_keys=True)
        ident = "SPEC-" + hashlib.sha256(key.encode()).hexdigest()[:16]
        if ident in issues:
            return
        q = decisions.get(ident, {})
        if questions and not q:
            text = message + "\n" + "\n".join("%s §%s %s" % (s["doc"], s["clause"], s["text"]) for s in sources)
            q = rq.led.add("questions", dict(id=rq.led.next_id("questions", "Q"), audit_id=ident,
                           clause=sources[0]["clause"], req=sources[0].get("req"), date=today(),
                           text=text + "\nWhich rule applies and under what conditions?", source="spec-reviewer", status="open"))
        answer = q.get("answer") if q.get("status") == "answered" else None
        # A decision can explain prose. Conflicting executable expectations must also be fixed.
        fix = bool(answer and (code in ("example", "timing", "timing-format")) and any(s.get("req") for s in sources))
        issues[ident] = dict(id=ident, code=code, message=message, sources=sources, fix=fix, resolved=bool(answer and not fix),
                             kind="review" if review else "conflict", question=q.get("id"),
                             answer=answer)

    def register(scope, name, field, value, src):
        if value is None:
            return
        key = (scope, name, field)
        if key in facts:
            prev, old = facts[key]
            if prev != value:
                flag(field, "%s has incompatible %s values (%d and %d)" % (name, field, prev, value), old, src)
        else:
            facts[key] = (value, src)
            registers[scope, name][field] = (value, src)

    def timing(scope, start, end, lo, hi, unit, src):
        if isinstance(lo, str) and lo == hi and re.fullmatch(NAME, lo, re.I) and start and end:
            counts["symbolic"] += 1
            return
        key = json.dumps([scope, start, end, unit], sort_keys=True)
        if not (start and end and all(type(x) is int and x >= 0 for x in (lo, hi))):
            flag("timing-format", "Check the endpoints and integer latency bounds", src, review=True)
            return
        if lo > hi:
            flag("timing", "Minimum latency exceeds maximum (%d > %d)" % (lo, hi), src)
            return
        # The tightest lower and upper bounds can come from different clauses.
        a, b = bounds.get(key, ((lo, src), (hi, src)))
        if lo > b[0] or hi < a[0]:
            flag("timing", "Disjoint latency windows for %s → %s (%s)" % (start, end, unit),
                 b[1] if lo > b[0] else a[1], src)
        else:
            bounds[key] = ((lo, src) if lo > a[0] else a, (hi, src) if hi < b[0] else b)

    for doc, clause, u in rq.spec.units():
        counts["units"] += 1
        src = dict(doc=doc, clause=clause["clause"], unit=u["id"], text=u["text"], hash=clause["hash"])
        text = u["text"].replace("\x60", "").strip().rstrip(".")
        if u["kind"] == "figure":
            counts["figures"] += 1
            identity = figure_key(rq.spec.cfg.root, clause, u)
            src["image"] = identity[0]
            flag("figure", "Compare the diagram with the text and timing tables", src, review=True, identity=[doc, identity])
        if re.search(r"\b(TBD|TBC|unspecified|undefined|à définir|non spécifié[e]?|indéfini[e]?)\b", text, re.I):
            flag("undefined", "Confirm the intended behavior or document a deliberate exclusion", src, review=True)
        if u.get("columns"):
            row = {FIELDS.get(k.lower().strip()): v.strip() for k, v in zip(u["columns"], text.split("|"))}
            scope = row.get("scope") or row.get("mode", "")
            if row.get("bank") or row.get("target") or (row.get("scope") and row.get("mode")):
                scope = tuple(row.get(k, "") for k in ("scope", "mode", "bank", "target"))
            if row.get("name"):
                for k in ("reset", "width", "address"):
                    register(scope, row["name"], k, number(row.get(k, "")), src)
            if all(k in row for k in ("from", "to", "min", "max")):
                timing(scope, row["from"], row["to"], number(row["min"]), number(row["max"]), row.get("unit", "cycles"), src)
            continue
        scope = ""
        if text.startswith("[") and "]" in text:
            scope, text = text[1:].split("]", 1)
            text = text.strip()
        if re.fullmatch(r"%s (?:and|et) %s (?:may occur|can occur|peuvent survenir) "
                        r"(?:simultaneously|in the same cycle|simultanément|au même cycle)" % (NAME, NAME), text, re.I):
            flag("collision", "Check the outcome and priority of simultaneous events", src, review=True)
        m = re.fullmatch(r"(%s)\s+(resets? to|reset(?: value)?|width|offset|address|largeur|adresse)"
                         r"\s*(?:is |est |à |[:=]\s*)?(%s)(?: bits?)?" % (NAME, NUMBER), text, re.I)
        if m:
            register(scope, m[1], FIELDS.get(m[2].lower(), "reset"), number(m[3]), src)
        m = re.fullmatch(r"(%s) (?:takes priority over|has priority over|est prioritaire sur) (%s)" % (NAME, NAME), text, re.I)
        if m:
            other = priority.get((scope, m[2], m[1]))
            if other or m[1] == m[2]:
                flag("priority", "Conflicting priority for %s and %s" % (m[1], m[2]), other or src, src)
            priority[scope, m[1], m[2]] = src
        m = re.fullmatch(r"(%s)\s*(?:to|→|->|vers)\s*(%s)\s*[:=]\s*(\d{1,12})\s*(?:to|à|\.\.|-)\s*(\d{1,12}) cycles?" % (NAME, NAME), text, re.I)
        if m:
            timing(scope, m[1], m[2], int(m[3]), int(m[4]), "cycles", src)

    maps = defaultdict(list)
    for (scope, name), fields in registers.items():
        width, w = fields.get("width", (None, None))
        if width == 0:
            flag("width", "%s has zero width" % name, w)
        if width and "reset" in fields:
            value, ref = fields["reset"]
            if value.bit_length() > width:
                flag("overflow", "%s reset value does not fit %d bits" % (name, width), w, ref)
        if "address" in fields:
            addr, ref = fields["address"]
            maps[scope].append((addr, addr + max(1, ((width or 0) + 7) // 8), name, ref, w or ref))
    for spans in maps.values():
        last = None
        for span in sorted(spans, key=lambda x: x[:3]):
            if last and span[0] < last[1]:
                flag("overlap", "%s and %s overlap at byte offset %#x" % (last[2], span[2], span[0]),
                     last[3], last[4], span[3], review=True)
            if not last or span[1] > last[1]:
                last = span

    for r in rq.all:
        scope = r.get("scope", "")
        ex, lat = r.get("example"), r.get("latency")
        if not (ex or lat):
            continue
        src = dict(doc=r["doc"], clause=r["clause"], req=r["id"], hash=r["hash"],
                   text="%s %s %s" % (r["id"], r["says"], json.dumps(
                       {k: r[k] for k in ("scope", "example", "latency", "quote") if k in r}, sort_keys=True, ensure_ascii=False)))
        if lat:
            timing(scope, lat.get("from"), lat.get("to"), lat.get("min"), lat.get("max"), lat.get("unit", "cycles"), src)
        if ex:
            for pin, value in ex["then"].items():
                key = json.dumps([scope, ex.get("given", "after reset"), ex["when"], pin], sort_keys=True)
                prev, old = examples.setdefault(key, (value, src))
                if canon(prev) != canon(value):
                    flag("example", "Identical conditions give different values for %s" % pin, old, src)
    rows = list(issues.values())
    return dict(findings=rows, pending=sum(not f["resolved"] for f in rows), units=counts["units"],
                figures=counts["figures"], registers=len(registers), windows=len(bounds), symbolic=counts["symbolic"])
