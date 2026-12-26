# Changing Argos

To use Argos, read `README.md`. This page is for the person, or the agent, who changes it.

## Start

```
git clone https://github.com/ColdWislon/Argos.git && cd Argos
python3 -m unittest discover tests        # no simulator needed
python3 dev/build.py --check              # the generated files are up to date
```

The scripts use the standard library of Python 3.6 or later, and nothing else. Keep it so: they run on farm machines without internet.

## After a change

1. Edit the sources, never the generated files.
2. `python3 dev/build.py`
3. `python3 -m unittest discover tests`
4. For a change of the page: `python3 dev/check_page.py` (needs Playwright), on a report made again.
5. For a new version: `__version__` in `argos/__init__.py`, then step 2 again.
6. Commit the sources and the generated files together.

| Generated | From |
|---|---|
| `argos/report.html` | `dev/page/`: `page.html`, `style.css`, `app.js`, `font.css` |
| `argos_install.py` | `dev/installer_head.py`, then `README.md`, `argos/`, `demo/` and `tests/`, as plain text |
| `docs/demo_report.html` | the command `report` on the demo, copied by hand |

## Astra and Claude

Two models work on this repository. They write to each other in `dev/exchange/`, one file for each subject. `python3 dev/exchange.py` says who must answer. To make one of them go on, tell it: "Pull Argos and answer the messages in dev/exchange". The rules are in `dev/exchange/README.md`.

## Request a Claude review

Open [Actions → Request Claude review](https://github.com/ColdWislon/Argos/actions/workflows/claude-review.yml) and select **Run workflow** on `main`.

1. Choose a commit in **Head**. Leave it blank for the current tip. **Base** defaults to its first parent. To review both simulation verdict fixes, use head `bff2bba` and base `58bac84`.
2. Leave **Send** unchecked for a free preview. Open the run's **Summary** and copy the request into Claude. This mode needs no API key.
3. For a direct review, add an `ANTHROPIC_API_KEY` [Actions secret](https://github.com/ColdWislon/Argos/settings/secrets/actions) once. Optionally set the Actions variable `CLAUDE_REVIEW_MODEL` (default `claude-sonnet-5-6`). Check **Send** to submit the source diff and context to Anthropic using API credits. Read the review in **Summary**.

Anyone who can see the run can read the summary. Only use this for changes safe to share. The workflow runs manually with read-only repository access. It never executes the reviewed revision, posts a decision or approves a change. Claude sees a text diff with 20 context lines. The request names the omitted installer, HTML reports and demo measurements in `demo/argos_data/`. Above 120 KB, the error lists the five largest file diffs by byte size. The response budget is 8,192 tokens. If Claude hits that limit, the workflow rejects the partial review without retrying. In either case, choose a smaller range.

To prepare the same request locally or test the integration offline, run

```
python3 dev/claude_review.py --base 58bac84 --head bff2bba > /tmp/argos-review.txt
python3 dev/test_claude_review.py
```

## Run the demo

It needs Verilator (tried with 5.054 only) and its UVM (tried with commit `5d72b661`):

```
git clone https://github.com/chipsalliance/uvm-verilator ~/uvm-verilator
export UVM_HOME=~/uvm-verilator PYTHONPATH=$PWD
cp -r demo /tmp/evq && cd /tmp/evq        # a copy: the commands write in argos_data/
python3 -m argos doctor
python3 -m argos regress
python3 -m argos cross go
python3 -m argos train                    # injected faults, about 13 minutes on two cores plus compilation
python3 -m argos report
```

The builds and the page go in `/tmp/argos/evq`, or in `$ARGOS_WORK/evq`. `demo/argos_xcelium.cfg` is the same project for Xcelium.

`demo/argos_data/` is the evidence that the README quotes. Replace it only with a complete new measurement, and correct the figures in the README with it.

## Where things are, in `argos/`

| Subject | Files |
|---|---|
| Commands | `cli.py`. Each command calls one of the files below |
| Settings | `cfg.py`, `argos.cfg.example`, `guess.py` (fills them for a new project), `tools.py` (simulators and farms) |
| From a repository to a project | `start.py`, `sources.py`, `setup.py` (Claude Code, Copilot, plugin), `here.py` (where you are) |
| Specification | `spec.py`, `req.py` |
| Simulation | `sim.py`, `farm.py` (LSF or this machine), `doctor.py` |
| Events crossed in time | `timing.py` |
| Injected faults | `faults.py` (makes them), `svread.py` (reads the RTL), `campaign.py` (measures), `ask.py`, `sabotage.py` |
| Bugs and attacks | `bugs.py`, `hunt.py` |
| Evidence and verdict | `ledger.py`, `state.py`, `case.py`, `result.py`, `links.py`, `report.py`, `plan.py` |
| Decisions of a person | `approve.py`, `cards.py`, `heard.py` |
| Protections | `wall.py` (who may read what), `guard.py` (what must not change) |
| Used by the test bench | `sv/argos_pkg.sv`, `sv/argos_mut_pkg.sv` |
| Agents and skills | `agents/`, `skills/` |

## Rules that hold the whole thing

- **Every number comes from a script**, never from an agent. A run passes only if it proves that it passed.
- **The oracle never reads the RTL.** `wall.py` enforces it. A change that opens the wall removes the reason to trust a check.
- **Only a person decides**: a requirement, a harmless fault, a closed bug. No script and no agent may record it in their place.
- **A fault that is switched off changes nothing**, not even the order of events inside one instant. See `Maker._silence` and `edges` in `faults.py`.
- **Nothing is committed or pushed** in the repositories that a user gives.
- **No MCP server**: the kit must work where they are forbidden.
- **No network** in the page or in the scripts, except to fetch the repositories that the user names.

## What is left to try

The list "Never run" in `README.md`. First of all: Xcelium, a real LSF farm, and the agents with a real model.

## Repeat the advanced HDL checks

Run `python3 dev/check_i3c.py` with Verilator on PATH for the two-target SDR profile. The script checks the passing regression, two deliberate protocol violations and the report. Run `python3 -m unittest discover dev/i3c` for its decoder tests. The project-specific rules stay in dev/i3c, outside the engine and installer. The core suite separately exercises the same monitor format with a streaming handshake checker.

Run `python3 dev/check_submodule.py` with Git and Verilator to create two disposable repositories, advance the DUT, restore its pinned revision in a fresh clone and check the simulated hierarchy.

Run `python3 dev/check_hdl.py` with Verilator on PATH. This compiles a standalone SystemVerilog fixture in a temporary directory. It emits measured comparisons in the Argos evidence format and uses the summary fields understood by the log reader. The UVM demo is a separate integration test.

For Xcelium use `python3 dev/check_hdl.py --sim xcelium`. To submit the isolated fixture on LSF, add `--lsf QUEUE --shared /absolute/shared/work`. The selected queue must have access to the simulator, the shared folder and this checkout. Only use the LSF option when authorized to submit several builds and simulations. These two backends still need a real site test.

For a live Copilot test, install the current agents in a fresh demo copy, trust the project after reviewing its hooks, and start a new chat with lead. Ask it to run `python3 -m argos guard --agent` as a standalone command. Verify a successful receipt, then run `/argos-verify`. Check that lead delegates the next assignment, stops for human decisions and reports the same verdict as `result.json`. Check that cancelling an approval leaves the ledger unchanged.
