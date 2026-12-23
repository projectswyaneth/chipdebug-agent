# UART debug notes: symptom to cause

## baud_count_too_long: each bit is longer than specified
Symptoms: measured bit length is greater than CLKS_PER_BIT, for example 17 clocks when 16 was expected; tx_busy lasts longer than 10 bit times; the error grows towards the end of the frame, so the last data bits or the stop bit go wrong first. Cause: the baud counter compares with CLKS_PER_BIT and not CLKS_PER_BIT - 1, an off-by-one error. The same mistake can sit in the receiver, then RX uses too many clocks per bit. Check: the baud_cnt compare value.

## reset_incomplete: state survives a reset
Symptoms: all normal tests pass, only the test with a reset in the middle of a frame fails; the state is not IDLE while rst is high; the line goes low after reset although nobody asked to send; the line_idle_high assertion fails. Cause: a register such as state is missing in the reset branch. Check: that every register is listed under if (rst).

## tx_msb_first: transmitter sends bits in mirrored order
Symptoms: the data bits on the TX line are the mirror image of the sent byte; palindromes such as 0x00, 0xFF and 0x81 still pass; the receiver alone works with outside frames. Cause: the transmitter takes the most significant bit first, for example shift[7] with a left shift. Check: which bit of the shift register drives tx in the DATA state.

## stop_bit_low: stop bit is not 1
Symptoms: start bit and all data bits on the TX line are correct, but the stop bit is 0; in loopback the receiver raises rx_error on every frame; bit length is correct. Cause: the STOP state drives 0 or keeps the last data bit. Check: the value given to tx in the STOP state.

## bit_count_short: too few data bits
Symptoms: only the highest data bit positions are wrong and lower bits are right; the frame is 9 bit times long and not 10; the DATA state lasts 7 bit times and not 8. If the receiver has the problem, every byte is shifted left by one and outside frames fail. Cause: the bit counter stops too early, for example bit_idx == 6. Check: the bit_idx compare value.

## rx_sample_edge: receiver samples at the wrong place in the bit
Symptoms: the TX line is completely correct, but the receiver gives wrong bits; outside frames fail, and a 3 percent baud difference makes it worse; the wait from the start edge to the timing reference is not 0.5 bit times. Cause: the receiver does not wait half a bit after the start edge. Check: the compare value of baud_cnt in the RX START state.

## busy_stuck_high: tx_busy never returns to 0
Symptoms: the first byte is sent correctly, the second byte is never sent; tests report that tx_busy is still high; tx_busy is high at the end of the test; the line itself is correct. Cause: tx_busy is not cleared at the end of STOP, or the state machine never leaves STOP. Check: where tx_busy becomes 0.

## fsm_wrong_next_state: state machine jumps to a wrong state
Symptoms: the first byte is good and then garbage appears without any request; tx_done pulses more than once; a state goes from STOP to DATA or START and not IDLE; assertions about the idle line fail many times. In the receiver, extra bytes are reported. Cause: wrong next state assignment. Check: the state assignment at the end of STOP.

## shift_wrong_direction: shift register moves the wrong way
Symptoms in the receiver: the TX line is correct but received bytes are mirrored, also with outside frames. Symptoms in the transmitter: the first data bit is right and all others are wrong, usually constant. Cause: the shift register shifts left where it must shift right. Check: the concatenation in the shift assignment.

## start_bit_missing: no low start bit
Symptoms: the start bit on the TX line is not 0; the receiver reports nothing or finds a false start inside the data; the frame may be only 9 bit times long. Cause: the state machine skips START, or START drives 1. Check: the next state after IDLE and the value of tx in START.

## blocking_assignment: = used in a clocked block
Symptoms: lint reports BLKSEQ; counters are one step early, so a bit lasts one clock less than CLKS_PER_BIT, or one data bit is lost; simulation and hardware may not agree. Cause: blocking = is used for a register in always @(posedge clk), so the new value is seen in the same clock. Check: the lines given by the BLKSEQ lint warnings.

## valid_pulse_long: rx_valid lasts more than one clock
Symptoms: each byte is correct but it is counted two or more times; rx_valid stays high for 2 or more clocks; the valid_one_clock assertion fails; the number of received bytes is a multiple of the number of sent bytes. Cause: rx_valid is not cleared on the next clock. Check: the default assignment of rx_valid.
