"""Regression tests for the sync-layer fixes (backend/sync.py).

1. Chunk upload stores the real request body (was saved as 0 bytes).
2. Uploads are private to the patient who made them.
3. A lost race on one session_uuid does not undo the other sessions in the same batch.
   This needs real PostgreSQL (SQLite locks the whole database, so the race never happens):
       TEST_POSTGRES_URL=postgresql+psycopg2://user:pass@localhost:5432/physio_test pytest backend/tests/test_sync_fixes.py
   The test creates and drops its own tables, so point it at an EMPTY test database.

Fictional data only.
"""
import hashlib
import os
import secrets
import sys
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

sys.path.insert(0, str(Path(__file__).resolve().parent))
# test_web_api sets the fictional secrets and imports main; reuse it (as test_doctor_history
# does) so every test file shares one set of secrets.
from test_web_api import PASSWORD  # noqa: E402
import main  # noqa: E402
import sync  # noqa: E402
from models import Base, Session as SessionModel  # noqa: E402


def _client_for(engine):
    # main.py reads PATIENT_JWT_SECRET once at import; sync.py reads it per request.
    # Keep them equal even if another test file changed the environment.
    os.environ['PATIENT_JWT_SECRET'] = main.PATIENT_JWT_SECRET
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)

    def db_override():
        with factory() as db:
            yield db

    main.app.dependency_overrides[main.get_db] = db_override
    client = TestClient(main.app)
    client.db_factory = factory
    return client


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(sync, 'UPLOAD_DIR', tmp_path)
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    with _client_for(engine) as c:
        yield c
    main.app.dependency_overrides.clear()
    engine.dispose()


def patient(client, name='Fictional Patient'):
    """A registered patient's DEVICE headers: sync and upload accept only device tokens."""
    from test_web_api import device_headers
    r = client.post('/patient/register-secure', json={'name': name, 'password': PASSWORD, 'email': 'patient@example.org'})
    assert r.status_code == 201, r.text
    return device_headers(client, r.json())


def test_browser_sign_in_cannot_sync_or_upload(client):
    r = client.post('/patient/register-secure', json={'name': 'Fictional', 'password': PASSWORD,
                                                     'email': 'patient@example.org'})
    browser = {'Authorization': 'Bearer ' + r.json()['access_token']}
    assert client.post('/api/sync', json={'sessions': [session_payload()]}, headers=browser).status_code == 403
    assert client.put('/api/upload/x/chunk/0', content=b'x', headers=browser).status_code == 403


def session_payload(n_reps=3):
    return {'session_uuid': str(uuid.uuid4()), 'exercise': 'elbow_flexion', 'total_reps': n_reps,
            'mean_rom': 95.0, 'mean_quality': 80.0, 'date': datetime.now(timezone.utc).isoformat(),
            'reps': [{'rep_number': i + 1, 'rom': 95.0, 'faults': []} for i in range(n_reps)]}


# ---------------------------------------------------------------- 1. chunk body is stored
def test_chunk_body_is_stored_and_upload_completes(client):
    h = patient(client)
    blob = secrets.token_bytes(20_000)
    parts = [blob[i:i + 8192] for i in range(0, len(blob), 8192)]
    for i, p in enumerate(parts):
        r = client.put(f'/api/upload/clip1/chunk/{i}', content=p, headers=h)
        assert r.status_code == 200
        assert r.json()['bytes'] == len(p)           # was always 0 before the fix
    r = client.post('/api/upload/clip1/complete', headers=h,
                    json={'total_chunks': len(parts), 'sha256': hashlib.sha256(blob).hexdigest()})
    assert r.status_code == 200, r.text
    assert r.json()['bytes'] == len(blob)


def test_oversized_chunk_is_refused(client):
    h = patient(client)
    r = client.put('/api/upload/big/chunk/0', content=b'x' * (sync.MAX_CHUNK_BYTES + 1), headers=h)
    assert r.status_code == 413


# ---------------------------------------------------------------- 2. uploads are private
def test_other_patient_cannot_see_overwrite_or_complete_an_upload(client):
    alice, bob = patient(client, 'Alice'), patient(client, 'Bob')
    blob = b'alice-private-data' * 100
    client.put('/api/upload/shared-id/chunk/0', content=blob, headers=alice)

    # Bob uses the same upload_id: he sees nothing of Alice's upload ...
    assert client.get('/api/upload/shared-id/status', headers=bob).json()['received'] == []
    # ... and writing a chunk with that id goes to HIS folder, not hers.
    client.put('/api/upload/shared-id/chunk/0', content=b'bob overwrote this', headers=bob)
    r = client.post('/api/upload/shared-id/complete', headers=alice,
                    json={'total_chunks': 1, 'sha256': hashlib.sha256(blob).hexdigest()})
    assert r.status_code == 200, r.text               # Alice's data is intact


# ---------------------------------------------------------------- 3. batch survives a lost race
def test_duplicate_inside_a_batch_keeps_the_other_sessions(client):
    h = patient(client)
    first = session_payload()
    client.post('/api/sync', json={'sessions': [first]}, headers=h)
    new = session_payload()
    r = client.post('/api/sync', json={'sessions': [new, first]}, headers=h)
    assert [x['status'] for x in r.json()['results']] == ['stored', 'duplicate']
    with client.db_factory() as db:
        uuids = {u for (u,) in db.query(SessionModel.session_uuid)}
    assert {first['session_uuid'], new['session_uuid']} <= uuids


PG_URL = os.getenv('TEST_POSTGRES_URL')


@pytest.mark.skipif(not PG_URL, reason='set TEST_POSTGRES_URL to an empty PostgreSQL test database')
def test_concurrent_batches_lose_nothing_on_postgres():
    engine = create_engine(PG_URL, pool_size=20)
    Base.metadata.drop_all(engine)
    try:
        with _client_for(engine) as client:
            h = patient(client)
            reported_stored, missing = 0, 0
            for _ in range(25):
                shared = session_payload()
                own = [session_payload() for _ in range(8)]
                out = [None] * 8

                def go(i):
                    out[i] = client.post('/api/sync', json={'sessions': [own[i], shared]}, headers=h)

                threads = [threading.Thread(target=go, args=(i,)) for i in range(8)]
                [t.start() for t in threads]
                [t.join() for t in threads]
                with client.db_factory() as db:
                    have = {u for (u,) in db.query(SessionModel.session_uuid)}
                for i in range(8):
                    assert out[i].status_code == 200, out[i].text
                    res = out[i].json()['results']
                    assert res[0]['status'] == 'stored'
                    reported_stored += 1
                    missing += own[i]['session_uuid'] not in have
                    assert sum(r['status'] == 'stored' for o in out for r in o.json()['results'][1:]) == 1
            assert missing == 0, f'{missing}/{reported_stored} sessions reported stored but not in the database'
    finally:
        main.app.dependency_overrides.clear()
        Base.metadata.drop_all(engine)
        engine.dispose()
