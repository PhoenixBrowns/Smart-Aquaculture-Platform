"""pure rule helpers plus transactional reading evaluation"""
import json
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4
from backend.time_anchors import parse_utc
from backend.notifications import alert_row, cancel_queued, enqueue, SEVERITY

FAULT={'fault_range','fault_disconnected','fault_no_response','fault_stuck'}
VALID={'ok','suspect_stuck','compensation_unavailable'}
KEYS=('warning','critical','warning_recovery','critical_recovery','fault','healthy')


def classify(value,limits):
    if value is None:
        return 'no_data'
    if limits is None:
        return 'unconfigured'
    for level in ('crit','warn'):
        low,high=limits['low_'+level],limits['high_'+level]
        if (low is not None and value<=low) or (high is not None and value>=high):
            return 'critical' if level=='crit' else 'warning'
    return 'good'


def recovered(value,limits,level):
    #decimal arithmetic avoids a rounding error exactly on a recovery boundary
    x,h=Decimal(str(value)),Decimal(str(limits['hysteresis']))
    low,high=limits['low_'+level],limits['high_'+level]
    return ((low is None or x>=Decimal(str(low))+h)
            and (high is None or x<=Decimal(str(high))-h))


def blank_streaks():
    return {k:[] for k in KEYS}


def update_streak(streaks,key,condition,evidence,size):
    streaks[key]=(streaks[key]+[evidence])[-size:] if condition else []


def active_alert(db,r,parameter,kind,late):
    return db.execute('''SELECT * FROM alerts WHERE pond_id=? AND device_id=? AND parameter=?
                         AND type=? AND detected_late=? AND state IN ('open','acknowledged')''',
                      (r['pond_id'],r['device_id'],parameter,kind,late)).fetchone()


def history(db,alert_id,at,recorded_at,old_state,new_state,severity,detail,evidence):
    db.execute('''INSERT INTO alert_history
                    (alert_id,at,recorded_at,from_state,to_state,severity,actor,detail,evidence_json)
                    VALUES (?,?,?,?,?,?,'reading_rules',?,?)''',
               (alert_id,at,recorded_at,old_state,new_state,severity,detail,json.dumps(evidence)))


def raise_or_escalate(db,r,parameter,kind,late,severity,evidence,recorded_at):
    alert=active_alert(db,r,parameter,kind,late)
    if alert is None:
        previous=db.execute('''SELECT * FROM alerts WHERE pond_id=? AND device_id=? AND parameter=?
                               AND type=? AND detected_late=? AND state='cleared' AND cleared_at<=?
                               ORDER BY cleared_at DESC,id DESC LIMIT 1''',
                            (r['pond_id'],r['device_id'],parameter,kind,late,r['ts'])).fetchone()
        if previous and parse_utc(r['ts'])-parse_utc(previous['cleared_at'])<=timedelta(minutes=10):
            aid=previous['id']
            db.execute('''UPDATE alerts SET state='open',severity=?,cleared_at=NULL,
                               acknowledged_at=NULL,acknowledged_by=NULL,reopen_count=reopen_count+1,
                               trigger_readings_json=? WHERE id=?''',(severity,json.dumps(evidence),aid))
            history(db,aid,r['ts'],recorded_at,'cleared','open',severity,'reopened',evidence)
            cancel_queued(db,aid,recorded_at,'reopened',recovery=True)
            enqueue(db,alert_row(db,aid),'reopened',recorded_at,force=SEVERITY[severity]>SEVERITY[previous['severity']])
            return 'reopened_'+severity
        aid=str(uuid4())
        db.execute('''INSERT INTO alerts
                    (id,pond_id,device_id,type,parameter,severity,state,raised_at,detected_late,trigger_readings_json)
                    VALUES (?,?,?,?,?,?,'open',?,?,?)''',
                   (aid,r['pond_id'],r['device_id'],kind,parameter,severity,r['ts'],late,json.dumps(evidence)))
        history(db,aid,r['ts'],recorded_at,None,'open',severity,'raised',evidence)
        enqueue(db,alert_row(db,aid),'raised',recorded_at,force=True)
        return 'raised_'+severity
    if alert['severity']=='warning' and severity=='critical':
        db.execute('''UPDATE alerts SET severity='critical',state='open',acknowledged_at=NULL,
                      acknowledged_by=NULL,trigger_readings_json=? WHERE id=?''',
                   (json.dumps(evidence),alert['id']))
        history(db,alert['id'],r['ts'],recorded_at,alert['state'],'open','critical','escalated',evidence)
        cancel_queued(db,alert['id'],recorded_at,'severity increased')
        enqueue(db,alert_row(db,alert['id']),'escalated',recorded_at,force=True)
        return 'escalated_critical'
    return None


def clear(db,alert,r,evidence,recorded_at):
    db.execute("UPDATE alerts SET state='cleared',cleared_at=? WHERE id=?",(r['ts'],alert['id']))
    history(db,alert['id'],r['ts'],recorded_at,alert['state'],'cleared',alert['severity'],'cleared',evidence)
    cancel_queued(db,alert['id'],recorded_at,'alert cleared')
    enqueue(db,alert_row(db,alert['id']),'recovery',recorded_at,force=True)


def evaluate_channel(db,r,key,value,status,recorded_at):
    limit_row=db.execute('SELECT * FROM pond_limits WHERE pond_id=? AND parameter=?',(r['pond_id'],key)).fetchone()
    limits=dict(limit_row) if limit_row else None
    valid=status in VALID and value is not None
    classification=classify(value,limits) if valid else 'no_data'
    #historical data must not raise or clear the current live incident
    ts=parse_utc(r['ts'])
    late=int(parse_utc(r['received_at'])-ts>timedelta(minutes=15)
             or parse_utc(recorded_at)-ts>timedelta(minutes=15))
    def counter(lane):
        return db.execute('''SELECT * FROM rule_counters WHERE device_id=? AND pond_id=?
                            AND parameter=? AND detected_late=?''',
                          (r['device_id'],r['pond_id'],key,lane)).fetchone()
    live=counter(0)
    if live and (r['ts'],r['id'])<=(live['last_ts'],live['last_reading_id']):
        late=1
    prev=counter(late)
    if prev and (r['ts'],r['id'])<=(prev['last_ts'],prev['last_reading_id']):
        return {'parameter':key,'classification':classification,'detected_late':bool(late),
                'actions':[],'note':'out_of_order_historical_not_replayed'}
    streaks=json.loads(prev['streaks_json']) if prev else blank_streaks()
    if prev and ts-parse_utc(prev['last_ts'])>timedelta(seconds=3*r['interval_s']):
        streaks=blank_streaks()
    evidence={'reading_id':r['id'],'value':value,'ts':r['ts'],'status':status,'ts_source':r['ts_source']}
    actions=[]
    #fault rules use their own counters; invalid measurements never enter limit counters
    update_streak(streaks,'fault',status in FAULT,evidence,3)
    update_streak(streaks,'healthy',valid,evidence,3)
    if len(streaks['fault'])==3:
        action=raise_or_escalate(db,r,key,'sensor_fault',late,'warning',streaks['fault'],recorded_at)
        if action: actions.append('sensor_fault:'+action)
    elif len(streaks['healthy'])==3:
        alert=active_alert(db,r,key,'sensor_fault',late)
        if alert:
            clear(db,alert,r,streaks['healthy'],recorded_at); actions.append('sensor_fault:cleared')

    if valid and limits:
        update_streak(streaks,'warning',classification=='warning',evidence,3)
        update_streak(streaks,'critical',classification=='critical',evidence,2)
        update_streak(streaks,'warning_recovery',classification=='good' and recovered(value,limits,'warn'),evidence,3)
        update_streak(streaks,'critical_recovery',classification!='critical' and recovered(value,limits,'crit'),evidence,3)
        if len(streaks['critical'])==2:
            action=raise_or_escalate(db,r,key,'limit_breach',late,'critical',streaks['critical'],recorded_at)
            if action: actions.append('limit_breach:'+action)
        elif len(streaks['warning'])==3:
            action=raise_or_escalate(db,r,key,'limit_breach',late,'warning',streaks['warning'],recorded_at)
            if action: actions.append('limit_breach:'+action)
        alert=active_alert(db,r,key,'limit_breach',late)
        if alert:
            if alert['severity']=='critical' and len(streaks['critical_recovery'])==3:
                if len(streaks['warning_recovery'])==3:
                    clear(db,alert,r,streaks['warning_recovery'],recorded_at)
                    actions.append('limit_breach:cleared')
                else:
                    db.execute("UPDATE alerts SET severity='warning' WHERE id=?",(alert['id'],))
                    history(db,alert['id'],r['ts'],recorded_at,alert['state'],alert['state'],
                            'warning','downgraded',streaks['critical_recovery'])
                    cancel_queued(db,alert['id'],recorded_at,'severity decreased')
                    actions.append('limit_breach:downgraded_warning')
            elif alert['severity']=='warning' and len(streaks['warning_recovery'])==3:
                clear(db,alert,r,streaks['warning_recovery'],recorded_at)
                actions.append('limit_breach:cleared')
    #faulty or unavailable values preserve limit streaks, unless gap reset above
    db.execute('''INSERT INTO rule_counters
               (device_id,pond_id,parameter,detected_late,last_ts,last_reading_id,streaks_json)
               VALUES (?,?,?,?,?,?,?) ON CONFLICT(device_id,pond_id,parameter,detected_late) DO UPDATE SET
                 last_ts=excluded.last_ts,last_reading_id=excluded.last_reading_id,streaks_json=excluded.streaks_json''',
               (r['device_id'],r['pond_id'],key,late,r['ts'],r['id'],json.dumps(streaks)))
    return {'parameter':key,'classification':classification,'detected_late':bool(late),'actions':actions,
            'counts':{name:len(values) for name,values in streaks.items()}}


def evaluate_reading(db,reading,recorded_at):
    values=json.loads(reading['values_json'])
    status=json.loads(reading['status_json'])
    return [evaluate_channel(db,reading,key,value,status[key],recorded_at) for key,value in values.items()]
