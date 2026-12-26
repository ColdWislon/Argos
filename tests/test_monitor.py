"""Run a project's own streaming handshake checker through the local farm."""
import json
from pathlib import Path

import test_argos as base
from argos import monitor
from argos.campaign import Campaign
from argos.cfg import Stop
from argos.result import Result
from argos.sim import Run
from argos.state import State
from argos.wall import Wall

# This standalone example has no imports from the verification engine.
CHECKER = r'''
import json
import sys
from pathlib import Path

samples = [(True, False, 7), (True, True, 8 if sys.argv[1] == "bad" else 7)]
events = {"accepted": 0, "stall": 0}
held = failure = None
for cycle, (valid, ready, data) in enumerate(samples):
    if held is not None and (not valid or held != data):
        failure = {"id": "UNSTABLE", "msg": "Payload changed (cycle %d)" % cycle}
    if valid:
        events["accepted" if ready else "stall"] += 1
    held = data if valid and not ready else None
Path("run.log").write_text("UVM_ERROR : 0\nUVM_FATAL : 0\n")
Path("evidence.txt").write_text("C REQ-001|VALID|2|0\nN 2\nEND\n")
if sys.argv[1] != "lost":
    Path("monitor.json").write_text(json.dumps(dict(complete=True, failure=failure, events=events, peaks={"depth": 1})))
'''


class Monitor(base.Tmp):
    def config(self):
        cfg = self.cfg("[monitor]\nname=Stream handshake\nsources=tb/check.py\nrequire=accepted stall\n")
        cfg.p.set("sim", "run", 'python3 "$ARGOS_ROOT/tb/check.py" {test}')
        Path(self.d, "tb/check.py").write_text(CHECKER)
        return cfg

    def test_project_checker_end_to_end(self):
        cfg = self.config()
        st = State(cfg)
        cases = ["normal", "bad", "lost"]
        runs = st.sim.run("plain", [(str(Path(self.d, name)), name, 1, "") for name in cases])
        self.assertEqual([r.status for r in runs], ["pass", "fail", "none"])
        self.assertEqual(runs[1].fault_verdict(), "detected")
        self.assertEqual(runs[1].id, "UNSTABLE")
        self.assertIn("cycle 1", runs[1].msg)
        self.assertEqual(runs[2].fault_verdict(), "noresult")
        for test, run in zip(cases, runs):
            st.add(test, 1, run)
        st.save()
        result = Result(cfg).as_dict()["monitor"]
        self.assertEqual(result["name"], "Stream handshake")
        self.assertEqual(result["events"], {"accepted": 1, "stall": 1})
        self.assertEqual(result["peaks"], {"depth": 1})
        self.assertEqual(result["missing"], [])

    def test_evidence_tracks_checker_and_requirements(self):
        cfg = self.config()
        old = State(cfg).stamp
        source = Path(self.d, "tb/check.py")
        source.write_text(CHECKER + "\n# revised rule\n")
        revised = State(cfg).stamp
        self.assertNotEqual(old, revised)
        cfg.p.set("monitor", "require", "data_ok")
        self.assertNotEqual(revised, State(cfg).stamp)
        source.unlink()
        with self.assertRaisesRegex(Stop, "source file missing"):
            State(cfg)

    def test_aggregation_and_gate(self):
        cfg = self.config()

        def run(status, count, peak):
            return dict(status=status, monitor=dict(events={"accepted": count, "stall": 0}, peaks={"depth": peak}))
        profile = monitor.summary(cfg, {"a": run("pass", 4, 3), "b": run("pass", 2, 1), "c": run("fail", 50, 50)})
        self.assertEqual(profile["events"]["accepted"], 6)
        self.assertEqual(profile["peaks"]["depth"], 3)
        self.assertEqual(profile["missing"], ["stall"])
        with self.assertRaisesRegex(Stop, "missing monitor scenarios"):
            Campaign(cfg, True).exam(1)
        self.assertIn("monitor", [p["id"] for p in Result(cfg).proof if p["state"] != "ok"])

    def test_checker_outside_the_bench_is_still_protected(self):
        cfg = self.config()
        cfg.p.set("monitor", "sources", "reference.py")
        args = {"path": "reference.py"}
        self.assertTrue(Wall(cfg, "stimulus").judge("edit_file", args, self.d))
        self.assertFalse(Wall(cfg, "oracle").judge("edit_file", args, self.d))
        for role in ("saboteur", "spec-reviewer", "second-reader"):
            self.assertTrue(Wall(cfg, role).judge("read_file", args, self.d))

    def test_incomplete_or_corrupt_never_detects(self):
        ok = dict(complete=True, failure=None, events={"observed": 1})
        for payload in [None, {}, dict(ok, complete=False), dict(ok, error="lost trace"), dict(ok, failure={}),
                        dict(ok, events={"bad": True}), dict(ok, events={"bad": -1}), dict(ok, peaks=[]),
                        dict(ok, events={}), {"complete": True, "events": {"a": 2}}, "invalid"]:
            with self.subTest(payload=payload):
                Path(self.d, "monitor.json").write_text(json.dumps(payload) if payload != "invalid" else "{")
                r = Run(self.d)
                r.status = "pass"
                monitor.apply(r)
                self.assertEqual(r.status, "none")
                self.assertEqual(r.fault_verdict(), "noresult")

    def test_conflicting_verdict_is_inconclusive(self):
        path = Path(self.d, "monitor.json")
        path.write_text('{"complete":true,"events":{"x":1},"failure":{},"failure":null}')
        with self.assertRaisesRegex(ValueError, "duplicate monitor field"):
            monitor.read(str(path))

    def test_opt_in_and_original_failure(self):
        cfg = self.cfg()
        self.assertIsNone(State(cfg).sim.monitor)
        self.assertIsNone(monitor.summary(cfg, {}))
        r = Run(self.d)
        r.status, r.id = "fail", "original"
        monitor.apply(r)
        self.assertEqual((r.status, r.id), ("fail", "original"))
