"""diag_now.py - why are runs failing? Prints facts only, changes nothing.

    cd .../agents/eval && source .venv/bin/activate && source ada/env.sh
    python diag_now.py
"""
import glob
import json
import os
import sqlite3
import subprocess


def sh(cmd):
    return subprocess.run(cmd, shell=True, text=True, capture_output=True).stdout.strip()


print("== 1. Failed runs: what the test script got back")
for f in sorted(glob.glob("results/runs/multi_agent/*__r*.json")):
    d = json.load(open(f))
    if d.get("status") != "ok":
        print(f"   {os.path.basename(f):34s} {d.get('status'):8s} {str(d.get('error', ''))[:160]}")

print("\n== 2. Is n8n answering? (5 s limit)")
code = sh("curl -s -m 5 -o /dev/null -w '%{http_code}' http://127.0.0.1:${N8N_PORT:-15678}/healthz")
print(f"   healthz HTTP code: {code or 'no answer'}   (200 = fine, 000/no answer = stuck or stopped)")
print("   processes:\n      " + (sh("pgrep -u $USER -af 'n8n|ollama serve'") or "none").replace("\n", "\n      "))

print("\n== 3. Which B4 is live? (draft = imported, published = what actually runs)")
db = sh("find $N8N_USER_FOLDER -name database.sqlite").split("\n")[0]
if not db:
    raise SystemExit("   n8n database not found - did you run: source ada/env.sh ?")
c = sqlite3.connect(db)
cols = [r[1] for r in c.execute("pragma table_info(workflow_entity)")]
for wf in ("B4%", "PhysioTrack%"):
    row = c.execute("select * from workflow_entity where name like ?", (wf,)).fetchone()
    if not row:
        print(f"   {wf}: not found"); continue
    d = dict(zip(cols, row))
    names = lambda nodes: [n["name"] for n in json.loads(nodes) if "tool" in n["type"].lower() or "agent" in n["type"]]
    print(f"   {d['name']}")
    print(f"      draft     : {names(d['nodes'])}")
    vid = d.get("activeVersionId")
    if vid:
        h = c.execute("select nodes from workflow_history where versionId = ?", (vid,)).fetchone()
        print(f"      published : {names(h[0]) if h else '?'}   (same version as draft: {vid == d.get('versionId')})")
    else:
        print(f"      published : NOT PUBLISHED (active={d.get('active')})")

print("\n== 4. Executions still 'running'")
for row in c.execute("""select e.id, w.name, e.startedAt from execution_entity e join workflow_entity w
                        on w.id = e.workflowId where e.status in ('running','new','waiting')
                        order by e.id desc limit 5"""):
    print(f"   #{row[0]} {row[1]} started {row[2]}")

print("\n== 5. Last B4 run: what the Coaching Agent returned")
row = c.execute("""select e.id, d.data from execution_entity e join workflow_entity w on w.id = e.workflowId
                   join execution_data d on d.executionId = e.id where w.name like 'B4%'
                   order by e.id desc limit 1""").fetchone()
if row:
    data = row[1]
    print(f"   execution #{row[0]}")
    for key in ('"error"', "Received tool input", "message", '"output"'):
        i = data.find(key)
        if i >= 0:
            print(f"   {key}: {data[max(0, i - 40):i + 300]!r}")

print("\n== 6. GPU")
print("   " + sh("nvidia-smi --query-gpu=index,memory.used,memory.total,utilization.gpu --format=csv,noheader")
      .replace("\n", "\n   "))

print("\n== 7. Last lines of the n8n window")
print(sh("tmux capture-pane -pt n8nrun -S -40 2>/dev/null | tail -25") or "   (no tmux session n8nrun)")
