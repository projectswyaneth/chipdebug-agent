// ---------------------------------------------------------------
// uart_checker : SystemVerilog assertions that watch the UART pins.
//   It never drives anything. It only prints "ASSERT_FAIL <name>".
//   (Immediate assertions, because Icarus Verilog supports those.)
// ---------------------------------------------------------------
`timescale 1ns/1ps
module uart_checker (
    input logic clk, rst, tx_start, tx, tx_busy, tx_done, rx_valid, rx_error
);
    logic rst_q = 0, start_q = 0, busy_q = 0, valid_q = 0;
    int   idle_cnt = 0;

    always @(posedge clk) begin
        rst_q    <= rst;
        start_q  <= tx_start;
        busy_q   <= tx_busy;
        valid_q  <= rx_valid;
        idle_cnt <= (rst || tx_busy) ? 0 : idle_cnt + 1;

        // 1. One clock after reset the transmitter must be idle
        if (rst_q)
            assert (!tx_busy && tx)
                else $display("ASSERT_FAIL reset_idle t=%0t", $time);
        // 2. A start request must be accepted (busy goes high)
        if (!rst_q && !rst && start_q && !busy_q)
            assert (tx_busy)
                else $display("ASSERT_FAIL busy_after_start t=%0t", $time);
        // 3. The line must rest at 1 when nothing is being sent
        if (!rst && idle_cnt > 2)
            assert (tx)
                else $display("ASSERT_FAIL line_idle_high t=%0t", $time);
        // 4. rx_valid must be a one-clock pulse
        if (!rst && valid_q)
            assert (!rx_valid)
                else $display("ASSERT_FAIL valid_one_clock t=%0t", $time);
        // 5. Valid and error can never be high together
        assert (!(rx_valid && rx_error))
            else $display("ASSERT_FAIL valid_and_error t=%0t", $time);
    end
endmodule
