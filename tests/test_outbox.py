"""Tests for session_packager: outbox, login, retry rules and the /api/sync format."""
import json
from unittest.mock import MagicMock

import pytest
import requests

import session_packager as sp


SAMPLE_SESSION = {
    "exercise": "elbow",
    "total_reps": 5,
    "date": "2026-11-24",
    "summary": {"mean_rom": 90.0},
    "reps": [],
}


def reply(status_code, body=None):
    r = MagicMock()
    r.status_code = status_code
    r.json.return_value = body if body is not None else {}
    r.text = str(body)
    return r


LOGIN_OK = {"access_token": "tok1", "expires_in": 900, "patient_id": 1}


def stored(uuid="abc"):
    return {"results": [{"session_uuid": uuid, "status": "stored", "session_id": 1}]}


@pytest.fixture(autouse=True)
def device(monkeypatch):
    """Every test starts logged out, with a device key set."""
    monkeypatch.setattr(sp, "DEVICE_TOKEN", "device-key")
    sp._reset_auth()
    yield
    sp._reset_auth()


def fake_server(monkeypatch, login=None, sync=None):
    """login / sync: a reply, an exception, or a list of them (used in order)."""
    calls = {"login": 0, "sync": 0, "bodies": []}

    def pick(item, key):
        calls[key] += 1
        if isinstance(item, list):
            item = item[min(calls[key], len(item)) - 1]
        if isinstance(item, Exception) or (isinstance(item, type) and issubclass(item, Exception)):
            raise item
        return item

    def post(url, json=None, headers=None, timeout=None):
        if url.endswith("/api/device/login"):
            return pick(login if login is not None else reply(200, LOGIN_OK), "login")
        calls["bodies"].append(json)
        return pick(sync if sync is not None else reply(200, stored()), "sync")

    monkeypatch.setattr(sp.requests, "post", post)
    return calls


# ---------------- queue helpers ----------------

def test_enqueue_saves_to_file(tmp_path, monkeypatch):
    monkeypatch.setattr(sp, "QUEUE_PATH", str(tmp_path / "q.json"))
    sp._enqueue(dict(SAMPLE_SESSION))
    q = json.loads((tmp_path / "q.json").read_text())
    assert len(q) == 1
    assert "session_uuid" in q[0]


def test_enqueue_adds_uuid(tmp_path, monkeypatch):
    monkeypatch.setattr(sp, "QUEUE_PATH", str(tmp_path / "q.json"))
    session = dict(SAMPLE_SESSION)
    sp._enqueue(session)
    assert "session_uuid" in session


# ---------------- payload shape ----------------

def test_sync_payload_shape():
    out = sp._to_sync_session({
        "session_uuid": "abc12345", "patient_id": 99, "exercise": "elbow",
        "total_reps": 1, "date": "2026-11-24", "summary": {"mean_rom": 88.0},
        "reps": [{"rep_number": 1, "max_angle": 100.0, "faults": [{"fault_text": "swing"}, "tilt"]}],
    })
    assert "patient_id" not in out                 # the login decides who the patient is
    assert out["mean_rom"] == 88.0
    assert out["reps"][0]["faults"] == ["swing", "tilt"]


def test_sync_payload_fills_missing_fields():
    out = sp._to_sync_session({"session_uuid": "abc12345"})
    assert out["exercise"] == "unknown"
    assert out["total_reps"] == 0
    assert out["date"]


# ---------------- _try_send ----------------

def test_try_send_stored(monkeypatch):
    calls = fake_server(monkeypatch)
    assert sp._try_send({"session_uuid": "abc12345"}) is True
    assert calls["bodies"][0]["sessions"][0]["session_uuid"] == "abc12345"


def test_try_send_duplicate_counts_as_success(monkeypatch):
    dup = {"results": [{"session_uuid": "abc12345", "status": "duplicate", "session_id": 3}]}
    fake_server(monkeypatch, sync=reply(200, dup))
    assert sp._try_send({"session_uuid": "abc12345"}) is True


def test_try_send_500_returns_false(monkeypatch):
    fake_server(monkeypatch, sync=reply(500))
    assert sp._try_send({"session_uuid": "abc12345"}) is False


@pytest.mark.parametrize("err", [requests.exceptions.Timeout, requests.exceptions.ConnectionError])
def test_try_send_network_errors_return_false(monkeypatch, err):
    fake_server(monkeypatch, sync=err)
    assert sp._try_send({"session_uuid": "abc12345"}) is False


def test_try_send_400_raises(monkeypatch):
    fake_server(monkeypatch, sync=reply(400))
    with pytest.raises(ValueError):
        sp._try_send({"session_uuid": "abc12345"})


def test_unexpected_200_reply_is_retried(monkeypatch):
    fake_server(monkeypatch, sync=reply(200, {"results": []}))
    assert sp._try_send({"session_uuid": "abc12345"}) is False


def test_no_device_key_keeps_session(monkeypatch):
    monkeypatch.setattr(sp, "DEVICE_TOKEN", "")
    calls = fake_server(monkeypatch)
    assert sp._try_send({"session_uuid": "abc12345"}) is False   # kept, not rejected
    assert calls["sync"] == 0


def test_revoked_device_keeps_session(monkeypatch):
    fake_server(monkeypatch, login=reply(401))
    assert sp._try_send({"session_uuid": "abc12345"}) is False


def test_expired_access_pass_is_renewed_once(monkeypatch):
    calls = fake_server(monkeypatch, sync=[reply(401), reply(200, stored())])
    assert sp._try_send({"session_uuid": "abc12345"}) is True
    assert calls["login"] == 2 and calls["sync"] == 2


def test_access_pass_is_reused(monkeypatch):
    calls = fake_server(monkeypatch)
    sp._try_send({"session_uuid": "abc12345"})
    sp._try_send({"session_uuid": "def67890"})
    assert calls["login"] == 1


# ---------------- flush_queue ----------------

def test_flush_success_clears_queue(tmp_path, monkeypatch):
    monkeypatch.setattr(sp, "QUEUE_PATH", str(tmp_path / "q.json"))
    sp._enqueue(dict(SAMPLE_SESSION))
    fake_server(monkeypatch)
    sp.flush_queue()
    assert json.loads((tmp_path / "q.json").read_text()) == []


def test_flush_keeps_session_on_500(tmp_path, monkeypatch):
    monkeypatch.setattr(sp, "QUEUE_PATH", str(tmp_path / "q.json"))
    monkeypatch.setattr(sp, "_MAX_ATTEMPTS", 2)
    monkeypatch.setattr(sp, "_INITIAL_DELAY", 0)
    sp._enqueue(dict(SAMPLE_SESSION))
    fake_server(monkeypatch, sync=reply(500))
    sp.flush_queue()
    assert len(json.loads((tmp_path / "q.json").read_text())) == 1


def test_flush_keeps_session_when_login_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(sp, "QUEUE_PATH", str(tmp_path / "q.json"))
    monkeypatch.setattr(sp, "_MAX_ATTEMPTS", 2)
    monkeypatch.setattr(sp, "_INITIAL_DELAY", 0)
    sp._enqueue(dict(SAMPLE_SESSION))
    fake_server(monkeypatch, login=reply(401))
    sp.flush_queue()
    assert len(json.loads((tmp_path / "q.json").read_text())) == 1


def test_flush_moves_400_to_rejected(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)                       # rejected_queue.json is written here
    monkeypatch.setattr(sp, "QUEUE_PATH", str(tmp_path / "q.json"))
    monkeypatch.setattr(sp, "_INITIAL_DELAY", 0)
    sp._enqueue(dict(SAMPLE_SESSION))
    fake_server(monkeypatch, sync=reply(400))
    sp.flush_queue()
    assert json.loads((tmp_path / "q.json").read_text()) == []
    assert len(json.loads((tmp_path / "rejected_queue.json").read_text())) == 1
