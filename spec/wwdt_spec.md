# WWDT - Windowed watchdog timer with an APB interface

## 1 Overview

WWDT supervises a processor. The software, or a hardware pulse, must service the watchdog regularly: not too late, and
not too early when the window is enabled. If nobody does, WWDT requests a reset. An interrupt can warn the software before.

In this document, "to kick" the watchdog means to service it. A cycle is a period of `clk`.

## 2 Interfaces

### 2.1 Clock and reset

All signals are synchronous to the rising edge of `clk`. `rst_n` is an asynchronous, active-low reset.
Reset sets every register to 0, except TIMEOUT which becomes 0x00FF, and drives `irq` and `rst_req` low.

### 2.2 APB slave

The interface follows the AMBA APB protocol with `pstrb`, `pready` and `pslverr`.
An access takes effect in the cycle where `psel`, `penable` and `pready` are all high. No access has a wait state.
An access to an address that is not listed in clause 3 completes with `pslverr` high, returns 0 and has no other effect.
A write to a read-only register is ignored and completes without error.
Writes honour `pstrb`: a byte whose strobe is 0 is not written, and a W1C or LOCK bit in that byte has no effect.

### 2.3 Hardware signals

`kick_hw` is a kick request from another block. It is a request in every cycle where it is high.
`pause` is high while the processor is stopped by a debugger.
`rst_req` is the reset request. It stays high for 4 cycles.
`irq` is a registered output: it is high in a cycle if, in the previous cycle, at least one bit was set in both STAT and
IRQ_EN.

## 3 Registers

| Offset | Name | Access | Fields |
|---|---|---|---|
| 0x00 | CTRL | RW | [0] EN, [1] WINEN, [2] HWKEN, [5:4] PRESC |
| 0x04 | TIMEOUT | RW | [15:0] reload value of the counter |
| 0x08 | WINDOW | RW | [15:0] highest counter value at which a kick is accepted |
| 0x0C | WARN | RW | [15:0] counter value that raises the warning, 0 disables it |
| 0x10 | COUNT | RO | [15:0] current value of the counter |
| 0x14 | KICK | WO | [15:0] service key, reads 0 |
| 0x18 | STAT | W1C | [0] WARN, [1] EARLY, [2] BADKEY, [3] EXPIRED |
| 0x1C | IRQ_EN | RW | [3:0] enable of each STAT bit |
| 0x20 | LOCK | RW | [0] LOCKED, write 1 to set |
| 0x24 | BITES | RO | [3:0] number of expiries |

Reserved bits read as 0.

## 4 Functions

### 4.1 Order inside one cycle

The logic of a cycle uses the register values from before that cycle. A register write is visible from the next cycle.
Registers read in a cycle show the state before that cycle.

### 4.2 Counting

When a write changes EN from 0 to 1, COUNT takes the value of TIMEOUT and the prescaler restarts from zero.
While EN is 1 and `pause` is low, the prescaler gives one tick every 1, 2, 4 or 8 cycles, for PRESC equal to 0, 1, 2 or 3.
The first tick after a restart of the prescaler comes at the end of a full period.
A write that changes PRESC restarts the prescaler from zero.
On each tick, COUNT decreases by one.
While `pause` is high, the prescaler and COUNT keep their value.
While EN is 0, COUNT keeps its last value and there is no tick.
A write to TIMEOUT does not change COUNT: the new value is used at the next reload.

### 4.3 Kick

A kick request comes from the key sequence of clause 4.4, or from `kick_hw` while HWKEN is 1.
Kick requests are ignored while EN is 0.
If WINEN is 1 and COUNT is greater than WINDOW, the request is too early: it sets EARLY and the counter goes on as if there
were no request.
Otherwise the kick is accepted: COUNT is reloaded with TIMEOUT and the prescaler restarts from zero.
Kick requests have the same effect while `pause` is high.
Two requests in the same cycle count as one.

### 4.4 Key sequence

A kick by software needs two writes to KICK: 0x5A5A, then 0xA5A5.
The second write must take effect at most 16 cycles after the first one. After that, the first key is forgotten.
Writing 0x5A5A again before the second key starts the 16 cycles again and is not an error.
Writing 0xA5A5 without a valid first key sets BADKEY.
Writing any other value sets BADKEY and the first key is forgotten.
The second key ends the sequence, even if the kick is too early.
While EN is 0, writes to KICK are ignored, and a first key written before is forgotten.
A write to KICK where `pstrb` bit 0 or bit 1 is 0 is ignored.

### 4.5 Expiry

A tick while COUNT is 0 is an expiry. It sets EXPIRED, increments BITES, reloads COUNT with TIMEOUT and starts `rst_req`.
A kick accepted in the cycle of the expiry prevents it: nothing of the above happens except the reload.
`rst_req` rises in the cycle after the expiry and remains high for 8 cycles.
If another expiry comes while `rst_req` is high, the duration starts again from that expiry, without a low cycle in between.
A request in progress always reaches its end, even if EN is cleared or `pause` rises.
BITES saturates at 15. Only a reset clears it.

### 4.6 Warning

STAT.WARN is set when a tick makes COUNT equal to the WARN register, if that register is not 0.
A reload never raises the warning.

### 4.7 Status bits

A STAT bit is set at the end of the cycle of its event. Writing 1 clears it.
If the event comes in the same cycle as the clear, the bit is set after that cycle.

### 4.8 Lock

Once LOCKED is 1, a write to CTRL, TIMEOUT, WINDOW or WARN completes with `pslverr` high and changes nothing.
Writing 0 to LOCK has no effect. Only a reset clears LOCKED.
The other registers are not affected by the lock.
