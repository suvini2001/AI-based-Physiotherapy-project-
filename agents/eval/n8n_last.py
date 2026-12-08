import sqlite3, os, re, json
db = os.popen("find $N8N_USER_FOLDER -name database.sqlite").read().split()[0]
con = sqlite3.connect(f'file:{db}?mode=ro', uri=True)
rows = con.execute("""select e.id, w.name, e.status, e.startedAt, d.data from execution_entity e
  join execution_data d on d.executionId = e.id
  left join workflow_entity w on w.id = e.workflowId
  order by e.id desc limit 8""").fetchall()
pat = re.compile(r'(?i)error|fail|denied|limit|429|refused|connect|ollama|model|parse|tool|invalid|not found|undefined|exceed|iteration|timeout|ECONN')
for _id, name, status, started, data in rows:
    print(f'===== #{_id} {started} [{name}] {status}')
    if status in ('success',):
        continue
    try:
        arr = json.loads(data)
    except Exception:
        continue
    seen = []
    for s in arr:
        if isinstance(s, str) and 10 < len(s) < 400 and pat.search(s) and not s.startswith('=') and s not in seen:
            seen.append(s)
    for s in seen[:6]:
        print('   -', s.replace('\n', ' ')[:300])
