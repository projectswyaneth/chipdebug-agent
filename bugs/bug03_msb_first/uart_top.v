// ---------------------------------------------------------------
// uart_top : transmitter + receiver
//   loopback = 1 : RX listens to our own TX
//   loopback = 0 : RX listens to the outside pin rx_ext
// ---------------------------------------------------------------
`timescale 1ns/1ps
module uart_top #(
    parameter CLKS_PER_BIT = 434
)(
    input  wire       clk,
    input  wire       rst,
    input  wire       loopback,
    input  wire       rx_ext,
    input  wire       tx_start,
    input  wire [7:0] tx_data,
    output wire       tx,
    output wire       tx_busy,
    output wire       tx_done,
    output wire [7:0] rx_data,
    output wire       rx_valid,
    output wire       rx_error
);
    wire rx_line = loopback ? tx : rx_ext;

    uart_tx #(.CLKS_PER_BIT(CLKS_PER_BIT)) u_tx (
        .clk(clk), .rst(rst), .tx_start(tx_start), .tx_data(tx_data),
        .tx(tx), .tx_busy(tx_busy), .tx_done(tx_done)
    );

    uart_rx #(.CLKS_PER_BIT(CLKS_PER_BIT)) u_rx (
        .clk(clk), .rst(rst), .rx(rx_line),
        .rx_data(rx_data), .rx_valid(rx_valid), .rx_error(rx_error)
    );
endmodule
