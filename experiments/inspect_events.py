import json
from backend.database import connect
from backend.setup_demo import DEVICE


if __name__=='__main__':
    with connect() as db:
        rows=db.execute('SELECT * FROM device_events WHERE device_id=? ORDER BY id',(DEVICE,)).fetchall()
        print('Total stored events:',len(rows))
        for row in rows:
            record=dict(row)
            record['data']=json.loads(record.pop('data_json'))
            print(json.dumps(record,indent=2))
        pending=db.execute('''SELECT COUNT(*) FROM pending_event_work p
                    JOIN device_events e ON e.id=p.event_row_id WHERE e.device_id=?''',(DEVICE,)).fetchone()[0]
        print('Pending event work:',pending)
