"""FastAPI application: REST + WebSocket for the OPD triage queue.

Run with:  uvicorn backend.main:app --reload --port 8000
"""

import asyncio
import contextlib
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .engine.predict import model_status
from .engine.taxonomy import COMPLAINTS, DEPARTMENTS
from .seed import seed_cards, seed_queue
from .store import ZONES, store

FRONTEND = Path(__file__).resolve().parent.parent / "frontend"

app = FastAPI(title="AarogyaQ - OPD Triage & Queue", version="2.0")


# --------------------------------------------------------------------------
# WebSocket fan-out
# --------------------------------------------------------------------------
class Hub:
    def __init__(self) -> None:
        self.clients: set[WebSocket] = set()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self.clients.add(ws)
        await ws.send_json(store.snapshot())

    def drop(self, ws: WebSocket) -> None:
        self.clients.discard(ws)

    async def broadcast(self) -> None:
        if not self.clients:
            return
        payload = store.snapshot()
        dead = []
        for ws in list(self.clients):
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.drop(ws)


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
async def ws_endpoint(ws: WebSocket) -> None:
    await hub.connect(ws)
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
        "models": model_status(),
    }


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
