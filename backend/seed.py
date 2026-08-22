"""Demo seed data.

A queue that already looks like a real 10am OPD, so the dashboard is never
empty when the projector goes on.
"""

from datetime import timedelta

from .store import Card, now_utc

# Reusable NFC OPD cards, as a hospital would issue them.
CARDS = [
    dict(uid="OPD-1001", name="Sunita Devi", age=71, sex="F", chronic=["Hypertension", "Diabetes"],
         distance_km=62, visit_count=7, abha_id="12-3456-7890-1001"),
    dict(uid="OPD-1002", name="Ramesh Kumar", age=68, sex="M", chronic=["COPD"],
         distance_km=18, visit_count=4, abha_id="12-3456-7890-1002"),
    dict(uid="OPD-1003", name="Priya Sharma", age=27, sex="F", is_pregnant=True,
         distance_km=9, visit_count=3, abha_id="12-3456-7890-1003"),
    dict(uid="OPD-1004", name="Arjun Nayak", age=3, sex="M", distance_km=25, visit_count=2,
         abha_id="12-3456-7890-1004"),
    dict(uid="OPD-1005", name="Mohan Patra", age=45, sex="M", has_disability=True,
         distance_km=71, visit_count=5, abha_id="12-3456-7890-1005"),
    dict(uid="OPD-1006", name="Kavita Rout", age=34, sex="F", distance_km=6, visit_count=1,
         abha_id="12-3456-7890-1006"),
    dict(uid="OPD-1007", name="Bikash Sahoo", age=52, sex="M", chronic=["Diabetes"],
         distance_km=14, visit_count=6, abha_id="12-3456-7890-1007"),
    dict(uid="OPD-1008", name="Lakshmi Behera", age=79, sex="F", chronic=["Arthritis"],
         distance_km=55, visit_count=9, abha_id="12-3456-7890-1008"),
]

# Patients already in the hall when the demo starts.
# minutes_ago = how long they have been waiting.
QUEUE = [
    dict(name="Rakesh Jena", age=34, sex="M", complaint_code="medication_refill",
         minutes_ago=95, visit_type="followup", distance_km=4),
    dict(name="Anita Das", age=29, sex="F", complaint_code="cough_cold",
         minutes_ago=78, distance_km=7),
    dict(name="Sanjay Mishra", age=41, sex="M", complaint_code="back_pain",
         minutes_ago=64, pain_score=6, distance_km=12),
    dict(name="Bikash Sahoo", age=52, sex="M", complaint_code="diabetes_followup",
         minutes_ago=52, visit_type="followup", card_uid="OPD-1007",
         checkin_mode="nfc", distance_km=14),
    dict(name="Mohan Patra", age=45, sex="M", complaint_code="report_review",
         minutes_ago=44, has_disability=True, distance_km=71, is_fasting=True,
         card_uid="OPD-1005", checkin_mode="nfc"),
    dict(name="Arjun Nayak", age=3, sex="M", complaint_code="fever",
         minutes_ago=31, temperature_c=38.6, distance_km=25,
         card_uid="OPD-1004", checkin_mode="nfc"),
    dict(name="Geeta Swain", age=38, sex="F", complaint_code="abdominal_pain",
         minutes_ago=22, pain_score=6, distance_km=11),
    dict(name="Prakash Rana", age=24, sex="M", complaint_code="skin_rash",
         minutes_ago=12, symptom_duration_days=20, distance_km=3),
]


# The hospital owns a small pool of blank, reusable test cards. Not one per
# patient - these circulate all day, every day, for years.
TEST_CARD_POOL = 12


def seed_cards(store) -> None:
    for row in CARDS:
        store.register_card(Card(**row))
    for i in range(1, TEST_CARD_POOL + 1):
        store.register_card(Card(
            uid=f"TC-{i:03d}", name="(in pool)", age=0, sex="-",
            kind="TEST_CARD", pool_status="free",
        ))


def seed_queue(store) -> None:
    base = now_utc()
    for row in QUEUE:
        data = dict(row)
        minutes = data.pop("minutes_ago")
        data["checked_in_at"] = (base - timedelta(minutes=minutes)).isoformat()
        visit = store.check_in(data)
        # Seeded NFC patients have been seen by a reader recently.
        if visit.card_uid:
            visit.last_zone = "WAITING"
            visit.last_seen_at = (base - timedelta(minutes=2)).isoformat()
