// ---------------------------------------------------------------
// uart_rx : UART receiver, 8N1 format
//   Finds the falling edge of the start bit, waits half a bit,
//   then samples every CLKS_PER_BIT clocks.
// ---------------------------------------------------------------
`timescale 1ns/1ps
module uart_rx #(
    parameter CLKS_PER_BIT = 434
)(
    input  wire       clk,
    input  wire       rst,
    input  wire       rx,                 // the serial line
    output reg  [7:0] rx_data,
    output reg        rx_valid,           // one-clock pulse: byte is good
    output reg        rx_error            // one-clock pulse: bad stop bit
);
    localparam [2:0] IDLE = 3'd0, START = 3'd1, DATA = 3'd2,
                     STOP = 3'd3, WAIT_HIGH = 3'd4;
    localparam HALF_BIT = CLKS_PER_BIT / 2;

    reg [2:0]  state;
    reg [15:0] baud_cnt;
    reg [2:0]  bit_idx;
    reg [7:0]  shift;
    reg        rx_meta, rx_sync;
    reg        rx_valid_q;          // two flip-flop synchroniser

    initial begin
        state = IDLE; baud_cnt = 0; bit_idx = 0; shift = 0;
        rx_meta = 1'b1; rx_sync = 1'b1;
        rx_data = 0; rx_valid = 1'b0; rx_error = 1'b0;
    end

    always @(posedge clk) begin
        if (rst) begin
            rx_meta <= 1'b1;
            rx_sync <= 1'b1;
        end else begin
            rx_meta <= rx;
            rx_sync <= rx_meta;
        end
    end

    always @(posedge clk) begin
        if (rst) begin
            state    <= IDLE;
            baud_cnt <= 16'd0;
            bit_idx  <= 3'd0;
            shift    <= 8'd0;
            rx_data  <= 8'd0;
            rx_valid <= 1'b0;
            rx_error <= 1'b0;
        end else begin
            rx_valid_q <= rx_valid;
            rx_valid <= rx_valid & ~rx_valid_q;
            rx_error <= 1'b0;
            case (state)
                IDLE: begin
                    baud_cnt <= 16'd0;
                    bit_idx  <= 3'd0;
                    if (!rx_sync)
                        state <= START;
                end

                START: begin
                    if (baud_cnt == HALF_BIT - 1) begin
                        baud_cnt <= 16'd0;
                        state    <= rx_sync ? IDLE : DATA;
                    end else
                        baud_cnt <= baud_cnt + 16'd1;
                end

                DATA: begin
                    if (baud_cnt == CLKS_PER_BIT - 1) begin
                        baud_cnt <= 16'd0;
                        shift    <= {rx_sync, shift[7:1]};
                        if (bit_idx == 3'd7)
                            state <= STOP;
                        else
                            bit_idx <= bit_idx + 3'd1;
                    end else
                        baud_cnt <= baud_cnt + 16'd1;
                end

                STOP: begin
                    if (baud_cnt == CLKS_PER_BIT - 1) begin
                        baud_cnt <= 16'd0;
                        rx_data  <= shift;
                        if (rx_sync) begin
                            rx_valid <= 1'b1;
                            state    <= IDLE;
                        end else begin
                            rx_error <= 1'b1;
                            state    <= WAIT_HIGH;
                        end
                    end else
                        baud_cnt <= baud_cnt + 16'd1;
                end

                WAIT_HIGH:
                    if (rx_sync)
                        state <= IDLE;

                default: state <= IDLE;
            endcase
        end
    end
endmodule
