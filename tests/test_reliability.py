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
    def setUp(self):
        super().setUp()
        session = patch.dict(os.environ, CLAUDE_CODE_SESSION_ID="", COPILOT_SESSION_ID="test")
        session.start()
        self.addCleanup(session.stop)

    def test_demo_measurements_match_the_shipped_design(self):
        from pathlib import Path
        from argos.cfg import Config
        from argos.campaign import summary
        cfg = Config(os.path.join(base.ROOT, "demo", "argos.cfg"))
        cfg.work = self.d
        st = State(cfg)
        rows = st.led.load("faults")
        self.assertTrue(rows)
        self.assertTrue(all(st.current_fault(row) for row in rows))
        snapshot = [h for h in st.led.load("history") if h["what"] == "snapshot"][-1]
        self.assertEqual(snapshot["stamp"], st.stamp)
        self.assertTrue(snapshot["current_faults"])
        counts = summary(rows)
        for key in ("counted", "detected"):
            self.assertEqual(snapshot[key], counts[key])
        page = Path(base.ROOT, "docs", "demo_report.html")
        if page.exists():  # The standalone installer ships the ledger only.
            report = json.JSONDecoder().raw_decode(page.read_text().split("const D=", 1)[1])[0]
            self.assertTrue(report["trained"])
            self.assertEqual(report["faults"], counts)
            self.assertIn(["Design and test bench", st.stamp[:10]], report["versions"])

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

    def test_untagged_uvm_requires_passing_reference(self):
        from argos.campaign import record_fault, summary
        log = os.path.join(self.d, "run.log")
        led = Ledger(self.cfg())
        for severity in ("UVM_ERROR", "UVM_FATAL"):
            text = severity + " @ 25: env.scoreboard [MISMATCH] [OUT] expected 42\n"
            open(log, "w").write(text)
            failure = sim.verdict(self.d, 1)
            rows = {}
            for pins, status in [(None, "noresult"), ("aa", "detected")]:
                record_fault(rows, 1, ("t1", 1, "", pins), failure)
                self.assertEqual(rows[1]["status"], status)
            self.assertIsNone(rows[1]["req"])
            led.save("faults", [dict(rows[1], key="F1", kind="late")])
            self.assertEqual(summary(led.load("faults"))["unattributed"], 1)
            open(log, "w").write(severity + " scoreboard mismatch")
            record_fault(rows, 2, ("t1", 1, "", "aa"), sim.verdict(self.d, 1))
            led.save("faults", [dict(rows[2], key="F2", kind="late")])
            self.assertEqual(summary(led.load("faults"))["unattributed"], 1)
            for outage in ("license checkout failed", "job lost", "internal simulator error"):
                open(log, "w").write(text + outage)
                self.assertEqual(sim.verdict(self.d, 124).fault_verdict(True), "noresult")

    def test_doctor_can_replay_an_untagged_scoreboard(self):
        from contextlib import redirect_stdout
        from argos.doctor import doctor
        cfg = self.cfg()
        cfg.p.set("sim", "run", """case "{args}" in
*+ARGOS_FAULT=*) echo 'UVM_ERROR @ 9: env.sb [MISMATCH] wrong output'; exit 1 ;;
esac;
echo 'ARGOS_PINS a{seed}';
echo 'UVM_ERROR : 0';
echo 'UVM_FATAL : 0';
printf 'C REQ-001|CHK|3|0\\nN 5\\nEND\\n' > evidence.txt""")
        with patch("argos.doctor.tools.check"), patch("argos.doctor.Farm") as farm, redirect_stdout(io.StringIO()) as out:
            farm.return_value.run.return_value = [0, 7, 124]
            self.assertTrue(doctor(cfg), out.getvalue())
            self.assertIn("MISMATCH", out.getvalue())

    def test_only_repeatable_timeout_counts(self):
        from unittest.mock import Mock
        from argos.campaign import mutation_runs, record_fault
        led = Ledger(self.cfg())
        jobs = [("d", "t1", 3, "+ARGOS_FAULT=2"), ("e", "t1", 4, "+ARGOS_FAULT=5")]
        for code, expected in ((124, "detected"), (137, "noresult"), (None, "noresult"), (0, "noresult")):
            simulator = Mock()
            simulator.run.side_effect = [[sim.verdict(self.d, 124), sim.verdict(self.d, None)], [sim.verdict(self.d, code)]]
            runs = mutation_runs(simulator, "live", jobs, "faults", 1, 15)
            self.assertEqual(simulator.run.call_count, 2)
            self.assertEqual(simulator.run.call_args[0][1], [("d.retry",) + jobs[0][1:]])
            rows = {}
            record_fault(rows, 2, ("t1", 3, "", "ab"), runs[0])
            led.save("faults", [dict(rows[2], key="F1", kind="late")])
            row = led.load("faults")[0]
            self.assertEqual(row["status"], expected)
            if code == 124:
                self.assertEqual((row["by"], row["req"]), ("HANG", None))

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
            payload = {"session_id": "test", "tool_name": "run_in_terminal", "tool_input": {"command": command}, "cwd": self.d}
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

    def test_claude_guard_rejects_another_session(self):
        cfg = self.cfg()
        with patch.dict(os.environ, CLAUDE_CODE_SESSION_ID="active", COPILOT_SESSION_ID="other"):
            for session in ("other", "active"):
                wall.guard_receipt(cfg, "lead", "Bash", {"command": "python3 -m argos guard --agent"}, session)
                self.assertEqual(wall.consume_guard(cfg, "lead"), session == "active")
                self.assertFalse(wall.consume_guard(cfg, "lead"))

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
        st.led.add("faults", {"key": "V001", "kind": "violation", "req": "REQ-001", "caught_req": "REQ-001", "sealed": True,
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
case "$*" in
*+ARGOS_FAULT=*) if test -e "$(dirname "$0")/timeout"; then exit 124; fi ;;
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
        self.assertEqual(led.find("faults", "V001")["why"], "tool or farm problem: Segmentation fault")
        os.remove(crash)
        timeout = os.path.join(self.d, "timeout")
        open(timeout, "w").close()
        main(args + ["sabotage", "run"])
        violation = led.find("faults", "V001")
        self.assertEqual((violation["by"], violation["req"], violation["caught_req"]), ("HANG", "REQ-001", None))
        result = Result(cfg)
        self.assertEqual(result.judged[0]["caught"], 0)
        self.assertEqual(result.as_dict()["faults"]["unattributed"], 1)
        os.remove(timeout)
        main(args + ["sabotage", "run"])
        self.assertEqual(led.find("faults", "V001")["status"], "detected")
        main(args + ["train", "--sample", "1"])
        self.assertTrue(all(f["status"] == "detected" for f in led.load("faults")))
        self.assertTrue(led.find("faults", "V001")["sealed"])
        led.add("bugs", dict(base.Verdict.BUG))
        main(args + ["fixed", "BUG-001"])
        self.assertEqual(led.find("bugs", "BUG-001")["status"], "fixed")
