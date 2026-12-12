# Network-layer evaluation

Run: 2026-12-07T14:24:37, sessions=200, seed=1, runtime 103 s. Database: PostgreSQL 17.11 (throwaway database physio_neteval_9129832b, dropped afterwards). Fictional data, real routes of backend/sync.py.

## N1 Idempotent sync (same session sent repeatedly)

| test | sessions | posts | rows_in_db | reps_in_db | stored | duplicate | correct |
|---|---|---|---|---|---|---|---|
| sequential, each session sent 1x | 200 | 200 | 200 | 2000 | 200 | 0 | True |
| sequential, each session sent 2x | 200 | 400 | 200 | 2000 | 200 | 200 | True |
| sequential, each session sent 5x | 200 | 1000 | 200 | 2000 | 200 | 800 | True |
| sequential, each session sent 10x | 200 | 2000 | 200 | 2000 | 200 | 1800 | True |
| concurrent, 8 threads, same session_uuid | 40 | 320 | 40 | 400 | 40 | - | True |
| concurrent batches, 8 threads, [own, shared] each | 360 | 320 | 360 | 3600 | 320 | lost after 'stored': 0 | True |

`correct` = exactly one database row per session. Concurrent row = 8 threads post the same session_uuid at once. Concurrent-batches row = 8 threads each post [own new session, shared session] at once; `correct` also requires that no session reported 'stored' is missing from the database.

## N2 Offline queue under link failure

Half the failures lose the request, half lose the response after the server stored the session. Client keeps the session until confirmed, 5 attempts per flush, two flushes. The baseline generates a new id on every try (no idempotency key).

| loss_rate | mode | queued | delivered | lost | rows_in_db | duplicates | attempts_per_session |
|---|---|---|---|---|---|---|---|
| 0.0 | idempotent (session_uuid kept) | 200 | 200 | 0 | 200 | 0 | 1.0 |
| 0.0 | baseline (new id per try) | 200 | 200 | 0 | 200 | 0 | 1.0 |
| 0.1 | idempotent (session_uuid kept) | 200 | 200 | 0 | 200 | 0 | 1.1 |
| 0.1 | baseline (new id per try) | 200 | 200 | 0 | 206 | 6 | 1.1 |
| 0.3 | idempotent (session_uuid kept) | 200 | 200 | 0 | 200 | 0 | 1.43 |
| 0.3 | baseline (new id per try) | 200 | 200 | 0 | 245 | 45 | 1.43 |
| 0.5 | idempotent (session_uuid kept) | 200 | 200 | 0 | 200 | 0 | 1.92 |
| 0.5 | baseline (new id per try) | 200 | 200 | 0 | 292 | 92 | 1.92 |

## N2b One flush after a long outage

| queued | stored_first_flush | duplicate_second_flush | rows_in_db | flush_seconds |
|---|---|---|---|---|
| 200 | 200 | 200 | 200 | 1.733 |

## N3 Authentication and authorisation

| test | got | expected | passed |
|---|---|---|---|
| valid device token -> login | 200 | 200 | True |
| unknown device token -> login | 401 | 401 | True |
| revoked device token -> login | 401 | 401 | True |
| sync with valid access token | 200 | 200 | True |
| sync with no token | 401 | 401 | True |
| sync with expired token | 401 | 401 | True |
| sync with wrong role | 401 | 401 | True |
| sync with wrong signature | 401 | 401 | True |
| sync with garbage token | 401 | 401 | True |
| payload claims another patient_id -> stored under token owner | 1 | 1 | True |
| device revoked after earlier login -> login | 401 | 401 | True |

Passed 11/11.

## N4 Chunked upload with sha256

| scenario | trials | as_expected | rate |
|---|---|---|---|
| intact | 40 | 40 | 100.0% (40/40; 95% CI 91-100) |
| missing chunk -> rejected (409) | 40 | 40 | 100.0% (40/40; 95% CI 91-100) |
| corrupted chunk -> rejected (400) | 40 | 40 | 100.0% (40/40; 95% CI 91-100) |
| dropped then resumed -> accepted | 40 | 40 | 100.0% (40/40; 95% CI 91-100) |

## N5 Request size and server-side processing time (no network)

| reps_in_session | json_bytes | median_ms | p95_ms |
|---|---|---|---|
| 5 | 889 | 12.9 | 33.7 |
| 10 | 1547 | 15.2 | 33.8 |
| 20 | 2869 | 20.2 | 42.0 |
| 50 | 6877 | 35.5 | 51.7 |

## N6 Live frame format

| frames | roundtrip_ok | encode_decode_us | binary_bytes | json_bytes | saving_vs_json | malformed_rejected | blank_jpeg_bytes | bandwidth_10fps_bytes_per_s |
|---|---|---|---|---|---|---|---|---|
| 20000 | 20000 | 3.4 | 20 | 108 | 81% | 3/3 | 5427 | 200 |

## Limits (state these in the paper)

- Latency is backend processing only (in-process client, database on the same machine). It is not internet latency; measure that separately with a deployed server if you claim it.
- Link failures are simulated, with request-loss and response-loss in equal share.
- The device client logic here mirrors session_packager's queue rules and calls /api/sync, the same endpoint the shipped session_packager.py uses (device login, then /api/sync).
- Live monitoring (E3) and security (E5) results are in e3_live.md and e5_security.md once those runs are done (docs/network-runbook.md).
