---
name: argos-start
description: Starts Argos from the address of a Git or SVN repository, or puts it in a project that does not have it yet - fetches, copies the scripts, finds the design, the file list, the specification and the tests, fills the configuration with you, and checks that it works. Also updates the scripts after a new version of this plugin.
argument-hint: "[Git or SVN address, or the folder of the block]"
---
# Put Argos in a project

Go step by step, and stop at the first step that fails. Never overwrite something the person wrote.

**They give the address of a repository.** One command does steps 1, 2 and 5:

`python3 <folder of this skill>/start.py <address>`

- `#<branch, tag or revision>` after the address for one version, `--block <folder>` if the repository holds several blocks, several addresses if the specification or the test bench live apart, `--svn` or `--git` if the kind is not recognised.
- If the server refuses, it is a question of access: the person runs the same command in a terminal, where Git or SVN can ask for the password. Never ask for a password, and never write one.
- Git sources are pinned submodules of the verification project. Keep the test bench in the parent repository. For a fresh clone, use `python3 -m argos sources init` to restore the recorded commits. Use `sources update` only when asked to try new revisions. Only the owner commits or pushes the project.
- It makes a folder `<name>-argos` and prints where the project stands. Go on with step 3 in that folder, then tell them to open it.

**They have the project open.** Follow the steps.

1. **The place.** Argos goes in the folder where the verification of one block lives, often `<block>/verif`, or the root of a small project. Look at the folders. If several places are possible, ask once, with the choices.

2. **The scripts.** Run `start.py`, which is in the folder of this skill, from that place:

   `python3 <folder of this skill>/start.py`

   It copies `argos/`, installs the agents, looks for the design, and writes `argos.cfg`. If Argos is already there, it says so and changes nothing. With `--update` it replaces the scripts by the ones of this plugin, and keeps the old ones in `argos.before/`.

3. **The configuration.** `python3 -m argos config` lists the lines to check. Show the person what was found, in a small table: top module, clock, design, file list, specification, tests, simulator. Ask only for what is missing or doubtful, in one message. What a script cannot guess, and that you must not invent:
   - with LSF, the options of `bsub`: queue, project, memory, licence resource;
   - with Xcelium, the options of `xrun` that their site needs;
   - with Verilator, where UVM is, if `UVM_HOME` is not set. Nothing else is needed;
   - the simulator or the machine, if it is not the one that was found: `python3 -m argos config sim verilator`, `python3 -m argos config farm local`;
   - which files are the design, if a library or a model was taken with it.

   Write each answer with `python3 -m argos config <section>.<key> "<value>"`.

4. **The check.** `python3 -m argos doctor`. It tries every line, builds the test bench and breaks the design on purpose to see whether the test fails. It can take minutes: say so before. If a step fails, show its message and what to change. `argos-help` has the usual causes.

5. **The specification.** `python3 -m argos spec import`. Say how many clauses and sentences were read. If it is far from what they expect, the document has text in pictures, or it is the wrong file.

6. **The start.** Tell them to trust the folder if they are asked, to choose the agent `lead` in a new conversation and to write: "Verify this block". And that you will bring them the first decisions: the reading of the specification comes to them before any check is written.

Without a test bench, steps 1, 2, 3 and 5 are enough: `lead` has one written. Without a simulator on this machine, say it at step 4 and go on with step 5: reading the specification needs none.
