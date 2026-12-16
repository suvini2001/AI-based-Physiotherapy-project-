"""Agent reporting layer seam: event contract, dispatch, callback, clinician review.

No n8n needed: send_session_event is replaced by a list where a test must not reach
the network, and the n8n callback is posted directly.
"""
import copy
import datetime
import json
import uuid
from pathlib import Path

import jsonschema
import pytest
from jose import jwt

from test_web_api import client, register, headers, clinician, link, device_headers  # noqa: F401 (fixture)
import agents_integration
from models import Session as SessionModel, Rep, Fault

CONTRACT = Path(__file__).resolve().parents[2] / "agents" / "contract"
EVENT_SCHEMA = json.loads((CONTRACT / "session_event.v1.schema.json").read_text(encoding="utf-8"))
INSIGHTS_EXAMPLE = json.loads((CONTRACT / "examples" / "agent_insights.example.json").read_text(encoding="utf-8"))
AGENT_KEY = "test-agent-key-0123456789"


@pytest.fixture
def agent_key(monkeypatch):
    monkeypatch.setattr(agents_integration, "AGENT_KEY", AGENT_KEY)
    return {"X-Agent-Key": AGENT_KEY}


def prescribed(client):
    """A patient with a prescription from DRTEST (which also assigns DRTEST to them)."""
    account = register(client)
    link(client, account)
    r = client.post("/api/prescriptions", headers=headers(clinician(client)),
                    json={"patient_id": account["patient"]["id"], "exercise": "elbow_flexion",
                          "target_reps": 10, "target_rom": 120})
    assert r.status_code in (200, 201), r.text
    return account


def stored_session(client, patient_id, *, quality=80.0, faults=("Keep your back straight",),
                   n_incomplete=2):
    with client.db_factory() as db:
        s = SessionModel(patient_id=patient_id, exercise="elbow_flexion", total_reps=2,
                         mean_rom=110.0, mean_quality=quality,
                         date=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                         session_uuid=str(uuid.uuid4()),
                         raw_json=json.dumps({"summary": {"n_incomplete": n_incomplete}}))
        db.add(s)
        db.flush()
        for n in (1, 2):
            r = Rep(session_id=s.id, rep_number=n, max_angle=160.0, min_angle=50.0, rom=110.0,
                    duration_s=0.8 if n == 1 else 3.0, quality_score=quality)
            db.add(r)
            db.flush()
            for text in faults:
                db.add(Fault(rep_id=r.id, fault_text=text))
        db.commit()
        return s.id


def other_clinician_headers():
    """A valid clinician token for a clinician NOT assigned to the patient."""
    token = jwt.encode({"sub": "DROTHER", "role": "clinician",
                        "exp": datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(minutes=5)},
                       __import__("os").environ["CLINICIAN_JWT_SECRET"], algorithm="HS256")
    return {"Authorization": "Bearer " + token}


def insights_for(client, session_id):
    with client.db_factory() as db:
        s = db.get(SessionModel, session_id)
        body = copy.deepcopy(INSIGHTS_EXAMPLE)
        body["session_id"] = session_id
        body["request_id"] = agents_integration.event_request_id(s)
        return body


def test_event_matches_the_agents_contract(client):
    account = prescribed(client)
    sid = stored_session(client, account["patient"]["id"])
    with client.db_factory() as db:
        event = agents_integration._build_event(db, db.get(SessionModel, sid))
    jsonschema.validate(event, EVENT_SCHEMA)
    assert event["event"] == "session.completed"
    assert event["session"]["mean_quality"] == 0.8               # 0-100 scorer value -> 0-1
    assert event["session"]["incomplete_attempts"] == 2
    rep = event["session"]["reps"][0]
    assert rep["quality_score"] == 0.8
    assert [f["code"] for f in rep["faults"]] == ["TRUNK_LEAN"]   # sentence -> stable code


def test_callback_needs_the_agent_key(client, agent_key):
    account = prescribed(client)
    sid = stored_session(client, account["patient"]["id"])
    body = insights_for(client, sid)
    assert client.post(f"/api/sessions/{sid}/insights", json=body).status_code == 401
    assert client.post(f"/api/sessions/{sid}/insights", json=body,
                       headers={"X-Agent-Key": "wrong"}).status_code == 401
    r = client.post(f"/api/sessions/{sid}/insights", json=body, headers=agent_key)
    assert r.status_code == 200, r.text


def test_only_the_assigned_clinician_sees_and_reviews_insights(client, agent_key):
    account = prescribed(client)
    sid = stored_session(client, account["patient"]["id"])
    client.post(f"/api/sessions/{sid}/insights", json=insights_for(client, sid), headers=agent_key)

    assert client.get(f"/api/sessions/{sid}/insights").status_code == 401
    assert client.get(f"/api/sessions/{sid}/insights", headers=other_clinician_headers()).status_code == 404
    mine = client.get(f"/api/sessions/{sid}/insights", headers=headers(clinician(client)))
    assert mine.status_code == 200, mine.text
    insight_id = mine.json()["id"]
    assert client.post(f"/api/insights/{insight_id}/review", headers=other_clinician_headers(),
                       json={"status": "approve", "edited_message": "x"}).status_code == 404


def test_patient_sees_coaching_only_after_approval(client, agent_key):
    account = prescribed(client)
    sid = stored_session(client, account["patient"]["id"])
    client.post(f"/api/sessions/{sid}/insights", json=insights_for(client, sid), headers=agent_key)
    assert client.get("/patient/me/coaching", headers=headers(account)).json()["message"] is None

    doc = headers(clinician(client))
    insight_id = client.get(f"/api/sessions/{sid}/insights", headers=doc).json()["id"]
    assert client.post(f"/api/insights/{insight_id}/review", headers=doc,
                       json={"status": "approve", "edited_message": "  "}).status_code == 422
    ok = client.post(f"/api/insights/{insight_id}/review", headers=doc,
                     json={"status": "approve", "edited_message": "Well done. Keep your trunk upright."})
    assert ok.status_code == 200, ok.text
    assert client.get("/patient/me/coaching", headers=headers(account)).json()["message"] == \
        "Well done. Keep your trunk upright."
    # A late repeat of the callback does not overwrite the reviewed insight.
    again = client.post(f"/api/sessions/{sid}/insights", json=insights_for(client, sid), headers=agent_key)
    assert again.json().get("duplicate") is True


def test_sync_sends_each_new_session_to_the_agents_once(client, monkeypatch):
    sent = []
    monkeypatch.setattr(agents_integration, "send_session_event", sent.append)
    account = prescribed(client)
    session = {"session_uuid": str(uuid.uuid4()), "exercise": "elbow_flexion", "total_reps": 1,
               "mean_rom": 100.0, "mean_quality": 70.0, "date": "2026-12-15T10:00:00+00:00",
               "reps": [{"rep_number": 1, "max_angle": 150.0, "min_angle": 50.0, "rom": 100.0,
                         "duration_s": 2.0, "quality_score": 70.0, "faults": []}]}
    device = device_headers(client, account)
    first = client.post("/api/sync", json={"sessions": [session]}, headers=device)
    again = client.post("/api/sync", json={"sessions": [session]}, headers=device)
    assert first.json()["results"][0]["status"] == "stored"
    assert again.json()["results"][0]["status"] == "duplicate"
    assert sent == [first.json()["results"][0]["session_id"]]


def test_sync_refuses_another_patients_session_id(client, monkeypatch):
    monkeypatch.setattr(agents_integration, "send_session_event", lambda sid: None)
    a, b = register(client, "Fictional Patient A"), register(client, "Fictional Patient B")
    session = {"session_uuid": str(uuid.uuid4()), "exercise": "elbow_flexion", "total_reps": 0,
               "date": "2026-12-15T10:00:00+00:00", "reps": []}
    assert client.post("/api/sync", json={"sessions": [session]}, headers=device_headers(client, a)).status_code == 200
    r = client.post("/api/sync", json={"sessions": [session]}, headers=device_headers(client, b))
    assert r.status_code == 409                                   # and A's session id is not revealed
    assert "session_id" not in r.text


def test_dispatch_is_off_by_default_and_never_raises(client, monkeypatch):
    calls = []
    monkeypatch.setattr(agents_integration.requests, "post", lambda *a, **k: calls.append(a))
    monkeypatch.delenv("AGENTS_ENABLED", raising=False)
    agents_integration.send_session_event(1)                     # off: nothing sent
    monkeypatch.setenv("AGENTS_ENABLED", "true")
    monkeypatch.delenv("N8N_WEBHOOK_URL", raising=False)
    agents_integration.send_session_event(1)                     # no URL: nothing sent
    monkeypatch.setenv("N8N_WEBHOOK_URL", "http://n8n.invalid/webhook/session-completed")
    agents_integration.send_session_event(999999)                # unknown session: logged, no raise
    assert calls == []
