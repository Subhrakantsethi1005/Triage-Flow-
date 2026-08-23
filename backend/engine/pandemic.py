"""No-gathering mode - a 90-day policy toggle, not a redesign.

The premise of a pandemic declaration is direct: for ninety days, people may not
gather. An OPD waiting hall is a gathering. On paper that looks like it
invalidates the whole product.

It does not, because the system never actually required the patient to be
physically present while waiting - it only required physical presence to be
KNOWN. Every patient screen, since the NFC challenge, already tolerates
'checked in but not present' as a normal state: that is what happens when
someone steps out for tea. Pandemic mode is that same state made universal and
made deliberate, plus two additions infection control specifically needs:

1. VIRTUAL QUEUE - check in from home. present() starts False instead of True.
   The existing priority formula, the existing -1000 "not here yet" scoring,
   the existing honest ETA range are all reused UNCHANGED. A patient waiting at
   home is architecturally identical to a patient who stepped out for tea - we
   just stop assuming they will tap back in on their own, and call them instead.

2. OCCUPANCY CAP - the building itself has a hard limit on how many people may
   be inside at once, enforced by only calling in as many patients as there is
   room for.

3. INFECTION SCREEN - a NEW axis, separate from clinical urgency. A patient can
   be mildly urgent but highly contagious, or the reverse. Flagged patients are
   routed to isolation/teleconsult rather than the general call-in queue.

4. TELECONSULT - visits that never needed a body in the room (refills, report
   review, routine follow-ups) are marked eligible so the doctor can close them
   without ever calling the patient in.
"""

from dataclasses import dataclass, field

from .taxonomy import get as get_complaint

DEFAULT_MAX_OCCUPANCY = 15      # people physically inside at once, hospital-set
DEFAULT_CALL_IN_WINDOW_MIN = 15.0  # call someone in once their wait drops to this

# Complaints that can be fully resolved without a physical exam. Deliberately
# conservative - anything needing hands, a stethoscope or a specimen stays out.
TELECONSULT_COMPLAINTS = {
    "medication_refill", "report_review", "bp_check", "diabetes_followup",
}
TELECONSULT_MAX_URGENCY = 2   # STANDARD or below only


@dataclass
class InfectionScreen:
    isolation_required: bool = False
    reasons: list[str] = field(default_factory=list)


# Symptom combination consistent with a respiratory infection risk. This is an
# INFECTION CONTROL rule, not a severity rule - it runs alongside, not instead
# of, the red-flag rules in rules.py. A patient can be both clinically routine
# and highly contagious, or both critical and contagious; the two axes are
# independent on purpose.
INFECTIOUS_COMPLAINTS = {"fever", "high_fever", "cough_cold", "breathlessness"}


def infection_screen(payload: dict) -> InfectionScreen:
    result = InfectionScreen()
    complaint = get_complaint(payload.get("complaint_code", ""))
    temp = payload.get("temperature_c")
    has_fever = temp is not None and temp >= 38.0
    has_resp_complaint = complaint.code in INFECTIOUS_COMPLAINTS

    if has_fever and has_resp_complaint:
        result.isolation_required = True
        result.reasons.append(f"Fever ({temp}C) with {complaint.label.lower()}")
    if payload.get("recent_travel"):
        result.isolation_required = True
        result.reasons.append("Recent travel to an affected area")
    if payload.get("contact_with_case"):
        result.isolation_required = True
        result.reasons.append("Contact with a confirmed case")
    return result


def teleconsult_eligible(complaint_code: str, urgency: int) -> bool:
    return complaint_code in TELECONSULT_COMPLAINTS and urgency <= TELECONSULT_MAX_URGENCY
