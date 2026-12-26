## I3C SDR transaction monitor

Run **python3 dev/check_i3c.py** from the repository root with Verilator on PATH. It compiles a small two-target transaction sequencer in a temporary project and checks one passing run, an injected address collision and an injected SDR write parity error. The last two simulations are expected to fail. The script checks their IDs and cycles and verifies the JSON report.

The protocol checker lives in this example. The bench writes a decoded trace, checker.py reads it and emits the engine's generic monitor.json record. The [monitor] section in argos.cfg names the required scenarios and tracks checker.py as an evidence dependency.

The bench receives **+TRACE=path**. The monitor writes one accepted event per line in the form **cycle bus operation arguments**, then **END** on its own line. Cycles are nonnegative and nondecreasing on each bus. Use decimal or 0x-prefixed values. See dev/i3c/bench.sv for an example.

| Event | Meaning in this profile |
|---|---|
| DAA pid address | Assign a 48-bit PID a unique, non-reserved 7-bit dynamic address. |
| SETNEWDA old new | Move the address and retain the target's IBI enable. |
| RSTDAA | Clear the address map and start a fresh event tracking period. |
| ENEC address, DISEC address | Enable or disable IBI for that target. The profile assumes disabled at assignment. |
| IBI address, HJ | Observe an enabled IBI or an idle hot-join request. HJ never assigns an address. |
| START address W, RESTART address R | Start or restart a private transfer. Either direction is valid for both. |
| DATA byte t | Observe an SDR byte and T bit. Check odd parity on writes and end of data on reads. |
| STOP | Close the private transfer. |

Each bus has independent state. **MULTI_TARGET** requires two concurrent assignments on one bus. **MULTI_BUS** needs two buses in one passing trace. **READ** and **WRITE** require actual data bytes. Only passing runs on the current version count toward the required scenarios in **Tests**. Missing scenarios block the blind exam and sign-off. Missing, malformed or truncated monitor data makes an otherwise passing run inconclusive. A protocol violation on a complete trace reports the bus and cycle for investigation. Check both the decoder and the DUT before attributing a bug.

This is a configurable SDR subset. It relies on the bench to decode the wires, accepted commands and target identity. It does not verify physical timing, arbitration, rejected requests, I2C coexistence, HDR, all CCCs or MIPI compliance. Keep independent pin checks and coverage for those parts of the IP.
