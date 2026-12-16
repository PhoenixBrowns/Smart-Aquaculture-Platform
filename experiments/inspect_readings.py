import json
from backend.database import connect

with connect() as db:
    print('Total readings:', db.execute('SELECT COUNT(*) FROM readings').fetchone()[0])
    rows = db.execute('SELECT id,device_id,boot_id,seq,ts,values_json FROM readings ORDER BY id DESC LIMIT 5').fetchall()
    for row in rows:
        record = dict(row)
        record['values'] = json.loads(record.pop('values_json'))
        print(record)
