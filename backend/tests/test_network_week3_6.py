"""Week 3 rate limiting, Week 6 attention / last synced / audit / replay, and the
browser AI session feeding the live channel and the replay. Fictional data only."""
import gzip
import json
import time

from test_web_api import client, register, headers, clinician, link, PASSWORD  # noqa: F401  (fixtures)
from test_ai_api import fake_runtime, prescribed, start  # noqa: F401  (fixtures)
import live
import replay
from models import Session as SessionModel, Device, AuditLog
from datetime import date, datetime, timedelta, timezone


def days_ago(n):
    return (date.today() - timedelta(days=n)).isoformat()


def linked(client, name, h):
    """A registered patient who shared their record with the clinician h."""
    account = register(client, name)
    link(client, account, h)
    return account['patient']['id']


def add_sessions(client, pid, specs):
    with client.db_factory() as db:
        for day, reps, rom in specs:
            db.add(SessionModel(patient_id=pid, exercise='elbow_flexion', total_reps=reps,
                                mean_rom=rom, mean_quality=70.0, date=day))
        db.commit()


# ---------------------------------------------------------------- rate limits
def test_device_login_rate_limited(client):
    for _ in range(5):
        assert client.post('/api/device/login', json={'device_token': 'guess'}).status_code == 401
    r = client.post('/api/device/login', json={'device_token': 'guess'})
    assert r.status_code == 429 and int(r.headers['Retry-After']) > 0


def test_password_login_rate_limited(client):
    statuses = [client.post('/auth/login', data={'username': 'DRTEST', 'password': 'wrong'}).status_code
                for _ in range(9)]
    assert statuses[:8] == [401] * 8 and statuses[8] == 429


def test_good_device_login_not_blocked_by_its_own_use(client):
    account = register(client)
    with client.db_factory() as db:
        db.add(Device(patient_id=account['patient']['id'], device_token='tok-' + 'x' * 20))
        db.commit()
    for _ in range(10):
        assert client.post('/api/device/login', json={'device_token': 'tok-' + 'x' * 20}).status_code == 200


# ---------------------------------------------------------------- attention
def test_summary_rules_and_audit(client):
    h = headers(clinician(client))
    pid = linked(client, 'Fictional Quiet', h)
    data = client.get(f'/api/patients/{pid}/summary', headers=h).json()
    assert data['needs_attention'] and 'no_sessions_in_30_days' in data['attention_reasons']
    log = client.get(f'/api/audit-log?patient_id={pid}', headers=h).json()
    assert log[0]['action'] == 'view_patient'


def test_rom_decline_and_adherence(client):
    h = headers(clinician(client))
    pid = linked(client, 'Fictional Decline', h)
    client.post('/api/prescriptions', headers=h, json={'patient_id': pid, 'exercise': 'elbow_flexion', 'target_reps': 5})
    add_sessions(client, pid, [(days_ago(d), 6, 100.0) for d in range(6, 1, -1)] + [(days_ago(1), 6, 70.0)])
    data = client.get(f'/api/patients/{pid}/summary', headers=h).json()
    assert data['attention_reasons'] == ['rom_declining'] and data['adherence_pct'] == 100


def test_patient_list_sorted_with_last_synced(client):
    h = headers(clinician(client))
    ok = linked(client, 'Fictional Fine', h)
    quiet = linked(client, 'Fictional Quiet', h)
    for pid in (ok, quiet):
        client.post('/api/prescriptions', headers=h, json={'patient_id': pid, 'exercise': 'elbow_flexion', 'target_reps': 5})
    add_sessions(client, ok, [(days_ago(1), 6, 100.0)])
    add_sessions(client, quiet, [(days_ago(10), 6, 100.0)])
    seen = datetime.now(timezone.utc).replace(tzinfo=None)
    with client.db_factory() as db:
        db.add(Device(patient_id=quiet, device_token='dev-' + 'q' * 20, last_seen_at=seen))
        db.commit()
    rows = client.get('/api/patients', headers=h).json()
    ids = [r['id'] for r in rows]
    assert ids.index(quiet) < ids.index(ok)
    q = next(r for r in rows if r['id'] == quiet)
    assert q['needs_attention'] and q['attention_reasons'] == ['no_session_in_7_days']
    assert q['last_synced'].startswith(seen.date().isoformat())       # the device came online today
    assert q['assigned_to_me'] is True
    flagged = client.get('/api/patients/needs-attention', headers=h).json()
    assert [f['patient_id'] for f in flagged] == [quiet]


# ---------------------------------------------------------------- replay
def test_ai_session_publishes_live_and_saves_replay(client, fake_runtime):
    account = prescribed(client)
    pid = account['patient']['id']
    sid = start(client, account)
    for _ in range(3):
        r = client.post(f'/patient/me/ai-sessions/{sid}/frame', headers={**headers(account), 'Content-Type': 'image/jpeg'},
                        content=b'\xff\xd8fixture')
        assert r.status_code == 200
        time.sleep(0.11)
    assert live.hub.snapshot(pid)['publisher_online'] is True
    assert live.hub.rooms[pid].event_seq >= 1                    # session_start, phase ...
    saved = client.post(f'/patient/me/ai-sessions/{sid}/finish', headers=headers(account)).json()
    assert saved['saved']
    h = headers(clinician(client))
    doc = client.get(f"/api/sessions/{saved['session_id']}/replay", headers=h).json()
    assert doc['format'] == 'skeleton.v1' and len(doc['frames']) == 3
    log = client.get(f'/api/audit-log?patient_id={pid}', headers=h).json()
    assert any(e['action'] == 'view_replay' for e in log)


def test_practice_session_not_published(client, fake_runtime):
    account = register(client)
    pid = account['patient']['id']
    r = client.post('/patient/me/ai-sessions', headers=headers(account),
                    json={'exercise': 'elbow_flexion', 'target_reps': 3})
    sid = r.json()['session_id']
    client.post(f'/patient/me/ai-sessions/{sid}/frame', headers={**headers(account), 'Content-Type': 'image/jpeg'},
                content=b'\xff\xd8fixture')
    assert pid not in live.hub.rooms


def test_replay_from_chunk_upload(client, tmp_path):
    account = register(client)
    pid = account['patient']['id']
    uuid = 'abcdef12-0000-4000-8000-000000000001'
    doc = {'format': 'skeleton.v1', 'fps': 10, 'joint_ids': [12, 14, 16],
           'frames': [[0.0, 90.0, 0, 2, [[12, 0.5, 0.5]]]]}
    with client.db_factory() as db:
        s = SessionModel(patient_id=pid, exercise='elbow_flexion', total_reps=1, date=days_ago(0), session_uuid=uuid)
        db.add(s)
        db.commit()
        sid = s.id
    folder = replay.upload_dir() / str(pid) / uuid
    folder.mkdir(parents=True)
    (folder / 'assembled.bin').write_bytes(gzip.compress(json.dumps(doc).encode()))
    h = link(client, account)
    assert client.get(f'/api/sessions/{sid}/replay', headers=h).json()['frames'][0][1] == 90.0
    assert client.get('/api/sessions/99999/replay', headers=h).status_code == 404
    assert client.get(f'/api/sessions/{sid}/replay', headers=headers(account)).status_code == 401
