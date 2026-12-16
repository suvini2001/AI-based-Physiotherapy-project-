"""Find why GET /api/patients returns 500 on this database.

Run from the backend folder with the venv active (uvicorn can stay running):
    python diagnose_patients.py

Reads the same backend/.env as the server, runs the patient-list code for every
clinician account, and prints the full error if one fails. Changes nothing.
"""
import traceback

from dotenv import load_dotenv

load_dotenv()

import main  # noqa: E402  (connects to the same database as the server)
from database import SessionLocal  # noqa: E402
from models import Physio  # noqa: E402
from sqlalchemy import inspect  # noqa: E402


def column_types(db, table):
    try:
        return {c["name"]: str(c["type"]) for c in inspect(db.get_bind()).get_columns(table)}
    except Exception as exc:  # table missing
        return f"cannot read ({type(exc).__name__}: {exc})"


def main_check():
    db = SessionLocal()
    print("Database:", db.get_bind().url.render_as_string(hide_password=True))
    print("physio_patient columns:", column_types(db, "physio_patient"))
    print("sessions.date type:", (column_types(db, "sessions") or {}).get("date"))

    accounts = [{"id": pid, "name": acc["name"]} for pid, acc in main.PHYSIO_ACCOUNTS.items()]
    accounts += [{"id": row.physio_id, "name": row.name} for row in db.query(Physio).all()]
    print("Clinician accounts found:", [a["id"] for a in accounts] or "none")
    try:
        print("Patients in database:", db.query(main.Patient).count())
    except Exception:
        db.rollback()
        print("FAIL reading the patients table: this is the error behind the 500:\n")
        traceback.print_exc()
        db.close()
        return

    failed = False
    for account in accounts:
        try:
            rows = main.list_patients(db=db, physio=account)
            print(f"OK   {account['id']}: patient list built ({len(rows)} rows)")
        except Exception:
            failed = True
            db.rollback()
            print(f"FAIL {account['id']}: this is the error behind the 500:\n")
            traceback.print_exc()
            print()
            break
    if not failed:
        print("\nNo error reproduced. Send the uvicorn lines around the next 500 instead.")
    db.close()


if __name__ == "__main__":
    main_check()
