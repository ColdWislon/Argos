"""The result in plain words. Computed once, and the same everywhere: the page, the terminal, the chat, Jenkins, a mail.

It answers three questions, in this order: can I sign, what is left and for whom, what was proven and how far."""
import json
import os
import re
import xml.etree.ElementTree as ET

from .approve import GATES, Approvals
from .campaign import summary
from .case import OPEN_BUG, Case, times
from .cfg import Stop, say
from .hunt import Hunt
from .ledger import today
from .plan import tasks
from .state import State
from .timing import count

GROUPS = (("designer", "The designer"), ("you", "You"), ("agents", "The agents"), ("machine", "The machine"))
STEPS = (("accepted", "Accepted by a person"), ("twice", "Read twice"), ("checked", "Verified at the pins"),
         ("configs", "In several configurations"), ("crossed", "Crossed with the other events"),
         ("noticed", "A mistake in it was noticed"), ("clean", "Free of open bugs"))


def pct(a, b):
    """Never 100 % when something is missing."""
    return "none" if not b else "100 %" if a >= b else "%.1f %%" % min(99.9, 100.0 * a / b)


def n_(x):
    return "{:,}".format(x)


def listed(x):
    return x[0] if len(x) == 1 else ", ".join(x[:-1]) + " and " + x[-1] if x else ""


# ---------------------------------------------------------------- one bug

def moment(b):
    """The cycle that matters: where the violated rule applied, else the last cycle with several events."""
    ev = b.get("events") or []
    m = re.search(r"%s in cycle (\d+)" % re.escape(b["req"]), b.get("msg") or "")
    at = int(m.group(1)) if m else None
    names = [e[1] for e in ev if e[0] == at]
    if not names:
        many = [c for c in set(e[0] for e in ev) if len([1 for e in ev if e[0] == c]) > 1]
        at = max(many) if many else None
        names = [e[1] for e in ev if e[0] == at]
    return at, names


def seen(b):
    return re.sub(r"; (?:other )?rules applied .*$|^\[[^\]]*\] ", "", b.get("msg") or "")


def replay(b):
    return "python3 -m " + State.run_command(b["test"], b["seed"], b.get("extra"))


def lanes(b, around=10):
    """The events of a bug, cycle by cycle, for a ticket or a chat. The column between bars is the one that matters."""
    at, _ = moment(b)
    ev = [e for e in b.get("events") or [] if at is None or abs(e[0] - at) <= around]
    cycles, names = sorted(set(e[0] for e in ev)), []
    for e in ev:
        if e[1] not in names:
            names.append(e[1])
    if not ev or len(cycles) > 14:
        return []
    w = max(len(n) for n in names + ["cycle"])
    c = max(len(str(x)) for x in cycles)

    def row(name, cell):
        return "%s  %s" % (name.ljust(w), " ".join(("|%s|" if x == at else " %s ") % cell(x).center(c) for x in cycles))
    have = set((e[0], e[1]) for e in ev)
    return [row("cycle", str)] + [row(n, lambda x: "X" if (x, n) in have else ".") for n in names]


def ticket(cfg, b, reqs=None, events=None):
    """What a designer needs, ready to paste in Tuleap, Jira or a mail."""
    from .ledger import Ledger
    led = Ledger(cfg)
    r = [x for x in (reqs if reqs is not None else led.load("requirements")) if x["id"] == b["req"]]
    known = events if events is not None else led.events()["events"]
    out = ["%s: %s" % (b["id"], b["title"]), "", "Block: %s   Status: %s   Found: %s" % (cfg.name, b["status"], b.get("date", "")), ""]
    if r:
        q = r[0]["quote"] if isinstance(r[0]["quote"], list) else [r[0]["quote"]]
        out += ["Expected (clause %s, %s)" % (r[0]["clause"], b["req"]), "  \"%s\"" % " ".join(" ... ".join(q).split()), ""]
    out += ["Seen", "  " + seen(b), ""]
    at, names = moment(b)
    if names:
        out += ["When", "  cycle %d, %s:" % (at, "all in the same cycle" if len(names) > 1 else "one event")] + [
            "  - %s%s" % (n, ": " + known[n]["says"] if known.get(n, {}).get("says") else "") for n in names] + [""]
    if lanes(b):
        out += ["Around it, cycle by cycle"] + ["  " + l.rstrip() for l in lanes(b)] + [""]
    if b.get("why"):
        out += ["Why it is a bug and not a mistake of the test", "  " + b["why"], ""]
    out += ["Reproduce, the same failure every time", "  " + replay(b), ""]
    if b.get("fix"):
        out += ["Where to look. This change on a copy makes the failure disappear, it is not a proposal of design"]
        for f in b["fix"]:
            out += ["  " + f["file"], "  - " + f["old"], "  + " + f["new"]]
        out.append("")
    return "\n".join(out + ["When the RTL is corrected", "  python3 -m argos fixed %s --by <name>" % b["id"]])


# ---------------------------------------------------------------- the whole

class Result(object):
    def __init__(self, cfg, case=None):
        self.cfg = cfg
        c = self.case = case or Case(cfg)
        self.judged = [c.judge(r) for r in c.rq.all]
        self.cross, self.runs, self.faults = count(c.table), c.st.count(), summary(c.faults)
        hunt = Hunt(cfg)
        self.hunts = hunt.coverage()
        self.unresolved = len(hunt.undecided())
        self.exams = c.led.completed_exams()
        self.open = [b for b in c.bugs if b["status"] in OPEN_BUG]
        self.questions = [q for q in c.questions if q["status"] == "open"]
        self.signatures = c.st.signatures()
        self.strange = [(s, v) for s, v in self.signatures.items() if not v[2]]
        ap = self.ap = Approvals(cfg)
        self.wait = dict((g, len(ap.waiting(g))) for g in GATES)
        self.waiting = set(k for k, _, _ in ap.waiting("requirements"))
        self.refused = dict((g, set(i for i, _ in ap.rejected(g))) for g in GATES)
        self.items = dict((g, len(ap.items(g))) for g in GATES)
        self.decide = sum(self.wait.values()) + len(self.questions)
        self.decisions = sum(self.items.values()) + len(c.questions)
        from .coverage import current
        self.coverage = current(cfg, c.st.stamp)
        from . import monitor
        self.audit = c.audit
        self.monitor = monitor.summary(cfg, c.st.runs)
        self.instances = sorted({path for r in c.st.runs.values() for path in r.get("dut_instances", [])})
        self.proof = self._proof()
        self.tasks = tasks(cfg, 99, c.st)
        self.left = self._left()
        self.verdict, self.title, self.why = self._title()
        self.ready = self.verdict == "ready"
        self.holds = self._holds()

    def steps(self, r, j):
        """One requirement, step by step: name -> [ok, no, bad or na, in words]"""
        c, i = self.case, r["id"]
        out = {"accepted": ["bad", "refused by a person"] if i in self.refused["requirements"] else
               ["no", "waits for your decision"] if i in self.waiting else ["ok", "accepted"]}
        rd = r.get("reading")
        out["twice"] = ["na", "no example to answer"] if not r.get("example") else ["no", "no second reader yet"] if not rd else \
            ["ok", "same answer from %s" % rd.get("by")] if rd["agrees"] else ["bad", "the two readers differ"]
        out["checked"] = ["bad", "%s failed" % times(j["bad"], "comparison")] if j["bad"] else \
            ["ok", "%s times on this version" % n_(j["n"])] if j["n"] >= c.min_checks else \
            ["no", "never on this version" if not j["n"] else "only %s" % times(j["n"], "time")]
        out["configs"] = ["na", "no result yet"] if not j["n"] else ["ok" if j["configs"] >= c.min_configs or not c.cr.states else "no",
                                                                      times(j["configs"], "configuration")]
        x = j["cross"]
        out["crossed"] = ["na", "no event of its own"] if not x else ["bad", "%d seen although declared impossible" % x["wrong"]] if x["wrong"] else \
            ["ok" if x["done"] >= x["possible"] else "no", "%s of %s crossings" % (n_(x["done"]), n_(x["possible"]))]
        lost = j["violations"][1] - j["violations"][0]
        out["noticed"] = ["ok" if j["caught"] and not lost else "no", "%s noticed%s" % (
            times(j["caught"], "injected mistake"), ", %d missed" % lost if lost else "") if j["caught"] else "no mistake in it was ever noticed"]
        out["clean"] = ["bad", listed(j["bugs"]) + " open"] if any(b["id"] in j["bugs"] for b in self.open) else \
            ["no", "%s unanswered" % listed(j["questions"])] if j["questions"] else ["ok", "none open"]
        return out

    def _proof(self):
        c, F, H, x = self.case, self.faults, self.hunts, self.cross
        gaps, total, aside = c.rq.gaps()
        changed = c.rq.spec.outdated() if c.rq.spec.docs else []
        full = len([j for j in self.judged if j["state"] == "verified"])
        n = len([j for j in self.judged if j["n"] >= c.min_checks])
        real = [b for b in c.bugs if b["status"] != "rejected"]
        ex = self.exams[-1] if self.exams else None
        now = bool(ex and ex.get("stamp") == c.st.stamp)
        old = bool(c.faults) and not c.trained
        refused = sum(len(items) for items in self.refused.values())
        incomplete = F["counts"].get("noresult", 0)

        def row(ident, ask, short, a, b, said, limit, to, state=None, value=None):
            return {"id": ident, "ask": ask, "short": short, "have": a, "all": b, "said": said, "limit": limit, "to": to,
                    "state": state or ("ok" if b and a >= b else "part" if a else "no"), "value": value or ("%s of %s" % (n_(a), n_(b)) if b else "not started")}
        lack = {}
        for j in self.judged:
            for m in j["missing"]:
                k = "a second reading" if "second reading" in m else "a mistake that was noticed" if "violation" in m else \
                    "crossings in time" if "crossings" in m else "an answer to a question" if "answer" in m else "the end of a bug" if "open" in m else "a check"
                lack[k] = lack.get(k, 0) + 1
        proofs = [
            row("read", "Was the whole specification read?", "specification read", total - len(gaps), total,
                "%s of text became %s. %d hold no requirement, each with a reason." % (times(total - len(gaps), "piece"), times(len(c.rq.all), "requirement"), aside),
                "A script checks that every quote exists in the document. It cannot tell whether the sentence was understood: that is the job of the second reader, and yours.",
                "spec", state="old" if changed else None, value="reimport " + ", ".join(changed) if changed else None),
            row("accepted", "Did a person accept it?", "accepted by a person", self.decisions - self.decide - refused, self.decisions,
                "%s: how the text was read, what was declared impossible or harmless, and the open questions." % times(self.decisions, "decision").capitalize(),
                "Agents cannot take these decisions, and a mistake here stays invisible everywhere else.", "decide",
                state="bad" if refused else None, value=times(refused, "refusal") + " to resolve" if refused else None),
            row("evidence", "Does each requirement have all its evidence?", "requirements with all their evidence", full, len(self.judged),
                "%d of %d were verified at the pins on this version, in %s and %s clock cycles.%s" % (
                    n, len(self.judged), times(len(c.st.runs), "simulation"), n_(c.st.ev.cycles),
                    " Missing: " + ", ".join("%s for %d" % kv for kv in sorted(lack.items(), key=lambda t: -t[1])[:3]) + "." if lack else ""),
                "Only comparisons made at the pins count, after the rule was applied.", "spec"),
            row("time", "In every circumstance, or only once?", "events crossed in time", x["done"], x["possible"],
                "Two events at a given distance, from the same cycle to five cycles apart. Each crossing counts when it was seen %s in %s." % (
                    times(c.cr.need, "time"), times(c.cr.need_runs, "simulation")),
                "Also requires three distinct base events in the same cycle." if c.cr.triples else
                "Pair targets only. Enable triples in [crossings] for systematic three-event coverage.", "timing",
                state="bad" if x["wrong"] else None,
                value="%d seen despite being declared impossible" % x["wrong"] if x["wrong"] else None),
            row("noticed", "Would a mistake be noticed?", "injected mistakes noticed", F["detected"], F["counted"],
                "Small mistakes were made on purpose in a copy of the design, one at a time. %s of %s made a test fail.%s" % (
                    n_(F["detected"]), n_(F["counted"]), " Some measurements are incomplete or out of date." if old else ""),
                "Injected mistakes are small and local. They cannot imitate a case that the designer forgot.", "detection",
                state="no" if incomplete else "old" if old and F["counted"] else None,
                value="%d without a verdict" % incomplete if incomplete else None),
            row("attacked", "Did somebody look for bugs in the code?", "attacks made on the RTL", H["once"], H["cells"],
                "One attack is one piece of logic from one angle, such as a collision or a limit. %s by two different hunters." % (
                    "%d were made" % H["twice"] if H["twice"] else "None was made"),
                "An attack that finds nothing says what was tried, not that nothing is there.", "bugs",
                state="part" if self.unresolved else None,
                value=times(self.unresolved, "open suspicion") if self.unresolved else None),
            row("closed", "Are the bugs closed?", "bugs closed", len(real) - len(self.open), len(real),
                "%s found so far, %d still open." % (times(len(real), "bug").capitalize(), len(self.open)) if real else "No bug was found so far.",
                "Each bug has a test that fails twice in the same way. It stays in every regression once the bug is corrected.", "bugs",
                state="bad" if self.open else "ok" if c.st.runs else "no", value=None if real else "none found" if c.st.runs else "nothing has run"),
            row("exam", "Was the blind exam measured on this version?", "blind exam on this version", 1 if now else 0, 1,
                "%d of %d faults that nobody had seen were noticed on %s: with 95 %% confidence, at least %.1f %% of such faults would be.%s" % (
                    ex["detected"], ex["n"], ex["date"], 100 * ex["at_least"], "" if now else " The design or the test bench changed since.") if ex else
                "Not yet. The scripts refuse it until everything above is done, because its faults can be used only once.",
                "The one rate worth quoting: nobody could prepare for these faults.", "detection",
                state="ok" if now else "old" if ex else "no",
                value="%d of %d detected" % (ex["detected"], ex["n"]) if now else "out of date" if ex else "not yet"),
        ]

        findings = self.audit["findings"]
        if findings:
            proofs.insert(1, row("quality", "Have the specification findings been answered?", "specification findings answered",
                                 len(findings) - self.audit["pending"], len(findings),
                                 "Unresolved contradictions and review requests need a decision before sign-off.",
                                 "Pattern checks cannot prove completeness or interpret diagrams.", "quality"))
        if self.monitor and self.monitor["required"]:
            n = len(self.monitor["required"])
            proofs.append(row("monitor", "Were all required monitor scenarios observed?", "Project scenarios",
                              n - len(self.monitor["missing"]), n, "Only passing monitor traces count.",
                              "Only events reported by the project checker are measured.", "tests"))
        cov = self.coverage
        if cov["goals"]:
            required = [r for r in cov["rows"] if r["goal"]]
            proofs.append(row("coverage", "Did the exported coverage meet its targets?", "External coverage",
                              sum(not r["below"] for r in required), len(required) + len(cov["missing"]),
                              "Each imported scope is checked separately. Missing metrics: " + (", ".join(cov["missing"]) or "none"),
                              "The export must include all intended scopes. These counts cannot establish functional correctness.",
                              "timing", state="old" if cov["stale"] else None,
                              value="out of date" if cov["stale"] else None))
        return proofs

    def _left(self):
        out = dict((g, []) for g, _ in GROUPS)
        for b in self.open:
            if b["status"] == "confirmed":
                out["designer"].append({"text": "Correct %s: %s" % (b["id"], b["title"][0].lower() + b["title"][1:] if not b["title"][:2].isupper() else b["title"]),
                                        "do": ["argos bug %s --ticket" % b["id"]], "to": b["id"]})
        if self.decide:
            from .cards import KINDS, TOLD, groups
            n = dict(self.wait, question=len(self.questions))
            out["you"].append({"text": "Decide on %s: %s" % (times(len(groups(self.cfg, True)), "card"),
                                                             listed(["%d %s" % (n[k], TOLD[k][0 if n[k] == 1 else 1]) for k in KINDS if n[k]])),
                               "do": ["argos decide"], "ask": "What waits for me?", "to": "decide"})
        where = {"spec-reviewer": "quality", "reader": "spec", "second-reader": "spec", "oracle": "spec", "hunter": "bugs", "skeptic": "bugs", "saboteur": "spec", "stimulus": "timing"}
        for t in self.tasks:
            if t.who == "person":
                if t.todo == ["argos coverage stamp"]:
                    out["you"].append({"text": t.title, "to": "coverage", "do": t.todo})
                continue
            do = [x for x in t.todo if x.startswith("argos ")][:1]
            target = "tests?status=none" if "argos retry" in do else where.get(t.who, "detection")
            if "argos coverage show" in do:
                target = "coverage"
            if "argos cross go" in do:
                target = "timing"
            out["machine" if t.who == "script" else "agents"].append(
                {"text": t.title, "do": do, "who": t.who if t.who != "script" else None, "to": target})
        return [[g, out[g]] for g, _ in GROUPS if out[g]]

    def _title(self):
        c, bad = self.case, [p for p in self.proof if p["state"] != "ok"]
        rest = []
        if self.decide:
            rest.append("%s wait%s for you" % (times(self.decide, "decision"), "s" if self.decide == 1 else ""))
        if self.hunts["once"] < self.hunts["cells"]:
            n = self.hunts["cells"] - self.hunts["once"]
            rest.append("%d attack%s on the RTL %s never tried" % (n, "" if n == 1 else "s", "was" if n == 1 else "were"))
        if not self.exams:
            rest.append("the blind exam was not taken")
        rest = "Then, " + listed(rest) + "." if rest else ""
        if self.open:
            t = self.open[0]["title"]
            return "blocked", "Do not sign: %s open" % ("1 bug is" if len(self.open) == 1 else "%d bugs are" % len(self.open)), \
                [t + "."] + (["And %d more." % (len(self.open) - 1)] if len(self.open) > 1 else []) + ([rest] if rest else [])
        if self.strange:
            title = "Do not sign: %s of failure without an explanation" % times(len(self.strange), "kind")
            return "blocked", title, [(self.strange[0][1][0] or "")[:160]] + ([rest] if rest else [])
        if self.runs["none"]:
            title = "Not ready: %s without a verdict" % times(self.runs["none"], "simulation")
            return "incomplete", title, ["Run argos retry to replay the simulations without a verdict."] + ([rest] if rest else [])
        if self.audit["pending"]:
            return "incomplete", "Specification review required", [
                "%s unresolved. Run argos spec audit to read the cited sources." % times(self.audit["pending"], "finding")]
        if not c.rq.all:
            return "incomplete", "Nothing is verified yet: the specification must be read first", [
                "The agents turn it into requirements, and you accept them before any check is written."]
        if not c.st.runs:
            return "incomplete", "Nothing is proven yet on this version", [
                "The design or the test bench changed, or no regression has run. Older results do not count any more."]
        if bad:
            title = "Not ready: %d of %d proofs %s missing" % (len(bad), len(self.proof), "is" if len(bad) == 1 else "are")
            reasons = [p["ask"] + " " + p["value"] + "." for p in bad]
            return "incomplete", title, [rest] if rest else reasons
        return "ready", "Ready for your signature", [
            "All the evidence that this flow can give is there, on this version. Nobody can prove that no bug is left: read what the evidence does not say."]

    def _holds(self):
        c, x, F, out = self.case, self.cross, self.faults, []
        n = len([j for j in self.judged if j["n"] >= c.min_checks])
        if c.st.runs:
            k = self.runs
            out.append("%s passed on this version%s" % (times(k["pass"], "simulation"), ", none failed" if k["pass"] == len(c.st.runs) else ", %d did not" % (len(c.st.runs) - k["pass"])))
            masked = [b["id"] for b in c.bugs if b.get("masked") and b["status"] in OPEN_BUG]
            if masked:
                out[-1] += " (on a copy where %s %s corrected, so that the search goes on behind)" % (listed(masked), "is" if len(masked) == 1 else "are")
        if n and n == len(self.judged):
            out.append("each of the %d requirements was verified at the pins" % n)
        elif n:
            out.append("%d of %d requirements were verified at the pins" % (n, len(self.judged)))
        if x["possible"] and x["done"] == x["possible"] and not x["wrong"]:
            out.append("all %s event crossings in time were seen" % n_(x["possible"]))
        if F["counted"]:
            out.append("%s of %s mistakes made on purpose were noticed%s" % (n_(F["detected"]), n_(F["counted"]), "" if c.trained else ", measurements incomplete or out of date"))
        if F["unattributed"]:
            out.append("%s without a requirement tag, excluded from requirement evidence" % times(F["unattributed"], "detection"))
        return out

    # ---- the same thing, written for different readers
    def text(self):
        out = ["%s. %s" % (self.cfg.name, self.title)] + ["  " + w for w in self.why]
        if self.holds:
            out += ["", "What holds"] + ["  " + h for h in self.holds]
        out += ["", "What is left"]
        for g, rows in self.left:
            for i, r in enumerate(rows[:4]):
                out.append("  %-9s %s" % (g if not i else "", r["text"]))
                if r["do"] and g != "agents":
                    out.append("  %-9s   %s" % ("", r["do"][0]))
            if len(rows) > 4:
                out.append("  %-9s and %d more: argos next --count 20" % ("", len(rows) - 4))
            if g == "agents":
                out.append("  %-9s   in the chat, choose the agent lead and write: go on" % "")
        if not self.left:
            out.append("  nothing")
        out += ["", "What was proven"]
        sign = {"ok": "yes ", "part": "part", "no": "no  ", "bad": "NO  ", "old": "old "}
        w = max(len(p["short"]) for p in self.proof)
        for p in self.proof:
            out.append("  %s  %s  %s" % (sign[p["state"]], p["short"].ljust(w), p["value"]))
        return "\n".join(out)

    def markdown(self):
        out = ["# %s. %s" % (self.cfg.name, self.title), "", " ".join(self.why), ""]
        if self.holds:
            out += ["What holds:", ""] + ["- " + h for h in self.holds] + [""]
        out += ["| Question | Answer | |", "|---|---|---|"]
        sign = {"ok": "yes", "part": "partly", "no": "no", "bad": "no", "old": "on an earlier version"}
        out += ["| %s | %s | %s |" % (p["ask"], sign[p["state"]], p["value"]) for p in self.proof]
        cov = self.coverage
        if cov["rows"] or cov["stale"]:
            out += ["", "## External coverage", "", "Previous version" if cov["stale"] else
                    "%d measurements, %d below target" % (len(cov["rows"]), sum(r["below"] for r in cov["rows"]))]
        if self.left:
            out += ["", "## What is left", ""]
            names = dict(GROUPS)
            for g, rows in self.left:
                out += ["- **%s**: %s%s" % (names[g], "; ".join(r["text"] for r in rows[:4]), " and %d more" % (len(rows) - 4) if len(rows) > 4 else "")]
        for b in self.open:
            out += ["", "## " + b["id"], "", "```", ticket(self.cfg, b, self.case.rq.all, self.case.cr.events), "```"]
        out += ["", "%s, design and test bench %s. Computed by Argos, no figure was typed." % (today(), self.case.st.stamp[:10])]
        return "\n".join(out) + "\n"

    def simulations(self):
        """Stable order within a report so CI diagnostics link to the same run in HTML."""
        st = self.case.st
        for index, (key, r) in enumerate(sorted(st.runs.items()), 1):
            test, seed, extra = st.split(key)
            sig = r.get("sig")
            yield {"test": test, "seed": seed, "args": extra, "status": r["status"], "cycles": r.get("cycles", 0),
                   "message": r.get("msg") or r.get("why") or "", "signature": sig,
                   "bug": self.signatures[sig][2] if sig in self.signatures else None,
                   "replay": "python3 -m " + st.replay(key), "report": "index.html#run-%d" % index}

    def as_dict(self):
        bugs = [{"id": b["id"], "title": b["title"], "status": b["status"], "requirement": b["req"],
                 "masked": bool(b.get("masked")), "replay": replay(b), "report": "index.html#" + b["id"]} for b in self.open]
        return {"name": self.cfg.name, "date": today(), "title": self.title, "why": self.why, "holds": self.holds,
                "proof": self.proof, "left": self.left, "ready": self.ready, "verdict": self.verdict,
                "faults": self.faults, "audit": self.audit, "monitor": self.monitor, "coverage": self.coverage, "crossings": self.cross,
                "stamp": self.case.st.stamp, "dut_instances": self.instances, "counts": self.runs, "open_bugs": bugs,
                "problems": [r for r in self.simulations() if r["status"] != "pass"]}

    def junit(self):
        """Keep open bugs visible even when a temporary correction lets every simulation pass."""
        suite = ET.Element("testsuite", name="argos." + self.cfg.name, tests=str(sum(self.runs.values()) + len(self.open)),
                           failures=str(self.runs["fail"] + self.runs["hang"] + len(self.open)), errors=str(self.runs["none"]))
        for b in self.open:
            case = ET.SubElement(suite, "testcase", classname=self.cfg.name + ".bugs", name=b["id"] + " " + b["title"])
            failure = ET.SubElement(case, "failure", message=seen(b))
            failure.text = ticket(self.cfg, b, self.case.rq.all, self.case.cr.events) + "\nindex.html#" + b["id"]
        for run in self.simulations():
            name = "seed " + run["seed"]
            if run["args"]:
                name += " " + run["args"]
            case = ET.SubElement(suite, "testcase", classname=self.cfg.name + "." + run["test"], name=name)
            if run["status"] != "pass":
                tag = "error" if run["status"] == "none" else "failure"
                message = run["message"] or run["status"]
                problem = ET.SubElement(case, tag, message=message[:200], type=run["signature"] or run["status"])
                problem.text = "\n".join(filter(None, [run["signature"], run["bug"], message, run["replay"], run["report"]]))
        # Simulator output can contain terminal control characters forbidden in XML 1.0.
        xml = ET.tostring(suite, encoding="unicode")
        xml = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]", "\ufffd", xml)
        return '<?xml version="1.0" encoding="UTF-8"?>\n' + xml + "\n"


def why(cfg, ident):
    """The evidence for one requirement, in words."""
    s = Result(cfg)
    r = s.case.rq.by_id().get(ident)
    if not r:
        raise Stop("%s does not exist. The list: argos req list" % ident)
    j = [x for x in s.judged if x["id"] == ident][0]
    q = r["quote"] if isinstance(r["quote"], list) else [r["quote"]]
    say("%s: %s" % (ident, {"verified": "all its evidence is there", "open": "a bug is open", "partial": "evidence is missing", "none": "not verified on this version"}[j["state"]]),
        "", "Clause %s says" % r["clause"], *["  \"%s\"" % " ".join(x.split()) for x in q])
    say("Argos understands", "  " + r["says"], "")
    sign = {"ok": "yes", "no": "no ", "bad": "NO ", "na": "-  "}
    for k, name in STEPS:
        a, t = s.steps(r, j)[k]
        say("  %s  %-30s %s" % (sign[a], name, t))
    if r.get("how"):
        say("", "How it is checked", "  " + r["how"])
    code = s.case.code.get(ident, [])
    if code:
        say("", "Where", *["  %s:%d" % (c[0], c[1]) for c in code[:5]])


def write(cfg, d, s):
    """The files that go with the page."""
    for name, text in (("summary.md", s.markdown()), ("junit.xml", s.junit()),
                       ("result.json", json.dumps(s.as_dict(), indent=1, ensure_ascii=False) + "\n")):
        with open(os.path.join(d, name), "w", encoding="utf-8") as f:
            f.write(text)
