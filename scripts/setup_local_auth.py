"""Add the local sign-in settings the backend needs to backend/.env.

Run from the repo root with the venv active:
    python scripts/setup_local_auth.py

Adds PATIENT_JWT_SECRET, CLINICIAN_JWT_SECRET, CLINICIAN_ID, CLINICIAN_NAME and
CLINICIAN_PASSWORD_HASH if they are missing. Keys already in .env are left alone.
Nothing secret is printed. Never commit .env.
"""
import getpass
import secrets
from pathlib import Path

from argon2 import PasswordHasher

ENV = Path(__file__).resolve().parents[1] / "backend" / ".env"


def existing_keys(text):
    keys = set()
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            keys.add(line.split("=", 1)[0].strip())
    return keys


def main():
    text = ENV.read_text(encoding="utf-8") if ENV.exists() else ""
    have = existing_keys(text)
    new = {}
    if "PATIENT_JWT_SECRET" not in have:
        new["PATIENT_JWT_SECRET"] = secrets.token_urlsafe(48)
    if "CLINICIAN_JWT_SECRET" not in have:
        new["CLINICIAN_JWT_SECRET"] = secrets.token_urlsafe(48)
    if "CLINICIAN_ID" not in have:
        new["CLINICIAN_ID"] = "DR001"
    if "CLINICIAN_NAME" not in have:
        new["CLINICIAN_NAME"] = "Demo Clinician"
    if "CLINICIAN_PASSWORD_HASH" not in have:
        password = getpass.getpass("Choose a clinician password (12+ characters, hidden): ")
        if not 12 <= len(password) <= 128:
            raise SystemExit("Password must be 12-128 characters.")
        if password != getpass.getpass("Type it again: "):
            raise SystemExit("Passwords do not match.")
        new["CLINICIAN_PASSWORD_HASH"] = PasswordHasher().hash(password)
    if not new:
        print("Nothing to add: backend/.env already has all the sign-in settings.")
        return
    prefix = "" if not text or text.endswith("\n") else "\n"
    # Single quotes stop python-dotenv from treating the '$' in the hash as a variable.
    lines = "".join(f"{key}='{value}'\n" for key, value in new.items())
    with ENV.open("a", encoding="utf-8") as handle:
        handle.write(prefix + lines)
    print("Added to backend/.env:", ", ".join(new))
    if "CLINICIAN_ID" in new:
        print("Clinician sign-in ID: DR001 (with the password you just chose).")
    print("Restart uvicorn so it reads the new settings.")


if __name__ == "__main__":
    main()
