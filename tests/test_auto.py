"""Exercise the Copilot lead's CLI with real hooks and temporary projects."""
import contextlib
import io
import json
import os
from unittest.mock import patch

import test_argos as base
from argos import auto, setup, wall
from argos.cli import main
from argos.plan import Task


class Auto(base.Tmp):
    def setUp(self):
        super().setUp()
        session = patch.dict(os.environ, CLAUDE_CODE_SESSION_ID="", COPILOT_SESSION_ID="test")
        session.start()
        self.addCleanup(session.stop)
        self.c = self.cfg()
        self.args = ["-q", "-c", self.c.path, "auto"]

    def hook(self, role="lead", command="auto"):
        payload = {"tool_name": "run_in_terminal", "tool_input": {"command": "python3 -m argos " + command},
                   "session_id": "test", "cwd": self.d}
        with patch.dict(os.environ, ARGOS_CONFIG=self.c.path):
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                self.assertEqual(wall.main(["wall.py", role, "copilot"], io.StringIO(json.dumps(payload))), 0)
            return out.getvalue()

    def call(self, status, hook=True, plan=False):
        if hook:
            self.assertFalse(self.hook())
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            try:
                main(self.args + (["--plan"] if plan else []))
                code = 0
            except SystemExit as error:
                code = error.code
        result = json.loads(output.getvalue())
        self.assertEqual(result["status"], status, result)
        self.assertEqual(code, int(status in ("blocked", "stalled")))
        return result

    def test_import_preview_and_resume(self):
        preview = self.call("preview", hook=False, plan=True)
        self.assertEqual(preview["tasks"][0]["instructions"], ["argos spec import"])
        self.assertFalse(os.path.exists(os.path.join(self.c.ledger, "spec")))
        first = self.call("delegate")
        self.assertEqual(first["assignment"]["role"], "reader")
        self.assertEqual([s["command"] for s in first["steps"]], ["argos spec import"])
        self.assertTrue(os.path.isfile(first["steps"][0]["log"]))
        self.assertEqual(self.call("delegate")["attempt"], 2)
        stopped = self.call("stalled")
        self.assertTrue(os.path.isfile(stopped["report"]))
        self.assertNotEqual(stopped["verdict"], "ready")

    def test_lead_receipt_is_specific_and_consumed(self):
        self.assertIn("only the lead", self.hook("guide"))
        self.hook(command="guard --agent")
        self.call("blocked", hook=False)
        self.assertTrue(wall.consume_guard(self.c, "lead"))
        self.call("delegate")
        self.call("blocked", hook=False)

    def test_guard_stops_before_commands(self):
        with patch.object(auto, "guard", return_value=["design changed"]), patch.object(auto, "execute") as run:
            self.assertEqual(self.call("blocked")["problems"], ["design changed"])
            run.assert_not_called()

    def test_guard_rechecked_after_each_command(self):
        with patch.object(auto, "guard", side_effect=[[], ["design changed"]]), patch.object(
                auto, "execute", return_value={"exit": 0}) as run:
            self.assertEqual(self.call("blocked")["problems"], ["design changed"])
            self.assertEqual(run.call_count, 1)

    def test_script_failure_stops_and_reports(self):
        with patch.object(auto, "execute", return_value={"exit": 2, "log": "failed.log"}) as run:
            res = self.call("blocked")
            self.assertEqual(run.call_count, 1)
            self.assertEqual(res["steps"][0]["log"], "failed.log")
            self.assertTrue(os.path.isfile(res["report"]))

    def test_config_needs_person(self):
        with open(self.c.path, "a") as f:
            f.write("option = undecided ; CHECK\n")
        with patch.object(auto, "execute") as run:
            self.assertTrue(self.call("waiting")["lines"])
            run.assert_not_called()

    def test_config_change_interrupts_batch(self):
        def edit(cfg, folder, name):
            with open(cfg.path, "a") as f:
                f.write("# changed\n")
            return {"exit": 0}
        with patch.object(auto, "execute", side_effect=edit):
            self.assertIn("configuration changed", self.call("blocked")["reason"])

    def test_private_logs_and_receipts(self):
        log = {"file_path": "work/auto/test.log"}
        lead = wall.Wall(self.c, "lead")
        self.assertIsNone(lead.judge("Read", log, self.d))
        self.assertTrue(lead.judge("Edit", log, self.d))
        for role in auto.SPECIALISTS:
            agent = wall.Wall(self.c, role)
            self.assertTrue(agent.judge("Read", log, self.d))
            self.assertTrue(agent.judge("Edit", {"file_path": "work/auto-lead.json"}, self.d))
        self.assertIn("only the lead", self.hook("guide", "bg auto"))
        self.assertFalse(self.hook("reader", "question add 'What happens in auto mode?'"))

    def test_bench_before_checks(self):
        from argos.approve import Approvals
        os.rename(os.path.join(self.d, "files.f"), os.path.join(self.d, "later.f"))
        base.spec.Spec(self.c).load(os.path.join(self.d, "spec/s.md"))
        base.req.Requirements(self.c).add([dict(base.Person.REQ)])
        self.assertNotIn("stimulus", [t.who for t in auto.queue(self.c)[0]])
        Approvals(self.c).decide("requirements", ["all"], "approved", "tester")
        todo, _ = auto.queue(self.c)
        self.assertIn("stimulus", [t.who for t in todo])
        self.assertFalse(any("Write the checks" in t.title for t in todo))

    def test_waiting_does_not_hide_independent_work(self):
        person = Task("person", "Accept REQ-001", ["argos approve requirements all"])
        reader = Task("second-reader", "Read independently", ["argos req quiz"])
        with patch.object(auto, "tasks", return_value=[person, reader]), patch.object(auto, "execute") as run:
            res = self.call("delegate")
            self.assertEqual(res["people"], [person.title])
            self.assertEqual(res["assignment"]["instructions"], reader.todo)
            self.assertNotIn("Accept", json.dumps(res["assignment"]))
            run.assert_not_called()
        with patch.object(auto, "tasks", return_value=[person]):
            res = self.call("waiting")
            self.assertEqual(res["steps"], [])
            self.assertTrue(os.path.exists(res["report"]))

    def test_no_arbitrary_scripts_or_human_decisions(self):
        for name in ("argos approve requirements all", "argos decide", "argos train && echo unexpected", "argos config sim.run echo"):
            with patch.object(auto, "tasks", return_value=[Task("script", "untrusted", [name])]), patch.object(auto, "execute") as run:
                self.call("blocked")
                run.assert_not_called()

    def test_real_regression_retries_lost_runs_once(self):
        # The local simulator fixture exits without evidence. The plan must not loop forever.
        from argos.state import State
        def plan(cfg, limit):
            state = State(cfg)
            action = "argos retry" if state.count()["none"] else "argos regress"
            return [Task("script", "Test", [action])]
        with patch.object(auto, "tasks", side_effect=plan):
            result = self.call("stalled")
        self.assertEqual([s["command"] for s in result["steps"]], ["argos regress", "argos retry"])
        self.assertEqual(State(self.c).count()["none"], 2)
        self.assertEqual(result["verdict"], "incomplete")

    def test_bounded_and_replanned(self):
        plans = [[Task("script", x, ["argos " + x])] for x in ("doctor", "regress", "train", "sabotage run", "cross go")]
        with patch.object(auto, "tasks", side_effect=plans), patch.object(auto, "execute", return_value={"exit": 0}) as run:
            self.assertEqual(self.call("continue")["next"], "argos cross go")
            self.assertEqual(run.call_count, auto.MAX_STEPS)
        with patch.object(auto, "tasks", return_value=plans[-1]), patch.object(auto, "execute", return_value={"exit": 0}) as run:
            self.assertEqual(self.call("delegate")["assignment"]["role"], "stimulus")
            self.assertEqual(run.call_count, 1)
            self.assertEqual(self.call("delegate")["attempt"], 2)
            self.call("stalled")

    def test_install(self):
        os.symlink(os.path.join(base.ROOT, "argos"), os.path.join(self.d, "argos"))
        setup.setup("copilot", root=self.d, guide=True)
        path = os.path.join(self.d, ".github", "agents", "lead.agent.md")
        lead = open(path).read()
        self.assertIn("python3 -m argos auto", lead)
        self.assertIn("agents: [%s]" % ", ".join(auto.SPECIALISTS), lead)
        prompt = os.path.join(self.d, ".github", "prompts", "argos-verify.prompt.md")
        self.assertIn("agent: lead\n", open(prompt).read())
        with open(prompt, "w") as f:
            f.write("custom prompt")
        setup.setup("copilot", root=self.d, guide=True)
        self.assertEqual(open(prompt).read(), "custom prompt")
        for name in auto.SPECIALISTS:
            path = os.path.join(self.d, ".github", "agents", name + ".agent.md")
            self.assertIn("user-invocable: false", open(path).read())
