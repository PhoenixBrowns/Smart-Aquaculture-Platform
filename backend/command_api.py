import hmac
from fastapi import APIRouter, Header, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from backend.database import connect
from backend.device_api import authenticate_device, read_device_json, token_hash, error
from backend.command_models import CommandResult
from backend.commands import record_result

router = APIRouter()


@router.post('/v1/device/commands/{command_id}/result')
async def report_result(command_id: str, request: Request, authorization: str | None = Header(default=None)):
    device = authenticate_device(authorization)
    if isinstance(device, JSONResponse):
        return device
    raw = await read_device_json(request)
    if isinstance(raw, JSONResponse):
        return raw
    try:
        result = CommandResult.model_validate(raw)
    except ValidationError:
        return error(400,'invalid_schema','Invalid command result')
    if result.device_id != device['id']:
        return error(403,'forbidden','Device identity mismatch')
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        current = db.execute('SELECT * FROM devices WHERE id=?',(device['id'],)).fetchone()
        if current is None or not hmac.compare_digest(current['token_hash'],token_hash(authorization[7:])):
            return error(401,'unauthorized','Invalid device credential')
        if current['status']!='active':
            return error(403,'forbidden','Device disabled')
        status = record_result(db,command_id,device['id'],result.model_dump())
    #conflicting reports are committed for audit before returning 409
    if status==200:
        return {}
    if status==404:
        return error(404,'not_found','Unknown command')
    if status==400:
        return error(400,'invalid_schema','Command has not been delivered')
    return error(409,'conflict','Conflicting command result')
