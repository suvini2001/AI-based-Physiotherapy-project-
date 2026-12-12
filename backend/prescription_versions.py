"""
Prescription versions: add the new columns to an existing database.

New columns
  prescriptions.version              1, 2, 3 ... counted per patient
  prescriptions.prescribed_by        which clinician saved it
  sessions.prescription_version      which version the patient was following

Create_all() only builds missing TABLES, never missing columns, so this runs
at server start (and from the Alembic migration). It is safe to run any number
of times: it only changes what is missing.
"""
from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine


def _columns(insp, table):
    return {c["name"] for c in insp.get_columns(table)}


def _apply(conn):
    insp = inspect(conn)
    tables = set(insp.get_table_names())

    if "prescriptions" in tables:
        cols = _columns(insp, "prescriptions")
        if "version" not in cols:
            conn.execute(text(
                "ALTER TABLE prescriptions ADD COLUMN version INTEGER NOT NULL DEFAULT 1"))
            _number_existing_rows(conn)
        if "prescribed_by" not in cols:
            conn.execute(text(
                "ALTER TABLE prescriptions ADD COLUMN prescribed_by VARCHAR(20)"))

    if "sessions" in tables and "prescription_version" not in _columns(insp, "sessions"):
        conn.execute(text(
            "ALTER TABLE sessions ADD COLUMN prescription_version INTEGER"))


def _number_existing_rows(conn):
    """Old prescriptions were never numbered: number them 1, 2, 3 ... per patient, oldest first."""
    rows = conn.execute(text(
        "SELECT id, patient_id FROM prescriptions ORDER BY patient_id, id")).fetchall()
    counter = {}
    for row_id, patient_id in rows:
        counter[patient_id] = counter.get(patient_id, 0) + 1
        conn.execute(text("UPDATE prescriptions SET version = :v WHERE id = :i"),
                     {"v": counter[patient_id], "i": row_id})


def ensure_prescription_version_columns(bind):
    """bind: an Engine or an open Connection."""
    if isinstance(bind, Engine):
        with bind.begin() as conn:
            _apply(conn)
    else:
        _apply(bind)
