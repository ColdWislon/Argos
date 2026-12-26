#!/usr/bin/env python3
"""Exercise the actual simulator, monitor and report in a disposable project."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent


def check(root):
    def run(*args, expected=0):
        result = subprocess.run([sys.executable, "-m", "argos"] + list(args), cwd=str(root),
                                env=dict(os.environ, PYTHONPATH=str(HERE.parent)))
        if result.returncode != expected:
            raise RuntimeError("argos %s exited %d" % (" ".join(args), result.returncode))

    run("spec", "import")
    run("spec", "audit", "--require-clean")
    run("regress")
    run("run", "i3c_sdr", "--args", "+COLLISION", expected=1)
    run("run", "i3c_sdr", "--args", "+BAD_PARITY", "--seed", "2", expected=1)
    run("report")
    d = json.loads((root / "work/report/result.json").read_text())
    assert d["counts"]["pass"] == 1 and d["counts"]["fail"] == 2 and not d["ready"]
    assert d["monitor"]["peaks"] == {"Targets on main": 2} and not d["monitor"]["missing"]
    assert d["monitor"]["events"]["DAA"] == 2
    for run_id, ident, cycle in [(1, "I3C_COLLISION", 2), (2, "I3C_PARITY", 7)]:
        result = json.loads((root / ("work/runs/i3c_sdr.%d/result.json" % run_id)).read_text())
        assert result["id"] == ident and "(cycle %d)" % cycle in result["msg"]
    print("SDR monitor verified on a nominal trace and two injected failures.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        root = Path(work) / "project"
        shutil.copytree(str(HERE / "i3c"), str(root))
        check(root)
