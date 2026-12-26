---
name: uvm-environment
description: How to build or adapt a UVM environment for Argos, from the ports of the block and the VIPs. Use when there is no environment yet, or when connecting an existing one.
user-invocable: false
---
# The environment

`argos/example` is a complete small environment that compiles (`demo/tb` in the kit). Start from a copy.

| File | Holds | Who writes it |
|---|---|---|
| `<ip>_if.sv` | interfaces, no logic | stimulus |
| `<vip>_agent.svh` or the VIP | sequencer, driver, monitor | stimulus |
| `<ip>_env.svh` | cycle monitor, model, checks, events | **oracle only** |
| `<ip>_ops.svh` | operations, starting states, crossing engine | stimulus |
| `<ip>_tests.svh` | base test, crossing test, traffic test, long test | stimulus |
| `<ip>_tb.sv` | clock, interfaces, instance of the design | stimulus |

Declare the file of the checks in `[wall] checks` of `argos.cfg`, so that only the oracle can change it.

## Hierarchy

Keep new verification code under `tb/` in the parent repository. Use the RTL from the pinned source checkout. If a dependency provides a bench, wrap or adapt it in the parent project. Leave the dependency untouched.

Set `[project] top` to the DUT module type. Elaborate the bench module with `-top` or `--top-module`. For custom commands, declare `[project] tb_top`. Instantiate the DUT inside the bench, for example `my_ip dut (.clk(clk), .rst_n(rst_n), ...);`. Preserve the instance names of existing benches. Check the actual paths in the run's `dut_instances` field and run `argos doctor`.

## Rules

- Agents can be passive: the driver and the sequencer exist only if active, the monitor always.
- The configuration of an agent is an object built by its parent. The virtual interface comes from `uvm_config_db`.
- Objections only in the test.
- The base test calls `argos::finish()` in its `report_phase`. Without it a run has no verdict.
- After the body of each test, read back every register and empty the queues: the last operations must show too.
- Drivers can start transfers back to back, with no idle cycle, and give up after a bounded wait with an error.
- A driver that sees a reset goes back to idle at once.
- Nothing refers to a signal inside the design. `argos guard` looks for it.
- No `#delay` in sequences: count clock cycles. A reset may fall between two edges, on purpose.

## With VIPs

Keep the VIP as it is and wrap it: an adapter component receives the items of its monitor and calls `argos::ev`. Operations start the sequences of the VIP on its sequencer. Sample the pins for the cycle monitor directly from the interface, not through the VIP: its items arrive at the end of a transfer, too late to know what happened in each cycle.

## First steps

1. `python3 -m argos doctor` until everything is ok. It breaks the design on purpose and checks that the test fails.
2. One operation per interface, one starting state, and a crossing test with `go(50)`.
3. The oracle writes the checks of the output pins, then of the registers.
4. `argos regress`, then `argos next`.
