"""Honest evaluation of the shipped urgency model.

Accuracy alone is close to meaningless for triage. This reports the metrics that
can disagree with each other, and shows WHERE they disagree, because that is
where a model quietly fails.

Also runs an ablation: how much of the score comes from base_urgency, which is
just the complaint looked up in a table and handed to the model? If the answer
is "almost all of it", the model is a lookup table wearing a hat, and we should
say so rather than call it AI.

Run:  python -m ml.evaluate
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingClassifier
from sklearn.metrics import (accuracy_score, classification_report,
                             precision_recall_fscore_support, roc_auc_score)
from sklearn.model_selection import train_test_split

from backend.engine.predict import FEATURES
from backend.engine.taxonomy import BY_CODE, URGENCY_LABELS

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
SEED = 42


def load():
    df = pd.read_csv(DATA / "patients.csv")
    df["base_urgency"] = df["complaint_code"].map(lambda c: BY_CODE[c].base_urgency)
    return df


def fit(df, features, seed=SEED):
    X = df[features].to_numpy(dtype=float)
    y = df["urgency"].to_numpy(dtype=int)
    Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.25,
                                          random_state=seed, stratify=y)
    m = GradientBoostingClassifier(n_estimators=220, learning_rate=0.08,
                                   max_depth=3, subsample=0.9, random_state=seed)
    m.fit(Xtr, ytr)
    return m, Xte, yte


def report(model, Xte, yte, title):
    proba = model.predict_proba(Xte)
    pred = model.predict(Xte)
    classes = list(model.classes_)

    acc = accuracy_score(yte, pred)
    macro_auc = roc_auc_score(yte, proba, multi_class="ovr", average="macro")

    # The metric that decides whether this is safe: can it separate
    # "needs to be seen soon" from "can wait", as a single yes/no question?
    crit_true = (yte >= 4).astype(int)
    crit_score = proba[:, [i for i, c in enumerate(classes) if c >= 4]].sum(axis=1)
    crit_auc = roc_auc_score(crit_true, crit_score)

    print(f"\n{'=' * 66}\n{title}\n{'=' * 66}")
    print(f"accuracy                       {acc:.3f}")
    print(f"macro AUC (all 5 levels)       {macro_auc:.3f}")
    print(f"AUC for 'urgent vs not'        {crit_auc:.3f}   <- the one that matters")
    print()
    print(f"{'level':<12}{'AUC':>7}{'precision':>11}{'recall':>9}{'support':>9}")
    prec, rec, _, sup = precision_recall_fscore_support(
        yte, pred, labels=classes, zero_division=0)
    for i, c in enumerate(classes):
        onevrest = roc_auc_score((yte == c).astype(int), proba[:, i])
        print(f"{URGENCY_LABELS[c]:<12}{onevrest:>7.3f}{prec[i]:>11.3f}"
              f"{rec[i]:>9.3f}{sup[i]:>9}")
    return {"accuracy": float(acc), "macro_auc": float(macro_auc),
            "critical_auc": float(crit_auc)}


def contradictions(model, Xte, yte):
    """Show two metrics disagreeing on the same model, on purpose."""
    proba = model.predict_proba(Xte)
    classes = list(model.classes_)
    crit_true = (yte >= 4).astype(int)
    crit_score = proba[:, [i for i, c in enumerate(classes) if c >= 4]].sum(axis=1)

    print(f"\n{'=' * 66}\nWHERE THE METRICS DISAGREE\n{'=' * 66}")
    print("Same model, same test set. Only the decision threshold changes.\n")
    print(f"{'threshold':>10}{'accuracy':>10}{'precision':>11}{'recall':>9}"
          f"{'missed urgent':>15}")
    for t in (0.20, 0.35, 0.50, 0.65, 0.80):
        pred = (crit_score >= t).astype(int)
        acc = accuracy_score(crit_true, pred)
        p, r, _, _ = precision_recall_fscore_support(
            crit_true, pred, average="binary", zero_division=0)
        missed = int(((crit_true == 1) & (pred == 0)).sum())
        print(f"{t:>10.2f}{acc:>10.3f}{p:>11.3f}{r:>9.3f}{missed:>15}")

    print("\nNote the AUC never changed - it is threshold-free. Accuracy, precision")
    print("and recall all moved. A single accuracy number hides which trade you made.")

    # The classic trap.
    always_common = np.full_like(yte, 2)
    print(f"\nTRAP: a model that always predicts STANDARD scores "
          f"{accuracy_score(yte, always_common):.3f} accuracy")
    print("      and would miss every single urgent patient. Its AUC would be 0.500.")


def main():
    df = load()
    print(f"{len(df)} patients, {sum(df.urgency >= 4)} urgent")

    model, Xte, yte = fit(df, FEATURES)
    full = report(model, Xte, yte, "SHIPPED MODEL (all 10 features)")
    contradictions(model, Xte, yte)

    # Ablation: strip the feature that is just the complaint looked up.
    reduced = [f for f in FEATURES if f != "base_urgency"]
    m2, X2, y2 = fit(df, reduced)
    abl = report(m2, X2, y2, "ABLATION - base_urgency REMOVED (vitals and age only)")

    print(f"\n{'=' * 66}\nHOW MUCH IS THE MODEL ACTUALLY LEARNING?\n{'=' * 66}")
    print(f"  with the complaint:    accuracy {full['accuracy']:.3f}, "
          f"urgent AUC {full['critical_auc']:.3f}")
    print(f"  without it:            accuracy {abl['accuracy']:.3f}, "
          f"urgent AUC {abl['critical_auc']:.3f}")
    drop = full["critical_auc"] - abl["critical_auc"]
    print(f"  the complaint is worth {drop:+.3f} AUC")
    if abl["critical_auc"] > 0.75:
        print("  -> the model reads real signal from vitals and age, not just the")
        print("     complaint lookup. It is doing work.")
    else:
        print("  -> WITHOUT the complaint the model is near-useless: it is mostly a")
        print("     lookup table. We should say that plainly rather than call it AI.")

    (DATA / "evaluation_report.json").write_text(json.dumps(
        {"full": full, "ablation_no_complaint": abl}, indent=2))
    print("\nwrote data/evaluation_report.json")


if __name__ == "__main__":
    main()
