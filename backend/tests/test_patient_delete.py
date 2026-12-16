"""Clinicians can permanently delete a patient profile."""
from test_patient_logins import clinician, login
from test_web_api import client, headers  # noqa: F401  (client is a fixture)


def add(client, doc):
    r = client.post("/api/patients", headers=headers(doc), json={"name": "Fictional Patient"})
    assert r.status_code == 200, r.text
    body = r.json()
    r = client.post("/api/prescriptions", headers=headers(doc), json={
        "patient_id": body["id"], "exercise": "elbow_flexion", "target_reps": 5})
    assert r.status_code == 200, r.text
    return body


def ids(client, doc):
    return [p["id"] for p in client.get("/api/patients", headers=headers(doc)).json()]


def test_assigned_clinician_can_delete(client):
    doc = clinician(client)
    patient = add(client, doc)
    url = f"/api/patients/{patient['id']}"
    assert client.delete(url, headers=headers(doc)).status_code == 204
    assert patient["id"] not in ids(client, doc)
    assert login(client, patient["patient_id"], patient["temporary_password"]).status_code == 401
    assert client.delete(url, headers=headers(doc)).status_code == 404
    assert add(client, doc)["id"] != patient["id"]


def test_other_clinician_cannot_delete(client):
    owner, other = clinician(client), clinician(client, "Another Clinician")
    patient = add(client, owner)
    r = client.delete(f"/api/patients/{patient['id']}", headers=headers(other))
    assert r.status_code == 403
    assert patient["id"] in ids(client, owner)


def test_delete_needs_sign_in(client):
    patient = add(client, clinician(client))
    assert client.delete(f"/api/patients/{patient['id']}").status_code == 401
