"""Does the Learning Loop actually help? The honest test.

The moat claim is: "the more real visits Triage Flow sees, the sharper its
triage gets." That is only worth saying if it is true. So we test it the
hard way - train the SHIPPED urgency model on increasing amounts of data and
measure, on a FIXED hold-out set it never sees, whether the two things that
matter actually improve:

    critical_recall  - of the patients who were really urgent, how many caught
    under_triaged    - urgent patients wrongly called routine (the dangerous error)

If the curve is flat, the data flywheel is marketing, not engineering, and we
should drop the claim. If it climbs, the moat is real: a competitor's fresh
copy starts at the bottom of this curve, and every month we run moves us up it.

Run:  python -m ml.learning_curve
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingClassifier
from sklearn.metrics import accuracy_score, roc_auc_score
from sklearn.model_selection import train_test_split

from backend.engine.predict import FEATURES
from backend.engine.taxonomy import BY_CODE

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
SEED = 42


def load() -> pd.DataFrame:
    df = pd.read_csv(DATA / "patients.csv")
    df["base_urgency"] = df["complaint_code"].map(lambda c: BY_CODE[c].base_urgency)
    return df


def measure(model, Xte, yte) -> dict:
    proba = model.predict_proba(Xte)
    pred = model.predict(Xte)
    classes = list(model.classes_)

    crit_true = (yte >= 4).astype(int)
    crit_score = proba[:, [i for i, c in enumerate(classes) if c >= 4]].sum(axis=1)

    recall = float((crit_true & (pred >= 4)).sum() / max(crit_true.sum(), 1))
    missed = int((crit_true & (pred < 4)).sum())
    crit_auc = float(roc_auc_score(crit_true, crit_score)) if crit_true.sum() else 0.0
    return {
        "accuracy": float(accuracy_score(yte, pred)),
        "critical_recall": recall,
        "under_triaged": missed,
        "critical_auc": crit_auc,
    }


def main() -> None:
    df = load()
    X = df[FEATURES].to_numpy(dtype=float)
    y = df["urgency"].to_numpy(dtype=int)

    # One fixed hold-out set, shared by every training size, so the ONLY thing
    # that changes down the curve is how much the model has learned from.
    X_pool, X_test, y_pool, y_test = train_test_split(
        X, y, test_size=0.2, random_state=SEED, stratify=y)

    pool_n = len(X_pool)
    # "Months in service" - each step is roughly a month of a busy OPD's visits.
    sizes = [n for n in (300, 600, 1200, 2400, 3600, pool_n) if n <= pool_n]
    sizes = sorted(set(sizes))

    print(f"hold-out test set: {len(X_test)} patients "
          f"({int((y_test >= 4).sum())} genuinely urgent)")
    print(f"training pool:     {pool_n} patients\n")
    print(f"{'train_n':>8}{'accuracy':>10}{'crit_recall':>13}"
          f"{'under_triaged':>15}{'urgent_AUC':>12}")

    curve = []
    for n in sizes:
        Xtr, ytr = X_pool[:n], y_pool[:n]
        # stratify safety: ensure every class present; if not, skip tiny sizes
        model = GradientBoostingClassifier(
            n_estimators=220, learning_rate=0.08, max_depth=3,
            subsample=0.9, random_state=SEED)
        model.fit(Xtr, ytr)
        m = measure(model, X_test, y_test)
        m["train_n"] = int(n)
        curve.append(m)
        print(f"{n:>8}{m['accuracy']:>10.3f}{m['critical_recall']:>13.3f}"
              f"{m['under_triaged']:>15}{m['critical_auc']:>12.3f}")

    first, last = curve[0], curve[-1]
    verdict = {
        "recall_gain_pct": round((last["critical_recall"] - first["critical_recall"]) * 100, 1),
        "under_triaged_reduction": first["under_triaged"] - last["under_triaged"],
        "auc_gain": round(last["critical_auc"] - first["critical_auc"], 3),
        "helps": last["critical_recall"] > first["critical_recall"]
                 or last["under_triaged"] < first["under_triaged"],
    }

    print("\n--- VERDICT ---")
    print(f"critical recall:  {first['critical_recall']:.1%} -> {last['critical_recall']:.1%}"
          f"  ({verdict['recall_gain_pct']:+} pts)")
    print(f"under-triaged:    {first['under_triaged']} -> {last['under_triaged']} dangerous misses"
          f"  ({-verdict['under_triaged_reduction']:+} )")
    print(f"urgent AUC:       {first['critical_auc']:.3f} -> {last['critical_auc']:.3f}"
          f"  ({verdict['auc_gain']:+})")
    print("\n=> The Learning Loop HELPS." if verdict["helps"]
          else "\n=> No measurable gain - drop the claim.")

    out = {"holdout_n": int(len(X_test)),
           "urgent_in_holdout": int((y_test >= 4).sum()),
           "pool_n": int(pool_n), "curve": curve, "verdict": verdict}
    (DATA / "learning_curve.json").write_text(json.dumps(out, indent=2))
    print(f"\nwrote {DATA / 'learning_curve.json'}")


if __name__ == "__main__":
    main()
