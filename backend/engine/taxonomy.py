"""Clinical taxonomy for the OPD triage system.

Everything the rest of the system knows about "what a patient can complain of"
lives here: the complaint list shown on the kiosk, which department handles it,
how urgent it is before we look at the patient, and how long a doctor typically
spends on it.

Urgency scale (note: inverse of the hospital ESI scale, which we flip on import)
    5  CRITICAL   see immediately
    4  URGENT     see within minutes
    3  PRIORITY   see soon
    2  STANDARD   normal queue
    1  ROUTINE    quick, low-risk
"""

from dataclasses import dataclass

URGENCY_LABELS = {
    5: "CRITICAL",
    4: "URGENT",
    3: "PRIORITY",
    2: "STANDARD",
    1: "ROUTINE",
}


@dataclass(frozen=True)
class Complaint:
    code: str
    label: str
    department: str
    base_urgency: int
    service_mean: float  # minutes with the doctor
    service_sd: float
    red_flag: bool = False  # bypasses the ML model entirely


COMPLAINTS: list[Complaint] = [
    # --- red flags: these can never be de-prioritised by the model ---
    Complaint("chest_pain", "Chest pain", "General Medicine", 5, 22, 6, True),
    Complaint("breathlessness", "Breathlessness", "General Medicine", 5, 20, 6, True),
    Complaint("unconscious", "Fainting / unconscious", "General Medicine", 5, 25, 7, True),
    Complaint("severe_bleeding", "Severe bleeding", "General Medicine", 5, 24, 7, True),
    Complaint("seizure", "Seizure / fits", "General Medicine", 5, 24, 7, True),
    # --- acute but not automatically critical ---
    Complaint("abdominal_pain", "Abdominal pain", "General Medicine", 3, 14, 5),
    Complaint("injury", "Injury / suspected fracture", "Orthopaedics", 4, 26, 8),
    Complaint("wound_burn", "Wound / burn", "General Medicine", 4, 22, 7),
    Complaint("vomiting_diarrhoea", "Vomiting / diarrhoea", "General Medicine", 3, 11, 4),
    Complaint("high_fever", "High fever", "General Medicine", 3, 10, 4),
    Complaint("dizziness", "Dizziness / weakness", "General Medicine", 3, 12, 4),
    Complaint("urinary", "Urinary complaint", "General Medicine", 3, 12, 4),
    Complaint("pregnancy_problem", "Pregnancy - pain or bleeding", "OBG", 5, 20, 6, True),
    # --- common OPD load ---
    Complaint("fever", "Fever", "General Medicine", 2, 8, 3),
    Complaint("cough_cold", "Cough / cold", "General Medicine", 2, 7, 3),
    Complaint("headache", "Headache", "General Medicine", 2, 9, 3),
    Complaint("body_ache", "Body ache", "General Medicine", 2, 7, 3),
    Complaint("back_pain", "Back pain", "Orthopaedics", 2, 11, 4),
    Complaint("joint_pain", "Joint pain", "Orthopaedics", 2, 11, 4),
    Complaint("skin_rash", "Skin rash", "Dermatology", 2, 8, 3),
    Complaint("eye_complaint", "Eye complaint", "Ophthalmology", 2, 9, 3),
    Complaint("ear_throat", "Ear / throat pain", "ENT", 2, 8, 3),
    Complaint("dental_pain", "Dental pain", "Dental", 2, 10, 4),
    # --- routine / scheduled ---
    Complaint("pregnancy_check", "Routine pregnancy check-up", "OBG", 2, 12, 4),
    Complaint("immunisation", "Child immunisation", "Paediatrics", 2, 6, 2),
    Complaint("bp_check", "BP check-up", "General Medicine", 1, 5, 2),
    Complaint("diabetes_followup", "Diabetes follow-up", "General Medicine", 1, 6, 2),
    Complaint("medication_refill", "Medication refill", "General Medicine", 1, 3, 1),
    Complaint("report_review", "Lab report review", "General Medicine", 1, 4, 2),
]

BY_CODE: dict[str, Complaint] = {c.code: c for c in COMPLAINTS}
DEPARTMENTS: list[str] = sorted({c.department for c in COMPLAINTS})


def get(code: str) -> Complaint:
    """Look up a complaint, falling back to a safe generic if unknown."""
    return BY_CODE.get(code, BY_CODE["fever"])
