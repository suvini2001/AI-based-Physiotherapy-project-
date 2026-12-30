"""
backend/sync.py — Person B, Weeks 1 & 3.
Offline-sync backbone: device-token login, idempotent session sync, resumable
chunk upload. Add to the app with:   app.include_router(sync_router)   in main.py.

Reuses the existing tables (Session.session_uuid unique, Device.device_token) and
the same PATIENT_JWT_SECRET, so tokens it issues are accepted by main.get_current_patient.
"""
import os
import json
import hashlib
import datetime
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Header, Request
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from jose import JWTError, jwt

from database import get_db
from models import Session as SessionModel, Rep, Fault, Device
from ratelimit import device_login_limiter

router = APIRouter(tags=["sync"])

ALGORITHM = "HS256"
ACCESS_TTL_MIN = 15               # short-lived access token
UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", "./uploads_chunks"))
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
MAX_CHUNK_BYTES = 1024 * 1024     # 1 MiB per chunk; larger bodies are refused


def _env_int(name, default):
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default


# Disk a device can use. A 15-minute skeleton recording is a few MiB, so these
# leave plenty of room while one device can no longer fill the server's disk.
MAX_CHUNKS = _env_int("UPLOAD_MAX_CHUNKS", 256)                  # 256 MiB per upload
MAX_OPEN_UPLOADS = _env_int("UPLOAD_MAX_PER_PATIENT", 50)         # unfinished uploads per patient
MAX_PATIENT_BYTES = _env_int("UPLOAD_MAX_MB_PER_PATIENT", 2048) * 1024 * 1024   # all uploads, finished too
STALE_UPLOAD_SECONDS = _env_int("UPLOAD_STALE_HOURS", 72) * 3600  # unfinished uploads expire after this
ASSEMBLED = "assembled.bin"      # a finished upload: its chunk files are deleted once this is written


def _patient_secret() -> str:
    secret = os.getenv("PATIENT_JWT_SECRET")
    if not secret or len(secret) < 32:
        raise HTTPException(500, "PATIENT_JWT_SECRET missing or too short (need 32+ chars).")
    return secret


def _issue_access_token(patient_id: int) -> str:
    now = datetime.datetime.now(datetime.timezone.utc)
    # "via": "device" marks a token that came from a registered device's login.
    # Only such tokens may upload measurements (see current_device_patient_id).
    payload = {"sub": str(patient_id), "role": "patient", "via": "device",
               "exp": now + datetime.timedelta(minutes=ACCESS_TTL_MIN)}
    return jwt.encode(payload, _patient_secret(), algorithm=ALGORITHM)


def current_patient_id(authorization: Optional[str] = Header(None)) -> int:
    """Decode the same patient JWT main.py issues. Returns the patient id."""
    bad = HTTPException(401, "Patient authentication required",
                        headers={"WWW-Authenticate": "Bearer"})
    if not authorization or not authorization.lower().startswith("bearer "):
        raise bad
    token = authorization.split(" ", 1)[1]
    try:
        payload = jwt.decode(token, _patient_secret(), algorithms=[ALGORITHM])
    except JWTError:
        raise bad
    if payload.get("role") != "patient":
        raise bad
    sub = payload.get("sub")
    if not isinstance(sub, str) or not sub.isdigit():
        raise bad
    return int(sub)


def current_device_patient_id(authorization: Optional[str] = Header(None)) -> int:
    """Like current_patient_id, but only for a token from /api/device/login.
    A browser sign-in cannot upload sessions: those must come from a registered
    device (or from the server's own AI sessions)."""
    patient_id = current_patient_id(authorization)
    try:
        payload = jwt.get_unverified_claims(authorization.split(" ", 1)[1])
    except JWTError:
        payload = {}
    if payload.get("via") != "device":
        raise HTTPException(403, "Only a registered device can upload sessions")
    return patient_id


# ----------------------------------------------------------------------------
# Concept 5: device-token login  ->  short access token
# A phone offline for days keeps its long-lived device_token; it trades it for a
# fresh 15-minute access token whenever it comes online. A stolen phone is cut
# off by setting devices.revoked_at (its token then stops working here).
# ----------------------------------------------------------------------------
class DeviceLogin(BaseModel):
    device_token: str = Field(..., min_length=1, max_length=200)


def hash_device_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def new_device(patient_id: int, label: str):
    """A Device row and its key. Only the key's hash is stored; show the key once."""
    import secrets
    token = secrets.token_hex(24)
    return Device(patient_id=patient_id, token_hash=hash_device_token(token),
                  device_token="h:" + secrets.token_hex(16), label=label), token


def find_device(db, token: str):
    """The device for a key, by its hash. A row made before hashing still holds
    the key itself in device_token: it is found once that way and moved to a hash.
    (A hashed row is never matched on device_token, so a leaked hash or the
    "h:..." placeholder cannot be used as a key.)"""
    digest = hash_device_token(token)
    dev = db.query(Device).filter(Device.token_hash == digest).first()
    if dev is None:
        dev = db.query(Device).filter(Device.token_hash.is_(None),
                                      Device.device_token == token).first()
        if dev is not None:
            import secrets
            dev.token_hash = digest
            dev.device_token = "h:" + secrets.token_hex(16)
    return dev


@router.post("/api/device/login")
def device_login(body: DeviceLogin, request: Request, db=Depends(get_db)):
    # Rate limit: a stolen token list cannot be tried at full speed.
    client = device_login_limiter.check(request)
    dev = find_device(db, body.device_token)
    if dev is None or dev.revoked_at is not None:
        db.rollback()
        device_login_limiter.failed(client)
        raise HTTPException(401, "Unknown or revoked device")
    dev.last_seen_at = datetime.datetime.utcnow()
    db.commit()
    return {"access_token": _issue_access_token(dev.patient_id),
            "token_type": "bearer", "patient_id": dev.patient_id,
            "expires_in": ACCESS_TTL_MIN * 60}


# ----------------------------------------------------------------------------
# Concept 4: idempotent sync
# Each session carries a session_uuid the phone generated once. The server
# inserts-or-ignores by that uuid, so a retried upload (after a 500, a timeout,
# a killed connection) never creates a duplicate. That uuid is the "receipt
# number": same receipt -> same row.
# ----------------------------------------------------------------------------
class RepIn(BaseModel):
    rep_number: int
    max_angle: Optional[float] = None
    min_angle: Optional[float] = None
    rom: Optional[float] = None
    duration_s: Optional[float] = None
    quality_score: Optional[float] = None
    faults: List[str] = Field(default_factory=list)


class SessionIn(BaseModel):
    session_uuid: str = Field(..., min_length=8, max_length=36)
    exercise: str
    total_reps: int
    mean_rom: Optional[float] = None
    mean_quality: Optional[float] = None
    date: str
    # optional: the prescription version the device was following
    prescription_version: Optional[int] = Field(default=None, ge=1, le=100000)
    reps: List[RepIn] = Field(default_factory=list)


class SyncRequest(BaseModel):
    sessions: List[SessionIn] = Field(default_factory=list)


@router.post("/api/sync")
def sync(body: SyncRequest, background_tasks: BackgroundTasks,
         patient_id: int = Depends(current_device_patient_id), db=Depends(get_db)):
    results = []
    dispatch = []                     # newly stored sessions, sent to the agents after commit
    for s in body.sessions:
        existing = db.query(SessionModel).filter(
            SessionModel.session_uuid == s.session_uuid).first()
        if existing is not None:
            # Another patient's session never counts as "already stored" for this one,
            # and its id is not revealed.
            if existing.patient_id != patient_id:
                raise HTTPException(409, "Session identifier conflict")
            results.append({"session_uuid": s.session_uuid, "status": "duplicate",
                            "session_id": existing.id})
            continue

        # Each session gets its own SAVEPOINT. If this one loses a race on the
        # unique session_uuid, only the savepoint is rolled back; sessions already
        # stored earlier in this same batch stay in the transaction and get committed.
        # (A plain db.rollback() here would undo the whole batch while still
        # reporting the earlier sessions as "stored".)
        try:
            with db.begin_nested():
                sess = SessionModel(
                    patient_id=patient_id,    # trust the token, not the payload
                    exercise=s.exercise, total_reps=s.total_reps,
                    mean_rom=s.mean_rom, mean_quality=s.mean_quality, date=s.date,
                    raw_json=json.dumps(s.model_dump()), session_uuid=s.session_uuid,
                    prescription_version=s.prescription_version,
                )
                db.add(sess)
                db.flush()                    # fires the unique constraint now
                for rep in s.reps:
                    r = Rep(session_id=sess.id, rep_number=rep.rep_number,
                            max_angle=rep.max_angle, min_angle=rep.min_angle, rom=rep.rom,
                            duration_s=rep.duration_s, quality_score=rep.quality_score)
                    db.add(r)
                    db.flush()
                    for ftext in rep.faults:
                        db.add(Fault(rep_id=r.id, fault_text=ftext))
        except IntegrityError:                # a concurrent upload won the race
            dup = db.query(SessionModel).filter(
                SessionModel.session_uuid == s.session_uuid).first()
            if dup is not None and dup.patient_id != patient_id:
                raise HTTPException(409, "Session identifier conflict")
            results.append({"session_uuid": s.session_uuid, "status": "duplicate",
                            "session_id": dup.id if dup else None})
            continue

        results.append({"session_uuid": s.session_uuid, "status": "stored",
                        "session_id": sess.id})
        dispatch.append(sess.id)

    db.commit()
    # Same seam as the browser path: each newly stored session goes to the n8n agents.
    from agents_integration import send_session_event
    for sid in dispatch:
        background_tasks.add_task(send_session_event, sid)
    return {"results": results}


# ----------------------------------------------------------------------------
# Concept 3 (B): resumable chunk upload with sha256
# A big upload (e.g. a recorded clip) is sent in chunks. If the connection drops,
# the phone asks /status which chunks arrived and resumes from there. On
# /complete the server concatenates in order and checks the sha256, so a
# corrupted or partial upload is rejected instead of silently stored.
# ----------------------------------------------------------------------------
def _upload_path(upload_id: str, patient_id: int, create: bool = False) -> Path:
    """Folder for one upload, INSIDE the owning patient's folder.
    The patient id comes from the access token, so one patient can never read,
    overwrite or complete another patient's upload, even with the same upload_id.
    Only a chunk upload (create=True) makes the folder, and only while the patient
    has fewer than MAX_OPEN_UPLOADS of them."""
    safe = "".join(c for c in upload_id if c.isalnum() or c in "-_")[:64]
    if not safe:
        raise HTTPException(400, "Bad upload_id")
    owner = UPLOAD_DIR / str(int(patient_id))
    p = owner / safe
    if create and not p.is_dir():
        if len(_open_uploads(owner)) >= MAX_OPEN_UPLOADS:
            raise HTTPException(507, "Too many unfinished uploads for this patient. "
                                     f"Finish one, or wait {STALE_UPLOAD_SECONDS // 3600} hours for old ones to expire.")
        p.mkdir(parents=True, exist_ok=True)
    return p


def _open_uploads(owner: Path) -> list[Path]:
    """Unfinished upload folders. Finished ones (with assembled.bin) do not count.
    Unfinished ones untouched for STALE_UPLOAD_SECONDS are deleted here, so
    abandoned uploads cannot use up the limit for good."""
    import shutil
    import time
    if not owner.is_dir():
        return []
    now = time.time()
    open_ = []
    for d in owner.iterdir():
        if not d.is_dir() or (d / ASSEMBLED).exists():
            continue
        newest = max([d.stat().st_mtime] + [f.stat().st_mtime for f in d.iterdir()])
        if now - newest > STALE_UPLOAD_SECONDS:
            shutil.rmtree(d, ignore_errors=True)
        else:
            open_.append(d)
    return open_


def _used_bytes(owner: Path) -> int:
    if not owner.is_dir():
        return 0
    return sum(f.stat().st_size for f in owner.rglob("*") if f.is_file())


def _chunk_indexes(folder: Path) -> list[int]:
    if not folder.is_dir():
        return []
    return sorted(int(p.stem) for p in folder.glob("*.part") if p.stem.isdigit())


@router.put("/api/upload/{upload_id}/chunk/{index}")
async def put_chunk(upload_id: str, index: int, request: Request,
                    patient_id: int = Depends(current_device_patient_id)):
    # The chunk is the raw request body. (A parameter declared as `body: bytes = b""`
    # is read by FastAPI as a QUERY parameter, so every chunk was saved as 0 bytes.)
    if not 0 <= index < MAX_CHUNKS:
        raise HTTPException(400, f"Chunk index must be 0 to {MAX_CHUNKS - 1}")
    body = bytearray()
    async for part in request.stream():
        body.extend(part)
        if len(body) > MAX_CHUNK_BYTES:
            raise HTTPException(413, f"Chunk exceeds {MAX_CHUNK_BYTES} bytes")
    folder = _upload_path(upload_id, patient_id, create=True)
    if (folder / ASSEMBLED).exists():
        raise HTTPException(409, "This upload is already complete")
    if _used_bytes(folder.parent) + len(body) > MAX_PATIENT_BYTES:
        raise HTTPException(507, "Upload storage for this patient is full")
    (folder / f"{index:06d}.part").write_bytes(bytes(body))
    return {"upload_id": upload_id, "received_index": index, "bytes": len(body)}


@router.get("/api/upload/{upload_id}/status")
def upload_status(upload_id: str, patient_id: int = Depends(current_device_patient_id)):
    folder = _upload_path(upload_id, patient_id)
    parts = _chunk_indexes(folder)
    return {"upload_id": upload_id, "received": parts, "count": len(parts),
            "complete": (folder / ASSEMBLED).exists()}


class CompleteUpload(BaseModel):
    total_chunks: int = Field(..., ge=1, le=MAX_CHUNKS)
    sha256: str = Field(..., pattern=r"^[0-9a-fA-F]{64}$")


@router.post("/api/upload/{upload_id}/complete")
def complete_upload(upload_id: str, body: CompleteUpload,
                    patient_id: int = Depends(current_device_patient_id)):
    folder = _upload_path(upload_id, patient_id)
    out = folder / ASSEMBLED
    want = body.sha256.lower()
    if out.exists():
        # Already finished (a retried "complete"): same file, same answer.
        got = hashlib.sha256(out.read_bytes()).hexdigest()
        if got != want:
            raise HTTPException(409, {"error": "already_complete_with_other_data", "sha256": got})
        return {"upload_id": upload_id, "bytes": out.stat().st_size, "sha256": got,
                "status": "complete"}

    have = set(_chunk_indexes(folder))
    expected = range(body.total_chunks)
    missing = [i for i in expected if i not in have]
    if missing:
        raise HTTPException(409, {"error": "missing_chunks", "missing": missing})

    h = hashlib.sha256()
    tmp = folder / (ASSEMBLED + ".tmp")
    with tmp.open("wb") as w:
        for i in expected:
            data = (folder / f"{i:06d}.part").read_bytes()
            h.update(data)
            w.write(data)
    if h.hexdigest() != want:
        tmp.unlink(missing_ok=True)
        raise HTTPException(400, {"error": "sha256_mismatch",
                                  "got": h.hexdigest(), "expected": want})
    tmp.replace(out)                      # appears only when whole and checked
    for part in folder.glob("*.part"):    # the chunks are no longer needed
        part.unlink(missing_ok=True)
    return {"upload_id": upload_id, "bytes": out.stat().st_size, "sha256": h.hexdigest(),
            "status": "complete"}
