# WWDT specification decisions

The project owner accepted the four-cycle reset pulse, Claude's initial table, and the four follow-up answers for Q-001, Q-002, Q-010 and Q-014. The [WWDT exchange at 5e6eab8](https://github.com/ColdWislon/Argos/blob/5e6eab8/dev/exchange/002-trial-wwdt.md) contains both replies. The trial uses the original pinned specification.

The accepted text below is ready for entry in Argos. The question cards in `argos_data` are still open pending entry through Argos's decision prompt. Use `python3 -m argos decide questions` in a terminal to enter the answers, or `python3 -m argos decide <card-id>` for one card. Review the requirements separately with `python3 -m argos decide requirements`.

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
| Q-001 | Active-low reset assertion cancels everything immediately, including a pending key and an active reset request. Release is synchronous. APB access is legal from the first rising edge after release. A kick may take effect as soon as its usual conditions are met, with no additional delay. |
| Q-002 | The address is 8 bits, data is 32 bits and `pstrb` is 4 bits. Unaligned offsets are unlisted and complete with `pslverr` high. The byte address width gives 0x00–0xFF, and `pstrb[n]` controls `pwdata[8*n+7:8*n]` for lanes 0 through 3. |
| Q-003 | Bad keys, partial keys and writes to read-only registers complete without `pslverr`. A read of KICK returns zero without error. `prdata` is meaningful only when a read completes, and `pslverr` is low when no access completes. |
| Q-005–Q-007 | The cycle uses its starting register values. A tick, expiry or kick coinciding with a PRESC write or clearing EN still has its whole effect. While paused, raising EN loads COUNT immediately and changing PRESC restarts the prescaler, which then waits. Writing the same PRESC preserves the phase. |
| Q-008 | An accepted kick reloads COUNT and suppresses the warning that cycle. An early kick leaves counting in place, so WARN can occur with EARLY. |
| Q-009 | `kick_hw` leaves the key sequence alone. A bad key and a hardware kick in the same cycle both have their effect. |
| Q-010 | With EN high, expiry and an active `rst_req` leave a valid first key pending. The first key is silently forgotten when its key window expires. |
| Q-011 | The 16-cycle key window counts `clk` cycles through pause and prescaler changes. This includes a second write on the last paused cycle. |
| Q-012–Q-013 | TIMEOUT zero is legal. Each unserviced active tick expires and counts in BITES, which saturates at 15. A kick leaves an already active reset pulse on its existing schedule. |
| Q-014 | A write to a locked configuration register raises `pslverr` even with zero strobe. The rejected write leaves expiry and hardware service at their usual priority, with their usual effects on COUNT, the prescaler, status and `rst_req`. |

## Scenarios for the test bench

The requirement examples illustrate individual behaviors. Include the following combinations in the stimulus and check plan once the corresponding requirements have been reviewed.

| Cards | Candidate requirements | Scenario and observable outcome |
|---|---|---|
| Q-001 | REQ-006–018, REQ-068–070 | Assert reset with a key pending and a reset request active. Verify both are cleared. Exercise the first legal APB access after synchronous release and the first kick that meets the normal conditions. |
| Q-002–Q-003 | REQ-019–029, REQ-036–038, REQ-041, REQ-049, REQ-085–086, REQ-092–093 | Exercise an unaligned offset and a high unlisted byte address. Drive each byte strobe independently and observe writable bytes and reserved bits. Compare `pslverr` for unlisted, bad-key, partial-key and idle cycles. Exercise KICK read completion. |
| Q-005–Q-007 | REQ-050–054, REQ-059–065, REQ-073–075, REQ-095–102 | Write PRESC or EN in the cycle of an old-period tick, an expiry or a kick. Observe the old configuration's effect and the next prescaler period. Repeat enable, changed PRESC and unchanged PRESC writes during pause. |
| Q-008–Q-009 | REQ-071–079, REQ-081, REQ-085–087, REQ-110–112 | Put a valid and an early kick on a would-be warning tick. Pulse hardware service with a key already pending, and in a separate run pair it with an invalid software key. Observe COUNT, WARN, EARLY, BADKEY and whether the second key can still take effect. |
| Q-010–Q-011 | REQ-081–089, REQ-095–107 | Put an expiry between the two key writes, and complete the second while `rst_req` is high. Exercise the 16/17-cycle boundary across pause and a PRESC write. Also let the key window expire without a second write and check that BADKEY remains clear. |
| Q-004, Q-012–Q-013, Q-015–Q-018 | REQ-032, REQ-094–109 | Run with TIMEOUT zero through repeated expiries to BITES saturation. Compare an isolated pulse with an expiry during the pulse and with a kick that prevents expiry on its last high cycle. Observe all pulse edges and BITES. |
| Q-014 | REQ-073–075, REQ-095–102, REQ-116–123 | Reject a locked write with zero strobe. Repeat with an expiry in its completion cycle, then with a hardware kick on the would-be expiry. Check `pslverr`, unchanged configuration, COUNT, prescaler phase, status, BITES and reset timing. |
