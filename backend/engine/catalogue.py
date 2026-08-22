"""Diagnostic stations, the test catalogue, and the drug formulary.

The point of this module: a hospital visit is not one queue, it is four or five.
OPD counter, doctor, lab, back to the doctor, pharmacy. Today each station
re-collects the same details on paper because none of them share a record, which
is why a "two hour" visit takes six.

Orders raised here travel with the patient's ID, so the next station already has
the request and the patient's details before they arrive.
"""

from dataclasses import dataclass

STATIONS = {
    "LAB": "Pathology lab",
    "XRAY": "X-ray",
    "ULTRASOUND": "Ultrasound",
    "ECG": "ECG room",
    "MRI": "MRI / CT",
    "PHARMACY": "Pharmacy",
}


@dataclass(frozen=True)
class Test:
    code: str
    label: str
    station: str
    minutes: float      # time at the station
    price_inr: int      # government hospital rate
    fasting: bool = False


TESTS: list[Test] = [
    Test("cbc", "Complete blood count", "LAB", 5, 100),
    Test("blood_sugar", "Blood sugar (fasting)", "LAB", 4, 60, fasting=True),
    Test("lipid", "Lipid profile", "LAB", 5, 300, fasting=True),
    Test("hba1c", "HbA1c", "LAB", 5, 350),
    Test("kft", "Kidney function test", "LAB", 5, 250),
    Test("lft", "Liver function test", "LAB", 5, 250),
    Test("urine", "Urine routine", "LAB", 4, 50),
    Test("dengue", "Dengue NS1", "LAB", 5, 300),
    Test("xray_chest", "X-ray chest (PA)", "XRAY", 8, 200),
    Test("xray_limb", "X-ray limb", "XRAY", 8, 200),
    Test("xray_spine", "X-ray spine", "XRAY", 10, 250),
    Test("usg_abdomen", "Ultrasound abdomen", "ULTRASOUND", 15, 500, fasting=True),
    Test("usg_pelvis", "Ultrasound pelvis / obstetric", "ULTRASOUND", 15, 500),
    Test("ecg", "ECG (12 lead)", "ECG", 6, 100),
    Test("echo", "Echocardiogram", "ECG", 20, 800),
    Test("ct_head", "CT head", "MRI", 25, 2000),
    Test("mri_brain", "MRI brain", "MRI", 35, 4000),
    Test("mri_spine", "MRI spine", "MRI", 35, 4000),
]

BY_CODE: dict[str, Test] = {t.code: t for t in TESTS}


def get(code: str) -> Test | None:
    return BY_CODE.get(code)


def for_station(station: str) -> list[Test]:
    return [t for t in TESTS if t.station == station]


# A short formulary so the doctor can prescribe by clicking rather than typing.
FORMULARY = [
    "Paracetamol 500mg", "Amoxicillin 500mg", "Azithromycin 500mg",
    "Metformin 500mg", "Amlodipine 5mg", "Telmisartan 40mg",
    "Atorvastatin 10mg", "Pantoprazole 40mg", "Cetirizine 10mg",
    "ORS sachet", "Iron + folic acid", "Salbutamol inhaler",
    "Diclofenac gel", "Calcium + vitamin D3", "Metronidazole 400mg",
]

DOSES = ["1-0-0", "0-0-1", "1-0-1", "1-1-1", "SOS", "Weekly"]
DURATIONS = ["3 days", "5 days", "7 days", "10 days", "15 days", "1 month", "Continue"]
