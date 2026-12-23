# General Verilog and debug notes

## Blocking and non-blocking assignment
Use <= for registers in a clocked always block and = in combinational blocks. With <= all registers change together at the clock edge. With = the new value is visible to the next line at once, which changes the timing.

## Off-by-one errors in counters
A counter that must count N clocks runs from 0 to N - 1. Comparing with N gives N + 1 clocks. Comparing with N - 2 gives N - 1 clocks.

## Unknown values X in simulation
A register that is never reset and has no initial value starts as X. X spreads through logic. In real hardware it is a random 0 or 1.

## Metastability and synchronisers
A signal from another clock domain can break setup and hold time. Two flip-flops in a row reduce the risk. They add two clocks of delay, which is normal and not a bug.

## Width mismatch
Assigning a wide value to a narrow register drops the upper bits. Lint reports WIDTH warnings. A baud counter that is too narrow never reaches its compare value.

## Parity errors
Parity adds one extra bit for error detection. The 8N1 format has no parity, so parity cannot be the cause in this design.

## How to split TX from RX problems
First look at the TX line only. If the line shows a correct frame, the transmitter is fine and the receiver is the suspect. If the receiver works with frames from an outside source, the transmitter is the suspect.

## Find the first failure
Later failures are often caused by the first one. Always start with the earliest wrong value in time, then walk backwards to the register that caused it.
