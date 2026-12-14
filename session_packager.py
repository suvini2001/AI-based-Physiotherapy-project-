"""
session_packager.py
Sends completed sessions to the backend.
If the server is unreachable or returns 5xx, the session is saved
to offline_queue.json and retried with exponential back-off.
"""
import json
import os
import threading
import time
import uuid
import datetime
import requests

API_BASE = os.environ.get("API_BASE", "http://localhost:8000")
QUEUE_PATH = "offline_queue.json"

# Long-lived key that identifies THIS laptop to the server.
# Create one with:  python scripts/create_device.py <patient_id>
DEVICE_TOKEN = os.environ.get("DEVICE_TOKEN", "")

# Back-off settings
_INITIAL_DELAY = 2      # seconds before first retry
_MAX_DELAY     = 60     # cap retries at 60 seconds apart
_MAX_ATTEMPTS  = 5      # give up after this many attempts per flush


# ------------------------------------------------------------------ #
# Queue helpers                                                        #
# ------------------------------------------------------------------ #

# The queue file is the only copy of a session until the server confirms
# it, so it is handled carefully:
#  * every write goes to a temporary file that then replaces the queue in one
#    step (os.replace), so a crash or power cut mid-write leaves the old queue
#    or the new one, never half a file;
#  * a queue file that cannot be read is kept aside as
#    offline_queue.corrupt-<time>.json and the device starts a new queue,
#    instead of crashing on every later start;
#  * if the disk is full, a session that cannot be written is kept in memory
#    and still sent; it is written out as soon as the disk allows;
#  * one lock covers every read-change-write of the queue, and a flush removes
#    only the sessions it sent, by uuid, from the queue as it is at the end,
#    so a session queued while a flush is running is never overwritten.
_queue_lock = threading.RLock()
_unsaved = []           # sessions the disk could not take (full disk); sent from memory


def _atomic_write_json(path, data):
    tmp = f"{path}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def _read_json_list(path):
    """The list stored at path; [] if there is none. A file that is not a
    readable list is kept aside under a new name, and [] is returned."""
    if not os.path.exists(path):
        return []
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            return data
        raise ValueError("not a list")
    except (ValueError, UnicodeDecodeError) as e:
        stamp = time.strftime("%Y%m%d-%H%M%S")
        root, ext = os.path.splitext(path)
        aside = f"{root}.corrupt-{stamp}{ext}"
        try:
            os.replace(path, aside)
            print(f"[packager] WARNING: {path} could not be read ({e}); "
                  f"kept as {aside}, starting a new queue")
        except OSError:
            print(f"[packager] WARNING: {path} could not be read ({e}) or moved aside")
        return []


def _rejected_path():
    return os.path.join(os.path.dirname(QUEUE_PATH), "rejected_queue.json")


def _load_queue():
    with _queue_lock:
        return _read_json_list(QUEUE_PATH)


def _save_queue(q):
    with _queue_lock:
        _atomic_write_json(QUEUE_PATH, q)


def _enqueue(payload: dict):
    """Add one session to the local queue (never deletes before server confirms)."""
    # stamp a uuid if not already there — needed for idempotent sync (Week 3)
    if "session_uuid" not in payload:
        payload["session_uuid"] = str(uuid.uuid4())
    with _queue_lock:
        q = _load_queue()
        q.append(payload)
        try:
            _save_queue(q)
        except OSError as e:
            _unsaved.append(payload)
            print(f"[packager] WARNING: could not write the queue ({e}); "
                  f"session kept in memory and will still be sent  uuid={payload['session_uuid']}")
            return
    print(f"[packager] Queued locally ({len(q)} pending)  uuid={payload['session_uuid']}")


def _persist_unsaved():
    """Write sessions held in memory (after a full disk) to the queue file."""
    with _queue_lock:
        if not _unsaved:
            return
        q = _load_queue()
        have = {s.get("session_uuid") for s in q}
        try:
            _save_queue(q + [s for s in _unsaved if s.get("session_uuid") not in have])
            _unsaved.clear()
        except OSError:
            pass                                  # still full; keep them in memory


# ------------------------------------------------------------------ #
# Login: trade the long-lived device key for a 15-minute access pass  #
# ------------------------------------------------------------------ #

_access = {"token": None, "expires_at": 0.0}


def _reset_auth():
    _access["token"] = None
    _access["expires_at"] = 0.0


def _get_access_token(force: bool = False):
    """
    Return a valid access token, or None if we cannot get one right now.
    None is NOT the session's fault, so callers keep the session queued.
    """
    if not force and _access["token"] and time.time() < _access["expires_at"] - 30:
        return _access["token"]

    if not DEVICE_TOKEN:
        print("[packager] DEVICE_TOKEN is not set - sessions stay queued. "
              "Run scripts/create_device.py and set DEVICE_TOKEN.")
        return None

    try:
        r = requests.post(
            f"{API_BASE}/api/device/login",
            json={"device_token": DEVICE_TOKEN},
            timeout=5,
        )
    except requests.exceptions.RequestException:
        # any network failure, including a reply cut off half-way
        print("[packager] Server unreachable (login) - will retry")
        return None

    if r.status_code == 200:
        try:
            body = r.json()
            _access["token"] = body["access_token"]
        except (ValueError, KeyError, TypeError):
            print("[packager] Unreadable login reply - will retry")
            return None
        _access["expires_at"] = time.time() + float(body.get("expires_in", 900))
        return _access["token"]

    _reset_auth()
    if r.status_code == 401:
        print("[packager] Device key unknown or revoked - sessions stay queued")
    else:
        print(f"[packager] Login failed {r.status_code} - will retry")
    return None


# ------------------------------------------------------------------ #
# Convert one session into the shape /api/sync expects                #
# ------------------------------------------------------------------ #

def _to_sync_session(payload: dict) -> dict:
    summary = payload.get("summary") or {}
    reps = []
    for r in payload.get("reps", []):
        faults = []
        for f in r.get("faults", []):
            faults.append(f.get("fault_text") if isinstance(f, dict) else str(f))
        reps.append({
            "rep_number":    r.get("rep_number", 0),
            "max_angle":     r.get("max_angle"),
            "min_angle":     r.get("min_angle"),
            "rom":           r.get("rom"),
            "duration_s":    r.get("duration_s"),
            "quality_score": r.get("quality_score"),
            "faults":        [x for x in faults if x],
        })
    return {
        "session_uuid": payload["session_uuid"],
        "exercise":     payload.get("exercise") or "unknown",
        "total_reps":   payload.get("total_reps", len(reps)),
        "mean_rom":     payload.get("mean_rom", summary.get("mean_rom")),
        "mean_quality": payload.get("mean_quality", summary.get("mean_quality")),
        "date":         payload.get("date") or datetime.date.today().isoformat(),
        "reps":         reps,
    }


# ------------------------------------------------------------------ #
# Send one session (returns True on success)                          #
# ------------------------------------------------------------------ #

def _try_send(payload: dict) -> bool:
    """
    Attempt a single upload to /api/sync.
    Returns True  -> server has the session (stored, or already had it).
    Returns False -> should retry later (5xx, timeout, no connection, no login).
    Raises        -> bad request (4xx other than 401) - do NOT retry.
    """
    token = _get_access_token()
    if token is None:
        return False

    body = {"sessions": [_to_sync_session(payload)]}

    try:
        for attempt in (1, 2):
            r = requests.post(
                f"{API_BASE}/api/sync",
                json=body,
                headers={"Authorization": f"Bearer {token}"},
                timeout=5,
            )
            if r.status_code == 401 and attempt == 1:
                # access pass expired - get a fresh one and try once more
                token = _get_access_token(force=True)
                if token is None:
                    return False
                continue
            break
    except requests.exceptions.Timeout:
        print("[packager] Timeout - will retry")
        return False
    except requests.exceptions.RequestException:
        # server unreachable, or it went down while replying (the reply is
        # cut off): the session may or may not be stored, so send it again;
        # the server answers "duplicate" if it already has it
        print("[packager] Server unreachable - will retry")
        return False

    if r.status_code == 200:
        try:
            results = r.json().get("results", [])
            status = results[0].get("status") if results else None
        except (ValueError, AttributeError, IndexError, TypeError):
            print("[packager] Unreadable reply - will retry")
            return False
        if status in ("stored", "duplicate"):
            print(f"[packager] Server has it ({status})  "
                  f"uuid={payload.get('session_uuid')}")
            return True
        print("[packager] Unexpected reply - will retry")
        return False
    if r.status_code == 401 or r.status_code >= 500:
        print(f"[packager] Server said {r.status_code} - will retry")
        return False

    # 400, 413, 422 etc - retrying won't help
    print(f"[packager] Rejected {r.status_code} - moving to rejected list")
    raise ValueError(f"Server rejected session: {r.status_code} {r.text}")


# ------------------------------------------------------------------ #
# Flush the queue with exponential back-off                           #
# ------------------------------------------------------------------ #

def flush_queue():
    """
    Try to send every queued session.
    Uses exponential back-off: 2s, 4s, 8s … up to 60s between attempts.
    Sessions that the server rejects (4xx) go to rejected_queue.json.
    Never deletes a session from the queue until the server confirms.
    """
    _persist_unsaved()
    with _queue_lock:
        q = _load_queue()
        seen = {s.get("session_uuid") for s in q}
        q += [s for s in _unsaved if s.get("session_uuid") not in seen]
    if not q:
        return

    sent     = []
    rejected = []

    for session in q:
        delay = _INITIAL_DELAY
        success = False

        for attempt in range(1, _MAX_ATTEMPTS + 1):
            try:
                success = _try_send(session)
            except ValueError:
                # 4xx — server won't accept this, stop retrying
                rejected.append(session)
                success = False
                break

            if success:
                sent.append(session)
                break

            # failed but retryable — wait and try again
            if attempt < _MAX_ATTEMPTS:
                print(f"[packager] Waiting {delay}s before retry "
                      f"{attempt + 1}/{_MAX_ATTEMPTS} ...")
                time.sleep(delay)
                delay = min(delay * 2, _MAX_DELAY)

        if not success and session not in rejected:
            print(f"[packager] Giving up on session "
                  f"uuid={session.get('session_uuid')} after {_MAX_ATTEMPTS} attempts")

    done = {s.get("session_uuid") for s in sent + rejected}
    with _queue_lock:
        # save rejected sessions separately so they are not lost
        if rejected:
            rej_path = _rejected_path()
            try:
                _atomic_write_json(rej_path, _read_json_list(rej_path) + rejected)
                print(f"[packager] {len(rejected)} session(s) moved to {os.path.basename(rej_path)}")
            except OSError as e:
                done -= {s.get("session_uuid") for s in rejected}    # keep them queued
                print(f"[packager] WARNING: could not write the rejected list ({e}); kept in the queue")

        # remove only what the server confirmed (or rejected), from the queue
        # as it is NOW: sessions queued during this flush stay
        current = _load_queue()
        remaining = [s for s in current if s.get("session_uuid") not in done]
        _unsaved[:] = [s for s in _unsaved if s.get("session_uuid") not in done]
        try:
            if remaining != current:
                _save_queue(remaining)
        except OSError as e:
            print(f"[packager] WARNING: could not update the queue ({e}); "
                  f"sent sessions stay listed and will be answered 'duplicate' next time")
        _persist_unsaved()
    print(f"[packager] Flush done — sent={len(sent)} rejected={len(rejected)} "
          f"remaining={len(remaining) + len(_unsaved)}")


# ------------------------------------------------------------------ #
# Post a session (called from demo_cv.py at end of exercise)          #
# ------------------------------------------------------------------ #

def post_session(session_dict, patient_id=1):
    payload = dict(session_dict)
    payload["patient_id"] = patient_id
    payload["session_uuid"] = str(uuid.uuid4())

    # flatten reps into the shape the backend expects
    clean_reps = []
    for r in payload.get("reps", []):
        clean_reps.append({
            "rep_number":    r.get("rep_number", 0),
            "max_angle":     r.get("max_angle", 0.0),
            "min_angle":     r.get("min_angle", 0.0),
            "rom":           r.get("rom", 0.0),
            "duration_s":    r.get("duration_s", 0.0),
            "quality_score": r.get("quality_score"),
            "faults": [{"fault_text": f} for f in r.get("faults", [])],
        })
    payload["reps"] = clean_reps

    def _send():
        try:
            success = _try_send(payload)
        except ValueError:
            # 4xx rejection — queue it so it's not lost, but mark it
            payload["_rejected"] = True
            _enqueue(payload)
            return

        if not success:
            _enqueue(payload)

    threading.Thread(target=_send, daemon=False).start()


# ------------------------------------------------------------------ #
# Live frames (called for every video frame from demo_cv.py)           #
# ------------------------------------------------------------------ #
# Frames go over the live WebSocket (network/live_publisher.py): the
# laptop logs in with its device token, gets a single-use ticket for its
# own patient room, and publishes. A background thread does the network
# work; the video loop only drops the newest frame in a slot.

_live = {"publisher": None, "failed_at": 0.0}


def _live_ticket():
    token = _get_access_token()
    if not token:
        raise ConnectionError("no access token (device offline or not set up)")
    r = requests.post(f"{API_BASE}/patient/me/ws-ticket",
                      headers={"Authorization": f"Bearer {token}"}, timeout=5)
    if r.status_code == 401:
        _reset_auth()
    r.raise_for_status()
    return r.json()


def _live_publisher():
    if _live["publisher"] is None:
        if not DEVICE_TOKEN or time.time() - _live["failed_at"] < 30:
            return None
        try:
            from network.live_publisher import LivePublisherThread
            ws_base = os.environ.get("WS_BASE", API_BASE.replace("http", "ws", 1))
            _live["publisher"] = LivePublisherThread(ws_base, _live_ticket, client="laptop").start()
        except Exception as e:                  # websockets missing etc.: live view off, exercise goes on
            _live["failed_at"] = time.time()
            print(f"[packager] live view unavailable: {e}")
            return None
    return _live["publisher"]


def push_live_frame(state, angle, rep_count, timestamp, fault=None, patient_id=None, landmarks=None):
    """Never blocks the video loop. patient_id is ignored: the device token decides the room."""
    pub = _live_publisher()
    if pub is None:
        return
    pub.frame(timestamp, angle, state, rep_count, fault)
    if landmarks is not None:
        pub.pose(landmarks)


def stop_live():
    if _live["publisher"] is not None:
        _live["publisher"].stop()
        _live["publisher"] = None
