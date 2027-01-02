"""Durable notification planning and a LOCAL simulator (no network or real recipients)."""
import json
from datetime import timedelta
from backend.database import connect, utc_now
from backend.time_anchors import parse_utc, format_utc

# Initial attempt plus three retries; delay measured from the last failed attempt.
RETRY_DELAYS = (30, 120, 600)
SEVERITY = {'info':0,'warning':1,'critical':2}


def repeat_minutes(db, pond_id):
    row=db.execute('SELECT repeat_minutes FROM notification_settings WHERE pond_id=?',(pond_id,)).fetchone()
    return row[0] if row else 30


def alert_row(db, alert_id):
    return db.execute('SELECT * FROM alerts WHERE id=?',(alert_id,)).fetchone()


def cancel_queued(db, alert_id, now, reason, recovery=False):
    op='=' if recovery else '!='
    db.execute(f"""UPDATE notification_outbox SET status='cancelled',completed_at=?,cancel_reason=?
                   WHERE alert_id=? AND status='queued' AND kind {op} 'recovery'""",
               (now,reason,alert_id))


def past_notice(db, alert):
    # Shared suppression key as specified: pond + alert type + parameter.
    # Cancelled rows that actually failed still count as attempted; rows never attempted do not.
    return db.execute("""SELECT MAX(MAX(n.created_at,COALESCE((SELECT MAX(attempted_at) FROM notification_attempts WHERE notice_id=n.id),n.created_at)))
                         FROM notification_outbox n JOIN alerts a ON a.id=n.alert_id
                         WHERE a.pond_id=? AND a.type=? AND a.parameter=? AND a.detected_late=0
                           AND n.kind!='recovery' AND (n.status!='cancelled' OR n.attempt_count>0)""",
                      (alert['pond_id'],alert['type'],alert['parameter'])).fetchone()[0]


def plan_count(db, alert_id):
    return db.execute("""SELECT COUNT(*) FROM notification_outbox WHERE alert_id=?
                         AND kind!='recovery' AND (status!='cancelled' OR attempt_count>0)""",(alert_id,)).fetchone()[0]


def enqueue(db, alert, kind, now, force=False):
    """Call inside the same transaction as the alert state change."""
    if alert['detected_late']:
        return False
    if kind=='recovery':
        if not db.execute("""SELECT 1 FROM notification_outbox WHERE alert_id=?
                              AND cycle=? AND kind!='recovery' AND status='simulated_sent' LIMIT 1""",
                          (alert['id'],alert['reopen_count'])).fetchone():
            return False
    elif not force:
        last=past_notice(db,alert)
        if kind in ('reminder','reopened') and last and parse_utc(now)-parse_utc(last)<timedelta(minutes=repeat_minutes(db,alert['pond_id'])):
            return False
        if kind in ('reminder','reopened') and plan_count(db,alert['id'])>=4:
            return False
        if kind=='reminder' and db.execute("""SELECT 1 FROM notification_outbox WHERE alert_id=?
                         AND kind!='recovery' AND status='queued' LIMIT 1""",(alert['id'],)).fetchone():
            return False
    pond=db.execute('SELECT name FROM ponds WHERE id=?',(alert['pond_id'],)).fetchone()[0]
    limits=db.execute('SELECT low_crit,low_warn,high_warn,high_crit,hysteresis,review_status FROM pond_limits WHERE pond_id=? AND parameter=?',
                      (alert['pond_id'],alert['parameter'])).fetchone()
    evidence=json.loads(alert['trigger_readings_json'])
    payload={'simulation_only':True,'kind':kind,'alert_id':alert['id'],'pond_id':alert['pond_id'],
             'pond_name':pond,'parameter':alert['parameter'],'severity':alert['severity'],
             'evidence':evidence,'limits':dict(limits) if limits else None,
             'event_at':alert['cleared_at'] if kind=='recovery' else None}
    db.execute("""INSERT INTO notification_outbox (alert_id,cycle,kind,severity,created_at,due_at,payload_json)
                  VALUES (?,?,?,?,?,?,?)""",
               (alert['id'],alert['reopen_count'],kind,alert['severity'],now,now,json.dumps(payload)))
    return True


def schedule_reminders(now=None):
    now=now or utc_now()
    count=0
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        for alert in db.execute("SELECT * FROM alerts WHERE state='open' AND detected_late=0 ORDER BY raised_at,id").fetchall():
            # A migrated Day 13 alert or a suppressed reopening does not receive
            # an immediate reminder solely because its outbox is empty.
            last=db.execute("SELECT MAX(recorded_at) FROM alert_history WHERE alert_id=? AND detail IN ('raised','reopened','escalated')",
                            (alert['id'],)).fetchone()[0] or alert['raised_at']
            if not past_notice(db,alert) and parse_utc(now)-parse_utc(last)<timedelta(minutes=repeat_minutes(db,alert['pond_id'])):
                continue
            count+=enqueue(db,alert,'reminder',now)
    return count


def simulate_due(now=None, fail=False, max_items=100):
    """Record simulated attempts with no actual external delivery."""
    now=now or utc_now()
    outcomes=[]
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        rows=db.execute("SELECT * FROM notification_outbox WHERE status='queued' AND due_at<=? ORDER BY due_at,id LIMIT ?",
                        (now,max_items)).fetchall()
        for row in rows:
            alert=alert_row(db,row['alert_id'])
            stale=(row['cycle']!=alert['reopen_count']) or (row['kind']=='recovery' and alert['state']!='cleared') or (
                row['kind']!='recovery' and (alert['state']!='open' or alert['severity']!=row['severity']))
            if stale:
                db.execute("UPDATE notification_outbox SET status='cancelled',completed_at=?,cancel_reason='state changed' WHERE id=?",
                           (now,row['id']))
                continue
            n=row['attempt_count']+1
            outcome='simulated_failure' if fail else 'simulated_success'
            db.execute("""INSERT INTO notification_attempts (notice_id,attempted_at,channel,outcome,response)
                           VALUES (?,?,'local_simulator',?,?)""",
                       (row['id'],now,outcome,'Artificial failure' if fail else 'Local simulation only; no message sent'))
            if fail:
                if n<=len(RETRY_DELAYS):
                    due=format_utc(parse_utc(now)+timedelta(seconds=RETRY_DELAYS[n-1]))
                    db.execute('UPDATE notification_outbox SET due_at=?,attempt_count=? WHERE id=?',(due,n,row['id']))
                else:
                    db.execute("UPDATE notification_outbox SET status='failed',completed_at=?,attempt_count=? WHERE id=?",(now,n,row['id']))
            else:
                db.execute("UPDATE notification_outbox SET status='simulated_sent',completed_at=?,attempt_count=? WHERE id=?",(now,n,row['id']))
                if row['kind']!='recovery':
                    db.execute("UPDATE alerts SET notify_count=notify_count+1,last_notified_at=? WHERE id=?",
                               (now,row['alert_id']))
            outcomes.append({'id':row['id'],'kind':row['kind'],'severity':row['severity'],'attempt':n,'outcome':outcome})
    return outcomes
