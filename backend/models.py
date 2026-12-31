
import datetime

from sqlalchemy import (
    Boolean,
    Column,
    Integer,
    String,
    Float,
    Text,
    ForeignKey,
    DateTime,
    text,
)

from sqlalchemy.orm import relationship

from database import Base


# ==================================================
# PATIENT MODEL
# ==================================================

class Patient(Base):
    __tablename__ = "patients"
    # never reuse a deleted patient's id (their old sign-in token carries it)
    __table_args__ = {"sqlite_autoincrement": True}

    id = Column(
        Integer,
        primary_key=True,
        index=True,
    )

    name = Column(
        String,
        nullable=False,
    )

    patient_id = Column(
        String,
        unique=True,
        index=True,
    )

    # NEW:
    # Stores a secure password hash, never the password.
    #
    # Nullable temporarily to preserve existing
    # development patients during migration.
    password_hash = Column(
        String(255),
        nullable=True,
    )

    dob = Column(String)

    notes = Column(Text)

    # Where password-reset links are sent. Only the patient can set or change it.
    email = Column(String(254), nullable=True, index=True)

    # When the password last changed (for information).
    password_changed_at = Column(DateTime, nullable=True)

    # Goes up by one on every password change; sign-ins carry it, and a sign-in
    # with an older number stops working. Empty (older databases) counts as 0.
    token_version = Column(Integer, nullable=True)

    sessions = relationship(
        "Session",
        back_populates="patient",
    )

    prescriptions = relationship(
        "Prescription",
        back_populates="patient",
    )


# ==================================================
# PRESCRIPTION MODEL
# ==================================================

class Prescription(Base):
    __tablename__ = "prescriptions"

    id = Column(
        Integer,
        primary_key=True,
    )

    patient_id = Column(
        Integer,
        ForeignKey("patients.id"),
    )

    exercise = Column(String)

    target_reps = Column(Integer)

    target_rom = Column(Float)

    created_at = Column(
        DateTime,
        default=datetime.datetime.utcnow,
    )

    patient = relationship(
        "Patient",
        back_populates="prescriptions",
    )

    contract_version = Column(
        Integer,
        default=1,
        nullable=False,
        server_default="1",
    )

    # 1, 2, 3 ... counted per patient. Every change makes a NEW row;
    # old rows are never edited, so the full history is kept.
    version = Column(
        Integer,
        default=1,
        nullable=False,
        server_default="1",
    )

    # which clinician saved this version
    prescribed_by = Column(String(20), nullable=True)


# ==================================================
# EXERCISE SESSION MODEL
# ==================================================

class Session(Base):
    __tablename__ = "sessions"

    id = Column(
        Integer,
        primary_key=True,
        index=True,
    )

    patient_id = Column(
        Integer,
        ForeignKey("patients.id"),
    )

    exercise = Column(String)

    total_reps = Column(Integer)

    mean_rom = Column(Float)

    mean_quality = Column(Float)

    date = Column(String)

    raw_json = Column(Text)

    patient = relationship(
        "Patient",
        back_populates="sessions",
    )

    reps = relationship(
        "Rep",
        back_populates="session",
        cascade="all, delete-orphan",
    )

    session_uuid = Column(
        String(36),
        unique=True,
        nullable=True,   # nullable so old sessions aren't broken
        index=True,
    )

    # The prescription version the patient was following. Old sessions keep
    # the version they were done under, even after the prescription changes.
    prescription_version = Column(Integer, nullable=True)


# ==================================================
# REPETITION MODEL
# ==================================================

class Rep(Base):
    __tablename__ = "reps"

    id = Column(
        Integer,
        primary_key=True,
    )

    session_id = Column(
        Integer,
        ForeignKey("sessions.id"),
    )

    rep_number = Column(Integer)

    max_angle = Column(Float)

    min_angle = Column(Float)

    rom = Column(Float)

    duration_s = Column(Float)

    quality_score = Column(Float)

    session = relationship(
        "Session",
        back_populates="reps",
    )

    faults = relationship(
        "Fault",
        back_populates="rep",
        cascade="all, delete-orphan",
    )


# ==================================================
# MOVEMENT FAULT MODEL
# ==================================================

class Fault(Base):
    __tablename__ = "faults"

    id = Column(
        Integer,
        primary_key=True,
    )

    rep_id = Column(
        Integer,
        ForeignKey("reps.id"),
    )

    fault_text = Column(String)

    rep = relationship(
        "Rep",
        back_populates="faults",
    )

# ==================================================
# PHYSIO MODEL
# (replaces the hardcoded PHYSIO_ACCOUNTS dict)
# ==================================================

class Physio(Base):
    __tablename__ = "physios"

    id = Column(
        Integer,
        primary_key=True,
        index=True,
    )

    physio_id = Column(
        String(20),
        unique=True,
        index=True,
        nullable=False,
    )

    name = Column(
        String(150),
        nullable=False,
    )

    specialty = Column(String(150))

    password_hash = Column(
        String(255),
        nullable=False,
    )

    created_at = Column(
        DateTime,
        default=datetime.datetime.utcnow,
    )

    # physio_patient.physio_id holds the clinician's string id (e.g. "DR001").
    # Demo clinicians come from .env and have no row here, so there is no
    # database foreign key; the join is declared by hand instead.
    patients = relationship(
        "PhysioPatient",
        primaryjoin="Physio.physio_id == foreign(PhysioPatient.physio_id)",
        viewonly=True,
    )


# ==================================================
# DEVICE MODEL
# (one row per patient device — holds the device token)
# ==================================================

class Device(Base):
    __tablename__ = "devices"

    id = Column(
        Integer,
        primary_key=True,
    )

    patient_id = Column(
        Integer,
        ForeignKey("patients.id"),
        nullable=False,
    )

    device_token = Column(
        String(64),
        unique=True,
        index=True,
        nullable=False,
    )

    # SHA-256 of the device key. The key itself is never stored: device_token
    # then holds only a random placeholder ("h:..."). Older rows that still hold
    # the key in device_token are moved over at their next login (sync.py).
    token_hash = Column(
        String(64),
        unique=True,
        index=True,
        nullable=True,
    )

    # human-readable label e.g. "Chamodi's phone"
    label = Column(String(100))

    created_at = Column(
        DateTime,
        default=datetime.datetime.utcnow,
    )

    last_seen_at = Column(
        DateTime,
        nullable=True,
    )

    # set when the device is revoked (stolen phone)
    revoked_at = Column(
        DateTime,
        nullable=True,
    )

    patient = relationship("Patient")


# ==================================================
# PHYSIO-PATIENT ASSIGNMENT
# (which physio looks after which patient)
# ==================================================

class PhysioPatient(Base):
    __tablename__ = "physio_patient"

    id = Column(
        Integer,
        primary_key=True,
    )

    # Clinician id string, the same value as in the clinician's JWT "sub"
    # (and audit_log.physio_id). See backend/assignments.py.
    physio_id = Column(
        String(20),
        nullable=False,
        index=True,
    )

    patient_id = Column(
        Integer,
        ForeignKey("patients.id"),
        nullable=False,
        index=True,
    )

    assigned_at = Column(
        DateTime,
        default=datetime.datetime.utcnow,
    )

    patient = relationship("Patient")

    # ==================================================
# AUDIT LOG
# (every doctor view and export is recorded here)
# ==================================================

class AuditLog(Base):
    __tablename__ = "audit_log"

    id = Column(
        Integer,
        primary_key=True,
    )

    # who did it
    physio_id = Column(
        String(20),
        nullable=False,
        index=True,
    )

    # what they did: "view_patient", "view_session",
    #                "view_reps", "export_session"
    action = Column(
        String(50),
        nullable=False,
    )

    # which patient was involved
    patient_id = Column(
        Integer,
        ForeignKey("patients.id"),
        nullable=True,
    )

    # extra detail e.g. session_id for view_session
    detail = Column(
        String(200),
        nullable=True,
    )

    created_at = Column(
        DateTime,
        default=datetime.datetime.utcnow,
        nullable=False,
    )


# ==================================================
# CLINICIAN FEEDBACK ON A SESSION
# ==================================================

class SessionFeedback(Base):
    """A physiotherapist's note on one session, shown to the patient
    the next time they log in, unless it is internal (clinicians only).
    next_target_reps (optional) also creates a new prescription so the
    patient's next session uses that target."""
    __tablename__ = "session_feedback"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(Integer, ForeignKey("sessions.id"), nullable=False, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False, index=True)
    physio_id = Column(String(20), nullable=False)
    message = Column(Text, nullable=False)
    next_target_reps = Column(Integer, nullable=True)
    # True = a note for clinicians only (e.g. an escalation). Never shown to the patient.
    internal = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)


# ==================================================
# PATIENT ACCOUNT SECURITY (backend/patient_accounts.py)
# ==================================================

class PasswordResetToken(Base):
    """One emailed reset link. Only a SHA-256 hash of the token is stored; it
    works once and expires after 30 minutes."""
    __tablename__ = "password_reset_tokens"

    id = Column(Integer, primary_key=True, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False, index=True)
    token_hash = Column(String(64), unique=True, nullable=False, index=True)
    expires_at = Column(DateTime, nullable=False)
    used_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)


class ShareCode(Base):
    """A one-time code a patient gives their physiotherapist so the
    physiotherapist can add them. Hashed, single use, expires after 24 hours."""
    __tablename__ = "share_codes"

    id = Column(Integer, primary_key=True, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False, index=True)
    code_hash = Column(String(64), unique=True, nullable=False, index=True)
    expires_at = Column(DateTime, nullable=False)
    used_at = Column(DateTime, nullable=True)
    used_by = Column(String(20), nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)
