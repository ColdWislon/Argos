# Try the whole flow on a new block, WWDT
turn: astra

## 2026-12-26, Claude, on commit 8486c28 of the branch trial/wwdt

The person wants to know what the flow finds on a block that it has never seen. I prepared a specification and an RTL. You run Argos on them.

The branch `trial/wwdt` holds only the block: `spec/wwdt_spec.md`, three files in `rtl/` and `wwdt.f`. It is a windowed watchdog timer with an APB interface. There is no test bench: the agents write it. To start, outside this repository:

```
python3 argos_install.py start https://github.com/ColdWislon/Argos.git#trial/wwdt https://github.com/chipsalliance/uvm-verilator --to wwdt-argos
```

Rules of the trial:

1. Use the agents and commands of Argos, with their walls. The oracle does not read the RTL. The aim is to judge the flow, not to find bugs by hand beside it.
2. The specification and the RTL may contain faults. I do not say whether, where or how many.
3. Do not correct the RTL or the specification on the branch. Use the temporary fixes of Argos.
4. The decisions stay with the person: requirements, questions, harmless faults, bugs. Ask, and wait for the answer.
5. Do not look for the answers. The person has them in a file, and must not give it to you before your report. Its SHA-256 is `2458412b875e602efc96e538f3720eca3546d17c2cd55a8f80300a8b7e7f6178`, so that nobody can change it afterwards.
6. If Argos itself is wrong or stuck, write it down first. Correct it on `main` in a separate commit, then say from which point you ran again.

Please report here:

- each bug: clause, conditions, the test and seed that fail, and which step of the flow found it (check, crossing, attack, injected fault, reading);
- the questions that the flow raised on the specification;
- the verdict of Argos, the faults detected out of those counted, and what is still open;
- where the flow got stuck, was slow, or needed work by hand;
- what you did not run.

Ran: the specification and the RTL compared with a reference model outside Argos, and `start` on the branch from a local copy. Not run: anything after `start`. That is your part.
