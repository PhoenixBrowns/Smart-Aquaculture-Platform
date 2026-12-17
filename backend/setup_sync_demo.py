import json
from backend.database import connect, migrate, utc_now
from backend.setup_demo import DEVICE


def demo_settings():
    #simulation-only settings; no real aerator schedule or approved alarm thresholds
    keys = ['temp_c', 'ph', 'turb_pct']
    return {
        'version':1,
        'sample_interval_s':60,
        'poll_interval_s':30,
        'failsafe_delay_s':120,
        'tz_offset_min':420,
        'channels':{key:{'enabled':True,'cal_limit_days':14} for key in keys},
        'local_limits':{key:{'crit_low':None,'crit_high':None} for key in keys},
        'outputs':[{'id':1,'schedule':[],'failsafe_schedule':[],'rule':None}]
    }


def provision_settings():
    migrate()
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        if not db.execute('SELECT 1 FROM devices WHERE id=?',(DEVICE,)).fetchone():
            raise SystemExit('Run py -m backend.setup_demo first.')
        if db.execute('SELECT 1 FROM device_settings WHERE device_id=?',(DEVICE,)).fetchone():
            print('Settings already exist; leaving them unchanged.')
            return
        settings = demo_settings()
        db.execute('INSERT INTO device_settings VALUES (?,?,?,?)',
                   (DEVICE, settings['version'], json.dumps(settings), utc_now()))
    print('Demo settings version 1 created. Existing token and readings preserved.')


if __name__ == '__main__':
    provision_settings()
