"""check_runs.py - is the multi_agent run producing real, checked messages?

Run in a second ADA tab at any time, while the run is going or after it has finished:
    cd .../agents/eval && source .venv/bin/activate && source ada/env.sh
    python check_runs.py
"""
import collections
import glob
import json
import os
import sqlite3
from datetime import datetime, timezone

files = sorted(glob.glob("results/runs/multi_agent/*__r*.json"), key=os.path.getmtime)
if not files:
    raise SystemExit("No multi_agent runs yet.")

status, llm, b7err = collections.Counter(), collections.Counter(), collections.Counter()
used_lookup = used_safety = withheld = 0
rows = []
for f in files:
    d = json.load(open(f))
    status[d.get("status")] += 1
    p = d.get("payload") or {}
    m, c = p.get("meta") or {}, p.get("coaching") or {}
    llm[m.get("llm_status")] += 1
    for e in m.get("validation_errors") or []:
        b7err[str(e)[:70]] += 1
    tools = [t.get("to") for t in p.get("agent_trace") or [] if t.get("from") == "coaching"]
    used_lookup += any("lookup" in str(t) for t in tools)
    used_safety += any("safety" in str(t).lower() for t in tools)
    withheld += "withheld by the safety check" in json.dumps(p)
    rows.append((os.path.basename(f), m.get("llm_status"), len(tools), str(c.get("patient_message") or "")[:90]))

n = len(files)
pct = lambda k: f"{k}/{n} ({100 * k / n:.0f}%)"
print(f"Runs finished: {n}   status: {dict(status)}")
print(f"Message kept (llm_status ok): {pct(llm.get('ok', 0))}   withheld by B7: {pct(withheld)}")
print(f"Coaching called lookup_cues: {pct(used_lookup)}   called safety_check: {pct(used_safety)}")
if b7err:
    print("Why B7 withheld (top reasons):")
    for e, k in b7err.most_common(5):
        print(f"   {k:4d}  {e}")
print("\nLast 5 runs:")
for name, s, k, msg in rows[-5:]:
    print(f"   {name:34s} {str(s):9s} tools={k}  {msg}")

# n8n side: executions since the first run file of this run
try:
    db = os.popen("find $N8N_USER_FOLDER -name database.sqlite").read().split()[0]
    since = datetime.fromtimestamp(os.path.getmtime(files[0]) - 60, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    q = """select w.name, e.status, count(*) from execution_entity e join workflow_entity w on w.id = e.workflowId
           where e.startedAt >= ? group by w.name, e.status order by w.name"""
    print(f"\nn8n executions since {since} UTC:")
    for name, st, k in sqlite3.connect(db).execute(q, (since,)):
        print(f"   {k:5d}  {st:8s}  {name}")
except Exception as e:  # noqa: BLE001
    print(f"\n(n8n database not read: {e})")

print("\nHealthy: withheld low (under ~20%), safety_check called in most runs, no n8n 'error' or long 'running'.")
