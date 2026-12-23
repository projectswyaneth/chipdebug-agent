"""Use the trained ensemble: average the probabilities of the best 3 models."""
from functools import lru_cache
from pathlib import Path

import joblib
import numpy as np

PATH = Path(__file__).resolve().parent / "model.joblib"


@lru_cache
def load():
    if not PATH.exists():
        raise SystemExit("No trained model yet. Run: python ml/train.py")
    return joblib.load(PATH)


def predict(features):
    b = load()
    x = np.array([[features[c] for c in b["features"]]])
    each = {n: m.predict_proba(x)[0] for n, m in b["models"].items()}
    p = np.mean(list(each.values()), axis=0)
    order = np.argsort(-p)[:3]
    module = str(b["module_model"].predict(x)[0])
    return dict(top3=[{"class": b["classes"][i], "p": round(float(p[i]), 3)} for i in order],
                models={n: b["classes"][int(q.argmax())] for n, q in each.items()},
                module=module)
