---
name: jasper
description: When and how to use Cadence Jasper next to simulation - proving a requirement on control logic, proving that an injected fault is equivalent, checking clock domain crossings. Use only if a Jasper licence is available.
user-invocable: false
---
# Jasper

Simulation shows that a bug exists. A proof shows that a property cannot fail. Use it where simulation is weak:

| Situation | Application |
|---|---|
| a rule on control logic: arbiter, queue pointers, handshake, one-hot, no deadlock | FPV, one property per requirement |
| an injected fault that nobody can detect | SEC: the design against the design with the fault |
| several clocks | CDC: structure first, then the protocols of the synchronisers |
| unreachable code | UNR |

Keep the scope small. A property on a block of a few thousand registers with short latencies converges; a whole IP with memories and long counters does not. Reduce the depth of the queues and of the counters, and say so.

A starting point for a property check. It has not been run by Argos: adapt it to the version you have.

```tcl
clear -all
analyze -sv12 -f design.f
analyze -sv12 props.sv
elaborate -top my_block
clock clk
reset -expression {!rst_n}
prove -all
report
```

Rules:

- The assumptions on the inputs are requirements of the protocol. Quote the clause next to each one, and check them as assertions in simulation: an assumption that is too strong proves anything.
- Every property needs a cover of its left-hand side. A property that is never triggered is proven for nothing.
- `undetermined` is not `proven`. Write the depth that was reached.
- Record a proof with `argos settle <F> equivalent --why "proven with SEC, <session>, assumptions: ..."` for a fault, or with `argos req how <REQ> "..."` for a requirement.
