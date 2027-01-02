"""Trusted LOCAL operator CLI. Never expose these functions as unauthenticated HTTP endpoints."""
import argparse
import json
from backend.database import connect, migrate, utc_now
from backend.notifications import alert_row, cancel_queued


def actor_label(actor):
    actor=actor.strip()
    if not actor or len(actor)>100:
        raise ValueError('Actor must contain 1–100 characters.')
    return actor


def acknowledge(alert_id, actor, now=None):
    actor=actor_label(actor)
    now=now or utc_now()
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        alert=alert_row(db,alert_id)
        if alert is None:
            raise ValueError('Alert not found.')
        if alert['state']=='acknowledged':
            return False
        if alert['state']!='open':
            raise ValueError('Only Open alerts can be acknowledged.')
        db.execute("UPDATE alerts SET state='acknowledged',acknowledged_by=?,acknowledged_at=? WHERE id=?",
                   (actor,now,alert_id))
        db.execute("""INSERT INTO alert_history (alert_id,at,recorded_at,from_state,to_state,severity,actor,detail,evidence_json)
                      VALUES (?,?,?,'open','acknowledged',?,?,'acknowledged','[]')""",
                   (alert_id,now,now,alert['severity'],actor))
        cancel_queued(db,alert_id,now,'operator acknowledged')
    return True


def add_note(alert_id, actor, text, now=None):
    actor=actor_label(actor)
    text=text.strip()
    if not 1<=len(text)<=1000:
        raise ValueError('Note must contain 1–1000 characters.')
    with connect() as db:
        if not alert_row(db,alert_id):
            raise ValueError('Alert not found.')
        db.execute('INSERT INTO alert_notes (alert_id,actor,created_at,text) VALUES (?,?,?,?)',
                   (alert_id,actor,now or utc_now(),text))


def set_repeat(pond_id, minutes):
    if isinstance(minutes,bool) or not isinstance(minutes,int) or not 5<=minutes<=240:
        raise ValueError('Repeat interval must be 5–240 minutes.')
    with connect() as db:
        if not db.execute('SELECT 1 FROM ponds WHERE id=?',(pond_id,)).fetchone():
            raise ValueError('Pond not found.')
        db.execute('''INSERT INTO notification_settings VALUES (?,?) ON CONFLICT(pond_id)
                      DO UPDATE SET repeat_minutes=excluded.repeat_minutes''',(pond_id,minutes))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest='cmd',required=True)
    sub.add_parser('list')
    ack=sub.add_parser('ack'); ack.add_argument('alert_id'); ack.add_argument('--actor',required=True)
    note=sub.add_parser('note'); note.add_argument('alert_id'); note.add_argument('--actor',required=True); note.add_argument('text')
    repeat=sub.add_parser('repeat'); repeat.add_argument('pond_id'); repeat.add_argument('minutes',type=int)
    a=p.parse_args()
    migrate()
    try:
        if a.cmd=='list':
            with connect() as db:
                for r in db.execute('SELECT id,pond_id,parameter,severity,state,detected_late,notify_count,reopen_count FROM alerts ORDER BY raised_at,id'):
                    print(json.dumps(dict(r)))
        elif a.cmd=='ack':
            print('Acknowledged.' if acknowledge(a.alert_id,a.actor) else 'Already acknowledged; unchanged.')
        elif a.cmd=='note':
            add_note(a.alert_id,a.actor,a.text); print('Note saved.')
        else:
            set_repeat(a.pond_id,a.minutes); print('Repeat interval saved.')
    except ValueError as exc:
        p.exit(2,f'{exc}\n')


if __name__=='__main__':
    main()
