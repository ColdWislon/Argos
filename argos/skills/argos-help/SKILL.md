---
name: argos-help
description: Explains Argos - how to install it and start, what each agent does, what a word or a message means, what to do when something fails.
argument-hint: "[your question]"
---
# Help on Argos

Answer the question that was asked, in the person's language, in a few sentences. Do not recite this page.

## In one minute

Argos looks for bugs in a digital block, then shows why a quiet result can be trusted. Imported coverage can guide stimulus. A covered event alone does not establish that a mistake would have been noticed.

The specification becomes requirements. An agent who never sees the RTL writes the checks. An engine crosses the events in time. Faults are injected to test the environment itself. Hunters attack the RTL. A script, `argos next`, decides what comes next, and a person decides what the specification means and what is accepted.

## Start

| Step | Where |
|---|---|
| lost? `python3 -m argos` says where the project stands, in five steps, and the one thing to do now | terminal, or ask `guide` |
| from a repository, Git or SVN: `python3 argos_install.py start <address>`, or `/argos-start <address>` with the plugin. It makes a folder that is ready to open | terminal or chat |
| with the plugin: agent `guide`, "Put Argos in this project" (`/argos-start`). It does the next three lines with you | chat |
| without it: copy the folder `argos/` of the kit next to your test bench, go there, then `python3 -m argos setup --for copilot` | terminal |
| `python3 -m argos config` lists the lines to check, then `python3 -m argos doctor` tries them | terminal |
| `python3 -m argos spec import` | terminal |
| in a trusted project, use `/argos-verify` in VS Code or ask `lead` to verify or continue. Preview with `python3 -m argos auto --plan` | chat or terminal |
| answer and accept: agent `guide`, or `python3 -m argos decide` | chat or terminal |
| `python3 -m argos report` | terminal |

To try it without your own block, with the kit: `cp -r argos demo/`, `cd demo`, the same `setup`, then open the folder `demo` in the editor. Without a simulator, the decisions, the bug, the questions and the help already work there.

## Who does what

`lead` hands the work out. `reader` turns the specification into requirements, `second-reader` checks that it can be read in one way only. `oracle` writes the model and the checks, without the RTL. `stimulus` makes situations happen. `hunter` attacks the RTL. `skeptic` tries to refute each bug. `saboteur` breaks the design on purpose. `guide` helps you.

## Words

- **Crossing**: two events at a given distance. `push=flush` in the same cycle, `push>flush:1` one cycle later.
- **Impossible**: a crossing that the specification excludes. Nobody looks for it any more, so a person accepts the reason.
- **Injected fault**: a small mistake made on purpose in a copy of the RTL. `visible` means that the pins changed and no check complained: a hole. `absorbed`: it never reached the pins. `unexercised`: no test went there.
- **Settled**: a fault declared harmless, with an argument.
- **Card**: what is shown to you for one decision. Things that are judged with the same page open share a card.
- **Blind exam**: faults that no agent has ever seen. The only rate worth quoting.
- **Wall**: the hook that refuses the RTL to the oracle.
- **argos_data**: the memory of the project, to keep in Git. **work**: simulations and report, can be erased.

## What a person must do

Nothing is accepted in your place: the reading of the specification, the situations declared impossible, the harmless faults, the questions. Until then no check is written for a requirement, and the blind exam is refused. Agents cannot do it, on purpose. A decision can be changed: `python3 -m argos card REQ-012` shows it again.

## Something is wrong

| Message or symptom | What to do |
|---|---|
| "the wall between the agents is not active" | trust the folder: in a folder that is not trusted, Copilot ignores hooks without a word. Then start a new conversation |
| `environment variable ... is not set` | set it, or write the path in `argos.cfg` |
| `bsub refused the job` | queue, project or resource in `[farm] bsub` |
| no Xcelium, or no LSF | `python3 -m argos config sim verilator`, `python3 -m argos config farm local`. Verilator needs a copy of UVM, `python3 -m argos doctor` says how |
| stop a long job | `python3 -m argos stop` |
| every run "without verdict" | read `run.out` in the run directory. Often a wrong test name, a licence, or `argos::finish()` that is not called |
| "no run has passed on this version" | `argos triage`: a bug to claim, or a mistake of the environment |
| a test fails after a change of the specification | the RTL may still follow the old text: `argos spec diff` |
| "no hook saw this command", or an answer that "did not reach Argos" | choose the agent `guide`, trust the folder, start a new conversation. Or `python3 -m argos decide` in a terminal |
| a word such as `lead` or `guide` is missing in the list of agents | the folder open in the editor is not the one where `setup` ran, or the plugin is not installed |
| anything about the installation | `python3 -m argos doctor` names the step that fails |

## The specification changes

Replace the document and run `argos spec import`, then `argos spec diff`. The requirements that depend on the text go back to the reader, then to you, then to the oracle.

## Be honest

- Nobody can prove that all the bugs were found. Never say it.
- Simulation of RTL only: clock domain crossings, gate-level timing and power need other tools.
- `python3 -m argos help` lists every command. If the answer is not here nor in a command, say that you do not know.
