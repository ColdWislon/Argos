"""What to do next. A script decides, so that nothing is forgotten and nobody works on what is already settled."""
import os

from .approve import GATES, TITLE, Approvals
from .campaign import ABSORBED, DETECTED, UNEXERCISED, VISIBLE, caught_requirement
from .cfg import Stop
from .hunt import Hunt
from .ledger import Ledger
from .req import Requirements, implemented
from .state import State
from .timing import Crossings, count


class Task(object):
    def __init__(self, who, title, todo):
        self.who, self.title, self.todo = who, title, todo


def nb(n, one, many=None):
    return "%d %s" % (n, one if n == 1 else many or one + "s")


def some(ids, most=8):
    return ", ".join(ids[:most]) + (" and %d more" % (len(ids) - most) if len(ids) > most else "")


def sealed_count(cfg):
    d = os.path.join(cfg.ledger, "sealed")
    return len([f for f in os.listdir(d) if f.endswith(".json")]) if os.path.isdir(d) else 0


def tasks(cfg, limit=8, st=None):
    out = []

    def add(who, title, *todo):
        out.append(Task(who, title, list(todo)))
    led, rq = Ledger(cfg), Requirements(cfg)
    bench = cfg.bench()
    if bench and not os.path.exists(os.path.join(cfg.work, "doctor.ok")):
        add("script", "Check the installation", "argos doctor")
    qs = [q for q in led.load("questions") if q["status"] == "open"]
    if qs:
        add("person", "Answer %s on the specification" % nb(len(qs), "question"), "argos decide questions")
    if bench and st is None:
        try:
            st = State(cfg)
        except Stop as x:
            add("stimulus", "The environment cannot be built yet", str(x))
    missing = st.count()["none"] if st else 0
    from .spec_audit import audit, conflicts
    findings = audit(rq)["findings"]
    if missing:
        add("script", "Retry %s without a verdict" % nb(missing, "simulation"), "argos retry")
    # ---- the specification
    if not rq.spec.docs:
        add("script", "Import the specification", "argos spec import")
        return out[:limit]
    changed = rq.spec.outdated()
    if changed:
        add("script", "Check the specification sources and import them again: " + ", ".join(changed), "argos spec import")
        return out[:limit]
    new = [f for f in findings if not f["question"]]
    if new:
        add("spec-reviewer", "Check %s against the cited clauses" % nb(len(new), "specification finding"),
            "argos spec audit", "Compare context, diagrams and tables. Record the findings with argos spec audit --questions.")
    gaps, total, _ = rq.gaps()
    if gaps:
        add("reader", "Read the specification: %d of %d pieces of text are left" % (len(gaps), total),
            "Read clause %s first." % gaps[0][1]["clause"], "argos req gaps")
    stale = rq.stale()
    if stale:
        add("reader", "%s from a clause that changed: %s" % (nb(len(stale), "requirement"), some([r["id"] for r in stale])),
            "argos spec diff")
    quiz = rq.quiz() if not gaps else []
    if quiz:
        add("second-reader", "Answer %s independently from the specification" % nb(len(quiz), "example"),
            "Use another model than the first reader.", "argos req quiz")
    for f in findings:
        if f["fix"]:
            add("reader", "Apply the decision on %s to the conflicting requirements" % f["question"],
                "argos spec audit", "Correct the bounds, examples or scope using argos req add with the original IDs.")
            break
    if not rq.all:
        return out[:limit]
    # ---- what a person must accept, and what a person refused
    ap = Approvals(cfg)
    for g in GATES:
        n = len(ap.waiting(g))
        if n:
            add("person", "Decide on " + nb(n, *TITLE[g]), "argos decide " + g)
    for g, who in (("requirements", "reader"), ("impossible", "oracle")):
        for k, why in ap.rejected(g)[:4]:
            add(who, "%s was refused by a person: %s" % (k, why), "Correct it. It then goes back to the person.",
                "argos req show " + k if g == "requirements" else "argos events list")
    unsure = set(k for k, _, _ in ap.waiting("requirements")) | set(k for k, _ in ap.rejected("requirements"))
    blocked = conflicts(findings, rq.all)
    unsure.update(blocked)
    cr = Crossings(cfg)
    if not cr.events:
        add("oracle", "Declare the events and states to cross in time", "argos events help")
    if not bench:
        if any(r["id"] not in unsure for r in rq.all):
            lists = cfg.words("project", "files")
            missing_lists = [f for f in lists if not os.path.exists(cfg.dir(f))]
            location = "Create %s using $ARGOS_ROOT paths. " % ", ".join(missing_lists)
            if len(missing_lists) < len(lists):
                location += "Preserve the existing file lists and compile order."
            else:
                location += "List $ARGOS_HOME/sv/argos_pkg.sv first, then the RTL and the bench."
            add("stimulus", "Write the test bench: there is none yet",
                "Instantiate %s as dut under the simulation top in the verification project. Keep the RTL checkout unchanged." % cfg.top,
                location,
                "An example that compiles: argos/example (demo/tb in the kit). Then: argos doctor")
        return out[:limit]                                       # checks need a bench to live in
    code = implemented(cfg)
    todo = [r for r in rq.all if r["id"] not in code and r["id"] not in unsure]      # no check before the approval
    if todo:
        add("oracle", "Write the checks of %s: %s" % (nb(len(todo), "requirement"), some([r["id"] for r in todo])),
            "argos req show " + todo[0]["id"])
    again = [r for r in rq.all if r.get("recheck") and r["id"] in code and r["id"] not in unsure]
    for r in again[:6]:
        add("oracle", "%s changed: does its check still fit?  Now: %s" % (r["id"], r["says"]), "Before: " + r["recheck"]["was"],
            "argos req show " + r["id"], 'Correct the check, then: argos req checked %s --why "..."' % r["id"])
    ghosts = sorted(set(code) & set(d["id"] for d in led.load("dropped")))
    if ghosts:
        add("oracle", "The test bench still checks requirements that were dropped: %s" % some(ghosts),
            "Remove these checks, or a correct design will fail.")
    # ---- simulations
    if st is None:
        return out[:limit]
    if not st.runs:
        add("script", "No result yet on this version", "argos regress")
        return out[:limit]
    from .monitor import summary
    profile = summary(cfg, st.runs)
    if profile and profile["missing"]:
        add("stimulus", "Exercise missing monitor scenarios: " + ", ".join(profile["missing"]),
            "Exercise the missing scenarios and rerun the regression.")
    new = [(s, v) for s, v in st.signatures().items() if not v[2]]
    for s, (msg, runs, _) in new[:4]:
        add("hunter", "Explain the failure %s, seen in %s: %s" % (s, nb(len(runs), "run"), (msg or "")[:90]),
            "A bug of the design to claim, or a mistake of the environment to correct?", st.replay(runs[0]))
    for b in led.load("bugs"):
        if b["status"] == "claimed":
            add("skeptic", "%s is claimed: %s" % (b["id"], b["title"]), "Try to refute it, in a new session.", "argos bug " + b["id"])
        elif b["status"] == "confirmed" and not b.get("masked"):
            add("hunter", "%s hides what is behind it" % b["id"], "Write a temporary fix, so that the hunt goes on: argos fix %s fix.json" % b["id"])
    # ---- hunts and blind spots, side by side
    measured = led.load("faults")
    faults = [f for f in measured if not f.get("settled") and st.current_fault(f)]
    hunts = [h for h in Hunt(cfg).ranked() if h[0] == 0]
    if hunts:
        n, _, u, angle, _ = hunts[0]
        add("hunter", "Attack the RTL: %s never tried, starting with %s from the angle '%s'" % (nb(len(hunts), "attack"), u["id"], angle), "argos hunt next")
    for h, i, y in Hunt(cfg).undecided()[:4]:
        if y.get("req") in blocked:
            continue
        add("oracle" if y.get("req") else "hunter", "A suspicion was left open%s: %s" % (
            " on " + y["req"] if y.get("req") else "", y["says"][:110]),
            "Write the check that would decide, from the clause, and run the regression." if y.get("req") else
            "Decide it with a run, a claim or a question.",
            'Then: argos hunt close %s %d --why "..."' % (h["id"], i))
    if not new and not missing and (st.trained != "yes" or any(not st.current_fault(f) and not f.get("sealed") for f in measured)):
        add("script", "Measure again how well mistakes are noticed: the figures come from an earlier version", "argos train")
    sealed = [f for f in measured if f.get("sealed")]
    if not new and not missing and (sealed_count(cfg) > len(sealed) or any(not st.current_fault(f) for f in sealed)):
        add("script", "Measure deliberate violations on this version", "argos sabotage run")
    vis = [f for f in faults if f["status"] == VISIBLE]
    if vis:
        add("oracle", "No check complains about %s that %s the pins" % (nb(len(vis), "injected mistake"), "changes" if len(vis) == 1 else "change"), "argos ask")
    dead = [f for f in faults if f["status"] == UNEXERCISED]
    if dead:
        add("stimulus", "Create the situation that exercises %s" % nb(len(dead), "injected mistake"), "argos weak unexercised")
    lost = [f for f in faults if f["status"] == ABSORBED]
    if lost:
        add("stimulus", "Make %s reach the pins" % nb(len(lost), "injected mistake"), "argos weak absorbed")
    table = cr.table(st.ev) if cr.events else {}
    c = count(table)
    if c["wrong"]:
        add("oracle", "Correct a wrong reason: %s declared impossible and seen all the same" % nb(c["wrong"], "crossing"), "argos cross list wrong")
    if c["missing"] + c["thin"]:
        add("script", "Look for the %d crossings in time that are missing, of %d" % (c["missing"] + c["thin"], c["possible"]), "argos cross go",
            "Prioritize these missing or rare targets: " + ", ".join(cr.priorities(table, st.ev)[:6]),
            "Add legal operations or starting states for gaps left by the automatic search.")
    from .coverage import current
    cov = current(cfg, st.stamp)
    gaps = [r for r in cov["rows"] if r["below"]]
    if cov["missing"]:
        add("person", "Import current coverage for " + ", ".join(cov["missing"]), "argos coverage stamp")
    if gaps:
        add("stimulus", "Target %s below the coverage goal" % nb(len(gaps), "measurement"),
            "argos coverage show", "Start with the least covered scopes. Add a directed scenario, then rerun the regression.",
            "Request a fresh coverage export after changing the bench.")
    broken = set(caught_requirement(f) for f in measured if f["status"] == DETECTED and st.current_fault(f))
    untested = [r for r in rq.all if r["id"] in code and r["id"] not in broken and r["id"] not in blocked]
    if untested:
        add("saboteur", "Break %s on purpose, nobody has seen a violation yet: %s" % (nb(len(untested), "requirement"), some([r["id"] for r in untested])),
            "argos sabotage list")
    # ---- the exam
    if not out and all(f["resolved"] for f in findings) and not any(ap.open(g) for g in GATES):
        ex = led.completed_exams()
        if not ex or ex[-1].get("stamp") != st.stamp:
            out.insert(0, Task("script", "Nothing left to close: time for a blind exam", ["argos exam"]))
        else:
            out.append(Task("person", "Ready for review", ["argos report"]))
    return out[:limit]
