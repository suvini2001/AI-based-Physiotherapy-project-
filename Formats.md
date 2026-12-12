Data formats (agreed between Person A and Person B)

Rule: neither of us changes these without telling the other.

1. Landmark file (A makes it, B reads it)
- File type: .npy (a saved NumPy array)
- Shape: (frames, 33, 4)
- frames = one entry per video frame
- 33 = one entry per body point (MediaPipe Pose order)
- 4 = x, y, z, visibility
- x and y are 0 to 1 across the picture; visibility is 0 to 1
- If no person is found in a frame, all its numbers are NaN
- Sample file: data/sample_landmarks.npy

2. Angle file (B makes it, later steps read it)
- File type: .csv
- One row per frame
- Columns: frame, time_s, elbow_angle, valid
- frame = frame number starting at 0
- time_s = time in seconds
- elbow_angle = angle in degrees
- valid = 1 if the angle is usable, 0 if not
- Sample file: data/sample_angles.csv

Naming clips and files: person_exercise_camera, for example elbow_A_laptop.mp4

# Live Frame Binary Layout — v1

Fixed 20-byte frame. Little-endian. Code: `network/live_frame.py` (Python) and
`dashboard/src/live/liveFrame.js` (JavaScript). Both are tested against the same
bytes in `contracts/fixtures/live_frame_roundtrip.json`.

| Offset | Bytes | Type   | Field        | Notes                                         |
|--------|-------|--------|--------------|-----------------------------------------------|
| 0      | 1     | uint8  | version      | Always 1                                      |
| 1      | 4     | float32| timestamp    | Seconds since session start                   |
| 5      | 4     | float32| joint_angle  | Degrees. NaN = no angle (person not tracked)  |
| 9      | 1     | uint8  | state        | See state codes                               |
| 10     | 2     | uint16 | rep_count    | 0–65535                                       |
| 12     | 1     | uint8  | fault_code   | 0 = none, see fault table                     |
| 13     | 4     | uint32 | seq          | Frame counter from the publisher, 0 = not set |
| 17     | 1     | uint8  | level        | Quality level the publisher sends at (0–3)    |
| 18     | 2     | bytes  | reserved     | Zero                                          |

Bytes 13–19 were "reserved, zero" in the first draft. Old decoders still work:
they ignore them, and zero means "not set".

## Fault codes
0 = no fault
1 = elbow_too_low
2 = body_sway
3 = incomplete_rom
255 = other (a fault the table does not list; its text goes in a `rep_done` event)

## State codes
0 = READY
1 = CALIB
2 = COUNT
3 = COMPLETE
4 = TRACKING_LOST
5 = CALIBRATION_FAILED

## Landmark order
MediaPipe Pose order, 33 points, index 0–32. Live and replay skeletons send
`[index, x, y]` with x and y from 0 to 1 across the picture. Elbow angle uses
(shoulder, elbow, wrist) = (12, 14, 16) right, (11, 13, 15) left.

# Live channel — contract_version 1

Schema: `contracts/live_messages.v1.schema.json`. Examples: `contracts/examples/live_messages.json`.
Server: `backend/live.py`. Clients: `dashboard/src/live/liveClient.js`, `network/live_publisher.py`.

1. Get a ticket over HTTPS (single use, 30 seconds):
   - patient / device: `POST /patient/me/ws-ticket` → publisher ticket for their own room
   - clinician: `POST /api/ws-ticket {"patient_id": N}` → subscriber ticket, 403 if not assigned
2. Open `wss://<server>/ws/live/<patient_id>?ticket=<ticket>`
3. First message within 5 s: `{"type":"hello","contract_version":1,"role":"publisher|subscriber","client":"web","last_seq":N}`
   (`last_seq` only when a subscriber resumes)
4. Server answers `welcome` (heartbeat_s, level, frame_hz, pose_hz, event_seq, publisher_online, resumed)

| Message | Direction | Meaning |
|---|---|---|
| binary 20 bytes | publisher → server → subscribers | live frame (newest only, never queued) |
| `pose` | publisher → server → subscribers | skeleton landmarks (dropped at levels 2–3) |
| `event` | publisher → server | `id` (unique), `name`, `data`. Never dropped |
| `ack` | server → publisher | event stored (`duplicate: true` if the id was seen before) |
| `event` | server → subscribers | same event plus `seq` (1, 2, 3 … per room) |
| `ping` / `pong` | both ways | heartbeat; no message for 3 × heartbeat_s = dead link |
| `presence` | server → subscribers | publisher online / offline |
| `level` | server → client | new quality level |
| `stats` | server → subscriber, every second | frame age p50/p95, RTT, sent, dropped (server clock only) |
| `error` | server → client | bad message, connection stays open unless too many |
| `bye` | client → server | closing on purpose |

Event names: `session_start`, `phase`, `rep_done`, `fault`, `session_end`, `offline_recording`, `note`.

Close codes: 4400 protocol error, 4401 bad / used / expired ticket, 4403 wrong patient or role,
4406 unknown contract_version, 4408 no hello in time, 4000 heartbeat lost.

## Quality levels (`network/quality.py`, `dashboard/src/live/quality.js`)

| Level | Frames | Skeleton | When |
|---|---|---|---|
| 0 | 10 Hz | 10 Hz | good link |
| 1 | 10 Hz | 5 Hz | |
| 2 | 5 Hz | off | |
| 3 | 1 Hz | off | very weak link; events still always sent |

Down one level at once after one bad second (over 20% frames skipped, a send over 500 ms, or an
RTT above both 800 ms and 2 × the lowest RTT seen on that connection + 200 ms). Up one level only
after 10 good seconds in a row (under 5% skipped, sends under 150 ms, RTT within both 300 ms or
1.3 × the lowest RTT + 100 ms, whichever is larger). The RTT limits follow the link's own minimum
because a long link is not an overloaded one: only RTT growth means messages are queueing.
The server pings once straight after `welcome` (the empty link's RTT, the baseline), then every
heartbeat. A ping still unanswered counts as at least that slow, so a choked link is noticed
before its reply arrives. `stats` go out every 1 s at levels 0–1, every 2 s at level 2 and every
5 s at level 3 (one message a second costs about 1.5 kbit/s).
Rates are enforced with a token budget (`Pacer`): refilled at the level's rate, saving up to two
tokens, one per message. A source at exactly the allowed rate is never held back by timer wobble;
bursts are at most two messages. The publisher sends at the best level any doctor in the room can use.

# Offline sync — contract_version 1

Schema: `contracts/sync.v1.schema.json` (must match `SessionIn` / `RepIn` in `backend/sync.py`;
`backend/tests/test_contracts.py` checks it).

- `POST /api/device/login {"device_token"}` → 15-minute access token. Rate limited
  (10 tries a minute, 5 failures per 15 minutes per address → 429 with Retry-After).
- `POST /api/sync {"sessions":[...]}` → per session `stored` or `duplicate`. The
  `session_uuid` is made once on the device: a retried upload never makes a second row.
- Chunk upload: `PUT /api/upload/<id>/chunk/<n>`, `GET /api/upload/<id>/status`,
  `POST /api/upload/<id>/complete {"total_chunks","sha256"}`.

# Skeleton recording — skeleton.v1

Schema: `contracts/skeleton_recording.v1.schema.json`. `GET /api/sessions/<id>/replay` (clinician, audited).

```
{"format": "skeleton.v1", "exercise": "elbow_flexion", "side": "right", "joint_ids": [12, 14, 16], "fps": 10,
 "frames": [[t_seconds, angle_or_null, rep_count, state_code, [[index, x, y], ...]], ...]}
```

Browser sessions are recorded by the server. A laptop or phone uploads the same JSON
(plain or gzip) with the chunk upload, using the session's `session_uuid` as the upload id.
