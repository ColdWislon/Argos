"""Regression tests for interrupted work, stale evidence and contradictory verdicts."""
import io
import json
import os
from unittest.mock import patch

import test_argos as base
from argos import sim, spec, wall
from argos.bugs import Bugs
from argos.cfg import Stop
from argos.cli import main
from argos.ledger import Ledger
from argos.result import Result
from argos.state import State


class Reliability(base.Tmp):
    def test_fault_requires_an_identifiable_detection(self):
        from argos.campaign import record_fault
        ref = ("t1", 1, "", "ab")
        log = os.path.join(self.d, "run.log")
        evidence = os.path.join(self.d, "evidence.txt")
        open(evidence, "w").write("C REQ-001|CHK|3|0\nN 5\nEND\n")
        for text, code in [("Killed", 137), ("", 124), ("", 1), ("Segmentation fault", 139),
                           ("xmsim: *F,INTERR: INTERNAL ERROR", 1), ("UVM_FATAL @ 0: reporter [NOCOMP] No components", 1),
                           ("UVM_FATAL @ 0: top [CONFIG] [SETUP] missing object", 1), ("UVM_ERROR : 1", 0),
                           ("ARGOS_PINS abxx", 0), ("ARGOS_PINS ab\nARGOS_PINS cd", 0), ("", 0)]:
            open(log, "w").write(text + "\n" + base.Verdicts.GOOD)
            run = sim.verdict(self.d, code)
            self.assertEqual(run.fault_verdict(), "noresult", text)
            results = {}
            record_fault(results, 1, ref, run)
            self.assertEqual(results[1]["status"], "noresult")
        for pins, status in (("ab", "absorbed"), ("cd", "visible")):
            open(log, "w").write("ARGOS_PINS " + pins + "\n" + base.Verdicts.GOOD)
            passed = sim.verdict(self.d, 0)
            record_fault(results, 2, ref, passed)
            self.assertEqual(results[2]["status"], status)
            record_fault(results, 1, ref, passed)
            self.assertEqual(results[1]["status"], "noresult")
        record_fault(results, 2, ref, run)
        self.assertEqual(results[2]["status"], "noresult")
        for text in ("UVM_ERROR @ 1: test [CHK] [REQ-001] detected",
                     "xmsim: *E,ASRTST (./top.sv,14): (time 25 NS) Assertion tb.dut.a_one has failed",
                     "%Error: top.sv:42: Assertion failed in tb.dut: wrong value"):
            open(log, "w").write(text + "\n")
            failure = sim.verdict(self.d, 1)
            self.assertEqual(failure.fault_verdict(), "detected", text)
            record_fault(results, 1, ref, failure)
        record_fault(results, 1, ref, run)
        self.assertEqual((results[1]["by"], results[1]["req"]), ("CHK", "REQ-001"))
        open(log, "w").write(base.Verdicts.GOOD)
        open(evidence, "w").write("C REQ-001|CHK|3|1\nN 5\nEND\n")
        self.assertEqual(sim.verdict(self.d, 0).fault_verdict(), "detected")

    def test_inconsistent_evidence_cannot_add_coverage(self):
        open(os.path.join(self.d, "run.log"), "w").write(base.Verdicts.GOOD)
        for row in ("X a=b|1\nX a=b|2", "C REQ-001|CHK|3|0", "G REQ-001|mode=1|0", "C REQ-002|CHK|1|2",
                    "C |CHK|1|0", "N 10\nEND"):
            open(os.path.join(self.d, "evidence.txt"), "w").write("C REQ-001|CHK|3|0\n" + row + "\nN 10\nEND\n")
            self.assertEqual(sim.verdict(self.d, 0).status, "none", row)

    def test_signature_requires_consistent_proofs(self):
        """Exercise all eight proofs and the real CI command on a small synthetic ledger."""
        from argos.approve import Approvals
        from argos.hunt import Hunt
        from argos.req import Requirements
        from argos.timing import Crossings
        cfg = self.cfg()
        path = os.path.join(self.d, "spec/s.md")
        open(path, "w").write("# 1 Start\n\nIt stops after 8 cycles.\n")
        open(os.path.join(self.d, "files.f"), "a").write("tb/checks.svh\n")
        open(os.path.join(self.d, "tb/checks.svh"), "w").write('`argos_check("REQ-001", "CHK", q, "late")\n')
        spec.Spec(cfg).load(path)
        Requirements(cfg).add([dict(base.Person.REQ)])
        led = Ledger(cfg)
        led.save_events({"events": {"start": {"says": "started"}},
                         "impossible": [{"cells": "start>start:1", "why": "minimum two cycles"}]})
        ap = Approvals(cfg)
        for gate in ("requirements", "impossible"):
            ap.decide(gate, ["all"], "approved", "tester")
        for u in Hunt(cfg).units():
            for angle in u["angles"]:
                led.add("hunts", {"unit": u["id"], "angle": angle, "by": "tester", "result": "clear", "hypotheses": []})
        st = State(cfg)
        st.trained = "yes"
        st.runs = {"t1/1": {"status": "pass"}, "t1/2": {"status": "pass"}}
        st.ev.checks = {"REQ-001": {"CHK": [3, 0]}}
        for cell, reason in Crossings(cfg).wanted().items():
            if not reason:
                st.ev.cells[cell], st.ev.cell_runs[cell] = 3, 2
        st.save()
        fault = dict(key="F1", kind="invert", stamp=st.stamp, status="detected", req="REQ-001", by="CHK",
                     file="rtl/m.sv", line=1, unit="m:1", msg="[REQ-001] late")
        led.add("faults", fault)
        led.add("exams", dict(id="EXAM-001", n=1, detected=1, stamp=st.stamp, date="2026-01-01", at_least=.05, temporal=[0, 0]))
        args = ["-q", "-c", cfg.path, "report", "--require-ready"]
        main(args)

        def verify_refused(proof):
            with self.assertRaises(SystemExit) as stopped:
                main(args)
            self.assertEqual(stopped.exception.code, 1)
            with open(os.path.join(cfg.work, "report", "result.json")) as f:
                result = json.load(f)
            self.assertFalse(result["ready"])
            self.assertEqual([p["id"] for p in result["proof"] if p["state"] != "ok"], [proof])
        ap.decide("requirements", ["REQ-001"], "rejected", "tester", "timing is ambiguous")
        verify_refused("accepted")
        ap.decide("requirements", ["REQ-001"], "approved", "tester")
        st.ev.cells["start>start:1"] = 1
        st.save()
        verify_refused("time")
        del st.ev.cells["start>start:1"]
        st.save()
        hunts = led.load("hunts")
        hunts[0].update(id="HUNT-001", hypotheses=[{"result": "open", "says": "check the reset boundary"}])
        led.save("hunts", hunts)
        verify_refused("attacked")
        Hunt(cfg).close("HUNT-001", 1, "The reset check covers this boundary")
        led.add("faults", dict(fault, key="F2", by="HANG", msg="stopped after the time limit", req=None))
        verify_refused("noticed")
        self.assertEqual(Result(cfg).faults["detected"], 1)

    def test_bad_checks_override_clean_summary(self):
        for log, evidence in [(base.Verdicts.GOOD, "C REQ|CHK|2|1\nN 5\nEND\n"),
                              ("UVM_ERROR : 1\n" + base.Verdicts.GOOD, "C REQ|CHK|1|0\nN 5\nEND\n")]:
            open(os.path.join(self.d, "run.log"), "w").write(log)
            open(os.path.join(self.d, "evidence.txt"), "w").write(evidence)
            self.assertEqual(sim.verdict(self.d, 0).status, "fail")

    def test_failed_replay_is_not_hidden(self):
        cfg = self.cfg()
        state = State(cfg)
        run = sim.Run(self.d)
        run.status, run.pins = "pass", "ab"
        state.add("t1", 1, run)
        failure = sim.Run(self.d)
        failure.status, failure.sig = "fail", "CHK"
        state.add("t1", 1, failure)
        state.add("t1", 1, run)
        state.save()
        self.assertEqual(Result(cfg).verdict, "blocked")
        self.assertEqual(State(cfg).count()["fail"], 1)

    def test_evidence_version(self):
        cfg = self.cfg()
        s = State(cfg)
        s.trained = "yes"
        s.save()
        open(os.path.join(self.d, "files.f"), "w").write("+define+FAST\nrtl/m.sv\n")
        self.assertIsNone(State(cfg).trained)
        open(os.path.join(self.d, "files.f"), "w").write("rtl/m.sv\n")
        self.assertEqual(State(cfg).trained, "yes")
        cfg.p.set("sim", "run", "another_command")
        self.assertIsNone(State(cfg).trained)
        cfg.p.set("sim", "run", "true")
        path = os.path.join(self.d, "spec/s.md")
        spec.Spec(cfg).load(path)
        open(path, "a").write("\nAn extra requirement.\n")
        self.assertIsNone(State(cfg).trained)
        result = Result(cfg)
        self.assertEqual(result.proof[0]["state"], "old")
        self.assertIn(["argos spec import"], [t.todo for t in result.tasks])
        spec.Spec(cfg).load(path)
        self.assertNotEqual(Result(cfg).proof[0]["state"], "old")

    def test_interrupted_regression(self):
        cfg = self.cfg()
        st = State(cfg)
        cfg.p.set("tests", "t1", "40")
        done = []
        def run(name, jobs, label):
            if done:
                raise KeyboardInterrupt
            for d, test, seed, args in jobs:
                r = sim.Run(d)
                r.status = "pass"
                done.append(r)
            return done
        with patch.object(st.sim, "run", side_effect=run), self.assertRaises(KeyboardInterrupt):
            st.regress()
        st = State(cfg)
        self.assertGreater(len(done), 0)
        self.assertEqual(st.count()["pass"], len(done))
        self.assertEqual(st.count()["none"], 40 - len(done))
        with patch.object(st, "_batch", return_value=([], {}, 0)) as batch:
            st.retry()
        self.assertEqual([int(s) for t, s, x in batch.call_args[0][0]], list(range(1000 + len(done), 1040)))

    def test_fix_must_pass_and_rollback(self):
        cfg = self.cfg()
        b = Bugs(cfg)
        b.led.add("bugs", dict(base.Verdict.BUG))
        edits = [{"file": "m.sv", "old": "a && !b", "new": "a"}]
        path = os.path.join(cfg.ledger, "fixes", "BUG-001.json")
        r = sim.Run(self.d)
        with patch.object(b, "replay", return_value=[r]):
            for r.status in ("none", "fail", "hang"):
                with self.assertRaises(Stop):
                    b.fix("BUG-001", edits)
                self.assertFalse(os.path.exists(path))
            r.status = "pass"
            b.fix("BUG-001", edits)
        kept = open(path, "rb").read()
        with patch.object(b, "replay", side_effect=Stop("build failed")), self.assertRaises(Stop):
            b.fixed("BUG-001", "person")
        self.assertEqual(open(path, "rb").read(), kept)
        with patch.object(b, "replay", return_value=[r]):
            self.assertEqual(b.fixed("BUG-001", "person")["status"], "fixed")
        self.assertFalse(os.path.exists(path))

    def test_guard_requires_its_own_hook(self):
        cfg = self.cfg()
        args = ["-c", cfg.path, "guard", "--agent"]
        def hook(role, command):
            payload = {"tool_name": "run_in_terminal", "tool_input": {"command": command}, "cwd": self.d}
            with patch.dict(os.environ, ARGOS_CONFIG=cfg.path):
                self.assertEqual(wall.main(["wall.py", role, "copilot"], io.StringIO(json.dumps(payload))), 0)
        hook("guide", "python3 -m argos guard --agent guide")
        hook("lead", "python3 -m argos next")
        with self.assertRaises(SystemExit):
            main(args)
        hook("lead", "python3 -m argos guard --agent")
        main(args)
        with self.assertRaises(SystemExit):
            main(args)

    def test_guard_session_and_expiry(self):
        cfg = self.cfg()
        with patch.dict(os.environ, COPILOT_SESSION_ID="current"):
            for session, age, allowed in [("other", 0, False), ("current", 61, False), ("current", 0, True)]:
                with patch("argos.wall.time.time", return_value=100):
                    wall.guard_receipt(cfg, "lead", "Bash", {"command": "python3 -m argos guard --agent"}, session)
                with patch("argos.wall.time.time", return_value=100 + age):
                    self.assertEqual(wall.consume_guard(cfg, "lead"), allowed)

    def test_damaged_evidence(self):
        cfg = self.cfg()
        state = State(cfg)
        state.save()
        open(state.path, "w").write('{"runs":')
        with self.assertRaisesRegex(Stop, "invalid evidence"):
            Result(cfg)

    def test_old_violations_do_not_count_after_an_edit(self):
        from argos.case import Case
        cfg = self.cfg()
        st = State(cfg)
        st.trained = "yes"
        st.save()
        st.led.add("faults", {"key": "V001", "kind": "violation", "req": "REQ-001", "sealed": True,
                              "stamp": st.stamp, "status": "detected"})
        requirement = {"id": "REQ-001"}
        self.assertEqual(Case(cfg).judge(requirement)["caught"], 1)
        open(os.path.join(self.d, "rtl/m.sv"), "a").write("\n")
        self.assertEqual(Case(cfg).judge(requirement)["caught"], 0)
        self.assertFalse(Case(cfg).trained)

    def test_concurrent_save_preserves_the_newer_result(self):
        cfg = self.cfg()
        first, second = State(cfg), State(cfg)
        first.add("t1", 1, sim.Run(self.d))
        first.save()
        second.add("t1", 2, sim.Run(self.d))
        with self.assertRaisesRegex(Stop, "another process"):
            second.save()
        self.assertEqual(list(State(cfg).runs), ["t1/1"])

    def test_incomplete_exam(self):
        from argos.campaign import Campaign
        cfg = self.cfg()
        campaign = Campaign(cfg)
        faults = campaign.pool()[0][:2]
        rows = [dict(key=f.key, kind=f.kind, status=status) for f, status in zip(faults, ("detected", "noresult"))]
        with patch.object(campaign, "measure", return_value=(rows, [], 2)), self.assertRaisesRegex(Stop, "no exam recorded"):
            campaign.exam(2)
        self.assertEqual(campaign.led.completed_exams(), [])
        self.assertCountEqual(campaign.led.load("faults"), rows)
        st = State(cfg)
        r = sim.Run(self.d)
        r.status = "hang"
        st.add("t1", 1, r)
        st.save()
        with self.assertRaisesRegex(Stop, "triage"):
            campaign.exam(1)

    def test_answer_with_missing_fault(self):
        from argos.ask import Ask
        cfg = self.cfg()
        ask = Ask(cfg)
        os.makedirs(os.path.dirname(ask.sealed))
        with open(ask.sealed, "w") as f:
            json.dump({"ASK-001": {"design": "A", "fault": "F1"}}, f)
        ask.led.add("answers", {"id": "ASK-001", "status": "open"})
        args = ["-q", "-c", cfg.path, "answer", "ASK-001", "both", "--why", "Clause 4 allows either value during reset"]
        with self.assertRaisesRegex(Stop, "F1"):
            main(args)
        self.assertEqual(ask.led.find("answers", "ASK-001")["status"], "open")
        ask.led.add("faults", {"key": "F1", "status": "visible"})
        main(args)
        self.assertEqual(ask.led.find("faults", "F1")["settled"], "tolerated")
        with self.assertRaisesRegex(Stop, "already"):
            main(args)

    def test_local_campaign_commands(self):
        """Real CLI and local farm. The shell fixture supplies deterministic simulator output."""
        from argos.cfg import Config
        from argos.req import Requirements
        cfg = self.cfg()
        script = os.path.join(self.d, "simulate.sh")
        with open(script, "w") as f:
            f.write("""case "$*" in
*challenge*|*sab_check*) if test -e "$(dirname "$0")/lost"; then exit 0; fi ;;
esac
case "$*" in
*challenge*|*+ARGOS_FAULT=*) if test -e "$(dirname "$0")/crash"; then echo 'Segmentation fault'; exit 139; fi ;;
esac
echo 'ARGOS_PINS ab'
echo 'ARGOS_SEEN 1'
echo 'ARGOS_SEEN 2'
case "$*" in
*challenge*|*+ARGOS_FAULT=*) echo 'UVM_ERROR @ 1: test [CHK] [REQ-001] detected'; exit 0 ;;
esac
echo 'UVM_ERROR : 0'
echo 'UVM_FATAL : 0'
echo 'C REQ-001|CHK|3|0' > evidence.txt
echo 'N 10' >> evidence.txt
echo END >> evidence.txt
""")
        text = open(cfg.path).read().replace("run=true", "run=sh %s {build} {args}" % script)
        open(cfg.path, "w").write(text)
        cfg = Config(cfg.path)
        led = Ledger(cfg)
        args = ["-q", "-c", cfg.path]
        main(args + ["regress"])
        crash = os.path.join(self.d, "crash")
        open(crash, "w").close()
        with self.assertRaisesRegex(Stop, "no exam recorded"):
            main(args + ["exam", "-n", "1"])
        self.assertFalse(led.completed_exams())
        self.assertEqual(led.load("faults")[0]["status"], "noresult")
        os.remove(crash)
        main(args + ["exam", "-n", "1"])
        self.assertEqual(led.completed_exams()[0]["detected"], 1)
        spec.Spec(cfg).load(os.path.join(self.d, "spec/s.md"))
        Requirements(cfg).add([dict(base.Person.REQ)])
        copy = os.path.join(self.d, "m.sv")
        open(copy, "w").write(base.RTL.replace("a && !b", "a"))
        edits = os.path.join(self.d, "edits.json")
        with open(edits, "w") as f:
            json.dump({"req": "REQ-001", "file": "m.sv", "breaks": "wrong enable",
                       "edits": [{"old": "a && !b", "new": "a && (!b || `ON)"}]}, f)
        flag = os.path.join(self.d, "lost")
        open(flag, "w").close()
        with self.assertRaisesRegex(Stop, "incomplete"):
            main(args + ["challenge", copy])
        with self.assertRaisesRegex(Stop, "before sealing"):
            main(args + ["sabotage", "add", edits])
        os.remove(flag)
        main(args + ["challenge", copy])
        main(args + ["sabotage", "add", edits])
        open(crash, "w").close()
        for command in (["challenge", copy], ["sabotage", "run"], ["train", "--sample", "1"]):
            with self.assertRaisesRegex(Stop, "incomplete"):
                main(args + command)
        self.assertTrue(all(f["status"] == "noresult" for f in led.load("faults")))
        self.assertEqual(led.find("faults", "V001")["why"], "Segmentation fault")
        os.remove(crash)
        main(args + ["sabotage", "run"])
        self.assertEqual(led.find("faults", "V001")["status"], "detected")
        main(args + ["train", "--sample", "1"])
        self.assertTrue(all(f["status"] == "detected" for f in led.load("faults")))
        self.assertTrue(led.find("faults", "V001")["sealed"])
        led.add("bugs", dict(base.Verdict.BUG))
        main(args + ["fixed", "BUG-001"])
        self.assertEqual(led.find("bugs", "BUG-001")["status"], "fixed")
