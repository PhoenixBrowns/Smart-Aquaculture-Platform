import hmac
import json
from fastapi import APIRouter, Header, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from backend.database import connect, utc_now
from backend.device_api import authenticate_device, read_device_json, token_hash, error
from backend.sync_models import SyncRequest
from backend.commands import deliver_commands
from backend.time_anchors import save_anchor

router = APIRouter()


@router.post('/v1/device/sync')
async def sync(request: Request, authorization: str | None = Header(default=None)):
    device = authenticate_device(authorization)
    if isinstance(device, JSONResponse):
        return device
    raw = await read_device_json(request)
    if isinstance(raw, JSONResponse):
        return raw
    try:
        payload = SyncRequest.model_validate(raw)
    except ValidationError:
        return error(400, 'invalid_schema', 'Invalid sync structure')
    if payload.device_id != device['id']:
        return error(403, 'forbidden', 'Device identity mismatch')

    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        #recheck token and status after parsing, before updating state
        current = db.execute('SELECT * FROM devices WHERE id=?', (device['id'],)).fetchone()
        if current is None or not hmac.compare_digest(current['token_hash'], token_hash(authorization[7:])):
            return error(401, 'unauthorized', 'Invalid device credential')
        if current['status'] != 'active':
            return error(403, 'forbidden', 'Device disabled')

        previous = db.execute('SELECT state_json FROM device_sync_state WHERE device_id=?',
                              (device['id'],)).fetchone()
        state = json.loads(previous['state_json']) if previous else {}
        #omitted optional fields do not erase previously reported state
        state.update(payload.model_dump(exclude_unset=True, exclude={'device_id'}))
        db.execute('''INSERT INTO device_sync_state (device_id,state_json,synced_at)
                      VALUES (?,?,?)
                      ON CONFLICT(device_id) DO UPDATE
                      SET state_json=excluded.state_json, synced_at=excluded.synced_at''',
                   (device['id'], json.dumps(state, allow_nan=False), utc_now()))

        row = db.execute('''SELECT version,settings_json FROM device_settings
                            WHERE device_id=? ORDER BY version DESC LIMIT 1''',
                         (device['id'],)).fetchone()
        latest = json.loads(row['settings_json']) if row else None
        settings = latest if row and row['version'] > payload.settings_version else None
        poll = latest['poll_interval_s'] if latest else 30
        progress = payload.calibration_progress
        if payload.mode == 'calibration' or (progress and progress.state not in ('complete','cancelled')):
            poll = 5

        if payload.time_anchor is not None:
            save_anchor(db, device['id'], payload.time_anchor, payload.uptime_s)

        commands = deliver_commands(db, device['id'])

    #state and command delivery are committed before the response
    return {'server_time':utc_now(), 'next_poll_s':poll, 'settings':settings,
            'commands':commands, 'firmware':None}
