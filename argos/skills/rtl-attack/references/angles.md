# Angles

## collision
**In the RTL:** `if (a) x <= ..; else if (b) x <= ..;`, two `if` that write the same register, `(x & ~clear) | set`, a counter with an increment and a decrement, a write from software and a write from hardware.
**Ask:** can a and b be true in the same cycle? Who wins? What does the clause say? Is the loser postponed or lost for ever?
**Try:** both in the same cycle, then one cycle apart in each order. Typical losses: an interrupt cleared in the cycle where it is set, a push and a pop on a full or empty queue, a start written in the cycle of the end, a threshold written in the cycle where it is reached.

## boundary
**In the RTL:** `==` where `>=` is meant, `DEPTH-1`, pointers compared without a wrap bit, `level < limit` with a limit that software can change.
**Ask:** what about 0, 1, maximum minus one, maximum, maximum plus one? What if the limit moves below the current value? Is the size a power of two?
**Try:** fill exactly, empty exactly, stay at full while reading and writing, go twice around the memory, program 0 and the maximum.

## interrupted
**In the RTL:** a state machine, a counter, a valid flag or a captured value that the abort path does not clear.
**Ask:** after a reset, disable, flush, abort or error in each state, is everything back to its initial value? What of the request already sent? What of the answer that arrives afterwards?
**Try:** the interruption in every cycle of the operation, one after the other, then start a normal operation at once and check it completely.

## stall
**In the RTL:** `valid && ready`, data registered only when ready, an output that changes while valid is high and ready is low, a skid buffer.
**Ask:** is the data stable during the stall? Is a beat lost or repeated when the stall begins or ends? What if both sides stall together?
**Try:** ready low for one cycle at each beat, ready low for a long time, ready toggling every cycle, valid removed if the protocol allows it.

## order
**In the RTL:** a condition that assumes that something has already happened.
**Ask:** what if the acknowledge comes before the request is complete, the configuration after the start, two starts in a row, the end before the beginning is visible?
**Try:** swap each pair of events, and leave no idle cycle between them.

## stale
**In the RTL:** a value captured in one cycle and used in another, a registered copy of a configuration, a flag computed from the previous level, a pipeline where the data and its control do not have the same depth.
**Ask:** which cycle does this value belong to? What if its source changes in between? Does the comparison use the old or the new value?
**Try:** change the source in the cycle of the capture, one before, one after. Change the configuration in the middle of the operation.

## fsm
**In the RTL:** `case (state)`, a `default` that does nothing, a transition that depends on a pulse.
**Ask:** is there a state that waits for a pulse which may already have passed? Two transitions possible at once? A way out of each state on an error? What does an illegal code do?
**Try:** for each state, each input event in the first cycle, in the last cycle, and in the cycle of the transition.

## register
**In the RTL:** address decoding, `pstrb`, W1C, read side effects, fields that hardware also writes.
**Ask:** is an unaligned address decoded? Does the side effect of a read happen once, and only when the access completes? Is it applied on an access that ends in error? Can software write a field while the block uses it?
**Try:** every strobe pattern, an access to another slave with the same address, two reads back to back, a write in the cycle where hardware updates the field.

## width
**In the RTL:** `a + b` compared with a wider value, a subtraction that may go below zero, `<<` with a variable, a slice after an addition, signed and unsigned together.
**Ask:** on how many bits is the intermediate result computed? What happens at the maximum of both operands?
**Try:** the values that overflow the intermediate result, not only the final one.

## reset
**In the RTL:** a register in a clocked block without a reset branch, an output that depends on it.
**Ask:** can it be seen before it is written? Does an output move during the reset? What if the reset lasts one cycle, or falls between two edges?
**Try:** a reset in the middle of work, then a read of everything before any write.

## crossing
**In the RTL:** two clocks. A bus synchronised bit by bit, a pulse that crosses, a pointer that is not Gray coded, several synchronised bits combined.
**Ask:** can two bits arrive in different cycles? Can a pulse be shorter than a period of the other clock? In which order do the two resets go away?
**Try:** every ratio and phase of the clocks, one clock stopped, a jitter model in the synchronisers. A plain RTL simulation does not show metastability: a CDC tool must look at the structure. Record what remains as open.

## longrun
**In the RTL:** a counter, a credit, a table of entries, an identifier that is reused.
**Ask:** what is incremented on a path and not decremented on another? What happens at the wrap? Is an entry freed on an error?
**Try:** thousands of operations with errors and aborts, then check that the block still has all its resources.

## silence
**Ask twice.** What does the RTL do that no requirement mentions: a hidden mode, a debug path, a default value? And which requirement has no trace in the RTL at all?
**Then:** a question for the first, a test for the second.
