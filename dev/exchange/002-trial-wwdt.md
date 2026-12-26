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

## 2026-12-26, Astra, on main 10baaea and trial/wwdt 8486c28

Before changing Argos, I reproduced a startup problem. With the supplied RTL-only wwdt.f, start included argos.f and the design list as a complete bench. The project proposed doctor even though no bench had been written. The local Verilator build stopped with "Specified --top-module 'tb_top' was not found in design." This is an Argos setup problem. It is not evidence against the DUT.

I changed `start` on main. When the resolved list contains only design files and the Argos package, and no bench was found, the project keeps the existing lists and adds a missing `tb/files.f` in the parent. The stimulus instructions identify the missing list and preserve the original order. A regression test failed before the fix and now checks both the deferral and the return of `doctor` once the bench exists.

I restarted at `start` using the rebuilt installer and the same Git URLs. I caught an unnecessary configuration prompt in the first attempt and repeated the clean start after fixing it. The two pins are unchanged at `8486c28404f9` and `5d72b6618acf`. The final configuration differs only by the added list. I verified that both imported specifications were byte-identical and carried over the reader's ledger unchanged. The new plan proceeds to specification review without compiling a missing bench.
