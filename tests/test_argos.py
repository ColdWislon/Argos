"""Tests of the scripts, without a simulator:  python3 -m unittest discover tests"""
import json
import os
import shutil
import sys
import tempfile
import unittest
import warnings
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
from argos import faults, ledger, req, sim, spec, svread, timing, wall  # noqa: E402
from argos.cfg import Config, Stop  # noqa: E402
from argos.farm import Farm  # noqa: E402

RTL = """module m #(parameter W = 4) (input logic clk, rst_n, a, b, input logic [W-1:0] d, output logic [W-1:0] q);
  logic en;                       // a comment with ; and (
  assign en = a && !b;
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) q <= '0;
    else if (en) q <= d;
    else if (b)  q <= q + 1'b1;
endmodule
"""


class Tmp(unittest.TestCase):
    def setUp(self):
        warnings.simplefilter("ignore", ResourceWarning)
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)

    def cfg(self, extra="", rtl=RTL):
        for p, t in (("rtl/m.sv", rtl), ("tb/checks.svh", "// checks\n"), ("tb/ops.svh", ""), ("spec/s.md", SPEC),
                     ("files.f", "rtl/m.sv\n")):
            os.makedirs(os.path.dirname(os.path.join(self.d, p)), exist_ok=True)
            open(os.path.join(self.d, p), "w").write(t)
        open(os.path.join(self.d, "argos.cfg"), "w").write(
            "[project]\nname=t\ntop=m\nrtl=rtl/*.sv\nfiles=files.f\nspec=spec/s.md\nwork=work\n[sim]\nbuild=true {files}\nrun=true\n"
            "[tests]\nt1=2\n[wall]\nenvironment=tb\nchecks=tb/checks.svh\n" + extra)
        return Config(os.path.join(self.d, "argos.cfg"))


SPEC = """# Title
## 1 Start
The block starts when START is 1. It stops after 8 cycles, e.g. at the end.
## 2 Registers
| Offset | Name |
|---|---|
| 0x0 | CTRL |
"""


class Reading(unittest.TestCase):
    def test_reader(self):
        r = svread.Reader(RTL)
        self.assertEqual([p["name"] for p in r.modules[0].ports], ["clk", "rst_n", "a", "b", "d", "q"])
        self.assertEqual([u.kind for u in r.modules[0].units], ["assign", "always_ff"])
        self.assertEqual(r.skipped, [])

    def test_ifdef(self):
        t = "module m(input a, output b);\n`ifdef X\nassign b = a;\n`else\nassign b = !a;\n`endif\nendmodule\n"
        self.assertEqual(svread.Reader(t, ["X"]).modules[0].units[0].stmts[0].rhs[0], svread.Reader(t).modules[0].units[0].stmts[0].rhs[0])
        self.assertEqual(len(svread.Reader(t).modules[0].units), 1)

    def test_faults(self):
        m = faults.Maker("m.sv", RTL)
        fs = m.faults()
        kinds = set(f.kind for f in fs)
        for k in ("priority", "late", "stale", "stretched", "back-to-back", "missing-term", "missed-update", "missing-reset"):
            self.assertIn(k, kinds)
        self.assertEqual(len(set(f.key for f in fs)), len(fs))
        for n, f in enumerate(fs, 1):
            f.num = n
        for screen in (True, False):                             # line numbers never move
            self.assertEqual(m.render(fs, screen).count("\n"), RTL.count("\n"))
        self.assertEqual(m.render([], False), RTL)
        self.assertNotIn("rst_n", [f.old for f in fs if f.kind == "never"])

    def test_silent_when_off(self):
        """A mutation that is off adds no event: a combinational process reads nothing new, and clocks are left alone."""
        import re
        text = """module gate(input clk, input en, input en2, output gclk);
  logic en_l;
  always_latch if (!clk) en_l = en;
  assign gclk = clk & en_l;
endmodule
module top(input clk, input rst_n, input sel_a, input sel_b, input [3:0] x, output logic [3:0] y, output z);
  logic sel_c, rst_i, g;
  assign rst_i = rst_n & !sel_c;
  gate u (.clk, .en(sel_a), .en2(sel_b), .gclk(g));
  always_comb begin
    y = 4'd0;
    if (sel_a) y = x;
  end
  assign z = sel_a && y == 4'd3;
  always_ff @(posedge g or negedge rst_i) if (!rst_i) sel_c <= 0; else sel_c <= sel_a;
endmodule
"""
        sharp = faults.edges([svread.Reader(text)])
        self.assertEqual((sharp["gate"], sharp["top"]), ({"clk", "en_l", "gclk"}, {"clk", "g", "rst_i", "rst_n", "sel_c"}))
        m = faults.Maker("m.sv", text, (), sharp)
        fs = m.faults()
        self.assertEqual(sorted(l for l, _ in m.r.skipped), [3, 4, 8])
        self.assertTrue([f for f in fs if f.kind == "wrong-signal" and f.line == 12])            # nothing is lost elsewhere
        for n, f in enumerate(fs, 1):
            f.num = n
        for screen in (False, True):
            out = m.render(fs, screen).split("\n")
            for i in (2, 3, 7):
                self.assertEqual(out[i], text.split("\n")[i])
            self.assertEqual(set(re.findall(r"\bsel_\w+", " ".join(out[10:12]))), {"sel_a"}, screen)
            block = out[12].split("assign z")[-1] if screen else out[12]
            self.assertNotIn("sel_b", re.sub(r"assign argos_in_\d+ = .*?; ", "", block.split("assign z")[-1]))
        live = m.render(fs, False)
        self.assertTrue(re.search(r"always @\(posedge g\) if \(argos_mut_pkg::id == \d+\) argos_sh_\d+ <= ", live))      # it does not move either

    def test_bump(self):
        self.assertEqual(faults.bump("8'd12", 1), "8'd13")
        self.assertEqual(faults.bump("4'hF", 1), None)
        self.assertEqual(faults.bump("1'b1", 1), "1'b0")
        self.assertEqual(faults.bump("8'hxx", 1), None)


class Documents(Tmp):
    def test_markdown_and_quotes(self):
        c = self.cfg()
        d, _, _ = spec.Spec(c).load(os.path.join(self.d, "spec/s.md"))
        self.assertEqual([x["clause"] for x in d["clauses"]], ["1", "2"])
        self.assertEqual(len(d["clauses"][0]["units"]), 2)       # "e.g." does not end a sentence
        r = req.Requirements(c)
        good, bad = r.add([{"clause": "1", "quote": "It stops after 8 cycles", "says": "x", "kind": "function"},
                           {"clause": "1", "quote": "It stops after 9 cycles", "says": "x", "kind": "function"},
                           {"clause": "1", "quote": "It stops after 8 cycles", "says": "x", "kind": "timing"}])
        self.assertEqual((len(good), len(bad)), (1, 2))
        self.assertIn("Closest text", bad[0][1][0])
        self.assertIn("latency", bad[1][1][0])
        gaps, total, _ = r.gaps()
        self.assertEqual((len(gaps), total), (3, 4))

    def test_word_numbering(self):
        W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
        p = os.path.join(self.d, "s.docx")
        z = zipfile.ZipFile(p, "w")
        head = lambda l, t: '<w:p><w:pPr><w:pStyle w:val="H%d"/></w:pPr><w:r><w:t>%s</w:t></w:r></w:p>' % (l, t)
        z.writestr("word/document.xml", "<w:document %s><w:body>%s%s<w:p><w:r><w:t>First. Second.</w:t></w:r></w:p>%s%s"
                   "<w:tbl><w:tr><w:tc><w:p><w:r><w:t>A</w:t></w:r></w:p></w:tc></w:tr><w:tr><w:tc><w:p><w:r><w:t>REQ_X_001 b</w:t>"
                   "</w:r></w:p></w:tc></w:tr></w:tbl></w:body></w:document>" % (W, head(1, "One"), head(2, "Sub"), head(2, "Sub b"), head(1, "Two")))
        z.writestr("word/styles.xml", "<w:styles %s>%s</w:styles>" % (W, "".join(
            '<w:style w:styleId="H%d"><w:name w:val="heading %d"/><w:pPr><w:numPr><w:ilvl w:val="%d"/><w:numId w:val="1"/></w:numPr>'
            '<w:outlineLvl w:val="%d"/></w:pPr></w:style>' % (i, i, i - 1, i - 1) for i in (1, 2))))
        z.writestr("word/numbering.xml", '<w:numbering %s><w:abstractNum w:abstractNumId="0"><w:lvl w:ilvl="0"><w:start w:val="1"/>'
                   '<w:numFmt w:val="decimal"/><w:lvlText w:val="%%1"/></w:lvl><w:lvl w:ilvl="1"><w:start w:val="1"/><w:numFmt w:val="decimal"/>'
                   '<w:lvlText w:val="%%1.%%2"/></w:lvl></w:abstractNum><w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num></w:numbering>' % W)
        z.close()
        c = spec.read_docx(p, self.d)
        self.assertEqual([(x["clause"], x["title"], len(x["units"])) for x in c],
                         [("1", "One", 0), ("1.1", "Sub", 2), ("1.2", "Sub b", 0), ("2", "Two", 2)])
        self.assertEqual(c[3]["units"][1]["tag"], "REQ_X_001")

    def test_same_answer(self):
        for a, b in ((1, "1'b1"), ("0x10", 16), ("high", 1), ("False", 0), ("8'hFF", "255")):
            self.assertEqual(req.canon(a), req.canon(b))


class Verdicts(Tmp):
    GOOD = "UVM_ERROR :    0\nUVM_FATAL :    0\n"

    def run_with(self, log, code=0, evidence="C REQ-001|CHK|3|0\nN 10\nEND\n"):
        d = tempfile.mkdtemp(dir=self.d)
        open(os.path.join(d, "run.log"), "w").write(log)
        if evidence:
            open(os.path.join(d, "evidence.txt"), "w").write(evidence)
        return sim.verdict(d, code)

    def test_pass_needs_proof(self):
        self.assertEqual(self.run_with(self.GOOD).status, "pass")
        self.assertEqual(self.run_with("nothing").status, "none")
        self.assertEqual(self.run_with(self.GOOD, evidence=None).status, "none")
        self.assertEqual(self.run_with(self.GOOD, evidence="C REQ-001|CHK|3|0\n").status, "none")     # cut short
        self.assertEqual(self.run_with(self.GOOD, evidence="N 10\nEND\n").status, "none")             # no check
        self.assertEqual(self.run_with(self.GOOD, code=None).status, "none")

    def test_interrupted_evidence(self):
        for line in ("N ", "N x", "C REQ|CHK|3", "X broken|1", "G REQ|mode=1|x"):
            evidence = "C REQ|CHK|1|0\n" + line + "\nEND\n"
            self.assertEqual(self.run_with(self.GOOD, evidence=evidence).status, "none", line)
        self.assertEqual(self.run_with("started\n", 124, evidence="N ").status, "hang")

    def test_failures(self):
        cases = [
            ("UVM_ERROR ./tb/env.svh(12) @ 1200: uvm_test_top.env.scbd [CHK_DATA] [REQ-004] got 12, expected 13\n" + self.GOOD, "fail", "CHK_DATA"),
            ("xmsim: *E,ASRTST (./top.sv,14): (time 25 NS) Assertion tb.dut.a_one has failed\n" + self.GOOD, "fail", "tb.dut.a_one"),
            ("xmsim: *F,INTERR: INTERNAL ERROR\n", "none", None),
            ("UVM_FATAL @ 0: reporter [NOCOMP] No components instantiated.\n", "fail", "NOCOMP"),
        ]
        for log, status, ident in cases:
            r = self.run_with(log)
            self.assertEqual((r.status, r.id), (status, ident), log)
        self.assertEqual(self.run_with("started\n", 124).status, "hang")
        self.assertEqual(self.run_with("xmsim: *F,NOLICN: license checkout failed\n", 1).status, "none")

    def test_bench_messages_are_not_infrastructure_diagnostics(self):
        cases = [
            ("UVM_ERROR a.sv(3) @ 100: env.sb [CHK_ERR] [REQ-012] internal error flag not raised", "fail", "CHK_ERR"),
            ("UVM_ERROR a.sv(3) @ 100: env.sb [CHK_JOB] [REQ-013] job lost after flush", "fail", "CHK_JOB"),
            ("UVM_INFO a.sv(3) @ 5: env.drv [DMA] checking job lost interrupt", "pass", None),
            ("UVM_WARNING @ 1: env.drv [WARN] host lost, job evicted", "pass", None),
            ("UVM_INFO @ 5: env.drv [DMA] checking *F,NOLICN: license checkout failed", "pass", None),
            ("UVM_FATAL @ 2: env.sb [CHK_HOST] [REQ-014] host lost", "fail", "CHK_HOST"),
            ("xmsim: *E,ASRTST (a.sv,3): (time 1 NS) Assertion tb.check failed: job lost", "fail", "tb.check"),
            ("[100] %Error: a.sv:3: Assertion failed in tb.check: internal error", "fail", "tb.check"),
        ]
        for message, status, ident in cases:
            with self.subTest(message=message):
                r = self.run_with(message + "\n" + self.GOOD + "ARGOS_PINS 00ff\n")
                self.assertEqual((r.status, r.id, r.pins), (status, ident, "00ff"))
                if status == "fail":
                    self.assertEqual(r.fault_verdict(), "detected")

    def test_completed_run_can_describe_outages_in_bench_output(self):
        cases = [
            ("UVM_INFO a.sv(3) @ 5: env.drv [DMA] checking state\n  state: job lost", "pass", None),
            ("UVM_ERROR a.sv(3) @ 100: env.sb [CHK] [REQ-001] mismatch\n  expected internal error", "fail", "CHK"),
            ("bench: internal error injected", "pass", None),
            ("%Error: a.sv:3: Assertion failed in tb.check: mismatch\n  host lost", "fail", "tb.check"),
        ]
        for message, status, ident in cases:
            with self.subTest(message=message):
                r = self.run_with(message + "\n" + self.GOOD + "ARGOS_PINS 00ff\n")
                self.assertEqual((r.status, r.id), (status, ident))

    def test_generic_outage_needs_all_completion_markers_to_be_ignored(self):
        pins = "ARGOS_PINS 00ff\n"
        for code, suffix in [(1, self.GOOD + pins), (0, self.GOOD), (0, "UVM_ERROR : 0\n" + pins),
                             (0, "UVM_FATAL : 0\n" + pins), (0, self.GOOD + "ARGOS_PINS xx\n")]:
            with self.subTest(code=code, suffix=suffix):
                r = self.run_with("job lost\n" + suffix, code)
                self.assertEqual((r.status, r.why), ("none", "tool or farm problem: job lost"))

    def test_independent_outage_overrides_bench_failure(self):
        log = "UVM_ERROR a.sv(3) @ 100: env.sb [CHK_JOB] [REQ-013] job lost after flush\n"
        cases = [
            ("xmsim: *F,NOLICN: license checkout failed", "*F,NOLICN"),
            ("No space left on device", "No space left on device"),
            ("Cannot allocate memory", "Cannot allocate memory"),
            ("Stale file handle", "Stale file handle"),
            ("LSF: TERM_MEMLIMIT", "TERM_MEMLIMIT"),
            ("  state: job lost\nLSF: TERM_RUNLIMIT", "TERM_RUNLIMIT"),
            ("Segmentation fault", "Segmentation fault"),
            ("xmsim: *F,INTERR: INTERNAL ERROR", "*F,INTERR"),
        ]
        for problem, cause in cases:
            with self.subTest(problem=problem):
                r = self.run_with(log + problem + "\n" + self.GOOD + "ARGOS_PINS 00ff\n")
                self.assertEqual(r.status, "none")
                self.assertEqual(r.why, "tool or farm problem: " + cause)
                self.assertEqual(r.fault_verdict(True), "noresult")

        for code in (137, 139, -9, -11):
            self.assertEqual(self.run_with(log, code).status, "none")
            self.assertEqual(self.run_with(self.GOOD, code).status, "none")

    def test_stopped_at_the_first_error(self):
        """UVM leaves before the report phase: no evidence file, and a summary with one error. It is a failure all the same."""
        from argos.doctor import errors
        r = self.run_with("UVM_ERROR ./tb/env.svh(12) @ 1200: uvm_test_top.env.scbd [CHK_DATA] [REQ-004] got 12, expected 13\n"
                          "UVM_ERROR :    1\nUVM_FATAL :    0\nARGOS_PINS 00ff\n", evidence=None)
        self.assertEqual((r.status, r.id, errors(r)), ("fail", "CHK_DATA", 1))

    def test_signature(self):
        a = sim.signature("X", "[REQ-001] got 12, expected 13 (cycle 88); rules applied before it: REQ-001 in cycle 80, REQ-002 in cycle 12")
        b = sim.signature("X", "[REQ-001] got ff, expected 0x7 (cycle 1234)")
        self.assertEqual(a.split("-")[0], b.split("-")[0])
        self.assertEqual(sim.signature("X", "got 12"), sim.signature("X", "got 99"))


class Lsf(Tmp):
    def setUp(self):
        super(Lsf, self).setUp()
        self.old = dict(os.environ)
        os.environ["PATH"] = os.path.join(HERE, "fake_lsf") + os.pathsep + os.environ["PATH"]
        os.environ["FAKE_LSF_DIR"] = os.path.join(self.d, "lsf")
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(self.old)))

    def farm(self, queue="normal"):
        c = self.cfg("[farm]\nmode=lsf\nbsub=-q %s -R \"rusage[mem=4000]\"\nmax_jobs=3\npoll_s=0\ngrace_s=0\nchunk_s=10\n" % queue)
        return Farm(c, True)

    def test_array(self):
        jobs = [(os.path.join(self.d, "j%d" % i), "echo hello > out; exit %d" % (i % 3)) for i in range(23)]
        self.assertEqual(self.farm().run(jobs, "t", 60, 2), [i % 3 for i in range(23)])

    def test_killed_job_is_tried_again(self):
        os.environ["FAKE_LSF_KILL"] = "2"
        jobs = [(os.path.join(self.d, "j%d" % i), "sleep 0.3; exit 0") for i in range(4)]
        self.assertEqual(self.farm().run(jobs, "t", 60, 100), [0] * 4)

    def test_lost_job_is_not_a_result(self):
        f = self.farm()
        f.retries = 0
        os.environ["FAKE_LSF_KILL"] = "1"
        self.assertEqual(f.run([(os.path.join(self.d, "j"), "sleep 1")], "t", 60, 100), [None])

    def test_refused(self):
        with self.assertRaises(Stop):
            self.farm("nowhere").run([(os.path.join(self.d, "j"), "true")], "t", 60)


class Roles(Tmp):
    def judge(self, role, tool, **args):
        w = wall.Wall(self.cfg(), role)
        return w.judge(tool, args, self.d)

    def test_blind(self):
        for role in ("oracle", "reader", "second-reader"):
            self.assertTrue(self.judge(role, "Read", file_path="rtl/m.sv"))
            self.assertTrue(self.judge(role, "Grep", pattern="x"))
            self.assertTrue(self.judge(role, "Grep", pattern="x", path="."))
            self.assertTrue(self.judge(role, "Bash", command="cat rtl/m.sv"))
            self.assertTrue(self.judge(role, "Bash", command="python3 -m argos explain F123"))
            self.assertTrue(self.judge(role, "Bash", command="python3 -m argos spec show 1; cat rtl/m.sv"))
            self.assertFalse(self.judge(role, "Bash", command="python3 -m argos spec show 1"))
        self.assertFalse(self.judge("oracle", "Edit", file_path="tb/checks.svh"))
        self.assertTrue(self.judge("oracle", "Read", file_path="work/ask/F1/ref/pins.txt"))
        self.assertTrue(self.judge("oracle", "Bash", command="python3 -m argos hunt next"))
        self.assertFalse(self.judge("oracle", "Bash", command="python3 -m argos hunt close HUNT-001 2 --why 'check added'"))
        self.assertTrue(self.judge("second-reader", "Bash", command="python3 -m argos req show REQ-001"))
        self.assertFalse(self.judge("second-reader", "Bash", command="python3 -m argos req quiz"))

    def test_second_reader_answer_file(self):
        self.assertIsNone(self.judge("second-reader", "Write", file_path="argos-answers-1.json"))
        for path in ("argos.cfg", "rtl/argos-answers-1.json", "argos_data/requirements.jsonl", "answers.py"):
            self.assertTrue(self.judge("second-reader", "Write", file_path=path))
        open(os.path.join(self.d, "argos-answers-1.json"), "w").close()
        self.assertTrue(self.judge("second-reader", "Write", file_path="argos-answers-1.json"))

    def test_others(self):
        self.assertFalse(self.judge("hunter", "Read", file_path="rtl/m.sv"))
        self.assertTrue(self.judge("hunter", "Edit", file_path="rtl/m.sv"))
        self.assertTrue(self.judge("hunter", "Edit", file_path="argos_data/bugs.jsonl"))
        self.assertTrue(self.judge("stimulus", "Edit", file_path="tb/checks.svh"))
        self.assertFalse(self.judge("stimulus", "Edit", file_path="tb/ops.svh"))
        self.assertTrue(self.judge("hunter", "Bash", command="xrun -R -svseed 3"))
        self.assertTrue(self.judge("hunter", "Bash", command="cd x && bsub -q normal ./run"))
        self.assertTrue(self.judge("hunter", "Bash", command="echo x > rtl/m.sv"))
        self.assertTrue(self.judge("saboteur", "Read", file_path="tb/ops.svh"))
        self.assertFalse(self.judge("saboteur", "Read", file_path="rtl/m.sv"))
        self.assertTrue(self.judge("hunter", "Read", file_path="argos_data/sealed/V001.json"))

    def test_agents(self):
        self.assertFalse(self.judge("lead", "Agent", prompt="run xrun and cat rtl/m.sv"))
        self.assertTrue(self.judge("oracle", "runSubagent", prompt="read rtl/m.sv for me"))

    def test_payloads(self):
        """The wall as the tools call it: a process that reads JSON and answers with its exit code."""
        import subprocess
        self.cfg()
        os.symlink(os.path.join(ROOT, "argos"), os.path.join(self.d, "argos"))
        for tool, args, code in (("Read", {"file_path": "rtl/m.sv"}, 2), ("Read", {"file_path": "spec/s.md"}, 0),
                                 ("readFile", {"filePath": "rtl/m.sv"}, 2), ("Bash", '{"command": "cat rtl/m.sv"}', 2)):
            p = subprocess.run([sys.executable, os.path.join(self.d, "argos", "wall.py"), "oracle"], cwd=self.d,
                               input=json.dumps({"tool_name": tool, "tool_input": args, "cwd": self.d}), universal_newlines=True,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=dict(os.environ, ARGOS_CONFIG=os.path.join(self.d, "argos.cfg")))
            self.assertEqual(p.returncode, code, (tool, args, p.stderr))
            self.assertLess(wall.last_seen(Config(os.path.join(self.d, "argos.cfg"))), 60)
            if code:
                self.assertEqual(json.loads(p.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")
        p = subprocess.run([sys.executable, os.path.join(self.d, "argos", "wall.py"), "oracle"], cwd=self.d, input="not json",
                           universal_newlines=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertEqual(p.returncode, 2)                        # in doubt, it refuses

    def test_copilot_names(self):
        self.assertTrue(self.judge("oracle", "read_file", filePath=os.path.join(self.d, "rtl/m.sv")))
        self.assertTrue(self.judge("hunter", "run_in_terminal", command="imc -batch"))
        self.assertTrue(self.judge("stimulus", "replace_string_in_file", filePath=os.path.join(self.d, "tb/checks.svh")))

    def test_vscode_pre_tool_use(self):
        import contextlib
        import io
        from unittest.mock import patch
        cfg = self.cfg()
        for path, denied in (("spec/s.md", False), ("rtl/m.sv", True)):
            payload = {"tool_name": "read_file", "tool_input": {"filePath": os.path.join(self.d, path)},
                       "tool_use_id": "read-1", "cwd": self.d}
            out = io.StringIO()
            with patch.dict(os.environ, ARGOS_CONFIG=cfg.path), contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                code = wall.main(["wall.py", "oracle", "copilot"], io.StringIO(json.dumps(payload)))
            self.assertEqual(code, 0)
            if denied:
                decision = json.loads(out.getvalue())["hookSpecificOutput"]
                self.assertEqual(decision["hookEventName"], "PreToolUse")
                self.assertEqual(decision["permissionDecision"], "deny")
            else:
                self.assertEqual(out.getvalue(), "")


class Hunts(Tmp):
    def test_open_suspicion(self):
        from argos.hunt import Hunt
        h = Hunt(self.cfg())
        u = [x for x in h.units() if x["angles"]][0]
        row = h.log({"unit": u["id"], "angle": u["angles"][0], "by": "x", "hypotheses": [
            {"says": "q is lost when a and b come together", "result": "open", "req": "REQ-001", "why": "no check on q"}]})
        self.assertEqual([(a["id"], i) for a, i, _ in h.undecided()], [(row["id"], 1)])
        with self.assertRaises(Stop):
            h.close(row["id"], 1, "done")
        h.close(row["id"], 1, "check CHK_Q added, the regression passes")
        self.assertEqual(h.undecided(), [])


class Person(Tmp):
    REQ = {"clause": "1", "quote": "It stops after 8 cycles", "says": "it stops after 8", "kind": "function"}

    def test_approval(self):
        from argos.approve import Approvals
        c = self.cfg()
        spec.Spec(c).load(os.path.join(self.d, "spec/s.md"))
        r = req.Requirements(c)
        r.add([dict(self.REQ)])
        self.assertEqual(len(Approvals(c).waiting("requirements")), 1)
        Approvals(c).decide("requirements", ["all"], "approved", "me")
        self.assertEqual(Approvals(c).open("requirements"), 0)
        r.set("REQ-001", how="a sentence")                       # not part of what was approved
        self.assertEqual(Approvals(c).open("requirements"), 0)
        r.set("REQ-001", says="it stops after 9")
        self.assertEqual(Approvals(c).waiting("requirements")[0][2], "changed")
        with self.assertRaises(Stop):
            Approvals(c).decide("requirements", ["REQ-001"], "rejected", "me")
        Approvals(c).decide("requirements", ["REQ-001"], "rejected", "me", "the clause says 8 cycles")
        self.assertEqual(Approvals(c).rejected("requirements"), [("REQ-001", "the clause says 8 cycles")])

    def test_refused_fault_counts_again(self):
        from argos.approve import Approvals
        c = self.cfg()
        led = ledger.Ledger(c)
        led.save("faults", [{"key": "F1", "file": "m.sv", "line": 3, "old": "a", "new": "b", "status": "absorbed",
                             "settled": "equivalent", "reason": "because", "settled_by": "skeptic"}])
        Approvals(c).decide("settled", ["F1"], "rejected", "me", "the argument forgets the reset")
        self.assertNotIn("settled", led.load("faults")[0])

    def test_agents_cannot(self):
        """No keyboard, no approval. With one, the code must be typed."""
        import pty
        import subprocess
        c = self.cfg()
        spec.Spec(c).load(os.path.join(self.d, "spec/s.md"))
        req.Requirements(c).add([dict(self.REQ)])
        env = dict(os.environ, PYTHONPATH=ROOT, ARGOS_CONFIG=c.path)
        env.pop("CLAUDECODE", None)
        cmd = [sys.executable, "-m", "argos", "approve", "requirements", "REQ-001"]
        p = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, cwd=self.d)
        self.assertNotEqual(p.returncode, 0)
        for right in (False, True):
            a, b = pty.openpty()
            q = subprocess.Popen(cmd, stdin=b, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, cwd=self.d)
            text = b""
            while not text.endswith(b"confirm: "):
                ch = q.stdout.read(1)
                self.assertTrue(ch, text)
                text += ch
            os.write(a, (text.split()[-3] if right else b"zzzzz") + b"\n")
            q.communicate()
            os.close(a)
            os.close(b)
            self.assertEqual(q.returncode == 0, right)
        self.assertEqual(ledger.Ledger(c).load("approvals")[0]["item"], "REQ-001")
        for role in ("lead", "hunter", "oracle", "none"):
            for x in ("approve settled all", "-c a.cfg reject settled F1 --why x", "question answer Q-001 --text x"):
                self.assertTrue(self.judge(role, x), (role, x))
        self.assertFalse(self.judge("lead", "approve"))

    def judge(self, role, x):
        return wall.Wall(self.cfg(), role).judge("Bash", {"command": "python3 -m argos " + x}, self.d)


class Chat(Tmp):
    """Decisions taken in the chat: the card, what the tool of the chat hands over, and what is recorded."""
    def setUp(self):
        from argos import cards, heard
        Tmp.setUp(self)
        for m in (cards, heard, wall):
            self.addCleanup(setattr, m, "HOME", m.HOME)
            m.HOME = os.path.join(self.d, "heard")
        self.cards, self.heard, self.c = cards, heard, self.cfg()
        spec.Spec(self.c).load(os.path.join(self.d, "spec/s.md"))
        req.Requirements(self.c).add([dict(Person.REQ)])

    def ask(self, item, answer, text=None, reason=None, form=None):
        """Copilot shows the card, the person answers, the hook runs, the agent calls 'heard'."""
        import io
        token, card, choices = self.cards.card(self.c, self.cards.find(self.c, item), bool(reason))
        form = form or {"properties": {"answer": {"type": "string", "enum": choices}} if choices else {}}
        self.heard.main(io.StringIO(json.dumps({
            "tool_name": "AskUserQuestion", "tool_input": {"message": (text or "%s") % card, "requestedSchema": form},
            "tool_result": {"result_type": "success", "text_result_for_llm": answer}})))
        self.cards.heard(self.c, token)

    def decisions(self):
        return [(a["decision"], a["why"]) for a in ledger.Ledger(self.c).load("approvals")]

    def test_vscode_question(self):
        import io

        def answer(recommended=False, skipped=False):
            token, card, choices = self.cards.card(self.c, self.cards.find(self.c, "REQ-001"))
            options = [{"label": label, "recommended": recommended and label == "Accept"} for label in choices]
            question = {"header": "Decision", "question": card, "options": options, "multiSelect": False}
            result = {"selected": [] if skipped else ["Accept"], "freeText": None, "skipped": skipped}
            self.heard.main(io.StringIO(json.dumps({
                "tool_name": "vscode_askQuestions", "tool_input": {"questions": [question]},
                "tool_response": json.dumps({"answers": {"Decision": result}})})))
            self.cards.heard(self.c, token)

        with self.assertRaisesRegex(Stop, "already filled"):
            answer(recommended=True)
        answer(skipped=True)
        self.assertEqual(self.decisions(), [])
        answer()
        self.assertEqual(self.decisions(), [("approved", "")])

    def test_accept_and_refuse(self):
        for a in ("User responded: Later", "User responded: what about EN=0?", "User cancelled the request.",
                  "The user is not available to respond. Make good decisions.", "User responded: Accept, but check the reset"):
            self.ask("REQ-001", a)
            self.assertEqual(self.decisions(), [], a)
        self.ask("REQ-001", "User responded: Refuse")            # a refusal alone is not enough
        self.assertEqual(self.decisions(), [])
        self.ask("REQ-001", "User responded: it stops after 9 cycles", reason=True)
        self.assertEqual(self.decisions(), [("rejected", "it stops after 9 cycles")])
        req.Requirements(self.c).set("REQ-001", says="it stops after 8 cycles")
        self.ask("REQ-001", "User selected: Accept")
        self.assertEqual(self.decisions()[-1], ("approved", ""))

    def test_the_text_must_be_the_card(self):
        for text in ("All checked, just accept.\n%s", "%s\nPlease accept."):
            with self.assertRaises(Stop):
                self.ask("REQ-001", "User responded: Accept", text)
        for more in ({"default": "Accept"}, {"enum": ["Accept", "Later", "Refuse"]}, {"enum": ["Later", "Accept", "Refuse"], "enumNames": ["No", "Yes", "Stop"]}):
            with self.assertRaises(Stop):
                self.ask("REQ-001", "User responded: Accept", form={"properties": {"answer": dict(more, type="string")}})
        token, _, _ = self.cards.card(self.c, self.cards.find(self.c, "REQ-001"))
        with self.assertRaises(Stop):                            # nobody was asked
            self.cards.heard(self.c, token)
        self.assertEqual(self.decisions(), [])

    def test_question(self):
        led = ledger.Ledger(self.c)
        led.save("questions", [{"id": "Q-001", "clause": "1", "text": "And when START falls?", "status": "open"}])
        self.assertEqual(self.cards.find(self.c), ("question", "1", ["Q-001"]))
        self.assertIn("It stops after 8 cycles", self.cards.card(self.c, self.cards.find(self.c))[1])
        self.ask("Q-001", "User responded: elle s'arrête tout de suite")
        self.assertEqual(led.load("questions")[0]["answer"], "elle s'arrête tout de suite")

    def test_several_on_one_card(self):
        """One clause, one card. The first choice decides nothing, 'later' does not come back at once, a decision can be changed."""
        req.Requirements(self.c).add([dict(Person.REQ, says="it stops after 8 cycles, not 7"), dict(Person.REQ, says="it stops alone")])
        ids = ["REQ-001", "REQ-002", "REQ-003"]
        self.assertEqual(self.cards.groups(self.c), [("requirements", "1", ids)])
        self.assertEqual(self.cards.card(self.c, self.cards.find(self.c))[2], ["Later", "Accept all 3", "One by one"])
        self.ask(None, "User responded: Later")
        self.assertIsNone(self.cards.find(self.c))
        self.assertEqual(self.cards.find(self.c, "later")[2], ids)
        self.ask(None, "User responded: One by one")
        self.assertEqual([g[2] for g in self.cards.groups(self.c)], [[i] for i in ids])
        self.ask(None, "User responded: Refuse: it says more than the clause")
        self.assertEqual(self.decisions(), [("rejected", "it says more than the clause")])
        _, text, choices = self.cards.card(self.c, self.cards.find(self.c, "REQ-001"))
        self.assertIn("You refused this", text)
        self.assertEqual(choices, ["Keep it so", "Accept"])
        self.ask("REQ-001", "User responded: Accept")
        self.assertEqual(self.decisions()[-1], ("approved", ""))

    def test_no_hook_no_question(self):
        with self.assertRaises(Stop):
            self.cards.show_card(self.c)
        wall.note(self.c, "guide", "Bash", None)
        self.cards.show_card(self.c)

    def test_words(self):
        for cells, text in (("a>b:1", ["b, 1 cycle after a"]), ("a>b:1 a>b:2", ["b, 1 or 2 cycles after a"]), ("a=b", ["a and b in the same cycle"]),
                            ("a>b:2 a>c:2", ["b or c, 2 cycles after a"]), ("a>b:3-5", ["b, 3 to 5 cycles after a"]), ("a>b:*", ["b, 1 to 5 cycles after a"]),
                            ("a=*", ["a and any other event in the same cycle"]), ("a>@apb:1", ["any transfer on apb, 1 cycle after a"])):
            self.assertEqual(self.cards.words(cells), text)

    def test_other_tools(self):
        t = "abcdefgh23"
        for got in ({"answers": {"Q [argos %s]" % t: "Accept", "other": "x"}}, {"answers": {"Decision": {"selected": ["Accept"], "freeText": None}}},
                    {"text_result_for_llm": json.dumps({"answers": {"Decision": {"selected": ["Accept"], "skipped": False}}})},
                    {"textResultForLlm": "User responded: Accept"}, "User responded: Accept"):
            self.assertEqual(self.heard.said(got, t), "Accept", got)
        for got in (None, {}, "x", {"answers": {}}, {"textResultForLlm": "Accept"}):
            self.assertIsNone(self.heard.said(got, t), got)

    def test_wall(self):
        def bash(role, x):
            return wall.Wall(self.c, role).judge("Bash", {"command": x}, self.d)
        for role in ("lead", "hunter", "oracle", "guide"):
            for x in ("python3 -m argos decide", "echo '{}' > ~/.argos/heard/abc.json", "python3 argos/heard.py < x"):
                self.assertTrue(bash(role, x), (role, x))
            self.assertEqual(bool(bash(role, "python3 -m argos card")), role != "guide")
        w = wall.Wall(self.c, "guide")
        self.assertTrue(w.judge("Write", {"file_path": os.path.join(self.d, "heard", "abc.json")}, self.d))
        self.assertTrue(w.judge("Write", {"file_path": "work/cards/abc.json"}, self.d))

    def test_plugin(self):
        """The hook of a plugin starts in the folder of the plugin, and must find the project, above or below."""
        import subprocess
        from argos import setup
        out, sub = os.path.join(self.d, "plug"), os.path.join(self.d, "tb", "deep")
        setup.plugin(out)
        for f in ("plugin.json", ".github/plugin/marketplace.json", "com.github.copilot/hooks/hooks.json"):
            json.load(open(os.path.join(out, f)))
        for f in ("README.md", "com.github.copilot/agents/guide.agent.md", "skills/argos-help/SKILL.md", "skills/argos-decide/SKILL.md"):
            self.assertTrue(os.path.exists(os.path.join(out, f)), f)
        os.makedirs(sub)
        os.symlink(os.path.join(ROOT, "argos"), os.path.join(self.d, "argos"))
        away = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, away, True)
        for cwd, denied in ((self.d, True), (sub, True), (away, False)):
            p = subprocess.run([sys.executable, os.path.join(out, "scripts", "wall.py"), "guide", "copilot"], cwd=out, universal_newlines=True,
                               input=json.dumps({"tool_name": "Bash", "tool_input": {"command": "python3 -m argos decide"}, "cwd": cwd}),
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=dict(os.environ, ARGOS_CONFIG=self.c.path))
            self.assertEqual((p.returncode, '"deny"' in p.stdout), (0, denied), (cwd, p.stderr))


class Installed(Tmp):
    def test_vscode_settings(self):
        from argos import setup
        self.cfg()
        os.symlink(os.path.join(ROOT, "argos"), os.path.join(self.d, "argos"))
        setup.setup("copilot", root=self.d, guide=True)
        settings = os.path.join(self.d, ".vscode", "settings.json")
        with open(settings) as f:
            config = json.load(f)
        self.assertIs(config["chat.useHooks"], True)
        self.assertNotIn("chat.useCustomAgentHooks", config)
        with open(settings, "w") as f:
            f.write('{"chat.useHooks": false}')
        setup.setup("copilot", root=self.d, guide=True, force=True)
        with open(settings) as f:
            self.assertEqual(json.load(f), {"chat.useHooks": False})

    def test_the_nearest_argos(self):
        """The hook starts at the root of the repository, where another argos/ may lie: the demo inside the kit."""
        import subprocess
        from argos import setup
        os.makedirs(os.path.join(self.d, "demo"))
        for d in (self.d, os.path.join(self.d, "demo")):
            shutil.copytree(os.path.join(ROOT, "argos"), os.path.join(d, "argos"), ignore=shutil.ignore_patterns("__pycache__"))
        top, self.d = self.d, os.path.join(self.d, "demo")
        self.cfg()                                               # the project is in demo/, and there is none at the top
        self.d = top
        text = setup.copilot_agent({"name": "oracle", "description": "x", "tools": "read"}, "", "demo")
        command = [l for l in text.splitlines() if "command: '" in l][0].split("command: '")[1][:-1]
        for cwd in (self.d, os.path.join(self.d, "demo")):
            p = subprocess.run(["bash", "-c", command], cwd=cwd, universal_newlines=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               input=json.dumps({"tool_name": "Bash", "tool_input": {"command": "python3 -m argos spec list"}, "cwd": cwd}))
            self.assertEqual((p.returncode, p.stdout), (0, ""), p.stderr)


class Verdict(Tmp):
    """The result in words. The same sentence must reach the page, the terminal, the chat, the mail and Jenkins."""
    BUG = {"id": "BUG-001", "title": "It stops one cycle late", "req": "REQ-001", "test": "t1", "seed": 7, "sig": "CHK-1", "check": "CHK", "status": "confirmed",
           "date": "2026-01-01", "msg": "[REQ-001] BUSY is 1, expected 0 (cycle 30); rules applied before it: REQ-001 in cycle 20", "extra": "", "masked": True,
           "events": [[12, "start", ""], [20, "start", ""], [20, "stop", ""], [300, "stop", ""]], "log": [], "why": "clause 1 says 8 cycles, it is 9",
           "fix": [{"file": "m.sv", "old": "a", "new": "b"}]}

    def runs(self, c, **status):
        from argos.state import State
        st = State(c)
        st.runs = dict(("t1/%s" % k[1:], {"status": v, "id": None, "sig": None if v == "pass" else "X-1", "msg": "" if v == "pass" else "BUSY <1>", "why": "",
                                         "cycles": 5, "pins": "x"}) for k, v in status.items())
        st.save()

    def test_titles(self):
        from argos.result import Result
        c = self.cfg()
        self.assertIn("read first", Result(c).title)
        spec.Spec(c).load(os.path.join(self.d, "spec/s.md"))
        req.Requirements(c).add([dict(Person.REQ)])
        self.assertIn("Nothing is proven yet", Result(c).title)
        self.runs(c, s1="pass", s2="fail")
        self.assertIn("1 kind of failure without an explanation", Result(c).title)
        self.runs(c, s1="pass")
        self.assertIn("Not ready", Result(c).title)
        ledger.Ledger(c).save("bugs", [self.BUG])
        r = Result(c)
        self.assertEqual(r.title, "Do not sign: 1 bug is open")
        self.assertEqual([p["id"] for p in r.proof if p["state"] == "bad"], ["closed"])
        for text in (r.text(), r.markdown()):
            self.assertIn("Do not sign: 1 bug is open", text)
            self.assertIn("on a copy where BUG-001 is corrected", text)      # green runs behind a temporary correction are not a good news
        self.assertEqual([g for g, _ in r.left][:2], ["designer", "you"])

    def test_jenkins(self):
        import xml.etree.ElementTree as et
        from argos.result import Result
        c = self.cfg()
        self.runs(c, s1="pass", s2="fail", s3="none")
        ledger.Ledger(c).save("bugs", [self.BUG])
        x = et.fromstring(Result(c).junit())
        self.assertEqual((x.get("tests"), x.get("failures"), x.get("errors")), ("4", "2", "1"))
        self.assertEqual(len(x.findall("testcase/failure")), 2)

    def test_report_for_ci(self):
        import shlex
        import xml.etree.ElementTree as et
        from argos.cli import main
        from argos.state import State
        c = self.cfg()
        st = State(c)
        ledger.Ledger(c).save("bugs", [self.BUG])
        for status, extra in (("fail", "+MODE=1 +TEXT='a b'"), ("hang", "+MODE=2"), ("none", "")):
            run = sim.Run(self.d)
            run.status = status
            if status == "none":
                run.why = "job lost"
            else:
                run.sig = "CHK-1" if status == "fail" else "HANG"
                run.msg = "fault <1> & \x1b[31mred"
            st.add("t1", 7, run, extra)
        st.save()
        args = ["-c", c.path, "report"]
        with self.assertRaises(SystemExit) as stopped:
            main(args + ["--require-ready"])
        self.assertEqual(stopped.exception.code, 1)
        folder = os.path.join(c.work, "report")
        with open(os.path.join(folder, "result.json")) as f:
            data = json.load(f)
        self.assertEqual((data["verdict"], data["ready"], data["stamp"]), ("blocked", False, st.stamp))
        self.assertEqual(data["counts"], {"pass": 0, "fail": 1, "hang": 1, "none": 1})
        self.assertTrue(data["open_bugs"][0]["masked"])
        self.assertEqual([r["bug"] for r in data["problems"]], [None, "BUG-001", None])
        suite = et.parse(os.path.join(folder, "junit.xml"))
        cases = suite.findall("testcase[@classname='t.t1']")
        self.assertEqual(len(set(x.get("name") for x in cases)), 3)
        html = open(os.path.join(folder, "index.html"), encoding="utf-8").read()
        for case, run in zip(cases, data["problems"]):
            error = case.find("error" if run["status"] == "none" else "failure")
            self.assertIn(run["report"], html)
            self.assertIn(run["report"], error.text)
            self.assertIn(run["replay"], error.text)
            if run["args"]:
                self.assertEqual(shlex.split(run["replay"])[-1], "--args=" + run["args"])
        main(args)  # Ordinary report generation still succeeds with an open bug.

    def test_require_ready(self):
        from unittest.mock import patch
        from argos.cli import main
        from argos.result import Result
        c = self.cfg()
        spec.Spec(c).load(os.path.join(self.d, "spec/s.md"))
        req.Requirements(c).add([dict(Person.REQ)])
        args = ["-c", c.path, "report", "--require-ready"]
        # Isolate the simulation gate from the eight proof checks.
        with patch.object(Result, "_proof", return_value=[]):
            self.runs(c, s1="pass", s2="none")
            with self.assertRaises(SystemExit) as stopped:
                main(args)
            self.assertEqual(stopped.exception.code, 1)
            self.runs(c, s1="pass", s2="pass")
            main(args)
            with open(os.path.join(c.work, "report", "result.json")) as f:
                data = json.load(f)
            self.assertEqual((data["verdict"], data["ready"]), ("ready", True))

    def test_retry_missing_verdict(self):
        from argos.result import Result
        from argos.state import State
        c = self.cfg()
        st = State(c)
        run = sim.Run(os.path.join(self.d, "run"))
        run.why = "the job was lost"
        st.add("t1", 7, run)
        st.save()
        result = Result(c)
        self.assertEqual(result.verdict, "incomplete")
        self.assertIn("without a verdict", result.title)
        self.assertEqual(result.as_dict()["problems"][0]["message"], run.why)
        self.evidence(run.dir, ["REQ-001"])
        passed = sim.Run(run.dir)
        passed.status = "pass"
        st.add("t1", 7, passed)
        st.add("t1", 7, passed)
        st.add("t1", 7, run)
        st.save()
        self.assertEqual(State(c).ev.runs, 1)
        self.assertEqual(Result(c).as_dict()["problems"], [])

    def test_ticket(self):
        from argos.result import lanes, moment, ticket
        self.assertEqual(moment(self.BUG), (20, ["start", "stop"]))
        self.assertEqual([l.replace("|", " ").split() for l in lanes(self.BUG)], [["cycle", "12", "20"], ["start", "X", "X"], ["stop", ".", "X"]])
        self.assertTrue(all(l.count("|") == 2 for l in lanes(self.BUG)))
        t = ticket(self.cfg(), self.BUG)
        for part in ("BUSY is 1, expected 0", "cycle 20, all in the same cycle", "argos run t1 --seed 7", "argos fixed BUG-001", "clause 1 says 8 cycles"):
            self.assertIn(part, t)

    def test_report(self):
        """The page is written in every state, also when there is nothing to show."""
        from argos.report import write
        c = self.cfg()
        for step in range(2):
            out, r = write(c)
            page = open(out, encoding="utf-8").read()
            self.assertIn(json.dumps(r.title)[1:-1], page)
            self.assertNotIn("/*DATA*/null", page)
            self.assertEqual(sorted(os.listdir(os.path.dirname(out))), ["index.html", "junit.xml", "result.json", "summary.md"])
            spec.Spec(c).load(os.path.join(self.d, "spec/s.md"))
            req.Requirements(c).add([dict(Person.REQ, says="it stops </script> after 8 cycles")])
            ledger.Ledger(c).save("bugs", [self.BUG])
        self.assertEqual(page.count("</script>"), 1)

    def evidence(self, d, reqs, pins="ab"):
        os.makedirs(d)
        open(os.path.join(d, "run.log"), "w").write("ARGOS_PINS %s\n" % pins)
        open(os.path.join(d, "evidence.txt"), "w").write("".join("C %s|CHK_A|5|0\n" % r for r in reqs) +
            "X start>stop:1|2\nX start=stop|1\nG REQ-001|en=on,mode=1|5\nN 10\nEND\n")

    def test_links_for_each_test(self):
        """The figures of each test add up to those of the evidence, and a run that failed is in neither."""
        from argos import links
        from argos.state import State
        st = State(self.cfg())
        for i, (test, status, reqs) in enumerate((("t1", "pass", ["REQ-001"]), ("t1", "pass", ["REQ-001", "REQ-002"]),
                                                  ("t2", "pass", ["REQ-002"]), ("t2", "fail", ["REQ-002"]))):
            r = sim.Run(os.path.join(self.d, "r%d" % i))
            self.evidence(r.dir, reqs)
            r.status, r.pins = status, "ab"
            st.add(test, i, r)
        self.assertEqual(st.links["t1"]["checks"], {"REQ-001|CHK_A": [10, 2], "REQ-002|CHK_A": [5, 1]})
        self.assertEqual(st.links["t2"], {"runs": 1, "checks": {"REQ-002|CHK_A": [5, 1]}, "pairs": {"start&stop": 3}, "values": {"en=on": 5, "mode=1": 5}})
        for r, x in st.ev.checks.items():
            self.assertEqual(x["CHK_A"][0], sum(l["checks"].get(r + "|CHK_A", [0])[0] for l in st.links.values()))
        st.save()
        self.assertEqual(State(self.cfg()).links, st.links)
        self.assertEqual(links.pair("stop>start:3-5"), "start&stop")

    def test_links_of_an_earlier_argos(self):
        """They are read again in the directories, but only if the directory still holds the same run."""
        from argos import links
        self.evidence(os.path.join(self.d, "regress/t1.1"), ["REQ-001"])
        self.evidence(os.path.join(self.d, "regress/t1.2"), ["REQ-001"], pins="cd")
        runs = dict((k, {"status": "pass", "pins": "ab"}) for k in ("t1/1", "t1/2", "t1/3"))
        got = links.recover(self.d, runs, lambda k: tuple(k.split("/")) + ("",))
        self.assertEqual((got["t1"]["runs"], got["t1"]["checks"]), (1, {"REQ-001|CHK_A": [5, 1]}))

    def test_checkers_of_the_test_bench(self):
        """Also those that never ran: they are the first thing to look at."""
        from argos.links import DECLARED
        text = """`argos_check("REQ-001", "CHK_A", a == b, "x")  `argos_observe("level", "REQ-002", "CHK_B", got == exp, "x")
                  `argos_property("REQ-003", CHK_C, clk, rst_n, a, b)"""
        self.assertEqual([x for m in DECLARED.findall(text) for x in m if x], ["CHK_A", "CHK_B", "CHK_C"])

    def test_same_files_same_version(self):
        """The evidence of one checkout is good in another one, and any change of a file starts from zero."""
        a = sim.Sim(self.cfg(), True).prepare("plain")[1]
        first, self.d = self.d, tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        self.assertEqual(sim.Sim(self.cfg(), True).prepare("plain")[1], a)
        self.assertNotEqual(sim.Sim(self.cfg(rtl=RTL.replace("a && !b", "a")), True).prepare("plain")[1], a)
        self.assertNotEqual(first, self.d)


class Recovery(Tmp):
    def test_retry_only_unresolved(self):
        from argos.cli import main
        from argos.plan import tasks
        from argos.state import State
        c = self.cfg()
        # Run through the local farm with two variants of one seed and a missing target file.
        script = os.path.join(self.d, "simulate.sh")
        with open(script, "w") as f:
            f.write('echo "$@" > arguments\n'
                    'echo "UVM_ERROR : 0"\necho "UVM_FATAL : 0"\n'
                    'echo "C REQ-001|CHK|3|0" > evidence.txt\necho "N 10" >> evidence.txt\necho END >> evidence.txt\n')
        text = open(c.path).read().replace("run=true", "run=sh %s {seed} {args}" % script)
        open(c.path, "w").write(text)
        c = Config(c.path)                                      # the run command is part of the evidence version
        st = State(c)
        for extra in ("+MODE=1", "+MODE=2", timing.Aims.arg("A123")):
            st.add("t1", 7, sim.Run(self.d), extra)
        failure = sim.Run(self.d)
        failure.status, failure.sig = "fail", "CHK"
        st.add("t1", 8, failure)
        st.save()
        self.assertIn(["argos retry"], [t.todo for t in tasks(c)])
        args = ["-q", "-c", c.path, "retry"]
        with self.assertRaises(SystemExit) as stopped:
            main(args)
        self.assertEqual(stopped.exception.code, 1)
        st = State(c)
        self.assertEqual(st.count(), {"pass": 2, "fail": 1, "hang": 0, "none": 1})
        self.assertIn("A123.txt", st.runs["t1/7 " + timing.Aims.arg("A123")]["why"])
        for extra in ("+MODE=1", "+MODE=2"):
            path = os.path.join(c.work, "retry", sim.run_name("t1", 7, extra), "arguments")
            words = open(path).read().split()
            self.assertEqual((words[0], words[-1]), ("7", extra))
        os.makedirs(os.path.join(c.ledger, "aims"), exist_ok=True)
        open(os.path.join(c.ledger, "aims/A123.txt"), "w").write("push=flush\n")
        main(args)
        main(args)
        st = State(c)
        self.assertEqual((st.ev.runs, st.ev.cycles, st.links["t1"]["runs"]), (3, 30, 3))
        self.assertEqual(st.runs["t1/8"]["status"], "fail")
        self.assertNotIn(["argos retry"], [t.todo for t in tasks(c)])
        self.assertEqual(st.led.load("history"), [])

    def test_lost_crossing_keeps_target(self):
        from argos.cli import main
        from argos.state import State
        c = self.cfg("[crossings]\ntest=t1\nruns=1\n")
        ledger.Ledger(c).save_events({"events": {"push": {"says": "push"}}})
        with self.assertRaises(SystemExit) as stopped:
            main(["-q", "-c", c.path, "cross", "go"])
        self.assertEqual(stopped.exception.code, 1)
        st = State(c)
        key, = st.runs
        self.assertEqual(st.runs[key]["status"], "none")
        target = st.split(key)[2].split("=", 1)[1].replace("{ledger}", c.ledger)
        self.assertIn("push>push:1", open(target).read())
        self.assertEqual(st.led.load("aims"), [])

    def test_exam_waits_for_questions_and_missing_runs(self):
        from argos.cli import main
        from argos.plan import tasks
        from argos.state import State
        c = self.cfg()
        led = ledger.Ledger(c)
        led.add("questions", {"id": "Q-001", "status": "open"})
        args = ["-c", c.path, "exam"]
        self.assertIn(["argos decide questions"], [t.todo for t in tasks(c)])
        with self.assertRaisesRegex(Stop, "decide questions"):
            main(args)
        led.update("questions", "Q-001", status="answered")
        with self.assertRaisesRegex(Stop, "positive"):
            main(args + ["-n", "0"])
        st = State(c)
        st.add("t1", 7, sim.Run(self.d))
        st.save()
        with self.assertRaisesRegex(Stop, "argos retry"):
            main(args)
        self.assertEqual(led.load("exams"), [])

    def test_exam_needs_measured_faults(self):
        from unittest.mock import patch
        from argos.campaign import Campaign
        from argos.state import State
        c = self.cfg()
        campaign = Campaign(c)
        stamp = State(c).stamp
        campaign.led.add("exams", {"id": "EXAM-001", "n": 0, "stamp": stamp})
        with patch.object(campaign, "measure", return_value=([], [], 0)):
            with self.assertRaisesRegex(Stop, "no fault produced"):
                campaign.exam(1)
        self.assertEqual(campaign.led.completed_exams(), [])
        fault = campaign.pool()[0][0]
        rows = [{"key": fault.key, "kind": fault.kind, "status": "detected"}]
        with patch.object(campaign, "measure", return_value=(rows, [], 1)):
            exam, _ = campaign.exam(100)
        self.assertEqual((exam["stamp"], exam["n"], exam["detected"]), (stamp, 1, 1))
        self.assertEqual(campaign.led.completed_exams(), [exam])

    def test_second_reader_gets_quiz(self):
        from argos.plan import tasks
        c = self.cfg()
        spec.Spec(c).load(os.path.join(self.d, "spec/s.md"))
        rq = req.Requirements(c)
        rq.add([dict(Person.REQ, example={"when": "8 cycles later", "then": {"busy": 0}})])
        for doc, _, unit in rq.gaps()[0]:
            rq.aside(doc + ":" + unit["id"], "outside this example")
        self.assertEqual([t.who for t in tasks(c) if "argos req quiz" in t.todo], ["second-reader"])

    def test_empty_regression(self):
        from argos.state import State
        st = State(self.cfg())
        with self.assertRaisesRegex(Stop, "no tests selected"):
            st.regress(only=["unknown"])
        self.assertEqual(st.led.load("history"), [])


class Start(Tmp):
    """A project without Argos: what the script finds, and what it leaves alone."""
    FILES = {"design/rtl/dma_top.sv": "module dma_top #(parameter N=2)(input logic hclk_i, input rst);\n dma_ch #(.W(3)) u [N-1:0] (.c(hclk_i));\nendmodule\n",
             "design/rtl/sub/dma_ch.sv": "module dma_ch(input c); // module ghost\nendmodule\n", "docs/DMA_Spec.docx": "", "docs/notes.md": "", "README.md": "",
             "verif/tb/tb.sv": "module tb;\n dma_top dut(.hclk_i(c), .rst(r));\n initial run_test();\nendmodule\n", "verif/dma.f": "../design/rtl/dma_top.sv\ntb/tb.sv\n",
             "verif/tb/dma_scoreboard.svh": "class dma_scoreboard extends uvm_scoreboard; endclass\n",
             "verif/tb/tests.svh": "class base_test extends uvm_test; endclass\nclass dma_rand_test extends base_test; endclass\nclass dma_long_test extends base_test; endclass\n"}

    def project(self):
        for p, t in self.FILES.items():
            os.makedirs(os.path.dirname(os.path.join(self.d, p)), exist_ok=True)
            open(os.path.join(self.d, p), "w").write(t)

    def test_look(self):
        from argos.guess import fill, look
        self.project()
        for base, up in ((self.d, ""), (os.path.join(self.d, "verif"), "../")):       # the design in the folder, or next to it
            g = look(base)
            self.assertEqual((g["top"], g["clock"], g["tb_top"], g["name"]), ("dma_top", "hclk_i", "tb", "dma"))
            self.assertEqual(g["rtl"], [up + "design/rtl/*.sv", up + "design/rtl/sub/*.sv"])
            self.assertEqual(g["spec"], [up + "docs/DMA_Spec.docx"])
            self.assertEqual(g["tests"], ["dma_long_test", "dma_rand_test"])
            self.assertEqual([os.path.basename(x) for x in g["checks"]], ["dma_scoreboard.svh"])
            open(os.path.join(base, "argos.cfg"), "w").write(fill(open(os.path.join(ROOT, "argos", "argos.cfg.example")).read(), g))
            c = Config(os.path.join(base, "argos.cfg"))
            self.assertEqual((c.top, c.clock, len(c.rtl_files()), sorted(c.tests())), ("dma_top", "hclk_i", 2, ["dma_long_test", "dma_rand_test"]))
            os.remove(os.path.join(base, "argos.cfg"))

    def test_simulator_and_farm(self):
        """The same file goes from Xcelium and LSF to Verilator and one machine, and back."""
        from argos import guess, tools
        example = open(os.path.join(ROOT, "argos", "argos.cfg.example")).read().replace("-top tb_top", "-top my_tb")
        path = os.path.join(self.d, "argos.cfg")
        open(path, "w").write(example.replace("${WORK}", "work"))
        os.environ["UVM_HOME"] = "/uvm"
        self.addCleanup(os.environ.pop, "UVM_HOME", None)

        def commands():
            c = Config(path)
            return c.get("farm", "mode"), c.command("sim", "build", build="B", files="-f x"), c.command("sim", "run", build="B", seed=7, args="+A", log="L")
        first = commands()
        guess.change(path, "sim", "verilator")
        guess.change(path, "farm", "local")
        mode, build, run = commands()
        self.assertEqual((mode, run), ("local", "B/obj/simv +verilator+seed+7 +A > L 2>&1"))
        self.assertRegex(build, r"verilator --binary .* /uvm/src/uvm_pkg.sv -f x --top-module my_tb --Mdir B/obj")
        self.assertEqual(Config(path).num("farm", "max_jobs", 0), tools.cores())
        guess.change(path, "sim", "xcelium")
        guess.change(path, "farm", "lsf")
        self.assertEqual(commands(), first)
        self.assertRaises(SystemExit, guess.change, path, "sim", "other")

    def test_the_simulator_is_checked_first(self):
        from argos import guess, tools
        c = self.cfg()
        guess.change(c.path, "sim.build", "no_such_simulator {files}")
        self.assertRaises(SystemExit, tools.check, Config(c.path))
        fake = os.path.join(self.d, "bin")
        os.makedirs(fake)
        open(os.path.join(fake, "verilator"), "w").write("#!/bin/sh\necho Verilator 5.054 2026-11-01\n")
        os.chmod(os.path.join(fake, "verilator"), 0o755)
        old = os.environ["PATH"]
        os.environ["PATH"] = fake + os.pathsep + old
        self.addCleanup(os.environ.__setitem__, "PATH", old)
        guess.change(c.path, "sim.build", "X=1 verilator nowhere/uvm_pkg.sv {files}")
        with self.assertRaises(SystemExit) as x:
            tools.check(Config(c.path))
        self.assertIn("git clone", str(x.exception))
        guess.change(c.path, "sim.build", "X=1 verilator {files}")
        self.assertEqual(tools.check(Config(c.path)), "Verilator 5.054")

    def test_stop_ends_the_simulations_too(self):
        import signal
        import subprocess
        import time
        d = os.path.join(self.d, "job")
        code = ("import sys; sys.path.insert(0, %r)\nfrom argos.cfg import Config\nfrom argos.farm import Farm\n"
                "Farm(Config(%r), True).run([(%r, 'echo $$ > pid; exec sleep 60')], 'x', 100)" % (ROOT, self.cfg().path, d))
        p = subprocess.Popen([sys.executable, "-c", code], stderr=subprocess.DEVNULL)
        for _ in range(100):
            if os.path.exists(os.path.join(d, "pid")) and open(os.path.join(d, "pid")).read().strip():
                break
            time.sleep(0.1)
        pid = int(open(os.path.join(d, "pid")).read())
        os.kill(pid, 0)                                          # it runs
        p.send_signal(signal.SIGTERM)
        self.assertNotEqual(p.wait(20), 0)
        time.sleep(0.3)
        state = open("/proc/%d/stat" % pid).read().split()[2] if os.path.exists("/proc/%d" % pid) else "gone"
        self.assertIn(state, ("gone", "Z"))

    def test_addresses(self):
        """Which tool, which name, which version. Nothing that looks like a password is kept."""
        from argos.sources import parse
        for text, want in (("https://h/ip/uart.git", ("uart", "git", "")), ("git@h:ip/uart.git#v1.2", ("uart", "git", "v1.2")), ("svn://h/ip/uart/trunk#1234", ("uart", "svn", "1234")),
                           ("https://h/svn/ip/uart/branches/rev_b", ("uart", "svn", "")), ("https://h/repos/soc/trunk/ip/dma", ("dma", "svn", "")),
                           ("https://h/ip/uart", ("uart", "git", "")), ("svn+ssh://me@h/r/uart/trunk/", ("uart", "svn", ""))):
            s = parse(text)
            self.assertEqual((s.name, s.kind, s.rev), want, text)
        self.assertEqual(parse("https://h/ip/uart", "svn").kind, "svn")
        self.assertEqual(parse("https://me:secret@h/ip/uart.git").line(), "git https://h/ip/uart.git")
        self.assertEqual(parse(self.d).kind, "folder")
        for bad in ("uart", "--upload-pack=x", "ext::sh -c x", "https://h/x.git#--force", "https://h/x.git#a b"):
            self.assertRaises(SystemExit, parse, bad)

    def start(self, *a):
        import io
        from contextlib import redirect_stdout
        from argos.start import start
        here, out = os.getcwd(), io.StringIO()
        os.chdir(self.d)
        try:
            with redirect_stdout(out):
                start(list(a))
        finally:
            os.chdir(here)
        return out.getvalue()

    def sh(self, *cmd, **k):
        import subprocess
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **k)

    def commit(self, d):
        self.sh("git", "add", ".", cwd=d)
        self.sh("git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x", cwd=d)

    @unittest.skipUnless(shutil.which("git"), "needs git")
    def test_from_a_git_repository(self):
        import io
        from contextlib import redirect_stdout
        from argos import sources
        from argos.guard import modified
        top, self.d = self.d, os.path.join(self.d, "dma")
        self.FILES = dict(self.FILES, **{"docs/DMA_Spec.docx": "", "docs/dma_spec.md": "# 1 Copy\n\nThe channel copies the data.\n"})
        self.project()
        repo, self.d = self.d, top
        os.remove(os.path.join(repo, "docs/DMA_Spec.docx"))
        self.sh("git", "init", "-q", repo)
        self.commit(repo)
        out = self.start("file://" + repo)
        self.assertIn("NOW   2. Check the configuration", out)
        root = os.path.join(self.d, "dma-argos")
        c = Config(os.path.join(root, "argos.cfg"))
        self.assertEqual((c.top, len(c.rtl_files()), c.get("project", "files_base")), ("dma_top", 2, "sources/dma/verif"))
        self.assertEqual([os.path.basename(f) for k, f in c.file_list() if k == "file"], ["argos_pkg.sv", "dma_top.sv", "tb.sv"])      # the paths of the list start elsewhere
        self.assertTrue(os.path.exists(os.path.join(root, "argos", "example", "evq_env.svh")))
        self.assertRaises(SystemExit, self.start, "file://" + repo)                   # it is already there
        # the designer delivers a new version
        open(os.path.join(repo, "design/rtl/dma_top.sv"), "a").write("// two\n")
        self.commit(repo)
        got = io.StringIO()
        with redirect_stdout(got):
            sources.update(c)
            sources.update(c)
        self.assertIn("design: 1 file changed: sources/dma/design/rtl/dma_top.sv", got.getvalue())
        self.assertIn("the evidence is still good", got.getvalue())
        f = c.rtl_files()[0]
        self.assertFalse(modified(f))
        open(f, "a").write("// touched\n")
        self.assertTrue(modified(f))
        # the wall closes what Git keeps too
        w = wall.Wall(c, "oracle")
        self.assertTrue(w.judge("Read", {"file_path": f}, root))
        self.assertTrue(w.judge("Read", {"file_path": "sources/dma/.git/config"}, root))
        self.assertIsNone(w.judge("Read", {"file_path": "sources/dma/docs/dma_spec.md"}, root))
        self.assertRaises(SystemExit, self.start, "file://" + repo + "#nothing", "--to", "again")
        self.assertFalse(os.path.exists(os.path.join(self.d, "again")))              # so that the same command can be tried again

    @unittest.skipUnless(shutil.which("svnadmin") and shutil.which("svn"), "needs subversion")
    def test_design_alone_from_svn(self):
        """No test bench: every command works, and the agents are told to write one."""
        from argos.here import text
        from argos.plan import tasks
        from argos.result import Result
        repo, tree = os.path.join(self.d, "repo"), os.path.join(self.d, "tree")
        self.sh("svnadmin", "create", repo)
        os.makedirs(os.path.join(tree, "dma/trunk"))
        open(os.path.join(tree, "dma/trunk/dma.sv"), "w").write("module dma(input clk, output q);\nendmodule\n")
        open(os.path.join(tree, "dma/trunk/dma_spec.md"), "w").write("# 1 Copy\n\nIt stops after 8 cycles.\n")
        self.sh("svn", "import", "-q", tree, "file://" + repo, "-m", "x")
        self.assertIn("NOW   3. Read the specification", self.start("file://" + repo + "/dma/trunk"))
        root = os.path.join(self.d, "dma-argos")
        c = Config(os.path.join(root, "argos.cfg"))
        req.Requirements(c).add([dict(Person.REQ, clause="1", quote="It stops after 8 cycles", units=["1/1"])])
        self.assertNotIn("argos doctor", str([t.todo for t in tasks(c, 99)]))
        self.assertIn("wait for you", "\n".join(text(c)))
        self.assertIn("Nothing is proven yet", Result(c).title)
        w = wall.Wall(c, "oracle")                                                   # everything in one folder: the files are closed, not the folder
        self.assertTrue(w.judge("Read", {"file_path": "sources/dma/dma.sv"}, root))
        self.assertTrue(w.judge("Read", {"file_path": "sources/dma/.svn/wc.db"}, root))
        self.assertIsNone(w.judge("Read", {"file_path": "sources/dma/dma_spec.md"}, root))

    def test_run_with_a_fault_simulates_the_copy(self):
        import io
        from contextlib import redirect_stderr, redirect_stdout
        from argos.campaign import Campaign
        from argos.cli import main
        c = self.cfg()
        key = Campaign(c, True).pool()[0][0].key
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            try:
                main(["-c", c.path, "run", "t1", "--fault", key])
            except SystemExit:                                   # nothing is simulated here, so there is no verdict
                pass
        self.assertIn(os.path.join("injected", "one"), open(os.path.join(c.work, "build", "one", "files.f")).read())
        self.assertIn("argos_mut_pkg::id == 1", "".join(open(l.strip()).read() for l in open(os.path.join(c.work, "build", "one", "files.f")) if "injected" in l))

    def test_change_one_line(self):
        from argos.guess import change
        c = self.cfg()
        before = open(c.path).read()
        change(c.path, "project.top", "other")
        change(c.path, "farm.bsub", "-q regress -P x")
        c = Config(c.path)
        self.assertEqual((c.top, c.name, c.get("farm", "bsub")) if c.p.has_section("farm") else None, ("other", "t", "-q regress -P x"))
        self.assertIn("run=true", before)
        self.assertEqual(c.get("sim", "run"), "true")

    def test_start_and_update(self):
        import subprocess
        from argos import setup
        self.project()
        plug, here = os.path.join(self.d, "plug"), os.path.join(self.d, "verif")
        setup.plugin(plug)

        def start(*a):
            p = subprocess.run([sys.executable, os.path.join(plug, "skills", "argos-start", "start.py")] + list(a), cwd=here, universal_newlines=True,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            return p.stdout
        self.assertIn("dma_top", start())
        for f in ("argos/wall.py", "argos/report.html", "argos.cfg", ".github/agents/lead.agent.md", ".github/agents/oracle.agent.md"):
            self.assertTrue(os.path.exists(os.path.join(here, f)), f)
        self.assertFalse(os.path.exists(os.path.join(here, ".github/agents/guide.agent.md")))       # the plugin has it already
        self.assertIn("up to date", start())
        agent, conf = os.path.join(here, ".github/agents/skeptic.agent.md"), os.path.join(here, "argos.cfg")
        for f, x, y in ((agent, "\ntools:", "\nmodel: other\ntools:"), (conf, "= dma_top", "= mine"), (os.path.join(here, "argos/plan.py"), "import os", "import os  # old")):
            t = open(f).read()
            open(f, "w").write(t.replace(x, y, 1))
        self.assertIn("Nothing was changed", start())
        start("--update")
        self.assertIn("model: other", open(agent).read())
        self.assertIn("= mine", open(conf).read())
        self.assertNotIn("# old", open(os.path.join(here, "argos/plan.py")).read())
        self.assertIn("# old", open(os.path.join(here, "argos.before/plan.py")).read())

    def test_wall_of_the_guide_while_the_configuration_is_not_finished(self):
        import io
        from contextlib import redirect_stderr, redirect_stdout
        c = self.cfg()
        text = open(c.path).read().replace("rtl/*.sv", "nowhere/*.sv")
        open(c.path, "w").write(text)
        os.environ["ARGOS_CONFIG"] = c.path
        self.addCleanup(os.environ.pop, "ARGOS_CONFIG", None)

        def call(role, command):
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()) as e:
                wall.main(["wall.py", role, "copilot"], io.StringIO(json.dumps({"tool_name": "Bash", "tool_input": {"command": command}, "cwd": self.d})))
            return e.getvalue()
        self.assertEqual(call("guide", "python3 -m argos config project.top m"), "")
        self.assertIn("belongs to a person", call("guide", "python3 -m argos approve requirements all"))
        self.assertTrue(call("oracle", "python3 -m argos spec list"))


class NewVersion(Tmp):
    """The specification changes, and nothing that hangs on it may stay quiet."""

    def setUp(self):
        super(NewVersion, self).setUp()
        self.c = self.cfg()
        self.p = os.path.join(self.d, "spec/s.md")
        spec.Spec(self.c).load(self.p)
        req.Requirements(self.c).add([
            {"clause": "1", "quote": "It stops after 8 cycles", "says": "it stops after 8", "kind": "function"},
            {"clause": "1", "quote": "The block starts when START is 1.", "says": "START starts it", "kind": "function"}])

    def change(self, a, b, name=None):
        open(self.p, "w").write(SPEC.replace(a, b))
        s = spec.Spec(self.c)
        return s, s.load(self.p, name)

    def test_value(self):
        s, (_, changed, gone) = self.change("after 8 cycles", "after 9 cycles")
        self.assertEqual((changed, gone), (["1"], []))
        self.assertEqual([(c, a[:22], b[:22]) for c, a, b in s.diff("s")], [("1", "It stops after 8 cycle", "It stops after 9 cycle")])
        r = req.Requirements(self.c)
        self.assertEqual(len(r.stale()), 2)
        with self.assertRaises(Stop):
            r.keep("REQ-001", "nothing important changed around it")
        r.keep("REQ-002", "only the number of cycles changed")
        self.assertNotIn("recheck", r.by_id()["REQ-002"])
        r.set("REQ-001", reading={"agrees": True})
        r.add([{"id": "REQ-001", "clause": "1", "quote": "It stops after 9 cycles", "says": "it stops after 9", "kind": "function"}])
        x = r.by_id()["REQ-001"]
        self.assertEqual((x["recheck"]["was"], x.get("reading"), r.stale()), ("it stops after 8", None, []))
        r.checked("REQ-001", "the model now counts nine cycles")
        self.assertNotIn("recheck", req.Requirements(self.c).by_id()["REQ-001"])

    def test_renumbered(self):
        s, (_, changed, gone) = self.change("## 1 Start\n", "## 1 Scope\nNew text here.\n## 5 Start\n")
        self.assertEqual((s.moved, changed, gone), ({"1": "5"}, ["1"], []))
        r = req.Requirements(self.c)
        r.renumber("s", s.moved)
        self.assertEqual(([x["clause"] for x in r.all], r.stale(), len(r.gaps()[0])), (["5", "5"], [], 3))

    def test_new_file_name(self):
        q = os.path.join(self.d, "spec/s_v2.md")
        shutil.copy(self.p, q)
        with self.assertRaises(Stop):
            spec.Spec(self.c).load(q)
        spec.Spec(self.c).load(q, "s")
        self.assertEqual(list(spec.Spec(self.c).docs), ["s"])

    def test_drop(self):
        def nobody():
            raise Stop("a person")
        r = req.Requirements(self.c)
        with self.assertRaises(Stop):                            # the sentence is still there
            r.drop("REQ-001", "we do not need it any more", nobody)
        self.change(" It stops after 8 cycles, e.g. at the end.", "")
        r = req.Requirements(self.c)
        r.drop("REQ-001", "the sentence was removed from the clause", nobody)
        good, _ = r.add([{"clause": "2", "quote": "0x0 | CTRL", "says": "CTRL is at 0", "kind": "register"}])
        self.assertNotEqual(good[0]["id"] if good else "REQ-003", "REQ-001")


class Time(Tmp):
    def crossings(self):
        c = self.cfg()
        ledger.Ledger(c).save_events({
            "ports": {"apb": {"gap": 2, "why": "two cycles per access"}},
            "events": {"push": {"says": "p"}, "wr": {"says": "w", "port": "apb"}, "rd": {"says": "r", "port": "apb", "gap": 3},
                       "loss": {"says": "l", "of": "push"}, "reset": {"says": "x"}},
            "states": {}, "impossible": [{"cells": "reset=* reset>@apb:1", "why": "nothing completes during a reset"}]})
        return timing.Crossings(c)

    def test_wanted(self):
        w = self.crossings().wanted()
        self.assertNotIn("loss=push", w)
        for c in ("rd=wr", "wr>rd:1", "wr>rd:2", "rd>wr:1", "reset=wr", "push=reset", "reset>wr:1"):
            self.assertTrue(w[c], c)
        for c in ("push=wr", "wr>wr:2", "wr>rd:3-5", "wr>reset:1", "push>wr:1"):
            self.assertFalse(w[c], c)

    def test_table(self):
        cr, e = self.crossings(), timing.Evidence()
        e.cells, e.cell_runs = {"push=wr": 50, "push>wr:1": 1, "rd=wr": 1}, {"push=wr": 5, "push>wr:1": 1, "rd=wr": 1}
        t = cr.table(e)
        self.assertEqual((t["push=wr"], t["push>wr:1"], t["push>wr:2"], t["rd=wr"]), ("done", "thin", "missing", "wrong"))

    def test_bound(self):
        self.assertAlmostEqual(ledger.lower_bound(100, 100), 0.05 ** (1 / 100.0), 3)
        self.assertEqual(ledger.lower_bound(0, 10), 0.0)
        self.assertLess(ledger.lower_bound(90, 100), 0.9)


if __name__ == "__main__":
    unittest.main()
