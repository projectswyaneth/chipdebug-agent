"""Draws the 0x55 frame from results/simple.vcd as a picture (docs/uart_frame.png)."""
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "agent"))
import vcd

src = (ROOT / "results/simple.vcd").read_text().replace("$scope module tb_simple", "$scope module tb_top")
tmp = ROOT / "results/_tmp.vcd"
tmp.write_text(src)
w = vcd.read(tmp)
tmp.unlink()
rows = [("tx", "tx (serial line)"), ("tx_busy", "tx_busy"), ("u_tx.state", "TX state"), ("rx_valid", "rx_valid")]
fig, ax = plt.subplots(figsize=(10, 4))
for k, (n, label) in enumerate(rows):
    y = -k * 1.5
    v = w[n]
    if n == "u_tx.state":
        names = ["IDLE", "START", "DATA", "STOP"]
        start = 0
        for i in range(1, len(v) + 1):
            if i == len(v) or v[i] != v[start]:
                ax.fill_between([w["t"][start], w["t"][i - 1]], y, y + 1, color=["#e8edf2", "#f6c667", "#8fbdf0", "#f3a487"][v[start]], step="post")
                if i - start > 8:
                    ax.text((w["t"][start] + w["t"][i - 1]) / 2, y + .5, names[v[start]], ha="center", va="center", fontsize=9)
                start = i
    else:
        ax.step(w["t"], v + y, where="post", color="#1b5fae", lw=1.6)
    ax.text(-25, y + .5, label, ha="right", va="center")
a = int((w["tx"] == 0).argmax())
for i, b in enumerate(["start"] + [f"b{i}" for i in range(8)] + ["stop"]):
    ax.text(w["t"][a] + 160 * i + 80, 1.12, b, ha="center", fontsize=9, color="#555")
ax.set(xlabel="time (ns)", yticks=[], title="UART frame for 0x55 (16 clocks per bit, simulated with Icarus Verilog)")
ax.title.set_position((.5, 1.05)); ax.set_ylim(-4.7, 1.5)
ax.spines[["top", "right", "left"]].set_visible(False)
fig.tight_layout()
fig.savefig(ROOT / "docs/uart_frame.png", dpi=130)
