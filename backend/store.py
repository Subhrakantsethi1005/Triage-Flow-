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
from .engine import budget
from .engine import catalogue
from .engine import pandemic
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

    # --- pandemic / no-gathering mode ---------------------------------
    pandemic_checkin: bool = False   # checked in remotely, not yet arrived
    called_in_at: str | None = None  # when we told them to come in
    callin_attempts: int = 0         # how many times we have called them in
    callin_abandoned: bool = False   # exhausted retries - staff must intervene
    teleconsult: bool = False        # can be fully resolved without a visit
    isolation_required: bool = False
    isolation_reasons: list[str] = field(default_factory=list)

    # --- clinical record (written by the doctor, travels with the patient) ---
    prescription: list[dict] = field(default_factory=list)
    advice: str = ""
    diagnosis: str = ""
    seen_by: str = ""
    journey: list[dict] = field(default_factory=list)

    def payload(self) -> dict:
        return asdict(self)


@dataclass
class Card:
    """A physical NFC smart ring or tag the hospital owns.

    TEST_RING is the important one. It is NOT issued at registration and it does
    not belong to the patient. The doctor hands an NFC smart ring over only when tests are
    ordered; the patient wears/carries it to the lab or X-ray desk; the last station
    takes it back and it returns to the pool for the next patient.

    That makes smart rings a fixed asset - roughly 40 in circulation for a whole
    hospital, forever - instead of a consumable bought 110,000 times a year.
    """
    uid: str
    name: str
    age: int
    sex: str
    kind: str = "OPD_RING"          # OPD_RING | WRISTBAND | TEST_RING
    is_pregnant: bool = False
    has_disability: bool = False
    distance_km: float = 5.0
    chronic: list[str] = field(default_factory=list)
    last_visit: str | None = None
    visit_count: int = 0
    abha_id: str | None = None

    # --- pool state, used by TEST_CARD only ---
    pool_status: str = "owned"      # owned | free | issued
    assigned_visit_id: int | None = None
    issued_at: str | None = None
    times_reused: int = 0


@dataclass
class Order:
    """A test the doctor ordered.

    It travels with the patient ID, so the station they walk to already has the
    request and their details - no re-registration, no second queue.
    """
    id: int
    visit_id: int
    station: str
    test_code: str
    test_label: str
    minutes: float
    price_inr: int
    fasting: bool = False
    status: str = "ordered"        # ordered | in_progress | done
    ordered_at: str = ""
    started_at: str | None = None
    completed_at: str | None = None
    ordered_by: str = "Dr. On Duty"
    note: str = ""
    result: str = ""


class Store:
    def __init__(self) -> None:
        self.visits: dict[int, Visit] = {}
        self.cards: dict[str, Card] = {}
        self.tap_log: list[dict] = []
        self.ledger = budget.Ledger()
        self.orders: dict[int, Order] = {}
        self._order_ids = itertools.count(1)
        self.doctors: int = 2
        self.nfc_enabled: bool = True
        self.tier: int = 2          # silicon budget tier (0 = zero new chips)
        self.sms_log: list[dict] = []
        self._ids = itertools.count(1)
        self._tokens = itertools.count(1)
        # Monotonic version. Every state change bumps it, so any screen can tell
        # whether what it shows is the current truth or something older.
        self.version: int = 0
        # -- pandemic / no-gathering mode --
        self.pandemic_mode: bool = False
        self.max_occupancy: int = pandemic.DEFAULT_MAX_OCCUPANCY
        self.call_in_window: float = pandemic.DEFAULT_CALL_IN_WINDOW_MIN

    # -- lifecycle -----------------------------------------------------
    def reset(self) -> None:
        self.visits.clear()
        self.tap_log.clear()
        self.orders.clear()
        self._order_ids = itertools.count(1)
        self._ids = itertools.count(1)
        self._tokens = itertools.count(1)
        # Monotonic version. Every state change bumps it, so any screen can tell
        # whether what it shows is the current truth or something older.
        self.version: int = 0
        # -- pandemic / no-gathering mode --
        self.pandemic_mode: bool = False
        self.max_occupancy: int = pandemic.DEFAULT_MAX_OCCUPANCY
        self.call_in_window: float = pandemic.DEFAULT_CALL_IN_WINDOW_MIN

    def touch(self) -> int:
        """Record that the world changed."""
        self.version += 1
        return self.version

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

    def resolve_identity(self, code: str) -> Visit | None:
        """Turn ANY identifier into a patient.

        A station does not care how the patient proved who they are. A physical
        test card, a token printed on paper, or a QR generated by the app all
        arrive here as the same string, and all resolve to the same visit.
        This is why removing every semiconductor changes nothing downstream.
        """
        code = (code or "").strip().upper()
        if not code:
            return None
        visit = self.active_visit_for_card(code)
        if visit:
            return visit
        for v in self.visits.values():
            if v.token.upper() == code and v.status in ("waiting", "in_consult"):
                return v
        return None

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

        # In pandemic mode, checking in does not mean arriving - it means
        # joining the virtual queue from home. Presence starts False and is
        # only ever set True by a real tap at the entrance, exactly the same
        # mechanism already used for "stepped out for tea".
        arriving_now = bool(data.get("arriving_now", False))
        remote = self.pandemic_mode and not arriving_now
        screen = pandemic.infection_screen(data)
        tele = pandemic.teleconsult_eligible(complaint.code, result["urgency"])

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
            present=not remote,
            pandemic_checkin=remote,
            teleconsult=tele,
            isolation_required=screen.isolation_required,
            isolation_reasons=screen.reasons,
        )
        self.visits[vid] = visit
        self.touch()

        if visit.card_uid and not remote:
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
        self.touch()
        del self.tap_log[200:]

        if visit:
            visit.last_zone = zone
            visit.last_seen_at = stamp
            visit.taps.append({"zone": zone, "at": stamp, "note": note})
            # Presence tracking: leaving the building marks you absent, any
            # in-hospital reader marks you present again.
            was_present = visit.present
            visit.present = zone != "EXIT"
            if was_present and not visit.present and visit.status == "waiting":
                # They left while still queued. This is the one moment a paid
                # message is genuinely worth it - no screen can reach them now.
                self.notify(visit.id, "critical_recall" if visit.urgency >= 4 else "parked")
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

    # -- observed inflow -----------------------------------------------
    def inflow_stats(self, window_minutes: float = 90.0) -> dict:
        """How fast urgent patients are actually walking in, measured from our
        own check-ins rather than assumed. Feeds the upper end of the wait
        estimate: the queue you can see is only half of what stands between a
        routine patient and the doctor."""
        now = now_utc()
        recent, urgent = [], []
        for v in self.visits.values():
            try:
                age = (now - datetime.fromisoformat(v.checked_in_at)).total_seconds() / 60
            except Exception:
                continue
            if 0 <= age <= window_minutes:
                recent.append(v)
                if v.urgency >= 4:
                    urgent.append(v)
        hours = window_minutes / 60.0
        return {
            "urgent_per_hour": round(len(urgent) / hours, 2),
            "mean_urgent_service": round(
                sum(v.service_minutes for v in urgent) / len(urgent), 1) if urgent else 0.0,
            "observed_window_min": window_minutes,
            "sample": len(recent),
        }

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

    def building_occupancy(self) -> int:
        """People physically inside right now - waiting hall + consult rooms.

        Derived entirely from presence taps already being recorded for every
        other reason, so the occupancy cap needs no new instrumentation.
        """
        return sum(1 for v in self.visits.values()
                   if v.present and v.status in ("waiting", "in_consult"))

    def process_callins(self, rows: list[dict], ts: datetime | None = None) -> list[dict]:
        """Tell waiting-at-home patients to come in, but only as many as there
        is room for, and only once their turn has actually drawn close.

        Isolation and teleconsult patients are deliberately excluded - they
        never join the physical call-in queue at all.
        """
        if not self.pandemic_mode:
            return []
        ts = ts or now_utc()

        # A called-in patient who never arrives would hold their reserved slot
        # forever and quietly starve the cap. Anyone who has had a generous
        # multiple of the call-in window to travel and still is not here gets
        # released and, if they still have attempts left, immediately
        # re-offered the slot (their SMS may simply have failed). After
        # MAX_CALLIN_ATTEMPTS they are marked abandoned instead: excluded from
        # BOTH re-selection and the reserved-occupancy count, so their slot
        # actually passes to the next patient rather than staying phantom-held
        # forever. Staff see them in the isolation/teleconsult-style lists and
        # must intervene manually.
        MAX_CALLIN_ATTEMPTS = 2
        timeout = max(30.0, self.call_in_window * 3)
        for v in self.visits.values():
            if (v.status == "waiting" and v.called_in_at and not v.present
                    and not v.callin_abandoned):
                called_at = datetime.fromisoformat(v.called_in_at)
                if (ts - called_at).total_seconds() / 60.0 > timeout:
                    if v.callin_attempts >= MAX_CALLIN_ATTEMPTS:
                        v.callin_abandoned = True
                    else:
                        v.called_in_at = None
                    self.touch()

        # A called-in patient is not YET present, but their slot is spoken for
        # the moment they are told to travel - otherwise this is called once
        # per check-in and every call sees occupancy=0, blowing straight past
        # the cap before anyone has physically arrived to fill it. Abandoned
        # patients do NOT reserve a slot - that is the whole point of giving
        # up on them.
        travelling = sum(1 for v in self.visits.values()
                         if v.status == "waiting" and v.called_in_at
                         and not v.present and not v.callin_abandoned)
        available = max(0, self.max_occupancy - self.building_occupancy() - travelling)
        called = []
        for row in rows:
            if available <= 0:
                break
            visit = self.visits.get(row["id"])
            if not visit or not visit.pandemic_checkin or visit.present:
                continue
            if visit.isolation_required or visit.teleconsult or visit.callin_abandoned:
                continue
            if visit.called_in_at:
                continue
            if row["wait_minutes"] > self.call_in_window:
                continue
            event = "critical_recall" if visit.urgency >= 4 else "call_in_now"
            self.notify(visit.id, event)
            visit.called_in_at = now_utc().isoformat()
            visit.callin_attempts += 1
            self.touch()
            called.append({"id": visit.id, "name": visit.name, "token": visit.token})
            available -= 1
        return called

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
        etas = eta_engine.compute_etas(rows, self.doctors, ts, self.inflow_stats())
        for row in rows:
            row.update(etas[row["id"]])
        return rows

    def snapshot(self) -> dict:
        rows = self.queue()
        called_in = self.process_callins(rows)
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
            "stations": self.station_summary(),
            "card_pool": self.pool_stats(),
            "inflow": self.inflow_stats(),
            "budget": budget.projection(self.ledger),
            "messages": self.ledger.history[:10],
            "orders_open": len([o for o in self.orders.values() if o.status != "done"]),
            "silicon": silicon.budget(self.tier),
            "active_zones": self.active_zones(),
            "sms_log": self.sms_log[:8],
            "pandemic": {
                "mode": self.pandemic_mode,
                "max_occupancy": self.max_occupancy,
                "occupancy": self.building_occupancy(),
                "call_in_window": self.call_in_window,
                "called_in_this_tick": called_in,
                "waiting_at_home": sum(1 for v in self.visits.values()
                                       if v.status == "waiting" and v.pandemic_checkin
                                       and not v.present and not v.called_in_at),
                "called_and_travelling": sum(1 for v in self.visits.values()
                                             if v.status == "waiting" and v.called_in_at
                                             and not v.present),
                "isolation": [v.payload() for v in self.visits.values()
                             if v.isolation_required and v.status == "waiting"],
                "teleconsult": [v.payload() for v in self.visits.values()
                               if v.teleconsult and v.status == "waiting"],
                "abandoned": [v.payload() for v in self.visits.values()
                             if v.callin_abandoned and v.status == "waiting"],
            },
            "version": self.version,
            "server_time": now_utc().isoformat(),
        }

    # -- patient messaging, under a hard budget -------------------------
    def notify(self, visit_id: int, event_code: str) -> dict:
        """Tell a patient something - through the cheapest channel that reaches them.

        Every message in the system goes through here, so the monthly spend can
        never drift: there is exactly one place that is allowed to cost money.
        """
        visit = self.visits.get(visit_id)
        if not visit:
            return {}
        decision = budget.route(
            self.ledger, event_code,
            present=visit.present,
            urgency=visit.urgency,
            whatsapp_window=visit.checkin_mode == "sms",
        )
        budget.charge(self.ledger, decision, visit.name, event_code)
        return {
            "who": visit.name, "token": visit.token,
            "event": budget.EVENTS[event_code].label,
            "channel": decision.channel, "cost": decision.cost,
            "sent": decision.sent, "reason": decision.reason,
        }

    # -- reusable test-card pool ---------------------------------------
    def free_test_cards(self) -> list["Card"]:
        return [c for c in self.cards.values()
                if c.kind == "TEST_CARD" and c.pool_status == "free"]

    def issue_test_card(self, visit_id: int) -> "Card | None":
        """Doctor hands a card to a patient who needs tests."""
        visit = self.visits.get(visit_id)
        if not visit:
            return None

        # Already holding one for this visit? Reuse it.
        for card in self.cards.values():
            if card.kind == "TEST_CARD" and card.assigned_visit_id == visit_id:
                return card

        free = self.free_test_cards()
        if not free:
            return None
        card = free[0]
        card.pool_status = "issued"
        card.assigned_visit_id = visit_id
        card.issued_at = now_utc().isoformat()
        self.touch()
        card.name = visit.name
        card.age = visit.age
        card.sex = visit.sex

        # The card now IS this patient as far as every station is concerned.
        visit.card_uid = card.uid
        visit.journey.append({"event": "card_issued", "what": card.uid,
                              "station": "DOCTOR", "at": card.issued_at})
        self.record_tap(card.uid, "DOCTOR", note=f"Test card issued to {visit.name}")
        return card

    def return_test_card(self, uid: str) -> "Card | None":
        """Last station takes the card back. It goes straight to the next patient."""
        card = self.get_card(uid)
        if not card or card.kind != "TEST_CARD":
            return None
        visit = self.visits.get(card.assigned_visit_id) if card.assigned_visit_id else None
        if visit:
            visit.journey.append({"event": "card_returned", "what": card.uid,
                                  "station": card.name, "at": now_utc().isoformat()})
            visit.card_uid = None
        card.pool_status = "free"
        card.assigned_visit_id = None
        card.issued_at = None
        card.times_reused += 1
        self.touch()
        card.name = "(in pool)"
        card.age = 0
        return card

    def pending_orders_count(self, visit_id: int) -> int:
        return len([o for o in self.orders.values()
                    if o.visit_id == visit_id and o.status != "done"])

    def pool_stats(self) -> dict:
        cards = [c for c in self.cards.values() if c.kind == "TEST_CARD"]
        free = [c for c in cards if c.pool_status == "free"]
        return {
            "total": len(cards),
            "free": len(free),
            "issued": len(cards) - len(free),
            "total_reuses": sum(c.times_reused for c in cards),
        }

    # -- clinical orders -----------------------------------------------
    def add_order(self, visit_id: int, test_code: str, note: str = "",
                  ordered_by: str = "Dr. On Duty") -> "Order | None":
        visit = self.visits.get(visit_id)
        test = catalogue.get(test_code)
        if not visit or not test:
            return None
        oid = next(self._order_ids)
        order = Order(
            id=oid, visit_id=visit_id, station=test.station,
            test_code=test.code, test_label=test.label,
            minutes=test.minutes, price_inr=test.price_inr, fasting=test.fasting,
            ordered_at=now_utc().isoformat(), ordered_by=ordered_by, note=note,
        )
        self.orders[oid] = order
        self.touch()
        visit.journey.append({"event": "ordered", "what": test.label,
                              "station": test.station, "at": order.ordered_at})
        return order

    def orders_for_visit(self, visit_id: int) -> list[dict]:
        return [asdict(o) for o in self.orders.values() if o.visit_id == visit_id]

    def station_queue(self, station: str) -> list[dict]:
        """Pending orders at one station, ordered by the PATIENT triage priority.

        A critical patient does not queue normally for an X-ray either - the
        urgency decided at the front door follows them through the building.
        """
        ts = now_utc()
        rows = []
        for order in self.orders.values():
            if order.station != station or order.status == "done":
                continue
            visit = self.visits.get(order.visit_id)
            if not visit:
                continue
            row = asdict(order)
            row["patient"] = {
                "name": visit.name, "token": visit.token, "age": visit.age,
                "sex": visit.sex, "urgency": visit.urgency,
                "urgency_label": visit.urgency_label, "card_uid": visit.card_uid,
                "complaint_label": visit.complaint_label,
                "red_flags": visit.red_flags, "present": visit.present,
                "last_zone": visit.last_zone,
            }
            row["priority"] = self._score(visit, ts)
            rows.append(row)
        rows.sort(key=lambda r: (-r["priority"], r["ordered_at"]))
        for i, row in enumerate(rows, start=1):
            row["position"] = i
        return rows

    def order_by_card(self, uid: str, station: str) -> list[dict]:
        """What a station sees the instant a card is tapped or a QR is scanned."""
        visit = self.resolve_identity(uid)
        if not visit:
            return []
        return [asdict(o) for o in self.orders.values()
                if o.visit_id == visit.id and o.station == station and o.status != "done"]

    def start_order(self, order_id: int) -> "Order | None":
        order = self.orders.get(order_id)
        if not order:
            return None
        order.status = "in_progress"
        order.started_at = now_utc().isoformat()
        self.touch()
        return order

    def complete_order(self, order_id: int, result: str = "") -> "Order | None":
        order = self.orders.get(order_id)
        if not order:
            return None
        order.status = "done"
        order.result = result
        order.completed_at = now_utc().isoformat()
        self.touch()
        visit = self.visits.get(order.visit_id)
        if visit:
            visit.journey.append({"event": "completed", "what": order.test_label,
                                  "station": order.station, "at": order.completed_at})
            # Last test done - the card has done its job and goes back to the pool.
            self.notify(visit.id, "result_ready")
            if visit.card_uid and self.pending_orders_count(visit.id) == 0:
                card = self.get_card(visit.card_uid)
                if card and card.kind == "TEST_CARD":
                    order.result = (order.result + " | card returned to pool").strip(" |")
                    self.return_test_card(card.uid)
        return order

    def set_prescription(self, visit_id: int, meds: list[dict], advice: str = "",
                         diagnosis: str = "", seen_by: str = "") -> "Visit | None":
        visit = self.visits.get(visit_id)
        if not visit:
            return None
        visit.prescription = meds
        visit.advice = advice
        self.touch()
        visit.diagnosis = diagnosis or visit.diagnosis
        visit.seen_by = seen_by or visit.seen_by
        visit.journey.append({"event": "prescribed", "what": f"{len(meds)} medicine(s)",
                              "station": "DOCTOR", "at": now_utc().isoformat()})
        return visit

    def station_summary(self) -> dict:
        out = {}
        for code in catalogue.STATIONS:
            pending = [o for o in self.orders.values()
                       if o.station == code and o.status != "done"]
            out[code] = {
                "label": catalogue.STATIONS[code],
                "pending": len(pending),
                "minutes": round(sum(o.minutes for o in pending), 1),
            }
        return out

    # -- on-demand truth -----------------------------------------------
    def status_for(self, code: str) -> dict:
        """The honest answer to "where am I?", for ANY identifier.

        Card UID, queue token or app QR all work. Every answer carries the
        server version and the exact instant it was true, so a caller can always
        tell whether what they are holding is current or stale. A system that
        cannot say when it last knew something is not telling the truth.
        """
        now = now_utc()
        code_u = (code or "").strip().upper()
        visit = self.resolve_identity(code_u)
        base = {"version": self.version, "as_of": now.isoformat(), "found": visit is not None}

        if not visit:
            done = next((v for v in self.visits.values()
                         if v.card_uid == code_u or v.token.upper() == code_u), None)
            if done:
                base.update({"found": True, "state": done.status, "token": done.token,
                             "name": done.name, "message": f"Visit {done.status}."})
            else:
                base["message"] = "No active visit for that ID today."
            return base

        if visit.status == "in_consult":
            base.update({"state": "in_consult", "token": visit.token, "name": visit.name,
                         "message": "It is your turn - please go to the consultation room."})
            return base

        rows = self.queue(now)
        me = next((r for r in rows if r["id"] == visit.id), None)
        if me is None:
            base.update({"state": visit.status, "token": visit.token, "name": visit.name,
                         "message": "Not currently in the waiting queue."})
            return base

        open_orders = [o for o in self.orders_for_visit(visit.id) if o["status"] != "done"]
        base.update({
            "state": "waiting",
            "id": visit.id,
            "name": visit.name,
            "token": visit.token,
            "position": me["position"],
            "wait_minutes": me["wait_minutes"],
            "wait_max_minutes": me["wait_max_minutes"],
            "waited_minutes": me["waited_minutes"],
            "urgency": visit.urgency,
            "urgency_label": visit.urgency_label,
            "department": visit.department,
            "present": visit.present,
            "ahead": me["position"] - 1,
            "total_waiting": len(rows),
            # Why they are where they are - the state is explainable, not asserted.
            "why": me["breakdown"],
            "reasons": (visit.red_flags or []) + (visit.vulnerability_reasons or []),
            "open_orders": [{"test": o["test_label"], "station": o["station"]}
                            for o in open_orders],
            "message": (f"Token {visit.token}: position {me['position']}, "
                        f"about {me['wait_minutes']}-{me['wait_max_minutes']} minutes."),
        })
        return base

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
            self.touch()
            return visit
        return None

    def complete(self, visit_id: int) -> Visit | None:
        visit = self.visits.get(visit_id)
        if not visit:
            return None
        visit.status = "completed"
        visit.completed_at = now_utc().isoformat()
        self.touch()
        return visit

    def mark_no_show(self, visit_id: int) -> Visit | None:
        visit = self.visits.get(visit_id)
        if not visit:
            return None
        visit.status = "no_show"
        self.touch()
        return visit

    def boost(self, visit_id: int, points: float, note: str = "") -> Visit | None:
        visit = self.visits.get(visit_id)
        if not visit:
            return None
        visit.manual_boost += points
        self.touch()
        if note:
            visit.manual_note = note
        return visit

    def set_doctors(self, count: int) -> int:
        self.doctors = max(1, min(12, int(count)))
        self.touch()
        return self.doctors

    def save(self) -> None:
        SNAPSHOT.parent.mkdir(parents=True, exist_ok=True)
        SNAPSHOT.write_text(json.dumps({
            "visits": [v.payload() for v in self.visits.values()],
            "cards": [asdict(c) for c in self.cards.values()],
        }, indent=2))


store = Store()
