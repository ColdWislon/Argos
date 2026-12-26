---
name: verilator-linux
description: Argos with the open simulator Verilator, and on one Linux machine without LSF. Use when argos.cfg must be written for them, when a Verilator build or a local run fails, and to know what Verilator does not show.
user-invocable: false
---
# Verilator, and a machine without LSF

`argos start` takes what it finds: Xcelium if `xrun` is in the path, else Verilator, and LSF if `bsub` is there, else this machine. To change afterwards:

```
python3 -m argos config sim verilator        # or: xcelium
python3 -m argos config farm local           # or: lsf
python3 -m argos doctor
```

The four combinations work, and the evidence is of the same kind. It is not shared: another simulator is another version, so run the regression again.

## Verilator

- It has no UVM of its own. `git clone https://github.com/chipsalliance/uvm-verilator`, then `export UVM_HOME=<that folder>`. Or give this address to `argos start` after the address of the block: it goes in `sources/`.
- Tried with Verilator 5.054 and UVM 1800.2-2020. An older one may not build UVM.
- UVM is compiled without DPI: `+UVM_MAX_QUIT_COUNT` is ignored, Argos stops the runs itself. The backdoor access to registers (`uvm_hdl_read`, `uvm_hdl_deposit`) does not work.
- The first build takes minutes, because UVM becomes C++. With `ccache` in the path, the next ones are much shorter.
- `-j` in `[sim] build` is the number of C++ compilers. Each may take 2 GB: lower it if one is killed.

What it does not show, so say it in the report of a block signed with Verilator only:

- **No X and no Z.** Before the reset everything is 0. A register without a reset looks right at the start: only the resets in the middle of the traffic show it.
- **Covergroups** may be ignored. Argos counts its crossings in its own package, so nothing is lost there.
- A test bench that reads a signal in the very step where it changes may give another result than Xcelium.

| Message | Cause |
|---|---|
| `%Error: ... uvm_pkg.sv: Cannot find` | `UVM_HOME` is not set, or is not the folder that holds `src/` |
| `%Error: Unsupported: ...` | a construct that this version does not read. Write it more simply in the test bench. In the RTL, tell the person |
| `Killed`, `cc1plus` | not enough memory: lower `-j` in `[sim] build` |
| `%Error: ... Duplicate declaration` | the file list compiles UVM too: remove it from the list |

Waves: add `--trace-fst` to the build and `$dumpfile`, `$dumpvars` to the top of the test bench, then run the command of `cmd.sh` by hand.

## One machine

- `max_jobs` is the number of simulations together: the cores, or the licences of Xcelium if they are fewer.
- A job that lasts goes behind: `python3 -m argos bg train`, then `python3 -m argos wait`. It goes on when the terminal closes. `python3 -m argos stop` ends it with its simulations.
- A simulation that hangs is stopped after `timeout_s`.
- When time is short: fewer seeds in `[tests]`, `sample = 150` in `[faults]`. The report always says how many were done.
