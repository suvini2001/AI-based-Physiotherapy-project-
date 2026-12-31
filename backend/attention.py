"""
backend/attention.py — "needs attention" rules and "last synced" time.

One place for the rules, used by:
  GET /api/patients                   (patient list, sorted by attention)
  GET /api/patients/needs-attention   (only the patients who need it)
  GET /api/patients/{id}/summary      (one patient)

Rules (any one is enough):
  no_sessions_in_30_days   nothing recorded in the last 30 days
  no_session_in_7_days     sessions exist, but none in the last 7 days
  low_adherence            under 60% of the last 30 days' sessions met the target reps
  rom_declining            last session's ROM is more than 15% below the mean of the 5 before
  flagged_by_review        the AI review of the latest session asked for a clinician
  escalated_by_clinician   a clinician escalated one of the patient's sessions in the last 30 days

"Last synced" is the newest of: a device logging in (it does that each time it
comes online to upload) and the newest stored session. It tells the doctor
whether "no sessions" means "not exercising" or "phone has not been online".
"""
from datetime import datetime, timedelta, timezone

from sqlalchemy import func

from models import Device, Prescription, Session as SessionModel, SessionFeedback

DEFAULT_TARGET_REPS = 10

# Lower number = shown higher in the patient list.
REASON_ORDER = ["escalated_by_clinician", "flagged_by_review", "rom_declining", "no_session_in_7_days",
                "low_adherence", "no_sessions_in_30_days"]


def _today():
    return datetime.now(timezone.utc).date()


def _iso(value):
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.isoformat()
    return str(value)


def last_synced(db, patient_id: int):
    device_seen = db.query(func.max(Device.last_seen_at)).filter(
        Device.patient_id == patient_id).scalar()
    newest_session = db.query(func.max(SessionModel.date)).filter(
        SessionModel.patient_id == patient_id).scalar()
    candidates = [v for v in (_iso(device_seen), _iso(newest_session)) if v]
    return max(candidates) if candidates else None


def _latest_review_flag(db, session_id):
    try:
        from agents_integration import AgentInsight
    except Exception:                       # agent layer not installed
        return False
    try:
        row = db.query(AgentInsight).filter(AgentInsight.session_id == session_id).order_by(
            AgentInsight.id.desc()).first()
    except Exception:                       # table not created yet
        db.rollback()
        return False
    return bool(row and row.needs_attention)


def escalated_recently(db, patient_id: int, today=None) -> bool:
    """A clinician escalated (an internal note on) one of this patient's sessions in the last 30 days."""
    today = today or _today()
    since = datetime.combine(today - timedelta(days=30), datetime.min.time())
    return db.query(SessionFeedback.id).filter(
        SessionFeedback.patient_id == patient_id,
        SessionFeedback.internal.is_(True),
        SessionFeedback.created_at >= since,
    ).first() is not None


def evaluate(db, patient_id: int, today=None) -> dict:
    today = today or _today()
    since_30 = (today - timedelta(days=30)).isoformat()
    since_7 = (today - timedelta(days=7)).isoformat()

    sessions = db.query(SessionModel).filter(
        SessionModel.patient_id == patient_id,
        SessionModel.date >= since_30,
    ).order_by(SessionModel.date.desc(), SessionModel.id.desc()).all()

    presc = db.query(Prescription).filter(Prescription.patient_id == patient_id).order_by(
        Prescription.id.desc()).first()
    target_reps = presc.target_reps if presc and presc.target_reps else DEFAULT_TARGET_REPS

    reasons = []
    if not sessions:
        reasons.append("no_sessions_in_30_days")
        adherence_pct = 0
    else:
        if not any(s.date >= since_7 for s in sessions):
            reasons.append("no_session_in_7_days")
        met = sum(1 for s in sessions if s.total_reps is not None and s.total_reps >= target_reps)
        adherence_pct = round(met / len(sessions) * 100)
    if adherence_pct < 60 and sessions:
        reasons.append("low_adherence")
    elif not sessions:
        reasons.append("low_adherence")

    if len(sessions) >= 6:
        last_rom = sessions[0].mean_rom
        prev = [s.mean_rom for s in sessions[1:6] if s.mean_rom is not None]
        if last_rom is not None and prev and last_rom < (sum(prev) / len(prev)) * 0.85:
            reasons.append("rom_declining")

    if sessions and _latest_review_flag(db, sessions[0].id):
        reasons.append("flagged_by_review")
    if escalated_recently(db, patient_id, today):
        reasons.insert(0, "escalated_by_clinician")

    return {
        "needs_attention": bool(reasons),
        "attention_reasons": reasons,
        "adherence_pct": adherence_pct,
        "sessions": sessions,
        "target_reps": target_reps,
        "last_synced": last_synced(db, patient_id),
    }


def sort_key(item: dict):
    """Patients needing attention first (most serious reason first), then the
    ones not heard from longest, then by name."""
    reasons = item.get("attention_reasons") or []
    rank = min((REASON_ORDER.index(r) for r in reasons if r in REASON_ORDER), default=len(REASON_ORDER))
    return (0 if item.get("needs_attention") else 1, rank,
            item.get("last_synced") or "", (item.get("name") or "").lower())
