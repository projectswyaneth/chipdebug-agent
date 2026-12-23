"""Compare 10 ML models, keep the best 3, tune them, join them and validate.

    python ml/train.py

How the validation is kept honest
  1. GROUPED cross-validation. All rows of one bug variant stay together. So the
     model is always tested on a way of making the bug that it has never seen.
  2. NESTED tuning. Settings are chosen inside each training part only.
  3. The 12 OFFICIAL bugs are not touched until the very end.
"""
import json
import sys
import warnings
from pathlib import Path

import joblib
import matplotlib
import numpy as np
import pandas as pd
from lightgbm import LGBMClassifier
from sklearn.base import clone
from sklearn.ensemble import ExtraTreesClassifier, HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, top_k_accuracy_score
from sklearn.model_selection import RandomizedSearchCV, StratifiedGroupKFold
from sklearn.naive_bayes import GaussianNB
from sklearn.neighbors import KNeighborsClassifier
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import LabelEncoder, StandardScaler
from sklearn.svm import SVC
from xgboost import XGBClassifier

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "bugs"))
from make_bugs import BUGS  # noqa: E402

FOLDS, REPEATS = 4, 5
META = ["label", "variant", "cpb", "split"]


def candidates():
    s = StandardScaler
    return {
        "Logistic Regression": make_pipeline(s(), LogisticRegression(max_iter=3000)),
        "k-Nearest Neighbours": make_pipeline(s(), KNeighborsClassifier(5, weights="distance")),
        "Naive Bayes": make_pipeline(s(), GaussianNB(var_smoothing=1e-2)),
        "SVM (RBF)": make_pipeline(s(), SVC(C=10, probability=True, random_state=0)),
        "Neural Network (MLP)": make_pipeline(s(), MLPClassifier((64, 32), alpha=1e-2, max_iter=1500, random_state=0)),
        "Random Forest": RandomForestClassifier(300, random_state=0),
        "Extra Trees": ExtraTreesClassifier(300, random_state=0),
        "Hist Gradient Boosting": HistGradientBoostingClassifier(max_iter=80, min_samples_leaf=5, random_state=0),
        "XGBoost": XGBClassifier(n_estimators=150, max_depth=4, learning_rate=.1, subsample=.8,
                                 colsample_bytree=.6, random_state=0, n_jobs=2),
        "LightGBM": LGBMClassifier(n_estimators=120, num_leaves=15, min_child_samples=4, learning_rate=.1,
                                   colsample_bytree=.6, random_state=0, verbose=-1, n_jobs=2),
    }


GRIDS = {
    "Logistic Regression": {"logisticregression__C": [.03, .1, .3, 1, 3, 10, 30]},
    "k-Nearest Neighbours": {"kneighborsclassifier__n_neighbors": [1, 3, 5, 7, 9], "kneighborsclassifier__p": [1, 2]},
    "Naive Bayes": {"gaussiannb__var_smoothing": [1e-4, 1e-3, 1e-2, 1e-1, 1]},
    "SVM (RBF)": {"svc__C": [1, 3, 10, 30, 100], "svc__gamma": ["scale", .003, .01, .03]},
    "Neural Network (MLP)": {"mlpclassifier__hidden_layer_sizes": [(64,), (128,), (64, 32), (128, 64)],
                             "mlpclassifier__alpha": [1e-3, 1e-2, 1e-1, 1]},
    "Random Forest": {"max_features": ["sqrt", .3, .5], "min_samples_leaf": [1, 2, 3], "max_depth": [None, 10]},
    "Extra Trees": {"max_features": ["sqrt", .3, .5], "min_samples_leaf": [1, 2, 3], "max_depth": [None, 10]},
    "Hist Gradient Boosting": {"learning_rate": [.05, .1, .2], "max_leaf_nodes": [7, 15, 31], "l2_regularization": [0, 1]},
    "XGBoost": {"max_depth": [2, 3, 4, 6], "learning_rate": [.05, .1, .2], "colsample_bytree": [.3, .6, .9],
                "min_child_weight": [1, 2]},
    "LightGBM": {"num_leaves": [4, 7, 15], "learning_rate": [.05, .1, .2], "colsample_bytree": [.3, .6, .9]},
}


def splits(X, y, g, repeats=REPEATS):
    for r in range(repeats):
        yield from StratifiedGroupKFold(FOLDS, shuffle=True, random_state=r).split(X, y, g)


def tune(name, model, X, y, g):
    grid = GRIDS[name]
    n = min(8, int(np.prod([len(v) for v in grid.values()])))
    inner = StratifiedGroupKFold(3, shuffle=True, random_state=11)
    return RandomizedSearchCV(clone(model), grid, n_iter=n, cv=inner, scoring="f1_macro",
                              random_state=0).fit(X, y, groups=g)


def module_labels():
    """Which file was changed in each variant? (uart_tx.v, uart_rx.v or both)"""
    out = {}
    for b in BUGS:
        for v, changes in enumerate(b[6]):
            files = {c.split(":")[1] if isinstance(c, str) else c[0] for c in changes}
            out[f"{b[0]:02d}.{v}"] = files.pop() if len(files) == 1 else "both"
    return out


def main():
    df = pd.read_csv(ROOT / "ml/dataset.csv", dtype={"variant": str})
    feats = [c for c in df.columns if c not in META]
    tr, te = df[df.split == "train"], df[df.split == "official"]
    enc = LabelEncoder().fit(tr.label)
    X, y, g = tr[feats].to_numpy(), enc.transform(tr.label), tr.variant.to_numpy()
    n_cls = len(enc.classes_)
    print(f"Training rows {len(tr)} from {tr.variant.nunique()} variants, {len(feats)} features, {n_cls} classes")

    # ---- step 1: compare all candidates ----
    rows, models = [], candidates()
    folds = list(splits(X, y, g))
    for name, m in models.items():
        acc, f1 = [], []
        for a, b in folds:
            p = clone(m).fit(X[a], y[a]).predict(X[b])
            acc.append(accuracy_score(y[b], p))
            f1.append(f1_score(y[b], p, average="macro", labels=np.unique(y[b]), zero_division=0))
        rows.append(dict(model=name, accuracy=np.mean(acc), acc_std=np.std(acc), macro_f1=np.mean(f1), f1_std=np.std(f1)))
        print(f"  {name:24s} accuracy {np.mean(acc):.3f} +- {np.std(acc):.3f}   macro-F1 {np.mean(f1):.3f}", flush=True)
    table = pd.DataFrame(rows).sort_values("macro_f1", ascending=False).reset_index(drop=True)
    top3 = list(table.model[:3])
    print("Best 3:", top3)

    # ---- step 2: nested validation of the tuned top 3 and of their ensemble ----
    nested = {n: [] for n in top3 + ["Ensemble"]}
    top3acc, oof_true, oof_pred = [], [], []
    for a, b in list(splits(X, y, g, 2)):
        probs = []
        for n in top3:
            pr = tune(n, models[n], X[a], y[a], g[a]).predict_proba(X[b])
            probs.append(pr)
            nested[n].append(accuracy_score(y[b], pr.argmax(1)))
        avg = np.mean(probs, axis=0)
        nested["Ensemble"].append(accuracy_score(y[b], avg.argmax(1)))
        top3acc.append(top_k_accuracy_score(y[b], avg, k=3, labels=range(n_cls)))
        oof_true += list(y[b]); oof_pred += list(avg.argmax(1))
    nested_s = {k: dict(accuracy=float(np.mean(v)), std=float(np.std(v))) for k, v in nested.items()}
    print("Nested validation (unseen variants):")
    for k, v in nested_s.items():
        print(f"  {k:24s} accuracy {v['accuracy']:.3f} +- {v['std']:.3f}")
    print(f"  Ensemble top-3 accuracy  {np.mean(top3acc):.3f}")

    # ---- step 3: final models on all training data, then the 12 official bugs ----
    final = {n: tune(n, models[n], X, y, g).best_estimator_ for n in top3}
    mod = module_labels()
    ym = tr.variant.map(mod).to_numpy()
    module_model = ExtraTreesClassifier(400, random_state=0).fit(X, ym)
    Xt, yt = te[feats].to_numpy(), enc.transform(te.label)
    pt = np.mean([m.predict_proba(Xt) for m in final.values()], axis=0)
    is16 = (te.cpb == 16).to_numpy()
    module_ok = module_model.predict(Xt) == te.variant.map(mod).to_numpy()
    official = dict(
        at_16_clocks=dict(n=int(is16.sum()), top1=int((pt.argmax(1) == yt)[is16].sum()),
                          top3=int(sum(t in p for t, p in zip(yt[is16], np.argsort(-pt[is16])[:, :3]))),
                          module=int(module_ok[is16].sum())),
        all_baud_settings=dict(n=len(te), top1=int((pt.argmax(1) == yt).sum()), module=int(module_ok.sum())),
        per_model_at_16={n: int((m.predict(Xt) == yt)[is16].sum()) for n, m in final.items()},
        mistakes=[dict(bug=l, cpb=int(c), predicted=enc.classes_[p]) for l, c, p, t in
                  zip(te.label, te.cpb, pt.argmax(1), yt) if p != t])
    print("Official bugs:", json.dumps(official, indent=1))

    joblib.dump(dict(models=final, module_model=module_model, classes=list(enc.classes_), features=feats),
                ROOT / "ml/model.joblib", compress=3)
    (ROOT / "ml/ml_report.json").write_text(json.dumps(dict(
        rows=len(tr), variants=int(tr.variant.nunique()), features=len(feats),
        comparison=table.round(4).to_dict("records"), best3=top3, nested=nested_s,
        ensemble_top3_accuracy=float(np.mean(top3acc)), official=official,
        settings={n: {k: str(v) for k, v in m.get_params().items() if k in GRIDS[n]} for n, m in final.items()}),
        indent=1) + "\n")

    # ---- pictures ----
    (ROOT / "docs").mkdir(exist_ok=True)
    t = table[::-1]
    fig, ax = plt.subplots(figsize=(8, 4.2))
    ax.barh(t.model, t.macro_f1, xerr=t.f1_std, color=["#2a78d6" if m in top3 else "#b9c3cf" for m in t.model],
            error_kw=dict(ecolor="#555", lw=1))
    for i, v in enumerate(t.macro_f1):
        ax.text(.01, i, f"{v:.2f}", va="center", color="white" if t.model.iloc[i] in top3 else "#222")
    ax.set(xlim=(0, 1), xlabel="Macro-F1 on bug variants the model never saw (bar = mean, line = std)",
           title="10 models compared; the best 3 (blue) go into the ensemble")
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout(); fig.savefig(ROOT / "docs/model_comparison.png", dpi=130); plt.close(fig)

    cm = confusion_matrix(oof_true, oof_pred, labels=range(n_cls), normalize="true")
    fig, ax = plt.subplots(figsize=(8.4, 7.4))
    ax.imshow(cm, cmap="Blues", vmin=0, vmax=1)
    for i in range(n_cls):
        for j in range(n_cls):
            if cm[i, j] >= .005:
                ax.text(j, i, f"{100 * cm[i, j]:.0f}", ha="center", va="center", fontsize=9, color="white" if cm[i, j] > .55 else "#222")
    ax.set_xticks(range(n_cls), enc.classes_, rotation=45, ha="right"); ax.set_yticks(range(n_cls), enc.classes_)
    ax.set(xlabel="Predicted", ylabel="True bug class", title="Ensemble, unseen bug variants (% of each row)")
    fig.tight_layout(); fig.savefig(ROOT / "docs/confusion_matrix.png", dpi=130); plt.close(fig)

    a, b = folds[0]
    imp = np.mean([permutation_importance(clone(m).fit(X[a], y[a]), X[b], y[b], n_repeats=5, random_state=0).importances_mean
                   for m in final.values()], axis=0)
    o = np.argsort(imp)[-15:]
    fig, ax = plt.subplots(figsize=(8, 4.6))
    ax.barh([feats[i] for i in o], imp[o], color="#2a78d6")
    ax.set(xlabel="Accuracy lost when this fact is shuffled", title="Which facts matter most (15 of %d)" % len(feats))
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout(); fig.savefig(ROOT / "docs/feature_importance.png", dpi=130)


if __name__ == "__main__":
    main()
