"""N14: the device's offline queue under the failures a laptop actually meets.

Each test is one case. The server is replaced by a fake send function, so
these tests are about the queue itself; tests/test_packager_sync.py and the
N9/N13 experiments cover the queue against the real server.
"""
import builtins
import errno
import importlib
import json
import threading
import uuid

import pytest

import session_packager as sp


def make(day="2026-12-07T10:15:00"):
    return {"session_uuid": str(uuid.uuid4()), "exercise": "elbow_flexion", "total_reps": 3,
            "date": day, "summary": {"mean_rom": 90.0},
            "reps": [{"rep_number": i + 1, "rom": 90.0, "faults": []} for i in range(3)]}


@pytest.fixture
def queue(tmp_path, monkeypatch):
    path = tmp_path / "offline_queue.json"
    monkeypatch.setattr(sp, "QUEUE_PATH", str(path))
    monkeypatch.setattr(sp, "_INITIAL_DELAY", 0)
    monkeypatch.setattr(sp, "_MAX_ATTEMPTS", 2)
    getattr(sp, "_unsaved", []).clear()
    yield path
    getattr(sp, "_unsaved", []).clear()


@pytest.fixture
def disk(monkeypatch):
    """Switch for a full disk: while full, opening any file for writing fails."""
    real_open = builtins.open
    state = {"full": False}

    def fake_open(file, mode="r", *a, **kw):
        if state["full"] and any(c in mode for c in "wax+"):
            raise OSError(errno.ENOSPC, "No space left on device")
        return real_open(file, mode, *a, **kw)

    monkeypatch.setattr(builtins, "open", fake_open)
    return state


@pytest.fixture
def server(monkeypatch):
    """A fake server that stores by uuid, like /api/sync."""
    stored = {}

    def send(payload):
        body = sp._to_sync_session(payload)
        stored.setdefault(body["session_uuid"], body)
        return True

    monkeypatch.setattr(sp, "_try_send", send)
    return stored


def test_device_restart_with_sessions_still_queued(queue, server, monkeypatch):
    """Sessions queued before a restart are sent after it, with the day they
    were RECORDED (not the day they were uploaded)."""
    a, b = make("2026-12-07T10:15:00"), make("2026-12-08T18:40:00")
    sp._enqueue(dict(a))
    sp._enqueue(dict(b))
    path = str(queue)
    importlib.reload(sp)                          # the program starts again: no state in memory
    monkeypatch.setattr(sp, "QUEUE_PATH", path)
    monkeypatch.setattr(sp, "_try_send", lambda p: server.setdefault(p["session_uuid"], sp._to_sync_session(p)) and True)
    assert [s["session_uuid"] for s in sp._load_queue()] == [a["session_uuid"], b["session_uuid"]]
    sp.flush_queue()
    assert sp._load_queue() == []
    assert server[a["session_uuid"]]["date"] == "2026-12-07T10:15:00"
    assert server[b["session_uuid"]]["date"] == "2026-12-08T18:40:00"


def test_crash_while_writing_leaves_the_old_queue_intact(queue, monkeypatch):
    """A write that dies half-way (power cut) must not damage the queue."""
    first = make()
    sp._enqueue(dict(first))
    before = queue.read_text(encoding="utf-8")

    real_dump = json.dump

    def dies_half_way(obj, f, **kw):
        f.write(json.dumps(obj, **kw)[:40])       # part of the file is written...
        raise KeyboardInterrupt                   # ...then the process stops

    monkeypatch.setattr(sp.json, "dump", dies_half_way)
    with pytest.raises(KeyboardInterrupt):
        sp._enqueue(make())
    monkeypatch.setattr(sp.json, "dump", real_dump)

    assert queue.read_text(encoding="utf-8") == before     # the queue file was never touched
    assert [s["session_uuid"] for s in sp._load_queue()] == [first["session_uuid"]]


def test_corrupted_queue_file_is_kept_aside_and_the_device_carries_on(queue, server):
    queue.write_text('[{"session_uuid": "abc", "exerc', encoding="utf-8")   # cut off
    assert sp._load_queue() == []                 # no crash
    aside = list(queue.parent.glob("offline_queue.corrupt-*.json"))
    assert len(aside) == 1                        # the damaged file is kept for inspection
    assert aside[0].read_text(encoding="utf-8").startswith('[{"session_uuid": "abc"')
    s = make()
    sp._enqueue(dict(s))                          # new sessions are queued and sent as normal
    sp.flush_queue()
    assert s["session_uuid"] in server and sp._load_queue() == []


def test_queue_file_that_is_not_a_list_is_treated_as_corrupt(queue):
    queue.write_text('{"not": "a list"}', encoding="utf-8")
    assert sp._load_queue() == []
    assert len(list(queue.parent.glob("offline_queue.corrupt-*.json"))) == 1


def test_full_disk_does_not_lose_the_session(queue, server, disk):
    disk["full"] = True
    s = make()
    sp._enqueue(dict(s))                          # no crash
    sp.flush_queue()                              # still sent, from memory
    assert s["session_uuid"] in server


def test_full_disk_then_server_down_keeps_the_session_until_disk_frees(queue, disk, monkeypatch):
    monkeypatch.setattr(sp, "_try_send", lambda p: False)    # offline
    disk["full"] = True
    s = make()
    sp._enqueue(dict(s))
    sp.flush_queue()
    disk["full"] = False                          # space again
    sp.flush_queue()                              # still offline, but now written to disk
    assert [x["session_uuid"] for x in sp._load_queue()] == [s["session_uuid"]]


def test_session_queued_during_a_flush_is_not_overwritten(queue, monkeypatch):
    """The flush reads the queue, spends time sending, then writes back what is
    left. A session queued in between must survive that write."""
    sp._enqueue(make())
    late = make()

    done = []

    def send(payload):
        if not done:
            done.append(1)
            sp._enqueue(dict(late))               # the exercise ends while the flush is running
        return True

    monkeypatch.setattr(sp, "_try_send", send)
    sp.flush_queue()
    assert [s["session_uuid"] for s in sp._load_queue()] == [late["session_uuid"]]


def test_sessions_queued_at_the_same_time_are_all_kept(queue):
    sessions = [make() for _ in range(25)]
    threads = [threading.Thread(target=sp._enqueue, args=(dict(s),)) for s in sessions]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(s["session_uuid"] for s in sp._load_queue()) == sorted(s["session_uuid"] for s in sessions)


def test_corrupted_rejected_list_does_not_lose_a_rejected_session(queue, monkeypatch):
    (queue.parent / "rejected_queue.json").write_text("[{", encoding="utf-8")

    def reject(payload):
        raise ValueError("Server rejected session: 422")

    monkeypatch.setattr(sp, "_try_send", reject)
    s = make()
    sp._enqueue(dict(s))
    sp.flush_queue()
    saved = json.loads((queue.parent / "rejected_queue.json").read_text(encoding="utf-8"))
    assert [x["session_uuid"] for x in saved] == [s["session_uuid"]]
    assert sp._load_queue() == []


def test_reply_cut_off_by_a_server_crash_is_retried_not_a_crash(queue, monkeypatch):
    """N13 found this: the server died while sending its reply, requests raised
    ChunkedEncodingError, and the upload thread crashed. It must count as a
    failed try, so the session is sent again (and answered "duplicate")."""
    import requests

    calls = {"n": 0}

    class Reply:
        status_code = 200

        def json(self):
            return {"results": [{"status": "duplicate"}]}

    def post(url, **kw):
        if url.endswith("/api/device/login"):
            r = Reply(); r.json = lambda: {"access_token": "t", "expires_in": 900}; return r
        calls["n"] += 1
        if calls["n"] == 1:
            raise requests.exceptions.ChunkedEncodingError("Connection broken: reset by peer")
        return Reply()

    monkeypatch.setattr(sp.requests, "post", post)
    monkeypatch.setattr(sp, "DEVICE_TOKEN", "test-device")
    if hasattr(sp, "_reset_auth"):
        sp._reset_auth()
    s = make()
    sp._enqueue(dict(s))
    sp.flush_queue()                              # must not raise
    assert calls["n"] == 2                        # first try cut off, second answered
    assert sp._load_queue() == []
