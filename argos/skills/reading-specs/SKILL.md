---
name: reading-specs
description: How to turn a hardware specification (Word, PDF, Markdown) into checkable requirements with exact quotes, timing, events and examples. Use when extracting requirements, answering the second-reading quiz, or reviewing requirements after a change of the specification.
user-invocable: false
---
# Reading a specification

## The format

Put the requirements of one clause in a JSON file, then `python3 -m argos req add <file>`.

```json
[{"clause": "4.3",
  "quote": "If an event is lost in the cycle where DROPS is read, DROPS is 1 after that cycle.",
  "says": "A loss in the cycle that reads DROPS is counted after the clear.",
  "kind": "timing",
  "latency": {"min": 0, "max": 0, "from": "read of DROPS", "to": "loss"},
  "events": ["rd_drops", "push"], "states": ["fill"], "risk": "high",
  "example": {"given": "DROP mode, queue full, DROPS is 9",
              "when": "an event is lost in the cycle that completes a read of DROPS, then DROPS is read again",
              "then": {"first read": 9, "second read": 1}}}]
```

- `quote`: copied, not retyped. A list if the requirement joins two sentences. A script looks for it in the clause.
- `says`: one thing that can be true or false at the pins. If you need "and", you probably have two requirements.
- `kind`: function, timing, register, reset, error, interface, limit or configuration.
- `latency`: compulsory for `timing`. Count from one visible event to another. `min` and `max` in cycles, or the name of a register.
- Supply `doc` when multiple documents share a clause number. Use a consistent `scope` for each distinct mode, target, bank or clock domain. Include the relevant operating conditions in `given`. Run `argos spec audit` before writing checks. Ask about ambiguous priorities, contradictory values or missing diagram annotations.
- `events`, `states`: the names of `argos events list`. They decide which crossings in time this requirement will be verified with. Leave them out only if the list does not exist yet, and add them later.
- `example`: a concrete case with numbers. Choose the delicate one, not the easy one. Another reader will answer it without seeing your values.
- `risk`: high when a mistake would be hard to see, or expensive.

Add `"id": "REQ-012"` to correct an existing requirement.

## What to look for

| In the text | Ask |
|---|---|
| when, if, after, until, while | What starts it? What ends it? What if the end never comes? What if it starts again before the end? |
| a number | Zero, one, the limit, the limit plus one? Included or excluded? |
| and, or, either | Every combination, and none of them |
| a register table | One requirement per register at least: access type, reset value, reserved bits, byte strobes, side effect of a read |
| cleared by, reset by, restarts | What if the event that sets it falls in the same cycle? |
| mode, enable, threshold | What if it changes in the middle of an operation? Does it apply at once, or to the next one? |
| a figure | Count the edges. Which signal is sampled on which one? |
| may, can, should | Both behaviours are allowed: write it, or the check will be too strict |
| always, never | A property to check in every cycle |

Then look for what is **not** written: the priority between two events, the behaviour on an illegal value, what a reset or a flush does to an operation under way. These gaps are where designers guess, and where bugs live. Each one becomes a question.

## Mistakes to avoid

- One requirement for a whole paragraph. If half of it is wrong, nobody will know which half.
- "The block handles overflow correctly." Say what is seen, where and when.
- Filling a gap with what the design "surely" does. That is how a bug becomes a requirement.
- Skipping the introduction. A size or a limit is sometimes written only there.
