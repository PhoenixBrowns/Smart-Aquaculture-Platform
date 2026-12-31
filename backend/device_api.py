import hashlib
import hmac
import json
import math
import re
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Header, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from backend.database import connect, utc_now
from backend.models import Batch, Reading
from backend.time_anchors import estimate_time

router = APIRouter()
RANGES = {'temp_c':(-5,60), 'ph':(0,14), 'turb_pct':(0,100),
          'do_mgl':(0,25), 'cond_us':(0,100000), 'level_cm':(0,1000), 'air_temp_c':(-20,70)}
NULL_STATUS = {'fault_range','fault_disconnected','fault_no_response','fault_stuck','calibrating','insufficient_samples'}
VALUE_STATUS = {'ok','suspect_stuck','compensation_unavailable'}


def token_hash(token):
    return hashlib.sha256(token.encode('utf-8')).hexdigest()


def error(status, code, message):
    return JSONResponse(status_code=status, content={'error':{'code':code,'message':message,'details':[]}})


def reject(raw, code, message):
    return {'boot_id':raw.get('boot_id'), 'seq':raw.get('seq'), 'result':'rejected',
            'code':code, 'message':message, 'permanent':True}


def validate_reading(r, now):
    if not r.values or set(r.values) != set(r.status):
        return 'invalid_field', 'values and status keys must match and not be empty'
    if (set(r.values) | set(r.cal_overdue)) - RANGES.keys():
        return 'unknown_channel', 'Unknown channel key'
    for key, value in r.values.items():
        status = r.status[key]
        if status not in NULL_STATUS | VALUE_STATUS:
            return 'invalid_field', 'Unknown channel status'
        if (value is None) != (status in NULL_STATUS):
            return 'status_value_mismatch', f'Invalid value/status combination for {key}'
        lo, hi = RANGES[key]
        if value is not None and not lo <= value <= hi:
            return 'value_out_of_range', f'{key} outside plausible range'
    if r.ts is None:
        if 'time_unsynced' not in r.flags:
            return 'invalid_field', 'Null timestamp requires time_unsynced'
    else:
        if not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z', r.ts):
            return 'invalid_field', 'Timestamp must be UTC with milliseconds'
        try:
            ts = datetime.fromisoformat(r.ts.replace('Z', '+00:00'))
        except ValueError:
            return 'invalid_field', 'Invalid timestamp'
        if ts > now + timedelta(minutes=5):
            return 'timestamp_future', 'Timestamp too far in the future'
        if ts < now - timedelta(days=30):
            return 'timestamp_too_old', 'Timestamp older than 30 days'
    return None


def authenticate_device(authorization):
    """identify an active device and record contact before parsing its body"""
    if not authorization or not authorization.startswith('Bearer '):
        return error(401,'unauthorized','Missing or invalid device credential')
    token = authorization[7:]
    if not token or len(token) > 512:
        return error(401,'unauthorized','Missing or invalid device credential')
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        device = db.execute('SELECT * FROM devices WHERE token_hash=?', (token_hash(token),)).fetchone()
        if device is None:
            return error(401,'unauthorized','Missing or invalid device credential')
        if device['status'] != 'active':
            return error(403,'forbidden','Device disabled')
        db.execute('UPDATE devices SET last_seen_at=? WHERE id=?', (utc_now(),device['id']))
        return device


def finite_float(text):
    value = float(text)
    if not math.isfinite(value):
        raise ValueError("Non-finite number")
    return value


async def read_device_json(request):
    """read bounded, uncompressed JSON shared by device endpoints"""
    if request.headers.get('content-type','').split(';')[0].strip().lower() != 'application/json' or request.headers.get('content-encoding','identity') != 'identity':
        return error(415,'unsupported_media','Expected uncompressed JSON')
    body = bytearray()
    async for chunk in request.stream():
        if len(body)+len(chunk)>65536:
            return error(413,'too_large','Request exceeds 64 KiB')
        body.extend(chunk)
    try:
        return json.loads(body.decode("utf-8"), parse_float=finite_float, parse_constant=lambda s: (_ for _ in ()).throw(ValueError(s)))
    except (ValueError, UnicodeError, RecursionError):
        return error(400,'invalid_json','Invalid JSON')


@router.post('/v1/device/readings')
async def upload_readings(request: Request, authorization: str | None = Header(default=None)):
    #local-only milestone: tls and gzip are not implemented here
    device = authenticate_device(authorization)
    if isinstance(device, JSONResponse):
        return device
    token = authorization[7:]
    raw = await read_device_json(request)
    if isinstance(raw, JSONResponse):
        return raw
    try:
        batch = Batch.model_validate(raw)
    except ValidationError:
        return error(400,'invalid_schema','Invalid batch structure')
    if batch.device_id != device['id']:
        return error(403,'forbidden','Device identity mismatch')
    now = datetime.now(timezone.utc)
    stamp = now.isoformat(timespec='milliseconds').replace('+00:00','Z')
    results = []
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        d = db.execute('SELECT * FROM devices WHERE id=?', (batch.device_id,)).fetchone()
        if d is None or not hmac.compare_digest(d['token_hash'], token_hash(token)):
            return error(401,'unauthorized','Invalid device credential')
        if d['status'] != 'active':
            return error(403,'forbidden','Device disabled')
        for item in batch.readings:
            try:
                r = Reading.model_validate(item)
            except ValidationError:
                results.append(reject(item,'invalid_field','Invalid reading structure'))
                continue
            problem = validate_reading(r, now)
            if problem:
                results.append(reject(item,*problem))
                continue
            identity = {'boot_id':r.boot_id,'seq':r.seq}
            ts, source = r.ts, 'device' if r.ts else 'unknown'
            if ts is None:
                ts = estimate_time(db, d['id'], r.boot_id, r.uptime_s, stamp)
                if ts is not None:
                    source = 'estimated'
            cur = db.execute('''INSERT INTO readings
                (device_id,pond_id,boot_id,seq,ts,ts_source,received_at,interval_s,uptime_s,
                 values_json,status_json,cal_id,cal_overdue_json,outputs_json,flags_json,created_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(device_id,boot_id,seq) DO NOTHING''',
                (d['id'],d['pond_id'],r.boot_id,r.seq,ts,source,stamp,
                 r.interval_s,r.uptime_s,json.dumps(r.values),json.dumps(r.status),r.cal_id,
                 json.dumps(r.cal_overdue),json.dumps([x.model_dump() for x in r.outputs]),json.dumps(r.flags),stamp))
            if cur.rowcount == 1:
                db.execute('INSERT INTO pending_rule_work VALUES (?,?)',(cur.lastrowid,stamp))
                db.execute('UPDATE devices SET last_reading_at=? WHERE id=?',(stamp,d['id']))
                results.append({**identity,'result':'accepted'})
            else:
                results.append({**identity,'result':'duplicate'})
    #the context manager commits successfully before acceptance is returned
    return {'server_time':utc_now(),'results':results}
