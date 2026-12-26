# SDR controller transaction interface
## 1 Address management
On hot-join the controller assigns two distinct dynamic addresses to two target PIDs.
SETNEWDA moves the second target without changing its IBI enable.
DISEC disables that event before RSTDAA releases both addresses.

## 2 Private transfers
The first target receives a one-byte SDR write with odd parity.
A repeated START selects the second target for a read terminated by T low and STOP.

## 3 Register example
| Mode | Register | Offset | Width | Reset |
|---|---|---|---|---|
| SDR | CTRL | 0x00 | 8 | 0x00 |
| SDR | DIV | 0x04 | 16 | 0x20 |
| HDR | CTRL | 0x00 | 8 | 0x40 |
