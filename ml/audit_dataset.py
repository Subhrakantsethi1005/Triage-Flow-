"""Data validation for the external Kaggle dataset - and why we rejected it.

We downloaded kaggle.com/datasets/hossamahmedaly/patient-priority-classification
intending to train a comorbidity-risk model on real chronic-disease markers, so
we could honestly say part of the engine was trained on external data.

A model trained on it scored 0.998 ROC AUC and 99% accuracy. That is not a
result, it is a warning: real clinical data never separates that cleanly. This
script is the investigation that followed, kept in the repo because rejecting a
dataset is a result worth showing.

FINDING
-------
The label is an artefact of how the file was assembled, not a clinical signal.

  orange/red rows :  bmi capped at 25.0,  age capped at 50
  green/yellow    :  bmi runs to 66.8,    age runs to 82

The severe classes and the mild classes come from DIFFERENT SOURCE DATASETS
with different variable ranges. A two-line rule reproduces the label:

    bmi <= 25 AND age <= 50   ->  97.2% agreement, 100% recall on "elevated"

So the model was not learning medicine. It was learning which source file each
row came from. Deployed, it would have told a hospital that a slim 45-year-old
is at elevated risk and an obese 60-year-old is not - the exact inverse of the
clinical truth.

DECISION
--------
Rejected. No comorbidity model ships. Vulnerability continues to come from
rules.py, where every point is a line a clinician can read and challenge.

What we say instead of a false claim:

  "We tested an external dataset for a comorbidity signal, found its labels
   were an artefact of how the file was assembled, and dropped it. Our urgency
   model is trained on synthetic data generated from documented clinical
   parameters, and every vulnerability point is a hand-written rule."

Run:  python -m ml.audit_dataset
"""

from pathlib import Path

import pandas as pd

DATA = Path(__file__).resolve().parent.parent / "data"
SEVERITY = {"red": 3, "orange": 2, "yellow": 1, "green": 0}


def main() -> None:
    path = DATA / "patient_priority.csv"
    if not path.exists():
        raise SystemExit("data/patient_priority.csv not present - nothing to audit")

    df = pd.read_csv(path, index_col=0)
    total = len(df)
    df = df.dropna(subset=["triage"])
    df["elevated"] = df["triage"].map(SEVERITY) >= 2

    print("DATASET AUDIT - patient_priority.csv")
    print("=" * 58)
    print(f"rows                : {total}")
    print(f"unlabelled dropped  : {total - len(df)}")
    print(f"class mix           : {df['triage'].value_counts().to_dict()}")
    print(f"majority class      : {df['triage'].value_counts(normalize=True).max():.1%}")
    print()

    print("RANGE CHECK - do the severe and mild classes even overlap?")
    for col in ("bmi", "age"):
        hi = df[df.elevated][col]
        lo = df[~df.elevated][col]
        print(f"  {col:<6} elevated {hi.min():.1f}-{hi.max():.1f}   "
              f"normal {lo.min():.1f}-{lo.max():.1f}")
    print()

    rule = (df.bmi <= 25) & (df.age <= 50)
    agree = (rule == df.elevated).mean()
    recall = (rule & df.elevated).sum() / df.elevated.sum()
    print("LEAKAGE TEST - can two hand-written lines reproduce the label?")
    print(f"  rule: bmi <= 25 AND age <= 50")
    print(f"  agreement with label : {agree:.2%}")
    print(f"  recall on 'elevated' : {recall:.2%}")
    print()

    if agree > 0.90:
        print("VERDICT: REJECTED")
        print("  The label is separable by variable RANGE, which means the classes")
        print("  come from different source files. Any model trained here learns")
        print("  provenance, not medicine. Deployed, it would invert clinical")
        print("  reality - flagging slim young patients as high risk and obese")
        print("  older patients as low risk.")
        print()
        print("  Vulnerability stays in rules.py, where every point is a line a")
        print("  clinician can read and challenge.")
    else:
        print("VERDICT: usable - re-examine")


if __name__ == "__main__":
    main()
