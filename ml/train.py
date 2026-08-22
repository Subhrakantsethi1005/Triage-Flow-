"""Train the two models the engine loads.

    urgency.joblib       symptoms + vitals  ->  urgency 1-5
    service_time.joblib  patient + visit    ->  minutes with the doctor

Feature order MUST match backend/engine/predict.py::FEATURES, because that is
what the running server feeds in at inference time. The check is asserted below
rather than trusted.

What matters here is NOT overall accuracy. A model that always predicts the
commonest class would score well and be useless. The metric that decides whether
this is safe to deploy is RECALL ON THE CRITICAL CLASS - of the patients who
really were urgent, how many did we catch?

Run:  python -m ml.train
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingClassifier, GradientBoostingRegressor
from sklearn.metrics import classification_report, confusion_matrix, mean_absolute_error
from sklearn.model_selection import train_test_split

from backend.engine.predict import FEATURES
from backend.engine.taxonomy import BY_CODE

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
MODELS = ROOT / "backend" / "models"
SEED = 42


def load() -> pd.DataFrame:
    path = DATA / "patients.csv"
    if not path.exists():
        raise SystemExit("data/patients.csv missing - run:  python -m ml.generate")
    df = pd.read_csv(path)
    df["base_urgency"] = df["complaint_code"].map(lambda c: BY_CODE[c].base_urgency)
    return df


def matrix(df: pd.DataFrame) -> np.ndarray:
    """Build X in exactly the order predict.py will feed at inference."""
    missing = [f for f in FEATURES if f not in df.columns]
    assert not missing, f"generator is missing feature columns: {missing}"
    return df[FEATURES].to_numpy(dtype=float)


def train_urgency(df: pd.DataFrame) -> dict:
    X, y = matrix(df), df["urgency"].to_numpy(dtype=int)
    Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.25,
                                          random_state=SEED, stratify=y)

    model = GradientBoostingClassifier(
        n_estimators=220, learning_rate=0.08, max_depth=3,
        subsample=0.9, random_state=SEED,
    )
    model.fit(Xtr, ytr)
    pred = model.predict(Xte)

    print("\n=== URGENCY MODEL ===")
    print(classification_report(yte, pred, digits=3, zero_division=0))
    print("confusion matrix (rows = true 1..5, cols = predicted)")
    print(confusion_matrix(yte, pred, labels=[1, 2, 3, 4, 5]))

    # The metric that actually matters.
    crit_true = yte >= 4
    crit_pred = pred >= 4
    recall = (crit_true & crit_pred).sum() / max(crit_true.sum(), 1)
    missed = int((crit_true & ~crit_pred).sum())
    over = int((~crit_true & crit_pred).sum())

    print(f"\nSAFETY - urgent cases (4-5): recall {recall:.1%}")
    print(f"  under-triaged (urgent called routine): {missed}  <- the dangerous error")
    print(f"  over-triaged  (routine called urgent): {over}  <- merely inefficient")
    print("  NOTE: every one of these is still backstopped by the red-flag rules")
    print("        in rules.py, which run BEFORE this model and can override it.")

    order = np.argsort(model.feature_importances_)[::-1]
    print("\ntop features:")
    for i in order[:6]:
        print(f"  {FEATURES[i]:<24} {model.feature_importances_[i]:.3f}")

    MODELS.mkdir(parents=True, exist_ok=True)
    import joblib
    joblib.dump(model, MODELS / "urgency.joblib")
    print(f"\nsaved {MODELS / 'urgency.joblib'}")

    return {
        "accuracy": float((pred == yte).mean()),
        "critical_recall": float(recall),
        "under_triaged": missed,
        "over_triaged": over,
        "n_train": int(len(ytr)),
        "n_test": int(len(yte)),
    }


def train_service_time(df: pd.DataFrame) -> dict:
    X, y = matrix(df), df["service_minutes"].to_numpy(dtype=float)
    Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.25, random_state=SEED)

    model = GradientBoostingRegressor(
        n_estimators=250, learning_rate=0.07, max_depth=3,
        subsample=0.9, random_state=SEED,
    )
    model.fit(Xtr, ytr)
    pred = model.predict(Xte)

    mae = mean_absolute_error(yte, pred)
    # The naive alternative every other queue system uses.
    naive = float(np.mean(ytr))
    naive_mae = mean_absolute_error(yte, np.full_like(yte, naive))

    print("\n=== SERVICE-TIME MODEL ===")
    print(f"  mean absolute error : {mae:.2f} min")
    print(f"  flat-average guess  : {naive_mae:.2f} min  (the 'everyone takes 15 min' approach)")
    print(f"  improvement         : {(1 - mae / naive_mae):.1%}")
    print("  this is what makes the ETA honest instead of position x 15")

    import joblib
    joblib.dump(model, MODELS / "service_time.joblib")
    print(f"\nsaved {MODELS / 'service_time.joblib'}")

    return {"mae_minutes": float(mae), "naive_mae_minutes": float(naive_mae),
            "improvement": float(1 - mae / naive_mae)}


def main() -> None:
    df = load()
    print(f"loaded {len(df)} patients from data/patients.csv")
    print(f"features ({len(FEATURES)}): {', '.join(FEATURES)}")

    report = {
        "urgency": train_urgency(df),
        "service_time": train_service_time(df),
        "rows": int(len(df)),
    }
    (DATA / "training_report.json").write_text(json.dumps(report, indent=2))
    print("\nwrote data/training_report.json")
    print("\nThe engine picks these up automatically - restart the server and")
    print("/api/meta will report 'trained model' instead of 'rule heuristic'.")


if __name__ == "__main__":
    main()
