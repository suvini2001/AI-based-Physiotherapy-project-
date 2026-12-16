"""Live channel: tickets, assignment check, handshake, acked events, resume,
newest-frame-only, heartbeat, quality levels and the server-side publisher.
Isolated fictional data only."""
import json
import time

import pytest
from starlette.websockets import WebSocketDisconnect

from test_web_api import client, register, headers, clinician, link, PASSWORD  # noqa: F401  (fixtures)
import live
from network.live_frame import encode_frame, decode_frame
from network.quality import QualityController, Window, UP_AFTER


def assign(client, account):
    """The patient shares a code with DRTEST, who then prescribes."""
    h = link(client, account)
    r = client.post('/api/prescriptions', headers=h,
                    json={'patient_id': account['patient']['id'], 'exercise': 'elbow_flexion', 'target_reps': 5})
    assert r.status_code == 200
    return h


def sub_ticket(client, pid, h):
    r = client.post('/api/ws-ticket', headers=h, json={'patient_id': pid})
    assert r.status_code == 200, r.text
    return r.json()['ticket']


def pub_ticket(client, account):
    r = client.post('/patient/me/ws-ticket', headers=headers(account))
    assert r.status_code == 200, r.text
    return r.json()['ticket']


def hello(ws, role, **extra):
    ws.send_text(json.dumps({'type': 'hello', 'contract_version': 1, 'role': role, 'client': 'test', **extra}))
    msg = json.loads(ws.receive_text())
    assert msg['type'] == 'welcome', msg
    return msg


def receive_until(ws, pred, limit=50):
    """Read messages until pred(msg) is true. Binary frames come back as bytes."""
    for _ in range(limit):
        m = ws.receive()
        if m.get('bytes') is not None:
            item = m['bytes']
        elif m.get('text') is not None:
            item = json.loads(m['text'])
        elif m.get('type') == 'websocket.close':
            raise WebSocketDisconnect(m.get('code', 1000), m.get('reason'))
        else:
            raise AssertionError(f'unexpected message: {m}')
        if pred(item):
            return item
    raise AssertionError('message not received')


def is_type(t):
    return lambda m: isinstance(m, dict) and m.get('type') == t


# ---------------------------------------------------------------- tickets
def test_ticket_requires_clinician(client):
    pid = register(client)['patient']['id']
    assert client.post('/api/ws-ticket', json={'patient_id': pid}).status_code == 401


def test_unassigned_clinician_refused(client):
    account = register(client)
    pid = account['patient']['id']
    h = headers(clinician(client))
    assert client.post('/api/ws-ticket', headers=h, json={'patient_id': pid}).status_code == 403
    assert client.get(f'/api/patients/{pid}/ai-live', headers=h).status_code == 403
    # prescribing does not give access any more; only the patient's share code does
    assert client.post('/api/prescriptions', headers=h, json={
        'patient_id': pid, 'exercise': 'elbow_flexion', 'target_reps': 5}).status_code == 403
    assign(client, account)
    assert client.post('/api/ws-ticket', headers=h, json={'patient_id': pid}).status_code == 200
    assert client.get(f'/api/patients/{pid}/ai-live', headers=h).status_code == 200


def test_unknown_patient_404(client):
    h = headers(clinician(client))
    assert client.post('/api/ws-ticket', headers=h, json={'patient_id': 9999}).status_code == 404


def test_linked_patient_is_assigned(client):
    account = register(client)
    h = link(client, account)
    pid = account['patient']['id']
    assert client.post('/api/ws-ticket', headers=h, json={'patient_id': pid}).status_code == 200


def test_bad_used_and_wrong_patient_tickets(client):
    a, b = register(client), register(client, 'Fictional Other')
    with pytest.raises(WebSocketDisconnect) as e:
        with client.websocket_connect(f"/ws/live/{a['patient']['id']}?ticket=nope"):
            pass
    assert e.value.code == 4401

    # A patient's ticket only opens their own room: no publishing for someone else.
    t = pub_ticket(client, a)
    with pytest.raises(WebSocketDisconnect) as e:
        with client.websocket_connect(f"/ws/live/{b['patient']['id']}?ticket={t}"):
            pass
    assert e.value.code == 4403
    # ...and the ticket is gone after one try
    with pytest.raises(WebSocketDisconnect) as e:
        with client.websocket_connect(f"/ws/live/{a['patient']['id']}?ticket={t}"):
            pass
    assert e.value.code == 4401


def test_expired_ticket(client, monkeypatch):
    a = register(client)
    t = pub_ticket(client, a)
    live.hub.tickets[t].expires = live.now() - 1
    with pytest.raises(WebSocketDisconnect) as e:
        with client.websocket_connect(f"/ws/live/{a['patient']['id']}?ticket={t}"):
            pass
    assert e.value.code == 4401


# ---------------------------------------------------------------- handshake
def test_wrong_contract_version_and_role(client):
    a = register(client)
    pid = a['patient']['id']
    with client.websocket_connect(f'/ws/live/{pid}?ticket={pub_ticket(client, a)}') as ws:
        ws.send_text(json.dumps({'type': 'hello', 'contract_version': 99, 'role': 'publisher'}))
        with pytest.raises(WebSocketDisconnect) as e:
            ws.receive_text()
        assert e.value.code == 4406
    with client.websocket_connect(f'/ws/live/{pid}?ticket={pub_ticket(client, a)}') as ws:
        ws.send_text(json.dumps({'type': 'hello', 'contract_version': 1, 'role': 'subscriber'}))
        with pytest.raises(WebSocketDisconnect) as e:
            ws.receive_text()
        assert e.value.code == 4403


def test_hello_timeout(client, monkeypatch):
    monkeypatch.setattr(live, 'HELLO_TIMEOUT_S', 0.2)
    a = register(client)
    with client.websocket_connect(f"/ws/live/{a['patient']['id']}?ticket={pub_ticket(client, a)}") as ws:
        with pytest.raises(WebSocketDisconnect) as e:
            ws.receive_text()
        assert e.value.code == 4408


# ---------------------------------------------------------------- end to end
def test_frames_events_and_subscriber_cannot_publish(client):
    a = register(client)
    pid = a['patient']['id']
    h = assign(client, a)
    with client.websocket_connect(f'/ws/live/{pid}?ticket={sub_ticket(client, pid, h)}') as doc:
        welcome = hello(doc, 'subscriber')
        assert welcome['publisher_online'] is False
        with client.websocket_connect(f'/ws/live/{pid}?ticket={pub_ticket(client, a)}') as phone:
            hello(phone, 'publisher')
            assert receive_until(doc, is_type('presence'))['publisher_online'] is True

            frame = encode_frame(1.5, 92.5, 'COUNT', 3, seq=7)
            phone.send_bytes(frame)
            got = receive_until(doc, lambda m: isinstance(m, bytes))
            assert decode_frame(got)['rep_count'] == 3 and decode_frame(got)['seq'] == 7

            ev = {'type': 'event', 'id': 'evt-1', 'name': 'rep_done', 'data': {'rep_count': 3}}
            phone.send_text(json.dumps(ev))
            ack = receive_until(phone, is_type('ack'))
            assert ack['id'] == 'evt-1' and ack['duplicate'] is False
            phone.send_text(json.dumps(ev))                    # retried after a lost ack
            ack2 = receive_until(phone, is_type('ack'))
            assert ack2['seq'] == ack['seq'] and ack2['duplicate'] is True
            got_ev = receive_until(doc, is_type('event'))
            assert got_ev['name'] == 'rep_done' and got_ev['seq'] == ack['seq']

            phone.send_text(json.dumps({'type': 'pose', 'landmarks': [[12, 0.5, 0.4], [14, 0.6, 0.5]]}))
            assert receive_until(doc, is_type('pose'))['landmarks'][0] == [12, 0.5, 0.4]

            # Doctors may only watch.
            doc.send_bytes(frame)
            assert receive_until(doc, is_type('error'))
            with pytest.raises(WebSocketDisconnect) as e:
                receive_until(doc, lambda m: False)
            assert e.value.code == 4403
        assert live.hub.snapshot(pid)['publishers'] == 0


def test_malformed_frame_rejected(client):
    a = register(client)
    pid = a['patient']['id']
    with client.websocket_connect(f'/ws/live/{pid}?ticket={pub_ticket(client, a)}') as phone:
        hello(phone, 'publisher')
        phone.send_bytes(b'\x01\x02')
        assert 'frame must be 20 bytes' in receive_until(phone, is_type('error'))['detail']


def test_resume_replays_missed_events(client):
    a = register(client)
    pid = a['patient']['id']
    h = assign(client, a)
    for n in range(1, 4):
        live.hub.publish_event(pid, {'id': f'e{n}', 'name': 'rep_done', 'data': {'rep_count': n}})
    with client.websocket_connect(f'/ws/live/{pid}?ticket={sub_ticket(client, pid, h)}') as doc:
        w = hello(doc, 'subscriber', last_seq=1)
        assert w['resumed'] is True and w['event_seq'] == 3
        seqs = [receive_until(doc, is_type('event'))['seq'] for _ in range(2)]
        assert seqs == [2, 3]


def test_server_side_publisher_from_ai_pipeline(client):
    a = register(client)
    pid = a['patient']['id']
    h = assign(client, a)
    with client.websocket_connect(f'/ws/live/{pid}?ticket={sub_ticket(client, pid, h)}') as doc:
        hello(doc, 'subscriber')
        base = dict(phase='COUNT', joint_angle=80.0, timestamp=1.0, target_reps=5,
                    landmarks=[[12, 0.5, 0.3], [14, 0.55, 0.45], [16, 0.6, 0.6]], joint_ids=[12, 14, 16])
        live.hub.publish_measurement(pid, 'ai1', {**base, 'rep_count': 0})
        assert receive_until(doc, lambda m: isinstance(m, dict) and m.get('name') == 'session_start')
        frame = receive_until(doc, lambda m: isinstance(m, bytes))
        assert decode_frame(frame)['state'] == 'COUNT' and decode_frame(frame)['joint_angle'] == 80.0
        assert receive_until(doc, is_type('pose'))['landmarks'][1] == [14, 0.55, 0.45]
        live.hub.publish_measurement(pid, 'ai1', {**base, 'rep_count': 1, 'timestamp': 1.5,
                                                  'last_rep': {'rom': 95.0, 'quality_score': 80, 'faults': []}})
        rep = receive_until(doc, lambda m: isinstance(m, dict) and m.get('name') == 'rep_done')
        assert rep['data']['rom'] == 95.0


def test_heartbeat_rtt_and_stats(client, monkeypatch):
    monkeypatch.setenv('LIVE_HEARTBEAT_S', '0.2')
    monkeypatch.setenv('LIVE_TICK_S', '0.1')
    a = register(client)
    pid = a['patient']['id']
    h = assign(client, a)
    with client.websocket_connect(f'/ws/live/{pid}?ticket={sub_ticket(client, pid, h)}') as doc:
        assert hello(doc, 'subscriber')['heartbeat_s'] == 0.2
        ping = receive_until(doc, is_type('ping'))
        doc.send_text(json.dumps({'type': 'pong', 'id': ping['id']}))
        stats = receive_until(doc, lambda m: is_type('stats')(m) and m['rtt_ms'] is not None)
        assert stats['rtt_ms'] >= 0 and stats['level'] == 0
        doc.send_text(json.dumps({'type': 'ping', 'id': 5}))
        assert receive_until(doc, is_type('pong'))['id'] == 5


def test_silent_client_is_dropped(client, monkeypatch):
    monkeypatch.setenv('LIVE_HEARTBEAT_S', '0.1')
    monkeypatch.setenv('LIVE_TICK_S', '0.05')
    a = register(client)
    pid = a['patient']['id']
    with client.websocket_connect(f'/ws/live/{pid}?ticket={pub_ticket(client, a)}') as phone:
        hello(phone, 'publisher')
        time.sleep(0.6)                      # never answer pings
        with pytest.raises(WebSocketDisconnect) as e:
            receive_until(phone, lambda m: False, limit=200)
        assert e.value.code == 4000


# ---------------------------------------------------------------- unit level
def test_newest_frame_only():
    conn = live.Conn(ws=None, patient_id=1, role='subscriber', actor='x')
    for seq in range(1, 6):
        conn.frame_pacer.tokens = 2                # pretend enough time passed
        live.hub._offer_frame(conn, encode_frame(seq, 0, "COUNT", seq, seq=seq), live.now(), seq)
    assert conn.slot[2] == 5                       # only the newest is waiting
    assert conn.w_dropped == 4 and conn.w_offered == 5


def test_quality_steps_down_fast_up_slow():
    q = QualityController()
    assert q.update(Window(offered=10, dropped=5)) == 1        # one bad window: down at once
    assert q.update(Window(offered=10, rtt_ms=40)) == 1        # good, sets the link's lowest RTT
    assert q.update(Window(rtt_ms=2000)) == 2                  # RTT grew far above it: queueing
    for _ in range(UP_AFTER - 1):
        assert q.update(Window(offered=10, rtt_ms=50)) == 2    # good, but not long enough
    assert q.update(Window(offered=10, rtt_ms=50)) == 1        # 10th good window: up one
    assert q.update(Window(offered=10, rtt_ms=500)) == 1       # in-between keeps level...
    assert q.good_streak == 0                                  # ...and resets the streak


def test_long_link_is_not_treated_as_overloaded():
    """2G: RTT around 1 s even when idle. That alone must not pin the lowest level."""
    q = QualityController()
    for _ in range(3):
        q.update(Window(offered=10, rtt_ms=1000))              # steady high RTT, no drops
    assert q.level == 0
    assert q.update(Window(offered=10, rtt_ms=3000)) == 1      # RTT tripled: now it is queueing


def test_back_to_back_frames_are_accepted_but_a_flood_is_not():
    """Two frames delayed together by the network arrive back to back: both
    must be accepted. A publisher sending far above 30 Hz is still limited."""
    conn = live.Conn(ws=None, patient_id=4242, role='publisher', actor='x')
    room = live.hub.room(4242)
    frame = encode_frame(1, 90, 'COUNT', 1, seq=1)
    live.hub._on_bytes(conn, room, frame)
    live.hub._on_bytes(conn, room, frame)              # same instant
    assert room.frame_seq == 2 and conn.rejected_fast == 0
    for _ in range(100):                               # a flood, all at once
        live.hub._on_bytes(conn, room, frame)
    assert conn.rejected_fast >= 90
