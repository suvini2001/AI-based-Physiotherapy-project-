"""Clinician messages to patients: internal escalation notes stay private, the patient sees
every real message, and "next time N reps" becomes the new prescription. Fictional data only."""
# test_web_api first: it sets the test clinician and signing keys that main reads on import
from test_web_api import client, clinician, headers, link, register  # noqa: F401, I001

from models import Session as SessionModel  # noqa: E402


def setup(client):
    account = register(client)
    doc = headers(clinician(client))
    link(client, account, doc)
    db = client.db_factory()
    row = SessionModel(patient_id=account['patient']['id'], exercise='elbow_flexion', total_reps=6,
                       mean_rom=95.0, mean_quality=70.0, date='2026-12-30T10:00:00+00:00')
    db.add(row)
    db.commit()
    sid = row.id
    db.close()
    return account, doc, sid


def send(client, doc, sid, **body):
    return client.post(f'/api/sessions/{sid}/feedback', headers=doc, json=body)


def test_patient_sees_every_message_newest_first(client):
    account, doc, sid = setup(client)
    assert send(client, doc, sid, message='Good start.').status_code == 201
    assert send(client, doc, sid, message='Try to bend a little further next time.').status_code == 201
    history = client.get('/patient/me/feedback/history', headers=headers(account)).json()['feedback']
    assert [f['message'] for f in history] == ['Try to bend a little further next time.', 'Good start.']
    assert history[0]['session']['total_reps'] == 6
    assert history[0]['created_at'].endswith('+00:00')       # time zone stated, so browsers show local time


def test_escalation_note_is_never_shown_to_the_patient(client):
    account, doc, sid = setup(client)
    send(client, doc, sid, message='Well done.')
    assert send(client, doc, sid, message='Escalated for follow-up: pain reported', internal=True).status_code == 201
    me = headers(account)
    latest = client.get('/patient/me/feedback', headers=me).json()['feedback']
    assert latest['message'] == 'Well done.'
    history = client.get('/patient/me/feedback/history', headers=me).json()['feedback']
    assert all('Escalated' not in f['message'] for f in history)
    seen_by_clinician = client.get(f'/api/sessions/{sid}/feedback', headers=doc).json()
    assert [f['internal'] for f in seen_by_clinician] == [True, False]


def test_escalation_flags_the_patient_for_attention(client):
    account, doc, sid = setup(client)
    send(client, doc, sid, message='Escalated for follow-up', internal=True)
    patients = client.get('/api/patients', headers=doc).json()
    mine = next(p for p in patients if p['id'] == account['patient']['id'])
    assert mine['needs_attention'] and mine['attention_reasons'][0] == 'escalated_by_clinician'
    flagged = client.get('/api/patients/needs-attention', headers=doc).json()
    assert flagged[0]['reason'] == 'escalated_by_clinician'


def test_next_target_reps_becomes_the_new_prescription(client):
    account, doc, sid = setup(client)
    assert send(client, doc, sid, message='Ten next time.', next_target_reps=10).status_code == 201
    pres = client.get('/patient/me/prescription', headers=headers(account)).json()['prescription']
    assert pres['target_reps'] == 10
    assert send(client, doc, sid, message='note', internal=True, next_target_reps=8).status_code == 422


def test_other_clinicians_cannot_write_or_read(client):
    account, doc, sid = setup(client)
    signup = client.post('/auth/register', json={'name': 'Fictional Other', 'password': 'Another-pass-1234'})
    assert signup.status_code in (200, 201), signup.text
    stranger = {'Authorization': f"Bearer {signup.json()['access_token']}"}
    assert send(client, stranger, sid, message='hello').status_code in (403, 404)
    assert client.get(f'/api/sessions/{sid}/feedback', headers=stranger).status_code in (403, 404)


def _state(client, doc, account, sid):
    rows = client.get(f"/api/patients/{account['patient']['id']}/sessions", headers=doc).json()
    return next(r['review_state'] for r in rows if r['id'] == sid)


def test_review_state_leaves_the_queue_after_feedback_or_escalation(client):
    account, doc, sid = setup(client)
    assert _state(client, doc, account, sid) == 'pending'           # new session: waiting
    send(client, doc, sid, message='Nice work, keep going.')
    assert _state(client, doc, account, sid) == 'feedback_sent'     # own feedback: reviewed
    send(client, doc, sid, message='Escalated for follow-up', internal=True)
    assert _state(client, doc, account, sid) == 'escalated'


def test_review_state_follows_the_ai_draft_decision(client):
    from agents_integration import AgentInsight
    account, doc, sid = setup(client)
    db = client.db_factory()
    db.add(AgentInsight(session_id=sid, request_id=f'fictional-{sid}', payload='{}',
                        needs_attention=True, coaching_status='approved'))
    db.commit()
    db.close()
    rows = client.get(f"/api/patients/{account['patient']['id']}/sessions", headers=doc).json()
    row = next(r for r in rows if r['id'] == sid)
    assert row['review_state'] == 'approved' and row['needs_attention'] is True


def test_each_clinician_sees_only_their_own_patients_sessions(client):
    account, doc, sid = setup(client)
    signup = client.post('/auth/register', json={'name': 'Fictional Other', 'password': 'Another-pass-1234'})
    other = {'Authorization': f"Bearer {signup.json()['access_token']}"}
    assert client.get(f"/api/patients/{account['patient']['id']}/sessions", headers=other).status_code in (403, 404)
    assert all(p['id'] != account['patient']['id'] for p in client.get('/api/patients', headers=other).json())
