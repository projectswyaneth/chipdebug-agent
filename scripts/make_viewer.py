"""Makes results_viewer.html, a page that shows every bug, its waves and the AI answers.

    python scripts/make_viewer.py       # after: make regression extract index train eval
"""
import difflib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "agent"), str(ROOT / "bugs")]
import vcd  # noqa: E402
from triage import MODES, triage  # noqa: E402

ORDER = ["test_single_byte", "test_all_bytes", "test_back_to_back", "test_start_stop_bits", "test_bit_timing",
         "test_reset_mid_frame", "test_bad_stop_bit", "test_busy_flag", "test_rx_external", "test_rx_tolerance"]


def wave(folder):
    """Simulate the demo and keep only the clocks where a signal changes."""
    with tempfile.TemporaryDirectory() as t:
        src = [str(Path(folder) / f) for f in ("uart_tx.v", "uart_rx.v", "uart_top.v")]
        subprocess.run(["iverilog", "-g2012", "-o", f"{t}/s", str(ROOT / "tests/tb_demo.v"), *src], check=True)
        subprocess.run(["vvp", f"{t}/s", f"+vcd={t}/w.vcd"], check=True, capture_output=True)
        w = vcd.read(f"{t}/w.vcd")
    out = {}
    for name, key in (("tx", "tx"), ("busy", "tx_busy"), ("valid", "rx_valid"), ("err", "rx_error"), ("rst", "rst"),
                      ("txs", "u_tx.state"), ("rxs", "u_rx.state")):
        v = w[key]
        out[name] = [[0, int(v[0])]] + [[i, int(v[i])] for i in range(1, len(v)) if v[i] != v[i - 1]]
    out["got"] = [[int(i), int(w["rx_data"][i])] for i in range(len(w["rx_valid"])) if w["rx_valid"][i]]
    out["n"] = len(w["tx"])
    return out


def changed(folder):
    """The Verilog lines that are different from the good design."""
    res = []
    for f in ("uart_tx.v", "uart_rx.v"):
        a, b = (ROOT / "rtl" / f).read_text().splitlines(), (Path(folder) / f).read_text().splitlines()
        for op, i, i2, j, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
            if op != "equal":
                res.append(dict(file=f, line=i + 1, good=[x.strip() for x in a[i:i2]], bad=[x.strip() for x in b[j:j2]]))
    return res


def main():
    answers = json.loads((ROOT / "bugs/answers.json").read_text())
    alias = {v: k for k, v in json.loads((ROOT / "results/design_map.json").read_text()).items()}
    rows = json.loads((ROOT / "results/results.json").read_text())
    ev = json.loads((ROOT / "results/evaluation.json").read_text())
    ml = json.loads((ROOT / "ml/ml_report.json").read_text())
    bugs = []
    for d, true in answers.items():
        r = triage(alias[d], "ml_rag")
        t = r["trace"][0]
        rep = json.loads((ROOT / "results/reports" / f"{alias[d]}.json").read_text())
        res = {x["test"]: x for x in rows if x["design"] == d}
        bugs.append(dict(
            id=alias[d], cause=true["cause"], label=true["label"], module=true["module"],
            tests=[dict(name=n[5:].replace("_", " "), ok=res[n]["passed"], msg=res[n]["message"]) for n in ORDER],
            facts=rep["observations"], top3=t["ml_top3"], models=t["models"],
            note=t["notes"][0].split("#")[1], answer=r["answer"]["most_likely_cause"],
            said=r["answer"]["bug_class"], said_module=r["answer"]["suspect_module"], next=r["answer"]["next_check"],
            answers={m: c["predicted"] for m in MODES if m in ev for c in ev[m]["cases"] if c["design"] == alias[d]},
            wave=wave(ROOT / "bugs" / d), diff=changed(ROOT / "bugs" / d)))
    data = dict(good=wave(ROOT / "rtl"), bugs=bugs,
                ml=dict(rows=ml["comparison"], best=ml["best3"], ens=ml["nested"]["Ensemble"]["accuracy"],
                        variants=ml["variants"]),
                modes={m: ({k: ev[m][k] for k in ("top1", "module", "n", "llm", "mean_seconds")} if m in ev else None)
                       for m in MODES})
    page = (ROOT / "scripts/viewer_template.html").read_text(encoding="utf-8")
    text = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
    page = page.replace("/*DATA*/null", text)
    (ROOT / "results_viewer.html").write_text(page, encoding="utf-8")
    (ROOT / "docs/index.html").write_text(page, encoding="utf-8")      # the live demo (GitHub Pages)
    print("Made results_viewer.html. Double-click it to open it in your browser.")


if __name__ == "__main__":
    main()
