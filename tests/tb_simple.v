// Phase 0/1: a plain Verilog test bench (no Python).
//   iverilog -g2012 -o sim tests/tb_simple.v rtl/*.v && vvp sim
//   gtkwave simple.vcd
`timescale 1ns/1ps
module tb_simple;
    reg clk = 0, rst = 1, tx_start = 0;
    reg  [7:0] tx_data = 0;
    wire [7:0] rx_data;
    wire tx, tx_busy, tx_done, rx_valid, rx_error;

    uart_top #(.CLKS_PER_BIT(16)) dut (
        .clk(clk), .rst(rst), .loopback(1'b1), .rx_ext(1'b1),
        .tx_start(tx_start), .tx_data(tx_data), .tx(tx),
        .tx_busy(tx_busy), .tx_done(tx_done),
        .rx_data(rx_data), .rx_valid(rx_valid), .rx_error(rx_error));

    always #5 clk = ~clk;                 // 100 MHz clock

    initial begin
        $dumpfile("simple.vcd");
        $dumpvars(0, tb_simple);
        repeat (3) @(negedge clk);
        rst = 0;
        @(negedge clk) begin tx_data = 8'h55; tx_start = 1; end
        @(negedge clk) tx_start = 0;
        @(posedge rx_valid);
        #1;
        if (rx_data == 8'h55) $display("PASS: sent 0x55, received 0x%h", rx_data);
        else                  $display("FAIL: sent 0x55, received 0x%h", rx_data);
        repeat (40) @(posedge clk);
        $finish;
    end
    initial begin #100000 $display("FAIL: timeout"); $finish; end
endmodule
