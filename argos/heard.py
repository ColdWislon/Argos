#!/usr/bin/env python3
"""Runs after a question was shown to the person in the chat (hook PostToolUse), and keeps what the person really answered.

The agent does not report the answer: it could be wrong about it. The tool itself hands the question and the answer to
this script. Only questions that carry the mark of an Argos card are kept, in ~/.argos/heard. No other file is needed."""
import json
import os
import re
import sys
import time

MARK = r"\[argos ([a-z0-9]{10})\]"
try:
    import pwd
    HOME = os.path.join(pwd.getpwuid(os.getuid()).pw_dir, ".argos", "heard")      # not $HOME: an agent can set a variable
except (ImportError, KeyError):
    HOME = os.path.join(os.path.expanduser("~"), ".argos", "heard")
# Copilot writes these words before the answer of a person. Without them, the text comes from Copilot itself.
SAID = r"^\s*(?:the\s+)?user\s+(?:selected|responded|answered|chose|replied)(?:\s+with)?\s*:\s*"


def strings(x):
    if isinstance(x, str):
        return [x]
    if isinstance(x, dict):
        return [s for v in x.values() for s in strings(v)]
    if isinstance(x, list):
        return [s for v in x for s in strings(v)]
    return []


def parsed(x):
    if isinstance(x, str) and x[:1] in "{[":
        try:
            return json.loads(x)
        except ValueError:
            pass
    return x


def prefilled(x):
    """VS Code preselects options marked recommended in vscode/askQuestions."""
    if isinstance(x, dict):
        return "default" in x or bool(x.get("recommended")) or any(prefilled(v) for v in x.values())
    return isinstance(x, list) and any(prefilled(v) for v in x)


def offered(x):
    """The choices the person saw, in their order. Copilot: enum. Claude Code: options, with a label."""
    out = []
    if isinstance(x, dict):
        for k, v in x.items():
            if k in ("enum", "enumNames", "options", "oneOf") and isinstance(v, list):
                out += [str(o.get("label") or o.get("title") or o.get("const") or o.get("value")) if isinstance(o, dict) else str(o) for o in v]
            else:
                out += offered(v)
    elif isinstance(x, list):
        out = [s for v in x for s in offered(v)]
    return out


def said(got, token):
    """What the person answered, or None."""
    if isinstance(got, dict) and not isinstance(got.get("answers"), dict):
        got = parsed(got.get("text_result_for_llm", got.get("textResultForLlm", "")))
    if isinstance(got, dict) and isinstance(got.get("answers"), dict):            # a form: one answer for each question
        a = got["answers"]
        return "\n".join(s for q in a if len(a) == 1 or token in q for s in strings(a[q])).strip() or None
    if isinstance(got, str) and re.match(SAID, got, re.I):
        return re.sub(SAID, "", got, flags=re.I).strip()
    return None


def main(stdin):
    d = json.load(stdin)
    args = parsed(d.get("tool_input", d.get("toolArgs")))
    asked = strings(args)
    got = parsed(d.get("tool_result", d.get("toolResult", d.get("tool_response"))))
    for token in set(re.findall(MARK, "\n".join(asked))):
        os.makedirs(HOME, mode=0o700, exist_ok=True)
        tmp = os.path.join(HOME, token + ".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"asked": [s for s in asked if token in s], "answer": said(got, token), "choices": offered(args),
                       "filled": prefilled(args), "time": time.time()}, f, ensure_ascii=False)
        os.replace(tmp, os.path.join(HOME, token + ".json"))


if __name__ == "__main__":
    try:
        main(sys.stdin)
    except Exception as x:                                       # never disturb the chat: 'argos heard' will say that nothing came
        sys.stderr.write("argos heard: %s\n" % x)
    sys.exit(0)
