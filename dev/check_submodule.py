#!/usr/bin/env python3
"""Build a verification repository, clone it, then simulate its pinned DUT with Verilator."""
import configparser
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "dev/hdl"


def check(work):
    dut, parent, clone = work / "counter", work / "verify", work / "clone"
    # Local-only transport for repositories created by this disposable test.
    env = dict(os.environ, GIT_ALLOW_PROTOCOL="file", PYTHONPATH="", PYTHONDONTWRITEBYTECODE="1")
    env.pop("ARGOS_CONFIG", None)

    def call(folder, *cmd):
        subprocess.run(cmd, cwd=str(folder), check=True, env=env)

    def commit(folder):
        call(folder, "git", "add", ".")
        call(folder, "git", "-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-qm", "fixture")

    dut.mkdir()
    call(dut, "git", "init", "-q")
    shutil.copyfile(str(FIXTURE / "counter.sv"), str(dut / "counter.sv"))
    commit(dut)
    call(work, sys.executable, str(ROOT / "argos_install.py"), "start", str(dut), "--to", str(parent),
         "--sim", "verilator", "--farm", "local")

    # The bench, interfaces and simulation command belong to the parent.
    tb = parent / "tb"
    tb.mkdir(exist_ok=True)
    for name in ("bus.sv", "bench.sv"):
        shutil.copyfile(str(FIXTURE / name), str(tb / name))
    (tb / "files.f").write_text("tb/bus.sv\nsources/counter/counter.sv\ntb/bench.sv\n")
    config = configparser.RawConfigParser(inline_comment_prefixes=(";",), delimiters=("=",))
    config.optionxform = str
    config.read(str(parent / "argos.cfg"))
    assert config["project"]["top"] == "counter"
    fixture = configparser.RawConfigParser()
    fixture.read(str(FIXTURE / "argos.cfg"))
    config["project"]["work"] = "work"
    config["project"]["spec"] = ""
    for key in ("sim", "tests", "observe"):
        config[key] = fixture[key]
    with (parent / "argos.cfg").open("w") as f:
        config.write(f)
    commit(parent)
    (dut / "counter.sv").write_text("This later delivery must never be compiled.\n")
    commit(dut)
    call(work, "git", "clone", "-q", str(parent), str(clone))
    call(clone, sys.executable, "-m", "argos", "sources", "init")
    call(clone, sys.executable, "-m", "argos", "run", "smoke")
    call(clone, sys.executable, "-m", "argos", "report")
    report = json.loads((clone / "work/report/result.json").read_text())
    assert report["counts"]["pass"] == 1
    assert [p.split(".")[-2:] for p in report["dut_instances"]] == [["bench", "dut"]]
    assert not subprocess.check_output(["git", "status", "--porcelain", "--", "sources/counter"], cwd=str(clone))
    print("Verified the pinned RTL under bench.dut in a fresh clone.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        check(Path(work))
