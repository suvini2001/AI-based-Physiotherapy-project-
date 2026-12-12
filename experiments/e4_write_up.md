# E4: Offline sync experiment

**Date of run:** 12 Dec 2026 (a first run on 11 Dec gave the same pass result)  
**Result:** PASSED (20 sessions arrived, 0 lost, 0 duplicates, queue empty)  
**Script:** `experiments/e4_offline_sync.py` (results in `experiments/e4_results.json`)

## Question

If a patient's laptop loses its connection, or the connection breaks in the middle of an upload, do any sessions get lost or stored twice when the connection comes back?

## How it was tested

The test ran against the real server, using the real laptop uploader (`session_packager.py`) and the real routes `/api/device/login` and `/api/sync`. A test device key was used, so the laptop logged in the same way a real one would.

| Step | What happened |
|---|---|
| 1 | 5 sessions were sent while the server was reachable. |
| 2 | 15 sessions were written to the offline queue (no connection). |
| 3 | 5 of those 15 were queued a second time (duplicate uploads). |
| 4 | For 3 sessions the server stored the session but the reply was dropped, so the laptop did not know it had worked (a "killed" upload). |
| 5 | The laptop's login pass was replaced by an expired one. |
| 6 | The queue was flushed. |
| 7 | All 20 unique sessions were sent again to check what the server holds. |

## Results

| Measure | Result |
|---|---|
| Unique sessions created | 20 |
| Found on the server afterwards | 20 |
| Lost | 0 |
| Duplicate uploads sent | 5 (all answered "duplicate", none stored twice) |
| Uploads whose reply was lost | 3 (retried, server answered "duplicate") |
| Expired login pass | renewed automatically, nothing lost |
| Rows for the test patient on the server | 70 before, 90 after (exactly 20 new) |
| Duplicates stored on the server | 0 |
| Queue after flush | 0 entries, 0 rejected |
| Flush: sent / rejected / remaining | 20 / 0 / 0 |

## What this shows

- **Nothing is lost.** A session that cannot be sent stays in the queue until the server accepts it.
- **Nothing is stored twice.** Each session carries a unique id. If the same id arrives again, because it was queued twice or because a reply was lost, the server says "duplicate" and keeps one copy.
- **A lost reply is safe.** The laptop cannot tell "the server never got it" from "the server got it but I never heard back", so it sends again. The duplicate rule makes that harmless.
- **An expired login pass is not treated as a bad session.** The laptop gets a new pass and continues.

## Timing

| Measure | Value |
|---|---|
| Upload time while online (5 sessions) | mean 34.9 ms, median 29.4 ms, max 56.3 ms |
| Flush of the 20-entry queue (includes 3 retries of 0.2 s and the login renewal) | 1,211 ms |

Server and laptop program ran on the same computer, over `127.0.0.1`. An earlier run that used `localhost` showed about 2.1 s per upload and 52 s for the flush. That was a Windows quirk (it tries an IPv6 route first and waits about 2 s), not a real network cost, so those figures were discarded.

## Limits of this run

- **One machine, no real network loss.** The lost connection and the lost replies were simulated on one computer. The timing above is therefore the cost of the software only. Behaviour on a weak mobile network (the 256 kbps profile in the plan) was not tested in this experiment.
- **Small test.** 20 sessions, one device, one patient.
- **Retry wait was shortened.** The wait between retries was set to 0.2 s so the experiment finishes quickly. The real uploader waits longer between retries.

## How to repeat it

```
python scripts/create_device.py <test_patient_id> "E4 laptop"
$env:DEVICE_TOKEN="<token printed above>"
$env:API_BASE="http://127.0.0.1:8000"   # use 127.0.0.1, not localhost
$env:E4_PHYSIO_ID="DR001"
$env:E4_PHYSIO_PASSWORD="<doctor password>"
python experiments/e4_offline_sync.py run
python experiments/e4_offline_sync.py report
```

The experiment adds 20 fictional sessions to the patient that owns the key, so use a test patient.