"""Doctor exercise-history endpoint — isolated fictional data only."""
import json
from test_web_api import client, register, headers, clinician, link, PASSWORD  # noqa: F401  (fixtures)
from models import Session as SessionModel, Rep, Fault


def seed(client, patient_id):
    with client.db_factory() as db:
        for day, reps_done, rom in (('2026-05-01', 4, 80.0), ('2026-05-03', 6, 95.0)):
            raw = json.dumps({'source': {'pipeline': 'research_pipeline'}, 'side': 'left',
                              'prescription': {'target_reps': 5, 'target_rom': 100}})
            s = SessionModel(patient_id=patient_id, exercise='elbow_flexion', total_reps=reps_done,
                             mean_rom=rom, mean_quality=70.0, date=day, raw_json=raw)
            db.add(s)
            db.flush()
            for n in range(1, 3):
                r = Rep(session_id=s.id, rep_number=n, max_angle=120, min_angle=30, rom=rom,
                        duration_s=2.0, quality_score=70.0)
                db.add(r)
                db.flush()
                if n == 1:
                    db.add(Fault(rep_id=r.id, fault_text='Too fast'))
        db.commit()


def test_history_requires_clinician(client):
    account = register(client)
    pid = account['patient']['id']
    assert client.get(f'/api/patients/{pid}/exercise-history').status_code == 401
    assert client.get(f'/api/patients/{pid}/exercise-history', headers=headers(account)).status_code == 401


def test_history_unknown_patient_404(client):
    assert client.get('/api/patients/9999/exercise-history', headers=headers(clinician(client))).status_code == 404


def test_history_of_unshared_patient_403(client):
    pid = register(client)['patient']['id']
    assert client.get(f'/api/patients/{pid}/exercise-history', headers=headers(clinician(client))).status_code == 403


def test_history_contents(client):
    account = register(client)
    pid = account['patient']['id']
    seed(client, pid)
    body = client.get(f'/api/patients/{pid}/exercise-history', headers=link(client, account)).json()
    s = body['summary']
    assert s['total_sessions'] == 2 and s['total_reps'] == 4
    assert s['clean_rep_pct'] == 50
    assert s['adherence_pct'] == 50          # only the 6-rep session meets target 5
    assert s['top_faults'] == [{'fault': 'Too fast', 'count': 2}]
    assert s['best_rom'] == 95.0
    first = body['sessions'][0]              # newest first
    assert first['date'] == '2026-05-03' and first['side'] == 'left' and first['target_met'] is True
    assert len(first['reps']) == 2 and first['reps'][0]['faults'] == ['Too fast']


def test_history_empty_patient(client):
    account = register(client)
    pid = account['patient']['id']
    body = client.get(f'/api/patients/{pid}/exercise-history', headers=link(client, account)).json()
    assert body['sessions'] == [] and body['summary']['total_sessions'] == 0
    assert body['summary']['clean_rep_pct'] is None


def test_history_filters(client):
    account = register(client)
    pid = account['patient']['id']
    seed(client, pid)
    h = link(client, account)
    # seeded sessions are from May 2026; a 1-day window excludes them, exercise filter keeps/drops them
    assert client.get(f'/api/patients/{pid}/exercise-history?days=1', headers=h).json()['sessions'] == []
    other = client.get(f'/api/patients/{pid}/exercise-history?exercise=shoulder_abduction', headers=h).json()
    assert other['sessions'] == [] and other['summary']['exercises'] == ['elbow_flexion']
    assert len(client.get(f'/api/patients/{pid}/exercise-history?exercise=elbow_flexion', headers=h).json()['sessions']) == 2
    assert client.get(f'/api/patients/{pid}/exercise-history?days=0', headers=h).status_code == 422
