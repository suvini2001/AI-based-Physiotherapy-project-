"""
backend/assignments.py — which clinician looks after which patient.

The live channel only lets a clinician watch patients assigned to them
(Concept 6: "who may subscribe"). An assignment is a row in physio_patient.

Where assignments come from
  * a clinician who creates a patient or saves a prescription for them is
    assigned automatically (ensure_assignment)
  * at server start, every clinician who ever prescribed for a patient is
    assigned (backfill_from_prescriptions), so existing data keeps working

physio_patient.physio_id is the clinician's string id ("DR001"). The first
migration created it as an integer foreign key to physios.id, which could never
hold "DR001". fix_physio_id_column() changes it at start-up (and the Alembic
migration b1e7c0a4d2f9 does the same) — safe to run any number of times.
"""
from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

from models import PhysioPatient, Prescription


def is_assigned(db, physio_id: str, patient_id: int) -> bool:
    return db.query(PhysioPatient.id).filter(
        PhysioPatient.physio_id == str(physio_id),
        PhysioPatient.patient_id == int(patient_id),
    ).first() is not None


def ensure_assignment(db, physio_id: str, patient_id: int) -> bool:
    """Assign if not yet assigned. Returns True if a new row was added. Caller commits."""
    if is_assigned(db, physio_id, patient_id):
        return False
    db.add(PhysioPatient(physio_id=str(physio_id), patient_id=int(patient_id)))
    db.flush()
    return True


def assigned_patient_ids(db, physio_id: str) -> set[int]:
    return {pid for (pid,) in db.query(PhysioPatient.patient_id).filter(
        PhysioPatient.physio_id == str(physio_id)).all()}


def backfill_from_prescriptions(db) -> int:
    """Every clinician who prescribed for a patient is assigned to them."""
    pairs = db.query(Prescription.prescribed_by, Prescription.patient_id).filter(
        Prescription.prescribed_by.isnot(None)).distinct().all()
    added = sum(1 for physio_id, patient_id in pairs if ensure_assignment(db, physio_id, patient_id))
    db.commit()
    return added


def _fix(conn):
    insp = inspect(conn)
    if "physio_patient" not in insp.get_table_names():
        return
    col = next((c for c in insp.get_columns("physio_patient") if c["name"] == "physio_id"), None)
    if col is None or "CHAR" in str(col["type"]).upper() or "TEXT" in str(col["type"]).upper():
        return
    if conn.dialect.name == "postgresql":
        for fk in insp.get_foreign_keys("physio_patient"):
            if fk.get("constrained_columns") == ["physio_id"] and fk.get("name"):
                conn.execute(text(f'ALTER TABLE physio_patient DROP CONSTRAINT "{fk["name"]}"'))
        conn.execute(text(
            "ALTER TABLE physio_patient ALTER COLUMN physio_id TYPE VARCHAR(20) "
            "USING physio_id::varchar"))
    # SQLite stores any value in any column, so nothing to change there.


def fix_physio_id_column(bind):
    """bind: an Engine or an open Connection."""
    if isinstance(bind, Engine):
        with bind.begin() as conn:
            _fix(conn)
    else:
        _fix(bind)
