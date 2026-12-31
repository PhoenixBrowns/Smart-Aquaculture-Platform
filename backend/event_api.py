import hmac
import json
from fastapi import APIRouter, Header, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from backend.database import connect, utc_now
from backend.device_api import authenticate_device, read_device_json, token_hash, error
from backend.event_models import EventBatch
from backend.time_anchors import estimate_time

router=APIRouter()


@router.post('/v1/device/events')
async def upload_events(request: Request, authorization: str | None = Header(default=None)):
    device=authenticate_device(authorization)
    if isinstance(device,JSONResponse):
        return device
    raw=await read_device_json(request)
    if isinstance(raw,JSONResponse):
        return raw
    try:
        batch=EventBatch.model_validate(raw)
    except ValidationError:
        return error(400,'invalid_schema','Invalid event batch')
    if batch.device_id!=device['id']:
        return error(403,'forbidden','Device identity mismatch')

    results=[]
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        current=db.execute('SELECT * FROM devices WHERE id=?',(device['id'],)).fetchone()
        if current is None or not hmac.compare_digest(current['token_hash'],token_hash(authorization[7:])):
            return error(401,'unauthorized','Invalid device credential')
        if current['status']!='active':
            return error(403,'forbidden','Device disabled')
        received=utc_now()
        for event in batch.events:
            ts,source=event.ts,'device' if event.ts else 'unknown'
            if ts is None:
                ts=estimate_time(db,device['id'],event.boot_id,event.uptime_s,received)
                if ts is not None:
                    source='estimated'
            cur=db.execute('''INSERT INTO device_events
                      (device_id,pond_id,event_id,boot_id,uptime_s,original_ts,ts,ts_source,received_at,type,severity,data_json)
                      VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                      ON CONFLICT(device_id,event_id) DO NOTHING''',
                      (device['id'],current['pond_id'],event.event_id,event.boot_id,event.uptime_s,
                       event.ts,ts,source,received,event.type,event.severity,json.dumps(event.data,allow_nan=False)))
            if cur.rowcount==1:
                #durable event and work item share one transaction
                db.execute('INSERT INTO pending_event_work VALUES (?,?)',(cur.lastrowid,received))
                result='accepted'
            else:
                result='duplicate'
            results.append({'event_id':event.event_id,'result':result})
    #only acknowledge after the transaction commits
    return {'results':results}
