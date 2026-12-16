"""Permanently delete a patient and everything recorded about them.

The audit log is kept (who did what, when), but no longer points at the patient.
"""
import shutil

from agents_integration import AgentInsight
from models import (AuditLog, Device, Fault, Patient, PhysioPatient, Prescription, Rep,
                    Session as SessionModel, SessionFeedback)
from replay import replay_dir, upload_dir


def delete_patient_records(db, patient: Patient) -> None:
    """Delete the patient's rows, children first. The caller commits."""
    pid = patient.id
    session_ids = db.query(SessionModel.id).filter(SessionModel.patient_id == pid)
    rep_ids = db.query(Rep.id).filter(Rep.session_id.in_(session_ids))

    def remove(model, condition):
        db.query(model).filter(condition).delete(synchronize_session=False)

    remove(Fault, Fault.rep_id.in_(rep_ids))
    remove(Rep, Rep.session_id.in_(session_ids))
    remove(AgentInsight, AgentInsight.session_id.in_(session_ids))
    remove(SessionFeedback, SessionFeedback.patient_id == pid)
    remove(SessionModel, SessionModel.patient_id == pid)
    for model in (Prescription, Device, PhysioPatient):
        remove(model, model.patient_id == pid)
    db.query(AuditLog).filter(AuditLog.patient_id == pid).update(
        {AuditLog.patient_id: None}, synchronize_session=False)
    remove(Patient, Patient.id == pid)


def delete_patient_files(patient_id: int) -> None:
    """Skeleton replays and uploaded chunks. Call only after the commit succeeded."""
    for root in (replay_dir(), upload_dir()):
        shutil.rmtree(root / str(int(patient_id)), ignore_errors=True)
