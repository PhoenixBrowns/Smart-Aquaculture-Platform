import json
import os
import secrets
import urllib.request
from datetime import datetime, timezone


def main():
    token = os.getenv('AQUA_DEVICE_TOKEN')
    if not token:
        raise SystemExit('Set AQUA_DEVICE_TOKEN in this terminal first.')
    stamp = datetime.now(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00','Z')
    payload = {'device_id':'a1b2c3d4e5f6','fw':'demo-0.1','readings':[{
        'boot_id':secrets.randbelow(4294967295)+1,'seq':1,'ts':stamp,'uptime_s':60,
        'interval_s':60,'values':{'temp_c':27.5,'ph':7.2,'turb_pct':20},
        'status':{'temp_c':'ok','ph':'ok','turb_pct':'ok'},'cal_id':0,'cal_overdue':[],
        'outputs':[{'id':1,'requested_state':'off','disconnect_state':'unknown','mode':'auto','source':'auto'}],
        'flags':[]}]}
    #retry the exact same payload to demonstrate idempotency
    body = json.dumps(payload).encode('utf-8')
    for _ in range(2):
        req = urllib.request.Request('http://127.0.0.1:8001/v1/device/readings',data=body,
              headers={'Content-Type':'application/json','Authorization':'Bearer '+token},method='POST')
        with urllib.request.urlopen(req,timeout=15) as res:
            print(json.dumps(json.load(res),indent=2))


if __name__ == '__main__':
    main()
