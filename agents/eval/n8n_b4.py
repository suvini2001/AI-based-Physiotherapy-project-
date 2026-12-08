import sqlite3, os, re, json
from collections import Counter
db = os.popen("find $N8N_USER_FOLDER -name database.sqlite").read().split()[0]
con = sqlite3.connect(f'file:{db}?mode=ro', uri=True)
rows = con.execute("""select e.id, d.data from execution_entity e
  join execution_data d on d.executionId = e.id
  join workflow_entity w on w.id = e.workflowId
  where e.status in ('error','crashed') and w.name like 'B4%' order by e.id desc limit 150""").fetchall()
pat = re.compile(r'(?i)error|fail|parse|tool|limit|429|output|json|invalid|could not|unable|max|iteration|rate|provider|schema|required|endpoint|support')
skip = {'NodeOperationError', 'NodeApiError', 'error', 'Error'}
count = Counter()
for i, (_id, data) in enumerate(rows):
    arr = json.loads(data)
    msgs = [s for s in arr if isinstance(s, str) and 12 < len(s) < 700 and pat.search(s) and s not in skip]
    if i < 2:
        print(f'===== B4 execution {_id}')
        for m in dict.fromkeys(msgs):
            print('  -', m[:400].replace('\n', ' '))
    for m in dict.fromkeys(msgs):
        count[m[:200].replace('\n', ' ')] += 1
print('\n===== most common messages across', len(rows), 'B4 failures')
for m, n in count.most_common(10):
    print(f'{n:4d} x  {m}')
