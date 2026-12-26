"""Optional per-run evidence from a project's own transaction checker."""
from collections import Counter
import json
import os
import re

from .cfg import Stop

VERSION = 1


def settings(cfg):
    if not cfg.p.has_section("monitor"):
        return None
    unknown = set(cfg.p.options("monitor")) - {"name", "require", "sources"}
    if unknown:
        raise Stop("unknown [monitor] option: " + ", ".join(sorted(unknown)))
    required = sorted(set(cfg.words("monitor", "require")))
    sources = [cfg.dir(p) for p in cfg.words("monitor", "sources")]
    for path in sources:
        if not os.path.isfile(path):
            raise Stop("[monitor] source file missing: " + path)
    return dict(name=cfg.get("monitor", "name", "Project monitor"), required=required, sources=sources)


def unique_fields(pairs):
    row = {}
    for key, value in pairs:
        if key in row:
            raise ValueError("duplicate monitor field: " + key)
        row[key] = value
    return row


def read(path):
    """Only a complete record with an explicit verdict can prove a pass or detection."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f, object_pairs_hook=unique_fields)
    if not isinstance(data, dict):
        raise ValueError("expected a JSON object")
    if "error" in data:
        raise ValueError(str(data["error"])[:300])
    if data.get("complete") is not True or "failure" not in data:
        raise ValueError("missing completion flag or verdict")
    events, peaks = data.get("events"), data.get("peaks", {})
    for field, counts in (("events", events), ("peaks", peaks)):
        if not isinstance(counts, dict) or any(not k.strip() or type(v) is not int or v < 0 for k, v in counts.items()):
            raise ValueError("expected named nonnegative integer counts in " + field)
    if not any(events.values()):
        raise ValueError("no events observed")
    failure = data["failure"]
    if failure is not None and not (
            isinstance(failure, dict) and isinstance(failure.get("id"), str) and re.fullmatch(r"[\w.-]+", failure["id"])
            and isinstance(failure.get("msg"), str) and failure["msg"].strip()):
        raise ValueError("expected a failure id and message")
    return dict(events=events, peaks=peaks), failure


def apply(run):
    from .sim import signature
    if run.status != "pass":
        return
    try:
        run.monitor, failure = read(os.path.join(run.dir, "monitor.json"))
    except (OSError, ValueError, RecursionError) as e:
        run.status, run.why = "none", "Project monitor: %s" % e
        return
    if failure:
        run.status, run.check_failed = "fail", True
        run.id, run.msg = failure["id"], failure["msg"]
        run.sig = signature(run.id, run.msg)


def summary(cfg, runs):
    profile = settings(cfg)
    if profile is None:
        return None
    events, peaks = Counter(), Counter()
    for r in runs.values():
        if r["status"] == "pass" and r.get("monitor"):
            events.update(r["monitor"]["events"])
            for key, value in r["monitor"]["peaks"].items():
                peaks[key] = max(peaks[key], value)
    required = profile["required"]
    return dict(name=profile["name"], required=required, missing=[k for k in required if not events[k]],
                events=dict(events), peaks=dict(peaks))
