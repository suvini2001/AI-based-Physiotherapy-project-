"""Regression tests for the December 2026 code review. Fictional data only."""
import hashlib
import secrets

import pytest

# test_web_api first: importing it sets the test clinician and signing keys that
# main reads when it is imported. Importing main before it breaks this file when
# it runs on its own.
from test_web_api import PASSWORD, client, clinician, device_headers, headers, link, register  # noqa: F401, I001

import ai_adapter  # noqa: E402
import main  # noqa: E402
import sync  # noqa: E402
from models import Device  # noqa: E402

NEW = "Fresh" + secrets.token_hex(6) + "9"


def make_device(client, account):
    device, token = sync.new_device(account["patient"]["id"], "review test")
    with client.db_factory() as db:
        db.add(device)
        db.commit()
    return token


def device_login(client, token):
    return client.post("/api/device/login", json={"device_token": token})


# ---------------------------------------------------------------- 1. removed clinician stays removed
def test_no_startup_backfill_can_regrant_access():
    import assignments
    import inspect
    assert not hasattr(assignments, "backfill_from_prescriptions")
    assert "backfill" not in inspect.getsource(main).split("# CONFIGURATION")[0].replace(
        "No assignment backfill", "")


def test_patient_can_remove_a_prescribing_clinician(client):
    account = register(client)
    doc = headers(clinician(client))
    link(client, account, doc)
    pid = account["patient"]["id"]
    assert client.post("/api/prescriptions", headers=doc, json={
        "patient_id": pid, "exercise": "elbow_flexion", "target_reps": 5}).status_code == 200
    me = client.get("/auth/me", headers=doc).json()["id"]
    assert client.delete(f"/patient/me/physios/{me}", headers=headers(account)).status_code == 204
    assert client.get(f"/api/patients/{pid}/sessions", headers=doc).status_code == 403


# ---------------------------------------------------------------- 2. device tokens
def test_device_key_is_stored_only_as_a_hash(client):
    account = register(client)
    token = make_device(client, account)
    with client.db_factory() as db:
        row = db.query(Device).one()
        assert row.token_hash == hashlib.sha256(token.encode()).hexdigest()
        assert token not in row.device_token
        placeholder, digest = row.device_token, row.token_hash
    assert device_login(client, token).status_code == 200
    # neither the stored hash nor the placeholder works as a key
    assert device_login(client, digest).status_code == 401
    assert device_login(client, placeholder).status_code == 401


def test_old_plain_key_still_works_once_and_is_moved_to_a_hash(client):
    account = register(client)
    plain = "legacy-" + secrets.token_hex(16)
    with client.db_factory() as db:
        db.add(Device(patient_id=account["patient"]["id"], device_token=plain, label="old"))
        db.commit()
    assert device_login(client, plain).status_code == 200
    with client.db_factory() as db:
        row = db.query(Device).one()
        assert row.token_hash == hashlib.sha256(plain.encode()).hexdigest()
        assert row.device_token != plain
    assert device_login(client, plain).status_code == 200        # found by hash now


def test_device_token_only_works_on_device_routes(client):
    account = register(client)
    device = device_headers(client, account)
    for method, path in [("get", "/patient/me"), ("get", "/patient/me/sessions"),
                         ("post", "/patient/me/share-code"), ("get", "/patient/me/physios"),
                         ("get", "/patient/me/feedback")]:
        assert getattr(client, method)(path, headers=device).status_code == 403, path
    # what a device needs still works
    assert client.get("/patient/me/prescription", headers=device).status_code == 200
    assert client.post("/patient/me/ws-ticket", headers=device).status_code == 200
    assert client.post("/api/sync", headers=device, json={"sessions": []}).status_code == 200


def test_password_reset_revokes_devices(client, monkeypatch):
    import patient_accounts
    sent = []
    monkeypatch.setattr(patient_accounts, "send_email", lambda to, subject, body: sent.append(body))
    account = register(client)
    token = make_device(client, account)
    assert device_login(client, token).status_code == 200
    client.post("/auth/patient/forgot-password", json={"identifier": account["patient"]["patient_id"]})
    reset = sent[0].split("token=")[1].split()[0]
    assert client.post("/auth/patient/reset-password",
                       json={"token": reset, "new_password": NEW}).status_code == 200
    assert device_login(client, token).status_code == 401


# ---------------------------------------------------------------- 3. forwarded-for spoofing
def test_forwarded_for_is_ignored_without_trust_proxy(client, monkeypatch):
    monkeypatch.delenv("TRUST_PROXY", raising=False)
    codes = [client.post("/patient/login-secure", json={"patient_id": "PT000001", "password": "x"},
                         headers={"X-Forwarded-For": f"10.0.0.{i}"}).status_code for i in range(30)]
    assert 429 in codes


def test_forwarded_for_is_used_behind_a_trusted_proxy(client, monkeypatch):
    monkeypatch.setenv("TRUST_PROXY", "1")
    codes = [client.post("/patient/login-secure", json={"patient_id": "PT000001", "password": "x"},
                         headers={"X-Forwarded-For": f"10.0.0.{i}"}).status_code for i in range(30)]
    assert 429 not in codes          # each address is its own client


# ---------------------------------------------------------------- 5. audit
def test_dashboard_views_are_audited(client):
    account = register(client)
    doc = headers(clinician(client))
    link(client, account, doc)
    pid = account["patient"]["id"]
    client.get(f"/api/patients/{pid}/sessions", headers=doc)
    client.get(f"/api/patients/{pid}/fault-counts", headers=doc)
    actions = {e["action"] for e in client.get("/api/audit-log", headers=doc).json()}
    assert {"view_sessions", "view_fault_counts"} <= actions
    assert client.get("/api/audit-log?limit=100000", headers=doc).status_code == 422


# ---------------------------------------------------------------- 6. upload limits
def test_upload_limits(client, monkeypatch, tmp_path):
    monkeypatch.setattr(sync, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setattr(sync, "MAX_OPEN_UPLOADS", 2)
    account = register(client)
    device = device_headers(client, account)
    assert client.put(f"/api/upload/u1/chunk/{sync.MAX_CHUNKS}", headers=device,
                      content=b"x").status_code == 400
    big = client.post("/api/upload/u1/complete", headers=device,
                      json={"total_chunks": 10 ** 9, "sha256": "0" * 64})
    assert big.status_code == 422
    # status does not create folders, so it cannot be used to fill the disk either
    client.get("/api/upload/nothing/status", headers=device)
    assert not (tmp_path / "uploads" / str(account["patient"]["id"]) / "nothing").exists()
    assert client.put("/api/upload/a/chunk/0", headers=device, content=b"x").status_code == 200
    assert client.put("/api/upload/b/chunk/0", headers=device, content=b"x").status_code == 200
    assert client.put("/api/upload/a/chunk/1", headers=device, content=b"y").status_code == 200
    assert client.put("/api/upload/c/chunk/0", headers=device, content=b"x").status_code == 507
    done = client.post("/api/upload/a/complete", headers=device,
                       json={"total_chunks": 2, "sha256": hashlib.sha256(b"xy").hexdigest()})
    assert done.status_code == 200, done.text


# ---------------------------------------------------------------- 7. worker start outside the lock
def test_worker_starts_without_holding_the_adapter_lock(monkeypatch):
    held = []

    class FakeWorker:
        closed = False

        def __init__(self, python):
            pass

        def call(self, message):
            if message.get("op") == "start":
                # another thread (e.g. a /frame request) must be able to take the
                # adapter lock while this worker is starting
                import threading
                result = []

                def other():
                    ok = adapter.lock.acquire(timeout=1)
                    result.append(ok)
                    if ok:
                        adapter.lock.release()

                t = threading.Thread(target=other)
                t.start()
                t.join()
                held.append(result[0])
            return {"source": "research_pipeline"}

        def close(self):
            self.closed = True

    monkeypatch.setattr(ai_adapter, "Worker", FakeWorker)
    adapter = ai_adapter.AIAdapter()
    monkeypatch.setattr(adapter, "status", lambda: {"available": True})
    out = adapter.start(1, {"exercise": "elbow_flexion", "target_reps": 5}, "right")
    assert held[-1] is True
    assert out["session_id"] in adapter.sessions and not adapter.starting
    with pytest.raises(ai_adapter.AIError) as err:
        adapter.start(1, {"exercise": "elbow_flexion", "target_reps": 5}, "right")
    assert err.value.status == 409
    adapter.stop.set()


def test_patient_signup_is_rate_limited(client):
    codes = [client.post("/patient/register-secure", json={
        "name": "Fictional", "password": PASSWORD, "email": "p@example.org"}).status_code for _ in range(15)]
    assert codes[0] == 201 and 429 in codes


# ---------------------------------------------------------------- review round 2
def _upload(client, device, upload_id, data=b"abc"):
    assert client.put(f"/api/upload/{upload_id}/chunk/0", headers=device, content=data).status_code == 200
    return client.post(f"/api/upload/{upload_id}/complete", headers=device,
                       json={"total_chunks": 1, "sha256": hashlib.sha256(data).hexdigest()})


def test_finished_uploads_do_not_use_up_the_limit(client, monkeypatch, tmp_path):
    monkeypatch.setattr(sync, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setattr(sync, "MAX_OPEN_UPLOADS", 50)
    account = register(client)
    device = device_headers(client, account)
    for i in range(55):                                   # the reviewer's case: number 51 failed
        assert _upload(client, device, f"s{i}").status_code == 200, i
    folder = tmp_path / "uploads" / str(account["patient"]["id"]) / "s0"
    assert sorted(p.name for p in folder.iterdir()) == ["assembled.bin"]   # chunks deleted


def test_finished_upload_retry_and_late_chunk(client, monkeypatch, tmp_path):
    monkeypatch.setattr(sync, "UPLOAD_DIR", tmp_path / "uploads")
    account = register(client)
    device = device_headers(client, account)
    assert _upload(client, device, "u").status_code == 200
    again = client.post("/api/upload/u/complete", headers=device,
                        json={"total_chunks": 1, "sha256": hashlib.sha256(b"abc").hexdigest()})
    assert again.status_code == 200 and again.json()["status"] == "complete"   # retry is safe
    other = client.post("/api/upload/u/complete", headers=device,
                        json={"total_chunks": 1, "sha256": "0" * 64})
    assert other.status_code == 409
    assert client.put("/api/upload/u/chunk/1", headers=device, content=b"x").status_code == 409
    assert client.get("/api/upload/u/status", headers=device).json()["complete"] is True


def test_abandoned_uploads_expire(client, monkeypatch, tmp_path):
    import os
    import time
    monkeypatch.setattr(sync, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setattr(sync, "MAX_OPEN_UPLOADS", 2)
    account = register(client)
    device = device_headers(client, account)
    for name in ("a", "b"):
        assert client.put(f"/api/upload/{name}/chunk/0", headers=device, content=b"x").status_code == 200
    assert client.put("/api/upload/c/chunk/0", headers=device, content=b"x").status_code == 507
    old = time.time() - sync.STALE_UPLOAD_SECONDS - 60
    owner = tmp_path / "uploads" / str(account["patient"]["id"])
    for path in [owner / "a", *(owner / "a").iterdir()]:
        os.utime(path, (old, old))
    assert client.put("/api/upload/c/chunk/0", headers=device, content=b"x").status_code == 200
    assert not (owner / "a").exists()


def test_patient_upload_storage_is_capped(client, monkeypatch, tmp_path):
    monkeypatch.setattr(sync, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setattr(sync, "MAX_PATIENT_BYTES", 10)
    account = register(client)
    device = device_headers(client, account)
    assert _upload(client, device, "a", b"12345678").status_code == 200
    assert client.put("/api/upload/b/chunk/0", headers=device, content=b"12345").status_code == 507


def test_coaching_uses_the_browser_sign_in_check(client):
    account = register(client)
    assert client.get("/patient/me/coaching", headers=headers(account)).json() == {"message": None}
    device = device_headers(client, account)
    assert client.get("/patient/me/coaching", headers=device).status_code == 403
    old = headers(account)
    assert client.put("/patient/me/password", headers=old, json={
        "current_password": PASSWORD, "new_password": NEW}).status_code == 200
    assert client.get("/patient/me/coaching", headers=old).status_code == 401
