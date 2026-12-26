"""Command line:  python3 -m argos <command>.  Every number shown to a person comes from here, never from an agent."""
import argparse
import glob
import json
import os
import re
import signal
import subprocess
import sys
import textwrap
import time

from . import __version__
from .cfg import Config, Stop, say
from .ledger import Ledger, today

HELP = """Argos: agents look for bugs, scripts keep the evidence, humans decide.

  next                       what to do now, and which agent should do it
  auto [--plan]              lead runs routine steps up to the next handoff. --plan previews the queue
  coverage stamp | import <export.csv> --stamp <id> | show    external coverage counts
  status                     can it be signed, what is left and for whom, what was proven
  why <REQ>                  the evidence for one requirement, step by step
  report [--require-ready]   write HTML, Markdown, JUnit and JSON. With the flag, exit 1 unless ready for signature

Specification
  spec import [<file> --as <document>] | diff | show <clause> | search <text>
  spec audit [--json] [--questions] [--require-clean]    compare clauses, tables and requirements
  req gaps                   parts of the specification that no requirement quotes
  req add <file.json>        record requirements; each quote is checked against the document
  req skip <unit> --why ..   this part of the text holds no requirement
  req keep <REQ> .. --why ..      the clause changed, this requirement did not
  req drop <REQ> --why ..         its sentence is gone (if it is still there, a person decides)
  req checked <REQ> --why ..      the oracle has fitted the check to the new text
  req show <REQ> | list | how <REQ> "how it is verified"
  req quiz | grade <file.json> --by <model>      the second, independent reading
  events set <file.json> | list | help           what is crossed in time
  question list | add --clause .. --text ..

Simulation (Xcelium or Verilator, on LSF or on this machine)
  run <test> --seed <n> [--count <n>] [--fault <F>] [--args "+X=1"] [--aim "push=flush push>flush:1"]
  regress [--scale 0.5]      all the tests with new seeds, the runs that aim at rare crossings, the test of every past bug
  cross go | list [missing|thin|wrong|triples|<event>]   crossings of events in time
  retry                      rerun only simulations without a verdict, with their original seeds and arguments
  triage                     the failures of this version, grouped by signature
  bg <command ..>            run a long command in the background, then:  wait [--minutes 8] | stop

What the environment can detect
  train [--sample <n>]       inject faults and find the blind spots
  weak [unexercised|absorbed|visible|noresult]  missed faults and inconclusive measurements
  explain <F>                one fault, with the RTL around it
  ask [<F>]                  put a blind spot to the specification: A or B?
  answer <ASK> <A|B|both|silent> --req <REQ> --why ".."
  recheck <F> ..             after a correction of the environment
  settle <F> equivalent|tolerated --why ".."
  sabotage list | add <file.json> | run          deliberate violations, one per requirement
  exam [-n 100]              a blind exam with faults nobody has seen
  challenge <file.sv> ..     a person broke the RTL on purpose: is it seen?

Bugs of the design
  hunt next [--count <n>] | log <file.json> | close <HUNT> <n> --why ".." | list
  claim --req .. --test .. --seed .. --title ".."         (with the same --args or --aim as the run)
  bug [<BUG> [--ticket]] | verdict <BUG> confirmed|rejected --why ".." | fix <BUG> <file.json> | fixed <BUG> --by <name>

For a person only, at a keyboard
  decide [questions|<item>]  every decision that waits for you, one after the other
  approve [requirements|impossible|settled] [<item> ..|all]     what a person must accept
  reject <gate> <item> --why ".."
  question answer <Q> --text ".."

Installation
  (nothing)                  where the project stands, and the one thing to do now
  start <address> [..]       a new project from a repository, Git or SVN. [--block <folder>] [--to <folder>] [--for claude]
                             [--sim xcelium|verilator] [--farm lsf|local]: otherwise what this machine has
  sources [link|init|update] list repositories, register Git checkouts, restore pins or fetch new revisions
  setup --for claude|copilot [--guide]           installs the agents and the skills here
  plugin [<directory>]       writes the Copilot plugin: help, and your decisions in the chat
  config [<section>.<key> "<value>"]     what is left to check in argos.cfg, or change one line
  config sim xcelium|verilator, config farm lsf|local      all the lines of a simulator, or of a farm, at once
  doctor                     checks the installation, including that a failure is seen as a failure
  guard [--agent [lead|guide]]  check the project and optionally verify the named agent's hook
"""


def table(rows, head=None):
    rows = [[str(c) for c in r] for r in rows]
    if head:
        rows.insert(0, head)
    if not rows:
        return
    w = [max(len(r[i]) for r in rows) for i in range(len(rows[0]))]
    for r in rows:
        say("  " + "  ".join(c.ljust(w[i]) for i, c in enumerate(r)).rstrip())


def pct(a, b):
    return "%.1f %%" % (100.0 * a / b) if b else "-"


# ---------------------------------------------------------------- commands

def c_next(cfg, a):
    from .plan import tasks
    ts = [t for t in tasks(cfg, 99) if not a.role or t.who == a.role]
    if not ts:
        return say("Nothing to do%s." % (" for " + a.role if a.role else ""))
    for i, t in enumerate(ts[:a.count], 1):
        say("%d. [%s] %s" % (i, t.who, t.title))
        for l in t.todo:
            say("      " + l)
    if len(ts) > a.count:
        say("(%d more)" % (len(ts) - a.count))


def c_auto(cfg, a):
    from .auto import advance
    result = advance(cfg, a.plan)
    say(json.dumps(result, ensure_ascii=False))
    if result["status"] in ("blocked", "stalled"):
        sys.exit(1)


def c_status(cfg, a):
    from .result import Result
    say(Result(cfg).text())


def c_why(cfg, a):
    from .result import why
    for i in a.ids:
        why(cfg, i)


def c_spec(cfg, a):
    from .req import Requirements
    from .spec import Spec
    s = Spec(cfg)
    if a.what == "audit":
        from .spec_audit import audit
        if not s.docs or s.outdated():
            raise Stop("import the current specification first: argos spec import")
        result = audit(Requirements(cfg), a.questions)
        if a.json:
            print(json.dumps(result, ensure_ascii=False))
        else:
            say("%d units, %d register(s), %d numeric windows, %d symbolic. %d unresolved finding(s)." %
                tuple(result[k] for k in ("units", "registers", "windows", "symbolic", "pending")))
            for f in result["findings"]:
                say("%s %s [%s] %s %s" % (f["id"], f["kind"], f["code"], f["message"], f["question"] or ""))
                for ref in f["sources"]:
                    say("  %s §%s  %s" % (ref["doc"], ref["clause"], ref["text"]))
                if f["answer"]:
                    say("  Decision: " + f["answer"])
                    if f["fix"]:
                        say("  Correct the structured requirements before sign-off.")
            say("Pattern checks only. Review conditions, symbolic bounds and figures separately.")
        if a.require_clean and result["pending"]:
            sys.exit(1)
    elif a.what == "import":
        files = [cfg.dir(f) for f in a.args] or cfg.spec_files()
        if not files:
            raise Stop("no document: give one, or fill [project] spec")
        if a.as_ and len(files) != 1:
            raise Stop("--as goes with one document")
        for f in files:
            d, changed, gone = s.load(f, a.as_)
            if s.moved:
                n = Requirements(cfg).renumber(d["doc"], s.moved)
                say("  only the number changed: %s. %d requirement(s) follow" % (", ".join("%s is now %s" % x for x in sorted(s.moved.items())), n))
            n = sum(len(c["units"]) for c in d["clauses"])
            fig = [u for c in d["clauses"] for u in c["units"] if u["kind"] == "figure"]
            say("%s: %d clauses, %d pieces of text, revision %s" % (d["doc"], len(d["clauses"]), n, d["revision"]))
            if fig:
                say("  %d figure(s) to look at with your eyes or an agent that sees images: argos_data/spec/img" % len(fig))
            if changed or gone:
                say("  changed since the last import: %s" % (", ".join(changed) or "-") + ("; removed: " + ", ".join(gone) if gone else ""))
        st = Requirements(cfg).stale()
        if st:
            say("  %d requirement(s) go back to the reader: %s" % (len(st), ", ".join(r["id"] for r in st)), "  See: argos spec diff")
    elif a.what == "diff":
        spec_diff(cfg, s)
    elif a.what == "show":
        for n in a.args or [None]:
            for doc, d in s.docs.items():
                for c in d["clauses"]:
                    if n is None or c["clause"] == n or c["clause"].startswith(n + "."):
                        say("%s  %s%s" % (c["clause"], c["title"], "   (%s)" % doc if len(s.docs) > 1 else ""))
                        for u in c["units"]:
                            say("   [%s]%s %s" % (u["id"], " {%s}" % u["tag"] if u.get("tag") else "", u["text"]))
    elif a.what == "search":
        for doc, c, u in s.units():
            if all(w.lower() in u["text"].lower() for w in a.args):
                say("  [%s] %s" % (doc + ":" + u["id"] if len(s.docs) > 1 else u["id"], u["text"]))
    else:
        raise Stop("spec import | audit | diff | show <clause> | search <text>")


def spec_diff(cfg, s):
    """What changed between the last two versions, and everything that hangs on it."""
    from .approve import Approvals
    from .req import Requirements, implemented, norm
    rq, code, led = Requirements(cfg), implemented(cfg), Ledger(cfg)
    stale, gaps = set(r["id"] for r in rq.stale()), set(norm(u["text"]) for _, _, u in rq.gaps()[0])
    waiting = dict((k, x) for k, _, x in Approvals(cfg).waiting("requirements"))
    some = False
    for name in sorted(s.docs):
        rows = s.diff(name)
        if not rows:
            continue
        some = True
        say("%s: %s, before it was %s" % (name, s.docs[name]["revision"], s.previous(name)["revision"]))
        for c in sorted(set(r[0] for r in rows), key=lambda x: [int(y) if y.isdigit() else 0 for y in x.split(".")]):
            say("", "Clause " + c)
            for _, was, now in [r for r in rows if r[0] == c]:
                say(*(["  - " + was] if was else []) + (["  + " + now + ("   (nobody has read it yet)" if now in gaps else "")] if now else []))
            for r in [r for r in rq.all if r["clause"] == c and r.get("doc", name) == name]:
                t = ["its sentence changed" if not rq.quoted(r) else "to read again, its sentence is still there"] if r["id"] in stale else []
                t += ["its check must be reviewed"] if r.get("recheck") and r["id"] in code else []
                t += ["no check"] if r["id"] not in code else []
                t += ["waits for your approval"] if r["id"] in waiting else []
                say("    %s  %-60s %s" % (r["id"], r["says"][:60], ", ".join(t) or "up to date"))
            for x in led.events()["impossible"]:
                if c in re.findall(r"\d+(?:\.\d+)*", str(x.get("clause", ""))):
                    say("    excluded crossing: %s" % x["cells"][:80])
    if not some:
        say("Nothing changed since the first import.")


def c_req(cfg, a):
    from .req import Requirements, implemented, load_json
    rq = Requirements(cfg)
    if a.what == "gaps":
        gaps, total, skipped = rq.gaps()
        say("%d of %d pieces of text are accounted for: %d in requirements, %d set aside." % (
            total - len(gaps), total, total - len(gaps) - skipped, skipped))
        last = None
        for doc, c, u in gaps[:a.count or 40]:
            if last != (doc, c["clause"]):
                last = (doc, c["clause"])
                say("%s  %s" % (c["clause"], c["title"]))
            unit = doc + ":" + u["id"] if len(rq.spec.docs) > 1 else u["id"]
            say("   [%s] %s" % (unit, u["text"]))
        if len(gaps) > (a.count or 40):
            say("(%d more)" % (len(gaps) - (a.count or 40)))
    elif a.what == "add":
        good, bad = rq.add([r for f in a.args for r in load_json(f)])
        say("%d requirement(s) recorded: %s" % (len(good), ", ".join(r["id"] for r in good)))
        for who, why in bad:
            say("REFUSED %s" % who, *["   - " + w for w in why])
        if bad:
            sys.exit(1)
    elif a.what == "skip":
        rq.aside(a.args[0], a.why or " ".join(a.args[1:]))
        say("%s set aside" % a.args[0])
    elif a.what == "show":
        code = implemented(cfg)
        for i in a.args:
            r = rq.by_id().get(i)
            if not r:
                raise Stop("%s does not exist" % i)
            say("%s  %s   [clause %s, %s, risk %s]%s" % (r["id"], r["says"], r["clause"], r["kind"], r.get("risk"),
                                                          "  spec id " + r["tag"] if r.get("tag") else ""))
            q = r["quote"] if isinstance(r["quote"], list) else [r["quote"]]
            if r.get("scope") or len(rq.spec.docs) > 1:
                say("  document: %s  scope: %s" % (r.get("doc"), r.get("scope", "default")))
            say(*['  specification: "%s"' % x for x in q])
            if r.get("latency"):
                l = r["latency"]
                say("  timing: from %s to %s, %s to %s cycles" % (l.get("from"), l.get("to"), l.get("min"), l.get("max")))
            if r.get("events"):
                say("  events: " + ", ".join(r["events"]))
            ex = r.get("example")
            if ex:
                say("  example: given %s, when %s, then %s" % (ex.get("given", "reset"), ex["when"], json.dumps(ex["then"])))
            if r.get("recheck"):
                say("  CHANGED on %s, its check was not reviewed since. Before: %s" % (r["recheck"]["date"], r["recheck"]["was"]))
            say("  verified by: " + (r.get("how") or "(not described yet)"))
            say(*["    %s:%d  %s" % x for x in code.get(i, [])] or ["    nothing in the environment names it"])
    elif a.what == "list":
        code = implemented(cfg)
        table([[r["id"], r["clause"], r["kind"], "checked" if r["id"] in code else "-", r["says"][:90]] for r in rq.all])
    elif a.what == "how":
        rq.set(a.args[0], how=" ".join(a.args[1:]))
        say("ok")
    elif a.what in ("keep", "checked", "drop"):
        if not a.args:
            raise Stop('req %s <REQ> --why "..."' % a.what)
        from .approve import person
        for i in a.args:
            if a.what == "keep":
                rq.keep(i, a.why or "")
            elif a.what == "checked":
                rq.checked(i, a.why or "")
            else:
                rq.drop(i, a.why or "", person)
        say("%s: ok" % ", ".join(a.args))
    elif a.what == "quiz":
        q = rq.quiz()
        say(json.dumps(q[:a.count or 60], indent=1, ensure_ascii=False))
    elif a.what == "grade":
        same, differ = rq.grade(load_json(a.args[0]), a.by or "second reader")
        say("%d answer(s) agree with the first reading, %d differ" % (same, len(differ)))
        for r, d in differ:
            say("  %s (clause %s): %s" % (r["id"], r["clause"], "; ".join("%s: %s / %s" % (k, x, y) for k, (x, y) in d.items())),
                "     question %s is open for a person" % r["reading"]["question"])
    else:
        raise Stop("req gaps | add | keep | drop | checked | skip | show | list | how | quiz | grade")


def c_events(cfg, a):
    from .req import load_json
    from .timing import Crossings
    cr, led = Crossings(cfg), Ledger(cfg)
    if a.what == "set":
        e = load_json(a.args[0])[0]
        for k, v in (("events", {}), ("states", {}), ("ports", {}), ("impossible", [])):
            e.setdefault(k, v)
        bad = cr.validate(e)
        if bad:
            raise Stop("not recorded:\n  " + "\n  ".join(bad))
        led.save_events(e)
        w = Crossings(cfg).wanted()
        say("%d events, %d states: %d crossings to see, %d impossible" % (
            len(e["events"]), len(e["states"]), len([1 for v in w.values() if not v]), len([1 for v in w.values() if v])))
    elif a.what == "list":
        for n, v in sorted(cr.events.items()):
            say("  %-14s %-8s %s" % (n, v.get("port") or ("in " + v["of"] if v.get("of") else ""), v["says"]))
        for n, v in sorted(cr.states.items()):
            say("  state %-8s %s" % (n, " ".join(v)))
        for x in cr.e["impossible"]:
            say("  impossible %s: %s" % (x["cells"], x["why"]))
    else:
        say(textwrap.dedent("""\
            argos events set events.json, with:
            {"ports":  {"apb": {"gap": 2, "why": "an APB access takes at least two cycles"}},
             "events": {"push":  {"says": "a beat is accepted on the input", "port": "in"},
                        "loss":  {"says": "a beat is lost", "of": "push"},
                        "flush": {"says": "CTRL.FLUSH is written with 1", "port": "apb"}},
             "states": {"fill": ["empty", "one", "mid", "almost", "full"], "mode": ["BLOCK", "DROP"]},
             "impossible": [{"cells": "reset=*", "why": "no access completes while reset is low", "clause": "2.1"}]}
            port: events of the same interface cannot be closer than "gap" cycles. An event may have its own "gap".
            transfer: a name shared by the events that one single transfer can cause (the fields of one register).
            of:   the event only happens together with another one; it is not crossed on its own.
            An event declared impossible and seen later is an error: declare only what the specification excludes."""))


def c_question(cfg, a):
    led = Ledger(cfg)
    if a.what == "add":
        if not a.clause or not a.text:
            raise Stop("--clause and --text")
        q = led.add("questions", {"id": led.next_id("questions", "Q"), "date": today(), "clause": a.clause, "req": a.req,
                                  "text": a.text, "status": "open", "source": a.by or "agent"})
        say("%s is open" % q["id"])
    elif a.what == "answer":
        from .approve import person
        if not a.args or not a.text:
            raise Stop("question answer <Q> --text \"...\"")
        led.find("questions", a.args[0])
        a.by = person(a.by)
        led.update("questions", a.args[0], status="answered", answer=a.text, answered_by=a.by, answered=today())
        say("%s answered. If the requirement changes, update it with 'argos req add'" % a.args[0])
    else:
        for q in led.load("questions"):
            if q["status"] == "open" or a.all:
                say("%s  clause %s %s [%s]" % (q["id"], q["clause"], q.get("req") or "", q["status"]))
                say(textwrap.fill(q["text"], 110, initial_indent="    ", subsequent_indent="    "))


def c_approve(cfg, a):
    from .approve import Approvals, person, show
    if not a.items:
        return show(cfg, a.gate)
    p, decision = Approvals(cfg), "rejected" if a.cmd == "reject" else "approved"
    if decision == "approved" and a.items == ["all"]:
        show(cfg, a.gate)
    got = p.decide(a.gate, a.items, decision, person(a.by), getattr(a, "why", None) or "")
    say("%d item(s) %s" % (len(got), decision))


def c_card(cfg, a):
    from .cards import show_card
    show_card(cfg, a.item)


def c_heard(cfg, a):
    from .cards import heard
    heard(cfg, a.mark)


def c_decide(cfg, a):
    from .cards import decide
    decide(cfg, a.item)


def arguments(cfg, a):
    """--args and --aim, as one string that can be replayed anywhere."""
    from .timing import Aims
    return " ".join(x for x in (a.args_, Aims(cfg).by_hand(cfg, a.aim) if a.aim else "") if x)


def c_run(cfg, a):
    from .bugs import Bugs
    from .sim import show
    from .state import State
    b = Bugs(cfg)
    a.args_ = arguments(cfg, a)
    build, extra = "plain", a.args_
    if a.fault:
        from .campaign import Campaign
        c = Campaign(cfg, True)
        c.pool()
        f = [x for m in c.makers.values() for x in m.faults() if x.key == a.fault]
        if not f:
            raise Stop("%s does not exist in this RTL" % a.fault)
        f[0].num = 1
        c.sim.build_or_stop("one", c._write("one", f, False))
        build, extra = "one", extra + " +ARGOS_FAULT=1"
    else:                                                        # not for a fault: it would compile the design over the copy
        b.sim.build_or_stop(build)
    st = State(cfg)
    rs = b.sim.run
    base = os.path.join(cfg.work, "runs")
    tag = "." + a.fault if a.fault else ""
    runs = [(os.path.join(base, "%s.%s%s" % (a.test, s, tag)), a.test, s, extra) for s in range(a.seed, a.seed + a.count)]
    runs = [(d, t, s, "%s +ARGOS_EVENTS=%s" % (x, os.path.join(d, "events.txt"))) for d, t, s, x in runs]
    got = rs(build, runs, "run")
    for (d, t, s, _), r in zip(runs, got):
        with open(os.path.join(d, "result.json"), "w") as f:
            json.dump(dict(r.short(), test=t, seed=s), f)
        if not a.fault:
            st.add(t, s, r, a.args_)
        if a.count <= 6 or r.status != "pass":
            show(r, t, s)
    if not a.fault:
        st.save()
    if a.aim:
        seen = {}
        for d, _, _, _ in runs:
            for l in open(os.path.join(d, "evidence.txt")) if os.path.exists(os.path.join(d, "evidence.txt")) else []:
                if l.startswith("X "):
                    c, k = l[2:].strip().split("|")
                    seen[c] = seen.get(c, 0) + int(k)
        say("  " + ", ".join("%s seen %d time(s)" % (c, seen.get(c, 0)) for c in open(
            a.args_.split("+ARGOS_WANT=")[1].split()[0].replace("{ledger}", cfg.ledger)).read().split()))
    if a.count > 1:
        say("%d of %d pass" % (len([r for r in got if r.status == "pass"]), len(got)))
    if any(r.status != "pass" for r in got):
        sys.exit(1)


def c_regress(cfg, a):
    from .state import State
    st = State(cfg, a.quiet)
    if a.cmd == "retry":
        c = st.retry()
        if c is None:
            return say("No simulations without a verdict on this version.")
    else:
        _, _, c = st.regress(a.scale, a.test)
    total = sum(c.values())
    say("%d run(s): %d pass, %d fail, %d hang, %d without verdict" % (total, c["pass"], c["fail"], c["hang"], c["none"]))
    c_triage(cfg, a, st)
    if c["pass"] != total:
        sys.exit(1)


def c_triage(cfg, a, st=None):
    from .state import State
    st = st or State(cfg)
    sig = st.signatures()
    for s, (msg, runs, bug) in sorted(sig.items(), key=lambda x: -len(x[1][1])):
        say("  %-28s %4d run(s)  %s" % (s, len(runs), bug or "NEW"), "      %s" % (msg or "")[:150],
            "      " + State.replay(runs[0]))
    none = [k for k, r in st.runs.items() if r["status"] == "none"]
    if none:
        say("  no verdict for %d run(s), for example %s: %s" % (len(none), none[0], st.runs[none[0]]["why"]),
            "      " + State.replay(none[0]), "  retry all simulations without a verdict: argos retry")
    if not sig and not none:
        say("  no failure on this version (%d runs)" % len(st.runs))


def c_cross(cfg, a):
    from .state import State
    from .timing import Aims, Crossings, count
    st, cr = State(cfg, a.quiet), Crossings(cfg)
    if not cr.events:
        raise Stop("declare the events first: argos events help")
    t = cr.table(st.ev)
    c = count(t)
    if a.what == "go":
        test, aims = cfg.get("crossings", "test"), Aims(cfg)
        n, before, missed, tried = a.count or cfg.num("crossings", "runs", 8), c, {}, 0
        noop = set()
        st.sim.build_or_stop("plain")
        for turn in range(cfg.num("crossings", "rounds", 5)):
            want = sorted(k for k, v in t.items() if v in ("missing", "thin") and missed.get(k, 0) < 2 * n)
            if not want:
                break
            aim = aims.write(want)
            first = max([499999] + [int(State.split(k)[1]) for k in st.runs if State.split(k)[2]]) + 1
            jobs = [(os.path.join(cfg.work, "cross", "%s.%d" % (test, first + i)), test, first + i, aims.arg(aim)) for i in range(n)]
            seen = dict(st.ev.cells)
            got = st.sim.run("plain", jobs, "crossings, round %d, %d wanted" % (turn + 1, len(want)))
            for (d, _, s, _x), r in zip(jobs, got):
                st.add(test, s, r, aims.arg(aim))
                log = os.path.join(d, "run.log")
                if not os.path.exists(log):
                    log = os.path.join(d, "run.out")
                if not os.path.exists(log):
                    continue
                with open(log, errors="replace") as f:
                    text = f.read()
                noop.update(re.findall(r"\[ARGOS_NO_OP\] (\S+)", text))
                for m in re.findall(r"\[ARGOS_UNREACHED\] (\S+)", text):
                    missed[m] = missed.get(m, 0) + 1
            st.save()
            tried, t = tried + n, cr.table(st.ev)
            hit = [k for k in want if st.ev.cells.get(k, 0) > seen.get(k, 0)]
            if hit:
                aims.keep(aim, test, n, len(want))               # they will be needed again on the next version
            # Even an unsuccessful round needs its target file for replay.
            if any(r.status != "pass" for r in got):
                break
        if not tried:
            return say("Every possible crossing has been seen at least %d times, in %d runs or more." % (cr.need, cr.need_runs))
        c = count(t)
        say("%d of %d possible crossings before, %d after %d runs" % (before["done"], c["possible"], c["done"], tried))
        if st.signatures() or st.count()["none"]:
            c_triage(cfg, a, st)
        if noop:
            say("No operation of the environment produces %s: its crossings only happen by chance. Add one." % ", ".join(sorted(noop)))
        never = sorted(k for k, v in t.items() if v in ("missing", "thin") and missed.get(k, 0) >= n)
        if never:
            say("%d never happened whatever the offset. For each one: excluded by the specification (declare it with its"
                % len(never), "reason in the events file), or an operation is missing in the environment:")
            _cells(never[:60])
        if any(r.status != "pass" for r in got):
            sys.exit(1)
        return
    pick = a.args[0] if a.args else "missing"
    if pick == "triples":
        cells = sorted("%s  %s x%d" % (k, v, st.ev.cells.get(k, 0)) for k, v in t.items() if k.count("=") == 2)
    elif pick in ("missing", "thin", "wrong", "done", "impossible"):
        cells = sorted(k for k, v in t.items() if v == pick)
    else:
        cells = sorted("%s  %s x%d" % (k, v, st.ev.cells.get(k, 0)) for k, v in t.items()
                       if pick in re.split(r"[>=:]", k) and v != "impossible")
    say("%d done, %d thin (fewer than %d times), %d missing, %d impossible, %d declared impossible but seen" % (
        c["done"], c["thin"], cr.need, c["missing"], c["impossible"], c["wrong"]))
    say("%s:" % pick)
    _cells(cells[:a.count or 80])


def _cells(cells):
    w = max([len(c) for c in cells] or [1]) + 2
    n = max(1, 110 // w)
    for i in range(0, len(cells), n):
        say("  " + "".join(c.ljust(w) for c in cells[i:i + n]))


def c_train(cfg, a, only=None):
    from .campaign import Campaign
    from .state import State
    rows, s, lost, skipped = Campaign(cfg, a.quiet).train(a.sample, only)
    st = State(cfg)
    if any(r["stamp"] != st.stamp for r in rows):
        raise Stop("inputs changed during training: run argos train again")
    if not only:
        st.trained = "yes" if rows and all(r["status"] != "noresult" for r in rows) else None
        st.save()
    c = s["counts"]
    say("%d of %d injected faults detected (%s)" % (s["detected"], s["counted"], pct(s["detected"], s["counted"])),
        "  visible at the pins, no check complained   %d" % c.get("visible", 0),
        "  exercised, never reached the pins          %d" % c.get("absorbed", 0),
        "  never exercised                            %d" % c.get("unexercised", 0),
        "  without a reliable measurement             %d" % c.get("noresult", 0),
        "  settled with a reason                      %d" % (c.get("equivalent", 0) + c.get("tolerated", 0)),
        "  mistakes in time                           %d of %d detected" % tuple(s["temporal"]),
        "  possible faults in this RTL %d, dropped because they do not compile %d" % (s["pool"], s["dropped"]))
    if lost:
        say("  LOST: %d fault(s) were detected before and are not any more. A check was weakened, or a scenario disappeared:"
            % len(lost), *["     %s  %s line %d  was seen by %s" % (r["key"], r["file"], r["line"], r.get("was")) for r in lost[:10]])
    if s["silent"] is not None:
        say("  with every fault off, the pins change as often as in the design, changes that last no time included" if not s["silent"] else
            "  with every fault off, some pins change more often than in the design, for no time: %s.\n"
            "    The values agree at every clock edge. Look at it if the test bench waits for one of them with @" % ", ".join(
                "%s %d instead of %d" % (p, b, a) for p, a, b in s["silent"][:6]))
    if skipped:
        say("  no fault was made in %d construct(s), not read or left alone, for example %s line %d: %s" % (
            len(skipped), os.path.relpath(skipped[0][0], cfg.root), skipped[0][1], skipped[0][2]))
    if not rows or any(r["status"] == "noresult" for r in rows):
        raise Stop("incomplete fault measurements: check the simulator logs and run argos train again")
    return rows


def c_weak(cfg, a):
    fs = [f for f in Ledger(cfg).load("faults") if f["status"] != "detected" and not f.get("settled")]
    if a.what:
        fs = [f for f in fs if f["status"] == a.what]
    unit = {}
    for f in fs:
        unit.setdefault(f["unit"], []).append(f)
    say("%d fault(s), grouped by piece of logic. One scenario usually catches several." % len(fs))
    for u, l in sorted(unit.items(), key=lambda x: -len(x[1]))[:a.count]:
        say("%s  (%s)" % (u, l[0]["file"]))
        for f in sorted(l, key=lambda f: f["line"])[:12]:
            say("   %s line %-4d %-11s %-13s %s  ->  %s" % (f["key"], f["line"], f["status"], f["kind"], f["old"][:50], f["new"][:60]))
        if len(l) > 12:
            say("   (%d more)" % (len(l) - 12))


def c_explain(cfg, a):
    from .ask import explain
    for k in a.keys:
        explain(cfg, k)


def c_ask(cfg, a):
    from .ask import Ask
    led = Ledger(cfg)
    asked = set(json.load(open(Ask(cfg).sealed))[x["id"]]["fault"] for x in led.load("answers")
                if os.path.exists(Ask(cfg).sealed) and x["id"] in json.load(open(Ask(cfg).sealed)) and
                (x["status"] == "open" or x.get("outcome") == "design is right" and not a.again))
    fs = [f for f in led.load("faults") if f["status"] == "visible" and not f.get("settled") and not f.get("sealed")]
    if a.key:
        fs = [led.find("faults", a.key)]
    else:
        fs = [f for f in fs if f["key"] not in asked]
    if not fs:
        op = [x for x in led.load("answers") if x["status"] == "open"]
        if op:
            say("%d question(s) already open:" % len(op), *op[0]["text"])
            return
        return say("No blind spot to ask about. Run 'argos train' after each change of the environment.")
    q, lines = Ask(cfg).question(fs[0])
    say(*lines)
    if len(fs) > 1:
        say("", "(%d more after this one)" % (len(fs) - 1))


def c_answer(cfg, a):
    from .ask import Ask
    say(Ask(cfg).answer(a.id, a.choice, a.req, a.why or ""))


def c_recheck(cfg, a):
    keys = a.keys or [f["key"] for f in Ledger(cfg).load("faults") if f["status"] != "detected" and not f.get("settled")
                      and not f.get("sealed")]
    if not keys:
        return say("Nothing to check again.")
    rows = c_train(cfg, a, keys)
    if len(rows) <= 40:
        table([[r["key"], r["status"], r.get("by") or "", r.get("req") or "", "%s line %d" % (r["file"], r["line"])] for r in rows])


def c_settle(cfg, a):
    from .ask import settle
    settle(cfg, a.key, a.how, a.why or "", a.by or "skeptic")
    say("%s settled as %s, listed in the report with its reason" % (a.key, a.how))


def c_sabotage(cfg, a):
    from .req import load_json
    from .sabotage import Sabotage
    s = Sabotage(cfg, a.quiet)
    if a.what == "add":
        say("%s sealed" % ", ".join(s.add([r for f in a.args for r in load_json(f)])))
    elif a.what == "run":
        rows = s.measure()
        good = [r for r in rows if r["status"] == "detected"]
        say("%d of %d deliberate violations detected" % (len(good), len(rows)))
        for r in rows:
            if r["status"] != "detected":
                say("  %s violates %s: %s" % (r["key"], r["req"], {
                    "visible": "the pins changed and no check complained", "absorbed": "no test makes it visible"}.get(r["status"], r.get("why", r["status"]))))
        if any(r["status"] == "noresult" for r in rows):
            raise Stop("incomplete violation measurements: check the simulator logs and run argos sabotage run again")
    else:
        m = s.missing()
        say("%d requirement(s), %d without a violation. Two or three per requirement, one of them only in a rare situation." % (
            len(m), len([1 for _, n in m if not n])))
        for r, n in sorted(m, key=lambda x: x[1])[:a.count or 30]:
            say("  %s  %d  clause %-5s %s" % (r["id"], n, r["clause"], r["says"]))


def c_exam(cfg, a):
    from .campaign import Campaign
    e, _ = Campaign(cfg, a.quiet).exam(a.n)
    say("%s: %d of %d faults that nobody had seen are detected (%s)" % (e["id"], e["detected"], e["n"], pct(e["detected"], e["n"])),
        "  with 95 %% confidence, at least %.1f %% of the faults of this kind would be" % (100 * e["at_least"]),
        "  mistakes in time: %d of %d" % tuple(e["temporal"]))
    if e["missed"]:
        say("  the %d missed fault(s) now join the training set: argos weak" % len(e["missed"]))


def c_challenge(cfg, a):
    from .sim import Sim
    sim, rtl, use = Sim(cfg, a.quiet), cfg.rtl_files(), {}
    for f in a.files:
        hit = [r for r in rtl if os.path.basename(r) == os.path.basename(f)]
        if len(hit) != 1:
            raise Stop("%s: no RTL file has this name" % f)
        if open(f).read() == open(hit[0]).read():
            raise Stop("%s is identical to the RTL: change something first" % f)
        use[hit[0]] = os.path.abspath(f)
    from .campaign import Campaign
    from .state import State
    pool = State(cfg).pool()[:cfg.num("faults", "runs", 200)]
    sim.build_or_stop("challenge", use)
    if not pool:
        raise Stop("challenge needs at least one simulation")
    base, seen, diff = os.path.join(cfg.work, "challenge"), [], []
    missing = 0
    n = 0
    while n < len(pool) and not seen:                            # a few runs of each test, then the others
        part = pool[n:n + max(16, n)]
        got = sim.run("challenge", [(os.path.join(base, Campaign.name(r)),) + r[:3] for r in part], "challenge")
        seen = [(r, x) for r, x in zip(part, got) if x.fault_verdict() == "detected"]
        missing += len(part) - len(got) + sum(x.fault_verdict() == "noresult" for x in got)
        diff += [r for r, x in zip(part, got) if x.status == "pass" and x.pins and x.pins != r[3]]
        n += len(part)
    if seen:
        r, x = seen[0]
        say("SEEN in %d of %d runs. First: %s seed %d" % (len(seen), n, r[0], r[1]), "  %s: %s" % (x.id, x.msg),
            "  log %s" % os.path.join(x.dir, "run.log"))
        return
    if missing:
        raise Stop("challenge incomplete: %d run(s) without a proven detection or a valid pin comparison" % missing)
    if diff:
        say("NOT SEEN, and the pins changed in %d of %d runs, for example %s seed %d. This is a hole in the checks." % (
            len(diff), n, diff[0][0], diff[0][1]))
    else:
        say("NOT SEEN: in the %d runs of this version, the pins never changed. Either no test creates the situation, or the"
            % n, "change has no effect that the outside can see.")
    sys.exit(1)


def c_hunt(cfg, a):
    from .hunt import Hunt
    from .req import load_json
    h = Hunt(cfg)
    if a.what == "next":
        done = set()
        for n, _, u, angle, weak in h.ranked():
            if u["id"] in done:
                continue
            done.add(u["id"])
            h.sheet(u, angle, weak)
            say("")
            if len(done) >= (a.count or 1):
                break
        c = h.coverage()
        say("%d of %d attacks made. Record yours with: argos hunt log hunt.json" % (c["once"], c["cells"]))
        say('{"unit": "%s", "angle": "%s", "by": "<model>", "hypotheses": [' % (u["id"], angle),
            '  {"says": "what could go wrong, in which cycle", "result": "refuted", "runs": ["test/seed"]},',
            '  {"says": "...", "result": "refuted", "why": "line 57 clears it because ..."},',
            '  {"says": "...", "result": "bug", "bug": "BUG-001"},',
            '  {"says": "...", "result": "open", "req": "REQ-012", "why": "what is missing to decide"}]}')
    elif a.what == "log":
        for f in a.args:
            for x in load_json(f):
                r = h.log(x)
                say("%s recorded: %s, %d hypotheses" % (r["id"], r["result"], len(r["hypotheses"])))
    elif a.what == "close":
        if len(a.args) != 2 or not a.args[1].isdigit():
            raise Stop('hunt close <HUNT> <number of the hypothesis> --why "..."')
        h.close(a.args[0], int(a.args[1]), a.why or "")
        say("%s, hypothesis %s is closed" % tuple(a.args))
    else:
        b = h.board()
        table([[u["id"], "%s:%d-%d" % (u["file"], u["from"], u["to"]), " ".join(
            x + ("*" * len(b.get((u["id"], x), []))) for x in u["angles"])] for u in h.units()], ["unit", "where", "angles (* = hunted once)"])


def c_claim(cfg, a):
    from .bugs import Bugs
    b = Bugs(cfg).claim(a.req, a.test, a.seed, a.title, a.unit, a.angle, a.by or "hunter", arguments(cfg, a))
    say("%s recorded: %s" % (b["id"], b["title"]), "  %s, twice with the same signature %s" % (b["check"], b["sig"]),
        "  A skeptic must now try to refute it, in a new session: argos bug %s" % b["id"])


def c_bug(cfg, a):
    led = Ledger(cfg)
    if not a.id:
        return table([[b["id"], b["status"], b["req"], "%s/%s" % (b["test"], b["seed"]), b["title"][:80]] for b in led.load("bugs")])
    b = led.find("bugs", a.id)
    if a.ticket:
        from .result import ticket
        return say(ticket(cfg, b))
    say("%s  %s   [%s]" % (b["id"], b["title"], b["status"]), "  violates %s, seen by %s: %s" % (b["req"], b["check"], b["msg"]),
        "  replay: argos run %s --seed %s%s" % (b["test"], b["seed"], ' --args "%s"' % b["extra"] if b.get("extra") else ""))
    if a.full:
        say(*["  %s  %s" % tuple(x) for x in b["log"]])


def c_verdict(cfg, a):
    from .bugs import Bugs
    if a.verdict not in ("confirmed", "rejected"):
        raise Stop("confirmed or rejected")
    b = Bugs(cfg).change(a.id, a.verdict, a.why or "", a.by or "skeptic")
    say("%s is %s" % (b["id"], b["status"]))


def c_fix(cfg, a):
    from .bugs import Bugs
    from .req import load_json
    d = load_json(a.file)
    edits = d[0].get("edits") if len(d) == 1 and "edits" in d[0] else d
    r = Bugs(cfg).fix(a.id, edits)
    say("%s is hidden by a temporary fix, on a copy of the RTL. Its test: %s" % (a.id, r.status),
        "Run 'argos regress': the hunt goes on behind it.")


def c_fixed(cfg, a):
    from .bugs import Bugs
    Bugs(cfg).fixed(a.id, a.by or "person")
    say("%s is fixed: its test passes on the RTL of the designer, and stays in every regression" % a.id)


def c_guard(cfg, a):
    from .guard import guard
    from .wall import consume_guard, last_seen
    active = consume_guard(cfg, a.agent) if a.agent else None
    bad, age = guard(cfg), last_seen(cfg)
    if active is False or active is None and (age is None or not 0 <= age <= 300):
        text = ("the wall between the agents is not active: it did not see this command. Claude Code: accept the trust dialog "
                "of this folder, and do not use 'claude -p'. Copilot: trust the folder and enable chat.useHooks in VS Code. "
                "On older versions, also enable chat.useCustomAgentHooks if available")
        if a.agent or os.environ.get("CLAUDECODE"):
            bad.append(text)
        else:
            say("If an agent typed this command, " + text + ".")
    if bad:
        say("REFUSED:", *["  - " + b for b in bad])
        sys.exit(1)
    say("Nothing to report.")


def c_coverage(cfg, a):
    from . import coverage
    from .result import pct
    from .state import State
    stamp = State(cfg).stamp
    if a.what == "stamp":
        return say(stamp)
    if a.what == "import":
        if not a.path or not a.stamp:
            raise Stop("coverage import <export.csv> --stamp <id from argos coverage stamp>")
        coverage.import_file(cfg, a.path, a.stamp)
    report = coverage.current(cfg, stamp)
    if report["stale"]:
        say("Coverage belongs to a different version. Export again.")
    if not report["rows"]:
        say("No coverage imported for this version.")
    for row in sorted(report["rows"], key=lambda r: r["covered"] / r["total"]):
        say("%s  %s  %d/%d  %s%s" % (row["scope"], row["metric"], row["covered"], row["total"],
                                      pct(row["covered"], row["total"]), " below target" if row["below"] else ""))
    if report["missing"]:
        say("Missing required metrics: " + ", ".join(report["missing"]))


def c_report(cfg, a):
    from .report import write
    out, s = write(cfg)
    say("%s. %s" % (cfg.name, s.title), *["  " + w for w in s.why])
    say("", "written: " + out, "         summary.md for a mail, junit.xml for Jenkins and result.json are next to it")
    if a.require_ready and not s.ready:
        sys.exit(1)


def c_config(cfg, a):
    from .guess import change, show
    if a.args and len(a.args) < 2:
        raise Stop('argos config <section>.<key> "<value>"')
    if a.args:
        change(cfg.path, a.args[0], " ".join(a.args[1:]))
    show(cfg.path)


def c_sources(cfg, a):
    from . import sources
    if a.what == "link":
        return sources.link(cfg.root, sources.listed(cfg))
    if a.what not in (None, "init", "update"):
        raise Stop("argos sources [link|init|update]")
    {None: sources.show, "init": sources.init, "update": sources.update}[a.what](cfg)


def c_doctor(cfg, a):
    from .doctor import doctor
    if not doctor(cfg):
        sys.exit(1)


def c_bg(cfg, a):
    if not a.args:
        raise Stop("bg <command and its options>")
    d = os.path.join(cfg.work, "bg")
    os.makedirs(d, exist_ok=True)
    n = len(glob.glob(os.path.join(d, "*.log"))) + 1
    log = os.path.join(d, "%d.log" % n)
    env = dict(os.environ, PYTHONUNBUFFERED="1", ARGOS_CONFIG=cfg.path)
    env["PYTHONPATH"] = os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + os.pathsep + env.get("PYTHONPATH", "")
    with open(log, "w") as f:
        p = subprocess.Popen(["sh", "-c", 'python3 -m argos "$@"; echo "ARGOS_BG_END $?"', "sh"] + a.args, stdout=f,
                             stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, env=env, preexec_fn=os.setsid)
    with open(os.path.join(d, "%d.pid" % n), "w") as f:
        f.write("%d %s\n" % (p.pid, " ".join(a.args)))
    say("job %d started: argos %s" % (n, " ".join(a.args)), "argos wait %d --minutes 8" % n)


def c_stop(cfg, a):
    """Stops a background job and its simulations, on this machine or on LSF."""
    d = os.path.join(cfg.work, "bg")
    pids = sorted((int(os.path.basename(p)[:-4]), p) for p in glob.glob(os.path.join(d, "*.pid")))
    n = a.n or (pids[-1][0] if pids else 0)
    if n not in dict(pids):
        raise Stop("no background job %s" % (a.n or "was started"))
    if "ARGOS_BG_END" in open(os.path.join(d, "%d.log" % n), errors="replace").read():
        return say("job %d has already ended" % n)
    try:
        os.killpg(int(open(dict(pids)[n]).read().split()[0]), signal.SIGTERM)
    except OSError:
        return say("job %d is not running any more" % n)
    with open(os.path.join(d, "%d.log" % n), "a") as f:          # so that 'argos wait' does not wait for it
        f.write("stopped by a person\nARGOS_BG_END 143\n")
    say("job %d is stopping, and its simulations with it" % n)


def c_wait(cfg, a):
    d = os.path.join(cfg.work, "bg")
    n = a.n or max([int(os.path.basename(f)[:-4]) for f in glob.glob(os.path.join(d, "*.log"))] or [0])
    log = os.path.join(d, "%d.log" % n)
    if not os.path.exists(log):
        raise Stop("no background job %d" % n)
    end = time.time() + 60 * a.minutes
    while True:
        text = open(log, errors="replace").read()
        m = re.search(r"^ARGOS_BG_END (\d+)$", text, re.M)
        if m or time.time() > end:
            break
        try:
            os.kill(int(open(os.path.join(d, "%d.pid" % n)).read().split()[0]), 0)
        except (OSError, ValueError):
            time.sleep(1)
            text = open(log, errors="replace").read()
            if "ARGOS_BG_END" not in text:
                raise Stop("job %d died without a word, see %s" % (n, log))
            continue
        time.sleep(min(5, max(0.2, end - time.time())))
    lines = [l for l in text.splitlines() if not l.startswith("ARGOS_BG_END")]
    say(*lines[-40:])
    if not m:
        say("job %d is still running" % n)
        sys.exit(3)
    sys.exit(int(m.group(1)))


# ---------------------------------------------------------------- arguments

def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] in ("help", "-h", "--help"):
        say(HELP)
        return
    if argv and argv[0] == "start":
        from .start import start
        return start(argv[1:])
    if argv and argv[0] == "plugin":
        from .setup import plugin
        return plugin(argv[1] if len(argv) > 1 else "argos-copilot")
    if argv and argv[0] == "setup":
        from .setup import setup
        q = argparse.ArgumentParser(prog="argos setup")
        q.add_argument("--for", dest="tool", default="")
        q.add_argument("--force", action="store_true")
        q.add_argument("--guide", action="store_true")
        a = q.parse_args(argv[1:])
        return setup(a.tool, a.force, guide=a.guide)
    p = argparse.ArgumentParser(prog="argos", add_help=False)
    p.add_argument("-c", "--config")
    p.add_argument("-q", "--quiet", action="store_true")
    p.add_argument("--version", action="version", version=__version__)
    s = p.add_subparsers(dest="cmd")

    def cmd(name, f, *args):
        q = s.add_parser(name)
        q.set_defaults(f=f)
        for x in args:
            q.add_argument(*x[0], **x[1])
    A = lambda *n, **k: (n, k)
    what, rest = A("what", nargs="?"), A("args", nargs="*")
    why, by, req = A("--why"), A("--by"), A("--req")
    n = A("--count", type=int, default=0)
    cmd("next", c_next, A("--count", type=int, default=5), A("--role"))
    cmd("auto", c_auto, A("--plan", action="store_true"))
    cmd("status", c_status)
    cmd("spec", c_spec, what, rest, A("--as", dest="as_"), A("--questions", action="store_true"),
        A("--json", action="store_true"), A("--require-clean", action="store_true"))
    cmd("req", c_req, what, rest, why, by, n)
    cmd("events", c_events, what, rest)
    cmd("question", c_question, what, rest, A("--clause"), A("--text"), by, req, A("--all", action="store_true"))
    cmd("run", c_run, A("test"), A("--seed", type=int, default=1), A("--count", type=int, default=1), A("--fault"), A("--args", dest="args_"),
        A("--aim"))
    cmd("regress", c_regress, A("--scale", type=float, default=1.0), A("--test", action="append"))
    cmd("retry", c_regress)
    cmd("triage", c_triage)
    cmd("cross", c_cross, what, rest, n)
    cmd("train", c_train, A("--sample", type=int))
    cmd("weak", c_weak, what, A("--count", type=int, default=8))
    cmd("explain", c_explain, A("keys", nargs="+"))
    cmd("ask", c_ask, A("key", nargs="?"), A("--again", action="store_true"))
    cmd("answer", c_answer, A("id"), A("choice"), req, why)
    cmd("recheck", c_recheck, A("keys", nargs="*"), A("--sample", type=int))
    cmd("settle", c_settle, A("key"), A("how"), why, by)
    cmd("sabotage", c_sabotage, what, rest, n)
    cmd("exam", c_exam, A("-n", type=int, default=100))
    cmd("challenge", c_challenge, A("files", nargs="+"))
    cmd("hunt", c_hunt, what, rest, n, why)
    cmd("claim", c_claim, A("--req", required=True), A("--test", required=True), A("--seed", type=int, required=True),
        A("--title", required=True), A("--unit"), A("--angle"), by, A("--args", dest="args_"), A("--aim"))
    cmd("bug", c_bug, A("id", nargs="?"), A("--full", action="store_true"), A("--ticket", action="store_true"))
    cmd("why", c_why, A("ids", nargs="+"))
    cmd("verdict", c_verdict, A("id"), A("verdict"), why, by)
    cmd("fix", c_fix, A("id"), A("file"))
    cmd("fixed", c_fixed, A("id"), by)
    cmd("approve", c_approve, A("gate", nargs="?"), A("items", nargs="*"), by)
    cmd("reject", c_approve, A("gate"), A("items", nargs="+"), why, by)
    cmd("guard", c_guard, A("--agent", nargs="?", const="lead", choices=("lead", "guide")))
    cmd("card", c_card, A("item", nargs="?"))
    cmd("heard", c_heard, A("mark"))
    cmd("decide", c_decide, A("item", nargs="?"))
    cmd("coverage", c_coverage, A("what", choices=("stamp", "import", "show")), A("path", nargs="?"), A("--stamp"))
    cmd("report", c_report, A("--require-ready", action="store_true", help="exit 1 after writing the report unless ready for signature"))
    cmd("doctor", c_doctor)
    cmd("config", c_config, rest)
    cmd("sources", c_sources, what)
    cmd("bg", c_bg, A("args", nargs=argparse.REMAINDER))
    cmd("stop", c_stop, A("n", nargs="?", type=int))
    cmd("wait", c_wait, A("n", nargs="?", type=int), A("--minutes", type=float, default=8))
    a = p.parse_args(argv)
    if not getattr(a, "f", None):
        from .here import show
        return show(a.config)
    a.f(Config(a.config), a)
