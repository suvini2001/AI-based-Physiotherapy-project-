import sqlite3, os, re, json, glob
from collections import Counter
dbs = [os.popen("find $N8N_USER_FOLDER -name database.sqlite").read().split()[0]]
print('database:', dbs)
con = sqlite3.connect(f'file:{dbs[0]}?mode=ro', uri=True)
rows = con.execute("""select e.id, w.name, d.data from execution_entity e
  join execution_data d on d.executionId = e.id
  left join workflow_entity w on w.id = e.workflowId
  where e.status in ('error','crashed') order by e.id desc limit 300""").fetchall()
print('failed executions found:', len(rows))
pat = re.compile(r'(?i)error|denied|limit|429|quota|invalid|cannot|failed|not found|undefined|exceed|tool|parse')
count = Counter()
for _id, name, data in rows:
    try:
        arr = json.loads(data)
    except Exception:
        continue
    msgs = [s for s in arr if isinstance(s, str) and 15 < len(s) < 300 and pat.search(s)]
    count[(name, msgs[0][:160] if msgs else '?')] += 1
for (name, msg), n in count.most_common(12):
    print(f'{n:4d} x  [{name}]  {msg}')
