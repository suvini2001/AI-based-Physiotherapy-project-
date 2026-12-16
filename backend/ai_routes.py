"""Authenticated browser inference. Persistence only accepts private worker output."""
import asyncio
from datetime import datetime, timezone
import json
from typing import Literal

from fastapi import BackgroundTasks, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from ai_adapter import adapter, AIError, MAX_FRAME_BYTES
from models import Patient, Prescription, Session as SessionModel, Rep, Fault
from live import hub
import replay
from agents_integration import send_session_event


class StartAI(BaseModel):
    model_config = ConfigDict(extra='forbid')
    side: Literal['left', 'right'] = 'right'
    # Optional self-selected practice (no clinician prescription needed).
    exercise: Literal['elbow_flexion', 'shoulder_abduction'] | None = None
    target_reps: int = Field(5, ge=1, le=50)


def prescription_version_of(db, prescription):
    """Version number of the prescription a session followed (None for self-selected practice)."""
    row_id = prescription.get('id') if isinstance(prescription, dict) else None
    row = db.get(Prescription, row_id) if isinstance(row_id, int) else None
    return row.version if row is not None else None


def result_summary(summary):
    """Patient-facing end-of-session summary built only from private worker output."""
    return dict(exercise=summary.get('exercise'), side=summary.get('side'), completed=summary.get('completed'),
                calibrated=summary.get('calibrated'), total_reps=summary.get('total_reps', 0),
                mean_rom=summary.get('mean_rom'), mean_quality=summary.get('mean_quality'),
                reps=summary.get('reps', []))


def install_ai_routes(app, current_patient, current_physio, get_db, latest_prescription, is_assigned=None):
    @app.exception_handler(AIError)
    async def ai_error_handler(request, error):
        headers = {'Retry-After': '1'} if error.status == 429 else None
        return JSONResponse(status_code=error.status, content={'detail': error.detail}, headers=headers)

    @app.post('/patient/me/ai-sessions', status_code=201)
    def start_ai(data: StartAI, patient: Patient = Depends(current_patient), db: Session = Depends(get_db)):
        if data.exercise is not None:
            return adapter.start(patient.id, dict(id=None, exercise=data.exercise, target_reps=data.target_reps,
                                                 target_rom=None, self_selected=True), data.side)
        prescription = latest_prescription(db, patient.id)
        if prescription is None:
            raise HTTPException(409, 'A clinician prescription is required')
        if prescription.exercise not in ('elbow_flexion', 'shoulder_abduction') or not isinstance(prescription.target_reps, int) or not 1 <= prescription.target_reps <= 50:
            raise HTTPException(409, 'Ask your clinician to update this prescription')
        return adapter.start(patient.id, dict(id=prescription.id, exercise=prescription.exercise,
                                             target_reps=prescription.target_reps, target_rom=prescription.target_rom), data.side)

    @app.post('/patient/me/ai-sessions/{session_id}/frame')
    async def frame(session_id: str, request: Request, patient: Patient = Depends(current_patient)):
        # Hold ownership lock while reading: at most one bounded image body per session.
        with adapter.owned(session_id, patient.id) as entry:
            if request.headers.get('content-type', '').split(';')[0] != 'image/jpeg':
                raise HTTPException(415, 'Content-Type must be image/jpeg')
            raw = bytearray()

            async def read_body():
                async for chunk in request.stream():
                    raw.extend(chunk)
                    if len(raw) > MAX_FRAME_BYTES:
                        raise HTTPException(413, 'Frame exceeds 256 KiB')

            try:
                # asyncio.wait_for, not asyncio.timeout: the latter needs Python 3.11+.
                await asyncio.wait_for(read_body(), timeout=5)
            except asyncio.TimeoutError:
                raise HTTPException(408, 'Frame upload timed out')
            result = await run_in_threadpool(adapter.frame_locked, entry, bytes(raw))
            if not entry.prescription.get('self_selected'):
                # Prescribed sessions: keep a skeleton recording for replay and
                # publish this frame to the doctor's live view. Practice
                # sessions stay private, as in /ai-live.
                if entry.recorder is None:
                    entry.recorder = replay.Recorder()
                entry.recorder.add(result)
                try:
                    hub.publish_measurement(patient.id, entry.id, result)
                except Exception:
                    pass        # the live view must never break the exercise itself
            return result

    @app.delete('/patient/me/ai-sessions/{session_id}')
    def discard(session_id: str, patient: Patient = Depends(current_patient)):
        return adapter.discard(session_id, patient.id)

    @app.post('/patient/me/ai-sessions/{session_id}/finish')
    def finish(session_id: str, background_tasks: BackgroundTasks, patient: Patient = Depends(current_patient),
               db: Session = Depends(get_db)):
        with adapter.owned(session_id, patient.id, wait=True) as entry:
            if entry.saved_id is not None:
                return {'saved': True, 'practice': bool(entry.prescription.get('self_selected')),
                        'session_id': entry.saved_id, 'total_reps': entry.summary['total_reps'],
                        'summary': result_summary(entry.summary)}
            if entry.summary is None:
                if entry.worker.closed:
                    raise HTTPException(409, 'Session was stopped without results')
                entry.summary = entry.worker.call({'op': 'finish'})
                entry.worker.close()
            summary = entry.summary
            if not summary['calibrated'] or not summary['reps']:
                return {'saved': False, 'reason': 'No calibrated complete repetitions to save', 'total_reps': 0,
                        'summary': result_summary(summary)}
            # This data originates only from our private process, never from the HTTP body.
            if summary['source']['pipeline'] != 'research_pipeline' or summary['source']['is_simulation']:
                raise HTTPException(409, 'Untrusted inference result')
            payload = {**summary, 'prescription': entry.prescription, 'inference_session_id': entry.id}
            saved = SessionModel(patient_id=patient.id, exercise=entry.prescription['exercise'],
                                 total_reps=summary['total_reps'], mean_rom=summary['mean_rom'],
                                 mean_quality=summary['mean_quality'], date=datetime.now(timezone.utc).isoformat(),
                                 prescription_version=prescription_version_of(db, entry.prescription),
                                 raw_json=json.dumps(payload, allow_nan=False))
            try:
                db.add(saved)
                db.flush()
                for measurement in summary['reps']:
                    rep = Rep(session_id=saved.id, **{key: measurement.get(key) for key in
                              ('rep_number', 'max_angle', 'min_angle', 'rom', 'duration_s', 'quality_score')})
                    db.add(rep)
                    db.flush()
                    for fault in measurement.get('faults', []):
                        db.add(Fault(rep_id=rep.id, fault_text=fault))
                db.commit()
            except Exception:
                db.rollback()
                raise
            entry.saved_id = saved.id
            try:
                replay.save(patient.id, saved.id, entry.recorder,
                            exercise=entry.prescription.get('exercise'), side=entry.prescription.get('side'))
            except OSError:
                pass            # the session is saved; only the replay is missing
            # Practice sessions are saved too; raw_json carries prescription.self_selected=True,
            # which the clinician dashboard shows as "Practice". Only prescribed sessions go to
            # the n8n agents (they draft the summary and coaching the physiotherapist reviews).
            if not entry.prescription.get('self_selected'):
                background_tasks.add_task(send_session_event, saved.id)
            return {'saved': True, 'practice': bool(entry.prescription.get('self_selected')),
                    'session_id': saved.id, 'total_reps': summary['total_reps'],
                    'summary': result_summary(summary)}

    @app.get('/api/patients/{patient_id}/ai-live')
    def live(patient_id: int, physio=Depends(current_physio), db: Session = Depends(get_db)):
        # Same rule as the live WebSocket: only the assigned clinician may watch.
        if is_assigned is not None and not is_assigned(db, physio['id'], patient_id):
            raise HTTPException(403, 'Not assigned to this patient')
        return adapter.live(patient_id)
