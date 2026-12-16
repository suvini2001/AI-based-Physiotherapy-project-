"""Clinician-added patients can sign in; clinicians can reset a patient's sign-in."""
import secrets

from test_web_api import PASSWORD, client, headers, register  # noqa: F401  (client is a fixture)


def clinician(client, name="Fictional Clinician"):
    r = client.post("/auth/register", json={"name": name, "password": secrets.token_urlsafe(16)})
    assert r.status_code == 201, r.text
    return r.json()


def login(client, code, password):
    return client.post("/patient/login-secure", json={"patient_id": code, "password": password})


def test_clinician_added_patient_can_sign_in(client):
    doc = clinician(client)
    r = client.post("/api/patients", headers=headers(doc), json={"name": "Fictional Added Patient"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["patient_id"].startswith("PT") and len(body["patient_id"]) == 8
    temp = body["temporary_password"]
    assert len(temp) >= 12 and any(c.isdigit() for c in temp) and any(c.isalpha() for c in temp)
    assert login(client, body["patient_id"].lower(), temp).status_code == 200
    assert login(client, body["patient_id"], "wrong-password-1").status_code == 401
    rows = client.get("/api/patients", headers=headers(doc)).json()
    row = next(r for r in rows if r["id"] == body["id"])
    assert row["patient_id"] == body["patient_id"] and row["assigned_to_me"] is True


def test_add_patient_needs_a_name(client):
    doc = clinician(client)
    assert client.post("/api/patients", headers=headers(doc), json={"name": "  "}).status_code == 400


def test_reset_login_gives_new_password_and_old_one_stops_working(client):
    doc = clinician(client)
    body = client.post("/api/patients", headers=headers(doc), json={"name": "Fictional"}).json()
    reset = client.post(f"/api/patients/{body['id']}/reset-login", headers=headers(doc))
    assert reset.status_code == 200
    new = reset.json()
    assert new["patient_id"] == body["patient_id"]
    assert login(client, body["patient_id"], body["temporary_password"]).status_code == 401
    assert login(client, new["patient_id"], new["temporary_password"]).status_code == 200


def test_reset_login_only_by_assigned_clinician(client):
    owner = clinician(client)
    other = clinician(client, "Another Fictional Clinician")
    body = client.post("/api/patients", headers=headers(owner), json={"name": "Fictional"}).json()
    assert client.post(f"/api/patients/{body['id']}/reset-login", headers=headers(other)).status_code == 403
    assert client.post("/api/patients/99999/reset-login", headers=headers(owner)).status_code == 404


def test_reset_login_for_patient_without_id_assigns_one(client):
    from models import Patient
    with client.db_factory() as db:
        old = Patient(name="Old Fictional Patient")   # e.g. made before sign-in existed
        db.add(old)
        db.commit()
        old_id = old.id
    doc = clinician(client)
    reset = client.post(f"/api/patients/{old_id}/reset-login", headers=headers(doc))
    assert reset.status_code == 200
    new = reset.json()
    assert new["patient_id"].startswith("PT")
    assert login(client, new["patient_id"], new["temporary_password"]).status_code == 200
    rows = client.get("/api/patients", headers=headers(doc)).json()
    assert next(r for r in rows if r["id"] == old_id)["assigned_to_me"] is True


def test_self_registered_patient_still_works(client):
    account = register(client)
    assert login(client, account["patient"]["patient_id"], PASSWORD).status_code == 200
