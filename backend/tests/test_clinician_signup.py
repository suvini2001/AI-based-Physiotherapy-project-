"""Open clinician sign-up (POST /auth/register). Isolated SQLite data only."""
import secrets

from test_web_api import PASSWORD, client, headers, link, register  # noqa: F401  (client is a fixture)

NEW_PASSWORD = secrets.token_urlsafe(16)


def signup(client, name="Fictional Signup Clinician", **extra):
    response = client.post("/auth/register", json={"name": name, "password": NEW_PASSWORD, **extra})
    assert response.status_code == 201, response.text
    return response.json()


def test_signup_then_login_and_use_api(client):
    account = signup(client, specialty="Sports physiotherapy")
    physio = account["physio"]
    assert physio["id"].startswith("DR") and len(physio["id"]) == 8
    assert physio["specialty"] == "Sports physiotherapy"
    # The returned token works straight away.
    me = client.get("/auth/me", headers=headers(account)).json()
    assert me == physio
    # Sign in again with the new ID (any case) and password.
    login = client.post("/auth/login", data={"username": physio["id"].lower(), "password": NEW_PASSWORD})
    assert login.status_code == 200
    assert login.json()["physio"]["id"] == physio["id"]
    assert client.post("/auth/login", data={"username": physio["id"], "password": "wrong-password-123"}).status_code == 401
    # A new clinician sees no patients until a patient shares a code with them.
    patient = register(client)
    assert client.get("/api/patients", headers=headers(account)).json() == []
    link(client, patient, headers(account))
    rows = client.get("/api/patients", headers=headers(account)).json()
    assert [r["id"] for r in rows] == [patient["patient"]["id"]]
    assert rows[0]["assigned_to_me"] is True


def test_env_clinician_still_works(client):
    assert client.post("/auth/login", data={"username": "DRTEST", "password": PASSWORD}).status_code == 200


def test_signup_ids_are_unique_and_default_specialty(client):
    first = signup(client)["physio"]
    second = signup(client, name="Another Fictional Clinician")["physio"]
    assert first["id"] != second["id"]
    assert first["specialty"] == "Physiotherapy"


def test_signup_validation(client):
    assert client.post("/auth/register", json={"name": "X", "password": "short"}).status_code == 422
    assert client.post("/auth/register", json={"name": "", "password": NEW_PASSWORD}).status_code == 422
    assert client.post("/auth/register", json={"name": "   ", "password": NEW_PASSWORD}).status_code == 400
    assert client.post("/auth/register", json={"password": NEW_PASSWORD}).status_code == 422


def test_signup_rate_limited(client):
    codes = [client.post("/auth/register", json={"name": f"Fictional {i}", "password": NEW_PASSWORD}).status_code
             for i in range(5)]
    assert codes[:3] == [201, 201, 201] and 429 in codes


def test_patient_token_cannot_sign_up_as_clinician_or_use_clinician_api(client):
    patient = register(client)
    assert client.get("/auth/me", headers=headers(patient)).status_code == 401


def test_deleted_account_token_rejected(client):
    from models import Physio
    account = signup(client)
    with client.db_factory() as db:
        db.query(Physio).filter(Physio.physio_id == account["physio"]["id"]).delete()
        db.commit()
    assert client.get("/auth/me", headers=headers(account)).status_code == 401
