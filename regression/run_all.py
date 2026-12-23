"""Runs every test on every design (the good one and the 12 buggy ones).

    python regression/run_all.py

Writes results/results.json, and for each design a folder with logs and waveforms.
"""
import argparse
import json
import os
import shutil
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from simlib import ROOT, TESTS, lint, run_design  # noqa: E402

OUT = ROOT / "results"


def one(job):
    name, path, cpb = job
    work = OUT / "runs" / name
    shutil.rmtree(work, ignore_errors=True)
    res = run_design(path, work, cpb)
    (work / "lint.txt").write_text("\n".join(lint(path)) + "\n")
    shutil.rmtree(work / "build", ignore_errors=True)
    for r in res:
        if r["passed"]:                      # waveforms are big: keep only failures
            Path(r["vcd"]).unlink(missing_ok=True)
            r["vcd"] = None
        else:
            r["vcd"] = str(Path(r["vcd"]).relative_to(ROOT))
        Path(r["log"]).with_suffix(".xml").unlink(missing_ok=True)
        r["log"] = str(Path(r["log"]).relative_to(ROOT))
    return name, res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--clks-per-bit", type=int, default=16)
    ap.add_argument("--jobs", type=int, default=os.cpu_count())
    a = ap.parse_args()
    jobs = [("good", ROOT / "rtl", a.clks_per_bit)]
    jobs += [(d.name, d, a.clks_per_bit) for d in sorted((ROOT / "bugs").glob("bug*/"))]
    with ProcessPoolExecutor(a.jobs) as pool:
        results = dict(pool.map(one, jobs))

    OUT.mkdir(exist_ok=True)
    rows = [dict(design=d, **r) for d, rs in results.items() for r in rs]
    (OUT / "results.json").write_text(json.dumps(rows, indent=1) + "\n")

    short = [t.replace("test_", "")[:9] for t in TESTS]
    lines = [f"{'design':20s}" + "".join(f"{s:>10s}" for s in short)]
    for d, rs in results.items():
        lines.append(f"{d:20s}" + "".join(f"{'pass' if r['passed'] else 'FAIL':>10s}" for r in rs))
    table = "\n".join(lines)
    (OUT / "table.txt").write_text(table + "\n")
    print(table)

    good_ok = all(r["passed"] for r in results["good"])
    missed = [d for d, rs in results.items() if d != "good" and all(r["passed"] for r in rs)]
    print("\nGood design passes everything:", good_ok)
    print("Buggy designs caught:", len(results) - 1 - len(missed), "of", len(results) - 1)
    return 0 if good_ok and not missed else 1


if __name__ == "__main__":
    sys.exit(main())
