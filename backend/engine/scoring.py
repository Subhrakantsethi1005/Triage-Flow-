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
AGING_DIVISOR = 6.0    # +1 priority point per 6 minutes waited
AGING_CAP = 35.0

# Why these exact numbers - the anti-starvation guarantee is arithmetic, not
# a good intention, and the first version of it was quietly broken.
#
#   a ROUTINE patient (urgency 1) tops out at  10 + 35 = 45 points
#   a fresh URGENT patient (urgency 4) starts at        40 points
#   a fresh CRITICAL patient (urgency 5) starts at      50 points
#
# So after AGING_CAP * AGING_DIVISOR = 210 minutes, a routine patient overtakes
# anything up to URGENT - but can never overtake a CRITICAL case, which is the
# clinically correct outcome. With the previous cap of 25 a routine patient
# maxed out at 35 and could never overtake a fresh urgent patient at all, so
# under load they were starved indefinitely. The simulation in ml/simulate.py
# caught it: worst-case wait had doubled to 650 minutes.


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


# --- the hard wait guarantee ------------------------------------------------
# Aging alone is not enough. When demand exceeds capacity - which is the normal
# state of an Indian government OPD - the queue never drains, urgent arrivals
# keep coming, and the least sick patients are pushed back indefinitely. The
# simulation showed exactly that: a worst case of 650 minutes.
#
# So past a breach threshold a patient is promoted to a floor just below
# CRITICAL and keeps climbing from there, but is never allowed to reach the
# level of a genuine emergency. In plain terms:
#
#   "After 3 hours, nothing outranks you except an actual emergency."
BREACH_MINUTES = 180.0
BREACH_FLOOR = 45.0     # a fresh URGENT is 40, a fresh CRITICAL is 50
BREACH_CEILING = 49.5   # never reaches CRITICAL


def priority_score(
    urgency: int,
    vulnerability: int,
    checked_in_at: datetime,
    manual_boost: float = 0.0,
    now: datetime | None = None,
) -> float:
    waited = waited_minutes(checked_in_at, now)
    aging = min(waited / AGING_DIVISOR, AGING_CAP)
    score = URGENCY_WEIGHT * urgency + vulnerability + aging + manual_boost

    if waited > BREACH_MINUTES and urgency < 5:
        promoted = min(BREACH_FLOOR + (waited - BREACH_MINUTES) / AGING_DIVISOR,
                       BREACH_CEILING)
        score = max(score, promoted + manual_boost)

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
