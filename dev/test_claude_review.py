"""Offline checks for the GitHub review workflow. Run python3 dev/test_claude_review.py."""
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import claude_review as review


class ClaudeReview(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        env = patch.dict(os.environ, GITHUB_STEP_SUMMARY=str(self.root / "summary"),
                         ANTHROPIC_API_KEY="", CLAUDE_REVIEW_MODEL="")
        env.start()
        self.addCleanup(env.stop)
        repo = patch.object(review, "ROOT", str(self.root))
        repo.start()
        self.addCleanup(repo.stop)
        subprocess.check_call(["git", "init", "-q"], cwd=str(self.root))
        self.base = self.commit("first")
        self.middle = self.commit("middle")
        self.head = self.commit("last")

    def commit(self, value):
        (self.root / "example.py").write_text(value + "\n")
        (self.root / "argos_install.py").write_text("generated " + value + "\n")
        review.git("add", ".")
        review.git("-c", "user.name=Tester", "-c", "user.email=t@example.org", "commit", "-qm", value)
        return review.git("rev-parse", "HEAD")

    def test_default_and_explicit_range(self):
        latest = review.prepare("", "")
        self.assertIn("Base " + self.middle, latest)
        self.assertIn("-middle\n+last", latest)
        prompt = review.prepare(self.base[:7], self.head)
        self.assertIn("-first\n+last", prompt)
        self.assertNotIn("generated last", prompt)

    def test_measurements_do_not_hide_source_edits(self):
        data = self.root / "demo" / "argos_data"
        data.mkdir(parents=True)
        (data / "faults.jsonl").write_text("measured fault\n" * 10000)
        (self.root / "demo" / "prove.py").write_text("proof code\n")
        head = self.commit("small change")
        prompt = review.prepare("", head)
        self.assertIn("demo/argos_data", prompt.split("diff --git", 1)[0])
        self.assertNotIn("measured fault", prompt)
        self.assertIn("+proof code", prompt)
        self.assertIn("+small change", prompt)

    def test_oversize_lists_largest_source_diffs_by_bytes(self):
        (self.root / "wide text.txt").write_text("é" * 65000)
        (self.root / "long.txt").write_text("a" * 90000)
        head = self.commit("small")
        with self.assertRaises(SystemExit) as error:
            review.prepare("", head)
        message = str(error.exception)
        self.assertLess(message.index("wide text.txt"), message.index("long.txt"))
        self.assertIn("bytes", message)
        self.assertNotIn("argos_install.py", message)

    def test_refuse_invalid_or_oversized_input(self):
        for base, head in [("--help", ""), ("", "HEAD~1"), (self.head, self.middle), (self.head, self.head)]:
            with self.assertRaises(SystemExit):
                review.prepare(base, head)
        with patch.object(review, "MAX_BYTES", 100), self.assertRaises(SystemExit):
            review.prepare("", "")

    def run_step(self, mode):
        with patch("sys.argv", ["review", mode]), patch("sys.stdin", io.StringIO(review.prepare("", ""))):
            review.main()
        return (self.root / "summary").read_text()

    @patch("urllib.request.urlopen")
    def test_preview_and_missing_key_never_send(self, urlopen):
        self.assertIn("    +last", self.run_step("--summary"))
        with self.assertRaisesRegex(SystemExit, "ANTHROPIC_API_KEY"):
            self.run_step("--send")
        urlopen.assert_not_called()

    @patch("urllib.request.urlopen")
    def test_long_review_and_output_limit(self, urlopen):
        complete = {"content": [{"type": "text", "text": "long review\n" * 2000}], "stop_reason": "end_turn"}
        cut = dict(complete, stop_reason="max_tokens")
        urlopen.side_effect = [io.BytesIO(json.dumps(r).encode()) for r in (complete, cut)]
        with patch.dict(os.environ, ANTHROPIC_API_KEY="test-key"):
            self.assertEqual(self.run_step("--send").count("long review"), 2000)
            with self.assertRaisesRegex(SystemExit, "output token limit"):
                self.run_step("--send")
        self.assertEqual(urlopen.call_count, 2)
        payload = json.loads(urlopen.call_args[0][0].data)
        self.assertEqual(payload["model"], "claude-sonnet-5-6")
        self.assertEqual(payload["max_tokens"], 8192)

    @patch("urllib.request.urlopen")
    def test_explicit_send(self, urlopen):
        result = {"content": [{"type": "text", "text": "Finding\n![image](external)"}], "stop_reason": "end_turn"}
        urlopen.return_value = io.BytesIO(json.dumps(result).encode())
        with patch.dict(os.environ, ANTHROPIC_API_KEY="test-key", CLAUDE_REVIEW_MODEL="fixture"):
            summary = self.run_step("--send")
        request = urlopen.call_args[0][0]
        self.assertEqual(request.full_url, "https://api.anthropic.com/v1/messages")
        payload = json.loads(request.data)
        self.assertEqual(payload["model"], "fixture")
        self.assertIn("-middle\n+last", payload["messages"][0]["content"])
        self.assertIn(self.head, summary)
        self.assertIn("    Finding\n    ![image]", summary)
        self.assertNotIn("test-key", summary)


if __name__ == "__main__":
    unittest.main()
