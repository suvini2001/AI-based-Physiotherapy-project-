"""Check that the n8n AI agents work end to end with the backend.

Run from the repo root, with the venv active, while the backend (uvicorn) and
n8n are both running:

    python scripts/check_agents.py              # uses the newest saved session
    python scripts/check_agents.py --session 12 # or a session you choose

What it does, step by step, stopping at the first problem with the likely fix:
  1. reads backend/.env: AGENTS_ENABLED, N8N_WEBHOOK_URL, AGENT_KEY
  2. checks n8n is running, and the backend is running (n8n calls it back)
  3. sends one saved session to the n8n webhook, exactly as the backend does
  4. waits for the agents' answer to arrive back in the database
  5. prints what the agents said (assessment, review flags, coaching message)
It changes nothing except the AI insights of that one session.
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))
os.chdir(BACKEND)                      # so a relative sqlite path in .env means backend/

from dotenv import load_dotenv  # noqa: E402

load_dotenv(BACKEND / ".env")

import requests  # noqa: E402

OK, BAD, INFO = "  OK  ", "  FAIL", "  ..  "


def fail(msg, *fixes):
    print(f"{BAD} {msg}")
    for fix in fixes:
        print(f"         -> {fix}")
    sys.exit(1)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--session", type=int, help="session id to send (default: newest)")
    parser.add_argument("--wait", type=int, default=180, help="seconds to wait for the agents")
    args = parser.parse_args()

    print("1. Settings in backend/.env")
    enabled = os.getenv("AGENTS_ENABLED", "false").lower() == "true"
    url = os.getenv("N8N_WEBHOOK_URL", "")
    key = os.getenv("AGENT_KEY", "")
    print(f"{OK if enabled else BAD} AGENTS_ENABLED = {os.getenv('AGENTS_ENABLED', '(not set)')}")
    print(f"{OK if url else BAD} N8N_WEBHOOK_URL = {url or '(not set)'}")
    print(f"{OK if len(key) >= 16 else BAD} AGENT_KEY = {'set, ' + str(len(key)) + ' characters' if key else '(not set)'}")
    if not (enabled and url and key):
        fail("The agent settings are incomplete, so the backend never sends sessions to n8n.",
             "Add to backend/.env:  AGENTS_ENABLED=true",
             "                      N8N_WEBHOOK_URL=http://localhost:5678/webhook/session-completed",
             "                      AGENT_KEY=<the same value as the X-Agent-Key in the n8n workflow>",
             "Then restart the backend (it reads AGENT_KEY only when it starts).")
    if "/webhook-test/" in url:
        print(f"{INFO} N8N_WEBHOOK_URL is a TEST url: it only works while you press "
              "'Listen for test event' in n8n. For normal use, activate the workflow and use /webhook/.")

    print("\n2. Services")
    parts = urlsplit(url)
    n8n_base = f"{parts.scheme}://{parts.netloc}"
    try:
        h = requests.get(n8n_base + "/healthz", timeout=5)
        print(f"{OK} n8n answers at {n8n_base} ({h.status_code})")
    except requests.RequestException:
        fail(f"n8n is not reachable at {n8n_base}.",
             "Start it:  cd agents  then  docker compose up -d   (or however you run n8n)",
             f"Then open {n8n_base} in the browser to check.")
    try:
        requests.get("http://localhost:8000/docs", timeout=5)
        print(f"{OK} backend answers at http://localhost:8000")
    except requests.RequestException:
        fail("The backend is not running, so n8n cannot send the answer back.",
             "Start it:  cd backend  then  python -m uvicorn main:app --reload --port 8000")

    print("\n3. Send one session to n8n")
    from database import SessionLocal
    from models import Session as SessionModel
    import agents_integration as ai
    db = SessionLocal()
    q = db.query(SessionModel)
    s = q.get(args.session) if args.session else q.order_by(SessionModel.id.desc()).first()
    if s is None:
        fail("No saved session found in the database." if not args.session
             else f"Session {args.session} was not found.",
             "Do one exercise as a patient and save it, then run this again.")
    print(f"{OK} using session {s.id} (patient {s.patient_id}, {s.exercise}, {s.total_reps} reps, {s.date})")
    req_id = ai.event_request_id(s)
    old = db.query(ai.AgentInsight).filter(ai.AgentInsight.request_id == req_id).first()
    if old is not None and old.reviewed_at is not None:
        fail(f"Session {s.id} already has insights that a physiotherapist reviewed; they are never replaced.",
             "Pick another session:  python scripts/check_agents.py --session <id>")
    if old is not None:
        # remove the old, unreviewed answer so the new one is easy to recognise
        db.delete(old)
        db.commit()
    event = ai._build_event(db, s)
    db.close()
    try:
        r = requests.post(url, json=event, headers={"Content-Type": "application/json", "X-Agent-Key": key},
                          timeout=(5, 60))
    except requests.RequestException as e:
        fail(f"Could not send to the webhook: {e}")
    if r.status_code == 404:
        fail("n8n says this webhook does not exist (404).",
             "In n8n, open 'PhysioTrack Integration — session-completed (real agents)' and switch it to Active.",
             "Check the Webhook node's path is 'session-completed' and N8N_WEBHOOK_URL ends with /webhook/session-completed.")
    if r.status_code >= 400:
        fail(f"n8n refused the session ({r.status_code}): {r.text[:300]}")
    print(f"{OK} n8n accepted the session ({r.status_code}): {r.text[:120]}")

    print(f"\n4. Waiting for the agents' answer (up to {args.wait} s; the AI models can be slow)")
    start = time.time()
    row = None
    while time.time() - start < args.wait:
        time.sleep(3)
        db = SessionLocal()
        row = db.query(ai.AgentInsight).filter(ai.AgentInsight.request_id == req_id).first()
        db.close()
        if row is not None:
            break
        print(f"{INFO} {int(time.time() - start)} s ...", end="\r", flush=True)
    else:
        print()
        fail("No answer came back from the agents.",
             "In n8n open Executions (left menu): the newest run shows which node failed.",
             "Red 'POST insights to API' with 401: the X-Agent-Key in that node is not your AGENT_KEY.",
             "Red 'POST insights to API' with ECONNREFUSED: n8n cannot reach the backend. From Docker use "
             "http://host.docker.internal:8000; start uvicorn with --host 0.0.0.0 if needed.",
             "Red Gemini/agent node: the AI model credential is missing, wrong or out of quota.",
             "No new execution at all: the workflow is not active, or the URL points elsewhere.")
    print(f"{OK} answer received after {int(time.time() - start)} s")

    print("\n5. What the agents said")
    data = json.loads(row.payload)
    assessment = data.get("assessment") or {}
    review = data.get("review") or {}
    coaching = data.get("coaching") or {}
    meta = data.get("meta") or {}
    print(f"       quality band  : {assessment.get('quality_band')}")
    print(f"       for the physio: {(assessment.get('summary_for_physio') or '')[:200]}")
    print(f"       review flags  : {[f.get('code', f) if isinstance(f, dict) else f for f in review.get('flags') or []]}")
    print(f"       needs physio  : {row.needs_attention}")
    print(f"       coaching      : {coaching.get('patient_message')!r} (status {row.coaching_status})")
    print(f"       model / status: {meta.get('model')} / {meta.get('llm_status')}")
    if row.coaching_status == "fallback" or meta.get("llm_status") not in (None, "ok"):
        print(f"{INFO} The pipeline works, but the AI model did not answer properly, so a safe fallback "
              "was used. Check the model credential/quota in n8n.")
    print("\nThe agents work end to end. As the clinician, open this session's page to see and approve "
          "the coaching; the patient sees it only after approval.")


if __name__ == "__main__":
    main()
