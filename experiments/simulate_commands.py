"""simulated application and durable result replay, never controls real hardware"""
import argparse
import json
import os
import sqlite3
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote
from backend.database import connect, db_path
from backend.commands import stamp
from backend.command_models import AeratorParams
from backend.setup_demo import DEVICE
from experiments.send_sync import sample_sync, send


def simulate(command, reject=False, path=None, now=None):
    #separate node-local ledger; result and simulated effect committed atomically
    path = path or db_path().with_name(db_path().stem+'-simulator.db')
    with connect(path) as db:
        db.execute('CREATE TABLE IF NOT EXISTS simulated_results (id TEXT PRIMARY KEY, report_json TEXT NOT NULL, effect_count INTEGER NOT NULL)')
        db.execute('BEGIN IMMEDIATE')
        prior = db.execute('SELECT report_json FROM simulated_results WHERE id=?',(command['id'],)).fetchone()
        if prior:
            return json.loads(prior['report_json']),False
        now = now or datetime.now(timezone.utc)
        params = AeratorParams.model_validate(command['params'])
        deadline = datetime.fromisoformat(command['expires_at'].replace('Z','+00:00'))
        result = {'device_id':DEVICE,'status':'done','code':None,
                  'message':'Simulated mode application only','completed_at':stamp(now),
                  'details':{'simulated':True,'output':params.output,'mode':params.mode}}
        effect = 0
        if now >= deadline:
            result.update(status='expired',code='expired',message='Start deadline passed')
        elif reject:
            result.update(status='rejected',code='safety_block',message='Simulated local safety refusal')
        else:
            effect = 1
            expiry = None if params.mode=='auto' else stamp(now+timedelta(seconds=params.duration_s or 86400))
            result['details']['mode_expires_at'] = expiry
        db.execute('INSERT INTO simulated_results VALUES (?,?,?)',(command['id'],json.dumps(result),effect))
    return result,bool(effect)


def report(command_id, result, token):
    url = 'http://127.0.0.1:8001/v1/device/commands/'+quote(command_id,safe='')+'/result'
    req = urllib.request.Request(url,data=json.dumps(result).encode('utf-8'),
        headers={'Content-Type':'application/json','Authorization':'Bearer '+token},method='POST')
    with urllib.request.urlopen(req,timeout=15) as response:
        return response.status,json.load(response)


def main():
    parser = argparse.ArgumentParser(description='Exercise the demo command path without hardware')
    parser.add_argument('--reject',action='store_true',help='simulate a local safety refusal')
    args = parser.parse_args()
    token = os.getenv('AQUA_DEVICE_TOKEN')
    if not token:
        raise SystemExit('Set AQUA_DEVICE_TOKEN in this terminal first.')
    payload = sample_sync()
    first = send(payload,token)
    if first['settings'] is not None:
        payload['settings_version'] = first['settings']['version']
    #simulate the first response being lost before any action; fetch again
    second = send(payload,token)
    print('First sync IDs: ',[c['id'] for c in first['commands']])
    print('Replay sync IDs:',[c['id'] for c in second['commands']])
    for cmd in second['commands']:
        result, applied = simulate(cmd,reject=args.reject)
        again, repeated = simulate(cmd,reject=args.reject)
        assert again==result and not repeated
        print(cmd['id'],result['status'],'new simulated effect:',applied)
        print('Result HTTP:',report(cmd['id'],result,token)[0])
        print('Identical retry HTTP:',report(cmd['id'],again,token)[0])
    print('Remaining pending IDs:',[c['id'] for c in send(payload,token)['commands']])


if __name__=='__main__':
    main()
