import json
from backend.database import connect
from backend.setup_demo import POND


if __name__=='__main__':
    with connect() as db:
        print('Unreviewed example limits; software testing only.')
        print('Pending readings:',db.execute('SELECT COUNT(*) FROM pending_rule_work').fetchone()[0])
        rows=db.execute('SELECT * FROM alerts WHERE pond_id=? ORDER BY raised_at,id',(POND,)).fetchall()
        print('Alert records:',len(rows))
        for row in rows:
            item=dict(row)
            item['trigger_readings']=json.loads(item.pop('trigger_readings_json'))
            item['history']=[]
            for history in db.execute('SELECT * FROM alert_history WHERE alert_id=? ORDER BY id',(item['id'],)):
                h=dict(history); h['evidence']=json.loads(h.pop('evidence_json')); item['history'].append(h)
            print(json.dumps(item,indent=2))
