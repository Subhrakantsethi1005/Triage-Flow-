"""In-memory queue store.

Deliberately in-memory with a JSON snapshot rather than a full ORM: a hackathon
demo gets restarted constantly and an instant, deterministic reset is worth more
than durability. Swapping this for SQLite/Postgres means reimplementing this one
module - nothing above it knows how storage works.
"""

import itertools
import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from .engine import eta as eta_engine
from .engine import silicon
from .engine.scoring import explain, priority_score, triage
from .engine.taxonomy import get as get_complaint

SNAPSHOT = Path(__file__).resolve().parent.parent / "data" / "snapshot.json"

# Physical tap points around the hospital. Each is an NFC/RFID reader.
ZONES = {
    "KIOSK": "Entrance kiosk",
    "TRIAGE": "Triage / vitals desk",
    "WAITING": "OPD waiting hall",
    "DOCTOR": "Consultation room door",
    "PHARMACY": "Pharmacy counter",
    "LAB": "Sample collection",
    "EXIT": "Hospital exit",
}

STATUSES = ("waiting", "in_consult", "completed", "no_show")

# Measured check-in duration per identity channel, in seconds.
# The whole point of the silicon-tier argument: removing chips costs
# seconds of convenience, not quality of care.
CHECKIN_SECONDS = {
    "manual": 95.0,   # typed on a touchscreen
    "nfc": 4.0,       # card tap
    "qr": 9.0,        # printed QR held to a camera
    "sms": 35.0,      # feature phone, no kiosk at all
}
MANUAL_CHECKIN_SECONDS = CHECKIN_SECONDS["manual"]
NFC_CHECKIN_SECONDS = CHECKIN_SECONDS["nfc"]


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class Visit:
    id: int
    token: str
    name: str
    age: int
    sex: str = "F"
    complaint_code: str = "fever"
    complaint_label: str = "Fever"
    department: str = "General Medicine"
    visit_type: str = "new"

    # vitals / clinical
    pain_score: int = 0
    temperature_c: float = 37.0
    heart_rate: int = 80
    resp_rate: int = 16
    spo2: int = 98
    systolic_bp: int = 120
    symptom_duration_days: int = 1

    # vulnerability inputs
    is_pregnant: bool = False
    has_disability: bool = False
    distance_km: float = 5.0
    is_fasting: bool = False
    has_attendant: bool = True

    # triage output
    urgency: int = 2
    urgency_label: str = "STANDARD"
    decision_source: str = "heuristic"
    red_flags: list[str] = field(default_factory=list)
    vulnerability: int = 0
    vulnerability_reasons: list[str] = field(default_factory=list)
    service_minutes: float = 8.0

    # queue state
    status: str = "waiting"
    checked_in_at: str = ""
    called_at: str | None = None
    consult_started_at: str | None = None
    completed_at: str | None = None
    manual_boost: float = 0.0
    manual_note: str = ""

    # --- NFC / RFID layer -------------------------------------------
    card_uid: str | None = None
    checkin_mode: str = "manual"          # manual | nfc
    checkin_seconds: float = MANUAL_CHECKIN_SECONDS
    present: bool = True                  # physically in the hospital?
    last_zone: str | None = None
    last_seen_at: str | None = None
    taps: list[dict] = field(default_factory=list)

    def payload(self) -> dict:
        return asdict(self)


@dataclass
class Card:
    """A reusable NFC OPD card / RFID wristband issued to a patient."""
    uid: str
    name: str
    age: int
    sex: str
    kind: str = "OPD_CARD"          # OPD_CARD | WRISTBAND
    is_pregnant: bool = False
    has_disability: bool = False
    distance_km: float = 5.0
    chronic: list[str] = field(default_factory=list)
    last_visit: str | None = None
    visit_count: int = 0
    abha_id: str | None = None


class Store:
    def __init__(self) -> None:
        self.visits: dict[int, Visit] = {}
        self.cards: dict[str, Card] = {}
        self.tap_log: list[dict] = []
        self.doctors: int = 2
        self.nfc_enabled: bool = True
        self.tier: int = 2          # silicon budget tier (0 = zero new chips)
        self.sms_log: list[dict] = []
        self._ids = itertools.count(1)
        self._tokens = itertools.count(1)

    # -- lifecycle -----------------------------------------------------
    def reset(self) -> None:
        self.visits.clear()
        self.tap_log.clear()
        self._ids = itertools.count(1)
        self._tokens = itertools.count(1)

    def active_zones(self) -> dict[str, str]:
        """Tap points that physically exist at the current silicon tier."""
        allowed = silicon.get(self.tier).zones
        return {z: ZONES[z] for z in allowed}

    # -- cards ---------------------------------------------------------
    def register_card(self, card: Card) -> Card:
        self.cards[card.uid] = card
        return card

    def get_card(self, uid: str) -> Card | None:
        return self.cards.get(uid.strip().upper())

    def active_visit_for_card(self, uid: str) -> Visit | None:
        for visit in self.visits.values():
            if visit.card_uid == uid and visit.status in ("waiting", "in_consult"):
                return visit
        return None

    # -- check-in ------------------------------------------------------
    def check_in(self, data: dict) -> Visit:
        complaint = get_complaint(data.get("complaint_code", "fever"))
        result = triage(data)

        vid = next(self._ids)
        token = f"A-{next(self._tokens):03d}"
        mode = data.get("checkin_mode", "manual")

        visit = Visit(
            id=vid,
            token=token,
            name=data.get("name") or f"Patient {vid}",
            age=int(data.get("age") or 30),
            sex=data.get("sex", "F"),
            complaint_code=complaint.code,
            complaint_label=complaint.label,
            department=result["department"],
            visit_type=data.get("visit_type", "new"),
            pain_score=int(data.get("pain_score") or 0),
            temperature_c=float(data.get("temperature_c") or 37.0),
            heart_rate=int(data.get("heart_rate") or 80),
            resp_rate=int(data.get("resp_rate") or 16),
            spo2=int(data.get("spo2") or 98),
            systolic_bp=int(data.get("systolic_bp") or 120),
            symptom_duration_days=int(data.get("symptom_duration_days") or 1),
            is_pregnant=bool(data.get("is_pregnant")),
            has_disability=bool(data.get("has_disability")),
            distance_km=float(data.get("distance_km") or 5.0),
            is_fasting=bool(data.get("is_fasting")),
            has_attendant=bool(data.get("has_attendant", True)),
            urgency=result["urgency"],
            urgency_label=result["urgency_label"],
            decision_source=result["decision_source"],
            red_flags=result["red_flags"],
            vulnerability=result["vulnerability"],
            vulnerability_reasons=result["vulnerability_reasons"],
            service_minutes=result["service_minutes"],
            checked_in_at=(data.get("checked_in_at") or now_utc().isoformat()),
            card_uid=data.get("card_uid"),
            checkin_mode=mode,
            checkin_seconds=CHECKIN_SECONDS.get(mode, MANUAL_CHECKIN_SECONDS),
            present=True,
        )
        self.visits[vid] = visit

        if visit.card_uid:
            card = self.get_card(visit.card_uid)
            if card:
                card.visit_count += 1
                card.last_visit = visit.checked_in_at
            self.record_tap(visit.card_uid, "KIOSK", note="Checked in")
        return visit

    # -- NFC taps ------------------------------------------------------
    def record_tap(self, uid: str, zone: str, note: str = "") -> dict:
        uid = uid.strip().upper()
        card = self.get_card(uid)
        visit = self.active_visit_for_card(uid)
        stamp = now_utc().isoformat()

        event = {
            "uid": uid,
            "zone": zone,
            "zone_label": ZONES.get(zone, zone),
            "at": stamp,
            "note": note,
            "card_name": card.name if card else None,
            "visit_id": visit.id if visit else None,
            "token": visit.token if visit else None,
        }
        self.tap_log.insert(0, event)
        del self.tap_log[200:]

        if visit:
            visit.last_zone = zone
            visit.last_seen_at = stamp
            visit.taps.append({"zone": zone, "at": stamp, "note": note})
            # Presence tracking: leaving the building marks you absent, any
            # in-hospital reader marks you present again.
            visit.present = zone != "EXIT"
            if zone == "DOCTOR" and visit.status == "waiting":
                # Patient physically arrived at the consultation door.
                visit.status = "in_consult"
                visit.consult_started_at = stamp
        return event

    def stale_patients(self, threshold_minutes: float = 12.0) -> list[Visit]:
        """Waiting patients whose card has not been seen recently."""
        out = []
        for visit in self.visits.values():
            if visit.status != "waiting" or not visit.card_uid:
                continue
            if not visit.last_seen_at:
                continue
            seen = datetime.fromisoformat(visit.last_seen_at)
            if (now_utc() - seen).total_seconds() / 60.0 > threshold_minutes:
                out.append(visit)
        return out

    # -- queue ---------------------------------------------------------
    def _score(self, visit: Visit, ts: datetime) -> float:
        base = priority_score(
            visit.urgency,
            visit.vulnerability,
            datetime.fromisoformat(visit.checked_in_at),
            visit.manual_boost,
            ts,
        )
        # NFC presence: a patient who is not physically here cannot be seen.
        # We do not delete them - we park them so the doctor is never idle.
        if self.nfc_enabled and not visit.present:
            base -= 1000
        return base

    def queue(self, ts: datetime | None = None) -> list[dict]:
        ts = ts or now_utc()
        waiting = [v for v in self.visits.values() if v.status == "waiting"]
        rows = []
        for visit in waiting:
            score = self._score(visit, ts)
            row = visit.payload()
            row["priority"] = score
            row["breakdown"] = explain(
                visit.urgency, visit.vulnerability,
                datetime.fromisoformat(visit.checked_in_at),
                visit.manual_boost, ts,
            )
            row["waited_minutes"] = int(
                (ts - datetime.fromisoformat(visit.checked_in_at)).total_seconds() / 60
            )
            rows.append(row)

        rows.sort(key=lambda r: (-r["priority"], r["checked_in_at"]))
        etas = eta_engine.compute_etas(rows, self.doctors, ts)
        for row in rows:
            row.update(etas[row["id"]])
        return rows

    def snapshot(self) -> dict:
        rows = self.queue()
        in_consult = [v.payload() for v in self.visits.values() if v.status == "in_consult"]
        completed = [v.payload() for v in self.visits.values() if v.status == "completed"]
        stats = eta_engine.queue_stats({r["id"]: r for r in rows})

        nfc_checkins = [v for v in self.visits.values() if v.checkin_mode == "nfc"]
        absent = [r for r in rows if not r["present"]]
        return {
            "queue": rows,
            "in_consult": in_consult,
            "completed_count": len(completed),
            "doctors": self.doctors,
            "nfc_enabled": self.nfc_enabled,
            "stats": stats,
            "taps": self.tap_log[:12],
            "nfc": {
                "cards_registered": len(self.cards),
                "nfc_checkins": len(nfc_checkins),
                "total_checkins": len(self.visits),
                "absent_parked": len(absent),
                "taps_logged": len(self.tap_log),
                "avg_checkin_seconds": round(
                    sum(v.checkin_seconds for v in self.visits.values()) / len(self.visits), 1
                ) if self.visits else 0.0,
            },
            "silicon": silicon.budget(self.tier),
            "active_zones": self.active_zones(),
            "sms_log": self.sms_log[:8],
            "server_time": now_utc().isoformat(),
        }

    # -- staff actions -------------------------------------------------
    def call_next(self) -> Visit | None:
        rows = self.queue()
        for row in rows:
            visit = self.visits[row["id"]]
            if self.nfc_enabled and not visit.present:
                continue
            visit.status = "in_consult"
            visit.called_at = now_utc().isoformat()
            visit.consult_started_at = visit.called_at
            return visit
        return None

    def complete(self, visit_id: int) -> Visit | None:
        visit = self.visits.get(visit_id)
        if not visit:
            return None
        visit.status = "completed"
        visit.completed_at = now_utc().isoformat()
        return visit

    def mark_no_show(self, visit_id: int) -> Visit | None:
        visit = self.visits.get(visit_id)
        if not visit:
            return None
        visit.status = "no_show"
        return visit

    def boost(self, visit_id: int, points: float, note: str = "") -> Visit | None:
        visit = self.visits.get(visit_id)
        if not visit:
            return None
        visit.manual_boost += points
        if note:
            visit.manual_note = note
        return visit

    def set_doctors(self, count: int) -> int:
        self.doctors = max(1, min(12, int(count)))
        return self.doctors

    def save(self) -> None:
        SNAPSHOT.parent.mkdir(parents=True, exist_ok=True)
        SNAPSHOT.write_text(json.dumps({
            "visits": [v.payload() for v in self.visits.values()],
            "cards": [asdict(c) for c in self.cards.values()],
        }, indent=2))


store = Store()
