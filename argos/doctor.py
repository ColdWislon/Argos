"""Checks the installation. The most important question is not whether a test passes, but whether a failure is seen."""
import os
import re
import shutil
import sys
import time

from . import tools
from .cfg import Stop, say
from .farm import Farm
from .sim import FIRST_ERROR, Sim, verdict


def doctor(cfg):
    ok = [True]

    def line(good, what, more=""):
        say("  %-4s %s" % ("ok" if good else "FAIL", what))
        if not good:
            ok[0] = False
        if more:
            say(*["         " + l for l in more.splitlines()])

    def step(what, f):
        try:
            more = f()
            line(True, what, more or "")
            return True
        except SystemExit as x:
            line(False, what, str(x))
        except Exception as x:
            line(False, what, "%s: %s" % (type(x).__name__, x))
        return False

    say("Python %s, configuration %s" % (sys.version.split()[0], cfg.path))
    line(sys.version_info >= (3, 6), "Python 3.6 or later")
    step("work directory %s can be written" % cfg.work, lambda: _touch(cfg.work))
    sim = Sim(cfg, True)
    files = []
    step("RTL and file list", lambda: files.extend(cfg.rtl_files()) or "%d RTL file(s), %d file(s) to compile" % (
        len(files), len([1 for k, _ in cfg.file_list() if k == "file"])))
    ports = []
    if not step("top %s, clock %s" % (cfg.top, cfg.clock), lambda: ports.extend(sim.top_ports()) or _clock(cfg, ports)):
        return False

    # the farm: a job runs, its return code comes back, a killed job is not taken for a result
    d = os.path.join(cfg.work, "doctor")
    shutil.rmtree(d, ignore_errors=True)
    farm = Farm(cfg, True)
    farm.retries = 0

    def jobs():
        got = farm.run([(os.path.join(d, "a"), "exit 0"), (os.path.join(d, "b"), "exit 7"),
                        (os.path.join(d, "c"), "sleep 60")], "doctor", 8, 1)
        if got[0] != 0 or got[1] != 7:
            raise Stop("return codes are %s, expected 0 and 7" % got[:2])
        if got[2] not in (124, 137):
            raise Stop("a job that exceeds its time limit returns %s instead of being stopped" % got[2])
        return "%s: return codes come back, a job that hangs is stopped" % ("LSF" if farm.mode == "lsf" else "local")
    if not step("farm (%s)" % farm.mode, jobs):
        return False

    # the simulator
    if not step("simulator", lambda: tools.check(cfg)):
        return False
    if not step("build", lambda: sim.build_or_stop("plain") and None):
        return False
    test = sorted(cfg.tests())[0]
    runs = [(os.path.join(d, "r%d" % i), test, s, "") for i, s in enumerate((1, 1, 2))]
    a, b, c = sim.run("plain", runs, "doctor")
    line(a.status != "none", "%s seed 1 gives a verdict: %s" % (test, a.status), a.why or a.msg or "")
    if a.status == "none":
        return False
    if sim.bench_top:
        line(bool(a.instances), "DUT instantiated under " + sim.bench_top, ", ".join(a.instances))
    line(a.pins is not None, "the pins of %s are observed" % cfg.top,
         "" if a.pins else "no ARGOS_PINS line in the log: was argos_pins.sv compiled?")
    line(a.pins == b.pins and a.checks == b.checks, "the same seed gives the same simulation",
         "" if a.pins == b.pins else "a failure could not be replayed: look for real time, addresses or $random without seed")
    line(a.pins != c.pins, "another seed gives another simulation", "" if a.pins != c.pins else "is the seed passed to the simulator?")

    # a design broken on purpose must fail, and the run must stop there with the same verdict
    caught = []

    def broken():
        from .campaign import Campaign
        camp = Campaign(cfg, True)
        faults, skipped = camp.pool()
        loud = [f for f in faults if f.kind in ("missed-update", "never", "always")][:12]
        loud, _ = camp.build(loud, "doctor_")
        got = sim.run("doctor_live", [(os.path.join(d, "f%d" % f.num), test, 1, "+ARGOS_FAULT=%d" % f.num) for f in loud], "doctor")
        moved = [g for g in got if g.pins != a.pins or g.status != a.status]
        caught.extend((f.num, g) for f, g in zip(loud, got) if g.fault_verdict(reference_passed=bool(a.pins)) == "detected")
        if not moved:
            raise Stop("%d faults were switched on and nothing changed: is the copy with faults really the one simulated?\n"
                       "Look at %s/build/doctor_live/files.f" % (len(got), cfg.work))
        if not caught:
            raise Stop("no injected fault triggered an identifiable check or assertion. Inspect the doctor logs in %s" % d)
        return "%d of %d gross faults make %s fail, for example %s\n%d faults possible in this RTL, %d construct(s) not read" % (
            len(caught), len(got), test, caught[0][1].id, len(faults), len(skipped))

    def early():
        t0 = time.time()
        full = sim.run("doctor_live", [(os.path.join(d, "f%d" % n), test, 1, "+ARGOS_FAULT=%d" % n) for n, _ in caught], "doctor")
        t1 = time.time()
        got = sim.run("doctor_live", [(os.path.join(d, "e%d" % n), test, 1, "+ARGOS_FAULT=%d %s" % (n, FIRST_ERROR))
                                      for n, _ in caught], "doctor")
        t2 = time.time()
        if len(full) != len(caught) or len(got) != len(caught):
            raise Stop("incomplete replay of the detected faults")
        for (n, original), x, y in zip(caught, full, got):
            if any(r.fault_verdict(reference_passed=bool(a.pins)) != "detected" or (r.id, r.msg) != (original.id, original.msg) for r in (x, y)):
                raise Stop("fault %d: expected %s, got %s to the end and %s when stopped at the first error.\nCompare %s and %s" % (
                    n, original.id, x.id or x.status, y.id or y.status, x.dir, y.dir))
        late = [y for x, y in zip(full, got) if errors(x) > 1 and errors(y) > 1]
        if late:
            return ("%d of %d runs went on after their first error: the results are right, but the campaigns take longer.\n"
                    "Is argos::tick() called? Does the test bench fix its own max_quit_count? See %s/run.log" % (
                        len(late), len(got), late[0].dir))
        return "%d runs: %.0f s to the end, %.0f s stopped" % (len(got), t1 - t0, t2 - t1)

    if a.status == "pass" and step("a design broken on purpose makes the test fail", broken) and caught:
        step("a run with a fault can stop at its first error, with the same verdict", early)

    # and the log of a dead simulation is not a pass
    e = os.path.join(d, "empty")
    os.makedirs(e, exist_ok=True)
    open(os.path.join(e, "run.log"), "w").write("Simulation started\n")
    line(verdict(e, 0).status == "none", "a log without a summary is not taken for a pass")
    if ok[0]:
        with open(os.path.join(cfg.work, "doctor.ok"), "w") as f:
            f.write("ok\n")
        say("Everything works. Next: argos next")
    return ok[0]


def errors(run):
    """The number of errors in the log of a run."""
    try:
        return len(re.findall(r"^UVM_ERROR(?! *:) ", open(os.path.join(run.dir, "run.log"), errors="replace").read(), re.M))
    except OSError:
        return 0


def _touch(d):
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, ".touch")
    open(p, "w").close()
    os.remove(p)


def _clock(cfg, ports):
    if cfg.clock not in [p["name"] for p in ports]:
        raise Stop("the top has no port %s. Its ports: %s" % (cfg.clock, ", ".join(p["name"] for p in ports)))
    return "%d ports, %d outputs observed" % (len(ports), len([p for p in ports if p["dir"] == "output"]))
