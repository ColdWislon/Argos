"""Run real fault campaigns in a disposable standalone project."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from argos.cfg import Config
from argos.campaign import Campaign
from argos.ledger import Ledger
from argos.sim import Sim


def check(root):
    def run(*args):
        print("argos", *args, flush=True)
        subprocess.run([sys.executable, "-m", "argos"] + list(args), cwd=str(root), check=True,
                       env=dict(os.environ, PYTHONPATH=str(HERE.parent)))

    cfg = Config(str(root / "argos.cfg"))
    ledger = Ledger(cfg)
    assert [p["name"] for p in Sim(cfg).top_ports()][-3:] == ["lanes[1]", "lanes[0]", "bus.ready"]
    run("regress")
    # No specification or approval gates on this isolated measurement fixture.
    run("exam", "-n", "5")
    assert ledger.completed_exams()[-1]["n"] == 5

    ledger.add("requirements", {"id": "REQ-001", "says": "Count enabled nonzero samples"})
    rtl = root / "counter.sv"
    source = rtl.read_text()
    old = "count <= count + 1;"
    broken = source.replace(old, "count <= count + 2;")
    challenge = root / "challenge"
    challenge.mkdir()
    (challenge / rtl.name).write_text(broken)
    run("challenge", "challenge/counter.sv")
    violation = dict(req="REQ-001", file=rtl.name, breaks="Adds two on each enabled nonzero sample",
                     edits=[dict(old=old, new="count <= count + (`ON ? 2 : 1);")])
    (root / "violation.json").write_text(json.dumps(violation))
    run("sabotage", "add", "violation.json")
    run("sabotage", "run")
    assert ledger.find("faults", "V001")["status"] == "detected"

    # The bench intentionally leaves these two outputs unchecked.
    faults, _ = Campaign(cfg).pool()
    keys = [next(f.key for f in faults if f.old == expr and f.new == changed)
            for expr, changed in (("count < 10", "count >= 10"), ("mirror + 1", "mirror"))]
    run("recheck", *keys)
    for i, (key, signal) in enumerate(zip(keys, ["bus.ready", "lanes[1]"]), 1):
        assert ledger.find("faults", key)["status"] == "visible"
        run("ask", key)
        q = ledger.find("answers", "ASK-%03d" % i)
        assert signal in q["pins"], q
        run("answer", q["id"], "silent", "--why", "This fixture only specifies the counter, no rule for " + signal)
        assert ledger.find("answers", q["id"])["outcome"] == "silent"

    rtl.write_text(broken)
    run("claim", "--req", "REQ-001", "--test", "smoke", "--seed", "1", "--title", "Double increment")
    rtl.write_text(source)
    run("fixed", "BUG-001", "--by", "fixture")
    assert ledger.find("bugs", "BUG-001")["status"] == "fixed"
    print("HDL campaigns passed")


def prepare(project, simulator, lsf):
    shutil.copytree(str(HERE / "hdl"), str(project))
    cfg = Config(str(project / "argos.cfg"))
    if simulator == "xcelium":
        cfg.p.set("sim", "build", "xrun -64bit -elaborate -timescale 1ns/1ps -access +r "
                  "-xmlibdirname {build}/xcelium.d -l {build}/build.log {files} -top bench")
        cfg.p.set("sim", "run", "xrun -64bit -R -xmlibdirname {build}/xcelium.d -svseed {seed} -l {log} {args}")
    if lsf:
        cfg.p.set("farm", "mode", "lsf")
        cfg.p.set("farm", "bsub", "-q " + lsf)
    with open(cfg.path, "w") as out:
        cfg.p.write(out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sim", choices=("verilator", "xcelium"), default="verilator")
    parser.add_argument("--lsf", metavar="QUEUE", help="submit the builds and simulations to this queue")
    parser.add_argument("--shared", help="existing work directory shared by all LSF hosts")
    args = parser.parse_args()
    if args.lsf and (not args.shared or not args.lsf.replace("_", "").replace("-", "").isalnum()):
        parser.error("--lsf requires a queue name and --shared")
    if args.lsf and not shutil.which("bsub"):
        parser.error("bsub not found on the submission host")
    if not args.lsf and not shutil.which("xrun" if args.sim == "xcelium" else "verilator"):
        parser.error("load the %s simulator before running this check" % args.sim)
    with tempfile.TemporaryDirectory(dir=args.shared) as tmp:
        project = Path(tmp).resolve() / "smoke"
        prepare(project, args.sim, args.lsf)
        check(project)
