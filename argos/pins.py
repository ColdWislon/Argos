"""One index per sampled signal, shared by bind, traces and fault campaigns."""
import re

from .cfg import Stop


def elements(name, dims):
    """Expand literal unpacked dimensions in declaration order. Never evaluate SV."""
    names = [name]
    for dim in re.findall(r"\[([^]]*)\]", dims):
        match = re.fullmatch(r"\s*(-?\d+)\s*(?::\s*(-?\d+)\s*)?", dim)
        if not match:
            return None
        a, b = match.groups()
        start, end = (int(a), int(b)) if b else (0, int(a) - 1)
        if (not b and end < 0) or (abs(start - end) + 1) * len(names) > 4096:
            raise Stop("invalid or overly large unpacked array %s%s" % (name, dims))
        step = 1 if end >= start else -1
        names = ["%s[%d]" % (n, i) for n in names for i in range(start, end + step, step)]
    return names


def expand_ports(cfg, ports):
    selected = {}
    if cfg.p.has_section("observe"):
        for signal, direction in cfg.p.items("observe"):
            m = re.fullmatch(r"([A-Za-z_]\w*)((?:\[-?\d+\]|\.[A-Za-z_]\w*)+)", signal)
            if not m or direction not in ("input", "output"):
                raise Stop("[observe] expected bus.signal = input or output, got %s" % signal)
            selected.setdefault(m.group(1), []).append((signal, direction))
    pins = []
    for port in ports:
        name, dims = port["name"], port["unpacked"]
        names = elements(name, dims)
        interface = port["dir"] == "interface"
        if interface or names is None:
            rows = selected.pop(name, [])
            if not rows:
                raise Stop("declare the signals of %s%s in [observe] before measuring pins" % (name, dims))
            for signal, direction in rows:
                base = signal.partition(".")[0]
                if (interface != ("." in signal) or names and base not in names or
                        base.count("[") != dims.count("[") or not interface and direction != port["dir"]):
                    raise Stop("[observe] invalid signal or direction for %s" % signal)
                pins.append(dict(port, name=signal, root=name, dir=direction, unpacked=""))
        else:
            pins.extend(dict(port, name=n, root=name, unpacked="") for n in names)
    if selected:
        raise Stop("[observe] unknown or already observed port %s" % sorted(selected)[0])
    return pins
