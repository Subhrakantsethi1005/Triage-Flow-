"""Deterministic clinical rules.

These run BEFORE the ML model and can override it. A machine-learning model that
mis-scores a heart attack is a patient safety incident, so anything that looks
dangerous is escalated by a rule that a clinician can read, audit and edit.
"""

from dataclasses import dataclass, field

from .taxonomy import get as get_complaint


@dataclass
class RuleResult:
    urgency: int | None  # set only when a red flag fires
    reasons: list[str] = field(default_factory=list)
    vulnerability: int = 0
    vulnerability_reasons: list[str] = field(default_factory=list)


# Vital-sign thresholds that force an immediate escalation.
VITAL_RED_FLAGS = [
    ("spo2", lambda v: v is not None and v < 92, "SpO2 below 92%"),
    ("systolic_bp", lambda v: v is not None and v < 90, "Systolic BP below 90"),
    ("systolic_bp", lambda v: v is not None and v > 180, "Systolic BP above 180"),
    ("heart_rate", lambda v: v is not None and v > 130, "Heart rate above 130"),
    ("heart_rate", lambda v: v is not None and v < 45, "Heart rate below 45"),
    ("resp_rate", lambda v: v is not None and v > 28, "Respiratory rate above 28"),
    ("temperature_c", lambda v: v is not None and v >= 40.0, "Temperature 40C or above"),
    ("pain_score", lambda v: v is not None and v >= 9, "Pain score 9 or above"),
]


def evaluate(patient: dict) -> RuleResult:
    """Apply red-flag and vulnerability rules to a check-in payload."""
    result = RuleResult(urgency=None)

    # --- red flags -----------------------------------------------------
    complaint = get_complaint(patient.get("complaint_code", ""))
    if complaint.red_flag:
        result.urgency = 5
        result.reasons.append(f"{complaint.label} is a red-flag complaint")

    for field_name, test, message in VITAL_RED_FLAGS:
        if test(patient.get(field_name)):
            result.urgency = 5
            result.reasons.append(message)

    # An infant with any fever is escalated - they deteriorate fast.
    age = patient.get("age") or 0
    temp = patient.get("temperature_c")
    if age < 1 and temp is not None and temp >= 38.0:
        result.urgency = 5
        result.reasons.append("Infant under 1 year with fever")

    # --- vulnerability --------------------------------------------------
    # These do not make a patient clinically sicker, they make waiting harder
    # or riskier for them. They add to the priority score, not the urgency.
    def add(points: int, reason: str) -> None:
        result.vulnerability += points
        result.vulnerability_reasons.append(reason)

    if age >= 65:
        add(3, f"Senior citizen ({age} yrs)")
    elif age < 5:
        add(3, f"Young child ({age} yrs)")

    if patient.get("is_pregnant"):
        add(3, "Pregnant")
    if patient.get("has_disability"):
        add(2, "Disability - difficulty waiting")
    if (patient.get("distance_km") or 0) > 50:
        add(2, f"Travelled {int(patient['distance_km'])} km")
    if patient.get("is_fasting"):
        add(2, "Fasting for a test")
    if not patient.get("has_attendant", True) and (age >= 65 or age < 5):
        add(1, "Unaccompanied")

    return result
