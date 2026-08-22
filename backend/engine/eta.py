"""Wait-time estimation by forward-simulating the queue.

Naive systems say "position 6 x 15 minutes = 90 minutes". That is wrong the
moment the queue holds a mix of 3-minute refills and 25-minute new cases.

We instead walk the priority-ordered queue and assign each patient to whichever
doctor becomes free first, using each patient's PREDICTED service time. The
result is a per-patient ETA that reacts to who is actually in the queue.
"""

import heapq
from datetime import datetime, timedelta, timezone


def compute_etas(queue: list[dict], doctors: int, now: datetime | None = None) -> dict[int, dict]:
    """queue: priority-ordered dicts with 'id' and 'service_minutes'.

    Returns {patient_id: {position, wait_minutes, eta, service_minutes}}.
    """
    now = now or datetime.now(timezone.utc)
    doctors = max(1, doctors)

    # Each doctor's next free time, in minutes from now.
    free_at = [0.0] * doctors
    heapq.heapify(free_at)

    out: dict[int, dict] = {}
    for position, patient in enumerate(queue, start=1):
        earliest = heapq.heappop(free_at)
        service = float(patient.get("service_minutes") or 10.0)
        out[patient["id"]] = {
            "position": position,
            "wait_minutes": int(round(earliest)),
            "eta": (now + timedelta(minutes=earliest)).isoformat(),
            "service_minutes": service,
        }
        heapq.heappush(free_at, earliest + service)
    return out


def queue_stats(etas: dict[int, dict]) -> dict:
    if not etas:
        return {"waiting": 0, "avg_wait": 0, "max_wait": 0}
    waits = [e["wait_minutes"] for e in etas.values()]
    return {
        "waiting": len(waits),
        "avg_wait": int(round(sum(waits) / len(waits))),
        "max_wait": max(waits),
    }
