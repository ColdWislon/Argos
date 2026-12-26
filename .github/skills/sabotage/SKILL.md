---
name: sabotage
description: How to write realistic deliberate violations of a requirement in RTL, switched at run time, to test whether a verification environment notices. Use as the saboteur.
user-invocable: false
---
# Deliberate violations

```json
[{"req": "REQ-036", "file": "evq_regs.sv",
  "edits": [{"old": "stat <= (stat & ~clr) | set;",
             "new": "stat <= `ON ? ((stat | set) & ~clr) : ((stat & ~clr) | set);"}],
  "breaks": "a status bit set in the cycle of its clear is lost"}]
```

- `` `ON `` is true only while the violation is switched on. With `` `ON `` at 0 the design must behave exactly as before.
- `old` must appear once in the file. Take enough text around it.
- Several edits are allowed, for example to declare a counter: `logic [7:0] n;`.
- `breaks` says what goes wrong and when. It stays sealed.
- One requirement per violation. If the change breaks five others, any test will see it and nothing is learnt.

## Realistic mistakes

| Mistake | Form |
|---|---|
| the loser of a collision is forgotten | the clear wins, the second write is dropped, a push is ignored during a flush |
| the old value is used | compare with the level before the cycle instead of after, use the configuration of the previous cycle |
| one cycle late or early | register one more time a flag, an enable or an end condition |
| wrong at one value only | the comparison fails at exactly the maximum, the wrap at exactly the last entry |
| not cleaned up | an abort, a flush or a disable leaves one flag or one counter behind |
| only after a change | the new mode applies one operation too late, or in the middle of the current one |
| only after a long time | the counter wraps one bit too early, the saturation is missing |
| the side effect happens twice, or not at all | a read that pops during its wait state, a clear on an access that ends in error |
| a neighbour is touched | a write to one register also changes a bit of the next one |

For the hidden versions, combine: `` `ON && push && full ``, `` `ON && (level == 11) && $past... `` written with a register you declare, `` `ON && (n == 200) ``.

A violation that nobody could ever see is worth nothing: there must be a legal sequence that shows it at the pins. Think of that sequence before you write the change.
