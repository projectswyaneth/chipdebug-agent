"""Makes the training data for the ML models by simulating many broken designs.

    python ml/make_dataset.py          # about 15 minutes on 2 cores

Every row = one broken design, tested with the full regression.
  split = train    : bug variants 1, 2, 3 ... (NOT the 12 official bugs)
  split = official : the 12 official bugs. Never used for training or model choice.
"""
import argparse
import os
import shutil
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
for d in ("regression", "agent", "bugs"):
    sys.path.insert(0, str(ROOT / d))
from extract import analyse  # noqa: E402
from make_bugs import BUGS, build  # noqa: E402
from simlib import lint, run_design  # noqa: E402

CPBS = [8, 12, 16, 24]                    # different baud settings


def one(job):
    label, num, var, changes, cpb = job
    tmp = Path(tempfile.mkdtemp(prefix="cda_"))
    try:
        d = build(changes, tmp / "rtl") if changes is not None else ROOT / "rtl"
        # variant 0 at 16 clocks uses the same seed as the normal regression
        seed = 1 if var == 0 and cpb == 16 else 1000 * num + 10 * var + cpb
        res = run_design(d, tmp / "work", cpb, seed)
        f, _ = analyse(res, lint(d), cpb)
        return dict(label=label, variant=f"{num:02d}.{var}", cpb=cpb,
                    split="official" if var == 0 else "train", **f)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--jobs", type=int, default=os.cpu_count())
    a = ap.parse_args()
    # the good design must pass at every baud setting, or the labels mean nothing
    jobs = [("good", 0, 0, None, c) for c in CPBS]
    jobs += [(b[2], b[0], v, ch, c) for b in BUGS for v, ch in enumerate(b[6]) for c in CPBS]
    rows = []
    with ProcessPoolExecutor(a.jobs) as pool:
        for i, r in enumerate(pool.map(one, jobs), 1):
            rows.append(r)
            if i % 20 == 0:
                print(f"{i}/{len(jobs)}", flush=True)
    df = pd.DataFrame(rows)
    fails = df.filter(like="fail_").sum(axis=1)
    assert (fails[df.label == "good"] == 0).all(), "the good design fails at some baud setting"
    df = df[df.label != "good"]
    silent = df[fails[df.index] == 0]
    if len(silent):
        print("No test noticed these (dropped):", list(silent.variant + "@" + silent.cpb.astype(str)))
    df = df.drop(silent.index)
    df.to_csv(ROOT / "ml" / "dataset.csv", index=False, float_format="%.5g")
    print(df.groupby("split").agg(rows=("label", "size"), variants=("variant", "nunique")))


if __name__ == "__main__":
    main()
