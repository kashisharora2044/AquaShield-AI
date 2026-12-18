"""
AquaShield AI - training script (reproduces aquashield_flood_model.joblib).

Run from the project root:
    python training/train_model.py --csv "path/to/rainfall in india 1901-2015.csv"

WHAT THE MODEL PREDICTS
The class (Low / Medium / High) is defined from the full June-September total:
its z-score against the region's own history (<0 Low, 0..1 Medium, >=1 High).
That label is a formula of the four monthly values, so a model that sees all
four months only re-learns the formula. Instead we train an EARLY-SEASON
OUTLOOK: stage 1 sees June only, stage 2 June+July, stage 3 June-August, and
each predicts the class of the FULL season. The missing months are what make
it a real prediction problem.

HONEST EVALUATION
* Region "normals" (mean/std) come from TRAINING YEARS ONLY when evaluating.
* Temporal split: train 1901-1985, validate 1986-2000 (pick class weights),
  test 2001-2015 (reported once). The deployed model is refit on all years.
* Compared against baselines, not just accuracy.
"""
import argparse, json
from pathlib import Path
import joblib
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score, recall_score, confusion_matrix

MONTHS = ["JUN", "JUL", "AUG", "SEP"]
CLASSES = ["Low", "Medium", "High"]
STAGES = {1: ["JUN"], 2: ["JUN", "JUL"], 3: ["JUN", "JUL", "AUG"]}
TRAIN_END, VAL_END = 1985, 2000


def load(csv):
    d = pd.read_csv(csv).dropna(subset=MONTHS).copy()
    d["SUBDIVISION"] = d["SUBDIVISION"].str.strip().str.upper()
    d["TOTAL"] = d[MONTHS].sum(axis=1)
    return d


def region_stats(d):
    """Per-region mean/std of each month and of the season total."""
    cols = MONTHS + ["TOTAL"]
    g = d.groupby("SUBDIVISION")[cols]
    return {"mean": g.mean(), "std": g.std(ddof=1)}


def label(z):
    return np.where(z < 0, "Low", np.where(z < 1, "Medium", "High"))


def season_z(d, st):
    m = st["mean"].loc[d.SUBDIVISION, "TOTAL"].values
    s = st["std"].loc[d.SUBDIVISION, "TOTAL"].values
    return (d["TOTAL"].values - m) / s


def features(d, st, months):
    """Region-relative anomaly (z-score) of each month known at this stage,
    plus their average. Uses only the months given - never later ones."""
    cols = {}
    for mth in months:
        m = st["mean"].loc[d.SUBDIVISION, mth].values
        s = st["std"].loc[d.SUBDIVISION, mth].values
        cols[mth] = (d[mth].values - m) / s
    X = pd.DataFrame(cols, index=d.index)
    X["AVG"] = X[months].mean(axis=1)
    return X


def fit_stage(d, st, months, class_weight):
    X, y = features(d, st, months), label(season_z(d, st))
    return LogisticRegression(max_iter=2000, class_weight=class_weight, random_state=42).fit(X, y)


def metrics(y, p):
    return {
        "accuracy": round(accuracy_score(y, p), 3),
        "macro_f1": round(f1_score(y, p, labels=CLASSES, average="macro"), 3),
        "high_recall": round(recall_score(y, p, labels=["High"], average=None)[0], 3),
        "confusion": confusion_matrix(y, p, labels=CLASSES).tolist(),
    }


def threshold_rule(X, months):
    """No-learning baseline: classify by the average anomaly of the months so far."""
    return label(X["AVG"].values)


def main(csv, out_dir):
    d = load(csv)
    print(f"{len(d)} region-years, {d.SUBDIVISION.nunique()} regions, {d.YEAR.min()}-{d.YEAR.max()}")

    tr, va, te = (d[d.YEAR <= TRAIN_END], d[(d.YEAR > TRAIN_END) & (d.YEAR <= VAL_END)], d[d.YEAR > VAL_END])
    trva = d[d.YEAR <= VAL_END]

    # ---- 1. choose class weighting on the validation years (train <= 1985) ----
    st_tr = region_stats(tr)
    weights = {"none": None, "balanced": "balanced"}
    choice, val_scores = {}, {}
    for s, months in STAGES.items():
        scores = {}
        for name, cw in weights.items():
            m = fit_stage(tr, st_tr, months, cw)
            p = m.predict(features(va, st_tr, months))
            scores[name] = f1_score(label(season_z(va, st_tr)), p, labels=CLASSES, average="macro")
        choice[s] = max(scores, key=scores.get)
        val_scores[s] = {k: round(v, 3) for k, v in scores.items()}
    print("validation macro-F1:", val_scores, "-> chosen:", choice)

    # ---- 2. final test: stats + model from <= 2000, scored on 2001-2015 ----
    st_ev = region_stats(trva)
    y_te = label(season_z(te, st_ev))
    report = {"n_test": int(len(te)), "test_years": "2001-2015",
              "test_class_share": {c: round(float((y_te == c).mean()), 3) for c in CLASSES},
              "majority_baseline_accuracy": round(float((y_te == "Low").mean()), 3), "stages": {}}
    for s, months in STAGES.items():
        m = fit_stage(trva, st_ev, months, weights[choice[s]])
        Xte = features(te, st_ev, months)
        report["stages"][s] = {
            "months": months,
            "class_weight": choice[s],
            "model": metrics(y_te, m.predict(Xte)),
            "average_anomaly_rule": metrics(y_te, threshold_rule(Xte, months)),
        }
        print(f"stage {s} {months}: model", report["stages"][s]["model"]["accuracy"],
              "F1", report["stages"][s]["model"]["macro_f1"],
              "| rule", report["stages"][s]["average_anomaly_rule"]["accuracy"],
              "F1", report["stages"][s]["average_anomaly_rule"]["macro_f1"])

    # ---- 3. deploy: refit everything on ALL years ----
    st_all = region_stats(d)
    bundle = {
        "version": 2,
        "classes": CLASSES,
        "months": MONTHS,
        "stages": {s: {"months": STAGES[s],
                       "model": fit_stage(d, st_all, STAGES[s], weights[choice[s]])} for s in STAGES},
        "stats": {"mean": st_all["mean"].to_dict("index"), "std": st_all["std"].to_dict("index")},
        "subdivisions": sorted(st_all["mean"].index),
        "trained_on": f"{d.YEAR.min()}-{d.YEAR.max()}",
        "test_report": report,
    }
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    joblib.dump(bundle, out / "aquashield_flood_model.joblib")
    (out / "evaluation.json").write_text(json.dumps(report, indent=2))
    print("saved", out / "aquashield_flood_model.joblib")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", required=True)
    ap.add_argument("--out", default="backend")
    a = ap.parse_args()
    main(a.csv, a.out)
