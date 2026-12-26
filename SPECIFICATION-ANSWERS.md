# WWDT specification decisions

The project owner accepted the four-cycle reset pulse and Claude's table for the questions it covers. The source of the table is the [WWDT exchange at 7e28614](https://github.com/ColdWislon/Argos/blob/7e28614/dev/exchange/002-trial-wwdt.md). The trial still uses the original pinned specification.

The accepted text below is ready for entry in Argos. In this chat, the decision hooks used by Argos are unavailable, so the question cards in `argos_data` are still open. In a terminal, use `python3 -m argos decide <card-id>` to record an answer against its full card. Requirements are reviewed separately with `python3 -m argos decide requirements`.

## Reset request

**Q-004 and Q-015 through Q-018.** After an expiry, `rst_req` rises in the next cycle and stays high for four cycles. Each further expiry while the request is high starts the four cycles again, with no low cycle in between.

| Expiries | High cycles | First low cycle after the pulse |
|---|---|---:|
| 10 | 11 through 14 | 15 |
| 10 and 13 | 11 through 17 | 18 |

Use the same rule for all five cards. On Q-016, where cycle 10 is the first **high** cycle, the four high cycles are 10 through 13 and the first low cycle is 14.

## Other accepted answers

| Cards | Accepted interpretation |
|---|---|
| Q-003 | Bad keys, partial keys and writes to read-only registers complete without `pslverr`. A read of KICK returns zero without error. `prdata` is meaningful when a read completes, and `pslverr` is low when no access completes. |
| Q-005–Q-007 | The cycle uses its starting register values. A tick, expiry or kick coinciding with a PRESC write or clearing EN still has its whole effect. While paused, raising EN loads COUNT immediately and changing PRESC restarts the prescaler, which then waits. Writing the same PRESC preserves the phase. |
| Q-008 | An accepted kick reloads COUNT and suppresses the warning that cycle. An early kick leaves counting in place, so WARN can occur with EARLY. |
| Q-009 | `kick_hw` leaves the key sequence alone. A bad key and a hardware kick in the same cycle both have their effect. |
| Q-011 | The 16-cycle key window counts `clk` cycles through pause and prescaler changes. This includes a second write on the last paused cycle. |
| Q-012–Q-013 | TIMEOUT zero is legal. Each unserviced active tick expires and counts in BITES, which saturates at 15. A kick leaves an already active reset pulse on its existing schedule. |

## Cards needing one more answer

| Card | Accepted portion | Detail to confirm |
|---|---|---|
| Q-001 | Active-low reset assertion cancels everything immediately, including a pending key and an active reset request. Release is synchronous. APB access is legal from the first rising edge after release. | Is a kick eligible as soon as the normal EN and HWKEN or software-key conditions are met after release, or is there an additional delay? |
| Q-002 | The address is 8 bits, data is 32 bits and `pstrb` is 4 bits. Unaligned offsets are unlisted and complete with `pslverr` high. The byte address width gives the range 0x00–0xFF. | Does `pstrb[n]` control `pwdata[8*n+7:8*n]` for every lane? |
| Q-010 | The first key is silently forgotten if its time window expires. | Does a watchdog expiry or active `rst_req` cancel a live first key while EN stays high? |
| Q-014 | A write to a locked configuration register raises `pslverr` even with zero strobe. The lock leaves the counter's operation in place. | Do a coincident expiry and hardware kick retain all their usual effects during a rejected locked write, including status and reset outputs? |
