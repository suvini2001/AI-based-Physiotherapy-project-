# Network layer runbook

How to run, test and measure the network layer, and the steps that cannot be
automated (deploy, clean-machine restore, field runs). Week gates from the plan
are at the end.

## 1. Run it locally

```bash
# backend (needs backend/.env: secrets, clinician hash, CORS_ORIGINS)
python main.py
# frontend
cd dashboard && npm ci && npm run dev
```

- Doctor: http://localhost:5173/login → Patients → **Live**.
  Only patients assigned to you can be watched. You are assigned when you create
  the patient or save a prescription for them.
- Patient: http://localhost:5173/patient → "Test the live connection" sends a
  recorded demo exercise to the live view (drop / jitter / stall switches).
- Real exercise: the patient's prescribed camera session is published to the
  live view automatically, with the skeleton.
- Laptop app: `DEVICE_TOKEN=... python demo_cv.py ...` publishes over the same
  WebSocket (device login → ticket).

The PWA (offline shell, install prompt) only works on a build, not in `npm run dev`:

```bash
cd dashboard && npm run build && npx vite preview --port 5173
```

## 2. Tests

```bash
python -m pytest backend/tests          # API, live channel, contracts, sync, replay
python -m pytest tests network/tests    # pipeline, outbox, live frame
cd dashboard && npm test                # JS contract round trip, live client, outbox, read cache
```

## 3. Deploy (Week 7, Person B)

1. A server with Docker, ports 80 and 443 open, and a domain name pointing at it.
2. `cp deploy/env.example deploy/.env` and fill it in (instructions inside).
3. `docker compose --env-file deploy/.env -f deploy/docker-compose.yml up -d --build`
4. Caddy gets the HTTPS certificate by itself. Check `https://<domain>/docs` and
   `https://<domain>/patient`.
5. Run E5 against it (section 5).

## 4. Backups and the clean-machine restore test (Week 7, both)

What is in a backup: the whole database. What is NOT: skeleton recordings and
uploads (Docker volumes `replay_data`, `upload_data`) and the secrets in `.env`.
Keep `.env` in a password manager; copy the two volumes with the backups.

```bash
python scripts/backup.py backup                  # encrypted dump + second copy + row counts
python scripts/backup.py list
```

Restore test, taking turns at the keyboard, on a machine that has never run the project:

1. Fresh clone, empty PostgreSQL, `backend/.env` from the password manager.
2. Copy the newest `.sql.enc` and its `.meta.json` from the SECOND copy location
   (that proves the second copy works too).
3. `python scripts/backup.py restore <file>.sql.enc` → checks the sha256, decrypts,
   restores, then compares every table's row count with the backup.
   Must end with `PASS: every table matches`.
4. Start the API, log in as the clinician, open one patient: data is there.
5. Write down how long it took from step 1 to step 4. That is the recovery time.

## 5. Experiments

**E4 offline sync** (Person A): `python experiments/e4_offline_sync.py` (see its header).

**E3 live monitoring** (Person B):

```bash
python experiments/e3_live_monitoring.py                                 # lan, 4g, 3g, 256k, flaky, 60 s each
python experiments/e3_live_monitoring.py --profiles 256k --duration 600  # Week 5 gate: 10 minutes at 256 kbps
```

Writes `results_network/e3_live.csv`, `e3_live.md`, `e3_results.json`. The server's
own frame-age/RTT log is `results_network/e3_server_frame_log.csv`.

**E5 security** (both):

```bash
python scripts/security_check.py                       # code and .env, before deploying
python scripts/security_check_live.py --local          # a temporary local server
python scripts/security_check_live.py --url https://<domain> --origin https://<domain> \
    --clinician DR001 --clinician-password '...'       # the deployed server
```

Writes `results_network/e5_security.md`.

**Field runs on real networks** (both, Week 8): tether a laptop to a phone on
each network (Dialog, SLT-Mobitel, Hutch), turn off Wi-Fi, then:

```bash
E3_PATIENT_ID=PT... E3_PATIENT_PASSWORD=... E3_CLINICIAN_ID=DR001 E3_CLINICIAN_PASSWORD=... \
python experiments/e3_live_monitoring.py --url https://<domain> --profiles none --duration 300 --label dialog-4g
```

Repeat with `--label slt-4g`, `--label hutch-4g` (and 3G if available). Note the
place, time and signal bars for each run in `e3_live.md`.

**Swap and re-run** (Week 8): A runs E3, B runs E4, then compare with the originals.

**Parity test v0** (Week 7, both): for 3 clips,

1. Python: `python extract_clip.py <clip> <clip>_landmarks.npy` then
   `python make_angles_csv.py <clip> <clip>_landmarks.npy <clip>_python.csv`
2. Browser: open `http://localhost:5173/parity.html`, choose the same clip,
   enter its fps → downloads `<clip>_browser_angles.csv`
3. `python experiments/parity_test.py --pair <clip>_browser_angles.csv <clip>_python.csv` (once per clip, or all
   pairs in one command) → `results_network/parity_v0.md`

## 5b. Paper results in one command

The paper numbers the network experiments N1–N14 (its E1–E3 are the angle experiments):

| Paper | What | Script |
|---|---|---|
| N1–N6 | idempotent sync, delivery under loss, auth, chunk upload, request size, frame format | `backend/tests/network_eval.py` (PostgreSQL) |
| N7 | live monitoring on 11 emulated links (lan, 4g, 3g, 256k, 64k, 2g, 2g-weak, flaky, and 4g/3g/2g with 1/2/5% loss), 5 runs each, median and range | `experiments/e3_live_monitoring.py` |
| N7L | 10 minutes at 256 kbit/s without failure | same, `--full` |
| N7R | the unstable link with the quality restored after 5 instead of 10 good seconds | same, `--up-after 5` |
| N7N | real packet loss made by the Linux kernel (tc netem); Linux or WSL2 only, run by hand | `scripts/netem_run.sh` |
| N8 | data volume per quality level, before and after compression, session records, per month | `experiments/n8_data_volume.py` |
| N8b | browser mode measured through the real frame endpoint and pose worker (needs the AI runtime) | `experiments/n8b_browser_upload.py` |
| N9 | offline queue drain over slow links and outages, real laptop uploader | `experiments/n9_sync_slow_link.py` |
| N10 | 8 access-control checks against a running server | `scripts/security_check_live.py` |
| N11 | clinician connection cut twice mid-session; reconnect time, no rep missed or shown twice | `e3_live_monitoring.py --drops 20,40` |
| N12 | 1, 5 and 10 patient-clinician pairs at once on one server | `experiments/n12_concurrency.py` |
| N13 | server exits after storing a session, or is killed, during an upload; restarted 3 s later | `experiments/n13_server_restart.py` |
| N14 | device queue: restart, crash mid-write, corrupt file, full disk, session ending during an upload, 25 at once; on the current code and the code before the fixes | `experiments/n14_queue_edge_cases.py` |

```bash
python experiments/run_network_paper.py --quick       # ~15 min smoke test, numbers not for the paper
python experiments/run_network_paper.py               # paper run, about 2 hours
python experiments/run_network_paper.py --full --db-url postgresql://physio:PW@localhost:5432/physio
python experiments/run_network_paper.py --only n11 n13 # some steps only; the report uses every result present
python experiments/run_network_paper.py --report-only  # rebuild the tables from existing results
bash scripts/netem_run.sh                              # Linux/WSL2: real loss; then --report-only
```

Close other heavy programs while it runs, because the delay numbers include this computer's own
processing. N8b needs the AI runtime (`AI_PYTHON`, as for browser mode); without it the step is
reported as skipped and the paper text says "estimated" by itself. Outputs in `results_network/`:

- `paper_network.md`: all tables, run settings and the limits to state;
- `paper_network_tables.tex`: the tables for the paper body (`\input{paper_network_tables}`);
- `paper_network_tables_extra.tex`: the detailed N7N/N7R/N11–N14 tables, for an appendix;
- `paper_network_numbers.tex`: every figure the paper text quotes, as `\netv{name}` (also as JSON);
- `raw/<experiment>/`: the delay of every frame of every run.

Commit the results files from the run you cite.

## 6. Week gates

| Week | Gate | How to check |
|---|---|---|
| 1 | Contract tests pass on both sides; round-trip frame matches; compose up; no secrets | `pytest backend/tests/test_contracts.py`, `npm test`, `scripts/security_check.py` |
| 2 | 5 sessions survive closing and reopening in airplane mode | laptop: `tests/test_outbox.py`; browser: `npm test` ("5 sessions survive…"), then by hand on a phone |
| 3 | 20 sessions, 5 duplicates, a killed upload, an expired token: 0 lost, 0 duplicates | E4 |
| 4 | Doctor sees a live skeleton from the replay; unassigned doctor refused; patient cannot publish for someone else | "Test the live connection" + Live view; `backend/tests/test_live_channel.py` |
| 5 | 10 minutes at 256 kbps without a crash; frame-age numbers exist | E3 `--profiles 256k --duration 600` |
| 6 | Doctor reviews the last 30 days with the internet off; every view audited | open patients online, then go offline and reopen them; `GET /api/audit-log` |
| 7 | E5 passes on the deployed server; backup restores on a clean machine; angle gap known | sections 3, 4, 5 |
| 8 | Results for E3, E4, E5; release tagged network-v1 | section 5 |

## 7. What the browser can and cannot do offline

The patient's browser does not measure angles itself: it sends camera frames to
the server, which measures them. So a browser exercise cannot be recorded with
no connection at all. What the browser does offline:

- the app opens (service worker) and shows the last prescription, feedback and session;
- short drops during an exercise are ridden out (the session pauses and carries on);
- if the network is down when the patient presses Save, the save waits in the
  outbox and is sent by itself when the network returns (the server keeps the
  result for 5 minutes);
- the doctor can review patients they already opened.

Fully offline recording is done by the laptop app (`session_packager.py`), or
later by a browser that runs MediaPipe itself (see the parity test).
