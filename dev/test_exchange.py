"""Run python3 dev/test_exchange.py"""
import contextlib
import io
import os
import tempfile
import unittest

import exchange


class Exchange(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.d = d.name

    def write(self, name, turn="astra", body="\n## 2026-12-26, Claude, on commit abc\n\nText.\n"):
        with open(os.path.join(self.d, name), "w", encoding="utf-8") as f:
            f.write("# Subject\nturn: %s\n%s" % (turn, body))

    def show(self, *args):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = exchange.main(list(args), self.d)
        return code, out.getvalue()

    def test_who_answers(self):
        self.write("001-a.md", "closed")
        self.write("002-b.md", "astra", "\n## 2026-12-26, Claude, x\n\n## 2026-12-27, Astra, y\n")
        self.write("003-c.md", "person")
        code, out = self.show()
        self.assertEqual(code, 0)
        self.assertLess(out.index("003-c"), out.index("002-b"))
        self.assertLess(out.index("002-b"), out.index("001-a"))
        self.assertIn("2026-12-27, Astra", out)
        self.assertNotIn("003-c", self.show("--turn", "astra")[1])
        self.assertIn("Nothing here for claude", self.show("--turn", "claude")[1])

    def test_wrong_files_are_named(self):
        self.write("001-a.md", "nobody")
        self.write("001-b.md")
        self.write("c.md")
        self.write("002-d.md", body="no message")
        code, out = self.show()
        self.assertEqual((code, out.count("WRONG")), (1, 4))

    def test_the_real_folder(self):
        self.assertEqual(exchange.read(exchange.FOLDER)[1], [])


if __name__ == "__main__":
    unittest.main()
