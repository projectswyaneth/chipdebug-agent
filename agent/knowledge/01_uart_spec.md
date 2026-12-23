# UART design specification

## Frame format 8N1
The serial line rests at 1. A frame is: one start bit (0), eight data bits with the least significant bit (LSB) first, and one stop bit (1). There is no parity. One frame is 10 bit times long. Example: 0x55 makes the line toggle on every bit.

## Bit length
One bit lasts exactly CLKS_PER_BIT clock cycles. The baud counter runs from 0 to CLKS_PER_BIT - 1 and then returns to 0. At 50 MHz and 115200 baud, CLKS_PER_BIT is 434. The tests use a small value to run fast.

## Transmitter interface
tx_start is accepted only when tx_busy is 0. tx_busy goes high one clock later, stays high for 10 bit times, and goes low when the stop bit ends. tx_done is a one-clock pulse at the end of the stop bit.

## Transmitter state machine
The states are IDLE, START, DATA, STOP, then back to IDLE. START drives 0 for one bit. DATA lasts 8 bit times and bit_idx counts 0 to 7. STOP drives 1 for one bit. After STOP the next state is always IDLE.

## Receiver operation
The receiver sees the falling edge of the start bit, waits half a bit so that it stands in the middle of the start bit, and then samples once every CLKS_PER_BIT clocks. Sampling in the middle gives the largest margin against baud rate differences.

## Receiver outputs
rx_valid is high for exactly one clock when a good byte arrives. rx_error is high for one clock when the stop bit is 0. They are never high together. After a framing error the receiver waits in WAIT_HIGH until the line returns to 1.

## Reset behaviour
rst is synchronous and active high. During reset both state machines go to IDLE, all counters go to 0, tx is 1, and tx_busy, rx_valid and rx_error are 0. A frame that was in progress is thrown away. Nothing may be sent or received after reset until a new request comes.
