// Simulation top: the design + the assertion checker + waveform dump.
`timescale 1ns/1ps
module tb_top #(parameter CLKS_PER_BIT = 16);
    logic       clk, rst, loopback, rx_ext, tx_start;
    logic [7:0] tx_data;
    wire        tx, tx_busy, tx_done, rx_valid, rx_error;
    wire  [7:0] rx_data;

    uart_top #(.CLKS_PER_BIT(CLKS_PER_BIT)) dut (.*);
    uart_checker chk (.*);

    string vcd;
    initial if ($value$plusargs("vcd=%s", vcd)) begin
        $dumpfile(vcd);
        $dumpvars(0, dut);
    end
endmodule
