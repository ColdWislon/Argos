"""Where a project stands on the way from a repository to a signature, and the one thing to do now. It is what 'argos' says alone."""
import os

from .cfg import Config, Stop, say

NOTHING = """Argos verifies a digital block with agents, and there is no project in this folder.

Start one from the repository of the block, Git or SVN:

  python3 -m argos start https://server/ip/uart.git
  python3 -m argos start svn://server/ip/uart/trunk

  one address or several     design, specification and test bench may live apart
  #<branch, tag, revision>   after an address, for one version
  --block <folder>           when the repository holds several blocks
  a Git working copy         its committed version becomes a submodule of the new project
  another local folder       is used where it is

It makes the folder uart-argos, finds what it can, and says what to do next.
All the commands: python3 -m argos help"""

LEAD = "In the chat, agent lead: "
GUIDE = "In the chat, agent guide: "


def steps(cfg):
    """[(name, done, what is true now, [what to do])], in the order of the work. done is None for what cannot be done yet."""
    from .approve import GATES, Approvals
    from .req import Requirements
    from .result import Result
    from .sources import listed, revision
    out = []
    got = listed(cfg)
    versions = [(s.name, revision(s, cfg.root)) for s in got]
    missing = any(v.startswith("not initialized") for _, v in versions)
    out.append(("Bring the project", not missing, ", ".join("%s %s" % row for row in versions) or "it is in this folder",
                ["python3 -m argos sources init"] if missing else []))

    left = [l for l in open(cfg.path, encoding="utf-8") if "CHECK" in l and not l.lstrip().startswith("#")]
    tried = os.path.exists(os.path.join(cfg.work, "doctor.ok"))
    try:
        bench = bool(cfg.bench())
    except Stop:                                                 # a list that cannot be read: the doctor says why
        bench = True
    if not bench and not tried:
        out.append(("Check the configuration", None, "later: there is no test bench yet, the agents write it", []))
    else:
        out.append(("Check the configuration", tried, "it works" if tried else "%d line%s to check in argos.cfg" % (len(left), "" if len(left) == 1 else "s") if left else
                    "not tried yet", [] if tried else [GUIDE + '"Check the configuration with me"', "or in a terminal:"] + (["python3 -m argos config        shows them, and how to correct one"] if left else []) +
                    ["python3 -m argos doctor        tries everything, the simulator too"]))

    rq = Requirements(cfg)
    if not rq.spec.docs:
        out.append(("Read the specification", False, "not imported yet", ["python3 -m argos spec import"]))
    else:
        gaps, total, _ = rq.gaps()
        ap = Approvals(cfg)
        wait = len(ap.waiting("requirements"))
        text = "%d requirement%s" % (len(rq.all), "" if len(rq.all) == 1 else "s")
        if gaps or not rq.all:
            out.append(("Read the specification", False, "%s so far, %d of %d sentences left" % (text, len(gaps), total), [LEAD + '"Verify this block"']))
        else:
            out.append(("Read the specification", not wait, text + (", %d wait for you" % wait if wait else ", all accepted"),
                        [GUIDE + '"What waits for me?"        or: python3 -m argos decide'] if wait else []))
    try:
        r = Result(cfg)
        mine = [t for t in r.tasks if t.who == "person"]
        rest = [t for t in r.tasks if t.who != "person"]
    except Stop as x:
        why = " ".join(str(x).replace("argos: ", "").split())
        out.append(("Let the agents work", False, "the test bench cannot be built yet: " + (why if len(why) < 140 else why[:137] + "..."), [LEAD + '"Go on"']))
        out.append(("Decide and sign", False, "", []))
        return out
    ran = sum(r.runs.values())
    out.append(("Let the agents work", bool(ran) and not rest, "%d task%s left for them" % (len(rest), "" if len(rest) == 1 else "s") if rest else "they have finished" if ran else "",
                [LEAD + '"Go on"'] if rest else []))
    n = sum(len(r.ap.waiting(g)) for g in GATES) + len(r.questions)
    out.append(("Decide and sign", r.ready and not mine, r.title if ran else "", [GUIDE + '"Can I sign?"        or: python3 -m argos report'] +
                ([GUIDE + '"What waits for me?"        %d decision%s' % (n, "" if n == 1 else "s")] if n else [])))
    return out


def text(cfg):
    got = steps(cfg)
    now = next((i for i, s in enumerate(got) if s[1] is False), len(got) - 1)
    out = ["%s, from the repository to the signature" % cfg.name, ""]
    for i, (name, done, what, _) in enumerate(got):
        mark = "done" if done else "NOW" if i == now else ""
        out.append("  %-5s %d. %-25s%s" % (mark, i + 1, name, what))
    todo = got[now][3]
    if now == 2 and got[4][2]:                                   # the agents may be ahead of the decisions
        todo = todo + [x for x in got[3][3] if x not in todo]
    return out + ["", "To do now"] + ["  " + t for t in todo or ["nothing: read the report, python3 -m argos report"]]


def show(path=None):
    try:
        cfg = Config(path)
    except Stop:
        return say(NOTHING)
    say(*text(cfg))
    say("", "All the commands: python3 -m argos help")
