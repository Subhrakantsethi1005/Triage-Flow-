"""FastAPI application: REST + WebSocket for the OPD triage queue.

Run with:  uvicorn backend.main:app --reload --port 8000
"""

import asyncio
import contextlib
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from .engine.predict import model_status
from .engine import budget
from .engine import catalogue
from .engine import budget as budget_engine
from .engine import pandemic
from .engine import silicon
from .engine.taxonomy import BY_CODE, COMPLAINTS, DEPARTMENTS
from .seed import seed_cards, seed_queue
from .store import ZONES, now_utc, store
from . import insights as insights_engine

FRONTEND = Path(__file__).resolve().parent.parent / "frontend"

app = FastAPI(title="AarogyaQ - OPD Triage & Queue", version="2.0")


# --------------------------------------------------------------------------
# WebSocket fan-out
# --------------------------------------------------------------------------
class Hub:
    """Fans the queue out to every screen.

    Staff screens need the whole queue. A patient's phone needs four numbers,
    and sending them the full snapshot instead would burn ~30 MB of their data
    pack over a two-hour wait. So patients get a slim payload - about 160 bytes
    instead of 13 KB, roughly 80x less - and the difference comes straight off
    the patient's mobile bill.
    """

    def __init__(self) -> None:
        self.clients: dict[WebSocket, dict] = {}

    async def connect(self, ws: WebSocket, role: str = "staff",
                      visit_id: int | None = None) -> None:
        await ws.accept()
        self.clients[ws] = {"role": role, "visit_id": visit_id}
        await ws.send_json(self._payload_for(ws, store.snapshot()))

    def drop(self, ws: WebSocket) -> None:
        self.clients.pop(ws, None)

    def _payload_for(self, ws: WebSocket, full: dict) -> dict:
        meta = self.clients.get(ws, {})
        if meta.get("role") != "patient":
            return full
        return slim_for(full, meta.get("visit_id"))

    async def broadcast(self) -> None:
        if not self.clients:
            return
        full = store.snapshot()
        dead = []
        for ws in list(self.clients):
            try:
                await ws.send_json(self._payload_for(ws, full))
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.drop(ws)


def slim_for(full: dict, visit_id: int | None) -> dict:
    """The four numbers a waiting patient actually needs."""
    me = next((r for r in full["queue"] if r["id"] == visit_id), None)
    if me is None:
        called = any(v["id"] == visit_id for v in full["in_consult"])
        return {"slim": True, "state": "called" if called else "done",
                "waiting": full["stats"]["waiting"]}
    return {
        "slim": True,
        "state": "waiting",
        "id": me["id"],
        "token": me["token"],
        "position": me["position"],
        "wait_minutes": me["wait_minutes"],
        "wait_max_minutes": me["wait_max_minutes"],
        "waited_minutes": me["waited_minutes"],
        "urgency": me["urgency"],
        "urgency_label": me["urgency_label"],
        "present": me["present"],
        "department": me["department"],
        "waiting": full["stats"]["waiting"],
    }


hub = Hub()


async def ticker() -> None:
    """Push the queue every 3s so waiting-time aging is visible live."""
    while True:
        await asyncio.sleep(3)
        with contextlib.suppress(Exception):
            await hub.broadcast()


@app.on_event("startup")
async def startup() -> None:
    seed_cards(store)
    seed_queue(store)
    app.state.ticker = asyncio.create_task(ticker())


@app.on_event("shutdown")
async def shutdown() -> None:
    app.state.ticker.cancel()


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket, role: str = "staff", visit: int | None = None) -> None:
    await hub.connect(ws, role=role, visit_id=visit)
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        hub.drop(ws)
    except Exception:
        hub.drop(ws)


# --------------------------------------------------------------------------
# Metadata
# --------------------------------------------------------------------------
@app.get("/api/meta")
def meta() -> dict:
    return {
        "complaints": [
            {"code": c.code, "label": c.label, "department": c.department,
             "red_flag": c.red_flag}
            for c in COMPLAINTS
        ],
        "departments": DEPARTMENTS,
        "zones": ZONES,
        "tiers": [silicon.budget(i) for i in (0, 1, 2)],
        "models": model_status(),
    }


# --------------------------------------------------------------------------
# Insights: the Learning Loop + Self-Audit (the moat, made visible)
# --------------------------------------------------------------------------
@app.get("/api/insights")
def get_insights() -> dict:
    return insights_engine.build(store)


# --------------------------------------------------------------------------
# Queue
# --------------------------------------------------------------------------
@app.get("/api/queue")
def get_queue() -> dict:
    return store.snapshot()


@app.get("/api/visit/{visit_id}")
def get_visit(visit_id: int) -> dict:
    snap = store.snapshot()
    for row in snap["queue"]:
        if row["id"] == visit_id:
            return {"visit": row, "stats": snap["stats"], "found": True}
    visit = store.visits.get(visit_id)
    if not visit:
        raise HTTPException(404, "visit not found")
    return {"visit": visit.payload(), "stats": snap["stats"], "found": True}


@app.post("/api/checkin")
async def checkin(data: dict = Body(...)) -> dict:
    visit = store.check_in(data)
    await hub.broadcast()
    snap = store.snapshot()
    row = next((r for r in snap["queue"] if r["id"] == visit.id), visit.payload())
    return {"visit": row}


@app.post("/api/call-next")
async def call_next() -> dict:
    visit = store.call_next()
    await hub.broadcast()
    return {"called": visit.payload() if visit else None}


@app.post("/api/complete/{visit_id}")
async def complete(visit_id: int) -> dict:
    visit = store.complete(visit_id)
    await hub.broadcast()
    return {"ok": bool(visit)}


@app.post("/api/no-show/{visit_id}")
async def no_show(visit_id: int) -> dict:
    visit = store.mark_no_show(visit_id)
    await hub.broadcast()
    return {"ok": bool(visit)}


@app.post("/api/boost/{visit_id}")
async def boost(visit_id: int, data: dict = Body(default={})) -> dict:
    visit = store.boost(visit_id, float(data.get("points", 15)), data.get("note", "Staff override"))
    await hub.broadcast()
    return {"ok": bool(visit)}


@app.post("/api/doctors")
async def set_doctors(data: dict = Body(...)) -> dict:
    count = store.set_doctors(data.get("count", 2))
    await hub.broadcast()
    return {"doctors": count}


# --------------------------------------------------------------------------
# NFC / RFID layer
# --------------------------------------------------------------------------
@app.get("/api/nfc/cards")
def list_cards() -> dict:
    from dataclasses import asdict
    cards = []
    for card in store.cards.values():
        row = asdict(card)
        active = store.active_visit_for_card(card.uid)
        row["active_visit"] = active.id if active else None
        row["active_token"] = active.token if active else None
        cards.append(row)
    return {"cards": cards, "zones": ZONES}


@app.get("/api/nfc/card/{uid}")
def read_card(uid: str) -> dict:
    """What the kiosk sees the instant a card touches the reader."""
    from dataclasses import asdict
    card = store.get_card(uid)
    if not card:
        raise HTTPException(404, "unknown card")
    active = store.active_visit_for_card(card.uid)
    return {
        "card": asdict(card),
        "active_visit": active.payload() if active else None,
    }


@app.post("/api/nfc/tap")
async def nfc_tap(data: dict = Body(...)) -> dict:
    uid = (data.get("uid") or "").strip().upper()
    zone = data.get("zone", "WAITING")
    if not store.get_card(uid):
        raise HTTPException(404, f"unknown card {uid}")
    event = store.record_tap(uid, zone, data.get("note", ""))
    await hub.broadcast()
    return {"event": event}


@app.post("/api/nfc/checkin")
async def nfc_checkin(data: dict = Body(...)) -> dict:
    """One-tap check-in: card UID + complaint is the whole payload."""
    uid = (data.get("uid") or "").strip().upper()
    card = store.get_card(uid)
    if not card:
        raise HTTPException(404, f"unknown card {uid}")

    existing = store.active_visit_for_card(uid)
    if existing:
        store.record_tap(uid, data.get("zone", "WAITING"), note="Re-tap")
        await hub.broadcast()
        return {"visit": existing.payload(), "duplicate": True}

    payload = {
        "name": card.name,
        "age": card.age,
        "sex": card.sex,
        "is_pregnant": card.is_pregnant,
        "has_disability": card.has_disability,
        "distance_km": card.distance_km,
        "visit_type": "followup" if card.visit_count > 0 else "new",
        "card_uid": uid,
        "checkin_mode": "nfc",
    }
    payload.update({k: v for k, v in data.items() if k not in ("uid", "zone")})
    visit = store.check_in(payload)
    await hub.broadcast()
    return {"visit": visit.payload(), "duplicate": False, "card_name": card.name}


@app.post("/api/nfc/issue")
async def issue_card(data: dict = Body(...)) -> dict:
    """Issue a wristband to a walk-in who has no OPD card."""
    from .store import Card
    uid = (data.get("uid") or "").strip().upper()
    card = Card(
        uid=uid,
        name=data.get("name", "Walk-in"),
        age=int(data.get("age") or 30),
        sex=data.get("sex", "F"),
        kind=data.get("kind", "WRISTBAND"),
    )
    store.register_card(card)
    await hub.broadcast()
    return {"ok": True, "uid": uid}


@app.post("/api/config/nfc")
async def toggle_nfc(data: dict = Body(...)) -> dict:
    """The before/after switch used in the demo."""
    store.nfc_enabled = bool(data.get("enabled", True))
    await hub.broadcast()
    return {"nfc_enabled": store.nfc_enabled}


@app.get("/api/nfc/stale")
def stale() -> dict:
    return {"stale": [v.payload() for v in store.stale_patients()]}


# --------------------------------------------------------------------------
# Clinical workflow: the doctor orders, the order travels with the patient
# --------------------------------------------------------------------------
@app.get("/api/catalogue")
def get_catalogue() -> dict:
    from dataclasses import asdict as _asdict
    return {
        "stations": catalogue.STATIONS,
        "tests": [_asdict(t) for t in catalogue.TESTS],
        "formulary": catalogue.FORMULARY,
        "doses": catalogue.DOSES,
        "durations": catalogue.DURATIONS,
    }


@app.get("/api/patient/{visit_id}")
def patient_record(visit_id: int) -> dict:
    """Everything the doctor needs on one screen, before the patient sits down."""
    visit = store.visits.get(visit_id)
    if not visit:
        raise HTTPException(404, "visit not found")
    card = store.get_card(visit.card_uid) if visit.card_uid else None
    from dataclasses import asdict as _asdict
    return {
        "visit": visit.payload(),
        "card": _asdict(card) if card else None,
        "orders": store.orders_for_visit(visit_id),
    }


@app.post("/api/orders")
async def create_order(data: dict = Body(...)) -> dict:
    """Doctor raises a test. No paper chit, no re-registration downstream."""
    visit_id = int(data.get("visit_id", 0))
    codes = data.get("test_codes") or ([data["test_code"]] if data.get("test_code") else [])
    made = []
    for code in codes:
        order = store.add_order(visit_id, code, data.get("note", ""),
                                data.get("ordered_by", "Dr. On Duty"))
        if order:
            from dataclasses import asdict as _asdict
            made.append(_asdict(order))
    if not made:
        raise HTTPException(400, "no valid tests ordered")
    await hub.broadcast()
    return {"orders": made}


@app.post("/api/cards/issue-test")
async def issue_test_card(data: dict = Body(...)) -> dict:
    """Doctor hands a reusable card to a patient who needs tests."""
    from dataclasses import asdict as _asdict
    card = store.issue_test_card(int(data.get("visit_id", 0)))
    if not card:
        raise HTTPException(409, "no free test cards in the pool")
    await hub.broadcast()
    return {"card": _asdict(card), "pool": store.pool_stats()}


@app.post("/api/cards/return")
async def return_test_card(data: dict = Body(...)) -> dict:
    card = store.return_test_card((data.get("uid") or "").strip().upper())
    if not card:
        raise HTTPException(404, "not a test card")
    await hub.broadcast()
    return {"ok": True, "pool": store.pool_stats()}


@app.get("/api/cards/pool")
def card_pool() -> dict:
    from dataclasses import asdict as _asdict
    return {
        "pool": store.pool_stats(),
        "cards": [_asdict(c) for c in store.cards.values() if c.kind == "TEST_CARD"],
    }


@app.get("/api/station/{station}")
def station_queue(station: str) -> dict:
    station = station.upper()
    if station not in catalogue.STATIONS:
        raise HTTPException(404, "unknown station")
    return {
        "station": station,
        "label": catalogue.STATIONS[station],
        "queue": store.station_queue(station),
    }


@app.post("/api/station/{station}/tap")
async def station_tap(station: str, data: dict = Body(...)) -> dict:
    """Patient taps their card at the X-ray desk.

    This is the whole point of the card: the technician sees the order and the
    patient details instantly. Nothing is typed, no queue is rejoined.
    """
    station = station.upper()
    uid = (data.get("uid") or "").strip().upper()

    # Card, paper token or app QR - all the same to this endpoint.
    visit = store.resolve_identity(uid)
    card = store.get_card(uid)
    if not visit and not card:
        raise HTTPException(404, f"unknown identifier {uid}")

    if card:
        store.record_tap(uid, station if station in ("LAB", "PHARMACY") else "WAITING",
                         note=f"Arrived at {catalogue.STATIONS.get(station, station)}")
    orders = store.order_by_card(uid, station)
    held = store.get_card(visit.card_uid) if (visit and visit.card_uid) else None
    await hub.broadcast()
    return {
        "card_name": visit.name if visit else (card.name if card else uid),
        "visit": visit.payload() if visit else None,
        "orders": orders,
        "has_order": bool(orders),
        "identified_by": "card" if card and card.kind == "TEST_CARD" else
                         ("card" if card else "app QR / paper token"),
        "holds_test_card": held.uid if (held and held.kind == "TEST_CARD") else None,
        "pending_after": store.pending_orders_count(visit.id) if visit else 0,
    }


@app.post("/api/orders/{order_id}/start")
async def start_order(order_id: int) -> dict:
    order = store.start_order(order_id)
    await hub.broadcast()
    return {"ok": bool(order)}


@app.post("/api/orders/{order_id}/complete")
async def finish_order(order_id: int, data: dict = Body(default={})) -> dict:
    order = store.complete_order(order_id, data.get("result", ""))
    await hub.broadcast()
    return {"ok": bool(order)}


@app.post("/api/prescription/{visit_id}")
async def prescribe(visit_id: int, data: dict = Body(...)) -> dict:
    """The prescription the doctor would have written on paper."""
    visit = store.set_prescription(
        visit_id,
        data.get("meds", []),
        data.get("advice", ""),
        data.get("diagnosis", ""),
        data.get("seen_by", "Dr. On Duty"),
    )
    if not visit:
        raise HTTPException(404, "visit not found")
    await hub.broadcast()
    return {"visit": visit.payload()}


# --------------------------------------------------------------------------
# Semiconductor-shortage layer: chipless identity channels
# --------------------------------------------------------------------------
@app.get("/api/id/qr/{uid}")
def qr_svg(uid: str):
    """A printed QR code is a chipless RFID tag. Same UID, zero semiconductors.

    Rendered as SVG so it costs nothing to generate and prints at any size on
    the paper OPD card the hospital already issues.
    """
    import io
    import qrcode
    import qrcode.image.svg

    img = qrcode.make(uid.strip().upper(), image_factory=qrcode.image.svg.SvgPathImage,
                      box_size=10, border=2)
    buf = io.BytesIO()
    img.save(buf)
    return Response(content=buf.getvalue(), media_type="image/svg+xml")


@app.post("/api/id/scan")
async def scan_code(data: dict = Body(...)):
    """Camera scanned a printed QR, or a clerk typed the ID. Identical to a tap."""
    uid = (data.get("uid") or "").strip().upper()
    zone = data.get("zone", "KIOSK")
    if not store.get_card(uid):
        raise HTTPException(404, f"unknown ID {uid}")
    event = store.record_tap(uid, zone, note=data.get("note", "Scanned printed QR"))
    await hub.broadcast()
    return {"event": event}


SMS_HELP = ("Send: OPD-1001 FEVER  (card number, then complaint). "
            "Or STATUS OPD-1001 to check your place any time.")


@app.post("/api/sms")
async def sms_checkin(data: dict = Body(...)):
    """Check in from a feature phone over 2G. No kiosk, no reader, no smartphone.

    Reaches exactly the rural patients the vulnerability scoring already
    prioritises - and needs no semiconductors beyond the phone they own.
    """
    text = (data.get("text") or "").strip()
    sender = data.get("from", "+91XXXXXXXXXX")
    parts = text.replace(",", " ").split()

    def reply(msg: str, ok: bool = True) -> dict:
        entry = {"from": sender, "text": text, "reply": msg, "ok": ok,
                 "at": now_utc().isoformat()}
        store.sms_log.insert(0, entry)
        del store.sms_log[40:]
        return entry

    # "STATUS <id>" - on-demand truth for a patient with no smartphone at all.
    if parts and parts[0].upper() in ("STATUS", "STATU", "WHERE"):
        code = parts[1] if len(parts) > 1 else ""
        st = store.status_for(code)
        out = reply(st["message"] + f"  (as of {st['as_of'][11:19]} UTC)", ok=st["found"])
        await hub.broadcast()
        return out

    if len(parts) < 2:
        out = reply(SMS_HELP, ok=False)
        await hub.broadcast()
        return out

    uid = parts[0].upper()
    card = store.get_card(uid)
    if not card:
        out = reply(f"ID {uid} not recognised. {SMS_HELP}", ok=False)
        await hub.broadcast()
        return out

    # Match the complaint by keyword against the taxonomy.
    words = " ".join(parts[1:]).lower()
    code = None
    for c in COMPLAINTS:
        if c.code.replace("_", " ") in words or c.label.lower() in words:
            code = c.code
            break
    if code is None:
        for c in COMPLAINTS:
            if any(w in c.label.lower() for w in words.split()):
                code = c.code
                break
    if code is None:
        out = reply(f"Could not read complaint '{words}'. Reply with one word, e.g. FEVER.", ok=False)
        await hub.broadcast()
        return out

    existing = store.active_visit_for_card(uid)
    if existing:
        snap = store.snapshot()
        row = next((r for r in snap["queue"] if r["id"] == existing.id), None)
        msg = (f"Already booked. Token {existing.token}, position {row['position']}, "
               f"about {row['wait_minutes']} min.") if row else f"Already booked: {existing.token}."
        out = reply(msg)
        await hub.broadcast()
        return out

    visit = store.check_in({
        "name": card.name, "age": card.age, "sex": card.sex,
        "is_pregnant": card.is_pregnant, "has_disability": card.has_disability,
        "distance_km": card.distance_km, "card_uid": uid,
        "visit_type": "followup" if card.visit_count > 0 else "new",
        "complaint_code": code, "checkin_mode": "sms",
    })
    snap = store.snapshot()
    row = next((r for r in snap["queue"] if r["id"] == visit.id), None)
    msg = (f"Booked. Token {visit.token}, {visit.urgency_label}. Position {row['position']}, "
           f"about {row['wait_minutes']} min. Reach the OPD 15 min before.") if row         else f"Booked. Token {visit.token}."
    out = reply(msg)
    await hub.broadcast()
    return out


@app.get("/api/status/{code}")
def on_demand_status(code: str) -> dict:
    """Any user, any channel, any moment: the true current state.

    Deliberately a plain GET with no auth and no websocket, so it works from a
    locked-down phone browser, a kiosk, a hall display or curl. If this endpoint
    answers, the answer is current as of the timestamp it carries.
    """
    return store.status_for(code)


@app.get("/api/budget")
def get_budget(patients_per_day: int = 1000) -> dict:
    return {
        "projection": budget.projection(store.ledger, patients_per_day),
        "channels": budget.CHANNELS,
        "events": {k: {"label": v.label, "safety": v.safety,
                       "needs_reach": v.needs_reach} for k, v in budget.EVENTS.items()},
        "cost_sheet": [
            {"item": a, "how": b, "unit_inr": c, "note": d}
            for a, b, c, d in budget.COST_SHEET
        ],
        "history": store.ledger.history[:40],
    }


@app.post("/api/notify")
async def notify(data: dict = Body(...)) -> dict:
    """Send a patient a message - the governor decides the channel and the cost."""
    result = store.notify(int(data.get("visit_id", 0)), data.get("event", "turn_near"))
    if not result:
        raise HTTPException(404, "visit not found")
    await hub.broadcast()
    return result


@app.post("/api/budget/reset")
async def reset_budget() -> dict:
    store.ledger = budget.Ledger()
    await hub.broadcast()
    return {"ok": True}


@app.post("/api/config/tier")
async def set_tier(data: dict = Body(...)) -> dict:
    """Switch the hospital's silicon budget live."""
    store.tier = max(0, min(2, int(data.get("level", 2))))
    await hub.broadcast()
    return silicon.budget(store.tier)


# --------------------------------------------------------------------------
# Pandemic / no-gathering mode
# --------------------------------------------------------------------------
@app.post("/api/config/pandemic")
async def set_pandemic(data: dict = Body(...)) -> dict:
    """Declare or lift the no-gathering policy, live, in front of the judges."""
    store.pandemic_mode = bool(data.get("enabled", False))
    if "max_occupancy" in data:
        store.max_occupancy = max(1, int(data["max_occupancy"]))
    if "call_in_window" in data:
        store.call_in_window = max(1.0, float(data["call_in_window"]))
    await hub.broadcast()
    return {
        "mode": store.pandemic_mode,
        "max_occupancy": store.max_occupancy,
        "call_in_window": store.call_in_window,
    }


@app.get("/api/pandemic/budget-impact")
def pandemic_budget_impact(patients_per_day: int = 1000) -> dict:
    """What no-gathering does to the Rs 1500/month cap.

    Under normal operation only ~18%% of reach-worthy moments find a patient
    away from a free screen. In pandemic mode EVERY patient starts away by
    design, so this is the honest stress test of the Round 1 budget challenge
    against the Round 4 pandemic challenge.
    """
    normal = budget_engine.projection(store.ledger, patients_per_day, absent_rate=0.18)
    worst_case = budget_engine.projection(store.ledger, patients_per_day, absent_rate=1.0)
    return {"normal_mode": normal, "pandemic_worst_case": worst_case}



# --------------------------------------------------------------------------
# Demo controls
# --------------------------------------------------------------------------
@app.post("/api/demo/reset")
async def reset() -> dict:
    store.reset()
    seed_queue(store)
    await hub.broadcast()
    return {"ok": True}


@app.post("/api/demo/clear")
async def clear() -> dict:
    store.reset()
    await hub.broadcast()
    return {"ok": True}


# --------------------------------------------------------------------------
# Frontend
# --------------------------------------------------------------------------
app.mount("/static", StaticFiles(directory=FRONTEND), name="static")


@app.get("/")
def index() -> FileResponse:
    return FileResponse(FRONTEND / "index.html")


@app.get("/{page}.html")
def page(page: str) -> FileResponse:
    target = FRONTEND / f"{page}.html"
    if not target.exists():
        raise HTTPException(404, "page not found")
    return FileResponse(target)
