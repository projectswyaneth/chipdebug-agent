"""Phase 5: turn messy logs and waveforms into short, clean facts.

There are two outputs for each design:
  * features : ~60 numbers. This is what the ML models read.
  * report   : a short JSON with sentences. This is what the LLM agent reads.

The extractor only MEASURES. It never says which bug it is, and it never opens
bugs/answers.json. Designs get a neutral name (D01, D02 ...) so that a folder
name such as "bug03_msb_first" cannot give the answer away.

    python agent/extract.py        # needs results/ from regression/run_all.py
"""
import json
import re
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import vcd  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
TX_ST = ["IDLE", "START", "DATA", "STOP"]
RX_ST = ["IDLE", "START", "DATA", "STOP", "WAIT_HIGH"]
ASSERTS = ["reset_idle", "busy_after_start", "line_idle_high", "valid_one_clock", "valid_and_error"]
TX_TESTS = ["test_single_byte", "test_all_bytes", "test_start_stop_bits", "test_bit_timing"]


def bits(v):
    return np.array([(v >> i) & 1 for i in range(8)])


def runs(mask):
    """Start index and length of every run of True."""
    m = np.concatenate([[0], np.asarray(mask, int), [0]])
    d = np.diff(m)
    s = np.flatnonzero(d == 1)
    return s, np.flatnonzero(d == -1) - s


def mean(x, default=0.0):
    x = [v for v in x if v is not None]
    return float(np.mean(x)) if len(x) else default


def next_states(state, frm, rst):
    """Which states come directly after state `frm`? (ignores resets)"""
    i = np.flatnonzero((state[:-1] == frm) & (state[1:] != frm) & (rst[1:] == 0) & (rst[:-1] == 0))
    return state[i + 1]


def frames_on_line(w, cpb):
    """For every byte given to TX: what did the line really carry?"""
    out = []
    accept = np.flatnonzero((w["tx_start"][1:] == 1) & (w["tx_busy"][1:] == 1) & (w["tx_busy"][:-1] == 0)) + 1
    if not len(accept):                       # tx_busy may be broken: use tx_start
        accept = np.flatnonzero(w["tx_start"] == 1) + 1
    for a in accept:
        mid = a + 1 + cpb // 2 + cpb * np.arange(10)
        if mid[-1] < len(w["tx"]) and not w["rst"][a:mid[-1]].any():
            out.append((int(w["tx_data"][a]), w["tx"][mid]))
    return out


def add_flags(f):
    """Yes/no facts. A state number such as 1 or 2 has no real order, so for the ML
    models "went to a wrong state" is much easier to learn than the number itself."""
    f["tx_leaves_stop_wrong"] = float(f["tx_after_stop"] not in (0, -1))
    f["rx_leaves_stop_wrong"] = float(f["rx_after_stop"] not in (0, -1))
    f["any_leaves_stop_wrong"] = max(f["tx_leaves_stop_wrong"], f["rx_leaves_stop_wrong"])
    f["any_state_in_reset"] = max(f["tx_state_in_reset"], f["rx_state_in_reset"])
    f["lint_blocking_any"] = float(f["lint_blocking"] > 0)


def analyse(results, lint_lines, cpb, root=ROOT):
    """results: list from the regression. Returns (features dict, facts dict)."""
    f, waves, logs = {}, {}, {}
    for r in results:
        f["fail_" + r["test"][5:]] = float(not r["passed"])
        logs[r["test"]] = (Path(root) / r["log"]).read_text(errors="replace")
        if r["vcd"]:
            waves[r["test"]] = vcd.read(Path(root) / r["vcd"])
    alllog = "\n".join(logs.values())

    # ---- 1. the serial line made by the transmitter ----
    fr = [x for t in TX_TESTS if t in waves for x in frames_on_line(waves[t], cpb)]
    f["tx_frames"] = float(len(fr) > 0)
    f["tx_start_low"] = mean([b[0] == 0 for _, b in fr], 1)
    f["tx_stop_high"] = mean([b[9] == 1 for _, b in fr], 1)
    f["tx_data_ok"] = mean([(b[1:9] == bits(v)).all() for v, b in fr], 1)
    odd = [(v, b) for v, b in fr if (bits(v) != bits(v)[::-1]).any()]   # not a palindrome
    f["tx_data_reversed"] = mean([(b[1:9] == bits(v)[::-1]).all() for v, b in odd])
    f["tx_first7_ok"] = mean([(b[1:8] == bits(v)[:7]).all() for v, b in fr], 1)
    for i in range(8):
        f[f"tx_bit{i}_wrong"] = mean([b[1 + i] != bits(v)[i] for v, b in fr])

    # ---- 2. bit length on the line, measured from the 0x55 frame ----
    m = re.search(r"WIDTHS \[(.*?)\]", logs["test_bit_timing"])
    wd = [int(x) for x in m.group(1).split(",")] if m and m.group(1) else []
    f["tx_bit_edges"] = float(len(wd))
    f["tx_width_diff"] = float(np.median(wd) - cpb) if wd else 0.0
    f["tx_first_width_diff"] = (wd[0] - cpb) / cpb if wd else -1.0
    m = re.search(r"BUSY clocks=(\d+) done=(\d+)", logs["test_busy_flag"])
    f["busy_bits_diff"] = (int(m.group(1)) - 10 * cpb) / cpb if m else 0.0
    f["done_pulses"] = float(m.group(2)) if m else 0.0

    # ---- 3. what the receiver reported ----
    def sent_received(test):
        ev = re.findall(r"(TXN sent|RCV data|ERR)(?:=0x(\w\w))? t=(\d+)", logs[test])
        sent, got = [], []
        for kind, val, _ in ev:
            if kind == "TXN sent":
                sent.append(int(val, 16)); got.append([])
            elif kind == "RCV data" and got:
                got[-1].append(int(val, 16))
        return sent, got, sum(k == "ERR" for k, _, _ in ev)

    for tag, tests in (("ext", ["test_rx_external"]), ("tol", ["test_rx_tolerance"]),
                       ("loop", ["test_single_byte", "test_all_bytes"])):
        sent, got, err = [], [], 0
        for t in tests:
            s, g, e = sent_received(t)
            sent += s; got += g; err += e
        first = [(s, g[0]) for s, g in zip(sent, got) if g]
        n = max(len(sent), 1)
        f[f"{tag}_bytes_per_frame"] = sum(len(g) for g in got) / n
        f[f"{tag}_errors_per_frame"] = err / n
        f[f"{tag}_ok"] = mean([s == g for s, g in first])
        nonpal = [(s, g) for s, g in first if (bits(s) != bits(s)[::-1]).any()]
        f[f"{tag}_reversed"] = mean([(bits(g) == bits(s)[::-1]).all() for s, g in nonpal])
        f[f"{tag}_shifted_left"] = mean([g & 0xFE == (s << 1) & 0xFE for s, g in first])
        f[f"{tag}_bits_wrong"] = mean([(bits(s) != bits(g)).sum() for s, g in first])

    # ---- 4. inside the state machines (from the waveforms) ----
    valid_w, sample, rx_bit, rx_n, tx_n, tx_after, rx_after = [], [], [], [], [], [], []
    tx_rst, rx_rst, stuck = 0, 0, 0
    for t, w in waves.items():
        valid_w += list(runs(w["rx_valid"])[1])
        tx_after += list(next_states(w["u_tx.state"], 3, w["rst"]))
        rx_after += [s for s in next_states(w["u_rx.state"], 3, w["rst"]) if s != 4]
        stuck = max(stuck, int(w["tx_busy"][-1]) if t != "test_back_to_back" else 0)
        in_rst = np.flatnonzero((w["rst"][1:] == 1) & (w["rst"][:-1] == 1)) + 1
        tx_rst = max(tx_rst, int((w["u_tx.state"][in_rst] != 0).any()))
        rx_rst = max(rx_rst, int((w["u_rx.state"][in_rst] != 0).any()))
        for st, ln, dst in ((w["u_tx.state"], "tx", tx_n), (w["u_rx.state"], "rx", rx_n)):
            s, n = runs(st == 2)          # skip frames that were cut by a reset
            dst += [x / cpb for a, x in zip(s[:4], n) if not w["rst"][a:a + x + 2].any()]
        # time from the falling edge of the start bit to the first DATA state
        s, _ = runs(w["u_rx.state"] == 1)
        for i in s[:4]:
            after = np.flatnonzero(w["u_rx.state"][i:i + 3 * cpb] == 2)
            if len(after):
                sample.append(after[0] / cpb)
        chg = np.flatnonzero((np.diff(w["u_rx.bit_idx"]) != 0) & (w["u_rx.state"][1:] == 2)
                             & (w["u_rx.state"][:-1] == 2))
        gap = np.diff(chg)
        rx_bit += [g - cpb for g in gap if g < 1.5 * cpb]
    f["rx_valid_width"] = float(np.log2(max(valid_w))) if valid_w else 0.0
    f["rx_start_to_data"] = float(np.median(sample)) if sample else 0.5
    f["rx_bit_width_diff"] = float(np.median(rx_bit)) if rx_bit else 0.0
    f["tx_data_state_bits"] = float(np.median(tx_n)) if tx_n else 8.0
    f["rx_data_state_bits"] = float(np.median(rx_n)) if rx_n else 8.0
    f["tx_after_stop"] = float(np.bincount(tx_after).argmax()) if len(tx_after) else -1.0
    f["rx_after_stop"] = float(np.bincount(rx_after).argmax()) if len(rx_after) else -1.0
    f["tx_state_in_reset"], f["rx_state_in_reset"] = float(tx_rst), float(rx_rst)
    f["busy_high_at_end"] = float(stuck)

    # ---- 5. assertions and lint ----
    for a in ASSERTS:
        f["assert_" + a] = float(np.log1p(len(re.findall(f"ASSERT_FAIL {a}", alllog))))
    f["lint_blocking"] = float(np.log1p(sum(x.startswith("BLKSEQ") for x in lint_lines)))
    f["lint_other"] = float(np.log1p(sum(not x.startswith("BLKSEQ") for x in lint_lines if x)))
    add_flags(f)
    return f, dict(waves=waves, frames=fr, widths=wd)


# ---------------------------------------------------------------- report
def table_around(w, t_ns, cpb, rows=12):
    """A small table of signals, one row per half bit, just before time t_ns."""
    end = min(int(np.searchsorted(w["t"], t_ns)), len(w["t"]) - 1)
    out = []
    for i in range(max(0, end - rows * cpb // 2), end + 1, max(cpb // 2, 1)):
        g = lambda n: int(w[n][i])  # noqa: E731
        out.append(f"t={g('t')} tx={g('tx')} busy={g('tx_busy')} rx_line={g('rx_line')} "
                   f"TX[{TX_ST[g('u_tx.state') & 3]} bit={g('u_tx.bit_idx')} baud={g('u_tx.baud_cnt')} "
                   f"shift=0x{g('u_tx.shift'):02X}] RX[{RX_ST[min(g('u_rx.state'), 4)]} "
                   f"bit={g('u_rx.bit_idx')} baud={g('u_rx.baud_cnt')} shift=0x{g('u_rx.shift'):02X}] "
                   f"valid={g('rx_valid')} err={g('rx_error')}")
    return out


def pct(x):
    return f"{100 * x:.0f}%"


def observations(f, cpb):
    """Turns the numbers into plain sentences. Facts only, no diagnosis."""
    o = []
    add = lambda cond, s: o.append(s) if cond else None  # noqa: E731
    if f["tx_frames"]:
        add(f["tx_start_low"] < .99, f"TX line: start bit is 0 in only {pct(f['tx_start_low'])} of frames")
        add(f["tx_data_ok"] < .99, f"TX line: data bits match the sent byte in {pct(f['tx_data_ok'])} of frames")
        add(f["tx_data_ok"] > .99, "TX line: data bits are correct in all frames")
        add(f["tx_data_reversed"] > .5, f"TX line: data bits are the mirror image of the sent byte in {pct(f['tx_data_reversed'])} of frames")
        bad = [i for i in range(8) if f[f"tx_bit{i}_wrong"] > .1]
        add(bad and f["tx_data_reversed"] < .5, f"TX line: wrong data bit positions: {bad}" + ("" if len(bad) == 8 else " (the others are right)"))
        add(f["tx_stop_high"] < .99, f"TX line: stop bit is 1 in only {pct(f['tx_stop_high'])} of frames")
        add(f["tx_stop_high"] > .99, "TX line: stop bit is 1 in all frames")
    add(f["tx_width_diff"], f"TX line: a bit lasts {cpb + f['tx_width_diff']:.0f} clocks, expected {cpb}")
    add(f["fail_bit_timing"] and not f["tx_width_diff"], f"TX line: bit length is {cpb} clocks as expected, but the edge pattern of 0x55 is wrong")
    add(not f["fail_bit_timing"], "TX line: bit timing is correct")
    add(abs(f["busy_bits_diff"]) > .15, f"tx_busy is high for {10 + f['busy_bits_diff']:.1f} bit times, expected 10")
    add(f["busy_high_at_end"], "tx_busy is still high at the end of a test, when nothing should be sent")
    add(f["done_pulses"] != 1, f"tx_done pulses {f['done_pulses']:.0f} times for one byte, expected 1")
    add(abs(f["tx_data_state_bits"] - 8) > .6, f"TX stays in the DATA state for {f['tx_data_state_bits']:.1f} bit times, expected 8")
    add(abs(f["rx_data_state_bits"] - 8) > .6, f"RX stays in the DATA state for {f['rx_data_state_bits']:.1f} bit times, expected 8")
    add(f["tx_after_stop"] not in (0, -1), f"TX goes from STOP to {TX_ST[int(f['tx_after_stop'])]}, expected IDLE")
    add(f["rx_after_stop"] not in (0, -1), f"RX goes from STOP to {RX_ST[int(f['rx_after_stop'])]}, expected IDLE")
    add(f["tx_state_in_reset"], "TX state is not IDLE while rst is high")
    add(f["rx_state_in_reset"], "RX state is not IDLE while rst is high")
    add(abs(f["rx_start_to_data"] - .5) > .1, f"RX waits {f['rx_start_to_data']:.2f} bit times from the start edge to its bit timing reference, expected 0.50")
    add(f["rx_bit_width_diff"], f"RX uses {cpb + f['rx_bit_width_diff']:.0f} clocks per bit, expected {cpb}")
    add(f["rx_valid_width"], f"rx_valid stays high for up to {2 ** f['rx_valid_width']:.0f} clocks, expected 1")
    add(not f["fail_rx_external"], "Receiver alone (perfect outside frames): works")
    if f["fail_rx_external"]:
        o.append(f"Receiver alone (perfect outside frames): {f['ext_bytes_per_frame']:.1f} bytes reported per frame, "
                 f"{pct(f['ext_ok'])} of values correct, {pct(f['ext_reversed'])} mirrored")
    add(f["fail_rx_tolerance"] and not f["fail_rx_external"], "Receiver fails when the outside baud rate is 3% off")
    add(f["loop_errors_per_frame"], f"Loopback: rx_error pulses {f['loop_errors_per_frame']:.1f} times per frame")
    for a in ASSERTS:
        add(f["assert_" + a], f"Assertion '{a}' failed {np.expm1(f['assert_' + a]):.0f} times")
    add(f["lint_blocking"], f"Lint: {np.expm1(f['lint_blocking']):.0f} BLKSEQ warnings (blocking '=' in a clocked block)")
    add(f["lint_other"], f"Lint: {np.expm1(f['lint_other']):.0f} other warnings")
    return o


def make_report(name, results, lint_lines, f, facts, cpb):
    failed = [r for r in results if not r["passed"]]
    first = min(failed, key=lambda r: (r["fail_time_ns"] or 1e12), default=None)
    rep = dict(design=name, clks_per_bit=cpb,
               failing_tests=[dict(test=r["test"], error=r["message"], time_ns=r["fail_time_ns"]) for r in failed],
               passing_tests=[r["test"] for r in results if r["passed"]],
               observations=observations(f, cpb),
               lint=[x for x in lint_lines if x][:6])
    if first:
        rep["first_failure"] = dict(test=first["test"], time_ns=first["fail_time_ns"], error=first["message"])
        w = facts["waves"].get(first["test"])
        if w is not None and first["fail_time_ns"]:
            rep["signals_before_first_failure"] = table_around(w, first["fail_time_ns"], cpb)
    return rep


def main(cpb=16):
    rows = json.loads((ROOT / "results/results.json").read_text())
    names = [d for d in dict.fromkeys(r["design"] for r in rows) if d != "good"]
    out = ROOT / "results" / "reports"
    out.mkdir(parents=True, exist_ok=True)
    order = np.random.default_rng(7).permutation(len(names))   # shuffled names
    secret = {}
    for k, idx in enumerate(order, 1):
        design, alias = names[idx], f"D{k:02d}"
        res = [r for r in rows if r["design"] == design]
        lint_lines = (ROOT / "results/runs" / design / "lint.txt").read_text().splitlines()
        f, facts = analyse(res, lint_lines, cpb)
        rep = make_report(alias, res, lint_lines, f, facts, cpb)
        rep["features"] = {k2: round(v, 4) for k2, v in f.items()}
        (out / f"{alias}.json").write_text(json.dumps(rep, indent=1) + "\n")
        secret[alias] = design
        print(f"{alias}: {len(rep['failing_tests'])} failing tests, {len(rep['observations'])} observations")
    # only the evaluator and the source-code tool use this file, never the LLM
    (ROOT / "results" / "design_map.json").write_text(json.dumps(secret, indent=1) + "\n")


if __name__ == "__main__":
    main()
