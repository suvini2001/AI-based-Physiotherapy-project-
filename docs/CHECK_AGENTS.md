# Checking that the n8n AI agents work

The agents run in n8n. After a patient saves a prescribed session, the backend
sends it to n8n (`backend/agents_integration.py`). The workflow *PhysioTrack
Integration — session-completed (real agents)* runs the Assessment, Progress,
Coaching and Safety agents (Google Gemini models), then posts the result back to
`POST /api/sessions/{id}/insights` with the `X-Agent-Key` header. The clinician
sees it on the session page and must approve the coaching before the patient
sees it.

## One-time setup

1. **Start n8n**: `cd agents`, then `docker compose up -d` (needs `agents/.env`
   with `N8N_DB_PASSWORD` and `N8N_ENCRYPTION_KEY`). Open http://localhost:5678.
2. **Import** `agents/workflows/PhysioTrack Integration — session-completed (real agents).json`.
3. **Gemini credential**: on each of the 4 *Gemini* nodes, choose or create a
   *Google Gemini (PaLM) API* credential with your API key (from Google AI Studio).
4. **Agent key**: in the node *POST insights to API*, replace
   `PASTE_YOUR_AGENT_KEY_HERE` with a long random value, e.g. from
   `python -c "import secrets; print(secrets.token_hex(32))"`.
5. **Activate** the workflow (toggle top right). Only an active workflow answers
   at `/webhook/session-completed`.
6. **backend/.env**:
   ```
   AGENTS_ENABLED=true
   N8N_WEBHOOK_URL=http://localhost:5678/webhook/session-completed
   AGENT_KEY=<the same value as in step 4>
   ```
   Restart the backend after changing it.

If n8n runs in Docker, it reaches the backend at `http://host.docker.internal:8000`
(the URL already in the workflow). If that fails on Linux, start uvicorn with
`--host 0.0.0.0`.

## The check

With the backend and n8n running, from the repo root (venv active):

```
python scripts/check_agents.py
```

It sends the newest saved session to n8n, waits for the agents' answer and
prints it. Each failure says what to fix. Use `--session <id>` for a particular
session and `--wait 300` if the models are slow.

Then check the screens: as the clinician, open that session; the AI insights
appear with the coaching draft. Approve it, and the patient sees the message on
their home page.

## When it fails

Open n8n → **Executions**. The newest run shows the node that failed:

| Red node | Cause |
|---|---|
| *POST insights to API*, 401 | The key in that node is not `AGENT_KEY` in `backend/.env` |
| *POST insights to API*, ECONNREFUSED | n8n cannot reach the backend (see above) |
| A *Gemini* node | API key missing or wrong, or quota used up |
| No new run at all | Workflow not active, or `N8N_WEBHOOK_URL` is wrong |
