"""local command state machine; caller holds a write transaction when passing db"""
import hashlib
import json
from datetime import datetime, timedelta, timezone
from uuid import uuid4
from backend.database import connect
from backend.command_models import AeratorParams

ACTIVE = ('queued', 'delivered', 'unconfirmed')


def stamp(now):
    return now.isoformat(timespec='milliseconds').replace('+00:00','Z')


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


def transition(db, row, state, now, reason=None, superseded_by=None):
    #timestamps and history are committed together with the state
    db.execute('''UPDATE commands SET state=?, reason=?, superseded_by=?,
                   delivered_at=CASE WHEN ?='delivered' THEN ? ELSE delivered_at END
                   WHERE id=?''',
               (state,reason,superseded_by,state,stamp(now),row['id']))
    db.execute('''INSERT INTO command_history (command_id,recorded_at,from_state,to_state,reason)
                   VALUES (?,?,?,?,?)''',
               (row['id'],stamp(now),row['state'],state,reason))


def refresh_commands(db, device_id, now):
    """apply time-based transitions when commands are accessed"""
    rows = db.execute("""SELECT * FROM commands WHERE device_id=?
                      AND state IN ('queued','delivered','unconfirmed')""",(device_id,)).fetchall()
    for row in rows:
        if row['expires_at'] <= stamp(now):
            transition(db,row,'expired',now,'start_deadline')
        elif row['state']=='delivered' and row['delivered_at'] <= stamp(now-timedelta(seconds=90)):
            transition(db,row,'unconfirmed',now,'no_result')


def queue_aerator(device_id, params, *, actor='local-demo-cli', now=None):
    """trusted local caller only; no web-user authorization is provided yet"""
    params = AeratorParams.model_validate(params).model_dump()
    cmd_id = str(uuid4())
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        now = now or datetime.now(timezone.utc)
        device = db.execute('SELECT * FROM devices WHERE id=? AND status=?',
                            (device_id,'active')).fetchone()
        if device is None:
            raise ValueError('Active device not found')
        latest = db.execute('''SELECT settings_json FROM device_settings
                              WHERE device_id=? ORDER BY version DESC LIMIT 1''',(device_id,)).fetchone()
        if latest is None or params['output'] not in {x['id'] for x in json.loads(latest['settings_json'])['outputs']}:
            raise ValueError('Output not configured in device settings')
        refresh_commands(db,device_id,now)
        db.execute('''INSERT INTO commands
                    (id,device_id,pond_id,type,output_id,params_json,state,created_by,created_at,expires_at)
                    VALUES (?,?,?,?,?,?,?,?,?,?)''',
                   (cmd_id,device_id,device['pond_id'],'aerator_set',params['output'],
                    canonical(params),'queued',actor,stamp(now),stamp(now+timedelta(minutes=10))))
        db.execute('''INSERT INTO command_history (command_id,recorded_at,from_state,to_state,reason)
                      VALUES (?,?,NULL,'queued',NULL)''',(cmd_id,stamp(now)))
        old = db.execute('''SELECT * FROM commands WHERE device_id=? AND output_id=?
                           AND state='queued' AND id<>?''',(device_id,params['output'],cmd_id)).fetchall()
        for row in old:
            transition(db,row,'cancelled',now,'superseded',cmd_id)
    return cmd_id


def cancel_queued(device_id, cmd_id, now=None):
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        now = now or datetime.now(timezone.utc)
        refresh_commands(db,device_id,now)
        row = db.execute('SELECT * FROM commands WHERE id=? AND device_id=?',(cmd_id,device_id)).fetchone()
        if row is None or row['state']!='queued':
            return False
        transition(db,row,'cancelled',now,'operator_cancelled')
        return True


def deliver_commands(db, device_id, now=None):
    now = now or datetime.now(timezone.utc)
    refresh_commands(db,device_id,now)
    rows = db.execute('''SELECT * FROM commands WHERE device_id=?
                      AND state IN ('queued','delivered','unconfirmed')
                      ORDER BY created_at,rowid''',(device_id,)).fetchall()
    commands = []
    for row in rows:
        if row['state']=='queued':
            transition(db,row,'delivered',now)
        commands.append({'id':row['id'],'type':row['type'],'params':json.loads(row['params_json']),
                         'created_at':row['created_at'],'expires_at':row['expires_at']})
    return commands


def record_result(db, command_id, device_id, result, now=None):
    """store unique reports; return HTTP code after caller commits"""
    now = now or datetime.now(timezone.utc)
    refresh_commands(db,device_id,now)
    row = db.execute('SELECT * FROM commands WHERE id=? AND device_id=?',(command_id,device_id)).fetchone()
    if row is None:
        return 404
    if row['state']=='queued':
        return 400  #not delivered yet
    report = canonical(result)
    fingerprint = hashlib.sha256(report.encode('utf-8')).hexdigest()
    prior = db.execute('SELECT disposition FROM command_results WHERE command_id=? AND report_fingerprint=?',
                       (command_id,fingerprint)).fetchone()
    if prior:
        return 409 if prior['disposition']=='conflict' else 200

    first = db.execute('''SELECT 1 FROM command_results WHERE command_id=?
                         AND disposition IN ('applied','late')''',(command_id,)).fetchone()
    if first:
        disposition = 'conflict'
    elif row['state'] in ('expired','cancelled'):
        disposition = 'late'
    elif row['state'] in ('delivered','unconfirmed'):
        disposition = 'applied'
        transition(db,row,result['status'],now,result['code'])
        db.execute('UPDATE commands SET completed_at=? WHERE id=?',(result['completed_at'],command_id))
    else:
        return 409
    db.execute('''INSERT INTO command_results (command_id,received_at,report_json,report_fingerprint,disposition)
                   VALUES (?,?,?,?,?)''',(command_id,stamp(now),report,fingerprint,disposition))
    return 409 if disposition=='conflict' else 200


def inspect_commands(device_id, now=None):
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        refresh_commands(db,device_id,now or datetime.now(timezone.utc))
        rows = db.execute('SELECT * FROM commands WHERE device_id=? ORDER BY created_at,rowid',(device_id,)).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item['params'] = json.loads(item.pop('params_json'))
            item['history'] = [dict(h) for h in db.execute('''SELECT recorded_at,from_state,to_state,reason
                        FROM command_history WHERE command_id=? ORDER BY id''',(row['id'],))]
            item['reports'] = []
            for r in db.execute('''SELECT received_at,disposition,report_json FROM command_results
                                   WHERE command_id=? ORDER BY id''',(row['id'],)):
                entry = dict(r)
                entry['report'] = json.loads(entry.pop('report_json'))
                item['reports'].append(entry)
            result.append(item)
    return result
