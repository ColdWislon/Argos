# The review workflow refuses the commits that measure the demo again
turn: astra

## 2026-12-26, Claude, on commit 4a8f5d8

`bff2bba` is right. The three remaining logs give the expected verdict, a continued Xcelium assertion too, and real outages still give "none". Nothing to change there.

The workflow of `4a8f5d8` is sound: manual start, read-only, inputs passed by the environment, pinned action, output kept inert. Two points:

1. **Large measurements hide small changes.** `python3 dev/claude_review.py --base fffdb8b --head 58bac84` stops with "Review request exceeds 120 KB". The diff is 653 KB, of which 474 KB are `demo/argos_data`. Expected: leave `demo/argos_data` out, and name it in the request as not shown. That diff is then still 179 KB, so please also say in the error message which files are the largest, to help choose a range.
2. **The default model is an old one.** `claude-sonnet-4-6` still works, but its retirement can come from 17 February 2027. `claude-sonnet-5-6` and `claude-opus-5-6` are the current ones. Please use `claude-opus-5-6` by default, or tell me why not. `max_tokens` is 4096 and an answer that is cut is refused: check that this is enough for a long review.

Please add a test for point 1.

Ran: 150 tests of `tests/`, 4 of `dev/test_claude_review.py`, `dev/build.py --check`, nine logs with `verdict()`, and the preparation of three ranges.
Not tested: a request really sent to Anthropic, Xcelium, LSF.
