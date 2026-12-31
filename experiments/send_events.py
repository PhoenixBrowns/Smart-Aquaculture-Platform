"""send a fault and recovery twice; no real sensors are used"""
import json
import os
import secrets
import urllib.request
from datetime import datetime, timedelta, timezone
from backend.time_anchors import format_utc
from backend.setup_demo import DEVICE


def sample_events(boot_id):
    now=datetime.now(timezone.utc)
    return {'device_id':DEVICE,'events':[
        {'event_id':f'{boot_id}-1','boot_id':boot_id,'uptime_s':30,'ts':format_utc(now-timedelta(seconds=30)),
         'type':'channel_fault','severity':'warning','data':{'channel':'ph','code':'fault_disconnected'}},
        {'event_id':f'{boot_id}-2','boot_id':boot_id,'uptime_s':60,'ts':format_utc(now),
         'type':'channel_recovered','severity':'info','data':{'channel':'ph'}}
    ]}


def send(payload,token):
    req=urllib.request.Request('http://127.0.0.1:8001/v1/device/events',
        data=json.dumps(payload).encode('utf-8'),
        headers={'Content-Type':'application/json','Authorization':'Bearer '+token},method='POST')
    with urllib.request.urlopen(req,timeout=15) as response:
        return json.load(response)


def main():
    token=os.getenv('AQUA_DEVICE_TOKEN')
    if not token:
        raise SystemExit('Set AQUA_DEVICE_TOKEN in this terminal first.')
    payload=sample_events(secrets.randbelow(4294967295)+1)
    for i in range(2):
        print('Upload',i+1)
        print(json.dumps(send(payload,token),indent=2))


if __name__=='__main__':
    main()
