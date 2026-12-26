"""Reproducible verification projects with independently versioned DUTs."""
import contextlib
import io
import os
from pathlib import Path
import shutil
import subprocess
import unittest
from unittest.mock import patch

import test_argos as base
from argos import sources
from argos.cfg import Config, Stop
from argos.sim import Sim, verdict
from argos.start import start


@unittest.skipUnless(shutil.which("git"), "needs git")
class Submodule(base.Tmp):
    def git(self, root, *args):
        return subprocess.check_output(["git", "-c", "user.name=Test", "-c", "user.email=t@example.org"] + list(args),
                                       cwd=str(root), universal_newlines=True).strip()

    def commit(self, root):
        self.git(root, "add", ".")
        self.git(root, "commit", "-qm", "test revision")
        return self.git(root, "rev-parse", "HEAD")

    def setUp(self):
        super().setUp()
        self.ip, self.env = Path(self.d, "ip"), Path(self.d, "verify")
        self.ip.mkdir()
        self.git(self.ip, "init", "-q")
        (self.ip / "ip.sv").write_text(base.RTL)
        self.first = self.commit(self.ip)

    def test_design_file_list_waits_for_parent_bench(self):
        from argos.plan import tasks
        (self.ip / "ip.f").write_text("+incdir+.\nip.sv\n")
        (self.ip / "ip_spec.md").write_text("# 1 Timing\n\nIt stops after 8 cycles.\n")
        self.commit(self.ip)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            start([str(self.ip), "--to", str(self.env)])
        cfg = Config(str(self.env / "argos.cfg"))
        self.assertIn("NOW   3. Read the specification", out.getvalue())
        self.assertEqual(cfg.words("project", "files"), ["argos.f", "sources/ip/ip.f", "tb/files.f"])
        self.assertEqual(cfg.bench(), [])
        self.assertNotIn("CHECK", next(line for line in Path(cfg.path).read_text().splitlines() if "tb/files.f" in line))
        self.assertFalse(any("argos doctor" in t.todo for t in tasks(cfg)))
        tb = self.env / "tb"
        tb.mkdir()
        (tb / "files.f").write_text("$ARGOS_ROOT/tb/tb.sv\n")
        (tb / "tb.sv").write_text("module tb_top; m dut(); initial run_test(); endmodule\n")
        self.assertEqual([Path(f).name for k, f in cfg.bench() if k == "file"], ["argos_pkg.sv", "ip.sv", "tb.sv"])
        self.assertTrue(any("argos doctor" in t.todo for t in tasks(cfg)))
        self.assertEqual(self.git(self.env / "sources/ip", "status", "--porcelain"), "")

    def test_parent_bench_and_oracle(self):
        from argos.wall import Wall
        tb = self.ip / "tb"
        tb.mkdir()
        (tb / "ip_env.svh").write_text("class ip_env; endclass\n")
        (tb / "tb.sv").write_text("module tb; m dut(); initial run_test(); endmodule\n")
        (self.ip / "ip.f").write_text("+define+MODE=$MODE\n+incdir+tb\nip.sv\n-F tb/files.f\n")
        (tb / "files.f").write_text("tb.sv\n")
        self.commit(self.ip)
        root = str(self.env)
        mode = patch.dict(os.environ, MODE="local_setting")
        mode.start()
        self.addCleanup(mode.stop)
        with contextlib.redirect_stdout(io.StringIO()):
            start([str(self.ip), "--to", root])
        cfg = Config(str(self.env / "argos.cfg"))
        self.assertIn("+define+MODE=$MODE", (self.env / "argos.f").read_text())
        self.assertIn(("opt", "+define+MODE=local_setting"), cfg.file_list())
        self.assertCountEqual(cfg.words("wall", "environment"), ["tb", "sources/ip/tb"])
        for role in ("saboteur", "spec-reviewer", "second-reader"):
            for path in ("tb/ip_env.svh", "sources/ip/tb/ip_env.svh"):
                self.assertTrue(Wall(cfg, role).judge("read_file", {"path": path}, root))
        self.assertEqual(cfg.words("wall", "checks"), ["tb/ip_env.svh"])
        self.assertIn(("opt", "+incdir+" + root + "/tb"), cfg.file_list())
        self.assertIn(("file", root + "/tb/tb.sv"), cfg.file_list())
        self.assertIn(("file", root + "/sources/ip/ip.sv"), cfg.file_list())
        oracle = Wall(cfg, "oracle")
        check = {"path": "tb/ip_env.svh"}
        self.assertIsNone(oracle.judge("edit_file", check, root))
        self.assertTrue(Wall(cfg, "stimulus").judge("edit_file", check, root))
        self.assertIn("read-only Git submodule", oracle.judge("edit_file", {"path": "sources/ip/tb/ip_env.svh"}, root))
        for tool in ("read_file", "edit_file"):
            self.assertTrue(oracle.judge(tool, {"path": "sources/ip/ip.sv"}, root))
        (self.env / check["path"]).write_text("// parent only\n")
        self.assertEqual(self.git(self.env / "sources/ip", "status", "--porcelain"), "")

    def test_warn_about_dirty_source(self):
        (self.ip / "ip.sv").write_text("// edited\n")
        (self.ip / "new.sv").write_text("// new\n")
        self.git(self.ip, "add", "new.sv")
        (self.ip / "other.svh").touch()
        with contextlib.redirect_stdout(io.StringIO()) as out:
            start([str(self.ip), "--to", str(self.env)])
        for marker in ("WARNING: Ignoring uncommitted", "ip.sv", "new.sv", "other.svh", self.first):
            self.assertIn(marker, out.getvalue())
        self.assertEqual((self.env / "sources/ip/ip.sv").read_text(), base.RTL)

    def test_default_file_transport(self):
        with patch.dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1"), contextlib.redirect_stdout(io.StringIO()) as out:
            os.environ.pop("GIT_ALLOW_PROTOCOL", None)
            start([str(self.ip), "--to", str(self.env)])
            self.assertIn("Git server URL", out.getvalue())
            self.commit(self.env)
            clone = Path(self.d, "clone")
            self.git(self.d, "clone", "-q", str(self.env), str(clone))
            with self.assertRaisesRegex(Stop, "Git blocked local file transport"):
                sources.init(Config(str(clone / "argos.cfg")))
            self.assertFalse((clone / "sources/ip/.git").exists())

    def test_clone_restore_and_update(self):
        # Only the disposable fixtures use local Git transport during recursive checkout.
        with patch.dict(os.environ, GIT_ALLOW_PROTOCOL="file"), contextlib.redirect_stdout(io.StringIO()):
            start([str(self.ip), "--to", str(self.env)])
            self.assertEqual(self.git(self.env, "ls-files", "-s", "sources/ip").split()[:2], ["160000", self.first])
            self.assertTrue((self.env / ".gitmodules").exists())
            self.assertEqual(self.git(self.ip, "status", "--porcelain"), "")
            self.commit(self.env)
            (self.ip / "ip.sv").write_text(base.RTL + "// new delivery\n")
            second = self.commit(self.ip)
            clone = Path(self.d, "clone")
            self.git(self.d, "clone", "-q", str(self.env), str(clone))
            cfg = Config(str(clone / "argos.cfg"))
            dut = clone / "sources/ip"
            self.assertIn("not initialized", sources.revision(sources.listed(cfg)[0], str(clone)))
            from argos.here import text
            self.assertIn("  python3 -m argos sources init", text(cfg))
            sources.init(cfg)
            self.assertEqual(self.git(dut, "rev-parse", "HEAD"), self.first)
            self.assertEqual(cfg.rtl_files(), [str(dut / "ip.sv")])
            sources.update(cfg)
            self.assertEqual(self.git(dut, "rev-parse", "HEAD"), second)
            self.assertEqual(sources.gitlink(str(clone), "ip"), self.first)
            self.assertIn("recorded " + self.first[:10], sources.revision(sources.listed(cfg)[0], str(clone)))
            sources.init(cfg)
            self.assertEqual(self.git(dut, "rev-parse", "HEAD"), self.first)
            (dut / "ip.sv").write_text("// local changes")
            with self.assertRaisesRegex(Stop, "uncommitted"):
                sources.update(cfg)
            with self.assertRaisesRegex(Stop, "uncommitted"):
                sources.init(cfg)
            self.assertEqual((dut / "ip.sv").read_text(), "// local changes")

    def test_named_branch_and_preinitialized_parent(self):
        self.git(self.ip, "checkout", "-qb", "delivery")
        (self.ip / "ip.sv").write_text(base.RTL + "// delivery branch")
        delivery = self.commit(self.ip)
        self.git(self.ip, "checkout", "-q", "--detach", self.first)
        self.env.mkdir()
        self.git(self.env, "init", "-q")
        with contextlib.redirect_stdout(io.StringIO()):
            start([self.ip.as_uri() + "#delivery", "--to", str(self.env)])
        self.assertEqual(sources.gitlink(str(self.env), "ip"), delivery)
        from argos.wall import Wall
        wall = Wall(Config(str(self.env / "argos.cfg")), "stimulus")
        self.assertTrue(wall.judge("edit_file", {"path": "sources/ip/new_bench.sv"}, str(self.env)))
        self.assertFalse(wall.judge("edit_file", {"path": "tb/new_bench.sv"}, str(self.env)))

    def test_explicit_tag_stays_fixed(self):
        self.git(self.ip, "tag", "release")
        (self.ip / "ip.sv").write_text(base.RTL + "// newer\n")
        self.commit(self.ip)
        with contextlib.redirect_stdout(io.StringIO()):
            start([str(self.ip) + "#release", "--to", str(self.env)])
            cfg = Config(str(self.env / "argos.cfg"))
            sources.update(cfg)
        self.assertEqual(sources.gitlink(str(self.env), "ip"), self.first)
        self.assertEqual(self.git(self.env / "sources/ip", "rev-parse", "HEAD"), self.first)

    def test_register_existing_checkout(self):
        self.env.mkdir()
        self.git(self.env, "clone", "-q", self.ip.as_uri(), "sources/ip")
        source = sources.parse(self.ip.as_uri())
        with contextlib.redirect_stdout(io.StringIO()):
            sources.link(str(self.env), [source])
            sources.link(str(self.env), [source])
        self.assertEqual(sources.gitlink(str(self.env), "ip"), self.first)
        self.assertTrue((self.env / "sources/ip/.git").is_file())


class Hierarchy(base.Tmp):
    def test_qualified_and_multiple_tops(self):
        cfg = self.cfg()
        cfg.p.set("sim", "build", "xrun -top worklib.tb_top:sv")
        self.assertEqual(Sim(cfg).bench_top, "tb_top")
        cfg.p.set("sim", "build", "xrun -top glbl -top tb_top")
        with self.assertRaisesRegex(Stop, "multiple simulation tops.*tb_top"):
            Sim(cfg)
        cfg.p.set("project", "tb_top", "tb_top")
        Path(self.d, "run.log").write_text("ARGOS_DUT tb_top.dut.argos_pin_end_i\nUVM_ERROR : 0\nUVM_FATAL : 0\n")
        self.assertEqual(verdict(self.d, 0, False, Sim(cfg).bench_top).status, "pass")

    def test_observed_instance(self):
        log = Path(self.d, "run.log")
        for path, status in [("TOP.tb.dut", "pass"), ("tb.wrapper.u_core", "pass"),
                             ("tb", "none"), ("different.dut", "none"), ("", "none")]:
            with self.subTest(path=path):
                text = "ARGOS_DUT %s.argos_pin_end_i\n" % path if path else ""
                log.write_text(text + "UVM_ERROR : 0\nUVM_FATAL : 0\n")
                r = verdict(self.d, 0, False, "tb")
                self.assertEqual(r.status, status)
                if status == "pass":
                    self.assertEqual(r.short()["dut_instances"], [path])

    def test_dut_cannot_be_simulator_top(self):
        cfg = self.cfg()
        for option in ("--top-module m", "-top m"):
            cfg.p.set("sim", "build", "tool " + option)
            with self.assertRaisesRegex(Stop, "test bench"):
                Sim(cfg).build_or_stop()
