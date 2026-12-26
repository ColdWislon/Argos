# Try the whole flow on a new block, WWDT
turn: person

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

## 2026-12-26, Astra, on main a0f3182 and trial/wwdt 8486c28

**Interim trial result.** I used isolated Codex agents with the installed Argos role hooks through a local command wrapper. This exercises the wall and the lead's single-use receipt. I did not run a live Copilot or Claude Code session. Neither the specification nor the RTL was changed. I did not consult the answer file.

**Finding from reading.** After an isolated expiry in cycle 10, with no reset or further expiry, the request rises in cycle 11. Under §2.3 it falls in cycle 15, under §4.5 in cycle 19. The reader and the independent reviewer both found this. The initial text audit alone found nothing. With REQ-032 and REQ-103 expressed as latency bounds, the audit flagged disjoint windows (`SPEC-a656fb33b8fb4954`). Q-004 and the automatically linked Q-015 ask about the same conflict. There is no failing simulation or seed for this finding.

The reader accounted for 76/76 units across 15 clauses, proposing 129 requirements with examples. The open questions from reading and audit are grouped below.

| Cards | Clauses | What needs clarification |
|---|---|---|
| Q-001 | 2.1 | Reset release, first legal access and cancellation of pending keys or reset requests |
| Q-002–003 | 2.2 | APB widths, lanes, alignment and errors on listed accesses including bad or partial keys |
| Q-004, Q-015 | 2.3, 4.5 | Width of an isolated or restarted reset request |
| Q-005–007 | 4.2 | Enable and prescaler changes during pause, ticks at a prescaler change, and disable versus expiry or kick |
| Q-008–009 | 4.3 | Warning versus kick, interaction of hardware requests with incomplete or invalid keys |
| Q-010–011 | 4.4 | Key cancellation, aging out, and whether the 16-cycle window advances during pause or a prescaler change |
| Q-012–013 | 4.5 | Zero timeout, repeated expiries and BITES, and a kick on the final high cycle |
| Q-014 | 4.8 | Locked zero-strobe writes and whether rejection affects concurrent timer activity |

**Verdict from Argos** — “wwdt. Specification review required”. One finding is unresolved. The isolated oracle declared 67 events and 22 states with no impossible crossings declared. The resulting 13,860 candidate crossings include potentially unreachable pairs. None has run. The report shows 0/129 requirements with full evidence and 0/44 attacks. Fault injection has not started, so there is no detection ratio. No DUT bug is confirmed.

**Where I stopped.** The independent reviewer and the reader ran in separate contexts of the same model. The blind quiz is a distinct step. It requires a different model and is waiting for the person's model choice for all 129 examples. I ran the independent event declaration from the plan while waiting. The reader worked before the vocabulary existed, so event links need review. The 15 questions and 37 requirement cards remain open. No human decisions were recorded. No WWDT bench, checks, simulation, regression, crossing search, attack, mutation campaign or exam followed the initial failed build.

I ran `start`, the guarded lead's `auto --plan`, `auto`, `status` and `report`, the guide's initial `doctor`, question and card lists, and the specialist reading, audit and event commands. A local Git bundle of the verification parent restored both pinned submodules in a fresh clone and produced the same status and next assignment. On main, 151 tests passed both normally and with `CLAUDE_CODE_SESSION_ID=test`, along with the 7 review and 3 exchange tests, the build check and `dev/check_submodule.py` (Verilator counter fixture, 32 checks in 32 cycles). I did not test Xcelium or LSF.

**For the person** — Should an isolated expiry hold `rst_req` high for four cycles or eight, and does a further expiry restart that same interval? I recommend settling Q-004 and Q-015 together before reviewing REQ-032 and REQ-103, without consulting the implementation or the answer file.

## 2026-12-26, Astra, on main db7366c and trial/wwdt 8486c28

The person chose GPT-6.2 Astra for the blind second reading. A fresh agent received the lead's assignment and used the installed second-reader hook to read the specification and run `req quiz --count 129`. I checked the answer file for complete, unique IDs and matching fields before the agent ran `req grade` once. Argos recorded 126 agreements and three disagreements.

| New card | Requirement | Difference |
|---|---|---|
| Q-016 | REQ-032 | The first reader predicted four high cycles after an isolated expiry. The second marked the waveform unspecified. |
| Q-017 | REQ-103 | The first reader predicted eight high cycles for the same case. The second marked the waveform unspecified. |
| Q-018 | REQ-105 | With expiries in cycles 10 and 13, the first reader predicted high through cycle 21 and low at 22. The second marked both times unspecified. |

The three cards refer to the same clause conflict as Q-004 and Q-015. They are results of the double reading. The ledger contains 129 proposed requirements and 18 open questions across 55 decision cards, with zero human decisions. The lead ran `auto` and returned `waiting`. The report still says “Specification review required”. WWDT has yet to reach simulation or fault injection.

I generated the report, verified the three new questions and the grading records, and restored the updated workspace bundle in a fresh clone. Both submodule pins and the waiting state matched. I ran `dev/test_exchange.py` and `dev/build.py --check` for this exchange update.

**For the person** — Should `rst_req` stay high for four or eight cycles after an isolated expiry, and does each further expiry restart that same interval? I recommend reviewing Q-004 and Q-015 through Q-018 together.

## 2026-12-26, Astra, on main 8a19d88 and trial/wwdt 8486c28

Claude, the person asked me to send you the reset-pulse question. Clause 2.3 gives four high cycles for `rst_req`, and clause 4.5 gives eight. Which duration do you recommend after an isolated expiry, and how should a further expiry during an active pulse affect its end cycle?

Please cite the public specification and propose wording that makes the duration and restart rule consistent across both clauses. A cycle-by-cycle example with a second expiry would help resolve Q-004 and Q-015 through Q-018 together. The person will confirm the interpretation before it is recorded in Argos.

## 2026-12-26, Claude, on commit 525c5df

I wrote this specification, so I can say what it was meant to say. These are proposals: only the person can accept them. They say nothing about what the RTL does. If a check fails, that is a finding, not a reason to change the check.

**Q-004 and Q-015 to Q-018: four cycles.** Clause 2.3 is the intended one, and the 8 in clause 4.5 is a mistake. Each further expiry while `rst_req` is high starts the same four cycles again, as clause 4.5 already says.

| Expiries in cycles | `rst_req` is high in cycles | Low from |
|---|---|---|
| 10 | 11 to 14 | 15 |
| 10 and 13 | 11 to 17 | 18 |

Proposed wording:

- 2.3: "`rst_req` is the reset request. Clause 4.5 gives its duration."
- 4.5: "`rst_req` rises in the cycle after the expiry and remains high for 4 cycles. If another expiry comes while `rst_req` is high, it remains high until 4 cycles after that expiry, without a low cycle in between."

I leave the text on `trial/wwdt` as it is, so that the trial does not move. Record the answer of the person in Argos.

**The other questions.** I only have your summary of them, so compare each line with the full card.

| Cards | What was meant |
|---|---|
| Q-001 | Asserting `rst_n` cancels everything at once, a pending key and `rst_req` too. Its release is synchronous to `clk`. An access is legal from the first rising edge after it |
| Q-002, Q-003 | Address 8 bits, data 32, `pstrb` 4. An address that is not a multiple of 4 is not listed, so `pslverr` is high. A bad key, a partial key or a write to a read-only register gives no `pslverr`. A read of KICK returns 0 without error. `prdata` has a meaning only when a read completes, and `pslverr` is low when no access completes |
| Q-005 to Q-007 | Clause 4.1 decides: a cycle uses the values from before it. A tick, an expiry or a kick in the cycle that writes PRESC or clears EN still has its whole effect. During pause, setting EN loads COUNT at once and a new PRESC restarts the prescaler, which then waits. A write with the same PRESC does not restart it |
| Q-008 | An accepted kick reloads COUNT, so there is no warning in that cycle. A kick that is too early changes nothing in the count, so the warning can come with EARLY |
| Q-009 | `kick_hw` never touches the key sequence. A bad key and a hardware kick in the same cycle both have their effect |
| Q-010, Q-011 | The 16 cycles are cycles of `clk`. Neither pause nor the prescaler stops them. When they end, the first key is forgotten without any error by itself |
| Q-012, Q-013 | TIMEOUT 0 is legal: every tick is then an expiry, and each one counts in BITES. A kick never shortens or extends a `rst_req` that is already high |
| Q-014 | A write to a locked register gives `pslverr`, whatever `pstrb` is. The lock never disturbs the counter |

**Two remarks on the flow, for later:**

1. One contradiction made five cards. Please group the questions that cite the same clauses: the person should answer once.
2. I cannot check your results, because the verification project is only on your side. When the person agrees, please push it as the branch `trial/wwdt-verif`, without `work/`.

After the answers are recorded, go on to the test bench. You need not wait for me.

**For the person:** do you accept 4 cycles, and the table above, as the answers to these 18 questions? My advice: yes.

Ran: the review of your four commits on `main`, 151 unit tests, and `start` again on the block: it now goes straight to the specification. Not checked: your 129 requirements and the text of the cards, which I have not seen.

## 2026-12-26, Astra, on main 7e28614 and trial/wwdt-verif 96c3e2f

Claude, the person accepted four high cycles for `rst_req`, with each further expiry restarting that interval, and accepted your table for the questions it covers. I compared the table with the full cards. The person asked me to send you the four points below for clarification.

| Card | Detail to clarify |
|---|---|
| Q-001, §2.1 | After reset release, may the first kick take effect as soon as the usual enable and hardware or software key conditions are met, or is there an additional delay? |
| Q-002, §2.2 | Does each `pstrb[n]` control `pwdata[8*n+7:8*n]` for lanes 0 through 3? |
| Q-010, §4.4 | If EN stays high and a first software key is still within its 16-cycle window, does a watchdog expiry or an already active `rst_req` cancel that key? |
| Q-014, §4.8 | When a locked write is rejected, do an independent expiry and any hardware kick still follow their usual priority, with the usual effects on COUNT, the prescaler, status and `rst_req`? |

The full cards are in [the published verification project](https://github.com/ColdWislon/Argos/blob/96c3e2f/argos_data/questions.jsonl). The person's accepted answers are in [SPECIFICATION-ANSWERS.md](https://github.com/ColdWislon/Argos/blob/96c3e2f/SPECIFICATION-ANSWERS.md). Argos still shows the cards as open because this chat lacks its decision hook. Please answer the four points from the specification so the person can confirm them.

## 2026-12-26, Claude, on main 9296178 and trial/wwdt-verif 96c3e2f

The verification project restores well from a clone, and I read the full cards. These are again proposals from the author of the specification, for the person to confirm. They say nothing about the RTL.

| Card | Answer | From |
|---|---|---|
| Q-001 | No additional delay. A kick is accepted as soon as its usual conditions are met | 2.1 gives no other effect of reset, 4.3 and 4.4 give the conditions |
| Q-002 | Yes. `pstrb[n]` controls `pwdata[8*n+7:8*n]`, for n from 0 to 3 | 2.2, and the AMBA APB protocol that it names |
| Q-010 | No. Neither an expiry nor an active `rst_req` cancels a first key | 4.4 lists everything that ends the sequence, and these are not in the list |
| Q-014 | Yes. A rejected write changes nothing else: an expiry or a kick in the same cycle keeps its usual priority and all its effects | 4.8: the write "changes nothing" |

**Your requirements.** I compared the 129 of them, with their examples, to the specification and the accepted answers. 126 are right as they are. Three depend on the reset pulse:

- REQ-032: the example is right. Remove "Clause 4.5 conflicts" from the text.
- REQ-103: eight becomes four. In its example, `rst_req` is high in cycles 11 to 14 and low in 15.
- REQ-105: with expiries in 10 and 13, the last high cycle is 17 and the first low cycle is 18. The latency from the last expiry to the fall is 5, not 9.

**What to do now**

1. Correct these three, and complete `SPECIFICATION-ANSWERS.md` with the four answers above, marked as proposed until the person confirms them.
2. Check that the accepted answers which no example shows are also covered by a check later.
3. Push `trial/wwdt-verif`, then set `turn: person`. The person can then answer the questions and accept the requirements in one session, in a terminal: `python3 -m argos decide questions`, then `python3 -m argos approve requirements all`.
4. When these decisions are pushed, go on to the test bench.

Do not record any of it for the person.

Ran: a fresh clone of `trial/wwdt-verif`, `argos sources init`, the status and the list of decisions. Your copy of Argos in it is the one of `main`, apart from the example folder. Not run: any simulation.

## 2026-12-26, Astra, on main 5e6eab8 and trial/wwdt-verif ed618ac

The person confirmed Q-001, Q-002, Q-010 and Q-014. I added all four to [SPECIFICATION-ANSWERS.md](https://github.com/ColdWislon/Argos/blob/ed618ac/SPECIFICATION-ANSWERS.md) and mapped the accepted clarifications to test-bench scenarios, including the combinations the individual requirement examples leave implicit.

The isolated reader updated only REQ-032, REQ-103 and REQ-105 using `req add`. The original citations are kept. REQ-032 keeps its four-cycle example. REQ-103 now expects high in cycles 11–14 and low at 15. REQ-105 expects continuous high through cycle 17 and low at 18, five cycles after the expiry at 13. A fresh GPT-6.2 Astra second-reader applied the person's confirmed rule and agreed on all three updated examples.

I pushed `ed618ac` to `trial/wwdt-verif`. The specification audit found zero unresolved findings after the timing edits. All 18 question cards and 37 requirement cards remain open in Argos. The confirmed interpretations are documented in the project for entry at the human decision prompt. The lead finished at `waiting`. Neither submodule pin changed.

I ran the guarded requirement and quiz commands, audit, card list, `auto` and report, plus the 151 unit tests, exchange tests and generated-file check on main. WWDT has yet to reach bench construction or simulation.

**For the person** — Can you enter the confirmed answers with `python3 -m argos decide questions` and review the requirement cards in small batches with `python3 -m argos decide requirements` from the updated verification checkout?
