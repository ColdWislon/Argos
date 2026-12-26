---
name: provoking-events
description: How to make difficult situations happen in a UVM environment - operations crossed at every distance in cycles, starting states, values around the limits, configuration changes on the fly, long runs. Use when injected faults are never exercised or never visible, when crossings are missing, or when writing sequences.
user-invocable: false
---
# Making things happen

Verifying a configuration once is not enough. Most bugs that survive need two events at a precise distance, in a given state. Random traffic reaches these cases by luck. The crossing engine of `argos_pkg` aims at them.

## Operations

An operation is one thing the outside world can do. Extend `argos_op`:

```systemverilog
class op_flush extends my_op;
  function new(); super.new("flush"); endfunction       // the name of the event it causes at the pins
  virtual task prepare(); ... endtask                   // makes it possible, before the timing matters
  virtual task run(); ... endtask                       // does it, once, as fast as the protocol allows
endclass
```

- Keep `run()` short: one transfer if possible. What does not depend on the timing goes in `prepare()`.
- Several operations may cause the same event: `super.new("wm_by_write", "set_wm")`. Give each way its own operation.
- An event that nobody causes directly (a timeout, a watermark) needs an operation too: prepare the threshold, then trigger it.

Put them in a class that extends `argos_crosser`, implement `clocks(n)`, add the operations with `add()` and the starting states with `add_start()`. A test calls `go(rounds)`. See `demo/tb/evq_ops.svh` and `evq_tests.svh`.

The engine runs pairs and triples with a random offset. `argos cross go` gives it the list of the missing crossings: it moves the offset until the pins show each one. What it cannot reach, it reports. The runs that reached rare crossings are kept in the ledger, and belong to every regression from then on.

When [crossings] has triples = yes, three different base events observed in the same cycle count as a target. Use argos cross list triples and --aim "push=flush=write" to move both offsets. Pairwise hits in separate cycles do not count. After automatic search, focus on unseen high-risk combinations before rare ones.

To see one crossing now: `argos run <test> --seed 1 --aim "push=flush"`.

## From an unnoticed fault to an operation

| `argos weak` says | What is probably missing |
|---|---|
| priority, never exercised | both events in the same cycle: two operations on different interfaces, or a prepared internal event |
| late, stale | the source of the value changes in the cycle just after it is used |
| missing-term | the state in which only this term blocks: find it, make it a starting state |
| off-by-one, compare | the exact limit, one below, one above |
| missing-reset | a reset in the middle of real work, then a read of every register before anything is written |
| missed-update, never | the feature is never used, or its effect is never read back |
| always | the situation in which the condition is false |

## Values

Choose them from the state, not from the whole range: the current level plus or minus one, the counter just before its limit, the address just outside the window, the length that ends on the boundary. One value in three at random keeps the surprises.

Compute a value in `run()` if it must fit the state of that moment, and in `prepare()` if the exact cycle matters more.

## Habits that hide bugs

- Waiting until the block is idle before each operation.
- Reading the status long after the event, when everything has settled.
- One configuration per test, written once after reset.
- Reset only at the beginning.
- A master that drives its shared signals only for this slave. On APB, `penable` also rises for the others.
- A receiver that is always ready, or never for long.
- The same order every time: configure, start, wait, read.
- Clearing every flag before looking at the next one.
- Enabling everything at once: some behaviours show only when others are absent. The engine drops a random part of the operations for each seed.

## Long runs

Some bugs need many events: a counter that wraps, a credit that leaks, a timer near its maximum. Write one test that lasts, with a shortcut only if the specification gives one. Run it with few seeds.

## Before you finish

`argos run <test> --seed 1 --count 6`, then `argos regress`, then `argos recheck` for the faults you aimed at: it uses the runs of the last regression. A new failure is either a bug or an illegal stimulus: read the protocol clause and find out which.
