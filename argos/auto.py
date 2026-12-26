"""A bounded turn for lead. Python runs known scripts, Copilot delegates, people decide."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile

from .cfg import Stop
from .guard import guard
from .plan import Task, tasks
from .wall import consume_guard

SPECIALISTS = ("reader", "spec-reviewer", "second-reader", "oracle", "stimulus", "hunter", "skeptic", "saboteur")
# Never pass text from a task, specification, simulator or model to a shell.
SCRIPTS = {"argos " + cmd: cmd.split() for cmd in
           ("spec import", "doctor", "retry", "regress", "train", "sabotage run", "cross go", "exam")}
MAX_STEPS = 4


def assignment(task):
    return {"role": task.who, "title": task.title, "instructions": task.todo}


def queue(cfg):
    """Keep human decisions visible without blocking independent work."""
    plan = tasks(cfg, 99)
    people = [t.title for t in plan if t.who == "person"]
    work = [t for t in plan if t.who != "person"]
    # Reading the specification does not depend on the simulator being installed.
    def priority(t):
        if t.who == "script" and t.todo == ["argos spec import"]:
            return 0
        if t.who in ("reader", "spec-reviewer", "second-reader"):
            return 1
        return 2
    return sorted(work, key=priority), people


def execute(cfg, folder, name):
    """Isolate CLI exits and simulator output. Preserve a log for diagnosis."""
    env = dict(os.environ, PYTHONUNBUFFERED="1")
    env["PYTHONPATH"] = os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + os.pathsep + env.get("PYTHONPATH", "")
    with tempfile.NamedTemporaryFile(dir=folder, prefix=name.replace(" ", "-") + "-", suffix=".log", delete=False) as log:
        proc = subprocess.run([sys.executable, "-m", "argos", "-q", "-c", cfg.path] + SCRIPTS[name],
                              cwd=cfg.root, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
    return {"command": name, "exit": proc.returncode, "log": log.name}


def finish(cfg, result, status, reason):
    from .report import write
    result.update(status=status, reason=reason)
    try:
        path, report = write(cfg)
        result.update(report=path, verdict=report.verdict, title=report.title)
    except (Stop, OSError, ValueError) as error:
        result.update(status="blocked", report_error=str(error))
    return result


def delegate(folder, task, result):
    """Count identical handoffs across calls, even if the chat was interrupted."""
    job = assignment(task)
    key = hashlib.sha256(json.dumps(job, sort_keys=True).encode()).hexdigest()
    path = os.path.join(folder, "handoff.json")
    previous = {}
    if os.path.isfile(path):
        with open(path) as f:
            previous = json.load(f)
    count = previous.get("count", 0) + 1 if previous.get("key") == key else 1
    if count > 2:
        os.remove(path)
        return False
    with open(path + ".tmp", "w") as f:
        json.dump({"key": key, "count": count}, f)
    os.replace(path + ".tmp", path)
    result.update(status="delegate", assignment=job, attempt=count)
    return True


def turn(cfg, folder, result, config):
    ran = set()
    while True:
        with open(cfg.path, encoding="utf-8") as f:
            if f.read() != config:
                raise Stop("configuration changed during verification. Review it before resuming")
        bad = guard(cfg)
        if bad:
            result.update(status="blocked", reason="Project guard refused", problems=bad)
            return result
        work, people = queue(cfg)
        result["people"] = people
        if not work:
            return finish(cfg, result, "waiting" if people else "review", "No automatic work remains")
        task = work[0]
        if task.who == "script":
            name = task.todo[0] if task.todo else ""
            if name not in SCRIPTS or name == "argos exam" and people:
                result.update(status="blocked", reason="Script unavailable or waiting for human decisions")
                return result
            if name == "argos cross go" and name in ran:
                task = Task("stimulus", "After the automatic search: " + task.title,
                            ["argos cross list missing", "argos cross list thin"] + task.todo[1:])
            elif name in ran:
                return finish(cfg, result, "stalled", name + " is still required after one attempt")
            elif len(ran) >= MAX_STEPS:
                result.update(status="continue", next=name)
                return result
            else:
                ran.add(name)
                step = execute(cfg, folder, name)
                result["steps"].append(step)
                if step["exit"] == 0:
                    continue
                # A nonzero regression can mean a real finding. Let the updated
                # plan route it to a hunter or retry lost simulations once.
                if step["exit"] == 1 and name in ("argos regress", "argos retry", "argos cross go"):
                    from .state import State
                    state = State(cfg)
                    if state.signatures() or state.count()["none"]:
                        continue
                return finish(cfg, result, "blocked", name + " failed. Check its log")
        if task.who not in SPECIALISTS:
            result.update(status="blocked", reason="Unknown specialist")
            return result
        if delegate(folder, task, result):
            return result
        return finish(cfg, result, "stalled", "Same assignment twice without progress: " + task.title)


def advance(cfg, preview=False):
    """Rebuild the queue from current evidence. Never resume a saved command."""
    result = {"steps": [], "people": []}
    try:
        if not preview and not consume_guard(cfg, "lead", "auto"):
            raise Stop("ask lead to run python3 -m argos auto as a standalone command with hooks enabled")
        with open(cfg.path, encoding="utf-8") as f:
            config = f.read()
        checks = [i for i, line in enumerate(config.splitlines(), 1) if "CHECK" in line and not line.lstrip().startswith("#")]
        if checks:
            result.update(status="waiting", people=["Review CHECK lines in argos.cfg with guide"], lines=checks)
            return result
        if preview:
            work, people = queue(cfg)
            result.update(status="preview", people=people, tasks=[assignment(t) for t in work])
            return result
        folder = os.path.join(cfg.work, "auto")
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "lock"), "a") as lock:
            if os.name == "posix":
                import fcntl
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    raise Stop("another automatic verification is running in this workspace")
            return turn(cfg, folder, result, config)
    except (Stop, OSError, ValueError) as error:
        result.update(status="blocked", reason=str(error))
        return result
