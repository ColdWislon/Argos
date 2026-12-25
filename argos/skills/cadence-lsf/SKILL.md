---
name: cadence-lsf
description: Configuration and troubleshooting of Argos with Cadence Xcelium, IMC, vManager and IBM Spectrum LSF. Use when setting up argos.cfg, when a build or a job fails, when a run has no verdict, or when somebody asks for waves or coverage.
user-invocable: false
---
# Xcelium and LSF

`argos.cfg` holds every command. `python3 -m argos doctor` tries them one by one and says which assumption is false. Run it after each change of tool version, queue or file list.

## The two commands

- `[sim] build` compiles and elaborates into `{build}`. `{files}` is a file list that Argos writes: the project's own list with some RTL files replaced by copies. Do not add the RTL again.
- `[sim] run` starts one simulation from the directory `{dir}`, with `{seed}`, `{log}` and `{args}`. Pass `{args}` as they are: they carry the test name, the injected fault and the evidence file.

Several simulations share one elaborated snapshot. They only read it.

## LSF

- One job array per batch. `max_jobs` is the number of elements that run together: keep it below the share of licences.
- Short simulations are packed so that one element lasts about `chunk_s` seconds.
- `bsub` holds the site options: queue, memory, licence resource, project.
- A job killed by LSF (memory, run limit) is tried again, then reported as "no verdict". It never counts as a pass, nor as a detected fault.
- Results are read from the disk. If the shared disk is slow to show new files, raise `grace_s`.
- For anything longer than a few minutes: `argos bg <command>`, then `argos wait`.

## When something fails

| Symptom | Look at |
|---|---|
| `bsub refused the job` | the queue, the project, the resource string in `[farm] bsub` |
| every run without verdict | `run.out` in the run directory, then `lsf.<n>.out` under `work/farm/` |
| "no UVM summary" | the test stopped early: `$finish` called by the RTL, a missing objection, a wrong test name |
| "no evidence file" | `argos::finish()` is not called, or the simulation was killed |
| `*E,NOSNAP` | the run does not use the same `-xmlibdirname` as the build |
| `CUMSTS`, "timescale directive missing" | add `-timescale 1ns/1ps` to the build |
| "the copy does not behave like the design" | report it: a copy with every fault off must be transparent |
| "the pins are not observed" | `argos_pins.sv` must be compiled with the design. A library compiled apart (`-makelib`) hides the RTL from Argos |
| `argos guard` says that the wall is not active | Trust the folder in Claude Code or Copilot. Avoid `claude -p`. In VS Code enable `chat.useHooks`. Older versions may also require `chat.useCustomAgentHooks` if available. |

## Waves

Argos does not keep waves. Take the command in `cmd.sh` of the run directory and run it by hand with your usual probe script (`-input probe.tcl`, the build needs `-access +r`). The same seed gives the same simulation.

## Coverage

Argos does not steer by coverage. Coverage says that a line was executed, not that somebody would have noticed a mistake in it. Use it as an alarm: a line that is never executed is a hole. If the process of the project asks for the numbers, add `-coverage all` to the build and `-covworkdir {dir}/cov_work -covtest run -covoverwrite` to the run, then merge with IMC. A vManager session can start the same tests: keep Argos for the verdicts and the evidence.
