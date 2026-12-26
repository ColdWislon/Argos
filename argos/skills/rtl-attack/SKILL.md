---
name: rtl-attack
description: How to look for bugs in RTL from a given angle (collision, boundary, interrupted, stall, order, stale, fsm, register, width, reset, crossing, longrun, silence), and how to turn a suspicion into a failing test. Use when hunting bugs in SystemVerilog or explaining a failure.
user-invocable: false
---
# Attacking RTL

## Method

1. Read the clause first. Write what it requires for this piece of logic, in your own words.
2. Read the RTL line by line. For each condition, ask: when is it true at the same time as another one? When does it become true one cycle too early or too late?
3. Look for what is **missing**. The most expensive bugs are not on a line, they are a line that nobody wrote: the case that is not handled, the flag that is not cleared, the comparison that forgets what changes in the same cycle. Injected faults cannot reveal them, only you can.
4. Write each suspicion as a sequence at the pins: state, events, cycles, and what a correct device would show.
5. Try it. The crossing engine aligns two events for you: `argos run <test> --seed 1 --count 4 --aim "push=wr_wmark push>wr_wmark:1"`. It says how many times each crossing was seen at the pins. Zero means that nothing was tried yet.

Suspicions are cheap, claims are not. Models that review RTL without simulating it rarely miss a bug, but they often accuse correct code. Only a failing test decides.

## Angles

`references/angles.md` gives, for each angle, how it looks in RTL and what to try. Read only the section you need.

## A failure to explain

- Take the first failing check. The later ones are often consequences.
- The message names the rules applied since the last good comparison, each with its cycle. The first one is the prime suspect. Read its requirement.
- `argos run <test> --seed <n>` prints the events around that cycle, and the last ones of each kind. Look for two of them in the same cycle, or one cycle apart.
- Replay the events by hand through the RTL, then through the clause. The first point where they part is the answer.
- If the model is right, claim. If the stimulus broke the protocol, or the model misreads the clause, say which file and why, and leave the correction to the agent who owns it.

After a confirmed bug, write a temporary fix: `argos fix <BUG> <file.json>` with `[{"file": "x.sv", "old": "...", "new": "..."}]`. It applies to a copy, never to the design. It lets the hunt go on, because a bug often hides another one.
