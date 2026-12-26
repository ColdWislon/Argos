"""Coverage import, simultaneous events and expanded pin observers."""
import json
from pathlib import Path

import test_argos as base
from argos import coverage, links, report, sim
from argos.cfg import Stop
from argos.cli import main
from argos.ledger import Ledger
from argos.result import Result
from argos.state import State
from argos.timing import Aims, Crossings, Evidence


class Depth(base.Tmp):
    def events(self, cfg):
        events = {name: {"says": name} for name in "abcd"}
        events["derived"] = {"says": "extra", "of": "b"}
        data = dict(events=events, impossible=[dict(cells="b=a", why="two distinct transfers"),
                                              dict(cells="d=c=a", why="incompatible control modes")])
        Ledger(cfg).save_events(data)
        cr = Crossings(cfg)
        self.assertEqual(cr.validate(data), [])
        return cr

    def test_triple_targets_and_exclusions(self):
        cfg = self.cfg("[crossings]\ntriples=yes\nmin_hits=2\nmin_runs=2\n")
        cr = self.events(cfg)
        ev = Evidence()
        self.assertEqual({s for s in cr.wanted() if s.count("=") == 2},
                         {"a=b=c", "a=b=d", "a=c=d", "b=c=d"})
        self.assertEqual(cr.wanted({"c"})["a=b=c"], "two distinct transfers")
        self.assertEqual(cr.wanted()["a=c=d"], "incompatible control modes")
        ev.cells = {"b=c": 8, "b=d": 8, "c=d": 8, "a=b=c": 1}
        self.assertEqual(cr.table(ev)["b=c=d"], "missing")
        self.assertEqual(cr.table(ev)["a=b=c"], "wrong")
        ev.cells["b=c=d"] = 2
        ev.cell_runs["b=c=d"] = 1
        self.assertEqual(cr.table(ev)["b=c=d"], "thin")
        ev.cell_runs["b=c=d"] = 2
        self.assertEqual(cr.table(ev)["b=c=d"], "done")
        arg = Aims(cfg).by_hand(cfg, "c=d=b")
        self.assertEqual(Path(arg.split("=", 1)[1].replace("{ledger}", cfg.ledger)).read_text(), "b=c=d\n")
        for invalid in ("a=a=b", "a=x=d", "a=b=c=d"):
            with self.assertRaises(Stop):
                Aims(cfg).by_hand(cfg, invalid)
        before = State(cfg).stamp
        cfg.p.set("crossings", "triples", "no")
        self.assertNotEqual(before, State(cfg).stamp)
        self.assertNotIn("b=c=d", Crossings(cfg).wanted())
        with self.assertRaises(Stop):
            Aims(cfg).by_hand(cfg, "b=c=d")

    def test_pair_approval_does_not_exclude_new_triples(self):
        from argos.approve import Approvals
        cfg = self.cfg("[crossings]\ntriples=no\n")
        self.events(cfg)
        approvals = Approvals(cfg)
        approvals.decide("impossible", ["all"], "approved", "test")
        self.assertFalse(approvals.waiting("impossible"))
        cfg.p.set("crossings", "triples", "yes")
        self.assertEqual(len(approvals.waiting("impossible")), 2)

    def test_triple_evidence_links(self):
        cfg = self.cfg("[crossings]\ntriples=yes\n")
        self.events(cfg)
        ev_path = Path(self.d, "evidence.txt")
        ev_path.write_text("X b=c=d|2\nR REQ-001|b=c=d|1\nC REQ-001|CHK|2|0\nN 4\nEND\n")
        run = sim.Run(self.d)
        run.status = "pass"
        st = State(cfg)
        st.add("t1", 1, run)
        st.save()
        self.assertEqual(links.pair("b=c=d"), "b&c&d")
        data, _ = report.collect(cfg)
        table = data["links"]
        idx = next(i for i, row in enumerate(table["pairs"]) if row[:3] == ["b", "c", "d"])
        self.assertEqual(table["test_pairs"]["t1"], [idx, 2])
        self.assertEqual(table["req_pairs"]["REQ-001"], [idx, 1])
        self.assertEqual(data["cells"]["runs"][data["cells"]["names"].index("b=c=d")], 1)
        ev_path.write_text("X b=c=d=e|1\nN 4\nEND\n")
        self.assertIsNone(sim.read_evidence(str(ev_path)))

    def test_directed_handoff(self):
        cfg = self.cfg("[crossings]\ntriples=yes\n")
        cr = self.events(cfg)
        cr.led.add("requirements", {"risk": "high", "events": ["d"]})
        table = {"a=c": "missing", "b=c=d": "missing", "b=d": "thin", "a=b=c": "wrong"}
        self.assertEqual(cr.priorities(table, Evidence()), ["b=c=d", "a=c", "b=d"])

    def test_unpacked_and_modport(self):
        cfg = self.cfg("[observe]\nbus.ready=output\nbus.valid=input\n[valid]\ndata=bus.valid\n",
                       "module m(input logic clk, output logic [7:0] data[1:0][2], iface.slave bus); endmodule")
        s = sim.Sim(cfg)
        names = [p["name"] for p in s.top_ports()]
        self.assertEqual(names, ["clk", "data[1][0]", "data[1][1]", "data[0][0]", "data[0][1]", "bus.ready", "bus.valid"])
        binds = Path(s.prepare("plain")[0], "argos_pins.sv").read_text()
        self.assertEqual(binds.count("(bus.valid) ? data["), 4)
        self.assertIn(".IDX(5), .W($bits(bus.ready)), .OUT(1)", binds)
        self.assertIn(".IDX(6), .W($bits(bus.valid)), .OUT(0)", binds)
        cfg.p.remove_section("observe")
        with self.assertRaisesRegex(Stop, "observe"):
            s.top_ports()

    def test_symbolic_dimensions(self):
        cfg = self.cfg("[observe]\ndata[0]=output\n", "module m(input clk, output logic data[LEN]); endmodule")
        self.assertEqual(sim.Sim(cfg).top_ports()[-1]["name"], "data[0]")
        for path in ("data[0][1]", "data[0].foo", "missing[1]", "data[0];"):
            cfg.p.set("observe", path, "output")
            with self.assertRaises(Stop):
                sim.Sim(cfg).top_ports()
            cfg.p.remove_option("observe", path)

    def test_csv_counts(self):
        rows = coverage.parse(b'Instance,Branch,Covergroups\n"top,core",70% (7/10),3/4\ntop,9/10,N/A\n')
        self.assertEqual([(r["scope"], r["metric"], r["covered"]) for r in rows],
                         [("top,core", "branch", 7), ("top,core", "covergroup", 3), ("top", "branch", 9)])
        for body in [b"scope,branch\ntop,90%", b"scope,branch\ntop,11/10", b"scope,branch\ntop,-1/2",
                     b"scope,branch\ntop,0/0", b"scope,branch\nx,1/2\nx,2/2", b"scope,branch\nx,",
                     b"scope,unknown\ntop,1/2", b"scope,branch\n,2/2", b"scope,branch,branch\nx,1/2,1/2"]:
            with self.assertRaises(Stop):
                coverage.parse(body)

    def test_import_goals_and_version_change(self):
        cfg = self.cfg("[coverage]\nbranch=90\nfunctional=95\n")
        stamp = State(cfg).stamp
        path = Path(self.d, "export.csv")
        path.write_text("scope,metric,covered,total\ntop,branch,9,10\ntop.unit,branch,8,10\n")
        args = ["-c", cfg.path, "coverage", "import", str(path), "--stamp", stamp]
        main(args)
        result = Result(cfg)
        self.assertEqual(result.coverage["missing"], ["functional"])
        self.assertEqual(result.proof[-1]["value"], "1 of 3")
        self.assertEqual(result.as_dict()["coverage"]["rows"][1]["below"], True)
        path.write_text("broken")
        with self.assertRaises(Stop):
            main(args)
        self.assertEqual(result.coverage, Result(cfg).coverage)
        path.write_text("scope,metric,covered,total\ntop,branch,9,10\ntop,functional,19,20\n")
        main(args)
        self.assertEqual(Result(cfg).proof[-1]["state"], "ok")
        Path(cfg.rtl_files()[0]).write_text(base.RTL + "\n")
        with self.assertRaisesRegex(Stop, "mismatch"):
            main(args)
        old = Result(cfg)
        self.assertEqual(old.proof[-1]["state"], "old")
        self.assertFalse(old.coverage["rows"])
        self.assertTrue(old.coverage["stale"])

    def test_coverage_plan_and_integrity(self):
        cfg = self.cfg("[coverage]\nbranch=95\n")
        base.spec.Spec(cfg).load(str(Path(self.d, "spec/s.md")))
        base.req.Requirements(cfg).add([dict(base.Person.REQ)])
        base.Verdict.runs(self, cfg, s1="pass")
        path = Path(self.d, "export.csv")
        path.write_text("scope,branch\ntop,18/20\n")
        coverage.import_file(cfg, str(path), State(cfg).stamp)
        self.assertTrue(any(t.who == "stimulus" and "argos coverage show" in t.todo for t in Result(cfg).tasks))
        record = Path(cfg.work, "coverage.json")
        data = json.loads(record.read_text())
        data["export"] = data["export"].replace("18/20", "20/20")
        record.write_text(json.dumps(data))
        with self.assertRaisesRegex(Stop, "changed"):
            Result(cfg)

    def test_revision_history(self):
        cfg = self.cfg()
        first = report.collect(cfg)[0]["history"]
        self.assertEqual(first, report.collect(cfg)[0]["history"])
        cfg.p.set("sim", "run", "changed {args}")
        second = report.collect(cfg)[0]["history"]
        self.assertEqual(second[0]["rtl"], second[1]["rtl"])
        self.assertNotEqual(second[0]["stamp"], second[1]["stamp"])
        Path(cfg.rtl_files()[0]).write_text(base.RTL + "\n")
        third = report.collect(cfg)[0]["history"]
        self.assertEqual(len(third), 3)
        self.assertNotEqual(second[-1]["rtl"], third[-1]["rtl"])
