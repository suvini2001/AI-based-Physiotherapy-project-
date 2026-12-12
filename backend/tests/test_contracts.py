"""Contract tests (Python side). The JavaScript side is dashboard/tests/unit/contract.test.js.

Both sides read the same files in contracts/, so if one side changes a message
shape without the other, one of the two test suites fails."""
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from test_web_api import client, register, headers, clinician, PASSWORD  # noqa: F401  (fixtures)
from test_live_channel import assign, sub_ticket, pub_ticket, hello
import live
from sync import SessionIn, RepIn
from network.live_frame import encode_frame, decode_frame
from network.quality import LEVELS

ROOT = Path(__file__).resolve().parents[2]
C = ROOT / 'contracts'


def schema(name):
    doc = json.loads((C / name).read_text())
    Draft202012Validator.check_schema(doc)
    return doc


def validator(name, ref=None):
    doc = schema(name)
    if ref:
        doc = {**doc, 'oneOf': [{'$ref': f'#/$defs/{ref}'}]}
    return Draft202012Validator(doc)


def example(name):
    return json.loads((C / 'examples' / f'{name}.json').read_text())


def test_examples_are_valid():
    v = validator('live_messages.v1.schema.json')
    for msg in example('live_messages'):
        v.validate(msg)
    validator('sync.v1.schema.json', 'request').validate(example('sync_request'))
    validator('sync.v1.schema.json', 'response').validate(example('sync_response'))
    Draft202012Validator(schema('skeleton_recording.v1.schema.json')).validate(example('skeleton_recording'))


def test_schema_rejects_bad_hello():
    v = validator('live_messages.v1.schema.json', 'hello')
    assert not v.is_valid({'type': 'hello', 'contract_version': 2, 'role': 'publisher'})
    assert not v.is_valid({'type': 'hello', 'contract_version': 1, 'role': 'admin'})


def test_sync_schema_matches_pydantic_models():
    defs = schema('sync.v1.schema.json')['$defs']
    assert set(defs['session']['properties']) == set(SessionIn.model_fields)
    assert set(defs['rep']['properties']) == set(RepIn.model_fields)
    assert set(defs['session']['required']) == {n for n, f in SessionIn.model_fields.items() if f.is_required()}


def test_quality_levels_match_schema_and_js():
    js = (ROOT / 'dashboard/src/live/quality.js').read_text()
    for level, rates in LEVELS.items():
        assert f"{level}: {{ frameHz: {rates['frame_hz']}, poseHz: {rates['pose_hz']} }}" in js


@pytest.mark.parametrize('case', json.loads((C / 'fixtures/live_frame_roundtrip.json').read_text())['cases'])
def test_frame_fixture_is_what_python_writes(case):
    args = case['input']
    assert encode_frame(**args).hex() == case['hex']
    assert decode_frame(bytes.fromhex(case['hex'])) == case['decoded']


def test_real_server_messages_follow_the_contract(client, monkeypatch):
    """Record every JSON message the server actually sends in a short session."""
    monkeypatch.setenv('LIVE_HEARTBEAT_S', '0.2')
    monkeypatch.setenv('LIVE_TICK_S', '0.1')
    v = validator('live_messages.v1.schema.json')
    a = register(client)
    pid = a['patient']['id']
    h = assign(client, pid)
    seen = []

    def drain(ws, n):
        for _ in range(n):
            m = ws.receive()
            if m.get('text'):
                msg = json.loads(m['text'])
                v.validate(msg)
                seen.append(msg['type'])
                if msg['type'] == 'ping':
                    ws.send_text(json.dumps({'type': 'pong', 'id': msg['id']}))

    with client.websocket_connect(f'/ws/live/{pid}?ticket={sub_ticket(client, pid, h)}') as doc:
        v.validate(hello(doc, 'subscriber'))
        with client.websocket_connect(f'/ws/live/{pid}?ticket={pub_ticket(client, a)}') as phone:
            v.validate(hello(phone, 'publisher'))
            phone.send_bytes(encode_frame(1.0, 90, 'COUNT', 1, seq=1))
            phone.send_text(json.dumps({'type': 'event', 'id': 'c1', 'name': 'rep_done', 'data': {}}))
            phone.send_text(json.dumps({'type': 'pose', 'landmarks': [[12, 0.5, 0.5]]}))
            drain(phone, 2)
            drain(doc, 8)
    assert {'presence', 'event', 'pose', 'stats'} <= set(seen)


def test_real_sync_response_follows_the_contract(client):
    from models import Device
    account = register(client)
    with client.db_factory() as db:
        db.add(Device(patient_id=account['patient']['id'], device_token='contract-' + 'd' * 20))
        db.commit()
    login = client.post('/api/device/login', json={'device_token': 'contract-' + 'd' * 20}).json()
    validator('sync.v1.schema.json', 'device_login_response').validate(login)
    body = example('sync_request')
    r = client.post('/api/sync', json=body, headers={'Authorization': 'Bearer ' + login['access_token']})
    validator('sync.v1.schema.json', 'response').validate(r.json())
