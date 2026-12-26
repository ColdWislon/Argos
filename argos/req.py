"""Requirements: extracted from the specification by an agent, checked here before they are written down."""
import json
import os
import re
import difflib

from .cfg import Stop
from .ledger import Ledger, today
from .spec import Spec, norm

KINDS = ("function", "timing", "register", "reset", "error", "interface", "limit", "configuration")
FIELDS = ("clause", "quote", "says", "kind")


def load_json(path):
    try:
        with open(path) as f:
            text = f.read()
    except OSError as x:
        raise Stop(str(x))
    try:
        d = json.loads(text)
    except ValueError as x:
        try:                                                     # one object per line is accepted too
            return [json.loads(l) for l in text.splitlines() if l.strip()]
        except ValueError:
            raise Stop("%s is not valid JSON: %s" % (path, x))
    return d if isinstance(d, list) else [d]


def core(r):
    """What a check is written from. If it changes, the check must be looked at again."""
    return json.dumps([r.get(k) for k in ("quote", "says", "kind", "latency", "events", "states", "scope", "doc")], sort_keys=True)


class Requirements(object):
    def __init__(self, cfg):
        self.cfg, self.led, self.spec = cfg, Ledger(cfg), Spec(cfg)
        self.all = self.led.load("requirements")

    def by_id(self):
        return dict((r["id"], r) for r in self.all)

    # -- adding
    def check(self, r, events):
        """Everything a script can verify about a requirement. Returns the list of problems."""
        bad = [("%s is missing" % k) for k in FIELDS if not r.get(k)]
        if bad:
            return bad
        if r["kind"] not in KINDS:
            bad.append("kind must be one of %s" % ", ".join(KINDS))
        try:
            doc, c = self.spec.clause(r["clause"], r.get("doc"))
        except Stop as x:
            return bad + [str(x)]
        quotes = r["quote"] if isinstance(r["quote"], list) else [r["quote"]]
        hit = []
        for q in quotes:
            found = [u for u in c["units"] if norm(q) and norm(q) in norm(u["text"])]
            if not found:                                        # a quote may run over two sentences
                text = norm(" ".join(u["text"] for u in c["units"]))
                if norm(q) in text:
                    found = [u for u in c["units"] if norm(u["text"]) in norm(q)]
            if not found:
                close = difflib.get_close_matches(norm(q), [norm(u["text"]) for u in c["units"]], 1, 0.3)
                bad.append("this quote is not in clause %s: \"%s\"%s" % (
                    r["clause"], q[:90], ". Closest text: \"%s\"" % close[0][:160] if close else ""))
            hit += found
        r["doc"], r["units"], r["hash"] = doc, sorted(set(u["id"] for u in hit)), c["hash"]
        tags = sorted(set(u["tag"] for u in hit if u.get("tag")))
        if tags and not r.get("tag"):
            r["tag"] = tags[0]
        for k in ("events", "states"):
            v = r.get(k, [])
            if not isinstance(v, list):
                bad.append("%s must be a list" % k)
                continue
            unknown = [e for e in v if e not in events[k]]
            if unknown and events[k]:
                bad.append("unknown %s %s. Declare them first with 'argos events set'" % (k, ", ".join(unknown)))
        if r["kind"] == "timing" and not r.get("latency"):
            bad.append('a timing requirement needs "latency": {"min": n, "max": n, "from": "...", "to": "..."}')
        if "scope" in r and not (isinstance(r["scope"], str) and r["scope"].strip()):
            bad.append("scope must be a non-empty string")
        if "latency" in r and r["latency"] is not None and not isinstance(r["latency"], dict):
            bad.append("latency must be an object")
        ex = r.get("example")
        if ex is not None and not (isinstance(ex, dict) and ex.get("when") and isinstance(ex.get("then"), dict)):
            bad.append('example must be {"given": "...", "when": "...", "then": {"observable": value}}')
        return bad

    def add(self, rows):
        """All or nothing for each requirement. Returns (added or updated, refused)."""
        events, known, good, refused = self.led.events(), self.by_id(), [], []
        for r in rows:
            bad = self.check(r, events)
            if bad:
                refused.append((r.get("id") or r.get("says", "?")[:60], bad))
                continue
            good.append(r)
        reserved = list(known) + [r["id"] for r in good if r.get("id")]
        n = max([int(re.sub(r"\D", "", i) or 0) for i in reserved + [d["id"] for d in self.led.load("dropped")]] or [0])
        for r in good:
            if not r.get("id"):
                same = [x for x in known.values() if x.get("doc") == r["doc"] and x.get("scope") == r.get("scope")
                        and x["units"] == r["units"] and norm(x["says"]) == norm(r["says"])
                        and all(x.get(k) == r.get(k) for k in ("kind", "example", "latency"))]
                if same:
                    r["id"] = same[0]["id"]
                else:
                    n += 1
                    r["id"] = "REQ-%03d" % n
            old = known.get(r["id"], {})
            same = old and core(old) == core(r)
            for k in ("how", "risk", "recheck") + (("reading",) if same and old.get("example") == r.get("example") else ()):
                if k in old and k not in r:
                    r[k] = old[k]
            if old and not same:                                 # a check that still passes proves the old text
                r["recheck"] = {"was": old["says"] if old["says"] != r["says"] else
                                " ... ".join(old["quote"]) if isinstance(old["quote"], list) else old["quote"], "date": today()}
            r.setdefault("risk", "medium")
            r["date"] = today()
            known[r["id"]] = r
        self.all = [known[k] for k in sorted(known)]
        self.led.save("requirements", self.all)
        return good, refused

    def set(self, ident, **kw):
        self.led.update("requirements", ident, **kw)
        self.all = self.led.load("requirements")

    # -- a new version of the document
    def quoted(self, r):
        """Is every quote still somewhere in its clause, word for word?"""
        try:
            _, c = self.spec.clause(r["clause"], r.get("doc"))
        except Stop:
            return False
        text = norm(" ".join(u["text"] for u in c["units"]))
        return all(norm(q) in text for q in (r["quote"] if isinstance(r["quote"], list) else [r["quote"]]))

    def renumber(self, doc, moved):
        """Clauses that only changed their number: everything that cites them follows, and nothing has to be read again."""
        def unit(u):
            c, _, k = u.rpartition("/")
            return moved.get(c, c) + "/" + k
        n = 0
        for r in self.all:
            if r.get("doc") == doc and r["clause"] in moved:
                r["clause"], r["units"], n = moved[r["clause"]], [unit(u) for u in r["units"]], n + 1
        self.led.save("requirements", self.all)
        rows = self.led.load("readings")
        for s in rows:
            if str(s.get("unit", "")).startswith(doc + ":"):
                s["unit"] = doc + ":" + unit(s["unit"].split(":", 1)[1])
        self.led.save("readings", rows)
        e = self.led.events()
        for x in e["impossible"]:
            if x.get("clause"):
                x["clause"] = re.sub(r"\d+(?:\.\d+)*", lambda m: moved.get(m.group(0), m.group(0)), str(x["clause"]))
        if e["events"]:
            self.led.save_events(e)
        return n

    def keep(self, ident, why):
        """The clause changed around it, the requirement is still right."""
        r = self.by_id().get(ident)
        if not r:
            raise Stop("%s does not exist" % ident)
        if not self.quoted(r):
            raise Stop("its quote is no longer in clause %s: correct it with 'argos req add', or 'argos req drop %s'" % (r["clause"], ident))
        if len(why.split()) < 4:
            raise Stop("say what changed in the clause, and why it does not touch this requirement")
        return self.add([dict(r, kept=why)])

    def checked(self, ident, why):
        r = self.by_id().get(ident)
        if not r or not r.get("recheck"):
            raise Stop("%s does not wait for its check to be reviewed" % ident)
        if len(why.split()) < 5:
            raise Stop("say what was changed in the check, or why it already fits the new text")
        r.pop("recheck")
        r["rechecked"] = {"why": why, "date": today()}
        self.led.save("requirements", self.all)

    def drop(self, ident, why, person):
        """A requirement goes away with its sentence. If the sentence is still there, a person must agree."""
        r = self.by_id().get(ident)
        if not r:
            raise Stop("%s does not exist" % ident)
        if len(why.split()) < 4:
            raise Stop("say why it is no longer required")
        by = person() if self.quoted(r) else "its sentence is no longer in the specification"
        self.led.add("dropped", dict(r, dropped=why, by=by, date=today()))
        self.all = [x for x in self.all if x["id"] != ident]
        self.led.save("requirements", self.all)

    # -- the account of the reading
    def gaps(self):
        """Units of the specification that no requirement quotes and nobody set aside."""
        used, aside = set(), dict((s["unit"], s) for s in self.led.load("readings") if s.get("what") == "aside")
        for r in self.all:
            used |= set((r.get("doc"), u) for u in r.get("units", []))
        out, total, skipped = [], 0, 0
        for doc, c, u in self.spec.units():
            total += 1
            if (doc, u["id"]) in used:
                continue
            a = aside.get("%s:%s" % (doc, u["id"]))
            if a and a["hash"] == norm(u["text"])[:200]:
                skipped += 1
                continue
            out.append((doc, c, u))
        return out, total, skipped

    def aside(self, unit, why):
        doc = None
        if ":" in unit:
            doc, unit = unit.split(":", 1)
        hits = [(d, u) for d, c, u in self.spec.units() if u["id"] == unit and (doc is None or d == doc)]
        if len(hits) != 1:
            raise Stop("%s: %s" % (unit, "not found" if not hits else "exists in several documents, write doc:%s" % unit))
        if len(why.split()) < 3:
            raise Stop("say why this text holds no requirement, in a few words")
        self.led.add("readings", {"what": "aside", "unit": "%s:%s" % (hits[0][0], unit), "why": why, "date": today(),
                                  "hash": norm(hits[0][1]["text"])[:200]})

    def stale(self):
        """Requirements whose clause changed since they were written."""
        out = []
        for r in self.all:
            try:
                _, c = self.spec.clause(r["clause"], r.get("doc"))
                if c["hash"] != r.get("hash"):
                    out.append(r)
            except Stop:
                out.append(r)
        return out

    # -- the second reading, by another model, without the answers of the first
    def quiz(self):
        out = []
        for r in self.all:
            ex = r.get("example")
            if ex and not r.get("reading"):
                out.append({"id": r["id"], "clause": r["clause"], "doc": r.get("doc"), "scope": r.get("scope"), "given": ex.get("given", "after reset"),
                            "when": ex["when"], "then": dict((k, "?") for k in ex["then"])})
        return out

    def grade(self, answers, reader):
        same, differ, by = 0, [], self.by_id()
        for a in answers:
            r = by.get(a.get("id"))
            if not r or not r.get("example"):
                raise Stop("%s has no example to answer" % a.get("id"))
            want, got = r["example"]["then"], a.get("then", {})
            missing = [k for k in want if k not in got or str(got[k]).strip() in ("?", "")]
            if missing:
                raise Stop("%s: no answer for %s. Answer \"unspecified\" if the specification does not say" % (
                    r["id"], ", ".join(missing)))
            wrong = [k for k in want if canon(want[k]) != canon(got[k])]
            if wrong:
                differ.append((r, dict((k, (want[k], got[k])) for k in wrong)))
                q = self.led.next_id("questions", "Q")
                self.led.add("questions", {
                    "id": q, "date": today(), "clause": r["clause"], "req": r["id"], "status": "open", "source": "double reading",
                    "text": "Two independent readings of clause %s disagree. Given: %s. When: %s. " % (
                        r["clause"], r["example"].get("given", "after reset"), r["example"]["when"]) +
                    "; ".join("%s is %s for one reader and %s for the other" % (k, want[k], got[k]) for k in wrong)})
                r["reading"] = {"by": reader, "agrees": False, "question": q, "date": today()}
            else:
                same += 1
                r["reading"] = {"by": reader, "agrees": True, "date": today()}
        self.led.save("requirements", self.all)
        return same, differ


def canon(v):
    """1, "1", "0x1", "1'b1", true and "high" are the same answer."""
    s = str(v).strip().lower().rstrip(".")
    s = {"true": "1", "false": "0", "high": "1", "low": "0", "yes": "1", "no": "0", "set": "1", "clear": "0",
         "cleared": "0", "asserted": "1", "deasserted": "0", "none": "0"}.get(s, s)
    m = re.match(r"^(?:\d+)?'([bdho])([0-9a-f_]+)$", s)
    try:
        if m:
            return str(int(m.group(2).replace("_", ""), {"b": 2, "d": 10, "h": 16, "o": 8}[m.group(1)]))
        if s.startswith("0x"):
            return str(int(s, 16))
        return str(int(s))
    except ValueError:
        return re.sub(r"\W+", " ", s).strip()


def implemented(cfg):
    """Where the environment names each requirement: REQ -> [(file, line, text)]. Read from the code itself."""
    out, seen = {}, set()
    rtl = set(os.path.realpath(f) for f in cfg.rtl_files())
    dirs, files = [], []
    for k, v in cfg.bench():
        if k == "file" and os.path.realpath(v) not in rtl and os.path.realpath(v).startswith(os.path.realpath(cfg.root)):
            files.append(v)
        elif k == "opt" and v.startswith("+incdir+"):
            dirs += [d for d in v[8:].split("+") if d and os.path.realpath(d).startswith(os.path.realpath(cfg.root))]
    for d in dirs:
        if os.path.isdir(d):
            files += [os.path.join(d, f) for f in sorted(os.listdir(d)) if f.endswith((".svh", ".sv", ".vh"))]
    for f in files:
        if os.path.realpath(f) in seen or os.path.realpath(f) in rtl:
            continue
        seen.add(os.path.realpath(f))
        for n, l in enumerate(open(f, errors="replace"), 1):
            if l.strip().startswith("//"):
                continue
            for i in set(re.findall(r'"(REQ-\d+)"', l)):
                out.setdefault(i, []).append((os.path.relpath(f, cfg.root), n, l.strip()[:200]))
    return out
