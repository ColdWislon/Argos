# EVQ - Event queue with an APB interface

## 1 Overview

EVQ receives 16-bit events on a streaming input, stores them in a queue of 12 entries and lets the software read them
through an APB slave interface. One interrupt line reports level, loss, underflow and ageing conditions.

## 2 Interfaces

### 2.1 Clock and reset

All signals are synchronous to the rising edge of `clk`. `rst_n` is an asynchronous, active-low reset.
Reset empties the queue, clears every register to 0 and drives `irq` low.

### 2.2 Input stream

An event is accepted on a rising edge of `clk` where `in_valid` and `in_ready` are both high.
`in_ready` is low while EN is 0.
In BLOCK mode, `in_ready` is low while the queue is full, even if an entry is read in the same cycle.
In DROP and OVERWRITE modes, `in_ready` is high whenever EN is 1.

### 2.3 APB slave

The interface follows the AMBA APB protocol with `pstrb`, `pready` and `pslverr`.
An access takes effect in the cycle where `psel`, `penable` and `pready` are all high.
A read of DATA has exactly one wait state. Every other access has no wait state.
An access to an address that is not listed in clause 3 completes with `pslverr` high, returns 0 and has no other effect.
A write to a read-only register is ignored and completes without error.
Writes honour `pstrb`: a byte whose strobe is 0 is not written, and a W1C or FLUSH bit in that byte has no effect.

### 2.4 Interrupt line

`irq` is a registered output: it is high in a cycle if, in the previous cycle, at least one bit was set in both
IRQ_STAT and IRQ_EN.

## 3 Registers

| Offset | Name | Access | Fields |
|---|---|---|---|
| 0x00 | CTRL | RW | [0] EN, [2:1] MODE (0 BLOCK, 1 DROP, 2 OVERWRITE, 3 behaves as BLOCK), [8] FLUSH (write 1, reads 0) |
| 0x04 | WMARK | RW | [3:0] watermark level, 0 disables the watermark |
| 0x08 | STATUS | RO | [3:0] LEVEL, [8] EMPTY, [9] FULL |
| 0x0C | IRQ_STAT | W1C | [0] WM, [1] OVF, [2] UDF, [3] TMO |
| 0x10 | IRQ_EN | RW | [3:0] enable of each IRQ_STAT bit |
| 0x14 | DATA | RO | [15:0] event, [31] VALID; reading removes the entry |
| 0x18 | DROPS | RO | [7:0] number of lost events; reading clears it |
| 0x1C | TIMEOUT | RW | [7:0] ageing limit in clock cycles, 0 disables the ageing timer |

Reserved bits read as 0.

## 4 Functions

### 4.1 Order inside one cycle

When several things happen in the same cycle, they apply in this order: flush, then read of DATA, then input event.
Registers read in a cycle show the state before that cycle.

### 4.2 Queue

DATA returns the oldest event with VALID set to 1. Events are read in the order in which they were accepted.
Reading DATA while the queue is empty returns 0, sets UDF and changes nothing else.
An event accepted in the same cycle as a flush is kept: the queue then holds that single event.

### 4.3 Loss

In DROP mode, an event accepted while the queue is full is lost.
In OVERWRITE mode, an event accepted while the queue is full replaces the oldest entry.
If DATA is read in the same cycle, the read frees an entry first and nothing is lost.
Each loss sets OVF and increments DROPS. DROPS saturates at 255.
If an event is lost in the cycle where DROPS is read, DROPS is 1 after that cycle.

### 4.4 Watermark

WM is set when LEVEL goes from below WMARK to WMARK or above.
Writing WMARK with a non-zero value lower than or equal to the current LEVEL sets WM.

### 4.5 Status bits

Writing 1 to a bit of IRQ_STAT clears it. If the event that sets a bit occurs in the same cycle, the bit stays set.
A flush does not change IRQ_STAT or DROPS.

### 4.6 Disable

Clearing EN stops the input. The queue keeps its content and can still be read.

### 4.7 Ageing timer

The timer counts clock cycles while EN is 1, the queue is not empty and TIMEOUT is not 0. Otherwise it is held at 0.
It restarts from 0 after a read of DATA, after a flush and after a write to TIMEOUT.
When the timer has counted TIMEOUT cycles, TMO is set and the timer restarts from 0.
