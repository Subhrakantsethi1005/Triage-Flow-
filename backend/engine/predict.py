"""Urgency + service-time prediction.

Wraps the trained scikit-learn models. If the model files are missing (fresh
clone, training not run yet) this falls back to a transparent heuristic so the
application ALWAYS runs. A demo that crashes because a .joblib is missing is a
lost hackathon.
"""

from pathlib import Path

from .taxonomy import get as get_complaint

MODEL_DIR = Path(__file__).resolve().parent.parent / "models"
_urgency_model = None
_service_model = None
_loaded = False

FEATURES = [
    "age", "pain_score", "temperature_c", "heart_rate",
    "resp_rate", "spo2", "systolic_bp", "symptom_duration_days",
    "base_urgency", "is_followup",
]


def _load() -> None:
    global _urgency_model, _service_model, _loaded
    if _loaded:
        return
    _loaded = True
    try:
        import joblib
        u = MODEL_DIR / "urgency.joblib"
        s = MODEL_DIR / "service_time.joblib"
        if u.exists():
            _urgency_model = joblib.load(u)
        if s.exists():
            _service_model = joblib.load(s)
    except Exception as exc:  # pragma: no cover - defensive
        print(f"[predict] model load failed, using heuristics: {exc}")


def _vector(patient: dict) -> list[float]:
    complaint = get_complaint(patient.get("complaint_code", ""))
    return [
        float(patient.get("age") or 30),
        float(patient.get("pain_score") or 0),
        float(patient.get("temperature_c") or 37.0),
        float(patient.get("heart_rate") or 80),
        float(patient.get("resp_rate") or 16),
        float(patient.get("spo2") or 98),
        float(patient.get("systolic_bp") or 120),
        float(patient.get("symptom_duration_days") or 1),
        float(complaint.base_urgency),
        1.0 if patient.get("visit_type") == "followup" else 0.0,
    ]


def predict_urgency(patient: dict) -> tuple[int, str]:
    """Return (urgency 1-5, source) where source is 'model' or 'heuristic'."""
    _load()
    if _urgency_model is not None:
        try:
            value = int(_urgency_model.predict([_vector(patient)])[0])
            return max(1, min(5, value)), "model"
        except Exception as exc:  # pragma: no cover
            print(f"[predict] urgency inference failed: {exc}")

    # --- heuristic fallback ------------------------------------------
    complaint = get_complaint(patient.get("complaint_code", ""))
    score = complaint.base_urgency
    if (patient.get("pain_score") or 0) >= 7:
        score += 1
    if (patient.get("temperature_c") or 37) >= 39:
        score += 1
    if (patient.get("spo2") or 98) < 95:
        score += 1
    if (patient.get("symptom_duration_days") or 0) > 14:
        score += 1
    return max(1, min(5, score)), "heuristic"


def predict_service_minutes(patient: dict) -> float:
    """Predicted minutes this patient will occupy the doctor."""
    _load()
    if _service_model is not None:
        try:
            value = float(_service_model.predict([_vector(patient)])[0])
            return round(max(2.0, min(45.0, value)), 1)
        except Exception as exc:  # pragma: no cover
            print(f"[predict] service-time inference failed: {exc}")

    complaint = get_complaint(patient.get("complaint_code", ""))
    minutes = complaint.service_mean
    if patient.get("visit_type") == "followup":
        minutes *= 0.7
    if (patient.get("age") or 30) >= 65:
        minutes *= 1.15
    return round(max(2.0, min(45.0, minutes)), 1)


def model_status() -> dict:
    _load()
    return {
        "urgency": "trained model" if _urgency_model else "rule heuristic",
        "service_time": "trained model" if _service_model else "rule heuristic",
    }
