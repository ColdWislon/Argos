---
name: argos-results
description: Says where the verification stands - can it be signed, what is left and for whom, why a requirement is not verified, what changed. Also the full report, and a summary to send.
argument-hint: "[nothing, REQ-012, report, or summary]"
---
# The results, clearly

| They ask | Command |
|---|---|
| where do we stand, can I sign | `python3 -m argos status` |
| why is REQ-012 not verified, how is it verified | `python3 -m argos why REQ-012` |
| what is said about a register, a signal, a clause | `python3 -m argos spec search <word>`, then `why` on the requirements that quote it |
| the full page | `python3 -m argos report`, then give the path as a link and say that it opens in a browser |
| what is linked to a requirement, a test, a checker or a mutation | `python3 -m argos report`, then the page with `#trace?req=REQ-012`, `#trace?test=<test>`, `#trace?chk=<checker>` or `#trace?mut=<fault>` at the end of its address |
| something for a mail, a meeting, Jenkins | `python3 -m argos report`, then read `summary.md` next to the page |
| what failed | `python3 -m argos triage`. For the details, run `python3 -m argos report` and link to `index.html#tests?status=problem`. Use the matching entry in `result.json` under `problems` for the exact replay command and link. |
| how to require readiness in CI | `python3 -m argos report --require-ready` writes all four files, then exits 1 if signature is blocked or evidence is incomplete. Read `verdict`, `counts` and `open_bugs` in the new `result.json`. |
| exported functional and code coverage | `python3 -m argos coverage show` or `index.html#coverage`. Report missing and stale exports. |
| version changes | `index.html#progress`. Compare both counts and denominators and check whether the test bench changed. |
| what to do now | `python3 -m argos next` |

## How to say it

1. The verdict of the first line, in their language, without softening it. "Do not sign" stays "do not sign".
2. The one thing that matters most: the open bug in one sentence, or the largest hole.
3. A table of at most five rows, only if they asked for the whole picture: the question, the answer, the figure. Take the rows that are not "yes" first.
4. What they can do now. Their own part, not the work of the agents.

Copy the figures as they are: never round, never add two of them, never turn "431 of 434" into "almost all". When a line says `old`, say that it was measured on an earlier version.

For one requirement: its sentence in the specification, what is there, what is missing, and what would bring it. Not the seven steps one by one.

For a summary to send: at most ten lines, the verdict first, then the bugs, then what is left and for whom. Show it, and let them send it.

## What the results do not say

If they conclude "so there is no bug left", correct it kindly. Nobody can prove that. Say what was tried, how well mistakes are noticed, and what is not covered: `python3 -m argos report` has the list in its tab Help.
