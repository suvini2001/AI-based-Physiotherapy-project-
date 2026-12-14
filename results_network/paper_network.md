# Network layer results for the paper

Built 2026-12-14T04:55:40+00:00 by experiments/run_network_paper.py. Machine: Windows-11-10.0.26300-SP0, Python 3.12.10. Settings: {"quick": false, "n7_seconds_per_link": 60, "runs_per_link": 5, "n8_seconds_per_level": 60, "n9_sessions": 50, "full": false}.

| step | exit | seconds |
|---|---|---|
| N13 | 0 | 124 |
| N14 | 0 | 16 |

## N2 Delivery under link failure (idempotent vs. new id per try)

| loss rate | idempotent: lost / duplicates | baseline: lost / duplicates | tries per session |
|---|---|---|---|
| 0% | 0 / 0 | 0 / 0 | 1.0 |
| 10% | 0 / 0 | 0 / 6 | 1.1 |
| 30% | 0 / 0 | 0 / 45 | 1.43 |
| 50% | 0 / 0 | 0 / 92 | 1.92 |

200 sessions per row. Source: network_results.md (backend/tests/network_eval.py).

## N7 Live monitoring under emulated links

| link | delay, cap | runs | frames shown (%) | delay p50 (ms) | p95 (ms) | max (ms) | reps | worst level |
|---|---|---|---|---|---|---|---|---|
| lan | 2 ms, no cap | 5 | 100 (98.3–100) | 7 (6–7) | 9 (8–12) | 15 (13–111) | 115/115 | 0 |
| 4g | 35 ms, 8000 kbit/s | 5 | 100 | 40 (40–41) | 49 (49–49) | 56 (53–65) | 115/115 | 0 |
| 3g | 150 ms, 750 kbit/s | 5 | 100 | 157 (156–160) | 191 (191–192) | 196 (195–199) | 115/115 | 0 |
| 256k | 200 ms, 256 kbit/s | 5 | 100 | 208 (206–209) | 260 (258–260) | 266 (265–270) | 115/115 | 0 |
| 64k | 300 ms, 64 kbit/s | 5 | 100 (99.3–100) | 309 (305–313) | 378 (375–380) | 386 (384–400) | 115/115 | 0 |
| 2g | 500 ms, 16 kbit/s | 5 | 100 (99.8–100) | 568 (564–577) | 645 (644–648) | 718 (685–730) | 115/115 | 0 |
| 2g-weak | 600 ms, 6 kbit/s | 5 | 25.7 (23.7–28.2) | 2987 (2545–3430) | 6691 (6436–7851) | 7241 (6837–8550) | 115/115 | 3 |
| flaky | 80 ms, 1500 kbit/s, stalls | 5 | 37.7 (37.7–39.2) | 105 (101–109) | 4192 (4089–4287) | 5037 (4986–5086) | 115/115 | 3 |
| 4g-loss1 | 35 ms, 8000 kbit/s, 1% loss | 5 | 100 | 41 (40–42) | 116 (56–120) | 321 (314–447) | 115/115 | 0 |
| 3g-loss2 | 150 ms, 750 kbit/s, 2% loss | 5 | 100 | 169 (163–172) | 587 (549–646) | 1243 (693–1550) | 115/115 | 0 |
| 2g-loss5 | 500 ms, 16 kbit/s, 5% loss | 5 | 23.5 (23.3–28.7) | 6623 (1808–7964) | 9919 (6596–13919) | 10518 (6995–14519) | 115/115 | 3 |

Median over 5 runs of 60 s per link (a different jitter/loss seed each run), range in brackets. 10 frames/s published; the first 2 s of each run are warm-up and left out of the delay figures. Delay is publisher → server → clinician on one clock; max is the largest single frame delay seen. Frames shown = share of published frames the clinician received (the server skips stale frames on purpose). Every rep event must arrive. Per-frame logs: results_network/raw/n7_live/.

- lan run 1: 10 frames not shown — publisher skipped 10, server refused (too fast) 0, thinned 0, stale 0, other 0.
## N7R Quality recovery speed on the unstable link

| step up after | runs | frames shown (%) | delay p50 (ms) | p95 (ms) | max (ms) | reps |
|---|---|---|---|---|---|---|
| 10 s good | 5 | 37.7 (37.7–39.2) | 105 (101–109) | 4192 (4089–4287) | 5037 (4986–5086) | 115/115 |
| 5 s good | 5 | 37.7 (36.2–38.8) | 103 (97–109) | 4246 (4180–4296) | 5063 (5034–5090) | 115/115 |

Link: flaky (80 ms, 1500 kbit/s, stalls). The quality steps down after one bad second and up again only after this many good seconds.

**N7L stability:** 600 s at 256 kbit/s: shown 99.9%, delay p50/p95/max 208.0/260.2/341.7 ms, reps 239/239, reconnects 0, crashed: False.

## N11 Clinician connection cut in the middle of a session

| link | runs | cuts | reconnect time | reps during a cut, delivered | all reps | repeated events shown |
|---|---|---|---|---|---|---|
| lan | 5 | 10 | 0.5 s (0.4–0.7) | 10/10 | 115/115 | 0 (suppressed: 0) |
| 3g | 5 | 10 | 1.1 s (1.0–1.3) | 10/10 | 115/115 | 0 (suppressed: 0) |
| 2g | 5 | 10 | 2.5 s (2.1–3.2) | 15/15 | 115/115 | 0 (suppressed: 0) |

The clinician's connection is cut twice per run. Reconnect time: cut until the clinician is receiving again (new ticket, new connection, resume from the last event seen). Events resent on resume that the clinician already had are suppressed by their sequence number.

## N12 Several patient-clinician pairs at once

| link | pairs | runs | delay p50 (ms) | p95 (ms) | worst pair p95 (ms) | lowest share shown (%) | reps | worst level | server CPU (%) |
|---|---|---|---|---|---|---|---|---|---|
| lan | 1 | 3 | 6 (5–6) | 7 (7–8) | 7 (7–8) | 100 (99.7–100) | 33/33 | 0 | 6 (4–7) |
| lan | 5 | 3 | 9 (9–11) | 12 (11–13) | 12 (12–14) | 100 | 165/165 | 0 | 21 (20–22) |
| lan | 10 | 3 | 16 (8–20) | 25 (13–30) | 28 (17–34) | 100 | 330/330 | 0 | 41 (39–45) |
| 256k | 1 | 3 | 208 (204–208) | 258 (257–259) | 258 (257–259) | 100 | 33/33 | 0 | 6 (6–7) |
| 256k | 5 | 3 | 214 (212–215) | 262 (260–263) | 265 (264–266) | 100 | 165/165 | 0 | 31 (29–32) |
| 256k | 10 | 3 | 215 (211–218) | 267 (262–269) | 270 (265–272) | 100 | 330/330 | 0 | 54 (52–55) |

All pairs run at the same time against one server process. CPU: the whole test process (server and all clients), so an upper bound for the server.

## N8 Data volume

Skeleton content: data/elbow_A_landmarks.npy (real). On the wire = WebSocket bytes after compression, framing included, TLS excluded. Before compression = the same messages as sent by the application.

| level | frames/s | to clinician (kbit/s) | before compression (kB/min) | on the wire (kB/min) | compression factor | skeleton share before compression |
|---|---|---|---|---|---|---|
| 0 | 9.98 | 10.4 | 204.5 | 78.3 | 2.6 | 89% |
| 1 | 10.0 | 6.3 | 114.0 | 47.1 | 2.4 | 80% |
| 2 | 5.02 | 1.0 | 13.2 | 7.2 | 1.8 | 0% |
| 3 | 1.03 | 0.4 | 6.1 | 2.9 | 2.1 | 0% |
Browser mode, estimated from JPEG sizes (median 18404 B, Project-demo.mp4): 2502.9 kbit/s at 17 frames/s (18772.1 kB/min), payload only.

Session record, 10 reps: 1379 B (294 B gzip). One minute of skeleton recording: 45482 B gzip.

Per patient per month (sessions per month 30.3, minutes per session 5, reps per session 10, live view open whole session (worst case)): laptop sync MB 0.042, laptop live upload MB 12.33, doctor live download MB 11.88, skeleton recordings gzip MB 6.9, browser mode upload MB at 17fps 2847.1.

## N9 Offline queue drain over slow links (real laptop uploader)

| link | sessions | drain time | tries/session | timeouts | answered duplicate | lost | stored twice | queue left |
|---|---|---|---|---|---|---|---|---|
| lan | 50 | 2.13 s | 1.0 | 0 | 0 | 0 | 0 | 0 |
| 3g | 50 | 17.57 s | 1.0 | 0 | 0 | 0 | 0 | 0 |
| 256k | 50 | 22.74 s | 1.0 | 0 | 0 | 0 | 0 | 0 |
| 64k | 50 | 33.41 s | 1.0 | 0 | 0 | 0 | 0 | 0 |
| flaky | 50 | 10.39 s | 1.0 | 0 | 0 | 0 | 0 | 0 |
| outage | 50 | 31.34 s | 1.06 | 3 | 3 | 0 | 0 | 0 |

The 'outage' link freezes 7 s of every 10 s, longer than the uploader's 5 s timeout, so some uploads are stored but their reply is lost; the retry must be answered 'duplicate'.

## N10 Access control

8 of 8 checks passed against `http://127.0.0.1:60464`:

- PASS 1. Every data route needs a login
- PASS 2. Forged and misused tokens are refused
- PASS 3. A patient cannot read another patient's data
- PASS 4. Old unauthenticated routes are gone
- PASS 5. Live channel: only the right people get in
- PASS 6. Security headers (and HTTPS when deployed)
- PASS 7. CORS allows our site and no other
- PASS 8. Repeated bad device logins are slowed down (429)

## N13 Server crash and restart during uploads

| scenario | runs | sessions each | time to upload all (s) | answered duplicate | lost | stored twice |
|---|---|---|---|---|---|---|
| crash-after-commit | 5 | 50 | 10.3 (10.2–10.4) | 5 | 0 | 0 |
| kill | 5 | 50 | 10.9 (10.4–11.0) | 0 | 0 | 0 |

Real server as its own process on a SQLite file, real laptop uploader; the server is down 3 s. crash-after-commit: the server stores a session and exits before replying. kill: the process is killed outright part-way through the queue.

## N14 Offline queue edge cases

| case | passed, current | passed, before fixes |
|---|---|---|
| device restarts with sessions queued (recording date kept) | 5/5 | 5/5 |
| process dies while writing the queue | 5/5 | 0/5 |
| queue file corrupted (cut off) | 5/5 | 0/5 |
| queue file holds the wrong kind of data | 5/5 | 0/5 |
| disk full when a session ends | 5/5 | 0/5 |
| disk full and server down | 5/5 | 0/5 |
| session ends while an upload is running | 5/5 | 0/5 |
| 25 sessions queued at the same moment | 5/5 | 0/5 |
| rejected-sessions file corrupted | 5/5 | 0/5 |
| server dies while sending its reply | 5/5 | 0/5 |

Each case run 5 times. 'before fixes': session_packager.py at d5c61fc.

## Limits to state in the paper

- N7, N9, N11, N12 run on emulated links on one machine (delay, jitter, bandwidth cap, stalls, and random loss modelled as a TCP retransmission delay). N7N uses real packet loss (tc netem) but is still one machine. No run on a real mobile network.
- Quality thresholds (one bad second steps down, ten good seconds step up, RTT bounds, the 20% skip and 0.5 s send rules) were set by hand and the RTT rule was revised after early runs on these same emulated links. The round trip is measured once per 5 s heartbeat, so a fast-filling weak link is noticed only seconds after its queue starts to grow (LIVE_PROBE_S=1 did not clearly help).
- Delay is the network path only (publisher to clinician). Camera capture and pose estimation come on top (N8b: server pose time per frame; laptop mode: about one frame at ~17 frames/s).
- Data volume excludes TLS and TCP/IP headers (roughly 5-10% more for small messages).
- N10 checks access control on a running server; TLS configuration, token storage on the device and penetration testing were not tested.
- The server trusts the session date the device sends (recorded on the device's own clock).
- Fictional data. N12 tests up to 10 pairs on one machine, not a production deployment.
