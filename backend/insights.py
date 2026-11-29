"""Learning Loop + Self-Audit — the moat, made visible.

Two ideas, read entirely from data the system ALREADY produces, so nothing in
the triage engine changes:

1. The Learning Loop. ml/learning_curve.py proves, on a held-out test set, that
   the urgency model gets measurably better the more real visits it sees. We
   surface that curve so a hospital can see "your copy improves on your patients,
   a competitor's copy starts at the bottom of this curve."

2. Self-Audit. Every triage decision records WHY it was made (decision_source).
   When the deterministic red-flag rules had to override the model, that is the
   safety net catching a case the model under-rated - and the system reports its
   own catch rate instead of hiding it. For completed visits we also compare the
   predicted consultation time to the real elapsed time from the timestamps.

Nothing here is invented for the demo: it is all already in the Visit records.
"""

import json
from datetime import datetime
from pathlib import Path

LEARNING_CURVE = Path(__file__).resolve().parent.parent / "data" / "learning_curve.json"


def _minutes_between(start: str | None, end: str | None) -> float | None:
    if not start or not end:
        return None
    try:
        a = datetime.fromisoformat(start)
        b = datetime.fromisoformat(end)
        return max(0.0, (b - a).total_seconds() / 60.0)
    except Exception:
        return None


def _learning_curve() -> dict | None:
    if not LEARNING_CURVE.exists():
        return None
    try:
        return json.loads(LEARNING_CURVE.read_text())
    except Exception:
        return None


def build(store) -> dict:
    visits = list(store.visits.values())
    total = len(visits)

    # --- Self-audit: the safety net catching the model -------------------
    overrides = [v for v in visits if v.decision_source == "rule-override"]
    model_calls = [v for v in visits if v.decision_source == "model"]
    heuristic_calls = [v for v in visits if v.decision_source == "heuristic"]
    escalations = [v for v in visits if v.manual_boost > 0]

    caught = [
        {
            "name": v.name,
            "token": v.token,
            "complaint": v.complaint_label,
            "urgency": v.urgency,
            "reasons": v.red_flags,
        }
        for v in overrides
    ][:8]

    # --- Service-time accuracy on completed visits (real elapsed time) ---
    errors = []
    for v in visits:
        if v.status != "completed":
            continue
        actual = _minutes_between(v.consult_started_at, v.completed_at)
        if actual is None or actual <= 0:
            continue
        errors.append(abs(actual - float(v.service_minutes)))
    service = {
        "samples": len(errors),
        "mae_minutes": round(sum(errors) / len(errors), 1) if errors else None,
        "within_5min_pct": round(100 * sum(e <= 5 for e in errors) / len(errors))
        if errors else None,
    }

    override_rate = round(100 * len(overrides) / total, 1) if total else 0.0

    return {
        "self_audit": {
            "total_triaged": total,
            "rule_overrides": len(overrides),
            "override_rate_pct": override_rate,
            "caught_cases": caught,
            "manual_escalations": len(escalations),
            "decision_mix": {
                "model": len(model_calls),
                "rule_override": len(overrides),
                "heuristic": len(heuristic_calls),
            },
            "service_time": service,
        },
        "learning_curve": _learning_curve(),
    }
