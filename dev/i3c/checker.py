"""SDR transaction checks for a decoded monitor stream, independent on each bus."""
from collections import Counter
import json
import sys
import re

# Each character describes one argument, with its width checked at the monitor boundary.
FORMAT = {"DAA": "pa", "RSTDAA": "", "SETNEWDA": "aa", "ENEC": "a", "DISEC": "a",
          "IBI": "a", "HJ": "", "START": "ad", "RESTART": "ad", "DATA": "bt", "STOP": ""}
WIDTH = {"p": 48, "a": 7, "b": 8, "t": 1}
RESERVED = set(range(8)) | {0x7e} | {0x7e ^ (1 << bit) for bit in range(7)}


def decode(lines):
    last, ended = {}, False
    for line, text in enumerate(lines, 1):
        words = text.split()
        if not words:
            continue
        if ended:
            raise ValueError("line %d after END" % line)
        if words == ["END"]:
            ended = True
            continue
        try:
            cycle, bus, op = words[:3]
            cycle = int(cycle)
            if cycle < last.get(bus, 0) or not re.fullmatch(r"[\w.-]+", bus):
                raise ValueError()
            last[bus] = cycle
            if op not in FORMAT or len(words) != 3 + len(FORMAT[op]):
                raise ValueError()
            args = []
            for typ, token in zip(FORMAT[op], words[3:]):
                if typ == "d" and token in ("R", "W"):
                    args.append(token)
                else:
                    value = int(token, 0)
                    if typ not in WIDTH or not 0 <= value < 1 << WIDTH[typ]:
                        raise ValueError()
                    args.append(value)
        except ValueError:
            raise ValueError("invalid event or cycle on line %d" % line)
        yield cycle, bus, op, args
    if not (ended and last):
        raise ValueError("empty trace or missing END")


class Bus(object):
    def __init__(self):
        self.targets, self.enabled = {}, set()
        self.direction, self.done = None, False
        self.peak = 0

    def event(self, op, args):
        if self.direction and op not in ("RESTART", "DATA", "STOP"):
            return "SEQUENCE", "%s inside a private transfer" % op
        if op == "RSTDAA":
            self.targets.clear()
            self.enabled.clear()
        elif op in ("DAA", "SETNEWDA"):
            key, addr = args
            if addr in RESERVED:
                return "RESERVED", "reserved dynamic address %#x" % addr
            if addr in self.targets:
                return "COLLISION", "dynamic address %#x already assigned" % addr
            if op == "DAA":
                if key in self.targets.values():
                    return "PID", "PID %#x already has an address" % key
                self.targets[addr] = key
                self.peak = max(self.peak, len(self.targets))
            else:
                if key not in self.targets:
                    return "ADDRESS", "SETNEWDA for unassigned address %#x" % key
                self.targets[addr] = self.targets.pop(key)
        elif op in ("ENEC", "DISEC", "IBI", "START", "RESTART"):
            addr = args[0]
            if addr not in self.targets:
                return "ADDRESS", "%s for unassigned address %#x" % (op, addr)
            pid = self.targets[addr]
            if op == "ENEC":
                self.enabled.add(pid)
            elif op == "DISEC":
                self.enabled.discard(pid)
            elif op == "IBI":
                if pid not in self.enabled:
                    return "IBI", "IBI disabled for %#x" % addr
            else:
                if op == "RESTART" and not self.direction:
                    return "SEQUENCE", "RESTART without START"
                self.direction, self.done = args[1], False
        elif op == "DATA":
            if not self.direction or self.done:
                return "SEQUENCE", "data outside an active transfer or after end of read"
            byte, t = args
            if self.direction == "W" and (bin(byte).count("1") + t) % 2 != 1:
                return "PARITY", "invalid odd parity for SDR write byte %#x" % byte
            self.done = self.direction == "R" and t == 0
        elif op == "STOP":
            if not self.direction:
                return "SEQUENCE", "STOP without START"
            self.direction = None
        # HJ is an observed request during idle. It never grants an address.


def check(lines):
    buses, counts, failure = {}, Counter(), None
    # Continue decoding after the first violation. A truncated trace is never evidence.
    for cycle, name, op, args in decode(lines):
        if failure:
            continue
        if name not in buses:
            buses[name] = Bus()
        counts[op] += 1
        if op == "DATA" and buses[name].direction:
            counts["READ" if buses[name].direction == "R" else "WRITE"] += 1
        error = buses[name].event(op, args)
        if error:
            failure = dict(id="I3C_" + error[0], msg="%s (cycle %d) %s" % (name, cycle, error[1]))
    if not failure and any(b.direction for b in buses.values()):
        raise ValueError("trace ends during a private transfer")
    if len(buses) > 1:
        counts["MULTI_BUS"] = 1
    if any(b.peak >= 2 for b in buses.values()):
        counts["MULTI_TARGET"] = 1
    peaks = {"Targets on " + name: b.peak for name, b in buses.items()}
    return dict(complete=True, events=dict(counts), peaks=peaks, failure=failure)


if __name__ == "__main__":
    try:
        with open(sys.argv[1], encoding="utf-8") as trace:
            result = check(trace)
    except (OSError, ValueError) as exc:
        result = dict(complete=False, error=str(exc))
    with open(sys.argv[2], "w", encoding="utf-8") as output:
        json.dump(result, output)
