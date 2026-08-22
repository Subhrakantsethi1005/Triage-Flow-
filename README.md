# AarogyaQ — AI Outpatient Triage & Dynamic Queue

Indian public hospitals sort OPD queues by arrival time. A three-minute medicine refill
outranks a seventy-year-old with chest pain because he reached the gate first.
AarogyaQ replaces the sorting rule.

**Round 1 challenge response: NFC / RFID is integrated as a presence-and-identity layer.**

---

## Run it

```bash
run.bat
```

Or manually:

```bash
.venv\Scripts\python.exe -m uvicorn backend.main:app --reload --port 8000
```

Then open <http://127.0.0.1:8000>. Everything is seeded — the queue is never empty.

No internet needed. No CDN, no external API, no build step.

---

## Screens

| URL | What it is |
|---|---|
| `/` | Overview, live stats, demo script |
| `/kiosk.html` | Patient check-in — card tap or manual form |
| `/doctor.html` | Consultation: record, diagnosis, test orders, prescription |
| `/station.html` | Lab / X-ray / ultrasound / ECG / MRI / pharmacy desk |
| `/dashboard.html` | Staff queue, live, with override controls |
| `/nfc.html` | Virtual NFC/RFID reader network |
| `/resilience.html` | Silicon budget — surviving a chip shortage |
| `/compare.html` | Before/after the NFC challenge |

---

## How priority is decided

```
priority = 10 × urgency  +  vulnerability  +  waiting_minutes / 12
```

1. **Red-flag rules run first and have veto power over the model.** Chest pain,
   breathlessness, SpO₂ < 92, systolic BP < 90, an infant with fever → CRITICAL,
   no model involved. A mis-scored ML model can never bury an emergency.
2. **The model scores everyone else** 1–5 from symptoms, vitals and history.
   If the trained `.joblib` is missing, a transparent heuristic takes over — the
   app never crashes for want of a model file.
3. **Vulnerability adds points:** senior (+3), young child (+3), pregnancy (+3),
   disability (+2), travelled > 50 km (+2), fasting for a test (+2).
4. **Waiting time adds points continuously**, capped at +25. This is the fairness
   guarantee: a routine patient rises steadily and can never be starved by an
   endless stream of sicker arrivals.

Wait-time ETAs are **not** `position × 15 min`. The queue is simulated forward across
N doctors using each patient's predicted service time.

---

## The NFC / RFID layer (Round 1 challenge)

Per the rules, the hardware is **simulated digitally** — but through the exact code path
real hardware would use.

### What it added

| | Before (v1) | After (v2) |
|---|---|---|
| Check-in | Type name/age on a touchscreen, ~95 s | Tap card, ~4 s |
| Identity | Free text; "R. Kumar" ≠ "Ramesh Kumar" | Card UID linked to ABHA ID |
| Is the patient here? | Unknown — call a token and hope | Reader taps prove presence |
| No-shows | Doctor idles while a token is called 3× | Queue auto-advances to the next *present* patient |
| Timing data | Model estimates only | Real kiosk→door→exit timestamps, which retrain the model |
| Consultation start | Staff presses a button | The tap at the door starts it |

### The argument

> Before NFC, our AI **predicted** the queue.
> After NFC, our AI **measures** it — and a system that measures itself improves every day.

Presence data also makes the core algorithm safer: the anti-starvation rule only
means something if "waiting" means someone is actually there.

### Demonstrating before → after

`/compare.html` has a live toggle that disables the NFC layer and reverts the system
to exact v1 behaviour, in front of the judges, without a redeploy.

### Real hardware drops in unchanged

Three paths, one endpoint (`POST /api/nfc/tap`):

- **Simulator** — click a reader on `/nfc.html`.
- **USB RFID reader** — these emulate a keyboard. `/nfc.html` listens for the fast
  keystroke burst + Enter that a reader produces. Zero driver code.
- **Web NFC** — on Chrome for Android over HTTPS, the "Scan real NFC tag" button appears
  automatically and calls the same endpoint.

Tap zones: `KIOSK`, `TRIAGE`, `WAITING`, `DOCTOR`, `PHARMACY`, `LAB`, `EXIT`.

---

## The card is issued by the DOCTOR, and it comes back

The card is not handed out at registration and it is not the patient to keep.
It is a hospital asset, like the token discs and film jackets that already circulate.

1. Doctor decides tests are needed and raises the order digitally
2. Doctor issues a card from the pool - it now carries that order
3. Patient walks to the lab or X-ray desk and taps. Already registered, already in order
4. The last station takes the card back. It goes straight to the next patient

Only test referrals get a card - roughly a quarter of OPD - and each card is reused
all day, every day, for years.

| | Card per patient | Doctor-issued pool |
|---|---|---|
| Cards needed | 110,000 / year | ~40 in circulation, forever |
| Annual cost | Rs 27,50,000 | Rs 1,000 one-time |

**No chips available?** The doctor sends the same order to the patient app instead,
which shows it as a QR. The station cannot tell the difference — `resolve_identity()`
in `store.py` accepts a card UID, a paper token or an app QR and returns the same
patient. That is the whole semiconductor answer in one function.

---

## The card carries the patient through the whole hospital

The strongest reason the card exists. Today one OPD visit is not one queue, it is four
or five: registration, doctor, lab, back to the doctor, pharmacy. Every station
re-collects the same details on paper because none of them share a record. That is why
a two-hour visit takes six.

| | Today | With the card |
|---|---|---|
| Doctor orders a test | Writes on a paper chit | Ticks a box, order is raised digitally |
| Patient reaches the lab | Re-registers from scratch, new token, new queue | Taps the card, already registered |
| Station sees | A handwritten chit | Patient details, the order, and the note the doctor left |
| Priority at the station | First come first served | Inherits the triage urgency from the front door |
| Result goes back | Patient carries paper back | Appears on the doctor screen |

`/doctor.html` is the consultation screen: the patient record is already filled in from
the card, the doctor adds a diagnosis, ticks investigations, and builds a prescription
by clicking rather than writing.

`/station.html` is the screen at the X-ray desk, the lab counter and the pharmacy. Tap a
card and the order appears. Nothing is typed.

**A critical patient does not queue normally for an X-ray either** - station queues are
sorted by the same triage priority computed at the front door.

---

## Demo script (90 seconds)

1. **Dashboard** — eight patients already waiting, sorted by priority, not arrival.
2. **Kiosk** — check in a mild case. Lands mid-queue with an honest ETA.
3. **NFC page** — hold Sunita Devi's card (71, travelled 62 km), tap the kiosk reader,
   complaint "chest pain". She goes straight to **#1**; the dashboard flashes red;
   everyone else's ETA updates live without a refresh.
4. Point at the bottom: Rakesh has waited 96 minutes and is climbing. Nobody is forgotten.
5. Tap a card at **EXIT** — that patient is parked, the doctor is never left idle,
   and they rejoin the instant they tap back in.
6. **Before/After** — flip the NFC switch off and watch the system become v1.

---

## Architecture

```
Kiosk / Patient phone ─┐
NFC + RFID readers ────┼─→ FastAPI ─→ Rules (veto) ─→ ML model ─→ Priority score
Staff dashboard ───────┘      │                                        │
        ▲                     │                              Queue-forward ETA sim
        └──── WebSocket ──────┴────────────────────────────────────────┘
```

Every screen renders from one broadcast snapshot, so the kiosk, the patient's phone and
the dashboard can never disagree about the queue. The queue is re-broadcast every 3
seconds, which is what makes waiting-time aging visible live.

```
backend/
  main.py            FastAPI routes + WebSocket hub
  store.py           queue state, NFC cards, tap log
  seed.py            demo patients and cards
  engine/
    taxonomy.py      29 OPD complaints, departments, service-time priors
    rules.py         red flags (veto) + vulnerability scoring
    predict.py       ML wrappers with safe heuristic fallback
    scoring.py       the priority formula
    eta.py           queue-forward wait-time simulation
frontend/            5 pages, hand-written CSS, no build step
```

Storage is in-memory with a JSON snapshot — deliberate. A hackathon demo gets restarted
constantly and an instant, deterministic reset is worth more than durability.
Swapping in SQLite means rewriting one module; nothing above it knows how storage works.

---

## Not done yet

- `ml/` — synthetic data generator, model training, and the FCFS-vs-AI simulation that
  produces the headline "average wait reduced by X%" number. The engine runs on
  documented heuristics until then.
- Offline tap buffering on the reader side.
