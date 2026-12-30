"""
scripts/create_device.py
Give one laptop/phone a long-lived key so it can sync sessions for one patient.

Usage (from the repo root; uses the same database as the server):
  python scripts/create_device.py <patient_id> "Chamodi's laptop"

It prints a DEVICE_TOKEN. Put it in the environment of the program that
uploads sessions (the same place you set API_BASE). Keep it secret: anyone
with this key can upload sessions for that patient. It is shown only once: the
database keeps only its SHA-256 hash, so a lost key cannot be looked up, only
replaced by a new device.
To cut a stolen device off, set revoked_at on its row in the devices table.
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))   # must come first: repo root also has a main.py

from dotenv import load_dotenv
# Read the same settings files the server reads (.env.local first, then backend/.env).
# A value already set in your PowerShell window always wins.
load_dotenv(dotenv_path=ROOT / ".env.local")
load_dotenv(dotenv_path=ROOT / "backend" / ".env")

from database import SessionLocal          # noqa: E402
from models import Patient                 # noqa: E402
from sync import new_device                # noqa: E402


def main():
    if len(sys.argv) < 2 or not sys.argv[1].isdigit():
        print(__doc__)
        sys.exit(1)

    patient_id = int(sys.argv[1])
    label = sys.argv[2] if len(sys.argv) > 2 else "device"

    db = SessionLocal()
    try:
        if db.query(Patient).filter(Patient.id == patient_id).first() is None:
            print(f"No patient with id {patient_id}")
            sys.exit(1)
        device, token = new_device(patient_id, label)   # only the key's hash is stored
        db.add(device)
        db.commit()
    finally:
        db.close()

    print("\nDevice created.\n")
    print(f"  DEVICE_TOKEN={token}\n")
    print("Set it before running the laptop program, for example in PowerShell:")
    print(f'  $env:DEVICE_TOKEN="{token}"')


if __name__ == "__main__":
    main()