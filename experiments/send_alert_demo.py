"""upload synthetic pH readings only; no real water, hardware, or alert delivery"""
import argparse
import json
import os
import secrets
import urllib.request
from datetime import datetime,timedelta,timezone
from backend.time_anchors import format_utc
from backend.setup_demo import DEVICE


def sample_readings(boot_id,now=None):
    #3 warning, 2 critical, 3 warning (critical recovery), 3 good (warning recovery)
    ph=[6.7,6.7,6.7,6.4,6.4,6.7,6.7,6.7,7.0,7.0,7.0]
    now=now or datetime.now(timezone.utc)
    return {'device_id':DEVICE,'fw':'demo-0.1','readings':[
        {'boot_id':boot_id,'seq':i+1,'ts':format_utc(now-timedelta(seconds=60*(len(ph)-1-i))),
         'uptime_s':60*(i+1),'interval_s':60,'values':{'ph':value},'status':{'ph':'ok'},
         'cal_id':0,'cal_overdue':[],'outputs':[],'flags':[]}
        for i,value in enumerate(ph)]}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--warning-only',action='store_true',help='upload just 3 simulated warning samples')
    args=parser.parse_args()
    token=os.getenv('AQUA_DEVICE_TOKEN')
    if not token:
        raise SystemExit('Set AQUA_DEVICE_TOKEN in this terminal first.')
    payload=sample_readings(secrets.randbelow(4294967295)+1)
    if args.warning_only:
        # Keep the timestamps near current time, not 8–10 minutes before it.
        payload['readings']=sample_readings(payload['readings'][0]['boot_id'],
                                         datetime.now(timezone.utc)+timedelta(minutes=8))['readings'][:3]
    body=json.dumps(payload).encode('utf-8')
    for i in (1,2):
        req=urllib.request.Request('http://127.0.0.1:8001/v1/device/readings',data=body,
            headers={'Content-Type':'application/json','Authorization':'Bearer '+token},method='POST')
        with urllib.request.urlopen(req,timeout=15) as res:
            payload=json.load(res)
            print('Upload',i,':',[r['result'] for r in payload['results']])
    print('Run the rule worker to evaluate the queued readings.')


if __name__=='__main__':
    main()
