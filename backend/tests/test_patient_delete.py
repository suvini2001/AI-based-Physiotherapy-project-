"""Only the patient can delete their account; a clinician can only take a patient
off their own list. Fictional data only."""
from test_web_api import PASSWORD, client, clinician, headers, link, register  # noqa: F401 (fixture)


def login(client, code, password):
    return client.post("/patient/login-secure", json={"patient_id": code, "password": password})


def ids(client, doc):
    return [p["id"] for p in client.get("/api/patients", headers=doc).json()]


def prescribed(client):
    account = register(client)
    doc = link(client, account)
    r = client.post("/api/prescriptions", headers=doc, json={
        "patient_id": account["patient"]["id"], "exercise": "elbow_flexion", "target_reps": 5})
    assert r.status_code == 200, r.text
    return account, doc


def test_patient_deletes_own_account_with_password(client):
    account, doc = prescribed(client)
    pid, code = account["patient"]["id"], account["patient"]["patient_id"]
    assert client.post("/patient/me/delete", headers=headers(account),
                       json={"password": "wrong"}).status_code == 403
    assert client.post("/patient/me/delete", headers=headers(account),
                       json={"password": PASSWORD}).status_code == 204
    assert login(client, code, PASSWORD).status_code == 401
    assert pid not in ids(client, doc)
    assert client.get(f"/api/patients/{pid}/sessions", headers=doc).status_code == 404


def test_clinician_cannot_delete_a_patient(client):
    account, doc = prescribed(client)
    pid = account["patient"]["id"]
    assert client.delete(f"/api/patients/{pid}", headers=doc).status_code in (404, 405)  # no such route
    assert client.post("/patient/me/delete", headers=doc, json={"password": PASSWORD}).status_code == 401
    assert login(client, account["patient"]["patient_id"], PASSWORD).status_code == 200


def test_clinician_removes_patient_from_own_list_only(client):
    account, doc = prescribed(client)
    pid = account["patient"]["id"]
    assert client.delete(f"/api/patients/{pid}/link", headers=doc).status_code == 204
    assert pid not in ids(client, doc)
    assert client.get(f"/api/patients/{pid}/sessions", headers=doc).status_code == 403
    assert client.delete(f"/api/patients/{pid}/link", headers=doc).status_code == 404
    # the patient's account and records are untouched
    assert login(client, account["patient"]["patient_id"], PASSWORD).status_code == 200
    me = client.get("/patient/me", headers=headers(account)).json()
    assert me["has_prescription"] is True


def test_delete_needs_sign_in(client):
    account, _ = prescribed(client)
    assert client.post("/patient/me/delete", json={"password": PASSWORD}).status_code == 401
