---
name: argos-bug
description: Explains a bug found by Argos, cycle by cycle, and writes the ticket for the designer, ready to paste in Tuleap, Jira or a mail.
argument-hint: "[BUG-001]"
---
# One bug, for the person who must correct it

`python3 -m argos bug` lists the bugs. `python3 -m argos bug BUG-001 --ticket` gives everything that is known on one of them, in plain text.

## To explain it

1. One sentence: what the block does wrong, and when. In the words of the specification, not in those of the test bench.
2. The clause that it violates, quoted.
3. The diagram of the cycles as it is in the ticket, in a code block. Then what happens in the column between bars: this is where it is decided.
4. The command that shows the failure again.

If they doubt it, do not defend it. Look at the clause and at the diagram with them. A bug can be wrong: the specification may allow this case, or the test may do something illegal. Then `python3 -m argos bug BUG-001 --full` shows what the skeptic checked. If the specification is silent, it is a question for them, not a bug.

## To send it

Give the ticket whole, in a code block, so that they can copy it. Translate only if they ask, and never the names of signals, the commands or the lines of code. The change shown under "Where to look" made the failure disappear on a copy. It is a hint, not the correction: the designer decides.

You do not send anything yourself.

## When the RTL is corrected

`python3 -m argos fixed BUG-001 --by <name>` removes the temporary correction, runs the test of the bug on the new RTL and closes it if it passes. Then the agent `lead` runs a regression: the evidence of the old version does not count any more.
