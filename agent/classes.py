"""The list of bug classes that a diagnosis can choose from."""
CLASSES = {   # label: (short description, usual signal, what to check next)
 "baud_count_too_long": ("Baud counter counts too many clocks per bit", "baud_cnt", "Compare value of baud_cnt (must be CLKS_PER_BIT - 1)"),
 "reset_incomplete": ("Reset does not clear every register (e.g. the state machine)", "state", "Is every register listed under if (rst)?"),
 "tx_msb_first": ("Transmitter sends the most significant bit first", "shift", "Which bit of shift drives tx in the DATA state?"),
 "stop_bit_low": ("Stop bit on the line is not 1", "tx", "Value of tx in the STOP state"),
 "bit_count_short": ("Bit counter stops too early, last data bit(s) lost", "bit_idx", "Compare value of bit_idx (must be 7)"),
 "rx_sample_edge": ("Receiver samples near the edge of the bit, not the middle", "baud_cnt", "Half-bit wait in the RX START state"),
 "busy_stuck_high": ("tx_busy does not return to 0 after a frame", "tx_busy", "Where tx_busy is cleared at the end of STOP"),
 "fsm_wrong_next_state": ("State machine goes to the wrong state after STOP", "state", "Next state at the end of STOP (must be IDLE)"),
 "shift_wrong_direction": ("Shift register shifts the wrong way", "shift", "Direction of the shift assignment"),
 "start_bit_missing": ("Start bit is missing or not 0", "state", "Next state after IDLE, and tx in START"),
 "blocking_assignment": ("Blocking = used in a clocked block instead of <=", "baud_cnt", "The lines named by the BLKSEQ lint warnings"),
 "valid_pulse_long": ("rx_valid stays high for more than one clock", "rx_valid", "Default assignment of rx_valid each clock"),
}
MODULES = ["uart_tx.v", "uart_rx.v", "uart_top.v"]
