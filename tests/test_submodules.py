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
