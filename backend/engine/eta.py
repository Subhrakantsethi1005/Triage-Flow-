"""Wait-time estimation by forward-simulating the queue.

Naive systems say "position 6 x 15 minutes = 90 minutes". That is wrong the
moment the queue holds a mix of 3-minute refills and 25-minute new cases.

We instead walk the priority-ordered queue and assign each patient to whichever
doctor becomes free first, using each patient's PREDICTED service time. The
result is a per-patient ETA that reacts to who is actually in the queue.
"""

import heapq
from datetime import datetime, timedelta, timezone

# Never claim the queue moves more than 4x slower than the visible one, however
# heavy the modelled inflow. Beyond that the estimate is guesswork dressed up.
MAX_LOAD_FACTOR = 0.75


def pushback(base_wait: float, urgent_per_hour: float, mean_urgent_service: float,
             doctors: int) -> float:
    """Extra delay to expect from urgent patients who have not arrived yet.

    The visible queue is only half the story. While a routine patient waits,
    new urgent cases walk in and go ahead of them, so a wait computed from the
    queue as it stands right now is a BEST case, not a promise.

    This is self-referential - a longer wait means more arrivals means a longer
    wait - so we solve the fixed point rather than adding one round of delay:

        W = W0 / (1 - load)      load = urgent work arriving per doctor-minute
    """
    if base_wait <= 0 or urgent_per_hour <= 0 or mean_urgent_service <= 0:
        return 0.0
    load = (urgent_per_hour * mean_urgent_service) / (60.0 * max(1, doctors))
    load = min(load, MAX_LOAD_FACTOR)
    return base_wait * (1.0 / (1.0 - load) - 1.0)


def compute_etas(queue: list[dict], doctors: int, now: datetime | None = None,
                 inflow: dict | None = None) -> dict[int, dict]:
    """queue: priority-ordered dicts with 'id' and 'service_minutes'.

    Returns per patient: position, wait_minutes (best case from the queue as it
    stands) and wait_max_minutes (allowing for urgent patients still to arrive).

    Showing a single number would be false precision: it is only correct if
    nobody sicker walks in, which in an OPD is never true. The pair is honest.
    """
    now = now or datetime.now(timezone.utc)
    doctors = max(1, doctors)
    inflow = inflow or {}
    urgent_per_hour = float(inflow.get("urgent_per_hour") or 0.0)
    mean_urgent_service = float(inflow.get("mean_urgent_service") or 0.0)

    # Each doctor's next free time, in minutes from now.
    free_at = [0.0] * doctors
    heapq.heapify(free_at)

    out: dict[int, dict] = {}
    for position, patient in enumerate(queue, start=1):
        earliest = heapq.heappop(free_at)
        service = float(patient.get("service_minutes") or 10.0)

        # Only patients an incoming urgent case would outrank get pushed back.
        extra = 0.0
        if int(patient.get("urgency") or 3) < 4:
            extra = pushback(earliest, urgent_per_hour, mean_urgent_service, doctors)

        out[patient["id"]] = {
            "position": position,
            "wait_minutes": int(round(earliest)),
            "wait_max_minutes": int(round(earliest + extra)),
            "eta": (now + timedelta(minutes=earliest)).isoformat(),
            "eta_latest": (now + timedelta(minutes=earliest + extra)).isoformat(),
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
