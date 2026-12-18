"""
AquaShield AI - monsoon rainfall-risk prediction.

Loads the trained bundle (see training/train_model.py) and classifies a region's
June-September rainfall as Low / Medium / High *relative to that region's own
history* (z-score of the season total: <0 Low, 0..1 Medium, >=1 High).

Two modes, chosen by how many months you pass in:

* 4 months (Jun-Sep)  -> the season is complete, so the class is simply
  OBSERVED from the formula above. No ML is involved (the label is defined
  from those same four numbers, so a model would only re-learn the formula).
* 2 or 3 months (Jun-Jul, Jun-Aug) -> an early-season OUTLOOK: a logistic
  regression trained to predict the full-season class from the months so far.

One month (June only) is rejected: in testing it was no better than always
guessing "Low", so the app does not pretend it can forecast from it.

"Low / Medium / High" describe how wet the season is vs normal. They are NOT
validated against recorded flood events.
"""
import json
import math
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
_bundle = joblib.load(HERE / "aquashield_flood_model.joblib")

MONTHS = ["JUN", "JUL", "AUG", "SEP"]
CLASSES = _bundle["classes"]            # ["Low", "Medium", "High"]

# Long-term average Jun-Sep rainfall (mm) per subdivision - display context only.
try:
    _normals = json.loads((HERE / "subdivision_rainfall_avg.json").read_text(encoding="utf-8"))
except (OSError, ValueError):
    _normals = {}


def get_normal_rainfall(subdivision):
    """Average JUN/JUL/AUG/SEP rainfall (mm) for a subdivision, or None."""
    if not isinstance(subdivision, str):
        return None
    return _normals.get(subdivision.strip().upper())


def list_subdivisions():
    """The IMD subdivision names the model was trained on."""
    return list(_bundle["subdivisions"])


def model_report():
    """Held-out (2001-2015) evaluation numbers saved at training time."""
    return _bundle["test_report"]


def _band(z):
    return "Low" if z < 0 else ("Medium" if z < 1 else "High")


def predict_flood_risk(subdivision, jun, jul=None, aug=None, sep=None):
    """
    Args:
        subdivision: IMD region name (see list_subdivisions()).
        jun, jul, aug, sep: monthly rainfall in mm. Pass months in order, with
            no gaps: Jun+Jul, Jun+Jul+Aug, or all four.

    Returns dict:
        risk            'Low' | 'Medium' | 'High'
        probabilities   per-class probability (one-hot when basis == 'observed')
        basis           'observed' (season complete) or 'model_outlook'
        months_used     ['JUN', ...]
        season_complete bool
        z_score         season-total z-score (only when basis == 'observed')

    Raises ValueError for unknown region, bad numbers, gaps, or June-only input.
    """
    if not isinstance(subdivision, str):
        raise ValueError("'subdivision' must be a string")
    region = subdivision.strip().upper()
    if region not in _bundle["subdivisions"]:
        raise ValueError(f"Unknown subdivision '{region}'. "
                         f"Must be one of the {len(_bundle['subdivisions'])} known regions.")

    given = {"JUN": jun, "JUL": jul, "AUG": aug, "SEP": sep}
    known = [m for m in MONTHS if given[m] is not None]
    if known != MONTHS[:len(known)] or not known:
        raise ValueError("Months must start at June with no gaps (Jun+Jul, Jun+Jul+Aug, or all four).")
    for m in known:
        v = given[m]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0:
            raise ValueError(f"'{m.lower()}' must be a non-negative number of millimetres")
    n = len(known)
    if n == 1:
        raise ValueError("Provide at least June and July: a June-only outlook is no better than "
                         "guessing the most common class, so it is not offered.")

    mean, std = _bundle["stats"]["mean"][region], _bundle["stats"]["std"][region]

    if n == 4:  # season complete -> observe, don't predict
        z = (sum(given[m] for m in MONTHS) - mean["TOTAL"]) / std["TOTAL"]
        risk = _band(z)
        return {"risk": risk, "probabilities": {c: float(c == risk) for c in CLASSES},
                "basis": "observed", "months_used": known, "season_complete": True,
                "z_score": round(float(z), 2)}

    # 2 or 3 months -> early-season outlook from the stage model
    stage = _bundle["stages"][n]
    zs = [(given[m] - mean[m]) / std[m] for m in known]
    x = pd.DataFrame([zs + [float(np.mean(zs))]], columns=known + ["AVG"])  # per-month anomalies + their average
    model = stage["model"]
    probs = model.predict_proba(x)[0]
    p = {str(c): round(float(q), 3) for c, q in zip(model.classes_, probs)}
    return {"risk": str(model.predict(x)[0]), "probabilities": p,
            "basis": "model_outlook", "months_used": known, "season_complete": False}


def explain_prediction(subdivision, jun, jul=None, aug=None, sep=None):
    """
    Break a result down into exact, checkable parts (used by the chat assistant).
    Same inputs and validation as predict_flood_risk(); raises ValueError the same way.

    Always returned: risk, basis, probabilities, months_used, season_complete,
        total_mm, normal_total_mm, pct_vs_normal, drivers.
    drivers: one entry per month given -> month, delta_mm (vs that month's normal),
        pct_vs_normal, normal_mm, push (outlook only, else None).

    basis == "observed" (all four months) also returns:
        z_score, std_total_mm, bands {medium_from_mm, high_from_mm}, and
        flip {delta_mm, total_mm, to_risk}: how much more/less season rain would change the class.

    basis == "model_outlook" (Jun-Jul, Jun-Aug) also returns the model's own arithmetic:
        runner_up, margin, baseline_margin, avg_push and per-month `push`, so that
        baseline_margin + avg_push + sum(push) == margin (the score gap over the runner-up).
    """
    res = predict_flood_risk(subdivision, jun, jul, aug, sep)      # validates the input
    region = subdivision.strip().upper()
    mean, std = _bundle["stats"]["mean"][region], _bundle["stats"]["std"][region]
    known = res["months_used"]
    vals = [v for v in (jun, jul, aug, sep) if v is not None]
    n = len(known)

    total = float(sum(vals))
    normal_total = float(mean["TOTAL"]) if n == 4 else float(sum(mean[m] for m in known))
    out = {
        "risk": res["risk"], "basis": res["basis"], "probabilities": res["probabilities"],
        "months_used": known, "season_complete": res["season_complete"],
        "total_mm": int(round(total)), "normal_total_mm": int(round(normal_total)),
        "pct_vs_normal": int(round((total / normal_total - 1) * 100)) if normal_total > 0 else None,
        "z_score": res.get("z_score"), "std_total_mm": None, "bands": None, "flip": None,
        "runner_up": None, "margin": None, "baseline_margin": None, "avg_push": None,
    }
    drivers = []
    for m, v in zip(known, vals):
        nm = float(mean[m])
        drivers.append({"month": m, "delta_mm": round(v - nm, 1), "normal_mm": round(nm, 1),
                        "pct_vs_normal": int(round((v / nm - 1) * 100)) if nm > 0 else None,
                        "push": None})
    out["drivers"] = drivers

    if n == 4:
        mu, sd = float(mean["TOTAL"]), float(std["TOTAL"])
        out["std_total_mm"] = int(round(sd))
        out["bands"] = {"medium_from_mm": int(round(mu)), "high_from_mm": int(round(mu + sd))}
        edges = {"Low": [(mu, "Medium")],
                 "Medium": [(mu, "Low"), (mu + sd, "High")],
                 "High": [(mu + sd, "Medium")]}[res["risk"]]
        edge, to_risk = min(edges, key=lambda e: abs(e[0] - total))
        gap = edge - total
        out["flip"] = {"delta_mm": int(math.copysign(max(1, round(abs(gap))), gap)),
                       "total_mm": int(round(edge)), "to_risk": to_risk}
        return out

    # early-season outlook: split the model's score gap over the runner-up into its parts
    model = _bundle["stages"][n]["model"]
    zs = [(v - mean[m]) / std[m] for m, v in zip(known, vals)]
    avg = float(np.mean(zs))
    X = pd.DataFrame([list(zs) + [avg]], columns=known + ["AVG"])
    scores = model.decision_function(X)[0]
    order = np.argsort(-scores)
    top, second = int(order[0]), int(order[1])
    w = model.coef_[top] - model.coef_[second]
    out["runner_up"] = str(model.classes_[second])
    out["margin"] = round(float(scores[top] - scores[second]), 2)
    out["baseline_margin"] = round(float(model.intercept_[top] - model.intercept_[second]), 2)
    out["avg_push"] = round(float(w[n] * avg), 2)
    for d, z, wi in zip(drivers, zs, w[:n]):
        d["push"] = round(float(wi * z), 2)
    return out


def season_band(subdivision, total_mm):
    """Where a whole-season (Jun-Sep) total would land for a region: risk, z_score, normal, bands. None if unknown."""
    if not isinstance(subdivision, str) or not isinstance(total_mm, (int, float)) or not math.isfinite(total_mm):
        return None
    region = subdivision.strip().upper()
    if region not in _bundle["subdivisions"]:
        return None
    mu = float(_bundle["stats"]["mean"][region]["TOTAL"])
    sd = float(_bundle["stats"]["std"][region]["TOTAL"])
    z = (total_mm - mu) / sd
    return {"risk": _band(z), "z_score": round(z, 2), "normal_total_mm": int(round(mu)),
            "pct_vs_normal": int(round((total_mm / mu - 1) * 100)) if mu > 0 else None,
            "bands": {"medium_from_mm": int(round(mu)), "high_from_mm": int(round(mu + sd))}}


if __name__ == "__main__":
    print("Kerala, heavy full season:", predict_flood_risk("KERALA", 650, 900, 850, 500))
    print("Kerala, heavy Jun-Jul only:", predict_flood_risk("KERALA", 650, 900))
    print("Kerala, calm Jun-Aug:", predict_flood_risk("KERALA", 400, 550, 500))
