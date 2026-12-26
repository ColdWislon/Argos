"""Project-specific trace fixtures for the SDR demonstration."""
import unittest

import checker


GOOD = """0 a HJ
1 a DAA 1 0x20
2 a DAA 2 0x21
1 b DAA 1 0x20
3 a ENEC 0x20
4 a SETNEWDA 0x20 0x32
5 a IBI 0x32
6 a START 0x32 W
7 a DATA 0xaa 1
8 a RESTART 0x21 R
9 a DATA 0xaa 0
10 a STOP
11 a DISEC 0x32
12 a RSTDAA
END
"""


class Protocol(unittest.TestCase):
    def test_targets_and_buses(self):
        trace = checker.check(GOOD.splitlines())
        self.assertFalse(trace["failure"])
        self.assertEqual(trace["peaks"], {"Targets on a": 2, "Targets on b": 1})
        self.assertEqual(trace["events"]["MULTI_TARGET"], 1)
        self.assertEqual(trace["events"]["MULTI_BUS"], 1)
        self.assertEqual(trace["events"]["WRITE"], 1)
        self.assertEqual(trace["events"]["READ"], 1)

    def test_violations(self):
        for event, code in [("DAA 2 0x20", "COLLISION"), ("DAA 1 0x21", "PID"), ("DAA 2 0x7e", "RESERVED"),
                            ("DAA 2 0x3e", "RESERVED"), ("IBI 0x20", "IBI"), ("IBI 0x21", "ADDRESS"),
                            ("RESTART 0x20 R", "SEQUENCE"), ("START 0x20 W\n3 a DATA 0xaa 0", "PARITY"),
                            ("START 0x20 R\n3 a DATA 3 0\n4 a DATA 0 1", "SEQUENCE"),
                            ("SETNEWDA 0x20 0x21\n3 a START 0x20 W", "ADDRESS"),
                            ("ENEC 0x20\n3 a DISEC 0x20\n4 a IBI 0x20", "IBI"),
                            ("RSTDAA\n3 a START 0x20 R", "ADDRESS")]:
            with self.subTest(event=event):
                failure = checker.check(("1 a DAA 1 0x20\n2 a " + event + "\nEND").splitlines())["failure"]
                self.assertEqual(failure["id"], "I3C_" + code)

    def test_incomplete_or_corrupt_never_detects(self):
        for trace in ["", "END", "0 a DAA 1 0x7f", "0 a HJ\nEND\nEND", "1 a HJ\n0 a HJ\nEND", "0 a DAA 1 128\nEND",
                      "0 a DAA 1 0x22\n2 a START 0x22 W\nEND", "0 a STOP\n1 a UNKNOWN\nEND"]:
            with self.subTest(trace=trace):
                with self.assertRaises(ValueError):
                    checker.check(trace.splitlines())
