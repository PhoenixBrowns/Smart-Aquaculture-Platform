"""estimate UTC only using a validated, same-device, same-boot anchor"""
from datetime import datetime, timedelta, timezone
from backend.database import utc_now


def parse_utc(value):
    return datetime.fromisoformat(value.replace('Z','+00:00')).astimezone(timezone.utc)


def format_utc(value):
    return value.isoformat(timespec='milliseconds').replace('+00:00','Z')


def project_time(anchor_utc, anchor_uptime, uptime):
    try:
        return parse_utc(anchor_utc) + timedelta(seconds=uptime-anchor_uptime)
    except (OverflowError, ValueError):
        #an impossible uptime must not turn into a fabricated date
        return None


def estimate_time(db, device_id, boot_id, uptime, received_at):
    anchor = db.execute('''SELECT anchor_utc,anchor_uptime_s FROM device_time_anchors
                          WHERE device_id=? AND boot_id=?''',(device_id,boot_id)).fetchone()
    if anchor is None:
        return None
    estimated = project_time(anchor['anchor_utc'],anchor['anchor_uptime_s'],uptime)
    if estimated is None or estimated > parse_utc(received_at)+timedelta(minutes=5):
        return None
    return format_utc(estimated)


def save_anchor(db, device_id, anchor, current_uptime, received_at=None):
    #sanity-check the reported anchor against server receipt; never use receipt as the anchor
    received_at = received_at or utc_now()
    predicted_now = project_time(anchor.anchor_utc,anchor.anchor_uptime_s,current_uptime)
    if predicted_now is None or abs(predicted_now-parse_utc(received_at)) > timedelta(minutes=5):
        return False
    db.execute('''INSERT INTO device_time_anchors
                    (device_id,boot_id,anchor_utc,anchor_uptime_s,uncertainty_s,received_at)
                    VALUES (?,?,?,?,?,?)
                    ON CONFLICT(device_id,boot_id) DO UPDATE SET
                    anchor_utc=excluded.anchor_utc,anchor_uptime_s=excluded.anchor_uptime_s,
                    uncertainty_s=excluded.uncertainty_s,received_at=excluded.received_at
                    WHERE excluded.anchor_uptime_s >= device_time_anchors.anchor_uptime_s''',
               (device_id,anchor.boot_id,anchor.anchor_utc,anchor.anchor_uptime_s,
                anchor.uncertainty_s,received_at))
    #repair only previously unknown times; never overwrite a device timestamp or estimate
    for table in ('device_events','readings'):
        rows = db.execute(f'''SELECT id,uptime_s,received_at FROM {table}
                             WHERE device_id=? AND boot_id=? AND ts_source='unknown' ''',
                          (device_id,anchor.boot_id)).fetchall()
        for row in rows:
            ts=estimate_time(db,device_id,anchor.boot_id,row['uptime_s'],row['received_at'])
            if ts is not None:
                db.execute(f"UPDATE {table} SET ts=?,ts_source='estimated' WHERE id=?",
                           (ts,row['id']))
    return True
