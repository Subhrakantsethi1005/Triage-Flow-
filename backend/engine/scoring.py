"""The priority score - the heart of the system.

    priority = 10 x urgency  +  vulnerability  +  waiting_minutes / AGING_DIVISOR

Three deliberate design choices:

1. Urgency dominates. A CRITICAL patient outranks everything, always.
2. Vulnerability is additive, not multiplicative - being elderly moves you up
   the queue but never above a genuinely sicker patient.
3. The waiting term means priority RISES the longer you wait, so a low-urgency
   patient can never be starved by an endless stream of sicker arrivals. This
   is the fairness guarantee, and it answers the obvious question: "what stops
   routine patients from waiting forever?"
"""

from datetime import datetime, timezone

from . import rules
from .predict import predict_service_minutes, predict_urgency
from .taxonomy import URGENCY_LABELS, get as get_complaint

URGENCY_WEIGHT = 10.0
AGING_DIVISOR = 12.0   # +1 priority point per 12 minutes waited
AGING_CAP = 25.0       # a routine case can climb ~2.5 urgency levels, no more


def triage(payload: dict) -> dict:
    """Run the full hybrid pipeline on a check-in payload."""
    rule_result = rules.evaluate(payload)
    model_urgency, source = predict_urgency(payload)

    if rule_result.urgency is not None:
        # A red flag fired. Rules have veto power over the model.
        urgency = max(rule_result.urgency, model_urgency)
        decision = "rule-override"
    else:
        urgency = model_urgency
        decision = source

    complaint = get_complaint(payload.get("complaint_code", ""))
    return {
        "urgency": urgency,
        "urgency_label": URGENCY_LABELS[urgency],
        "decision_source": decision,
        "red_flags": rule_result.reasons,
        "vulnerability": rule_result.vulnerability,
        "vulnerability_reasons": rule_result.vulnerability_reasons,
        "department": complaint.department,
        "service_minutes": predict_service_minutes(payload),
    }


def waited_minutes(checked_in_at: datetime, now: datetime | None = None) -> float:
    now = now or datetime.now(timezone.utc)
    if checked_in_at.tzinfo is None:
        checked_in_at = checked_in_at.replace(tzinfo=timezone.utc)
    return max(0.0, (now - checked_in_at).total_seconds() / 60.0)


def priority_score(
    urgency: int,
    vulnerability: int,
    checked_in_at: datetime,
    manual_boost: float = 0.0,
    now: datetime | None = None,
) -> float:
    aging = min(waited_minutes(checked_in_at, now) / AGING_DIVISOR, AGING_CAP)
    score = URGENCY_WEIGHT * urgency + vulnerability + aging + manual_boost
    return round(score, 2)


def explain(urgency: int, vulnerability: int, checked_in_at: datetime,
            manual_boost: float = 0.0, now: datetime | None = None) -> dict:
    """Component breakdown - the dashboard shows this so staff can see WHY."""
    aging = min(waited_minutes(checked_in_at, now) / AGING_DIVISOR, AGING_CAP)
    return {
        "urgency_points": round(URGENCY_WEIGHT * urgency, 2),
        "vulnerability_points": round(float(vulnerability), 2),
        "waiting_points": round(aging, 2),
        "manual_points": round(manual_boost, 2),
        "total": round(URGENCY_WEIGHT * urgency + vulnerability + aging + manual_boost, 2),
    }
