"""
backend/patient_accounts.py — patients control their own account.

* Password reset by email: only the patient can reset their password. A
  clinician cannot set, see or reset it. The patient's records stay attached to
  the same patient ID, so nothing is lost after a reset.
* Share code: a patient gives their physiotherapist a one-time code; entering
  it is the only way a clinician gets access to that patient.
* The patient can see which physiotherapists have access and remove them.

Tokens and codes are random, stored only as SHA-256 hashes, single use, and
expire (reset link 30 minutes, share code 24 hours).
"""
import hashlib
import logging
import re
import secrets
from datetime import datetime, timedelta

from fastapi import BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from assignments import ensure_assignment
from mailer import app_url, send_email
from models import Device, PasswordResetToken, Patient, PhysioPatient, ShareCode
from ratelimit import forgot_password_limiter, link_patient_limiter, reset_password_limiter

log = logging.getLogger("patient_accounts")

RESET_TTL = timedelta(minutes=30)
SHARE_TTL = timedelta(hours=24)
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"   # no 0/O, 1/I/L
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
FORGOT_REPLY = {
    "detail": "If that account has an email address, we have sent it a link to reset the password. "
              "The link works for 30 minutes."
}


def _now() -> datetime:
    return datetime.utcnow()          # naive UTC, like the other DateTime columns


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def normalise_email(value: str) -> str:
    email = (value or "").strip().lower()
    if len(email) > 254 or not EMAIL_RE.match(email):
        raise HTTPException(422, "Enter a valid email address")
    return email


def password_problem(password: str) -> str | None:
    if len(password) < 12:
        return "Use at least 12 characters."
    if len(password) > 128:
        return "Use at most 128 characters."
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        return "Include both letters and numbers."
    return None


def _normalise_code(value: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", (value or "").upper())


def _new_code() -> str:
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(8))


class ForgotPassword(BaseModel):
    identifier: str = Field(min_length=1, max_length=254)   # patient ID or email


class ResetPassword(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    new_password: str = Field(min_length=1, max_length=128)


class ChangeEmail(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)


class ChangePassword(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=1, max_length=128)


class LinkPatient(BaseModel):
    code: str = Field(min_length=4, max_length=20)


class DeleteAccount(BaseModel):
    password: str = Field(min_length=1, max_length=128)


def _send_reset(to: str, name: str, patient_code: str, token: str) -> None:
    link = f"{app_url()}/patient/reset-password?token={token}"
    body = (
        f"Hello {name},\n\n"
        f"Someone asked to reset the password for PhysioAI patient account {patient_code}.\n"
        f"Open this link within 30 minutes to choose a new password:\n\n{link}\n\n"
        "If you did not ask for this, ignore this email. Your password stays the same.\n\n"
        "Your physiotherapist cannot see or reset your password.\n"
    )
    try:
        send_email(to, "Reset your PhysioAI password", body)
    except Exception:   # never let a mail problem reveal whether the account exists
        log.exception("Could not send the password-reset email")


def install_patient_account_routes(app, *, get_db, current_patient, current_physio,
                                   hash_password, verify_password, find_physio, audit,
                                   patient_response, issue_token):

    # ---------------- password reset (patient only, no sign-in needed) ----------------
    @app.post("/auth/patient/forgot-password", status_code=202)
    def forgot_password(data: ForgotPassword, request: Request, background: BackgroundTasks,
                        db: Session = Depends(get_db)):
        """Always gives the same answer, so it cannot be used to find out which
        patient IDs or email addresses exist."""
        forgot_password_limiter.check(request)
        ident = data.identifier.strip()
        if "@" in ident:
            patients = db.query(Patient).filter(Patient.email == ident.lower()).all()
        else:
            patients = db.query(Patient).filter(Patient.patient_id == ident.upper()).all()
        now = _now()
        for patient in patients:
            if not patient.email or not patient.password_hash:
                continue
            db.query(PasswordResetToken).filter(
                PasswordResetToken.patient_id == patient.id,
                PasswordResetToken.used_at.is_(None)).update({"used_at": now})
            token = secrets.token_urlsafe(32)
            db.add(PasswordResetToken(patient_id=patient.id, token_hash=_hash(token),
                                      expires_at=now + RESET_TTL))
            background.add_task(_send_reset, patient.email, patient.name,
                                patient.patient_id or "", token)
        db.commit()
        return FORGOT_REPLY

    @app.post("/auth/patient/reset-password")
    def reset_password(data: ResetPassword, request: Request, db: Session = Depends(get_db)):
        client = reset_password_limiter.check(request)
        row = db.query(PasswordResetToken).filter(
            PasswordResetToken.token_hash == _hash(data.token)).first()
        now = _now()
        if row is None or row.used_at is not None or row.expires_at < now:
            reset_password_limiter.failed(client)
            raise HTTPException(400, "This reset link is not valid any more. Ask for a new one.")
        problem = password_problem(data.new_password)
        if problem:
            raise HTTPException(422, problem)
        patient = db.get(Patient, row.patient_id)
        if patient is None:
            raise HTTPException(400, "This reset link is not valid any more. Ask for a new one.")
        patient.password_hash = hash_password(data.new_password)
        patient.password_changed_at = now
        patient.token_version = (patient.token_version or 0) + 1
        db.query(PasswordResetToken).filter(
            PasswordResetToken.patient_id == patient.id,
            PasswordResetToken.used_at.is_(None)).update({"used_at": now})
        # A reset is how a patient takes back a lost or stolen account, so the
        # device keys stop working too. Each device is set up again afterwards
        # (scripts/create_device.py).
        db.query(Device).filter(
            Device.patient_id == patient.id,
            Device.revoked_at.is_(None)).update({"revoked_at": now})
        db.commit()
        return {"status": "ok", "patient_id": patient.patient_id}

    # ---------------- own account settings (signed-in patient) ----------------
    @app.put("/patient/me/email")
    def change_email(data: ChangeEmail, patient: Patient = Depends(current_patient),
                     db: Session = Depends(get_db)):
        if not verify_password(data.password, patient.password_hash):
            raise HTTPException(403, "Your password is not correct")
        patient.email = normalise_email(data.email)
        db.commit()
        return {"email": patient.email}

    @app.put("/patient/me/password")
    def change_password(data: ChangePassword, patient: Patient = Depends(current_patient),
                        db: Session = Depends(get_db)):
        if not verify_password(data.current_password, patient.password_hash):
            raise HTTPException(403, "Your current password is not correct")
        problem = password_problem(data.new_password)
        if problem:
            raise HTTPException(422, problem)
        patient.password_hash = hash_password(data.new_password)
        patient.password_changed_at = _now()
        patient.token_version = (patient.token_version or 0) + 1
        db.commit()
        # this sign-in ended too; give the patient a fresh one so they stay signed in
        return {"status": "ok", "access_token": issue_token(patient)}

    # ---------------- sharing with a physiotherapist ----------------
    @app.post("/patient/me/share-code", status_code=201)
    def make_share_code(patient: Patient = Depends(current_patient), db: Session = Depends(get_db)):
        now = _now()
        db.query(ShareCode).filter(ShareCode.patient_id == patient.id,
                                   ShareCode.used_at.is_(None)).update({"used_at": now})
        for _ in range(10):
            code = _new_code()
            if db.query(ShareCode.id).filter(ShareCode.code_hash == _hash(code)).first() is None:
                break
        expires = now + SHARE_TTL
        db.add(ShareCode(patient_id=patient.id, code_hash=_hash(code), expires_at=expires))
        db.commit()
        return {"code": f"{code[:4]}-{code[4:]}", "expires_at": expires.isoformat() + "Z"}

    @app.get("/patient/me/physios")
    def my_physios(patient: Patient = Depends(current_patient), db: Session = Depends(get_db)):
        rows = db.query(PhysioPatient).filter(PhysioPatient.patient_id == patient.id).all()
        out = []
        for row in rows:
            account = find_physio(db, row.physio_id)
            out.append({
                "id": str(row.physio_id),
                "name": account["name"] if account else str(row.physio_id),
                "specialty": account.get("specialty") if account else None,
                "linked_at": row.assigned_at.isoformat() + "Z" if row.assigned_at else None,
            })
        return out

    @app.delete("/patient/me/physios/{physio_id}", status_code=204)
    def remove_physio(physio_id: str, patient: Patient = Depends(current_patient),
                      db: Session = Depends(get_db)):
        removed = db.query(PhysioPatient).filter(
            PhysioPatient.patient_id == patient.id,
            PhysioPatient.physio_id == physio_id.upper()).delete()
        db.commit()
        if not removed:
            raise HTTPException(404, "That physiotherapist does not have access")

    @app.post("/patient/me/delete", status_code=204)
    def delete_my_account(data: DeleteAccount, patient: Patient = Depends(current_patient),
                          db: Session = Depends(get_db)):
        """Only the patient can delete their account and everything recorded about them."""
        from patient_delete import delete_patient_files, delete_patient_records
        if not verify_password(data.password, patient.password_hash):
            raise HTTPException(403, "Your password is not correct")
        pid = patient.id
        db.query(PasswordResetToken).filter(PasswordResetToken.patient_id == pid).delete()
        db.query(ShareCode).filter(ShareCode.patient_id == pid).delete()
        delete_patient_records(db, patient)
        db.commit()
        delete_patient_files(pid)

    @app.delete("/api/patients/{patient_id}/link", status_code=204)
    def unlink_patient(patient_id: int, db: Session = Depends(get_db),
                       physio=Depends(current_physio)):
        """A clinician takes a patient off their own list. The patient's account and
        records are untouched; only the patient can delete those."""
        removed = db.query(PhysioPatient).filter(
            PhysioPatient.patient_id == patient_id,
            PhysioPatient.physio_id == str(physio["id"])).delete()
        db.commit()
        if not removed:
            raise HTTPException(404, "This patient is not on your list")
        audit(db, physio_id=physio["id"], action="unlink_patient", patient_id=patient_id)

    @app.post("/api/patients/link")
    def link_patient(data: LinkPatient, request: Request, db: Session = Depends(get_db),
                     physio=Depends(current_physio)):
        """The only way a clinician gets access to a patient: the patient's code."""
        client = link_patient_limiter.check(request)
        row = db.query(ShareCode).filter(
            ShareCode.code_hash == _hash(_normalise_code(data.code))).first()
        now = _now()
        if row is None or row.used_at is not None or row.expires_at < now:
            link_patient_limiter.failed(client)
            raise HTTPException(400, "That code is not valid. Ask the patient for a new one.")
        patient = db.get(Patient, row.patient_id)
        if patient is None:
            raise HTTPException(400, "That code is not valid. Ask the patient for a new one.")
        row.used_at = now
        row.used_by = physio["id"]
        ensure_assignment(db, physio["id"], patient.id)
        db.commit()
        audit(db, physio_id=physio["id"], action="link_patient", patient_id=patient.id)
        return {"id": patient.id, "patient_id": patient.patient_id, "name": patient.name}
