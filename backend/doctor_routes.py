"""Doctor-side read-only routes: everything a patient has done, in one request.

GET /api/patients/{patient_id}/exercise-history
    -> patient info, prescription, summary numbers (for KPI cards / charts),
       and every session with its reps and faults nested inside.

Installed from main.py with install_doctor_routes(...). It only reads data and
writes one audit-log entry, so it cannot change any patient measurement.
"""
import json
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import Depends, HTTPException, Query
from sqlalchemy.orm import Session

from models import Patient, Session as SessionModel, Rep, Fault

MAX_SESSIONS = 500


def _raw(session):
    try:
        data = json.loads(session.raw_json or '{}')
        return data if isinstance(data, dict) else {}
    except (ValueError, TypeError):
        return {}


def _mean(values):
    values = [v for v in values if v is not None]
    return round(sum(values) / len(values), 1) if values else None


def install_doctor_routes(app, current_physio, get_db, latest_prescription, audit,
                          require_patient_access=None):
    @app.get('/api/patients/{patient_id}/exercise-history')
    def exercise_history(patient_id: int,
                         exercise: Optional[str] = Query(None, max_length=60),
                         days: Optional[int] = Query(None, ge=1, le=3650),
                         db: Session = Depends(get_db), physio=Depends(current_physio)):
        if require_patient_access is not None:
            patient = require_patient_access(db, physio, patient_id)
        else:
            patient = db.get(Patient, patient_id)
        if patient is None:
            raise HTTPException(404, 'Patient not found')

        presc = latest_prescription(db, patient_id)
        presc_out = ({'exercise': presc.exercise, 'target_reps': presc.target_reps, 'target_rom': presc.target_rom,
                      'version': presc.version}
                     if presc else None)

        # Every exercise this patient has ever done (feeds the filter dropdown, ignores the filters).
        all_exercises = sorted(e for (e,) in db.query(SessionModel.exercise)
                               .filter(SessionModel.patient_id == patient_id).distinct() if e)

        query = db.query(SessionModel).filter(SessionModel.patient_id == patient_id)
        if exercise:
            query = query.filter(SessionModel.exercise == exercise)
        if days:
            # Dates are stored as ISO-8601 strings, so string comparison is chronological.
            query = query.filter(SessionModel.date >= (datetime.now(timezone.utc) - timedelta(days=days)).isoformat())
        sessions = query.order_by(SessionModel.id.desc()).limit(MAX_SESSIONS).all()
        session_ids = [s.id for s in sessions]

        # Two bulk queries instead of one query per session / rep.
        reps_by_session, faults_by_rep = {}, {}
        if session_ids:
            reps = (db.query(Rep).filter(Rep.session_id.in_(session_ids))
                    .order_by(Rep.session_id, Rep.rep_number).all())
            for rep in reps:
                reps_by_session.setdefault(rep.session_id, []).append(rep)
            rep_ids = [r.id for r in reps]
            if rep_ids:
                for fault in db.query(Fault).filter(Fault.rep_id.in_(rep_ids)).all():
                    faults_by_rep.setdefault(fault.rep_id, []).append(fault.fault_text)

        fault_counter = Counter()
        all_reps = []
        session_out = []
        for s in sessions:                       # newest first
            raw = _raw(s)
            source = raw.get('source')
            research = isinstance(source, dict) and source.get('pipeline') == 'research_pipeline'
            planned = raw.get('prescription') if isinstance(raw.get('prescription'), dict) else {}
            rep_rows = []
            for r in reps_by_session.get(s.id, []):
                faults = faults_by_rep.get(r.id, [])
                fault_counter.update(faults)
                all_reps.append(r)
                rep_rows.append({
                    'rep_number': r.rep_number, 'max_angle': r.max_angle, 'min_angle': r.min_angle,
                    'rom': r.rom, 'duration_s': r.duration_s, 'quality_score': r.quality_score,
                    'faults': faults,
                })
            target_reps = planned.get('target_reps') or (presc.target_reps if presc else None)
            target_rom = planned.get('target_rom') or (presc.target_rom if presc else None)
            session_out.append({
                'id': s.id, 'date': s.date, 'exercise': s.exercise,
                'side': raw.get('side') if research else None,
                'measurement_source': 'research_pipeline' if research else 'legacy_unverified',
                'total_reps': s.total_reps, 'mean_rom': s.mean_rom, 'mean_quality': s.mean_quality,
                'target_reps': target_reps, 'target_rom': target_rom,
                'prescription_version': s.prescription_version,
                'target_met': (s.total_reps is not None and target_reps is not None and s.total_reps >= target_reps),
                'faulty_reps': sum(1 for r in rep_rows if r['faults']),
                'reps': rep_rows,
            })

        total_reps = len(all_reps)
        clean_reps = sum(1 for r in all_reps if not faults_by_rep.get(r.id))
        met = [x for x in session_out if x['target_reps'] is not None]
        dated = [x['date'] for x in session_out if x['date']]
        summary = {
            'total_sessions': len(session_out),
            'total_reps': total_reps,
            'mean_rom': _mean([s.mean_rom for s in sessions]),
            'best_rom': max((r.rom for r in all_reps if r.rom is not None), default=None),
            'mean_quality': _mean([s.mean_quality for s in sessions]),
            'clean_rep_pct': round(clean_reps / total_reps * 100) if total_reps else None,
            'adherence_pct': round(sum(1 for x in met if x['target_met']) / len(met) * 100) if met else None,
            'first_session': min(dated) if dated else None,
            'last_session': max(dated) if dated else None,
            'top_faults': [{'fault': name, 'count': count} for name, count in fault_counter.most_common(8)],
            'exercises': all_exercises,
        }

        audit(db, physio_id=physio['id'], action='view_exercise_history', patient_id=patient_id)
        return {
            'patient': {'id': patient.id, 'patient_id': patient.patient_id, 'name': patient.name,
                        'dob': patient.dob, 'notes': patient.notes},
            'prescription': presc_out,
            'summary': summary,
            'sessions': session_out,
        }
