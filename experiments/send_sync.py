import json
import os
import urllib.request
from backend.database import utc_now
from backend.setup_demo import DEVICE


def sample_sync(version=0, boot_id=1):
    return {
        'device_id':DEVICE, 'fw':'demo-0.1', 'hw':'simulator',
        'mode':'online', 'time_valid':True, 'settings_version':version,
        'uptime_s':60, 'rssi_dbm':-55, 'supply':'external_dc', 'batt_pct':None,
        'buffer_pending':0, 'buffer_lost':0,
        'outputs':[{'id':1,'requested_state':'off','disconnect_state':'unknown',
                    'mode':'auto','source':'auto','mode_expires_at':None}],
        'channels':[{'key':key,'status':'ok','cal_id':0,'cal_age_d':None}
                    for key in ['temp_c','ph','turb_pct']],
        'results_pending':[], 'boot_id':boot_id,
        'time_anchor':{'boot_id':boot_id,'anchor_utc':utc_now(),
                       'anchor_uptime_s':60,'uncertainty_s':1},
        'calibration_progress':None
    }


def send(payload, token):
    req = urllib.request.Request('http://127.0.0.1:8001/v1/device/sync',
        data=json.dumps(payload).encode('utf-8'),
        headers={'Content-Type':'application/json','Authorization':'Bearer '+token},
        method='POST')
    with urllib.request.urlopen(req, timeout=15) as res:
        return json.load(res)


def main():
    token = os.getenv('AQUA_DEVICE_TOKEN')
    if not token:
        raise SystemExit('Set AQUA_DEVICE_TOKEN in this terminal first.')
    payload = sample_sync()
    result = send(payload, token)
    print('First sync (device version 0):')
    print(json.dumps(result, indent=2))
    if result['settings'] is not None:
        #simulate successfully applying all settings before acknowledging the version
        payload['settings_version'] = result['settings']['version']
    print('Second sync (device reports applied version):')
    print(json.dumps(send(payload, token), indent=2))


if __name__ == '__main__':
    main()
