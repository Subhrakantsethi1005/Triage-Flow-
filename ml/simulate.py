"""Replay one OPD day three times and measure the difference.

Same 300 patients. Same arrival times. Same doctors. Same consultation lengths.
The ONLY thing that changes is the rule used to decide who goes next:

  1. FCFS            what hospitals do today - sorted by who arrived first
  2. AI PRIORITY     urgency + vulnerability + anti-starvation aging
  3. AI + PRESENCE   the same, plus NFC presence data so the doctor is never
                     left waiting on a patient who is not in the building

Policy 3 is what isolates the contribution of the Round 1 NFC challenge.

The headline metric is deliberately NOT the average wait across everyone -
that can improve while sick people wait longer. It is the wait for patients
who are actually urgent.

Run:  python -m ml.simulate
"""

import json
import statistics
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from backend.engine import rules
from backend.engine.scoring import (AGING_CAP, AGING_DIVISOR, BREACH_CEILING,
                                    BREACH_FLOOR, BREACH_MINUTES, URGENCY_WEIGHT)

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

DOCTORS = 4
DAY_START_MIN = 8 * 60          # OPD opens 08:00
# A called patient who is not there costs the doctor real time: calling three
# times, checking the register, moving on. Presence data removes this entirely.
NO_SHOW_PENALTY_MIN = 3.0


@dataclass
class P:
    idx: int
    arrival: float          # minutes since midnight
    service: float
    urgency: int
    vulnerability: int
    no_show: bool
    seen_at: float | None = None

    @property
    def wait(self) -> float:
        return (self.seen_at - self.arrival) if self.seen_at is not None else float("nan")


def load() -> list[P]:
    path = DATA / "arrivals.csv"
    if not path.exists():
        raise SystemExit("data/arrivals.csv missing - run:  python -m ml.generate")
    df = pd.read_csv(path)
    out = []
    for i, r in df.iterrows():
        t = pd.to_datetime(r["arrival"])
        # Vulnerability comes from the REAL engine, not a copy of its logic,
        # so the simulation is testing the code that actually ships.
        vuln = rules.evaluate({
            "complaint_code": r["complaint_code"], "age": int(r["age"]),
            "is_pregnant": bool(r["is_pregnant"]), "has_disability": bool(r["has_disability"]),
            "distance_km": float(r["distance_km"]), "is_fasting": bool(r["is_fasting"]),
        }).vulnerability
        out.append(P(
            idx=int(i),
            arrival=t.hour * 60 + t.minute + t.second / 60,
            service=float(r["service_minutes"]),
            urgency=int(r["urgency"]),
            vulnerability=int(vuln),
            no_show=bool(r["no_show"]),
        ))
    return sorted(out, key=lambda p: p.arrival)


def priority(p: P, now: float) -> float:
    """Mirrors backend.engine.scoring.priority_score exactly."""
    waited = now - p.arrival
    aging = min(waited / AGING_DIVISOR, AGING_CAP)
    score = URGENCY_WEIGHT * p.urgency + p.vulnerability + aging
    if waited > BREACH_MINUTES and p.urgency < 5:
        score = max(score, min(BREACH_FLOOR + (waited - BREACH_MINUTES) / AGING_DIVISOR,
                               BREACH_CEILING))
    return score


def run(patients: list[P], policy: str, doctors: int = DOCTORS) -> dict:
    pool = [P(**{**p.__dict__, "seen_at": None}) for p in patients]
    free_at = [float(DAY_START_MIN)] * doctors
    pending = list(pool)
    wasted = 0.0

    while pending:
        d = min(range(doctors), key=lambda i: free_at[i])
        now = free_at[d]

        arrived = [p for p in pending if p.arrival <= now]
        if not arrived:
            # Nobody here yet - the doctor idles until the next arrival.
            nxt = min(p.arrival for p in pending)
            free_at[d] = nxt
            continue

        if policy == "fcfs":
            pick = min(arrived, key=lambda p: p.arrival)
        else:
            candidates = arrived
            if policy == "presence":
                # We KNOW who is physically here, so absent patients are parked
                # rather than called into an empty room.
                here = [p for p in arrived if not p.no_show]
                candidates = here or arrived
            pick = max(candidates, key=lambda p: (priority(p, now), -p.arrival))

        pending.remove(pick)
        pick.seen_at = now

        if pick.no_show and policy != "presence":
            # Called, nobody came. The slot is burned.
            free_at[d] = now + NO_SHOW_PENALTY_MIN
            wasted += NO_SHOW_PENALTY_MIN
        elif pick.no_show:
            free_at[d] = now      # parked, costs nothing
        else:
            free_at[d] = now + pick.service

    attended = [p for p in pool if not p.no_show]
    urgent = [p for p in attended if p.urgency >= 4]
    routine = [p for p in attended if p.urgency <= 2]
    waits = sorted(p.wait for p in attended)

    return {
        "policy": policy,
        "seen": len(attended),
        "mean_wait": statistics.mean(waits),
        "median_wait": statistics.median(waits),
        "p90_wait": waits[int(0.9 * len(waits))],
        "max_wait": max(waits),
        "urgent_mean_wait": statistics.mean([p.wait for p in urgent]),
        "urgent_max_wait": max(p.wait for p in urgent),
        "routine_mean_wait": statistics.mean([p.wait for p in routine]),
        "doctor_minutes_wasted": wasted,
        "closing_time": max(free_at),
    }


def pct(before: float, after: float) -> float:
    return (before - after) / before * 100 if before else 0.0


def load_sweep(patients: list[P]) -> list[dict]:
    """The same comparison across a range of demand levels.

    This matters because the honest answer changes with load. When a clinic is
    over capacity, no ordering rule can reduce total waiting - the work simply
    does not fit in the day, and every policy is choosing WHO waits, not
    whether anyone waits. Reporting only the overloaded case would understate
    the system; reporting only the comfortable case would overstate it.
    """
    rows = []
    capacity = DOCTORS * 480
    for n in (120, 160, 200, 240, 300):
        subset = patients[:n]
        demand = sum(p.service for p in subset if not p.no_show)
        a = run(subset, "fcfs")
        c = run(subset, "presence")
        rows.append({
            "patients": n,
            "load_pct": 100 * demand / capacity,
            "fcfs_mean": a["mean_wait"],
            "ours_mean": c["mean_wait"],
            "fcfs_urgent": a["urgent_mean_wait"],
            "ours_urgent": c["urgent_mean_wait"],
            "fcfs_max": a["max_wait"],
            "ours_max": c["max_wait"],
            "urgent_gain": pct(a["urgent_mean_wait"], c["urgent_mean_wait"]),
            "mean_gain": pct(a["mean_wait"], c["mean_wait"]),
        })
    return rows


def print_sweep(rows: list[dict]) -> None:
    print("\n" + "=" * 78)
    print("LOAD SWEEP - the honest picture across demand levels")
    print("=" * 78)
    print(f"{'patients':>9}{'load':>7}{'mean FCFS':>11}{'mean ours':>11}"
          f"{'urgent FCFS':>13}{'urgent ours':>13}{'urgent gain':>13}")
    for r in rows:
        print(f"{r['patients']:>9}{r['load_pct']:>6.0f}%{r['fcfs_mean']:>11.0f}"
              f"{r['ours_mean']:>11.0f}{r['fcfs_urgent']:>13.0f}"
              f"{r['ours_urgent']:>13.0f}{r['urgent_gain']:>12.0f}%")
    print()
    under = [r for r in rows if r["load_pct"] <= 100]
    if under:
        best = under[-1]
        print(f"At {best['load_pct']:.0f}% load ({best['patients']} patients): "
              f"mean wait {best['fcfs_mean']:.0f} -> {best['ours_mean']:.0f} min "
              f"({best['mean_gain']:+.0f}%), urgent {best['fcfs_urgent']:.0f} -> "
              f"{best['ours_urgent']:.0f} min ({best['urgent_gain']:.0f}% better)")
    print("Above 100% load the day's work does not fit in the day. No ordering rule")
    print("can fix that - every policy is then choosing WHO waits, not whether.")


def main() -> None:
    patients = load()
    urgent_n = sum(1 for p in patients if p.urgency >= 4)
    print(f"{len(patients)} arrivals, {urgent_n} urgent, {DOCTORS} doctors, "
          f"{sum(p.no_show for p in patients)} no-shows\n")

    a = run(patients, "fcfs")
    b = run(patients, "priority")
    c = run(patients, "presence")

    hdr = f"{'':<26}{'FCFS':>10}{'AI':>10}{'AI+NFC':>10}"
    print(hdr)
    print("-" * len(hdr))
    rows = [
        ("mean wait (all)", "mean_wait", "min"),
        ("median wait", "median_wait", "min"),
        ("90th percentile wait", "p90_wait", "min"),
        ("longest wait", "max_wait", "min"),
        ("URGENT mean wait", "urgent_mean_wait", "min"),
        ("URGENT longest wait", "urgent_max_wait", "min"),
        ("routine mean wait", "routine_mean_wait", "min"),
        ("doctor min. wasted", "doctor_minutes_wasted", "min"),
    ]
    for label, key, _ in rows:
        print(f"{label:<26}{a[key]:>10.1f}{b[key]:>10.1f}{c[key]:>10.1f}")

    print()
    print("=" * 62)
    print("HEADLINE - against first-come-first-served:")
    print(f"  urgent patients wait      {pct(a['urgent_mean_wait'], c['urgent_mean_wait']):5.1f}% less")
    print(f"  worst urgent case         {pct(a['urgent_max_wait'], c['urgent_max_wait']):5.1f}% less")
    print(f"  everyone, on average      {pct(a['mean_wait'], c['mean_wait']):5.1f}% less")
    print(f"  doctor time recovered     {a['doctor_minutes_wasted'] - c['doctor_minutes_wasted']:5.0f} min/day")
    print()
    print("FAIRNESS CHECK - did we achieve this by punishing routine patients?")
    delta = c["routine_mean_wait"] - a["routine_mean_wait"]
    verdict = "NO - they wait less too" if delta <= 0 else f"they wait {delta:.1f} min more"
    print(f"  routine mean wait: {a['routine_mean_wait']:.1f} -> {c['routine_mean_wait']:.1f} min   {verdict}")
    print(f"  longest wait anyone endures: {a['max_wait']:.0f} -> {c['max_wait']:.0f} min")
    print("=" * 62)

    sweep = load_sweep(patients)
    print_sweep(sweep)

    out = {"fcfs": a, "priority": b, "presence": c, "load_sweep": sweep,
           "doctors": DOCTORS, "patients": len(patients),
           "headline": {
               "urgent_wait_reduction_pct": pct(a["urgent_mean_wait"], c["urgent_mean_wait"]),
               "overall_wait_reduction_pct": pct(a["mean_wait"], c["mean_wait"]),
               "doctor_minutes_recovered": a["doctor_minutes_wasted"] - c["doctor_minutes_wasted"],
           }}
    (DATA / "simulation_report.json").write_text(json.dumps(out, indent=2))
    print("\nwrote data/simulation_report.json")


if __name__ == "__main__":
    main()
