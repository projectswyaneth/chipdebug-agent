"""A tiny waveform (.vcd) reader.

A .vcd file is plain text: "#100" means time 100, "1!" means signal "!" became 1.
We only want one value per clock, so we take a snapshot at each falling clock edge
(in the middle of the cycle, when all signals are stable).
"""
import numpy as np

NAMES = ["rst", "loopback", "rx_ext", "tx_start", "tx_data", "tx", "tx_busy", "tx_done",
         "rx_line", "rx_data", "rx_valid", "rx_error",
         "u_tx.state", "u_tx.baud_cnt", "u_tx.bit_idx", "u_tx.shift",
         "u_rx.state", "u_rx.baud_cnt", "u_rx.bit_idx", "u_rx.shift", "u_rx.rx_sync"]


def read(path):
    """Returns {signal name: numpy array, one value per clock} plus 't' in ns."""
    ids, scope = {}, []
    rows, times = [], []
    cur, t, clk_id = {}, 0, None
    with open(path) as f:
        for line in f:                               # 1) header: signal names
            p = line.split()
            if not p:
                continue
            if p[0] == "$scope":
                scope.append(p[2])
            elif p[0] == "$upscope":
                scope.pop()
            elif p[0] == "$var":
                full = ".".join(scope[2:] + [p[4]])  # drop "tb_top.dut."
                if full == "clk":
                    clk_id = p[3]
                elif full in NAMES:
                    ids.setdefault(p[3], []).append(NAMES.index(full))
            elif p[0] == "$enddefinitions":
                break
        cur = [0] * len(NAMES)
        clk = fell = False
        for line in f:                               # 2) body: value changes
            c = line[0]
            if c == "#":
                if fell:
                    rows.append(cur.copy())
                    times.append(t)
                    fell = False
                t = int(line[1:])
            elif c in "01xz":
                sid, v = line[1:].strip(), c == "1"
                if sid == clk_id:
                    fell, clk = clk and not v, v
                for i in ids.get(sid, ()):
                    cur[i] = int(v)
            elif c == "b":
                val, sid = line[1:].split()
                if sid in ids:
                    v = int(val.replace("x", "0").replace("z", "0"), 2)
                    for i in ids[sid]:
                        cur[i] = v
    a = np.array(rows, dtype=np.int32).reshape(-1, len(NAMES))
    w = {n: a[:, i] for i, n in enumerate(NAMES)}
    w["t"] = np.array(times, dtype=np.int64) // 1000      # timescale is 1 ps
    return w
