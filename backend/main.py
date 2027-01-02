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
    Request,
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
from agents_integration import (
    AgentInsight, router as agents_router, ensure_agent_tables, install_patient_coaching_route,
)

from jose import JWTError, jwt
from sqlalchemy import func, text as sql_text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from pydantic import BaseModel, Field

from database import get_db, engine, SessionLocal
from prescription_versions import ensure_prescription_version_columns
from assignments import (
    is_assigned,
    ensure_assignment,
    assigned_patient_ids,
    fix_physio_id_column,
)
import attention
from ratelimit import password_login_limiter, clinician_signup_limiter, patient_signup_limiter
from patient_accounts import normalise_email, install_patient_account_routes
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
    Physio,
)


# ============================================================
# DATABASE
# ============================================================

# Creates missing tables, but does NOT migrate existing tables.
# The password_hash column was added through PostgreSQL.
Base.metadata.create_all(bind=engine)
ensure_prescription_version_columns(engine)   # adds the version columns to older databases
fix_physio_id_column(engine)                  # physio_patient.physio_id -> string clinician id
from schema_upgrade import add_missing_columns as _add_missing_columns  # noqa: E402
_added_columns = _add_missing_columns(engine, Base.metadata)   # new columns on older databases (see schema_upgrade.py)
if "session_feedback.internal" in _added_columns:
    # Before this column existed, "Escalate" saved its note as normal feedback, which the
    # patient could see. Mark those old notes as clinician-only, once.
    with engine.begin() as _conn:
        _conn.execute(sql_text("UPDATE session_feedback SET internal = :yes "
                           "WHERE message LIKE 'Escalated for follow-up%'"), {"yes": True})
# No assignment backfill at start-up: access comes only from the patient's share
# code. Re-assigning every clinician who once prescribed would give back access a
# patient had removed (DELETE /patient/me/physios/{id}) each time the server restarts.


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
        "http://localhost:8080,http://127.0.0.1:8080,http://localhost:5173,http://localhost:5174,http://127.0.0.1:5173,http://127.0.0.1:5174,http://localhost:3000",
    ).replace(" ", "").split(','),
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
    # Accounts can now come from web sign-up (physios table), so only the
    # signing secret is required. The .env account (CLINICIAN_ID) is optional.
    if not SECRET_KEY or len(SECRET_KEY) < 32:
        raise HTTPException(503, "Clinician authentication is not configured")
    return SECRET_KEY


def find_physio(db, physio_id):
    """The clinician account for an ID: the .env account first, then web sign-ups."""
    key = str(physio_id or "").strip().upper()
    if not key:
        return None
    if key in PHYSIO_ACCOUNTS:
        return PHYSIO_ACCOUNTS[key]
    row = db.query(Physio).filter(Physio.physio_id == key).first()
    if row is None:
        return None
    return {
        "id": row.physio_id,
        "name": row.name,
        "specialty": row.specialty or "Physiotherapy",
        "password_hash": row.password_hash,
    }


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
    db: Session = Depends(get_db),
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

        if payload.get("role") != "clinician" or physio_id is None:
            raise credentials_exception

        physio = find_physio(db, physio_id)
        if physio is None:
            raise credentials_exception
        return physio

    except JWTError:
        raise credentials_exception


@app.post("/auth/login")
def login(
    request: Request,
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
):
    require_clinician_config()
    client = password_login_limiter.check(request)
    physio = find_physio(db, form_data.username)

    if (
        not physio
        or not verify_patient_password(
            form_data.password,
            physio["password_hash"],
        )
    ):
        password_login_limiter.failed(client)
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


class ClinicianRegistration(BaseModel):
    name: str = Field(min_length=1, max_length=150)
    password: str = Field(min_length=12, max_length=128)
    specialty: Optional[str] = Field(default=None, max_length=150)


@app.post("/auth/register", status_code=201)
def register_clinician(
    request: Request,
    data: ClinicianRegistration,
    db: Session = Depends(get_db),
):
    """Open clinician sign-up: anyone who reaches the site can create an account.
    Each account gets a new ID (DR + 6 digits), shown once and used to sign in."""
    require_clinician_config()
    clinician_signup_limiter.check(request)
    name = data.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Name is required")
    specialty = (data.specialty or "").strip() or "Physiotherapy"
    password_hash = hash_patient_password(data.password)

    # Retry to handle an unlikely ID collision.
    for _ in range(10):
        physio_id = "DR" + str(secrets.randbelow(1000000)).zfill(6)
        if physio_id in PHYSIO_ACCOUNTS:
            continue
        row = Physio(
            physio_id=physio_id,
            name=name,
            specialty=specialty,
            password_hash=password_hash,
        )
        db.add(row)
        try:
            db.commit()
            break
        except IntegrityError:
            db.rollback()
    else:
        raise HTTPException(status_code=500, detail="Could not create an account ID. Please try again.")

    token = create_access_token(
        data={"sub": physio_id},
        expires_delta=timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES),
    )
    return {
        "access_token": token,
        "token_type": "bearer",
        "physio": {"id": physio_id, "name": name, "specialty": specialty},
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
    # Where a password-reset link is sent. Required for new accounts.
    email: str = Field(min_length=3, max_length=254)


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
        "iat": int(datetime.now(timezone.utc).timestamp()),
        "tv": patient.token_version or 0,
    }

    return jwt.encode(
        claims,
        signing_secret,
        algorithm=ALGORITHM,
    )


def _patient_from_token(
    credentials: HTTPAuthorizationCredentials | None,
    db: Session,
    allow_device: bool,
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

        if payload.get("via") == "device":
            # A device token (from /api/device/login) only works on the routes a
            # device needs. It cannot change the account, make share codes or
            # read the record, so a stolen device key cannot hand the record to
            # anyone. Devices are cut off by revoking them (a password reset does).
            if not allow_device:
                raise HTTPException(403, "A device sign-in cannot use this page. Sign in with your password.")
        # A password reset or change ends every browser sign-in made before it.
        elif int(payload.get("tv") or 0) != (patient.token_version or 0):
            raise unauthorized

        return patient

    except JWTError:
        raise unauthorized


def get_current_patient(
    credentials: HTTPAuthorizationCredentials | None = Depends(patient_bearer),
    db: Session = Depends(get_db),
) -> Patient:
    """A patient signed in with their password (browser token)."""
    return _patient_from_token(credentials, db, allow_device=False)


def get_patient_or_device(
    credentials: HTTPAuthorizationCredentials | None = Depends(patient_bearer),
    db: Session = Depends(get_db),
) -> Patient:
    """Also accepts a registered device's token. Only for what a device needs:
    its prescription and its live-channel ticket."""
    return _patient_from_token(credentials, db, allow_device=True)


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
        "email": patient.email,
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
    request: Request,
    data: SecurePatientRegistration,
    db: Session = Depends(get_db),
):
    require_patient_secret()
    patient_signup_limiter.check(request)

    name = data.name.strip()

    if not name:
        raise HTTPException(
            status_code=400,
            detail="Name is required",
        )

    email = normalise_email(data.email)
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
            email=email,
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
    request: Request,
    db: Session = Depends(get_db),
):
    require_patient_secret()
    client = password_login_limiter.check(request)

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
        password_login_limiter.failed(client)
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


@app.get("/patient/me/sessions")
def patient_my_sessions(
    limit: int = Query(default=100, ge=1, le=500),
    patient: Patient = Depends(get_current_patient),
    db: Session = Depends(get_db),
):
    """The signed-in patient's own sessions, newest first (for the progress page)."""
    sessions = db.query(SessionModel).filter(
        SessionModel.patient_id == patient.id
    ).order_by(
        SessionModel.id.desc()
    ).limit(limit).all()

    return [
        {
            "id": s.id,
            "exercise": s.exercise,
            "total_reps": s.total_reps,
            "mean_rom": s.mean_rom,
            "mean_quality": s.mean_quality,
            "date": s.date,
            **measurement_provenance(s),
        }
        for s in sessions
    ]


# ============================================================
# EXISTING CLINICIAN PATIENT MANAGEMENT
# ============================================================

@app.get("/api/patients")
def list_patients(
    db: Session = Depends(get_db),
    physio=Depends(get_current_physio),
):
    """This clinician's patients (shared with them by code), those needing attention first."""
    mine = assigned_patient_ids(db, physio["id"])
    patients = db.query(Patient).filter(Patient.id.in_(mine)).all() if mine else []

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
            "assigned_to_me": p.id in mine,
            **_attention_fields(db, p.id),
        })

    result.sort(key=attention.sort_key)
    return result


def _attention_fields(db: Session, patient_id: int) -> dict:
    a = attention.evaluate(db, patient_id)
    return {
        "needs_attention": a["needs_attention"],
        "attention_reasons": a["attention_reasons"],
        "adherence_pct": a["adherence_pct"],
        "last_synced": a["last_synced"],
    }


# Clinicians no longer create patient accounts or set passwords. A patient
# registers, then gives their physiotherapist a one-time share code
# (POST /api/patients/link in patient_accounts.py).


def require_patient_access(db: Session, physio: dict, patient_id: int) -> Patient:
    """The patient, if this clinician has been given access by the patient's share code."""
    patient = db.get(Patient, patient_id)
    if patient is None:
        raise HTTPException(404, "Patient not found")
    if not is_assigned(db, physio["id"], patient_id):
        raise HTTPException(403, "This patient has not shared their record with you")
    return patient


def require_session_access(db: Session, physio: dict, session_id: int) -> SessionModel:
    session = db.get(SessionModel, session_id)
    if session is None:
        raise HTTPException(404, "Session not found")
    require_patient_access(db, physio, session.patient_id)
    return session


@app.get("/api/patients/{patient_id}/sessions")
def get_sessions(
    patient_id: int,
    db: Session = Depends(get_db),
    physio=Depends(get_current_physio),
):
    require_patient_access(db, physio, patient_id)
    audit(db, physio_id=physio["id"], action="view_sessions", patient_id=patient_id)
    sessions = db.query(SessionModel).filter(
        SessionModel.patient_id == patient_id
    ).order_by(
        SessionModel.id.desc()
    ).all()

    feedback_counts = {}
    sent, escalated = set(), set()
    for sid, internal in db.query(SessionFeedback.session_id, SessionFeedback.internal).filter(
        SessionFeedback.patient_id == patient_id
    ).all():
        feedback_counts[sid] = feedback_counts.get(sid, 0) + 1
        (escalated if internal else sent).add(sid)

    # Latest AI insight per session (a session can be re-analysed; the newest row counts)
    insights = {}
    ids = [x.id for x in sessions]
    if ids:
        for row in db.query(AgentInsight).filter(
            AgentInsight.session_id.in_(ids)
        ).order_by(AgentInsight.id).all():
            insights[row.session_id] = row

    def review_state(sid):
        """What the clinician has done with this session. The review queue shows only 'pending'."""
        if sid in escalated:
            return "escalated"
        if sid in sent:
            return "feedback_sent"
        status = getattr(insights.get(sid), "coaching_status", None)
        if status == "approved":
            return "approved"
        if status == "needs_physio_rewrite":
            return "rejected"
        return "pending"

    return [
        {
            "id": s.id,
            "exercise": s.exercise,
            "total_reps": s.total_reps,
            "mean_rom": s.mean_rom,
            "mean_quality": s.mean_quality,
            "date": s.date,
            "feedback_count": feedback_counts.get(s.id, 0),
            "review_state": review_state(s.id),
            "needs_attention": bool(getattr(insights.get(s.id), "needs_attention", False)),
            **measurement_provenance(s),
        }
        for s in sessions
    ]


@app.get("/api/sessions/{session_id}/reps")
def get_reps(
    session_id: int,
    db: Session = Depends(get_db),
    physio=Depends(get_current_physio),
):
    session = require_session_access(db, physio, session_id)
    audit(db, physio_id=physio["id"], action="view_session",
          patient_id=session.patient_id, detail=f"session_id={session_id}")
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
    require_patient_access(db, physio, data.patient_id)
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
    require_patient_access(db, physio, patient_id)
    rows = db.query(Prescription).filter(
        Prescription.patient_id == patient_id
    ).order_by(Prescription.version.desc(), Prescription.id.desc()).all()
    audit(db, physio_id=physio["id"], action="view_prescriptions", patient_id=patient_id)
    return {"patient_id": patient_id, "prescriptions": [prescription_out(r) for r in rows]}


@app.get("/patient/me/prescription")
def my_prescription(
    have_version: Optional[int] = Query(default=None, ge=0, le=100000),
    db: Session = Depends(get_db),
    patient: Patient = Depends(get_patient_or_device),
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

# The live WebSocket (/ws/live/{patient_id}) and its tickets are in live.py.
# The old unauthenticated /api/live_frame and /api/seed routes were removed.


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
    and a needs_attention flag for this patient (rules: backend/attention.py).
    Also writes an audit log entry.
    """
    patient = require_patient_access(db, physio, patient_id)

    # Audit: doctor viewed this patient
    audit(
        db,
        physio_id=physio["id"],
        action="view_patient",
        patient_id=patient_id,
    )

    a = attention.evaluate(db, patient_id)
    sessions = a["sessions"]
    last_session = sessions[0] if sessions else None

    return {
        "patient_id": patient_id,
        "name": patient.name,
        "needs_attention": a["needs_attention"],
        "attention_reasons": a["attention_reasons"],
        "adherence_pct": a["adherence_pct"],
        "sessions_last_30_days": len(sessions),
        "last_synced": a["last_synced"],
        "last_session_date": last_session.date if last_session else None,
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
    Patients assigned to this physio who currently need attention,
    most urgent first (rules: backend/attention.py).
    """
    result = []
    for patient_id in assigned_patient_ids(db, physio["id"]):
        patient = db.get(Patient, patient_id)
        if patient is None:
            continue
        a = attention.evaluate(db, patient_id)
        if a["needs_attention"]:
            result.append({
                "patient_id": patient.id,
                "name": patient.name,
                "needs_attention": True,
                "attention_reasons": a["attention_reasons"],
                "reason": a["attention_reasons"][0],
                "last_synced": a["last_synced"],
            })
    result.sort(key=attention.sort_key)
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
    session = require_session_access(db, physio, session_id)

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
    limit: int = Query(default=100, ge=1, le=1000),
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
    # internal = a note for clinicians only (an escalation); the patient never sees it
    internal: bool = False


def feedback_response(f: SessionFeedback):
    return {
        "id": f.id,
        "session_id": f.session_id,
        "physio_id": f.physio_id,
        "message": f.message,
        "next_target_reps": f.next_target_reps,
        "internal": bool(f.internal),
        "created_at": _utc_iso(f.created_at),
    }


def _utc_iso(value):
    """Stored times are UTC without a zone; say so, so browsers show local time correctly."""
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


@app.get("/api/sessions/{session_id}/feedback")
def list_session_feedback(
    session_id: int,
    db: Session = Depends(get_db),
    physio=Depends(get_current_physio),
):
    require_session_access(db, physio, session_id)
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
    session = require_session_access(db, physio, session_id)
    message = data.message.strip()
    if not message:
        raise HTTPException(422, "Feedback cannot be empty")
    if data.internal and data.next_target_reps is not None:
        raise HTTPException(422, "An internal note cannot change the prescription")

    row = SessionFeedback(
        session_id=session.id,
        patient_id=session.patient_id,
        physio_id=physio["id"],
        message=message,
        next_target_reps=data.next_target_reps,
        internal=data.internal,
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

    db.add(AuditLog(physio_id=physio["id"], action="escalate_session" if data.internal else "add_feedback",
                    patient_id=session.patient_id, detail=f"session_id={session.id}"))
    db.commit()
    db.refresh(row)
    return feedback_response(row)


@app.get("/patient/me/feedback")
def patient_my_feedback(
    patient: Patient = Depends(get_current_patient),
    db: Session = Depends(get_db),
):
    """Latest physiotherapist feedback for the logged-in patient (internal notes excluded)."""
    f = db.query(SessionFeedback).filter(
        SessionFeedback.patient_id == patient.id,
        SessionFeedback.internal.is_(False),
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



@app.get("/patient/me/feedback/history")
def patient_feedback_history(
    patient: Patient = Depends(get_current_patient),
    db: Session = Depends(get_db),
):
    """All physiotherapist messages to the logged-in patient, newest first (internal notes excluded)."""
    rows = db.query(SessionFeedback).filter(
        SessionFeedback.patient_id == patient.id,
        SessionFeedback.internal.is_(False),
    ).order_by(SessionFeedback.id.desc()).limit(100).all()
    ids = {f.session_id for f in rows}
    sessions = ({s.id: s for s in db.query(SessionModel).filter(SessionModel.id.in_(ids)).all()}
                if ids else {})
    out = []
    for f in rows:
        s = sessions.get(f.session_id)
        out.append({**feedback_response(f),
                    "session": {"date": s.date, "exercise": s.exercise, "total_reps": s.total_reps,
                                "mean_rom": s.mean_rom} if s else None})
    return {"feedback": out}


@app.get("/api/patients/{patient_id}/fault-counts")
def patient_fault_counts(
    patient_id: int,
    db: Session = Depends(get_db),
    physio=Depends(get_current_physio),
):
    """How often each posture/form fault appeared across all sessions."""
    require_patient_access(db, physio, patient_id)
    audit(db, physio_id=physio["id"], action="view_fault_counts", patient_id=patient_id)
    rows = db.query(Fault.fault_text).join(Rep, Fault.rep_id == Rep.id).join(
        SessionModel, Rep.session_id == SessionModel.id
    ).filter(SessionModel.patient_id == patient_id).all()
    counts = {}
    for (text,) in rows:
        if text:
            counts[text] = counts.get(text, 0) + 1
    return [{"fault": k, "count": v} for k, v in sorted(counts.items(), key=lambda kv: -kv[1])]


from ai_routes import install_ai_routes
install_ai_routes(app, get_current_patient, get_current_physio, get_db, latest_prescription, is_assigned)

from live import install_live_routes
install_patient_coaching_route(app, get_current_patient)
install_live_routes(app, get_patient_or_device, get_current_physio, get_db, audit, is_assigned, Patient)

import replay


@app.get("/api/sessions/{session_id}/replay")
def session_replay(
    session_id: int,
    db: Session = Depends(get_db),
    physio=Depends(get_current_physio),
):
    """Skeleton recording of one session (format skeleton.v1), for replay."""
    s = require_session_access(db, physio, session_id)
    doc = replay.load(s)
    if doc is None:
        raise HTTPException(404, "No skeleton recording for this session")
    audit(db, physio_id=physio["id"], action="view_replay", patient_id=s.patient_id,
          detail=f"session={session_id}")
    return doc

from doctor_routes import install_doctor_routes
install_doctor_routes(app, get_current_physio, get_db, latest_prescription, audit,
                      require_patient_access)

install_patient_account_routes(
    app, get_db=get_db, current_patient=get_current_patient, current_physio=get_current_physio,
    hash_password=hash_patient_password, verify_password=verify_patient_password,
    find_physio=find_physio, audit=audit, patient_response=patient_response,
    issue_token=create_patient_access_token,
)
