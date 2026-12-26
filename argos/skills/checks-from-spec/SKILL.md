---
name: checks-from-spec
description: How to write a UVM reference model and checks from the specification alone, record evidence per requirement, declare events and states to cross in time, and answer the A or B questions. Use when writing or correcting a scoreboard, a model, assertions, or the events file.
user-invocable: false
---
# Checks that come from the specification

A working example: `demo/tb/evq_env.svh`. Copy its structure.

## One cycle at a time

One monitor samples all the pins of the block on the same clock edge and sends one item per cycle. For each item the model:

1. computes what every output must be in this cycle, from its state **before** the cycle, and compares;
2. then applies what the cycle changes, in the order the specification gives.

A scoreboard that compares transactions cannot tell which of two events came first in the same cycle. It ends up with a tolerance, and the tolerance hides the bug.

With an existing transaction-level environment, add this cycle monitor next to it. Start with the outputs that have the simplest rule (ready, irq, error), then the registers.

## Project-specific transactions

Derive the transaction types, identities, state machines, operating modes, timing limits and coverage goals from this project's approved requirements. Keep the decoder, rules and tests in the verification project. If the project uses the optional `[monitor]` section, export the results to `monitor.json` in the run directory using the format in the README. Declare any checker sources outside the HDL file list in `[monitor] sources` and protect them with `[wall] checks`. Ask the owner to apply configuration changes. Keep the cycle checks and requirement evidence in place.

## Recording evidence

```systemverilog
import argos_pkg::*;

argos::tick();                                   // once per clock cycle, in the cycle monitor, before anything else
argos::ev("push", $sformatf("%h", t.data));      // an event seen at the pins
argos::state("fill", "full");                    // a state to cross the events with
argos::state("mode", mode.name(), 1);            // the 1 says that it is a configuration

// the requirement is visible now
`argos_check("REQ-009", "CHK_NO_WAIT", t.pready, "unexpected wait state")

// the rule acts now, its effect will show later
argos::fired("REQ-027", "level");
// ... later, when the pins show it
`argos_observe("level", "REQ-016", "CHK_STATUS", got == exp, $sformatf("got %h, expected %h", got, exp))

argos::finish();                                 // once, in the report_phase of the base test
```

`fired` and `argos_observe` go together. A rule that was applied and never observed proves nothing, and it is not counted. When a comparison fails, the message names the rules applied since the last one, each with its cycle: the first suspects.

Give one name to each thing that can be observed on its own. Compare a status register bit by bit, with one name per bit, or every failure will accuse the wrong rule.

A rule that says "nothing changes" (a write to a read-only register, an access to another slave) is fired on everything it must not change.

For a property on the pins:

```systemverilog
`argos_property("REQ-013", CHK_IRQ_LATE, clk, rst_n, |(stat & ien), ##1 irq)
```

## Events and states

`python3 -m argos events help` shows the format of the file. Rules:

- An event is what the pins show, or what the model deduces from them. Never what a driver intends.
- One event per thing that can disturb another: each command, each configuration write, each acknowledge, reset, error, and the internal events the specification names (timeout, watermark).
- Split an event when its value matters. "The threshold is written with the current level plus one" is another event than "the threshold is written".
- Declare impossible only what a clause excludes, and quote it. If the simulation sees it one day, `argos cross list wrong` says so: the reason was false, or the stimulus is illegal.

## What makes a check useless

- `if (!busy)`, `if (no other event)`: the interesting cycles are skipped.
- A range or a delay "to be safe". If the clause gives a number, compare with the number.
- Expected values that come from the driver, the sequence, a backdoor read or the RTL.
- `$display` or a warning instead of an error.
- A comparison that never happens because the item never arrives. Bound every wait, and check at the end of the test that nothing is left in the queues.
- Clearing the model on reset without checking the outputs during the reset.
- A protocol checked only by the VIP that also drives it: if it misreads the protocol, both sides agree. Add your own checks on what matters.

## Two devices, A or B

`argos ask` shows the events, then the pins where the two devices differ. Find the requirement that decides, replay the events in your head from the last reset or flush, and compute the value. Answer `both` only if a clause leaves the value free, for example data that no valid qualifies. Answer `silent` when no clause decides: it becomes a question for a person. If a pin has no meaning outside some cycles, tell the person to declare it in `[valid]` of `argos.cfg`, with the clause.

## When the regression fails after your change

Read the clause again, then the events that `argos run` prints. If the model applies the clause, leave it: the design is wrong, or the clause is. Loosening the check until the test passes is the one thing you must never do.
