"""End to end: laptop queue -> real /api/device/login and /api/sync routes."""
import os
import secrets
import sys
import uuid
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

import session_packager as sp
from backend.main import app
from database import SessionLocal
from models import Device, Patient, Session as SessionModel

client = TestClient(app)


@pytest.fixture
def laptop(tmp_path, monkeypatch):
    db = SessionLocal()
    patient = Patient(name="Sync Test", patient_id=f"S-{uuid.uuid4().hex[:8]}")
    db.add(patient)
    db.commit()
    token = secrets.token_hex(24)
    db.add(Device(patient_id=patient.id, device_token=token, label="test laptop"))
    db.commit()
    pid = patient.id
    db.close()

    def forward(url, json=None, headers=None, timeout=None):
        return client.post(url.replace(sp.API_BASE, ""), json=json, headers=headers)

    monkeypatch.setattr(sp.requests, "post", forward)
    monkeypatch.setattr(sp, "QUEUE_PATH", str(tmp_path / "q.json"))
    monkeypatch.setattr(sp, "_INITIAL_DELAY", 0)
    monkeypatch.setattr(sp, "_MAX_ATTEMPTS", 2)
    monkeypatch.setattr(sp, "DEVICE_TOKEN", token)
    sp._reset_auth()
    return pid, token


def make(n=3):
    return {
        "session_uuid": str(uuid.uuid4()), "exercise": "elbow_flexion",
        "total_reps": n, "date": "2026-12-10", "summary": {"mean_rom": 90.0},
        "reps": [{"rep_number": i + 1, "max_angle": 100.0, "min_angle": 10.0, "rom": 90.0,
                  "duration_s": 1.5, "quality_score": 0.9,
                  "faults": [{"fault_text": "swing"}] if i == 0 else []} for i in range(n)],
    }


def count(pid):
    db = SessionLocal()
    n = db.query(SessionModel).filter(SessionModel.patient_id == pid).count()
    db.close()
    return n


def test_offline_queue_arrives_without_loss_or_duplicates(laptop):
    pid, _ = laptop
    sessions = [make() for _ in range(6)]
    for s in sessions:
        sp._enqueue(dict(s))
    for s in sessions[:2]:                 # the same sessions queued again (a retry)
        sp._enqueue(dict(s))
    sp.flush_queue()
    assert count(pid) == 6                 # 8 sent, 6 unique, nothing lost
    assert sp._load_queue() == []
    sp.flush_queue()                       # a second flush changes nothing
    assert count(pid) == 6


def test_post_after_flush_is_not_duplicated(laptop):
    pid, _ = laptop
    s = make()
    sp._enqueue(dict(s))
    sp.flush_queue()
    sp._enqueue(dict(s))
    sp.flush_queue()
    assert count(pid) == 1


def test_revoked_device_keeps_everything_queued(laptop):
    pid, token = laptop
    db = SessionLocal()
    db.query(Device).filter(Device.device_token == token).update(
        {"revoked_at": datetime.now(timezone.utc).replace(tzinfo=None)})
    db.commit()
    db.close()
    for _ in range(3):
        sp._enqueue(make())
    sp.flush_queue()
    assert count(pid) == 0
    assert len(sp._load_queue()) == 3      # nothing lost, waiting for a good key
