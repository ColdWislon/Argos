# Argos

Agents and skills that verify a digital block with UVM. Simulator: Xcelium or the open Verilator. Machine: an LSF farm or one Linux computer. They work in Claude Code and in VS Code with Copilot.

The goal is not to reach 100 % coverage. It is to find the bugs, then to show a person why a quiet result can be trusted.

## Use it

Take the kit: `git clone https://github.com/ColdWislon/Argos.git`. To use Argos you only need one file of it, `argos_install.py`, and Python 3.6 or later: nothing else is downloaded, so you can also copy that file to a machine without internet.

**1. Give it the repository of your block**, Git or SVN:

```
python3 argos_install.py start https://server/ip/uart.git
python3 argos_install.py start svn://server/ip/uart/trunk
```

With a Git DUT, Argos creates a verification repository in `uart-argos/`. It registers the design as a Git submodule under `sources/uart/` and stages `.gitmodules` and the exact DUT commit. Argos never commits or pushes the project. It discovers the RTL, clock, file list, specification and existing tests. Keep your own bench, interfaces and checkers in the parent project under `tb/`.

**2. Open `uart-argos` in VS Code** and trust it. In the Copilot chat you see two agents. `guide` talks to you. `lead` does the work, with the others.

| You write | To | What happens |
|---|---|---|
| Check the configuration with me | `guide` | it asks what it cannot guess: the options of `bsub` and `xrun`, if you use them |
| Verify this block | `lead` | the specification is read and becomes requirements |
| What waits for me? | `guide` | you accept or refuse this reading, on cards |
| Go on | `lead` | checks, crossings in time, injected faults, attacks on the RTL. Again after each of your decisions |
| Can I sign? | `guide` | the verdict, what is left, the bugs with a ticket for the designer |

**3. Lost?** In that folder, `python3 -m argos` says where you are and the one thing to do now:

```
uart, from the repository to the signature

  done  1. Bring the project        uart main 613d81f084
  done  2. Check the configuration  it works
  NOW   3. Read the specification   42 requirements, 42 wait for you
        4. Let the agents work      3 tasks left for them
        5. Decide and sign

To do now
  In the chat, agent guide: "What waits for me?"        or: python3 -m argos decide
```

| Your case | What to add |
|---|---|
| One branch, tag or revision | `#v1.2` or `#1234` after the address |
| Several blocks in the repository | `--block ip/uart` |
| Design, specification and test bench live apart | give several addresses, Git and SVN together if you like |
| You already have a working copy | Give its folder. Git repository roots use committed files in a separate submodule. Other folders stay in place. |
| Claude Code instead of Copilot | `--for claude`, then `claude --agent guide` or `claude --agent lead` |
| No test bench | nothing: the agents write one |
| No Xcelium, or no LSF | nothing: it takes Verilator if `xrun` is not there, and this machine if `bsub` is not there. See below |
| The designer delivers a new version | `python3 -m argos sources update`. It says what changed, and what must be done again |

Git and SVN handle authentication. Use credential-free URLs. A local Git path creates a file URL that other machines may not be able to access. Use a shared remote URL for team projects. SVN sources remain separate checkouts.

### Reproduce a DUT revision

When you start from a local Git working copy, Argos reports uncommitted changes and the exact commit it uses. A local submodule URL depends on that path and Git can block file transport even on the same machine. Use the repository's server URL for a shareable project. Argos respects your Git transport policy.

For a dedicated bench directory such as `tb/`, `start` copies the bench into the parent project, adjusts the check paths and writes a parent compile list when it can resolve the upstream list. Review the paths and compile order before simulation. Merge future bench changes separately. If the source tree mixes RTL and tests, copy only the bench and update `[project] files`, `[wall] environment` and `[wall] checks`. Agents cannot edit the Git dependency.

Commit the parent project's `.gitmodules`, the submodule pointer, `argos/`, `argos.cfg`, file lists, `argos_data/` and bench together. The DUT keeps its own history. Keep generated `work/` out of Git.

- Clone with `git clone --recurse-submodules <verification-repository>`. After an ordinary clone, run `python3 -m argos sources init` to restore the commits in the parent index, including nested dependencies.
- For an existing Argos project with standalone Git checkouts listed in `[sources]`, run `python3 -m argos sources link` from the verification root. It registers clean checkouts and leaves existing submodule pointers alone.
- Use `python3 -m argos sources update` to try the latest delivery on a branch. Explicit tags or commits remain fixed. Check `python3 -m argos sources` and `git diff --submodule`, then run the regression. Stage the new pointer with `git add -- sources/uart` only when you want to adopt it.

### Instantiate the DUT in the bench

Set `[project] top` to the RTL module, for example `uart_top`. Instantiate it in the parent project's SystemVerilog bench. Compile the RTL from `sources/uart/` and the bench from `tb/`. Select the bench as the simulator top with `-top tb_top` or `--top-module tb_top`. Argos recognizes qualified names such as `-top worklib.tb_top:sv`. For multiple tops (`-top glbl -top tb_top`) or a custom build command, set `tb_top = tb_top` in `[project]`.

The bound observer reports each elaborated instance, such as `tb_top.dut`. When the bench top is known, a simulation without a DUT below it cannot pass. The HTML report and `dut_instances` in `result.json` show the paths. The original RTL stays unchanged.

## Verilator, and Linux without LSF

`start` looks at the machine. You can also choose: `--sim xcelium|verilator` and `--farm lsf|local`, or later in the project:

```
python3 -m argos config sim verilator
python3 -m argos config farm local
python3 -m argos doctor                            # says what is missing
```

Verilator has no UVM of its own. Give its address after the one of your block, and nothing else is to be set:

```
python3 argos_install.py start https://server/ip/uart.git https://github.com/chipsalliance/uvm-verilator
```

Or clone it once and `export UVM_HOME=<that folder>`. On one machine, `max_jobs` is the number of cores, `python3 -m argos bg train` works behind, `wait` follows it and `stop` ends it with its simulations.

Verilator knows no X and no Z: a register without a reset looks right at the start. Sign a block that matters with Xcelium too, the project stays the same.

## Why another flow

Coverage says that a situation happened. It does not say that somebody would have noticed a mistake. An agent that is steered by coverage closes the numbers and leaves the bugs.

Each demo campaign injected 474 faults into the RTL, one at a time. The two ledgers share 444 fault IDs with matching changes. The last column compares just those faults. The conventional results come from the earlier campaign in `demo/before`.

| Environment | Functional coverage | Detected in full sample | Detected in shared sample |
|---|---|---|---|
| Conventional, `demo/before` | 100 % | 340 of 474 (72 %) | 312 of 444 (70 %) |
| Argos, `demo/tb` | not used | 431 of 474 (91 %) | 402 of 444 (91 %) |

The Argos report excludes 40 faults already recorded as equivalent. That leaves **431 of 434 detected (99.3 %)**, including all 29 timing faults. Every measurement has a current design and bench fingerprint. There were no inconclusive measurements or detections without a requirement tag.

The two visible misses change `pready` during reset, where the specification leaves its value free. They remain open for review. A third fault removes the timer restart on a flush in the same cycle as an event. The tests exercised it without exposing its effect at the pins.

The 97 regression runs and eight targeted simulations passed with the temporary fix for `BUG-001`. They covered all 1,091 possible event crossings. **The demo remains blocked for signature.** The original RTL still loses an interrupt when the threshold is written in the cycle where the level reaches it. The conventional environment passes with this bug present.

## What it does differently

1. **The specification decides.** A script cuts it into sentences and table rows. Each one becomes a requirement, with an exact quote, or is set aside with a reason. A second model answers concrete examples without seeing the first reader's answers: where they differ, the text is ambiguous.
2. **Whoever writes the checks never sees the RTL.** A hook refuses the access. Otherwise the check ends up describing the design.
3. **A requirement is verified only at the pins.** The model says "this rule acted here", then a comparison shows its effect. Both are counted, by configuration.
4. **Events are crossed in time.** Every pair of events is wanted in the same cycle, 1, 2 and 3 to 5 cycles apart, in both orders. An engine moves the offset until the pins show it. What the specification excludes is declared with its clause, and denied if the simulation sees it.
5. **The environment itself is tested.** Faults are injected in a copy of the RTL, compiled once: a plusarg switches one on. The others stay silent: they add no event, not even one that lasts no time, and the training checks it on your simulator. Some imitate mistakes in time: wrong priority, one cycle late, one cycle too long, old value. When the pins change and no check complains, the question goes to the specification: which of these two devices is right? A run with a fault stops at its first error, because that error is the result.
6. **Somebody hunts in the RTL.** Injected faults cannot imitate a line that nobody wrote. Hunters attack each piece of logic from several angles. A bug counts only with a test that fails twice, and a skeptic tries to refute it.
7. **A script decides what comes next.** `argos next` gives the open work and the agent for it.

## The result

One question first: can it be signed? The answer is computed once, and it is the same in the chat, in the terminal, in the page, in Jenkins and in the summary for a mail.

```
$ python3 -m argos status
evq. Do not sign: 1 bug is open
  Watermark interrupt lost when WMARK is written in the cycle where LEVEL reaches the new value.
  Then, 114 decisions wait for you, 64 attacks on the RTL were never tried and the blind exam was not taken.

What holds            what was really shown on this version
What is left          for the designer, for you, for the agents, for the machine
What was proven       eight questions, each with yes, part, no or old
```

`python3 -m argos report` writes, in `work/report/`:

| File | For whom |
|---|---|
| `index.html` | you, the designer, a review. One file, no network |
| `summary.md` | a mail, a wiki, the message of a Jenkins build |
| `junit.xml` | Jenkins. One case for each simulation, and one failure for each open bug: the build stays red while a bug is hidden by a temporary correction |
| `result.json` | verdict, design and test bench fingerprint, simulation counts, open bugs and replay commands for CI |

The page has nine tabs:

- **Result** shows the verdict and the events around the failure. Select a metric to inspect its evidence. Use **Open** to isolate outstanding sign-off checks and filter **Next actions** by owner. Copy the summary for a review or the verification shortcut for Copilot.
- **Your decisions**: the same cards as in the chat.
- **Bugs**: expected, seen, why it is a bug, how to see it again, where to look. One button copies the ticket for the designer. Then the map of the attacks on the RTL.
- **Specification**: the text itself, sentence by sentence, with its evidence in the margin. Open a requirement to follow it from its sentence to its check. The same thing as a table shows which kind of evidence is missing.
- **Traceability**: features, tests, checkers, coverage and mutations in five lists that filter each other. Press a requirement: its tests, its checkers, the crossings and configurations seen around it, and the mutations noticed in it. Press a test: what it verifies, and what only this test verifies. "Only the weak points" keeps the requirements and the checkers that never noticed a mutation. The address keeps the choice, for example `index.html#trace?req=REQ-012`.
- **Timing**: each pair of events, at each distance in clock cycles, in all states or in one configuration at a time.
- **Tests**: filter by outcome, then search by test, seed, signature, message, arguments or bug ID. Select a simulation to see its diagnostic and copy the replay command. Round markers target rare crossings. The address links to that run in this report.
- **Detection** shows undetected faults, the blind exam and a separate list of inconclusive measurements. Open `index.html#inconclusive` to see the reasons and copy the retry commands when measurements are missing.
- **Help**: the words, what the evidence does not cover, who does what.

Also useful: `python3 -m argos why REQ-012` for one requirement, `python3 -m argos bug BUG-001 --ticket` for one bug.

### Simultaneous events and complex ports

Add `triples = yes` to `[crossings]` to include every combination of three distinct base events in the timing proof. It starts a new evidence version. A triple is observed once per clock cycle, even if a monitor announces the same event twice. Three separate pairwise hits cannot satisfy it. The same minimum hits and independent runs apply to pairs and triples. For large event sets, consider the cost of enumerating all combinations before enabling this option.

```sh
python3 -m argos cross list triples
python3 -m argos run evq_cross_test --seed 15 --aim "flush=push=wr_mode"
python3 -m argos cross go
```

The crosser varies both offsets within its search budget. Unreached targets remain open. A triple inherits an exclusion from any of its pairs. You can also declare `a=b=c` in the events file with its own reason. Seeing an excluded triple blocks signature. Select **Timing** → **Three events in the same cycle** for counts and links. After automatic search, Copilot receives the remaining targets ranked by missing evidence, high-risk events and rarity.

The pin recorder expands fixed numeric unpacked dimensions in declaration order, including multidimensional arrays. For interface ports list each sampled member. For symbolic unpacked dimensions list each sampled element by numeric index. Directions are relative to the design. This example samples a handshake and two array elements.

```ini
[observe]
bus.ready = output
bus.valid = input
data[0] = output
data[1] = output

[valid]
data = bus.valid && bus.ready
```

A missing mapping for an interface or symbolic array stops preparation. Check that the selected members and indices cover the full protocol. An element-specific validity condition overrides its array default. Pin names stay consistent in signatures, comparisons and diagnostic traces.

### Functional and code coverage

Use an IMC CSV export with counts, or convert the export to one of the following layouts in CI. Keep all required scopes. Argos accepts UTF-8 CSV and uses the counts for comparisons. It rejects percentages alone, inconsistent totals, unknown metrics and duplicate scope/metric pairs. Parent and child scopes stay separate.

```csv
scope,metric,covered,total
top,branch,91,100
top.queue,covergroup,37,40
```

```csv
Instance,Branch,Covergroup
top,91% (91/100),37/40
```

Record the input fingerprint **before** collecting coverage. Keep it with the export from that run. Use the same Argos project for import.

```sh
python3 -m argos coverage stamp > inputs.id
# Run the instrumented regression and export coverage.csv from the merged database.
python3 -m argos coverage import coverage.csv --stamp "$(cat inputs.id)"
python3 -m argos coverage show
python3 -m argos report --require-ready
```

The import replaces the previous export in the work directory. Check **Timing** → **Functional and code coverage** or `result.json` for the measured scopes. A changed input fingerprint invalidates the export. The fingerprint cannot verify that an external file came from the claimed run. Preserve the source database and the export in CI.

By default these measurements are informative. To require targets, add the following optional section to `argos.cfg` and adjust the integer percentages for the project.

```ini
[coverage]
branch = 90
covergroup = 95
```

Each configured metric must be present. Every imported scope with that metric must reach the target. Missing or outdated measurements keep the additional proof open. The stimulus agent uses below-target metrics to plan new scenarios. A person or CI supplies the actual export.

Under **Result**, select **Compare RTL versions** to compare earlier snapshots with the current one. The table shows both denominators, the RTL source fingerprint, the overall simulation fingerprint and temporary fixes. Snapshots predating these fingerprints still contribute to the trend charts.

### Use the report in CI

`python3 -m argos report` writes all four files for every verdict. To require a result ready for human signature, run `python3 -m argos report --require-ready`. After writing the files, this command exits with code 0 for `ready` and 1 for `blocked` or `incomplete`. In Jenkins, publish `junit.xml` and archive the whole report folder in an `always` step so you can inspect failed builds.

Read `verdict` and `ready` in the current build's `result.json`. An open bug or unexplained failure gives `blocked`. Missing evidence or a simulation without a verdict gives `incomplete` when nothing else blocks signature. The original summary fields are still available.

An unresolved refusal, an open hunt hypothesis or a crossing observed despite its exclusion keeps the corresponding proof incomplete. The blind exam reports the number of faults detected out of the number measured. Its completion alone cannot establish readiness.

For each injected fault, Argos compares a test, seed and arguments against a passing reference. A failed comparison, a recognized assertion or a UVM error or fatal diagnostic can detect a fault. A timeout (exit 124) triggers one replay. A second timeout counts as `HANG`. The report counts detections without a requirement tag separately in `faults.unattributed`. These give no requirement credit, even for deliberate violations. Crashes, setup errors, missing pin data, license failures and lost jobs leave measurements inconclusive. Use `argos weak noresult` and `argos explain <key>` to investigate. Repeat the measurement with `argos recheck <key>` for a generated fault or `argos sabotage run` for a sealed violation. Run `argos train` again after an incomplete training campaign.

- `stamp` identifies the simulation inputs, including the specification sources, design, test bench, file list options and run command. `counts` separates `pass`, `fail`, `hang` and `none`.
- `open_bugs` includes the affected requirement and whether a temporary fix masks the bug. Each open bug also fails a JUnit case.
- `problems` contains each simulation that did not pass. Use its `report` path relative to the archived folder, or run its `replay` command from the project. Run numbers belong to that single report. To see all problems, open `index.html#tests?status=problem`.
- A lost job or an incomplete simulation counts as a JUnit error. Run `python3 -m argos retry` to replay every simulation without a verdict on this version, with the original test, seed and arguments. The first verdict replaces the missing result. Generate the report again.

`regress` saves the test list before dispatch and checkpoints completed batches. After an interruption, `argos retry` repeats the unfinished batch and the remaining runs. It leaves saved verdicts and regression history alone. It exits with code 1 if any retried simulation fails, times out or still has no verdict. It exits with code 0 when all retries pass or there is nothing to retry. Check `argos triage` for earlier failures. If an older project lacks a crossing target file, restore it in `argos_data/aims/` before retrying.

A failed check or a nonzero UVM error count overrides a clean summary. A failure on a repeated seed still blocks signature. Argos accepts a temporary fix only after the reproducing test passes. A failed or interrupted replay restores the previous fix.

## The Copilot plugin

Optional. With `start` the agent `guide` is already in the project. The plugin brings the same agent in every project, and can start new ones. Needs Python 3.6 or later, nothing to install.

```
python3 -m argos plugin argos-copilot              # writes the plugin, plain text files
```

1. In VS Code, the command "Chat: Install Plugin from Source" with this folder, or a Git repository that holds it. For Copilot CLI: `copilot plugin marketplace add <folder>`, then `copilot plugin install argos@argos`.
2. Open any folder and trust it. Choose the agent `guide` and write: "Verify https://server/ip/uart.git". Or open the folder of your block and write: "Put Argos in this project". It copies the scripts, finds the top, the clock, the RTL, the file list, the specification and the tests, asks you for what it cannot guess, and checks that everything works.
3. Choose the agent `lead` in a new conversation: "Verify this block".

| You want | You write to `guide` | Command |
|---|---|---|
| to start | Verify https://server/ip/uart.git. Or: put Argos in this project | `/argos-start` |
| to know where it stands | Can I sign? Why is REQ-012 not verified? | `/argos-results` |
| to take your decisions | What waits for me? | `/argos-decide` |
| to tell the designer | Explain BUG-001. Give me the ticket | `/argos-bug` |
| to understand | What is a crossing? | `/argos-help` |

No MCP server. If your company does not allow plugins, start in a terminal, with `--guide` for the same agent in the project.

## Put Argos inside your repository

Instead of a folder next to it. Unpack the kit with `python3 argos_install.py`, then:

```
cp -r argos <ip>/verif/ && cd <ip>/verif
python3 -m argos setup --for claude                # or: --for copilot --guide
python3 -m argos config                            # what was found, and the lines to check
python3 -m argos doctor                            # breaks the design on purpose and checks that the test fails
python3 -m argos spec import
```

- **Claude Code**: run `claude` once in this folder and accept the trust dialog, then `claude --agent lead`, or `--agent guide`.
- **VS Code with Copilot** — Open the folder containing `.github/agents` and `argos.cfg`. Review the hooks before trusting the folder. Choose `lead` or `guide` in Copilot Chat. The lead calls the eight subagents. Ask `lead` to run `python3 -m argos guard --agent` before starting verification. For `guide` use `python3 -m argos guard --agent guide`. If the hook is inactive, check Workspace Trust and `chat.useHooks`, then open a new chat. Older VS Code versions may also offer `chat.useCustomAgentHooks`. Enable it if present. `setup` leaves existing VS Code settings and tasks untouched.
- **Copilot CLI**: run `copilot --agent lead` once and trust the folder.

To look at the demo first, without a simulator:

```
cp -r argos demo/ && cd demo
python3 -m argos setup --for copilot --guide       # or: --for claude
```

Open the folder `demo` in the editor, trust it, choose the agent `guide` and ask: "What waits for me?" To run its simulations with Verilator: `export UVM_HOME=<folder of uvm-verilator>`, then `python3 -m argos doctor`, `regress`, `train`. With Xcelium, add `-c argos_xcelium.cfg` after `argos`.

The wall between the agents is a hook. In a folder that is not trusted, or with `claude -p`, hooks may be disabled. Run `guard --agent` as a standalone command from the agent. The pre-hook leaves a single-use receipt for that role and project, valid for 60 seconds. Argos checks the session ID when the terminal supplies it. Without a session ID, two concurrent chats using the same role and project cannot be distinguished. Plain `guard` checks the project and reports recent hook activity.

## Automatic verification with Copilot

In VS Code, type `/argos-verify` in Copilot Chat or choose `lead` and ask it to verify the block. After an interruption or a decision, use the same shortcut or tell `lead` to continue. It rebuilds the plan from the current project. To preview the queue without running simulations or calling an agent, use `python3 -m argos auto --plan` in a terminal.

Only `lead` can start `python3 -m argos auto` through its hook. Review your simulator and compute settings first. Verification can run the configured builds and submit jobs to LSF. Each call checks the project before each step, runs up to four routine commands, and returns at most one specialist assignment. Copilot invokes the specialist. The engine keeps logs under `auto/` in the work directory. For longer runs, `lead` can use `bg auto` and `wait`.

The engine retries lost simulations once per batch and pauses if the same assignment comes up a third time. The instructions tell `lead` to stop after 12 calls per request. You can decide with `guide` while independent work continues. Configuration questions, approvals and sign-off stay with you.

For an existing project, update its `argos/` folder and run `python3 -m argos setup --for copilot --guide`. Setup keeps files that differ, including older agents. Review those files before using `--force` to replace them.

## Your decisions in the chat

What is judged with the same page open shares a card: the requirements of one clause, the faults with one argument. The demo has 114 decisions on 35 cards. On each card you can accept, look at the items one by one, refuse with a reason, or leave it for later. The first choice never accepts, so a hasty Enter does no harm. You can change a decision: ask for the item by its name.

The agent does not report your answer. A hook keeps the question that was on your screen and what you answered, and Argos records it only if the question was its own text, with its own choices. An answer that is not clear decides nothing. If the hooks do not run, Argos refuses to show the card, so that you do not answer for nothing. Then use `python3 -m argos decide` in a terminal: it shows the same cards and asks for the code once.

## Who does what

| Agent | Work | Closed to it |
|---|---|---|
| lead | runs `argos auto` and delegates one assignment at a time | |
| reader | specification to requirements | RTL |
| spec-reviewer | conflicting clauses, figures and tables | RTL, environment |
| second-reader | the same examples, with another model | RTL, environment, first answers |
| oracle | model, checks, events to cross | RTL |
| stimulus | operations, crossings, long runs | the files of the checks, for writing |
| hunter | attacks the RTL, explains failures | the files of the checks, for writing |
| skeptic | refutes claims, or proves that a fault is harmless | the hunters' notes |
| saboteur | breaks one requirement at a time | environment |
| guide | tells you the result, brings you the decisions, starts a project | the files, for writing |

## Review the specification before testing

Run these commands from the configured project.

~~~sh
python3 -m argos spec import
python3 -m argos spec audit
python3 -m argos spec audit --questions
python3 -m argos decide questions
python3 -m argos spec audit --json --require-clean
~~~

The plain audit is read-only. The **Spec quality** tab and the JSON report show the source documents, clauses, quotations, review status and answers. The audit compares these explicit patterns across imported documents.

- Register tables with Register, Offset, Width and Reset columns, with byte offsets and widths in bits. Address aliases need review. A Mode, Bank, Target or Scope column separates maps. A sentence such as “[SDR] CTRL resets to 0x00.” can be compared with the SDR table.
- Numeric From, To, Min, Max timing tables, “START -> ACK: 1 to 3 cycles” and structured requirement latency windows with matching endpoints and scope. Fixed symbolic delays are counted separately.
- Opposite priority statements, explicit undefined behavior, simultaneous events and figures for manual review. Matching examples with incompatible output values are flagged.

Use the document name in the requirement's **doc** field and a consistent **scope** string to distinguish modes, targets and clock domains. Reuse an explicit requirement ID when correcting it. The audit uses exact context labels. It cannot establish logical equivalence of free text, recover missing PDF table headers or interpret diagram pixels. Review the original sources.

The automatic plan assigns new findings to **spec-reviewer**. The reviewer can inspect sources and raise questions. Humans decide which rule applies. Running **spec audit --questions** again reuses questions for unchanged findings. Open reviews and conflicts prevent sign-off and the blind exam. A conflict also suspends work on the requirements it cites. Checks for other approved requirements, simulations and retries can continue. A human answer can clarify prose. Conflicting structured examples and timing windows must also be corrected. **--require-clean** exits with status 1 while findings remain unresolved. It does not assert that every clause was understood or approved.

## Optional project monitor

Keep protocol knowledge in the verification project. Derive the transaction decoder, state transitions, checks and scenario names from the approved specification. Argos can collect their results alongside the existing pin checks. It does not import the project checker or interpret its protocol.

Add a **[monitor]** section only when the simulation produces a monitor record. The example below runs a project checker after a successful simulation. The bench writes a trace at the path passed in **+TRACE**. A bench can also write the JSON directly.

~~~ini
[sim]
run = {build}/simv {args} +TRACE={dir}/trace.txt > {log} 2>&1
      && python3 "$ARGOS_ROOT/tb/checker.py" "{dir}/trace.txt" "{dir}/monitor.json"

[monitor]
name = Stream handshake
sources = tb/checker.py
require = accepted stall

[wall]
checks = tb/checker.py
~~~

List the checker and its dependencies outside the HDL file list in **sources**. Their contents and the required scenarios are part of the evidence fingerprint. The same role restrictions protect these files even outside the bench directory. List any additional protected checks in **[wall] checks**. Omit **[monitor]** for the standard flow.

The run command writes **monitor.json** in its own run directory. The file below describes a completed check with no violation.

~~~json
{
  "complete": true,
  "events": {"accepted": 8, "stall": 2},
  "peaks": {"Queue depth": 3},
  "failure": null
}
~~~

- **events** holds nonnegative integer counts. At least one event must have been observed. Choose event names and what counts as a complete scenario in the project checker. Argos sums counts from passing runs and requires a positive count for every name in **require** before the blind exam or sign-off.
- **peaks** is optional. The report shows the highest value of each named measurement across passing runs.
- For a verified violation, set **failure** to an object such as **{"id":"UNSTABLE","msg":"Payload changed (cycle 7)"}**. Write the completed record and exit successfully so Argos can distinguish the violation from a tool error. Preserve the simulator's exit code on simulator failure.
- If the checker cannot finish, write **{"complete":false,"error":"Trace interrupted"}**. A missing, incomplete or malformed record makes an otherwise passing run inconclusive. Such a run contributes no coverage and cannot prove fault detection.

The **Tests** tab and **result.json** show the project measurements. Keep requirement-level evidence and independent pin checks for behavior the monitor cannot observe.

## When the specification changes

1. Replace the document and run `argos spec import`. A file with a new name is recognised: `argos spec import my_ip_v2.docx --as my_ip_v1`. Clauses that only changed their number are followed.
2. `argos spec diff` shows the old and the new sentences, with the requirements and the excluded crossings that depend on them.
3. The reader corrects, keeps or drops each requirement. What changed comes back to you for approval, excluded crossings included.
4. The oracle reviews the check of each requirement that changed. Until then it does not count as verified, even if every test passes.
5. Run the regression. A failure often means that the RTL still follows the old text.

Figure reviews follow the image bytes and clause text. Changing either reopens the review. Renumbering the clause or editing another clause preserves the answer. Keep linked images available. For PDF input the image is a rendered page, so any visual change to that page can reopen the review.

## What a person decides

`argos next` stops short of these, and the blind exam is refused until they are done:

| Command | Decision | Why a person |
|---|---|---|
| `argos approve requirements` | the reading of the specification is right | no check is written before |
| `argos approve impossible` | these crossings really cannot happen | nobody will look for them |
| `argos approve settled` | these injected faults are really harmless | they do not count as holes any more |
| `argos question answer Q-001 --text ".."` | what the specification means | agents must not guess |

Without an item, `approve` shows what is waiting. `argos reject <gate> <item> --why ".."` sends it back to the agent. An approval holds for one exact text: if it changes, it comes back.

You can also decide in the chat, or with `argos decide`, see above. These commands ask for a code at the keyboard, and the wall refuses them to agents. This stops an agent that forgets the rule, not one that would forge the files of `argos_data/` or the answers in `~/.argos/heard`. A decision taken in the chat is marked "in the chat". Review the changes of `argos_data/approvals.jsonl` in Git.

The bugs to fix and the signature stay with people too.

The evidence belongs to one version. After upgrading from the older fingerprint format, run `argos spec import` if asked, then `argos regress` and `argos train`. Use `argos sabotage run` to measure sealed violations again. Earlier evidence files remain on disk. A changed or missing specification source blocks signature until the imported text is current. For a manually named document use `argos spec import <file> --as <document>`.

Give `second-reader`, `skeptic` and `hunter` another model than the others when you can. Two runs of the same model tend to make the same mistake.

## What is in the box

| Folder | Content |
|---|---|
| `argos/` | the scripts, the agents, the skills, two SystemVerilog packages, `argos.cfg.example` |
| `demo/` | a small event queue with an APB interface: specification, RTL, environment, ledger |
| `demo/before/` | the conventional environment used for the comparison |
| `tests/` | tests of the scripts, with an imitation of LSF: `python3 -m unittest discover tests` |

Only in the Git repository, not in the installer:

| File | Content |
|---|---|
| `argos_install.py` | the whole kit in one file, made by `dev/build.py` |
| `docs/demo_report.html` | the page of the demo. Download it and open it in a browser |
| `DEVELOPMENT.md`, `dev/` | how to change Argos, and the sources of the page |

`python3 -m argos help` lists the commands. To replay the discovery of the bug, move `demo/argos_data/fixes` and `demo/argos_data/bugs.jsonl` away, then run `argos regress`.

## What has been run, and what has not

The current demo measurement used Verilator 5.054 on two cores. The commands were `regress`, `cross go`, `train` and `report`. Training took about 13 minutes with the compiled binaries. The Python suite has 146 tests, including a check that the shipped measurements match the design, bench and demo report.

Earlier runs covered specification import, requirements, bug claims, the temporary fix, `doctor` and setup for both tools. Approval tests use disposable examples. No decisions were recorded for the demo.

Run in the real Copilot CLI 1.0.129, with a script in the place of the model: the wall, also for an agent started by the lead and for a project in a sub-folder; the plugin, installed from a marketplace; a project without Argos, from the plugin to the import of its specification; the verdict and the ticket of a bug; an answer to a question, one and several requirements accepted, a refusal, "later", a decision reopened, a question closed without an answer, and an agent that changes the text or the choices.

`start` was run on local Git and SVN repositories: design only, with a test bench, several blocks, design and specification apart, a new version, local changes and conflicts. One of them was simulated on Verilator from its address to a test that passes.

The order of the events inside one instant was compared in Icarus Verilog 12, on the demo with its 585 possible faults switched off, and on a block with a gated clock, a clock made in a combinational block, a latch and a combinational reset: no signal ends an instant with another value, and nothing is added.

Tested on the demo in VS Code 1.151.1 with GitHub Copilot Chat 0.79.0. After trusting the demo folder, Copilot listed 9 workspace agents, 14 skills and 10 hooks. Only `guide` and `lead` appeared in the agent picker. The report task generated the HTML report and the decisions task stopped without saving when cancelled. Separate tests ran the generated hook commands with simulated tool calls.

Verilator 5.054 also ran a targeted UVM triple on a copy of the demo and the standalone HDL fixture in `dev/check_hdl.py`. The latter runs `exam`, `sabotage`, `challenge`, `ask`, `answer`, `claim` and `fixed` against a small counter. It deliberately leaves two outputs unchecked to test blind spots on an interface and an array. Its data is temporary and independent of the demo.

**Never run:**

- `start` on a server that asks for a password, a certificate or an SSH key.
- Xcelium, IMC, Jasper and a real LSF. The commands come from the documentation. LSF was tested with an imitation, killed jobs included.
- The agents as separate sessions with a real model. One model played the roles while the kit was written.
- A complete Copilot Chat session with a live model in VS Code. The Python tests use simulated tool responses for the decision cards.
- Full advanced campaigns on the UVM demo with its human approvals and a licensed simulator.

Known holes of the demo environment: it never writes IRQ_STAT with only the second strobe set, and the event 0000 is left to chance. A saboteur should find both.

## Limits

- Nobody can prove that all the bugs were found. The page says what was tried, how well mistakes are noticed, and what is left.
- Injected faults are simpler than real bugs. The demo and its environment were written by the same author, so its figures are favourable.
- Simultaneous triples require the optional triples setting. Ordered three-event sequences across different cycles are outside this metric.
- RTL simulation only. Clock domain crossings, gate-level timing and power need their own tools.
- No fault is injected in the logic that makes a clock, an asynchronous reset or the enable of a latch: there, an event that lasts no time would matter. The page counts these places. Check them with your own tools.
- Interfaces and symbolic arrays require explicit pin mappings. Literal array expansion is limited to 4,096 elements per port. Each observed leaf must fit in 1,024 bits.
- The page links a mutation to the first check and the first test that noticed it, not to all of them. Traceability uses observed events and configurations. External CSV measurements appear separately. Argos does not open binary IMC databases.
- A run with a fault stops early only on a `uvm_error`. After the failure of an assertion that does not call it, the run goes to its end: same result, more time. `argos doctor` compares both on your test bench.

## Sources

- High coverage does not imply the ability to detect bugs: survey on LLM-based hardware verification, arXiv 2610.10580.
- Models that review RTL rarely miss a bug but often accuse correct code, so simulation must decide: RTLReviewBench, arXiv 2611.21678.
- Tests chosen by injected faults at Meta: 277 of 571 would have been thrown away on line coverage alone, arXiv 2501.12862.
- Tests written by a model from the code confirm its bugs: arXiv 2412.14137.
- Models make correlated mistakes: arXiv 2506.07962.
- Dropping features at random finds more bugs: swarm testing, Groce and others, ISSTA 2012.
