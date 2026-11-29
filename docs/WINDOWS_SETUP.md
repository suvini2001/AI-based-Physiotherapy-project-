# Windows camera and AI test guide

These steps apply to the Windows compatibility fixes after commit `d14f578`. They
are not available in that older commit. Use this guide only after the fix is
committed/pushed and you have updated your copy of `dev/prabash-physiotrack-web`.

The known Unix-only pipe transport and launcher paths have been replaced. The
regression suite is verified on macOS; a native Windows run and a real webcam
exercise still need validation. A Windows/Linux GitHub Actions workflow is
included to make that distinction visible. Do not describe Windows support as
verified until those checks pass.

## Prerequisites

- Windows x64 (Intel/AMD), Git, Python **3.11 x64** with the `py` launcher, and
  Node.js **22.12 or newer**. Windows ARM and 32-bit Python are not validated.
- Chrome or Edge. Allow camera access in Windows privacy settings and the browser.
- Run these commands in **PowerShell**, not WSL. Environment activation is not
  required, so no PowerShell execution-policy changes are needed.

Check installations:

```powershell
py -3.11 --version
node --version
npm.cmd --version
git --version
```

## Isolated installation

Clone into a new folder rather than modifying another teammate's working copy:

```powershell
git clone --branch dev/prabash-physiotrack-web https://github.com/suvini2001/AI-based-Physiotherapy-project-.git physiotrack-test
cd physiotrack-test
py -3.11 -m venv .venv-web
.\.venv-web\Scripts\python.exe -m pip install -r backend\requirements-web.txt
cd dashboard
npm.cmd ci
cd ..
py -3.11 scripts\setup_web_ai.py
```

Stop at the first failed command and share its error, excluding credentials.
The AI environment stays in `.venv-ai`; web dependencies stay in `.venv-web`.
The locked AI dependencies have Windows Python 3.11 wheels except `fastdtw`, whose
upstream source distribution provides a pure-Python fallback if compilation is
unavailable. This wheel inventory is installation evidence, not a Windows
runtime test. Do not change research requirements or model files to hide failures.

For an existing **clean test clone**, stop its demo before updating:

```powershell
git status --short
git pull --ff-only
```

If it has local changes or the branch differs, use a fresh clone instead. Do not
reset or overwrite a teammate's changes.

## Check the AI before opening the app

```powershell
.\.venv-web\Scripts\python.exe scripts\run_web_ai.py --check
$env:RUN_AI_RUNTIME_TESTS = '1'
.\.venv-web\Scripts\python.exe -m pytest backend\tests\test_ai_runtime.py -q
Remove-Item Env:RUN_AI_RUNTIME_TESTS
```

The diagnostic now tests the actual worker transport, both exercise variants,
blank-frame processing and finish. Success prints `available: true` and
`transport: "passed"`. The runtime suite should report **3 passed**. A crash or
missing dependency must be resolved before claiming the AI is working.

## Start and test the camera first

```powershell
.\.venv-web\Scripts\python.exe scripts\start_ai_demo.py
```

Keep this terminal open. Open **http://localhost:5180/camera-test** in Windows
Chrome/Edge and click **Start Camera**. This preview needs no login or backend AI;
it never uploads frames. Click **Stop Camera** to release the webcam. A pending
permission prompt can also be cancelled with Stop Camera.

Use `localhost`, not a LAN IP over plain HTTP: browsers require a secure context
for camera access. If the camera does not open:

- **Permission denied:** allow this site's camera permission and check operating
  system privacy controls. Reload and retry after changing permissions.
- **No camera:** enable/connect the webcam and check its hardware privacy switch.
- **Camera busy/unreadable:** close Teams, Zoom and other camera apps, then retry.
- **Waiting for permission:** answer the browser prompt or stop to cancel it.
- **Page does not load:** inspect the launcher's terminal output and check that
  ports 5180 and 8002 are free. Do not open the Vite network URL for camera testing.

## Test the complete workflow

In a second PowerShell window, inside `physiotrack-test`:

```powershell
Get-Content .local-ai-demo\access.txt
```

Keep those generated credentials private. No shared `.env.local` or PostgreSQL
credentials are required. The demo forces its own SQLite database and fictional
accounts; it does not connect to the shared database.

1. Open **http://localhost:5180/patient** and sign in with the generated patient
   account. A three-repetition elbow prescription is created on first setup.
2. Open **Real AI Session**. This page stays accessible for local camera testing
   even when the dashboard reports AI unavailable. Use **Recheck AI availability**
   after fixing/restarting the backend.
3. Click **Start camera preview**. Confirm the picture before starting analysis.
   The preview stays local; consent is only required for sending frames to AI.
4. Select the arm, agree to frame processing and click **Start real analysis**.
   Observe READY, CALIB, then COUNT. If AI startup fails, the local preview stays
   available and the error is displayed. No synthetic replacement results are used.
5. Follow the displayed calibration instructions. Compare observed movements
   with counted reps. After completion, save promptly (60-second idle timeout).
6. Open **http://localhost:5180/login** in another tab, sign in as the generated
   clinician, and check session/repetition history. During a fresh session, use
   **Live**, choose the patient and click **Connect**.
7. Test stop/discard, back navigation and logout. Camera tracks must stop and
   discarded work must not become a saved result. The separate simulation must
   never save research measurements.
8. Press **Ctrl+C** in the launcher's terminal to stop both services.

If any step fails, share the exact command or URL, error text, OS/CPU/Python
versions, whether the standalone camera preview worked, and whether the AI
transport diagnostic passed. Do not share passwords, token values or config files.

## Development checks

```powershell
.\.venv-web\Scripts\python.exe -m pytest backend\tests\test_web_api.py backend\tests\test_ai_api.py backend\tests\test_worker_transport.py backend\tests\test_launchers.py -q
.\.venv-ai\Scripts\python.exe -m pytest backend\tests\test_ai_worker.py -q
$env:AI_PYTHON = (Resolve-Path .\.venv-ai\Scripts\python.exe).Path
cd dashboard
npx.cmd playwright install chromium
npm.cmd run test:e2e
npm.cmd run build
npm.cmd run lint
```

Playwright uses its installed Chromium by default on Windows/Linux, or
`CHROME_PATH` if explicitly set. Browser tests use a synthetic webcam and a
disposable SQLite DB; they do not establish real webcam exercise accuracy.
