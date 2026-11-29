"""Silicon budget - operating tiers for a semiconductor-constrained deployment.

Round 1 added NFC/RFID. That made the system depend on chips: readers, tablets
and the IC inside every card. In a global semiconductor shortage those are the
first things to become unbuyable or unaffordable.

The response is not "buy fewer chips". It is that identity in this system was
never NFC - it is a STRING. NFC is one delivery mechanism for that string.
Remove the silicon and the same string arrives by printed QR, by SMS, or typed
by a clerk. Everything downstream is untouched.

What degrades across tiers: convenience, and how precisely we can measure where
a patient is.
What NEVER degrades: triage quality, the red-flag veto, vulnerability weighting,
the anti-starvation fairness rule, or the ETA maths.

Cost figures are indicative Indian bulk prices and should be re-verified before
being quoted as procurement numbers.
"""

from dataclasses import dataclass, field

# Indicative unit costs (INR).
COST = {
    "nfc_reader": 1000,      # USB HID RFID/NFC reader
    "tablet_kiosk": 10000,   # Android tablet + stand
    "nfc_ring": 35,          # Reusable silicone NFC smart ring
    "paper_qr_card": 0.20,   # printed on the OPD card the hospital already prints
    "recycled_phone": 0,     # donated / retired handset
    "sms": 0.15,             # per message
}


@dataclass
class Tier:
    level: int
    name: str
    subtitle: str
    new_chips: int              # newly manufactured semiconductors required
    hardware_inr: int           # one-off, per hospital
    per_patient_inr: float
    zones: list[str]            # tap points that physically exist at this tier
    channels: list[str]         # how a patient identity can reach the server
    gains: list[str] = field(default_factory=list)
    losses: list[str] = field(default_factory=list)


TIERS: dict[int, Tier] = {
    0: Tier(
        level=0,
        name="Zero-silicon",
        subtitle="No new semiconductors. At all.",
        new_chips=0,
        hardware_inr=0,
        per_patient_inr=COST["paper_qr_card"],
        zones=["KIOSK", "EXIT"],
        channels=["Printed QR on the paper OPD card", "SMS / USSD from a feature phone",
                  "Clerk types the ID on the existing reception PC"],
        gains=[
            "Runs on hardware the hospital already owns",
            "A QR code is a chipless RFID tag - 20 paise, no supply chain",
            "SMS reaches feature phones on 2G, so rural patients are not excluded",
        ],
        losses=[
            "Presence is known only at entry and exit, not continuously",
            "Consultation start must be pressed by staff again",
            "Service-time measurement is coarser, so the model learns more slowly",
        ],
    ),
    1: Tier(
        level=1,
        name="Minimal silicon",
        subtitle="One reader. Recycled phones for the rest.",
        new_chips=1,
        hardware_inr=COST["nfc_reader"],
        per_patient_inr=COST["paper_qr_card"],
        zones=["KIOSK", "DOCTOR", "EXIT"],
        channels=["Printed QR on the paper OPD card", "Retired Android phones as scanners",
                  "SMS / USSD", "One shared NFC reader at the busiest point"],
        gains=[
            "Consumes existing silicon instead of competing for new wafers",
            "Consultation start is automatic again at the one reader that matters",
            "Real door-to-exit timings return",
        ],
        losses=[
            "No pharmacy or lab tap points, so mid-visit movement is invisible",
        ],
    ),
    2: Tier(
        level=2,
        name="Full deployment",
        subtitle="The Round 1 NFC build, when chips are available.",
        new_chips=7,
        hardware_inr=7 * COST["nfc_reader"] + COST["tablet_kiosk"],
        per_patient_inr=COST["nfc_ring"],
        zones=["KIOSK", "TRIAGE", "WAITING", "DOCTOR", "PHARMACY", "LAB", "EXIT"],
        channels=["NFC smart ring tap", "RFID wristband", "Printed QR", "SMS / USSD"],
        gains=[
            "Continuous presence across the whole hospital",
            "Ground-truth timings at every stage feed the service-time model",
            "Four-second check-in",
        ],
        losses=[],
    ),
}

# Capabilities that are identical at every tier. This list is the whole argument.
INVARIANT = [
    "Red-flag rules with veto power over the model",
    "ML urgency scoring (1-5)",
    "Vulnerability weighting for seniors, children, pregnancy, disability, distance",
    "Anti-starvation aging - nobody is forgotten",
    "Queue-forward ETA simulation",
    "Staff override at any time",
]


def get(level: int) -> Tier:
    return TIERS.get(level, TIERS[2])


# Cards are issued per PATIENT, not per visit - an OPD card is reused for years.
# Getting this wrong overstates card cost by roughly 3x, so it is modelled explicitly.
VISITS_PER_PATIENT_YEAR = 3.0
CARD_LOSS_RATE = 0.10          # replacements for lost or damaged cards
OPD_DAYS_PER_YEAR = 300


def budget(level: int, patients_per_day: int = 1000) -> dict:
    """What this tier costs a hospital to run for a year."""
    tier = get(level)
    annual_visits = patients_per_day * OPD_DAYS_PER_YEAR
    unique_patients = annual_visits / VISITS_PER_PATIENT_YEAR
    cards_issued = unique_patients * (1 + CARD_LOSS_RATE)
    annual_consumables = tier.per_patient_inr * cards_issued
    return {
        "level": tier.level,
        "name": tier.name,
        "subtitle": tier.subtitle,
        "new_chips": tier.new_chips,
        "hardware_inr": tier.hardware_inr,
        "per_patient_inr": tier.per_patient_inr,
        "annual_consumables_inr": round(annual_consumables),
        "annual_visits": annual_visits,
        "cards_issued_per_year": round(cards_issued),
        "zones": tier.zones,
        "channels": tier.channels,
        "gains": tier.gains,
        "losses": tier.losses,
        "invariant": INVARIANT,
    }
