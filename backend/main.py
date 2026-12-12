import os
import json
from contextlib import asynccontextmanager
from ai_adapter import adapter
import secrets


from dotenv import load_dotenv
load_dotenv()

from datetime import datetime, timedelta, timezone
from typing import Optional, Literal
from sync import router as sync_router

from argon2 import PasswordHasher
from argon2.exceptions import (
    VerifyMismatchError,
    VerificationError,
    InvalidHashError,
)

from fastapi import (
    FastAPI,
    WebSocket,
    Depends,
    HTTPException,
    Query,
    status,
)

from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import (
    OAuth2PasswordBearer,
    OAuth2PasswordRequestForm,
    HTTPBearer,
    HTTPAuthorizationCredentials,
)

from fastapi import BackgroundTasks
from agents_integration import router as agents_router, ensure_agent_tables

from jose import JWTError, jwt
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from pydantic import BaseModel, Field

from database import get_db, engine
from prescription_versions import ensure_prescription_version_columns
from models import (
    Base,
    Patient,
    Prescription,
    Session as SessionModel,
    Rep,
    Fault,
    PhysioPatient,
    AuditLog,
    SessionFeedback,
)


# ============================================================
# DATABASE
# ============================================================

# Creates missing tables, but does NOT migrate existing tables.
# The password_hash column was added through PostgreSQL.
Base.metadata.create_all(bind=engine)
ensure_prescription_version_columns(engine)   # adds the version columns to older databases


# ============================================================
# CONFIGURATION
# ============================================================

# Explicit local configuration; missing credentials fail closed.
SECRET_KEY = os.getenv("CLINICIAN_JWT_SECRET")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 480

# Separate signing key for new patient authentication.
PATIENT_JWT_SECRET = os.getenv("PATIENT_JWT_SECRET")
PATIENT_TOKEN_EXPIRE_MINUTES = 60

password_hasher = PasswordHasher()

@asynccontextmanager
async def lifespan(app):
    yield
    adapter.shutdown()


app = FastAPI(
    lifespan=lifespan,
    title="PhysioTrack API",
    version="1.1-dev",
)

app.include_router(sync_router)
app.include_router(agents_router)
ensure_agent_tables()

app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv(
        "CORS_ORIGINS",
        "http://localhost:5173,http://localhost:5174,http://127.0.0.1:5173,http://127.0.0.1:5174,http://localhost:3000",
    ).split(','),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ============================================================
# SECURITY HEADERS
# Added after CORS so they are applied to every HTTP response.
# ============================================================

_DOC_PATHS = ("/docs", "/redoc", "/openapi.json")


@app.middleware("http")
async def add_security_headers(request, call_next):
    response = await call_next(request)
    h = response.headers

    h["X-Content-Type-Options"] = "nosniff"          # no guessing file types
    h["X-Frame-Options"] = "DENY"                    # cannot be shown inside another site
    h["Referrer-Policy"] = "no-referrer"             # do not leak page addresses
    # The exercise page needs the camera; everything else is switched off.
    h["Permissions-Policy"] = "camera=(self), microphone=(), geolocation=()"

    if not request.url.path.startswith(_DOC_PATHS):
        # The API only returns data, never pages, so lock everything down.
        h["Content-Security-Policy"] = (
            "default-src 'none'; frame-ancestors 'none'"
        )

    # Health data must not be kept in shared caches or the back button.
    if request.url.path.startswith(("/api/", "/auth/", "/patient/")):
        h.setdefault("Cache-Control", "no-store")

    # Tell browsers to use HTTPS only when we really are on HTTPS
    # (Caddy sets X-Forwarded-Proto).
    if (
        request.url.scheme == "https"
        or request.headers.get("x-forwarded-proto") == "https"
    ):
        h["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"

    return response


# ============================================================
# EXISTING CLINICIAN AUTHENTICATION
# ============================================================

oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl="auth/login"
)


# Local demo accounts are explicitly configured; passwords are Argon2 hashes.
PHYSIO_ACCOUNTS = {}
if os.getenv("CLINICIAN_PASSWORD_HASH"):
    account_id = os.getenv("CLINICIAN_ID", "DR001").upper()
    PHYSIO_ACCOUNTS[account_id] = {
        "id": account_id,
        "name": os.getenv("CLINICIAN_NAME", "Demo Clinician"),
        "specialty": "Physiotherapy demo",
        "password_hash": os.environ["CLINICIAN_PASSWORD_HASH"],
    }


def require_clinician_config():
    if not SECRET_KEY or len(SECRET_KEY) < 32 or not PHYSIO_ACCOUNTS:
        raise HTTPException(503, "Clinician authentication is not configured")
    return SECRET_KEY


def public_physio(account):
    return {key: account[key] for key in ("id", "name", "specialty")}


def create_access_token(
    data: dict,
    expires_delta: Optional[timedelta] = None,
):
    require_clinician_config()
    to_encode = {**data, "role": "clinician"}

    expire = datetime.now(timezone.utc) + (
        expires_delta or timedelta(minutes=15)
    )

    to_encode.update({"exp": expire})

    return jwt.encode(
        to_encode,
        SECRET_KEY,
        algorithm=ALGORITHM,
    )


def get_current_physio(
    token: str = Depends(oauth2_scheme),
):
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )

    require_clinician_config()
    try:
        payload = jwt.decode(
            token,
            SECRET_KEY,
            algorithms=[ALGORITHM],
            options={"require_exp": True, "require_sub": True},
        )

        physio_id = payload.get("sub")

        if (
            payload.get("role") != "clinician"
            or physio_id is None
            or physio_id not in PHYSIO_ACCOUNTS
        ):
            raise credentials_exception

        return PHYSIO_ACCOUNTS[physio_id]

    except JWTError:
        raise credentials_exception


@app.post("/auth/login")
def login(
    form_data: OAuth2PasswordRequestForm = Depends(),
):
    require_clinician_config()
    physio = PHYSIO_ACCOUNTS.get(
        form_data.username.upper()
    )

    if (
        not physio
        or not verify_patient_password(
            form_data.password,
            physio["password_hash"],
        )
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect ID or password",
        )

    token = create_access_token(
        data={"sub": physio["id"]},
        expires_delta=timedelta(
            minutes=ACCESS_TOKEN_EXPIRE_MINUTES
        ),
    )

    return {
        "access_token": token,
        "token_type": "bearer",
        "physio": {
            "id": physio["id"],
            "name": physio["name"],
            "specialty": physio["specialty"],
        },
    }


@app.get("/auth/me")
def get_me(
    current=Depends(get_current_physio),
):
    return public_physio(current)


# ============================================================
# NEW PATIENT AUTHENTICATION HELPERS
# ============================================================

patient_bearer = HTTPBearer(auto_error=False)


class SecurePatientRegistration(BaseModel):
    name: str = Field(min_length=1, max_length=150)
    password: str = Field(min_length=12, max_length=128)


class SecurePatientLogin(BaseModel):
    patient_id: str = Field(min_length=1, max_length=32)
    password: str = Field(min_length=1, max_length=128)


def require_patient_secret():
    if (
        not PATIENT_JWT_SECRET
        or len(PATIENT_JWT_SECRET) < 32
    ):
        raise HTTPException(
            status_code=503,
            detail=(
                "Patient authentication is not configured. "
                "Set PATIENT_JWT_SECRET."
            ),
        )

    return PATIENT_JWT_SECRET


def hash_patient_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_patient_password(
    password: str,
    stored_hash: str | None,
) -> bool:
    if not stored_hash:
        return False

    try:
        return password_hasher.verify(
            stored_hash,
            password,
        )
    except (
        VerifyMismatchError,
        VerificationError,
        InvalidHashError,
    ):
        return False


def create_patient_access_token(
    patient: Patient,
) -> str:
    signing_secret = require_patient_secret()

    expires = datetime.now(timezone.utc) + timedelta(
        minutes=PATIENT_TOKEN_EXPIRE_MINUTES
    )

    claims = {
        "sub": str(patient.id),
        "role": "patient",
        "exp": expires,
    }

    return jwt.encode(
        claims,
        signing_secret,
        algorithm=ALGORITHM,
    )


def get_current_patient(
    credentials: HTTPAuthorizationCredentials | None = Depends(
        patient_bearer
    ),
    db: Session = Depends(get_db),
) -> Patient:
    unauthorized = HTTPException(
        status_code=401,
        detail="Patient authentication required",
        headers={"WWW-Authenticate": "Bearer"},
    )

    if (
        credentials is None
        or credentials.scheme.lower() != "bearer"
    ):
        raise unauthorized

    signing_secret = require_patient_secret()

    try:
        payload = jwt.decode(
            credentials.credentials,
            signing_secret,
            algorithms=[ALGORITHM],
            options={"require_exp": True, "require_sub": True},
        )

        if payload.get("role") != "patient":
            raise unauthorized

        subject = payload.get("sub")

        if (
            not isinstance(subject, str)
            or not subject.isdigit()
        ):
            raise unauthorized

        patient = db.query(Patient).filter(
            Patient.id == int(subject)
        ).first()

        if patient is None or not patient.password_hash:
            raise unauthorized

        return patient

    except JWTError:
        raise unauthorized


def latest_prescription(
    db: Session,
    patient_id: int,
):
    return db.query(Prescription).filter(
        Prescription.patient_id == patient_id
    ).order_by(
        Prescription.id.desc()
    ).first()


def add_prescription(
    db: Session,
    *,
    patient_id: int,
    exercise: str,
    target_reps: int,
    target_rom,
    prescribed_by,
):
    """Save a NEW prescription row with the next version number. Old rows are never edited."""
    newest = db.query(func.max(Prescription.version)).filter(
        Prescription.patient_id == patient_id
    ).scalar() or 0
    row = Prescription(
        patient_id=patient_id,
        exercise=exercise,
        target_reps=target_reps,
        target_rom=target_rom,
        version=newest + 1,
        prescribed_by=prescribed_by,
    )
    db.add(row)
    return row


def prescription_out(row: Prescription):
    return {
        "id": row.id,
        "version": row.version,
        "exercise": row.exercise,
        "target_reps": row.target_reps,
        "target_rom": row.target_rom,
        "prescribed_by": row.prescribed_by,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def patient_response(
    patient: Patient,
    db: Session,
):
    presc = latest_prescription(db, patient.id)

    return {
        "id": patient.id,
        "patient_id": patient.patient_id,
        "name": patient.name,
        "has_prescription": presc is not None,
        "exercise": presc.exercise if presc else None,
        "target_reps": (
            presc.target_reps
            if presc
            else None
        ),
        "prescription_version": presc.version if presc else None,
    }


# ============================================================
# NEW SECURE PATIENT REGISTRATION
# ============================================================

@app.post(
    "/patient/register-secure",
    status_code=201,
)
def patient_register_secure(
    data: SecurePatientRegistration,
    db: Session = Depends(get_db),
):
    require_patient_secret()

    name = data.name.strip()

    if not name:
        raise HTTPException(
            status_code=400,
            detail="Name is required",
        )

    password_hash = hash_patient_password(
        data.password
    )

    # Retry to handle an unlikely patient-ID collision.
    for _ in range(10):
        patient_id = (
            "PT" +
            str(secrets.randbelow(1000000)).zfill(6)
        )

        patient = Patient(
            name=name,
            patient_id=patient_id,
            password_hash=password_hash,
            notes="Secure self-registration",
        )

        try:
            db.add(patient)
            db.commit()
            db.refresh(patient)

            token = create_patient_access_token(
                patient
            )

            return {
                "access_token": token,
                "token_type": "bearer",
                "patient": patient_response(
                    patient,
                    db,
                ),
            }

        except IntegrityError:
            db.rollback()

    raise HTTPException(
        status_code=503,
        detail="Could not generate patient ID",
    )


# ============================================================
# NEW SECURE PATIENT LOGIN
# ============================================================

@app.post("/patient/login-secure")
def patient_login_secure(
    data: SecurePatientLogin,
    db: Session = Depends(get_db),
):
    require_patient_secret()

    patient_id = data.patient_id.strip().upper()

    patient = db.query(Patient).filter(
        Patient.patient_id == patient_id
    ).first()

    if (
        patient is None
        or not verify_patient_password(
            data.password,
            patient.password_hash,
        )
    ):
        # Same error for unknown ID and wrong password.
        raise HTTPException(
            status_code=401,
            detail="Incorrect patient ID or password",
        )

    token = create_patient_access_token(
        patient
    )

    return {
        "access_token": token,
        "token_type": "bearer",
        "patient": patient_response(
            patient,
            db,
        ),
    }


# ============================================================
# PROTECTED PATIENT PROFILE
# ============================================================

@app.get("/patient/me")
def patient_me(
    patient: Patient = Depends(get_current_patient),
    db: Session = Depends(get_db),
):
    return patient_response(patient, db)


# ============================================================
# PROTECTED PATIENT SESSION HISTORY
# ============================================================

def measurement_provenance(session):
    try:
        raw = json.loads(session.raw_json or '{}')
        source = raw.get('source', {})
        prescription = raw.get('prescription') or {}
        practice = bool(isinstance(prescription, dict) and prescription.get('self_selected'))
        if isinstance(source, dict) and source.get('pipeline') == 'research_pipeline':
            return {'measurement_source': 'research_pipeline', 'side': raw.get('side'),
                    'clinically_validated': False, 'practice': practice}
    except (ValueError, TypeError, AttributeError):
        pass
    return {'measurement_source': 'legacy_unverified', 'side': None, 'clinically_validated': False, 'practice': False}


@app.get("/patient/me/last-session")
def patient_my_last_session(
    patient: Patient = Depends(get_current_patient),
    db: Session = Depends(get_db),
):
    last = db.query(SessionModel).filter(
        SessionModel.patient_id == patient.id
    ).order_by(
        SessionModel.id.desc()
    ).first()

    if not last:
        return {
            "total_reps": 0,
            "mean_rom": None,
            "date": None,
        }

    return {
        "total_reps": last.total_reps,
        "mean_rom": last.mean_rom,
        "date": last.date,
        **measurement_provenance(last),
    }


# ============================================================
# EXISTING CLINICIAN PATIENT MANAGEMENT
# ============================================================

@app.get("/api/patients")
def list_patients(
    db: Session = Depends(get_db),
    _=Depends(get_current_physio),
):
    patients = db.query(Patient).all()

    result = []

    for p in patients:
        last = db.query(SessionModel).filter(
            SessionModel.patient_id == p.id
        ).order_by(
            SessionModel.id.desc()
        ).first()

        presc = latest_prescription(db, p.id)

        result.append({
            "id": p.id,
            "patient_id": p.patient_id,
            "name": p.name,
            "dob": p.dob,
            "notes": p.notes,
            "last_session": (
                last.date if last else None
            ),
            "last_rom": (
                last.mean_rom if last else None
            ),
            "total_sessions": (
                db.query(SessionModel).filter(
                    SessionModel.patient_id == p.id
                ).count()
            ),
            "prescription": {
                "exercise": presc.exercise,
                "target_reps": presc.target_reps,
                "target_rom": presc.target_rom,
            } if presc else None,
        })

    return result


@app.post("/api/patients")
def create_patient(
    data: dict,
    db: Session = Depends(get_db),
    _=Depends(get_current_physio),
):
    p = Patient(
        name=data["name"],
        dob=data.get("dob"),
        notes=data.get("notes"),
    )

    db.add(p)
    db.commit()
    db.refresh(p)

    return {
        "id": p.id,
        "name": p.name,
    }


@app.get("/api/patients/{patient_id}/sessions")
def get_sessions(
    patient_id: int,
    db: Session = Depends(get_db),
    _=Depends(get_current_physio),
):
    sessions = db.query(SessionModel).filter(
        SessionModel.patient_id == patient_id
    ).order_by(
        SessionModel.id.desc()
    ).all()

    feedback_counts = {}
    for (sid,) in db.query(SessionFeedback.session_id).filter(
        SessionFeedback.patient_id == patient_id
    ).all():
        feedback_counts[sid] = feedback_counts.get(sid, 0) + 1

    return [
        {
            "id": s.id,
            "exercise": s.exercise,
            "total_reps": s.total_reps,
            "mean_rom": s.mean_rom,
            "mean_quality": s.mean_quality,
            "date": s.date,
            "feedback_count": feedback_counts.get(s.id, 0),
            **measurement_provenance(s),
        }
        for s in sessions
    ]


@app.get("/api/sessions/{session_id}/reps")
def get_reps(
    session_id: int,
    db: Session = Depends(get_db),
    _=Depends(get_current_physio),
):
    reps = db.query(Rep).filter(
        Rep.session_id == session_id
    ).all()

    result = []

    for r in reps:
        faults = db.query(Fault).filter(
            Fault.rep_id == r.id
        ).all()

        result.append({
            "rep_number": r.rep_number,
            "max_angle": r.max_angle,
            "min_angle": r.min_angle,
            "rom": r.rom,
            "duration_s": r.duration_s,
            "quality_score": r.quality_score,
            "faults": [
                f.fault_text for f in faults
            ],
        })

    return result


# ============================================================
# SESSION UPLOAD — CLOSED UNTIL TRUSTED INFERENCE IS VERIFIED
# ============================================================

@app.post("/api/sessions")
def upload_session(_=Depends(get_current_patient)):
    # Only a trusted, tested inference adapter may write measurements.
    raise HTTPException(503, "Direct measurement uploads are disabled. Only server AI sessions can save research results.")


# ============================================================
# EXISTING PRESCRIPTION MANAGEMENT
# ============================================================

class PrescriptionInput(BaseModel):
    patient_id: int = Field(gt=0)
    exercise: Literal["elbow_flexion", "shoulder_abduction"]
    target_reps: int = Field(ge=1, le=50)
    target_rom: float | None = Field(default=None, ge=0, le=180)


@app.post("/api/prescriptions")
def set_prescription(
    data: PrescriptionInput,
    db: Session = Depends(get_db),
    physio=Depends(get_current_physio),
):
    if db.get(Patient, data.patient_id) is None:
        raise HTTPException(404, "Patient not found")
    row = add_prescription(
        db,
        patient_id=data.patient_id,
        exercise=data.exercise,
        target_reps=data.target_reps,
        target_rom=data.target_rom,
        prescribed_by=physio["id"],
    )
    audit(db, physio_id=physio["id"], action="set_prescription",
          patient_id=data.patient_id, detail=f"version={row.version}")
    db.commit()

    return {"status": "ok", "version": row.version}


@app.get("/api/patients/{patient_id}/prescriptions")
def prescription_history(
    patient_id: int,
    db: Session = Depends(get_db),
    physio=Depends(get_current_physio),
):
    """Every version of this patient's prescription, newest first."""
    if db.get(Patient, patient_id) is None:
        raise HTTPException(404, "Patient not found")
    rows = db.query(Prescription).filter(
        Prescription.patient_id == patient_id
    ).order_by(Prescription.version.desc(), Prescription.id.desc()).all()
    audit(db, physio_id=physio["id"], action="view_prescriptions", patient_id=patient_id)
    return {"patient_id": patient_id, "prescriptions": [prescription_out(r) for r in rows]}


@app.get("/patient/me/prescription")
def my_prescription(
    have_version: Optional[int] = Query(default=None, ge=0, le=100000),
    db: Session = Depends(get_db),
    patient: Patient = Depends(get_current_patient),
):
    """
    The patient's current prescription. The device says which version it has
    (have_version). If that is not the server's version, update_needed is true.
    The server's version always wins: a device never keeps a different one.
    """
    current = latest_prescription(db, patient.id)
    server_version = current.version if current else None
    return {
        "prescription": prescription_out(current) if current else None,
        "version": server_version,
        "client_version": have_version,
        "update_needed": have_version != server_version,
    }


 
# ============================================================
# LEGACY ACQUISITION ROUTES — DISABLED
# The browser AI uses authenticated routes in ai_routes.py.
# ============================================================

@app.websocket("/ws/live/{patient_id}")
async def ws_live(ws: WebSocket, patient_id: int):
    await ws.close(
        code=1008,
        reason="Legacy WebSocket unavailable"
    )


@app.post("/api/live_frame")
def push_frame(_=Depends(get_current_patient)):
    raise HTTPException(
        503,
        "Legacy live frame uploads are disabled"
    )


@app.post("/api/seed")
def seed(_=Depends(get_current_physio)):
    raise HTTPException(
        410,
        "Register fictional patients through the patient portal"
    )


@app.get("/patient/{patient_id}/last-session")
def patient_last_session(
    patient_id: int,
    patient: Patient = Depends(get_current_patient),
    db: Session = Depends(get_db),
):
    if patient_id != patient.id:
        raise HTTPException(
            403,
            "Cannot access another patient's records"
        )
    return patient_my_last_session(patient, db)


@app.get("/api/session-status/{patient_id}")
def session_status(
    patient_id: int,
    patient: Patient = Depends(get_current_patient),
):
    if patient_id != patient.id:
        raise HTTPException(
            403,
            "Cannot access another patient's records"
        )
    return {
        "running": False,
        "available": False,
    }


@app.get("/patient/me/ai-status")
def ai_status(_=Depends(get_current_patient)):
    return adapter.status()



def audit(
    db: Session,
    physio_id: str,
    action: str,
    patient_id: int = None,
    detail: str = None,
):
    """Record one audit log entry. Call this on every doctor view/export."""
    entry = AuditLog(
        physio_id=physio_id,
        action=action,
        patient_id=patient_id,
        detail=detail,
    )
    db.add(entry)
    db.commit()


# ============================================================
# WEEK 6 — NEEDS ATTENTION + LAST SYNCED API
# ============================================================

@app.get("/api/patients/{patient_id}/summary")
def patient_summary(
    patient_id: int,
    db: Session = Depends(get_db),
    physio=Depends(get_current_physio),
):
    """
    Returns the last 30 days of sessions, adherence score,
    and a needs_attention flag for this patient.
    Also writes an audit log entry.
    """
    from datetime import date
    import json

    patient = db.query(Patient).filter(
        Patient.id == patient_id
    ).first()

    if patient is None:
        raise HTTPException(status_code=404, detail="Patient not found")

    # Audit: doctor viewed this patient
    audit(
        db,
        physio_id=physio["id"],
        action="view_patient",
        patient_id=patient_id,
    )

    # Last 30 days of sessions
    thirty_days_ago = (
        datetime.now(timezone.utc).date() -
        timedelta(days=30)
    ).isoformat()

    sessions = db.query(SessionModel).filter(
        SessionModel.patient_id == patient_id,
        SessionModel.date >= thirty_days_ago,
    ).order_by(SessionModel.date.desc()).all()

    presc = latest_prescription(db, patient_id)
    target_reps = presc.target_reps if presc else 10

    # Adherence: percentage of sessions where total_reps >= target
    if sessions:
        met = sum(
            1 for s in sessions
            if s.total_reps is not None and s.total_reps >= target_reps
        )
        adherence_pct = round(met / len(sessions) * 100)
    else:
        adherence_pct = 0

    # Last synced
    last_session = sessions[0] if sessions else None

    # Needs attention rules:
    # 1. No session in the last 7 days
    # 2. Adherence below 60%
    # 3. Mean ROM dropping (last session ROM < average of previous 5)
    needs_attention = False
    attention_reasons = []

    if not sessions:
        needs_attention = True
        attention_reasons.append("no_sessions_in_30_days")
    else:
        seven_days_ago = (
            datetime.now(timezone.utc).date() -
            timedelta(days=7)
        ).isoformat()
        recent = [s for s in sessions if s.date >= seven_days_ago]
        if not recent:
            needs_attention = True
            attention_reasons.append("no_session_in_7_days")

    if adherence_pct < 60:
        needs_attention = True
        attention_reasons.append("low_adherence")

    if len(sessions) >= 6:
        last_rom = sessions[0].mean_rom
        prev_roms = [
            s.mean_rom for s in sessions[1:6]
            if s.mean_rom is not None
        ]
        if last_rom is not None and prev_roms:
            avg_prev = sum(prev_roms) / len(prev_roms)
            if last_rom < avg_prev * 0.85:   # ROM dropped >15%
                needs_attention = True
                attention_reasons.append("rom_declining")

    return {
        "patient_id": patient_id,
        "name": patient.name,
        "needs_attention": needs_attention,
        "attention_reasons": attention_reasons,
        "adherence_pct": adherence_pct,
        "sessions_last_30_days": len(sessions),
        "last_synced": last_session.date if last_session else None,
        "last_rom": last_session.mean_rom if last_session else None,
        "sessions": [
            {
                "id": s.id,
                "date": s.date,
                "total_reps": s.total_reps,
                "mean_rom": s.mean_rom,
                "mean_quality": s.mean_quality,
            }
            for s in sessions
        ],
    }


@app.get("/api/patients/needs-attention")
def patients_needing_attention(
    db: Session = Depends(get_db),
    physio=Depends(get_current_physio),
):
    """
    Returns all patients assigned to this physio
    who currently need attention.
    """
    # Get patients assigned to this physio
    assignments = db.query(PhysioPatient).filter(
        PhysioPatient.physio_id == physio["id"],
    ).all()

    result = []
    for a in assignments:
        patient = db.query(Patient).filter(
            Patient.id == a.patient_id
        ).first()
        if patient is None:
            continue

        last = db.query(SessionModel).filter(
            SessionModel.patient_id == a.patient_id
        ).order_by(SessionModel.date.desc()).first()

        seven_days_ago = (
            datetime.now(timezone.utc).date() -
            timedelta(days=7)
        ).isoformat()

        needs_attention = (
            last is None or
            last.date < seven_days_ago
        )

        if needs_attention:
            result.append({
                "patient_id": patient.id,
                "name": patient.name,
                "last_synced": last.date if last else None,
                "reason": (
                    "no_sessions_ever" if last is None
                    else "no_session_in_7_days"
                ),
            })

    return result


@app.get("/api/sessions/{session_id}/reps-audited")
def get_reps_audited(
    session_id: int,
    db: Session = Depends(get_db),
    physio=Depends(get_current_physio),
):
    """
    Same as get_reps but writes an audit log entry.
    Use this endpoint from the doctor dashboard.
    """
    session = db.query(SessionModel).filter(
        SessionModel.id == session_id
    ).first()

    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")

    # Audit: doctor viewed this session's reps
    audit(
        db,
        physio_id=physio["id"],
        action="view_session",
        patient_id=session.patient_id,
        detail=f"session_id={session_id}",
    )

    reps = db.query(Rep).filter(
        Rep.session_id == session_id
    ).all()

    result = []
    for r in reps:
        faults = db.query(Fault).filter(
            Fault.rep_id == r.id
        ).all()
        result.append({
            "rep_number": r.rep_number,
            "max_angle": r.max_angle,
            "min_angle": r.min_angle,
            "rom": r.rom,
            "duration_s": r.duration_s,
            "quality_score": r.quality_score,
            "faults": [f.fault_text for f in faults],
        })

    return result


@app.get("/api/audit-log")
def get_audit_log(
    patient_id: int = None,
    limit: int = 100,
    db: Session = Depends(get_db),
    physio=Depends(get_current_physio),
):
    """
    Returns audit log entries for this physio.
    Optionally filter by patient_id.
    """
    query = db.query(AuditLog).filter(
        AuditLog.physio_id == physio["id"]
    )

    if patient_id is not None:
        query = query.filter(
            AuditLog.patient_id == patient_id
        )

    entries = query.order_by(
        AuditLog.created_at.desc()
    ).limit(limit).all()

    return [
        {
            "id": e.id,
            "action": e.action,
            "patient_id": e.patient_id,
            "detail": e.detail,
            "created_at": e.created_at.isoformat(),
        }
        for e in entries
    ]
# ============================================================
# CLINICIAN FEEDBACK ON SESSIONS + FAULT SUMMARY
# ============================================================

class FeedbackInput(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    next_target_reps: int | None = Field(default=None, ge=1, le=50)


def feedback_response(f: SessionFeedback):
    return {
        "id": f.id,
        "session_id": f.session_id,
        "physio_id": f.physio_id,
        "message": f.message,
        "next_target_reps": f.next_target_reps,
        "created_at": f.created_at.isoformat() if f.created_at else None,
    }


@app.get("/api/sessions/{session_id}/feedback")
def list_session_feedback(
    session_id: int,
    db: Session = Depends(get_db),
    _=Depends(get_current_physio),
):
    rows = db.query(SessionFeedback).filter(
        SessionFeedback.session_id == session_id
    ).order_by(SessionFeedback.id.desc()).all()
    return [feedback_response(f) for f in rows]


@app.post("/api/sessions/{session_id}/feedback", status_code=201)
def add_session_feedback(
    session_id: int,
    data: FeedbackInput,
    db: Session = Depends(get_db),
    physio=Depends(get_current_physio),
):
    session = db.get(SessionModel, session_id)
    if session is None:
        raise HTTPException(404, "Session not found")
    message = data.message.strip()
    if not message:
        raise HTTPException(422, "Feedback cannot be empty")

    row = SessionFeedback(
        session_id=session.id,
        patient_id=session.patient_id,
        physio_id=physio["id"],
        message=message,
        next_target_reps=data.next_target_reps,
    )
    db.add(row)

    # "Do N reps next time" becomes the patient's new prescription.
    if data.next_target_reps is not None:
        current = latest_prescription(db, session.patient_id)
        exercise = session.exercise if session.exercise in ("elbow_flexion", "shoulder_abduction") else (
            current.exercise if current else "elbow_flexion")
        add_prescription(
            db,
            patient_id=session.patient_id,
            exercise=exercise,
            target_reps=data.next_target_reps,
            target_rom=current.target_rom if current else None,
            prescribed_by=physio["id"],
        )

    db.add(AuditLog(physio_id=physio["id"], action="add_feedback",
                    patient_id=session.patient_id, detail=f"session_id={session.id}"))
    db.commit()
    db.refresh(row)
    return feedback_response(row)


@app.get("/patient/me/feedback")
def patient_my_feedback(
    patient: Patient = Depends(get_current_patient),
    db: Session = Depends(get_db),
):
    """Latest physiotherapist feedback for the logged-in patient."""
    f = db.query(SessionFeedback).filter(
        SessionFeedback.patient_id == patient.id
    ).order_by(SessionFeedback.id.desc()).first()
    if f is None:
        return {"feedback": None}
    s = db.get(SessionModel, f.session_id)
    return {
        "feedback": {
            **feedback_response(f),
            "session": {
                "date": s.date,
                "exercise": s.exercise,
                "total_reps": s.total_reps,
                "mean_rom": s.mean_rom,
            } if s else None,
        }
    }


@app.get("/api/patients/{patient_id}/fault-counts")
def patient_fault_counts(
    patient_id: int,
    db: Session = Depends(get_db),
    _=Depends(get_current_physio),
):
    """How often each posture/form fault appeared across all sessions."""
    rows = db.query(Fault.fault_text).join(Rep, Fault.rep_id == Rep.id).join(
        SessionModel, Rep.session_id == SessionModel.id
    ).filter(SessionModel.patient_id == patient_id).all()
    counts = {}
    for (text,) in rows:
        if text:
            counts[text] = counts.get(text, 0) + 1
    return [{"fault": k, "count": v} for k, v in sorted(counts.items(), key=lambda kv: -kv[1])]


from ai_routes import install_ai_routes
install_ai_routes(app, get_current_patient, get_current_physio, get_db, latest_prescription)

from doctor_routes import install_doctor_routes
install_doctor_routes(app, get_current_physio, get_db, latest_prescription, audit)
