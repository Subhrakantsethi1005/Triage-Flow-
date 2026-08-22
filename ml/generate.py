"""Synthetic OPD data generator.

No public dataset has what we need. Triage severity exists in ED datasets, but
nobody publishes per-patient Indian OPD timing: how long a doctor actually spends
on a diabetes follow-up, or what the arrival curve looks like when a clinic opens
at 8am. So we generate it from documented parameters, all tunable below.

Two outputs:
  patients.csv  - one row per visit, with an urgency label (trains the model)
  arrivals.csv  - one simulated OPD day, for the FCFS-vs-AI comparison

Run:  python -m ml.generate
"""

import csv
import math
import random
from datetime import datetime, timedelta
from pathlib import Path

from backend.engine.taxonomy import COMPLAINTS, BY_CODE

DATA = Path(__file__).resolve().parent.parent / "data"
SEED = 42

# ---------------------------------------------------------------- parameters
# Age mix of a district-hospital OPD, roughly matching Indian OPD attendance.
AGE_BANDS = [
    ((0, 4), 0.11), ((5, 17), 0.12), ((18, 34), 0.24),
    ((35, 49), 0.21), ((50, 64), 0.19), ((65, 92), 0.13),
]

# Arrival curve: a huge spike when doors open (everyone comes at once, which is
# the behaviour we are trying to fix), then a smaller evening peak.
OPD_OPEN_HOUR = 8
OPD_CLOSE_HOUR = 16
ARRIVAL_PEAKS = [(8.5, 1.0), (11.0, 0.35), (15.0, 0.30)]
PEAK_WIDTH = 1.1

FOLLOWUP_RATE = 0.38
NO_SHOW_RATE = 0.12


def _age() -> int:
    bands, weights = zip(*AGE_BANDS)
    lo, hi = random.choices(bands, weights=weights)[0]
    return random.randint(lo, hi)


def _complaint(age: int):
    """Age-appropriate complaint mix."""
    pool = []
    for c in COMPLAINTS:
        w = 1.0
        if c.department == "Paediatrics":
            w = 6.0 if age < 12 else 0.02
        elif c.department == "OBG":
            w = 0.001 if age < 15 or age > 49 else 3.0
        elif c.code in ("diabetes_followup", "bp_check", "joint_pain"):
            w = 4.0 if age >= 45 else 0.3
        elif c.code in ("chest_pain", "breathlessness"):
            w = 2.5 if age >= 50 else 0.4
        elif c.code in ("fever", "cough_cold"):
            w = 3.0
        # red flags stay genuinely rare
        if c.red_flag:
            w *= 0.10
        pool.append(w)
    return random.choices(COMPLAINTS, weights=pool)[0]


def _vitals(complaint, age: int) -> dict:
    """Vitals correlated with the complaint, with realistic noise."""
    temp, hr, rr, spo2, sbp = 36.9, 78, 16, 98, 122

    if complaint.code in ("fever", "high_fever"):
        temp = random.gauss(38.9 if complaint.code == "high_fever" else 38.1, 0.5)
        hr += random.gauss(14, 6)
    if complaint.code in ("breathlessness", "chest_pain"):
        spo2 = random.gauss(93, 3.5)
        rr = random.gauss(24, 4)
        hr += random.gauss(20, 9)
    if complaint.code == "severe_bleeding":
        sbp = random.gauss(96, 12)
        hr += random.gauss(28, 10)
    if complaint.code in ("vomiting_diarrhoea",):
        hr += random.gauss(10, 6)
        sbp -= random.gauss(8, 6)
    if age >= 60:
        sbp += random.gauss(14, 12)
    if complaint.code == "bp_check":
        sbp = random.gauss(148, 18)

    return {
        "temperature_c": round(max(35.0, min(41.5, random.gauss(temp, 0.35))), 1),
        "heart_rate": int(max(45, min(160, random.gauss(hr, 8)))),
        "resp_rate": int(max(10, min(38, random.gauss(rr, 3)))),
        "spo2": int(max(80, min(100, random.gauss(spo2, 1.6)))),
        "systolic_bp": int(max(78, min(200, random.gauss(sbp, 11)))),
    }


def _label_urgency(complaint, age, vitals, pain, duration) -> int:
    """The ground truth the model learns.

    Deliberately built from clinical logic PLUS noise, so the model has a real
    pattern to find rather than a formula to memorise. Without the noise, a
    model would score 100% and the exercise would be meaningless.
    """
    u = complaint.base_urgency
    if complaint.red_flag:
        u = 5
    if vitals["spo2"] < 92:
        u = max(u, 5)
    if vitals["systolic_bp"] < 90 or vitals["systolic_bp"] > 185:
        u = max(u, 4)
    if vitals["heart_rate"] > 130:
        u = max(u, 4)
    if vitals["temperature_c"] >= 39.5:
        u = max(u, 4)
    if age < 1 and vitals["temperature_c"] >= 38.0:
        u = max(u, 5)
    if pain >= 8:
        u += 1
    if duration > 21:
        u += 1
    if age >= 70:
        u += 1

    # Clinical judgement is not deterministic - two triage nurses disagree.
    if random.random() < 0.14:
        u += random.choice([-1, 1])
    return max(1, min(5, int(u)))


def _service_minutes(complaint, age, visit_type, urgency) -> float:
    base = random.gauss(complaint.service_mean, complaint.service_sd)
    if visit_type == "followup":
        base *= 0.72
    if age >= 65:
        base *= 1.18
    if urgency >= 4:
        base *= 1.25
    return round(max(2.0, min(50.0, base)), 1)


def make_patient(arrival: datetime | None = None) -> dict:
    age = _age()
    complaint = _complaint(age)
    vitals = _vitals(complaint, age)
    pain = max(0, min(10, int(random.gauss(6 if complaint.base_urgency >= 3 else 3, 2.4))))
    duration = max(0, int(abs(random.gauss(4, 9))))
    visit_type = "followup" if random.random() < FOLLOWUP_RATE else "new"
    urgency = _label_urgency(complaint, age, vitals, pain, duration)

    row = {
        "age": age,
        "sex": random.choice("MF"),
        "complaint_code": complaint.code,
        "department": complaint.department,
        "base_urgency": complaint.base_urgency,
        "pain_score": pain,
        "symptom_duration_days": duration,
        "visit_type": visit_type,
        "is_followup": 1 if visit_type == "followup" else 0,
        "is_pregnant": 1 if (complaint.department == "OBG" and random.random() < 0.6) else 0,
        "has_disability": 1 if random.random() < 0.07 else 0,
        "distance_km": round(abs(random.gauss(18, 26)), 1),
        "is_fasting": 1 if random.random() < 0.11 else 0,
        **vitals,
        "urgency": urgency,
        "service_minutes": _service_minutes(complaint, age, visit_type, urgency),
    }
    if arrival is not None:
        row["arrival"] = arrival.isoformat()
        row["no_show"] = 1 if random.random() < NO_SHOW_RATE else 0
    return row


def _arrival_times(n: int, day: datetime) -> list[datetime]:
    """Non-homogeneous Poisson-ish arrivals following the peak curve."""
    hours, weights = [], []
    h = OPD_OPEN_HOUR
    while h < OPD_CLOSE_HOUR:
        w = sum(amp * math.exp(-((h - c) ** 2) / (2 * PEAK_WIDTH ** 2))
                for c, amp in ARRIVAL_PEAKS)
        hours.append(h)
        weights.append(w)
        h += 0.25
    picks = random.choices(hours, weights=weights, k=n)
    out = []
    for hh in picks:
        t = day.replace(hour=int(hh), minute=0, second=0, microsecond=0)
        out.append(t + timedelta(minutes=random.uniform(0, 15) + (hh % 1) * 60))
    return sorted(out)


def main(n_train: int = 6000, n_day: int = 300) -> None:
    random.seed(SEED)
    DATA.mkdir(parents=True, exist_ok=True)

    # --- training set ---
    rows = [make_patient() for _ in range(n_train)]
    path = DATA / "patients.csv"
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    dist = {}
    for r in rows:
        dist[r["urgency"]] = dist.get(r["urgency"], 0) + 1
    print(f"{path.name}: {len(rows)} rows")
    print("  urgency mix:", {k: dist.get(k, 0) for k in sorted(dist)})

    # --- one simulated OPD day ---
    day = datetime(2026, 8, 22)
    times = _arrival_times(n_day, day)
    day_rows = [make_patient(t) for t in times]
    path = DATA / "arrivals.csv"
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(day_rows[0].keys()))
        w.writeheader()
        w.writerows(day_rows)

    urgent = sum(1 for r in day_rows if r["urgency"] >= 4)
    print(f"{path.name}: {len(day_rows)} arrivals, {urgent} urgent (>=4)")
    print(f"  first {times[0].strftime('%H:%M')}, last {times[-1].strftime('%H:%M')}")


if __name__ == "__main__":
    main()
