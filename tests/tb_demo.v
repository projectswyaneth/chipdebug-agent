// The same little story for every design, so that they can be compared:
//   send 0x53, send 0x0F, start 0xA5 and press reset in the middle of it.
`timescale 1ns/1ps
module tb_top;
    reg clk = 0, rst = 1, tx_start = 0;
    reg  [7:0] tx_data = 0;
    wire [7:0] rx_data;
    wire tx, tx_busy, tx_done, rx_valid, rx_error;
    integer n = 0;

    uart_top #(.CLKS_PER_BIT(16)) dut (
        .clk(clk), .rst(rst), .loopback(1'b1), .rx_ext(1'b1),
        .tx_start(tx_start), .tx_data(tx_data), .tx(tx),
        .tx_busy(tx_busy), .tx_done(tx_done),
        .rx_data(rx_data), .rx_valid(rx_valid), .rx_error(rx_error));

    always #5 clk = ~clk;
    always @(negedge clk) begin
        n        <= n + 1;
        rst      <= (n < 3) || (n >= 490 && n < 494);
        tx_start <= (n == 10) || (n == 200) || (n == 400);
        tx_data  <= (n < 200) ? 8'h53 : (n < 400) ? 8'h0F : 8'hA5;
        if (n == 700) $finish;
    end
    reg [1023:0] f;
    initial if ($value$plusargs("vcd=%s", f)) begin $dumpfile(f); $dumpvars(0, dut); end
endmodule
