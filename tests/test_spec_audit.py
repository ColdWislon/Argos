"""Cross-document review and escalation through the normal human decision path."""
import contextlib
import io
import json
from pathlib import Path

import test_argos as base
from argos import auto, wall
from argos.campaign import Campaign
from argos.cfg import Stop
from argos.cli import main
from argos.req import Requirements
from argos.result import Result
from argos.spec import Spec
from argos.spec_audit import audit


class Audit(base.Tmp):
    def setUp(self):
        super().setUp()
        self.c = self.cfg()

    def load(self, text, file="s.md"):
        path = Path(self.d, "spec", file)
        path.write_text("# Manual\n## 1 Bus\n" + text + "\n")
        Spec(self.c).load(str(path), path.stem)
        return Requirements(self.c)

    def test_review_and_conflicts_are_local(self):
        from unittest.mock import patch
        from argos.plan import tasks
        from argos.state import State
        rq = self.load("CTRL resets to 1.\n\nCTRL resets to 2.\n\nIdle behavior is TBD.\n\n![Timing](a.png)")
        rows, errors = rq.add([dict(quote=q, clause="1", kind="function", says=q)
                               for q in ("CTRL resets to 1", "CTRL resets to 2", "Idle behavior is TBD")])
        self.assertFalse(errors)
        self.assertEqual(audit(rq, True)["pending"], 3)
        st = State(self.c)
        st.runs["t1/1"] = dict(status="none")
        with patch("argos.approve.Approvals.waiting", return_value=[]):
            plan = tasks(self.c, 99, st)
        self.assertTrue(any("argos retry" in t.todo for t in plan))
        check = next(t for t in plan if t.title.startswith("Write the checks"))
        self.assertIn(rows[2]["id"], check.title)
        for row in rows[:2]:
            self.assertNotIn(row["id"], check.title)
        result = Result(self.c)
        self.assertEqual([bool(j["questions"]) for j in result.judged], [True, True, False])
        self.assertFalse(result.ready)
        with self.assertRaisesRegex(Stop, "specification findings"):
            Campaign(self.c, True).exam(1)

    def test_figure_answers_follow_content(self):
        for name in ("a.png", "b.png"):
            Path(self.d, "spec", name).write_bytes(name.encode())
        body = "Other words.\n\n## 2 Timing\n\nOne cycle.\n\n![A](a.png)\n\n![B](b.png)"
        rq = self.load(body)
        for f in audit(rq, True)["findings"]:
            rq.led.update("questions", f["question"], status="answered", answer="Test response")
        moved = body.replace("Other", "New").replace("## 2", "## 7")
        rq = self.load(moved)
        self.assertEqual(audit(rq, True)["pending"], 0)
        self.assertEqual(len(rq.led.load("questions")), 2)
        Path(self.d, "spec", "a.png").write_bytes(b"changed")
        self.assertEqual(audit(rq)["pending"], 1)
        self.assertEqual(audit(self.load(moved.replace("One", "Two")))["pending"], 2)

    def test_docx_figure_renumbering(self):
        import zipfile
        path = str(Path(self.d, "spec", "manual.docx"))

        def finding(number, image):
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("word/document.xml",
                                 '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
                                 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                                 '<w:body><w:p><w:pPr><w:outlineLvl w:val="0"/></w:pPr><w:r><w:t>%s Timing</w:t></w:r></w:p>'
                                 '<w:p><w:r><w:drawing r:embed="diagram"/></w:r></w:p></w:body></w:document>' % number)
                archive.writestr("word/_rels/document.xml.rels", '<rels><rel Id="diagram" Target="media/timing.png"/></rels>')
                archive.writestr("word/media/timing.png", image)
            Spec(self.c).load(path)
            return audit(Requirements(self.c))["findings"][0]

        before = finding(1, b"original")
        after = finding(7, b"original")
        self.assertNotEqual(before["sources"][0]["clause"], after["sources"][0]["clause"])
        self.assertEqual(before["id"], after["id"])
        self.assertNotEqual(after["id"], finding(7, b"edited")["id"])

    def test_map(self):
        rq = self.load("""[FAST] CTRL resets to 0x02.
[FAST] CTRL width is 16 bits.

| Mode | Register | Offset | Width | Reset |
|---|---|---|---|---|
| FAST | CTRL | 0x00 | 32 | 0x00 |
| FAST | DATA | 0x01 | 8 | 8'h100 |
| SLOW | CTRL | 0x00 | 8 | 0x01 |
""")
        result = audit(rq)
        self.assertCountEqual([f["code"] for f in result["findings"]], ["width", "reset", "overlap", "overflow"])
        self.assertEqual(result["registers"], 3)

    def test_priority_and_bounds(self):
        rq = self.load("""START takes priority over RESET.
RESET est prioritaire sur START.
ACK -> READY: 4 to 7 cycles.
Idle behavior is TBD.

| From | To | Min | Max |
|---|---|---|---|
| ACK | READY | 0 | 3 |
| START | ACK | 5 | 1 |
""")
        self.assertCountEqual([f["code"] for f in audit(rq)["findings"]], ["priority", "undefined", "timing", "timing"])

    def test_decision_is_tied_to_citations(self):
        rq = self.load("CTRL resets to 1.")
        rq = self.load("CTRL resets to 2.", "other.md")
        self.assertEqual(auto.queue(self.c)[0][0].who, "spec-reviewer")
        self.assertFalse(rq.led.load("questions"))
        with self.assertRaisesRegex(Stop, "specification findings"):
            Campaign(self.c, True).exam(1)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as ex:
            main(["-c", self.c.path, "spec", "audit", "--require-clean", "--json", "--questions"])
        self.assertEqual(ex.exception.code, 1)
        f = json.loads(out.getvalue())["findings"][0]
        self.assertEqual(audit(rq, True)["findings"][0], f)
        self.assertEqual(len(rq.led.load("questions")), 1)
        self.assertIn("quality", [p["id"] for p in Result(self.c).proof if p["state"] != "ok"])
        rq.led.update("questions", f["question"], status="answered", answer="Different reset domains")
        self.assertEqual(audit(rq)["pending"], 0)
        rq = self.load("CTRL resets to 3.")
        self.assertEqual(audit(rq)["pending"], 1)
        self.assertNotEqual(audit(rq)["findings"][0]["id"], f["id"])

    def test_scoped_requirements(self):
        self.load("The target responds.")
        rq = self.load("The target responds.", "other.md")

        def rule(doc, scope, delay):
            return dict(doc=doc, clause="1", quote="The target responds", says="Respond", kind="timing", scope=scope,
                        latency={"from": "start", "to": "ack", "min": delay, "max": delay},
                        example={"when": "start", "then": {"ACK": delay}})
        added, errors = rq.add([rule("s", "FAST", 1), rule("s", "SLOW", 2), rule("other", "FAST", 3)])
        self.assertFalse(errors)
        self.assertEqual(len(rq.all), 3)
        self.assertCountEqual([f["code"] for f in audit(rq)["findings"]], ["timing", "example"])
        result = Result(self.c)
        self.assertEqual([any("finding" in m for m in r["missing"]) for r in result.judged], [True, False, True])
        self.assertTrue(rq.add([dict(rule("s", "FAST", 1), latency="bad")])[1])
        for f in audit(rq, True)["findings"]:
            rq.led.update("questions", f["question"], status="answered", answer="Use one cycle")
        self.assertEqual(audit(rq)["pending"], 2)
        self.assertTrue(all(f["fix"] for f in audit(rq)["findings"]))
        rq.add([dict(rule("other", "FAST", 1), id=added[2]["id"])])
        self.assertEqual(audit(rq)["pending"], 0)

    def test_equal_values_and_ambiguous_events(self):
        rq = self.load("A and B may occur simultaneously.\n\n![Waveform](timing.png)")
        rule = dict(quote="A and B", clause="1", kind="function", says="Output")
        rq.add([dict(rule, example={"when": "both", "then": {"ACK": v}}) for v in (1, "1'b1", 0)])
        self.assertEqual(len(rq.all), 3)
        self.assertCountEqual([f["code"] for f in audit(rq)["findings"]], ["collision", "figure", "example"])

    def test_reviewer_wall(self):
        w = wall.Wall(self.c, "spec-reviewer")
        self.assertFalse(w.command("python3 -m argos spec audit --questions"))
        self.assertTrue(w.command("python3 -m argos spec import"))
        self.assertTrue(w.command("python3 -m argos question answer Q-001 --text yes"))
        self.assertTrue(w.judge("read_file", {"path": "rtl/m.sv"}, self.d))
        self.assertTrue(w.judge("read_file", {"path": "tb/checks.svh"}, self.d))
        self.assertTrue(w.judge("edit_file", {"path": "myfile"}, self.d))
        self.assertTrue(wall.Wall(self.c, "second-reader").command("python3 -m argos spec audit"))
