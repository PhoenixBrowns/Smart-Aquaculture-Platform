"""durable local CLI queue consumer, separate from the API"""
import argparse
import json
import time
from backend.database import connect,migrate,utc_now
from backend.alert_rules import evaluate_reading


def process_pending(max_items=100,now=None):
    if not 1<=max_items<=1000:
        raise ValueError('max_items must be 1-1000')
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        now=now or utc_now()
        #unanchored rows wait until a reliable same-boot timestamp is reconstructed
        rows=db.execute('''SELECT r.* FROM pending_rule_work w JOIN readings r ON r.id=w.reading_id
                           WHERE r.ts IS NOT NULL AND r.ts<=?
                           ORDER BY r.ts,r.id LIMIT ?''',(now,max_items)).fetchall()
        for reading in rows:
            if not db.execute('SELECT 1 FROM rule_evaluations WHERE reading_id=?',(reading['id'],)).fetchone():
                result=evaluate_reading(db,reading,now)
                db.execute('INSERT INTO rule_evaluations VALUES (?,?,?)',(reading['id'],now,json.dumps(result)))
            db.execute('DELETE FROM pending_rule_work WHERE reading_id=?',(reading['id'],))
    return len(rows)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--watch',action='store_true',help='keep checking the queue once per second')
    args=parser.parse_args()
    migrate()
    try:
        while True:
            n=process_pending()
            if n:
                print(f'Processed {n} reading(s).',flush=True)
            if not args.watch and n<100:
                print('Finished available timestamped readings.',flush=True)
                break
            if args.watch and n<100:
                time.sleep(1)
    except KeyboardInterrupt:
        print('Worker stopped.')


if __name__=='__main__':
    main()
