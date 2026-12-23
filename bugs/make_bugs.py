"""Makes the broken designs.

Each bug is a small text change (old text -> new text) in one Verilog file.
  * Variant 0 of every bug is one of the 12 OFFICIAL bugs -> bugs/bugNN_xxx/
  * Variants 1.. are OTHER ways to make the same kind of mistake. They are only
    used to train the ML models, so the 12 official bugs stay unseen.

Run:  python bugs/make_bugs.py
"""
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RTL = ROOT / "rtl"
T, R = "uart_tx.v", "uart_rx.v"

# ---- text blocks from the correct design that the bugs change ----
TICK = "if (baud_cnt == CLKS_PER_BIT - 1) begin"
HALF = "if (baud_cnt == HALF_BIT - 1) begin"
INC = "baud_cnt <= baud_cnt + 16'd1;"
RST_STATE = "            state    <= IDLE;\n            baud_cnt <= 16'd0;\n"
RST_NOSTATE = "            baud_cnt <= 16'd0;\n"
TXSH = "tx <= shift[0];"
SHR = "shift    <= {1'b0, shift[7:1]};"
RXSH = "shift    <= {rx_sync, shift[7:1]};"
LAST = "if (bit_idx == 3'd7)"
TXSTOP = "                    tx <= 1'b1;\n"
TXSTART = "                    tx <= 1'b0;\n"
BUSY0 = "                        tx_busy  <= 1'b0;\n"
STOPEND = "                        tx_busy  <= 1'b0;\n                        state    <= IDLE;"
VALID1 = "                            rx_valid <= 1'b1;\n                            state    <= IDLE;"
VALID0 = "            rx_valid <= 1'b0;\n            rx_error <= 1'b0;\n            case (state)"
VREG = "    reg        rx_meta, rx_sync;"
BITINC = ("                        if (bit_idx == 3'd7)\n                            state <= STOP;\n"
          "                        else\n                            bit_idx <= bit_idx + 3'd1;")
BITINC_B = ("                        bit_idx = bit_idx + 3'd1;\n                        if (bit_idx == 3'd7)\n"
            "                            state <= STOP;")


def blocking(text):
    """Baud counter written with '=' and incremented before it is compared."""
    out = text.replace(TICK, "baud_cnt = baud_cnt + 16'd1;\n                    " + TICK)
    out = out.replace("                    end else\n                        " + INC, "                    end")
    return out.replace("baud_cnt <= 16'd0;", "baud_cnt = 16'd0;")


def rep(file, old, new, count=-1):
    return (file, old, new, count)


# (id, slug, label, module, signal, cause, [variant, variant, ...])
BUGS = [
 (1, "wrong_baud", "baud_count_too_long", T, "baud_cnt",
  "Baud counter counts one clock too many per bit",
  [[rep(T, TICK, "if (baud_cnt == CLKS_PER_BIT) begin")],
   [rep(T, TICK, "if (baud_cnt == CLKS_PER_BIT + 1) begin")],
   [rep(R, TICK, "if (baud_cnt == CLKS_PER_BIT) begin")],
   [rep(R, TICK, "if (baud_cnt == CLKS_PER_BIT + 1) begin")],
   [rep(T, TICK, "if (baud_cnt == CLKS_PER_BIT) begin"), rep(R, TICK, "if (baud_cnt == CLKS_PER_BIT) begin")],
   [rep(T, TICK, "if (baud_cnt > CLKS_PER_BIT + 1) begin")]]),
 (2, "no_reset", "reset_incomplete", T, "state",
  "Reset does not clear the state machine",
  [[rep(T, RST_STATE, RST_NOSTATE)],
   [rep(R, RST_STATE, RST_NOSTATE)],
   [rep(T, RST_STATE, RST_NOSTATE), rep(T, "            tx_busy  <= 1'b0;\n            tx_done", "            tx_done")],
   [rep(T, RST_STATE + "            bit_idx  <= 3'd0;\n            shift    <= 8'd0;\n", "")],
   [rep(R, RST_STATE + "            bit_idx  <= 3'd0;\n            shift    <= 8'd0;\n", "")],
   [rep(T, RST_STATE, RST_NOSTATE), rep(R, RST_STATE, RST_NOSTATE)]]),
 (3, "msb_first", "tx_msb_first", T, "shift",
  "Data is sent MSB first instead of LSB first",
  [[rep(T, TXSH, "tx <= shift[7];"), rep(T, SHR, "shift    <= {shift[6:0], 1'b0};")],
   [rep(T, "shift   <= tx_data;", "shift   <= {tx_data[0], tx_data[1], tx_data[2], tx_data[3], tx_data[4], tx_data[5], tx_data[6], tx_data[7]};")],
   [rep(T, TXSH, "tx <= shift[3'd7 - bit_idx];"), rep(T, SHR, "shift    <= shift;")],
   [rep(T, TXSH, "tx <= shift[7];"), rep(T, SHR, "shift    <= {shift[6:0], shift[7]};")],
   [rep(T, TXSH, "tx <= tx_data[3'd7 - bit_idx];")]]),
 (4, "bad_stop", "stop_bit_low", T, "tx",
  "Stop bit is 0 instead of 1",
  [[rep(T, TXSTOP, "                    tx <= 1'b0;\n")],
   [rep(T, TXSTOP, "                    tx <= (baud_cnt > CLKS_PER_BIT - 3);\n")],
   [rep(T, TXSTOP, "                    tx <= shift[0];\n")],
   [rep(T, TXSTOP, "                    tx <= (baud_cnt >= CLKS_PER_BIT - CLKS_PER_BIT / 4);\n")],
   [rep(T, TXSTOP, "                    tx <= tx_done;\n")]]),
 (5, "short_byte", "bit_count_short", T, "bit_idx",
  "Bit counter stops one bit early, the last data bit is lost",
  [[rep(T, LAST, "if (bit_idx == 3'd6)")],
   [rep(R, LAST, "if (bit_idx == 3'd6)")],
   [rep(T, LAST, "if (bit_idx == 3'd6)"), rep(R, LAST, "if (bit_idx == 3'd6)")],
   [rep(T, LAST, "if (bit_idx == 3'd5)")],
   [rep(T, LAST, "if (bit_idx >= 3'd6)"), rep(T, SHR, "shift    <= {1'b1, shift[7:1]};")],
   [rep(R, LAST, "if (bit_idx == 3'd5)")]]),
 (6, "edge_sample", "rx_sample_edge", R, "baud_cnt",
  "Receiver samples at the edge of the bit, not the middle",
  [[rep(R, HALF, "if (baud_cnt == CLKS_PER_BIT - 1) begin")],
   [rep(R, HALF, "if (baud_cnt == 0) begin")],
   [rep(R, HALF, "if (baud_cnt == 1) begin")],
   [rep(R, HALF, "if (baud_cnt == CLKS_PER_BIT - 2) begin")],
   [rep(R, HALF, "if (baud_cnt == CLKS_PER_BIT / 8) begin")],
   [rep(R, HALF, "if (baud_cnt == CLKS_PER_BIT - CLKS_PER_BIT / 8) begin")]]),
 (7, "busy_stuck", "busy_stuck_high", T, "tx_busy",
  "tx_busy never goes low, so no second byte is sent",
  [[rep(T, BUSY0, "")],
   [rep(T, BUSY0, "                        tx_busy  <= 1'b1;\n")],
   [rep(T, BUSY0, "                        tx_busy  <= (state == STOP);\n")],
   [rep(T, STOPEND, "                        tx_busy  <= (bit_idx == 3'd0) ? 1'b0 : 1'b1;\n                        state    <= IDLE;")],
   [rep(T, STOPEND, "                        state    <= STOP;")]]),
 (8, "wrong_state", "fsm_wrong_next_state", T, "state",
  "Wrong next state after STOP (goes to DATA, not IDLE)",
  [[rep(T, STOPEND, STOPEND.replace("IDLE", "DATA"))],
   [rep(T, STOPEND, STOPEND.replace("IDLE", "START"))],
   [rep(R, VALID1, VALID1.replace("IDLE", "DATA"))],
   [rep(R, VALID1, VALID1.replace("IDLE", "START"))],
   [rep(T, STOPEND, "                        state    <= DATA;")]]),
 (9, "wrong_shift", "shift_wrong_direction", R, "shift",
  "Shift register shifts the wrong way",
  [[rep(R, RXSH, "shift    <= {shift[6:0], rx_sync};")],
   [rep(T, SHR, "shift    <= {shift[6:0], 1'b0};")],
   [rep(T, SHR, "shift    <= {shift[6:0], shift[7]};")],
   [rep(R, RXSH, "shift[3'd7 - bit_idx] <= rx_sync;")],
   [rep(T, SHR, "shift    <= {shift[6:0], 1'b1};")],
   [rep(R, RXSH, "shift    <= (shift << 1) | {7'd0, rx_sync};")]]),
 (10, "no_start", "start_bit_missing", T, "state",
  "Start bit is missing",
  [[rep(T, "                        state   <= START;", "                        state   <= DATA;")],
   [rep(T, TXSTART, "                    tx <= 1'b1;\n")],
   [rep(T, TXSTART, "                    tx <= (baud_cnt != 0);\n")],
   [rep(T, TXSTART, "")],
   [rep(T, TXSTART, "                    tx <= !tx_busy || (baud_cnt > 1);\n")]]),
 (11, "blocking", "blocking_assignment", T, "baud_cnt",
  "Blocking = used instead of non-blocking <= in a clocked block",
  [["blocking:" + T],
   ["blocking:" + R],
   ["blocking:" + T, "blocking:" + R],
   [rep(T, BITINC, BITINC_B)],
   [rep(R, BITINC, BITINC_B)],
   [rep(T, SHR, "shift    = {1'b0, shift[7:1]};"), rep(T, "tx <= shift[0];", ""),
    rep(T, "                        " + INC + "\n                end\n\n                STOP",
        "                        " + INC + "\n                    tx <= shift[0];\n                end\n\n                STOP")]]),
 (12, "long_valid", "valid_pulse_long", R, "rx_valid",
  "rx_valid pulse lasts two clocks instead of one",
  [[rep(R, VREG, VREG + "\n    reg        rx_valid_q;"),
    rep(R, VALID0, "            rx_valid_q <= rx_valid;\n" + VALID0.replace("rx_valid <= 1'b0", "rx_valid <= rx_valid & ~rx_valid_q"))],
   [rep(R, VREG, VREG + "\n    reg [1:0]  rx_valid_q;"),
    rep(R, VALID0, "            rx_valid_q <= {rx_valid_q[0], rx_valid};\n" + VALID0.replace("rx_valid <= 1'b0", "rx_valid <= rx_valid & ~rx_valid_q[1]"))],
   [rep(R, VALID0, VALID0.replace("rx_valid <= 1'b0;", "if (state == START) rx_valid <= 1'b0;"))],
   [rep(R, VALID0, VALID0.replace("rx_valid <= 1'b0;", "if (baud_cnt == 2) rx_valid <= 1'b0;"))],
   [rep(R, VREG, VREG + "\n    reg [2:0]  hold;\n    initial hold = 0;"),
    rep(R, VALID0, "            hold <= rx_valid ? hold + 3'd1 : 3'd0;\n" + VALID0.replace("rx_valid <= 1'b0", "rx_valid <= rx_valid & (hold < 3'd4)"))]]),
]
LABELS = [b[2] for b in BUGS]


def build(changes, out_dir):
    """Copy the good design to out_dir and apply the changes."""
    out_dir = Path(out_dir)
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    text = {f.name: f.read_text() for f in RTL.glob("*.v")}
    for ch in changes:
        if isinstance(ch, str):                       # "blocking:<file>"
            name = ch.split(":")[1]
            new = blocking(text[name])
        else:
            name, old, new_txt, count = ch
            assert old in text[name], f"text not found in {name}: {old!r}"
            new = text[name].replace(old, new_txt, count)
        text[name] = new
    for name, t in text.items():
        (out_dir / name).write_text(t)
    return out_dir


def main():
    answers = {}
    for num, slug, label, module, signal, cause, variants in BUGS:
        folder = f"bug{num:02d}_{slug}"
        build(variants[0], ROOT / "bugs" / folder)
        answers[folder] = dict(label=label, module=module, signal=signal, cause=cause)
    (ROOT / "bugs" / "answers.json").write_text(json.dumps(answers, indent=2) + "\n")
    print(f"Made {len(BUGS)} buggy designs and bugs/answers.json")


if __name__ == "__main__":
    main()
