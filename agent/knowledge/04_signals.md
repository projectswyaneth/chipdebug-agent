# Modules and signals

## Module uart_tx.v
Transmitter. Signals: state (0 IDLE, 1 START, 2 DATA, 3 STOP), baud_cnt (clocks inside a bit), bit_idx (data bit number), shift (byte being sent), tx, tx_busy, tx_done.

## Module uart_rx.v
Receiver. Signals: rx_meta and rx_sync (synchroniser), state (0 IDLE, 1 START, 2 DATA, 3 STOP, 4 WAIT_HIGH), baud_cnt, bit_idx, shift, rx_data, rx_valid, rx_error.

## Module uart_top.v
Connects both parts. When loopback is 1 the receiver listens to tx. When loopback is 0 it listens to the outside pin rx_ext.
