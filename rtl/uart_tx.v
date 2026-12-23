// ---------------------------------------------------------------
// uart_tx : UART transmitter, 8N1 format
//   1 start bit (0), 8 data bits (LSB first), 1 stop bit (1)
//   Each bit lasts CLKS_PER_BIT clock cycles.
// ---------------------------------------------------------------
`timescale 1ns/1ps
module uart_tx #(
    parameter CLKS_PER_BIT = 434          // 50 MHz / 115200 baud
)(
    input  wire       clk,
    input  wire       rst,                // synchronous, active high
    input  wire       tx_start,           // pulse high to send a byte
    input  wire [7:0] tx_data,
    output reg        tx,                 // the serial line
    output reg        tx_busy,
    output reg        tx_done             // one-clock pulse at the end
);
    // State machine: IDLE -> START -> DATA -> STOP -> IDLE
    localparam [1:0] IDLE = 2'd0, START = 2'd1, DATA = 2'd2, STOP = 2'd3;

    reg [1:0]  state;
    reg [15:0] baud_cnt;                  // counts clocks inside one bit
    reg [2:0]  bit_idx;                   // which data bit we are sending
    reg [7:0]  shift;                     // the byte being sent

    initial begin
        state = IDLE; baud_cnt = 0; bit_idx = 0; shift = 0;
        tx = 1'b1; tx_busy = 1'b0; tx_done = 1'b0;
    end

    always @(posedge clk) begin
        if (rst) begin
            state    <= IDLE;
            baud_cnt <= 16'd0;
            bit_idx  <= 3'd0;
            shift    <= 8'd0;
            tx       <= 1'b1;
            tx_busy  <= 1'b0;
            tx_done  <= 1'b0;
        end else begin
            tx_done <= 1'b0;
            case (state)
                IDLE: begin
                    tx       <= 1'b1;
                    baud_cnt <= 16'd0;
                    bit_idx  <= 3'd0;
                    if (tx_start && !tx_busy) begin
                        shift   <= tx_data;
                        tx_busy <= 1'b1;
                        state   <= START;
                    end
                end

                START: begin
                    tx <= 1'b0;
                    if (baud_cnt == CLKS_PER_BIT - 1) begin
                        baud_cnt <= 16'd0;
                        state    <= DATA;
                    end else
                        baud_cnt <= baud_cnt + 16'd1;
                end

                DATA: begin
                    tx <= shift[0];
                    if (baud_cnt == CLKS_PER_BIT - 1) begin
                        baud_cnt <= 16'd0;
                        shift    <= {1'b0, shift[7:1]};
                        if (bit_idx == 3'd7)
                            state <= STOP;
                        else
                            bit_idx <= bit_idx + 3'd1;
                    end else
                        baud_cnt <= baud_cnt + 16'd1;
                end

                STOP: begin
                    tx <= 1'b1;
                    if (baud_cnt == CLKS_PER_BIT - 1) begin
                        baud_cnt <= 16'd0;
                        tx_done  <= 1'b1;
                        tx_busy  <= 1'b0;
                        state    <= IDLE;
                    end else
                        baud_cnt <= baud_cnt + 16'd1;
                end
            endcase
        end
    end
endmodule
