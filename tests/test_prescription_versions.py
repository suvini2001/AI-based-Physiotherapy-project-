"""Prescription versions: every change is a new numbered row, the server's version wins."""
import os
import secrets
import sys
import uuid
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

import backend.main as main_module
from backend.main import app
from database import SessionLocal
from models import Device, Patient, Prescription, Session as SessionModel
from prescription_versions import ensure_prescription_version_columns

client = TestClient(app)


@pytest.fixture
def patient():
    db = SessionLocal()
    p = Patient(name="Version Test", patient_id=f"V-{uuid.uuid4().hex[:8]}")
    db.add(p)
    db.commit()
    pid = p.id
    db.close()
    yield pid
    app.dependency_overrides.clear()


CURRENT = {"id": "DR001"}


def as_physio(physio_id="DR001"):
    CURRENT["id"] = physio_id
    app.dependency_overrides[main_module.get_current_physio] = lambda: {"id": physio_id}


def give_access(pid, physio_id=None):
    """Stands in for the patient sharing their code with this clinician."""
    from assignments import ensure_assignment
    db = SessionLocal()
    ensure_assignment(db, physio_id or CURRENT["id"], pid)
    db.commit()
    db.close()


def as_patient(pid):
    db = SessionLocal()
    row = db.get(Patient, pid)
    db.expunge(row)
    db.close()
    app.dependency_overrides[main_module.get_current_patient] = lambda: SimpleNamespace(id=pid)
    # /patient/me/prescription also accepts a device sign-in
    app.dependency_overrides[main_module.get_patient_or_device] = lambda: SimpleNamespace(id=pid)


def prescribe(pid, reps):
    give_access(pid)
    return client.post("/api/prescriptions", json={
        "patient_id": pid, "exercise": "elbow_flexion", "target_reps": reps, "target_rom": 100.0})


# ---------------- numbering and history ----------------

def test_each_save_is_a_new_numbered_version(patient):
    as_physio()
    assert prescribe(patient, 10).json()["version"] == 1
    assert prescribe(patient, 12).json()["version"] == 2
    assert prescribe(patient, 8).json()["version"] == 3


def test_history_keeps_every_version_newest_first(patient):
    as_physio("DR007")
    prescribe(patient, 10)
    prescribe(patient, 12)
    r = client.get(f"/api/patients/{patient}/prescriptions")
    assert r.status_code == 200
    rows = r.json()["prescriptions"]
    assert [x["version"] for x in rows] == [2, 1]
    assert [x["target_reps"] for x in rows] == [12, 10]     # old row not overwritten
    assert rows[0]["prescribed_by"] == "DR007"


def test_versions_are_counted_per_patient(patient):
    as_physio()
    db = SessionLocal()
    other = Patient(name="Other", patient_id=f"V-{uuid.uuid4().hex[:8]}")
    db.add(other)
    db.commit()
    other_id = other.id
    db.close()
    prescribe(patient, 10)
    assert prescribe(other_id, 5).json()["version"] == 1


def test_history_needs_doctor_login_and_known_patient(patient):
    app.dependency_overrides.clear()
    assert client.get(f"/api/patients/{patient}/prescriptions").status_code == 401
    as_physio()
    assert client.get("/api/patients/999999/prescriptions").status_code == 404


def test_history_view_is_audited(patient):
    as_physio("DR042")
    prescribe(patient, 10)
    client.get(f"/api/patients/{patient}/prescriptions")
    db = SessionLocal()
    from models import AuditLog
    actions = [a.action for a in db.query(AuditLog).filter(
        AuditLog.patient_id == patient, AuditLog.physio_id == "DR042")]
    db.close()
    assert "set_prescription" in actions and "view_prescriptions" in actions


# ---------------- the server's version wins ----------------

def test_patient_with_old_version_is_told_to_update(patient):
    as_physio()
    prescribe(patient, 10)
    prescribe(patient, 12)
    as_patient(patient)
    r = client.get("/patient/me/prescription?have_version=1").json()
    assert r["version"] == 2 and r["update_needed"] is True
    assert r["prescription"]["target_reps"] == 12


def test_patient_with_current_version_needs_nothing(patient):
    as_physio()
    prescribe(patient, 10)
    as_patient(patient)
    r = client.get("/patient/me/prescription?have_version=1").json()
    assert r["update_needed"] is False


def test_a_version_the_server_does_not_have_is_replaced(patient):
    as_physio()
    prescribe(patient, 10)
    as_patient(patient)
    r = client.get("/patient/me/prescription?have_version=7").json()
    assert r["update_needed"] is True and r["version"] == 1


def test_no_prescription_yet(patient):
    as_patient(patient)
    r = client.get("/patient/me/prescription").json()
    assert r["prescription"] is None and r["update_needed"] is False
    r = client.get("/patient/me/prescription?have_version=2").json()
    assert r["update_needed"] is True


def test_patient_summary_shows_version(patient):
    as_physio()
    prescribe(patient, 10)
    db = SessionLocal()
    row = db.get(Patient, patient)
    out = main_module.patient_response(row, db)
    db.close()
    assert out["prescription_version"] == 1


# ---------------- old sessions keep their version ----------------

def test_old_sessions_keep_the_old_version(patient):
    as_physio()
    prescribe(patient, 10)                                  # version 1
    db = SessionLocal()
    token = secrets.token_hex(24)
    db.add(Device(patient_id=patient, device_token=token, label="v test"))
    db.commit()
    db.close()

    login = client.post("/api/device/login", json={"device_token": token}).json()
    auth = {"Authorization": f"Bearer {login['access_token']}"}
    first = str(uuid.uuid4())
    r = client.post("/api/sync", headers=auth, json={"sessions": [
        {"session_uuid": first, "exercise": "elbow_flexion", "total_reps": 10,
         "date": "2026-12-12", "prescription_version": 1}]})
    assert r.json()["results"][0]["status"] == "stored"

    prescribe(patient, 15)                                  # version 2 now
    second = str(uuid.uuid4())
    client.post("/api/sync", headers=auth, json={"sessions": [
        {"session_uuid": second, "exercise": "elbow_flexion", "total_reps": 15,
         "date": "2026-12-13", "prescription_version": 2}]})

    db = SessionLocal()
    got = {s.session_uuid: s.prescription_version for s in
           db.query(SessionModel).filter(SessionModel.patient_id == patient)}
    db.close()
    assert got[first] == 1          # still version 1
    assert got[second] == 2


def test_sync_without_a_version_still_works(patient):
    db = SessionLocal()
    token = secrets.token_hex(24)
    db.add(Device(patient_id=patient, device_token=token, label="v test"))
    db.commit()
    db.close()
    login = client.post("/api/device/login", json={"device_token": token}).json()
    r = client.post("/api/sync", headers={"Authorization": f"Bearer {login['access_token']}"},
                    json={"sessions": [{"session_uuid": str(uuid.uuid4()), "exercise": "elbow_flexion",
                                        "total_reps": 3, "date": "2026-12-12"}]})
    assert r.json()["results"][0]["status"] == "stored"


def test_bad_version_is_refused(patient):
    db = SessionLocal()
    token = secrets.token_hex(24)
    db.add(Device(patient_id=patient, device_token=token, label="v test"))
    db.commit()
    db.close()
    login = client.post("/api/device/login", json={"device_token": token}).json()
    r = client.post("/api/sync", headers={"Authorization": f"Bearer {login['access_token']}"},
                    json={"sessions": [{"session_uuid": str(uuid.uuid4()), "exercise": "elbow_flexion",
                                        "total_reps": 3, "date": "2026-12-12", "prescription_version": 0}]})
    assert r.status_code == 422


# ---------------- upgrading an existing database ----------------

def test_old_database_is_upgraded_and_old_rows_are_numbered(tmp_path):
    """A database made before this change gets the columns, and old rows get 1, 2, 3 ..."""
    engine = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with engine.begin() as c:
        c.execute(text("CREATE TABLE sessions (id INTEGER PRIMARY KEY, patient_id INTEGER)"))
        c.execute(text("CREATE TABLE prescriptions (id INTEGER PRIMARY KEY, patient_id INTEGER, "
                       "exercise VARCHAR, target_reps INTEGER, target_rom FLOAT, created_at DATETIME, "
                       "contract_version INTEGER NOT NULL DEFAULT 1)"))
        for pid, reps in [(1, 10), (1, 12), (2, 5), (1, 8)]:
            c.execute(text("INSERT INTO prescriptions (patient_id, exercise, target_reps) "
                           "VALUES (:p, 'elbow_flexion', :r)"), {"p": pid, "r": reps})

    ensure_prescription_version_columns(engine)
    ensure_prescription_version_columns(engine)             # running it twice changes nothing

    with engine.connect() as c:
        rows = c.execute(text("SELECT patient_id, target_reps, version FROM prescriptions ORDER BY id")).fetchall()
        cols = {r[1] for r in c.execute(text("PRAGMA table_info(sessions)"))}
    assert rows == [(1, 10, 1), (1, 12, 2), (2, 5, 1), (1, 8, 3)]
    assert "prescription_version" in cols
