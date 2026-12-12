# Network layer results for the paper

Built 2026-12-12T18:11:09+00:00 by experiments/run_network_paper.py. Machine: Windows-11-10.0.26300-SP0, Python 3.12.10. Settings: {"quick": false, "n7_seconds_per_link": 60, "n8_seconds_per_level": 60, "n9_sessions": 50, "full": false}.

| step | exit | seconds |
|---|---|---|
| N7 | 0 | 518 |

## N2 Delivery under link failure (idempotent vs. new id per try)

| loss rate | idempotent: lost / duplicates | baseline: lost / duplicates | tries per session |
|---|---|---|---|
| 0% | 0 / 0 | 0 / 0 | 1.0 |
| 10% | 0 / 0 | 0 / 6 | 1.1 |
| 30% | 0 / 0 | 0 / 45 | 1.43 |
| 50% | 0 / 0 | 0 / 92 | 1.92 |

200 sessions per row. Source: network_results.md (backend/tests/network_eval.py).

## N7 Live monitoring under emulated links

| link | delay / jitter / cap | stalls | delivered | e2e p50 | e2e p95 | reps delivered | worst level | to doctor |
|---|---|---|---|---|---|---|---|---|
| lan | 2 / 1 ms / none | — | 98.5% | 6.1 ms | 7.9 ms | 23/23 | 0 | 10.3 kbit/s |
| 4g | 35 / 10 ms / 8000 kbit/s | — | 100.0% | 39.9 ms | 48.4 ms | 23/23 | 0 | 10.5 kbit/s |
| 3g | 150 / 40 ms / 750 kbit/s | — | 100.0% | 158.1 ms | 191.2 ms | 23/23 | 0 | 10.5 kbit/s |
| 256k | 200 / 60 ms / 256 kbit/s | — | 100.0% | 209.5 ms | 259.0 ms | 23/23 | 0 | 10.5 kbit/s |
| 64k | 300 / 80 ms / 64 kbit/s | — | 100.0% | 311.1 ms | 379.1 ms | 23/23 | 0 | 10.5 kbit/s |
| 2g | 500 / 150 ms / 16 kbit/s | — | 100.0% | 573.4 ms | 649.3 ms | 23/23 | 0 | 10.5 kbit/s |
| 2g-weak | 600 / 200 ms / 6 kbit/s | — | 25.5% | 3271.4 ms | 6549.0 ms | 23/23 | 3 | 1.8 kbit/s |
| flaky | 80 / 30 ms / 1500 kbit/s | 5s every 20s | 39.2% | 107.0 ms | 4205.6 ms | 23/23 | 3 | 3.5 kbit/s |

60 s per link, 10 frames/s published (first 2 s are warm-up and left out of the delay figures). End-to-end delay is publisher → server → doctor on one clock. Delivered = share of published frames the doctor received (the server skips stale frames on purpose). Every rep event must arrive.

**N7L stability:** 600 s at 256 kbit/s: delivered 100.0%, reps 239/239, reconnects 0, crashed: False.

## N8 Data volume

Skeleton content: data/elbow_A_landmarks.npy (real). On the wire = WebSocket bytes after compression, TLS excluded.

| level | frames/s | doctor receives (kbit/s) | patient sends (kbit/s) | per minute to doctor |
|---|---|---|---|---|
| 0 | 9.93 | 10.4 | 10.8 | 78.2 kB |
| 1 | 10.0 | 6.3 | 6.6 | 47.4 kB |
| 2 | 5.02 | 1.0 | 1.1 | 7.3 kB |
| 3 | 1.02 | 0.4 | 0.4 | 2.9 kB |

Browser configuration (JPEG frames, median 18367 B, Project-demo.mp4): 2498.0 kbit/s at 17 frames/s (18734.8 kB/min).

Session record, 10 reps: 1379 B (295 B gzip). One minute of skeleton recording: 45482 B gzip.

Per patient per month (sessions per month 30.3, minutes per session 5, reps per session 10, live view open whole session (worst case)): laptop sync MB 0.042, laptop live upload MB 12.3, doctor live download MB 11.86, skeleton recordings gzip MB 6.9, browser mode upload MB at 17fps 2841.4.

## N9 Offline queue drain over slow links (real laptop uploader)

| link | sessions | drain time | tries/session | timeouts | answered duplicate | lost | stored twice | queue left |
|---|---|---|---|---|---|---|---|---|
| lan | 50 | 2.42 s | 1.0 | 0 | 0 | 0 | 0 | 0 |
| 3g | 50 | 18.05 s | 1.0 | 0 | 0 | 0 | 0 | 0 |
| 256k | 50 | 23.44 s | 1.0 | 0 | 0 | 0 | 0 | 0 |
| 64k | 50 | 33.67 s | 1.0 | 0 | 0 | 0 | 0 | 0 |
| flaky | 50 | 10.8 s | 1.0 | 0 | 0 | 0 | 0 | 0 |
| outage | 50 | 31.97 s | 1.06 | 3 | 3 | 0 | 0 | 0 |

The 'outage' link freezes 7 s of every 10 s, longer than the uploader's 5 s timeout, so some uploads are stored but their reply is lost; the retry must be answered 'duplicate'.

## N10 Access control

8 of 8 checks passed against `http://127.0.0.1:54985`:

- PASS 1. Every data route needs a login
- PASS 2. Forged and misused tokens are refused
- PASS 3. A patient cannot read another patient's data
- PASS 4. Old unauthenticated routes are gone
- PASS 5. Live channel: only the right people get in
- PASS 6. Security headers (and HTTPS when deployed)
- PASS 7. CORS allows our site and no other
- PASS 8. Repeated bad device logins are slowed down (429)

## Limits to state in the paper

- N7–N9 links are emulated on one machine (delay, jitter, bandwidth cap, stalls); packet loss is modelled as stalls because TCP retransmits lost packets. Real-network runs: use --url on a tethered laptop.
- Delay excludes camera capture and pose estimation; it is the network path only.
- Data volume excludes TLS and TCP/IP headers (roughly 5-10% more for small messages).
- Fictional data, one patient and one clinician at a time.
