---
name: refute
description: How to refute a bug claim or prove that an injected fault is equivalent to the design. Use as the skeptic, before confirming a bug or settling a fault.
user-invocable: false
---
# Refuting

## A bug claim

In this order, and write each answer down:

1. **The clause.** `argos req show <REQ>`, then `argos spec show <clause>`. What must happen, in this exact situation? If the clause can be read in two ways, stop: it is a question for a person.
2. **The stimulus.** Is it legal? Handshake rules, setup and access phases, values that the specification forbids, a reset that the master ignored.
3. **The model.** Replay the events that `argos run` prints, by hand, from the last reset or flush. Does the model reach the expected value for the right reason?
4. **The environment.** A race: signals driven at the clock edge without a nonblocking assignment, a sample taken after the change. Does the failure move when the seed changes, but always at the same event?
5. **The RTL, last.** Which line decides? Does it contradict the clause, or do what the clause says in another way?
6. **The past.** `argos bug`: is it an old one under another signature?

Confirm only if all six hold. A wrong claim wastes a day of a designer, and after three of them nobody reads the next one.

## A fault that nobody sees

Do not look for a test first. Look for the invariant that would make it harmless:

- The two conditions can never be true together. Which lines guarantee it, in every state, after a reset too?
- The value is overwritten before anyone can read it.
- The branch is reached only with an address or a state that is filtered earlier.
- The term is already implied by another one.

Then attack your own invariant for a moment: another configuration, an access to another slave, a reset in the middle, the extreme values of each register. Many faults declared equivalent were simply never exercised.

`equivalent`: no legal sequence shows a difference. `tolerated`: there is a difference and a clause allows it. Give the lines, the invariant, and the clause. The report shows every one of them to the person who signs.
