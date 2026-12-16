"""Patients own their account: email password reset, share codes, and a clinician
can only see a patient who shared their record with them. Fictional data only."""
import re
import secrets
from datetime import datetime, timedelta

import pytest

import patient_accounts
from test_web_api import PASSWORD, client, clinician, headers, link, register  # noqa: F401 (fixture)

NEW = "Fresh" + secrets.token_hex(6) + "9"


@pytest.fixture
def mailbox(monkeypatch):
    """Captures reset emails instead of sending them."""
    sent = []
    monkeypatch.setattr(patient_accounts, "send_email",
                        lambda to, subject, body: sent.append({"to": to, "body": body}))
    return sent


def reset_token(mail):
    return re.search(r"token=([A-Za-z0-9_\-]+)", mail["body"]).group(1)


def login(client, code, password):
    return client.post("/patient/login-secure", json={"patient_id": code, "password": password})


def other_clinician(client):
    r = client.post("/auth/register", json={"name": "Fictional Newcomer", "password": NEW})
    assert r.status_code == 201, r.text
    return headers(r.json())


# ---------------------------------------------------------------- registration
def test_registration_needs_a_valid_email(client):
    base = {"name": "Fictional", "password": PASSWORD}
    assert client.post("/patient/register-secure", json=base).status_code == 422
    assert client.post("/patient/register-secure", json={**base, "email": "not-an-email"}).status_code == 422
    account = client.post("/patient/register-secure", json={**base, "email": " Me@Example.ORG "}).json()
    assert account["patient"]["email"] == "me@example.org"


# ---------------------------------------------------------------- password reset
def test_forgot_password_emails_a_one_time_link(client, mailbox):
    account = register(client)
    code = account["patient"]["patient_id"]
    r = client.post("/auth/patient/forgot-password", json={"identifier": code.lower()})
    assert r.status_code == 202
    assert len(mailbox) == 1 and mailbox[0]["to"] == "patient@example.org"
    assert code in mailbox[0]["body"]
    token = reset_token(mailbox[0])
    done = client.post("/auth/patient/reset-password", json={"token": token, "new_password": NEW})
    assert done.status_code == 200 and done.json()["patient_id"] == code
    assert login(client, code, NEW).status_code == 200
    assert login(client, code, PASSWORD).status_code == 401
    # the link works only once
    again = client.post("/auth/patient/reset-password", json={"token": token, "new_password": NEW + "x"})
    assert again.status_code == 400


def test_forgot_by_email_and_same_answer_for_unknown(client, mailbox):
    register(client)
    known = client.post("/auth/patient/forgot-password", json={"identifier": "PATIENT@example.org"})
    unknown = client.post("/auth/patient/forgot-password", json={"identifier": "nobody@example.org"})
    missing = client.post("/auth/patient/forgot-password", json={"identifier": "PT000000"})
    assert known.status_code == unknown.status_code == missing.status_code == 202
    assert known.json() == unknown.json() == missing.json()          # reveals nothing
    assert len(mailbox) == 1


def test_reset_ends_old_sign_ins_and_keeps_records(client, mailbox):
    account = register(client)
    pid = account["patient"]["id"]
    assert client.get("/patient/me", headers=headers(account)).status_code == 200
    client.post("/auth/patient/forgot-password", json={"identifier": account["patient"]["patient_id"]})
    client.post("/auth/patient/reset-password", json={"token": reset_token(mailbox[0]), "new_password": NEW})
    assert client.get("/patient/me", headers=headers(account)).status_code == 401   # old sign-in ended
    fresh = login(client, account["patient"]["patient_id"], NEW).json()
    assert fresh["patient"]["id"] == pid                                           # same record


def test_reset_rejects_expired_weak_and_unknown_tokens(client, mailbox):
    account = register(client)
    client.post("/auth/patient/forgot-password", json={"identifier": account["patient"]["patient_id"]})
    token = reset_token(mailbox[0])
    weak = client.post("/auth/patient/reset-password", json={"token": token, "new_password": "short"})
    assert weak.status_code == 422
    assert client.post("/auth/patient/reset-password",
                       json={"token": "x" * 40, "new_password": NEW}).status_code == 400
    from models import PasswordResetToken
    with client.db_factory() as db:
        db.query(PasswordResetToken).update({"expires_at": datetime.utcnow() - timedelta(minutes=1)})
        db.commit()
    assert client.post("/auth/patient/reset-password",
                       json={"token": token, "new_password": NEW}).status_code == 400


def test_a_new_request_cancels_the_previous_link(client, mailbox):
    account = register(client)
    for _ in range(2):
        client.post("/auth/patient/forgot-password", json={"identifier": account["patient"]["patient_id"]})
    first, second = reset_token(mailbox[0]), reset_token(mailbox[1])
    assert client.post("/auth/patient/reset-password", json={"token": first, "new_password": NEW}).status_code == 400
    assert client.post("/auth/patient/reset-password", json={"token": second, "new_password": NEW}).status_code == 200


def test_clinicians_cannot_reset_or_create_patient_logins(client):
    account = register(client)
    doc = link(client, account)
    pid = account["patient"]["id"]
    assert client.post(f"/api/patients/{pid}/reset-login", headers=doc).status_code in (404, 405)
    assert client.post("/api/patients", headers=doc, json={"name": "Fictional"}).status_code == 405
    # a clinician token is not a patient token either
    assert client.put("/patient/me/password", headers=doc,
                      json={"current_password": PASSWORD, "new_password": NEW}).status_code == 401


def test_patient_changes_own_email_and_password(client):
    account = register(client)
    h = headers(account)
    assert client.put("/patient/me/email", headers=h,
                      json={"email": "new@example.org", "password": "wrong"}).status_code == 403
    assert client.put("/patient/me/email", headers=h,
                      json={"email": "new@example.org", "password": PASSWORD}).json()["email"] == "new@example.org"
    assert client.put("/patient/me/password", headers=h,
                      json={"current_password": "wrong", "new_password": NEW}).status_code == 403
    changed = client.put("/patient/me/password", headers=h,
                         json={"current_password": PASSWORD, "new_password": NEW})
    assert changed.status_code == 200
    assert client.get("/patient/me", headers=h).status_code == 401              # old sign-in ended
    assert client.get("/patient/me", headers={"Authorization": "Bearer " + changed.json()["access_token"]}).status_code == 200
    assert login(client, account["patient"]["patient_id"], NEW).status_code == 200


# ---------------------------------------------------------------- share codes
def test_share_code_links_once_and_patient_can_remove_access(client):
    account = register(client)
    doc = headers(clinician(client))
    pid = account["patient"]["id"]
    assert client.get(f"/api/patients/{pid}/sessions", headers=doc).status_code == 403
    code = client.post("/patient/me/share-code", headers=headers(account)).json()["code"]
    assert re.fullmatch(r"[A-Z2-9]{4}-[A-Z2-9]{4}", code)
    linked = client.post("/api/patients/link", headers=doc, json={"code": code.lower().replace("-", " ")})
    assert linked.status_code == 200 and linked.json()["id"] == pid
    assert client.get(f"/api/patients/{pid}/sessions", headers=doc).status_code == 200
    # used up: another clinician cannot reuse it
    assert client.post("/api/patients/link", headers=other_clinician(client), json={"code": code}).status_code == 400
    physios = client.get("/patient/me/physios", headers=headers(account)).json()
    assert [p["id"] for p in physios] == ["DRTEST"]
    assert client.delete("/patient/me/physios/DRTEST", headers=headers(account)).status_code == 204
    assert client.get(f"/api/patients/{pid}/sessions", headers=doc).status_code == 403


def test_expired_share_code_is_refused(client):
    account = register(client)
    code = client.post("/patient/me/share-code", headers=headers(account)).json()["code"]
    from models import ShareCode
    with client.db_factory() as db:
        db.query(ShareCode).update({"expires_at": datetime.utcnow() - timedelta(minutes=1)})
        db.commit()
    assert client.post("/api/patients/link", headers=headers(clinician(client)),
                       json={"code": code}).status_code == 400


# ---------------------------------------------------------------- access control
def test_new_clinician_cannot_see_or_change_anyone(client):
    """The attacks from the review: a brand-new sign-up against another clinician's patient."""
    account = register(client)
    owner = link(client, account)
    pid = account["patient"]["id"]
    assert client.post("/api/prescriptions", headers=owner, json={
        "patient_id": pid, "exercise": "elbow_flexion", "target_reps": 5}).status_code == 200
    from models import Session as SessionModel
    with client.db_factory() as db:
        s = SessionModel(patient_id=pid, exercise="elbow_flexion", total_reps=5, date="2026-12-10")
        db.add(s)
        db.commit()
        sid = s.id
    intruder = other_clinician(client)
    assert client.get("/api/patients", headers=intruder).json() == []
    for path in (f"/api/patients/{pid}/sessions", f"/api/patients/{pid}/prescriptions",
                 f"/api/patients/{pid}/summary", f"/api/patients/{pid}/fault-counts",
                 f"/api/patients/{pid}/exercise-history", f"/api/patients/{pid}/ai-live",
                 f"/api/sessions/{sid}/reps", f"/api/sessions/{sid}/reps-audited",
                 f"/api/sessions/{sid}/feedback", f"/api/sessions/{sid}/replay",
                 f"/api/sessions/{sid}/insights"):
        # insights answers 404 to strangers on purpose (does not reveal the session)
        assert client.get(path, headers=intruder).status_code in (403, 404), path
    changed = client.post("/api/prescriptions", headers=intruder, json={
        "patient_id": pid, "exercise": "shoulder_abduction", "target_reps": 40})
    assert changed.status_code == 403
    assert client.post(f"/api/sessions/{sid}/feedback", headers=intruder,
                       json={"message": "Fictional"}).status_code == 403
    assert client.post("/api/ws-ticket", headers=intruder, json={"patient_id": pid}).status_code == 403
    # and the failed attempt did not give access
    assert client.get(f"/api/patients/{pid}/sessions", headers=intruder).status_code == 403
    history = client.get(f"/api/patients/{pid}/prescriptions", headers=owner).json()["prescriptions"]
    assert [(p["exercise"], p["target_reps"]) for p in history] == [("elbow_flexion", 5)]
