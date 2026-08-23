"""Cost governor - a hard Rs 1500/month ceiling on paid API spend.

The whole stack is self-hosted and uses no paid API at all: the urgency model is
scikit-learn running locally, there is no LLM call, no cloud, no maps API, no
hosting bill. Exactly one thing costs money - reaching a patient who is not in
the building. That is SMS, and naively it is unaffordable:

    1,000 patients/day x 2 messages x Rs 0.15 = Rs 9,000/month   (6x over)

So messages are rationed by clinical value, on one principle:

    SPEND MONEY ONLY ON PATIENTS WHO ARE NOT IN THE BUILDING.

If a patient is in the waiting hall, the display board and their open web page
already tell them everything, and both cost nothing. A paid message only buys
something when the patient cannot see a screen. Presence tracking - the thing
the NFC layer gave us - is what makes that decision possible.
"""

from dataclasses import dataclass, field

MONTHLY_CAP_INR = 1500.0

# A slice of the cap that ONLY clinical-safety messages may draw from, so a
# month of routine traffic can never leave an emergency unreachable.
SAFETY_RESERVE_INR = 150.0

# Indicative Indian bulk rates.
CHANNELS = {
    "hall_screen": 0.00,        # the waiting-hall display
    "web_push": 0.00,           # the patient's open page, over our own WebSocket
    "whatsapp_service": 0.00,   # free inside the 24h user-initiated window
    "whatsapp_utility": 0.125,  # template message outside that window
    "sms": 0.15,
    "voice_call": 0.50,
}

FREE_CHANNELS = [c for c, p in CHANNELS.items() if p == 0.0]


@dataclass
class Event:
    """A thing worth telling a patient, and how much it is worth paying."""
    code: str
    label: str
    safety: bool = False        # may draw on the reserve
    needs_reach: bool = False   # only worth paying for if they are away


EVENTS = {
    "checkin_confirmed": Event("checkin_confirmed", "Check-in confirmed"),
    "position_update": Event("position_update", "Queue position changed"),
    "turn_near": Event("turn_near", "You are next", needs_reach=True),
    "parked": Event("parked", "We cannot see you - tap to rejoin", needs_reach=True),
    "result_ready": Event("result_ready", "Test result ready", needs_reach=True),
    "critical_recall": Event("critical_recall", "Urgent - return immediately",
                             safety=True, needs_reach=True),
    # Pandemic / no-gathering mode: telling someone waiting at home it is
    # their turn to travel in. needs_reach=True always - by construction they
    # are never in the building yet. A routine call-in is ordinary traffic; an
    # urgent one is routed through critical_recall instead, which already has
    # safety-reserve access, so nothing new is needed there.
    "call_in_now": Event("call_in_now", "Your turn is approaching - please come in now",
                        needs_reach=True),
}


@dataclass
class Decision:
    channel: str
    cost: float
    sent: bool
    reason: str


@dataclass
class Ledger:
    spent: float = 0.0
    sent_paid: int = 0
    sent_free: int = 0
    suppressed: int = 0
    by_channel: dict = field(default_factory=dict)
    history: list = field(default_factory=list)

    @property
    def remaining(self) -> float:
        return max(0.0, MONTHLY_CAP_INR - self.spent)

    @property
    def routine_remaining(self) -> float:
        """What non-safety traffic may still spend."""
        return max(0.0, MONTHLY_CAP_INR - SAFETY_RESERVE_INR - self.spent)


def route(ledger: Ledger, event_code: str, present: bool, urgency: int,
          whatsapp_window: bool = False) -> Decision:
    """Pick the cheapest channel that actually reaches this patient."""
    event = EVENTS.get(event_code)
    if not event:
        return Decision("none", 0.0, False, "unknown event")

    # 1. In the building? The hall screen and their web page already say it.
    if present:
        return Decision("hall_screen", 0.0, True,
                        "patient is here - free channels reach them")

    # 2. Not worth paying to chase.
    if not event.needs_reach:
        return Decision("web_push", 0.0, True, "informational - free channel only")

    # 3. Free WhatsApp window open (they messaged us in the last 24h).
    if whatsapp_window:
        return Decision("whatsapp_service", 0.0, True,
                        "inside free 24h WhatsApp service window")

    # 4. Paid. Safety events may use the reserve; routine may not.
    channel = "whatsapp_utility" if urgency < 4 else "sms"
    cost = CHANNELS[channel]
    affordable = ledger.remaining if event.safety else ledger.routine_remaining

    if cost > affordable:
        return Decision("hall_screen", 0.0, False,
                        "budget exhausted - held for the free channel")

    return Decision(channel, cost, True,
                    "safety message" if event.safety else "patient is away")


def charge(ledger: Ledger, decision: Decision, who: str, event_code: str) -> None:
    ledger.by_channel[decision.channel] = ledger.by_channel.get(decision.channel, 0) + 1
    if not decision.sent:
        ledger.suppressed += 1
    elif decision.cost > 0:
        ledger.spent = round(ledger.spent + decision.cost, 4)
        ledger.sent_paid += 1
    else:
        ledger.sent_free += 1
    ledger.history.insert(0, {
        "who": who, "event": EVENTS[event_code].label,
        "channel": decision.channel, "cost": decision.cost,
        "sent": decision.sent, "reason": decision.reason,
    })
    del ledger.history[60:]


# Assumptions behind the monthly projection. Stated explicitly rather than
# extrapolated from a handful of demo messages, which would be meaningless.
REACH_EVENTS_PER_VISIT = 1.5   # turn-near, parked, result-ready
ABSENT_RATE = 0.18             # share of those moments where the patient is away
WHATSAPP_WINDOW_RATE = 0.30    # of those, reachable free inside the 24h window
NAIVE_MSGS_PER_VISIT = 2       # what a system without presence data would send


def projection(ledger: Ledger, patients_per_day: int = 1000,
               absent_rate: float | None = None) -> dict:
    """Naive spend versus governed spend at real hospital volume.

    Naive: message everybody, because without presence data you cannot know who
    is standing in front of a screen. Governed: pay only to reach people who are
    genuinely away and cannot be told any other way.
    """
    visits_month = patients_per_day * 30
    naive_monthly = visits_month * NAIVE_MSGS_PER_VISIT * CHANNELS["sms"]

    rate = ABSENT_RATE if absent_rate is None else absent_rate
    paid_per_visit = REACH_EVENTS_PER_VISIT * rate * (1 - WHATSAPP_WINDOW_RATE)
    governed_monthly = round(visits_month * paid_per_visit * CHANNELS["sms"], 2)

    total_msgs = ledger.sent_paid + ledger.sent_free + ledger.suppressed
    return {
        "cap": MONTHLY_CAP_INR,
        "safety_reserve": SAFETY_RESERVE_INR,
        "spent": round(ledger.spent, 2),
        "remaining": round(ledger.remaining, 2),
        "percent_used": round(100 * ledger.spent / MONTHLY_CAP_INR, 1),
        "sent_paid": ledger.sent_paid,
        "sent_free": ledger.sent_free,
        "suppressed": ledger.suppressed,
        "free_share": round(100 * ledger.sent_free / total_msgs, 1) if total_msgs else 0.0,
        "by_channel": ledger.by_channel,
        "naive_monthly_inr": round(naive_monthly, 2),
        "governed_monthly_inr": governed_monthly,
        "within_budget": governed_monthly <= MONTHLY_CAP_INR,
        "headroom_x": round(naive_monthly / max(governed_monthly, 1), 1),
        "max_patients_per_day": int(
            MONTHLY_CAP_INR / (30 * paid_per_visit * CHANNELS["sms"])
        ) if paid_per_visit > 0 else 0,
        "assumptions": {
            "reach_events_per_visit": REACH_EVENTS_PER_VISIT,
            "absent_rate": rate,
            "whatsapp_free_window_rate": WHATSAPP_WINDOW_RATE,
            "sms_inr": CHANNELS["sms"],
        },
    }


# Every external service the system could have used, and what we pay for it.
COST_SHEET = [
    ("Urgency model", "scikit-learn, local CPU", 0.0, "No LLM. No GPU. No API."),
    ("Wait-time engine", "our own simulation", 0.0, "Plain Python."),
    ("Hosting", "hospital's existing PC", 0.0, "On-premise, no cloud bill."),
    ("Database", "SQLite / in-memory", 0.0, "No managed database."),
    ("QR generation", "qrcode, local", 0.0, "Rendered as SVG on our own server."),
    ("Maps / distance", "asked once at registration", 0.0, "No maps API."),
    ("Realtime updates", "our own WebSocket", 0.0, "No Pusher, no Firebase."),
    ("Patient messaging", "SMS / WhatsApp gateway", 0.15, "The only paid line item."),
]
