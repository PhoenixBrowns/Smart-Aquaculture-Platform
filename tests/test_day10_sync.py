import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from backend.main import app
from backend.database import connect, migrate, utc_now
from backend.device_api import token_hash
from backend.setup_demo import FARM, POND, DEVICE
from backend.setup_sync_demo import demo_settings
from experiments.send_sync import sample_sync


class TestSync(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, {'AQUA_DB_PATH':str(Path(tmp.name)/'test.db')})
        env.start()
        self.addCleanup(env.stop)
        migrate()
        self.token = 'test-local-token-not-for-deployment'
        with connect() as db:
            now = utc_now()
            db.execute('INSERT INTO farms VALUES (?,?,?)',(FARM,'Test farm',now))
            db.execute('INSERT INTO ponds VALUES (?,?,?,?)',(POND,FARM,'Test pond',now))
            db.execute('INSERT INTO devices (id,farm_id,pond_id,status,token_hash,created_at,last_reading_at) VALUES (?,?,?,?,?,?,?)',
                       (DEVICE,FARM,POND,'active',token_hash(self.token),now,'2020-01-01T00:00:00.000Z'))
            db.execute('INSERT INTO device_settings VALUES (?,?,?,?)',
                       (DEVICE,1,json.dumps(demo_settings()),now))
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.payload = sample_sync()

    def send(self, token=None):
        return self.client.post('/v1/device/sync',json=self.payload,
                                headers={'Authorization':'Bearer '+(self.token if token is None else token)})

    def state(self):
        with connect() as db:
            row = db.execute('SELECT state_json FROM device_sync_state').fetchone()
            return json.loads(row[0]) if row else None

    def contact(self):
        with connect() as db:
            return tuple(db.execute('SELECT last_seen_at,last_reading_at FROM devices WHERE id=?',(DEVICE,)).fetchone())

    def test_boot_sync_returns_new_settings(self):
        r = self.send()
        self.assertEqual(r.status_code,200)
        result = r.json()
        self.assertEqual(result['settings'],demo_settings())
        self.assertEqual(result['next_poll_s'],30)
        self.assertEqual(result['commands'],[])
        self.assertIsNone(result['firmware'])
        self.assertTrue(result['server_time'].endswith('Z'))
        self.assertEqual(self.state()['fw'],'demo-0.1')

    def test_up_to_date_settings_null(self):
        self.payload['settings_version']=1
        self.assertIsNone(self.send().json()['settings'])

    def test_server_version_older_null(self):
        self.payload['settings_version']=2
        self.assertIsNone(self.send().json()['settings'])

    def test_newer_version_sent(self):
        settings = demo_settings()
        settings.update(version=2,poll_interval_s=40)
        with connect() as db:
            db.execute('INSERT INTO device_settings VALUES (?,?,?,?)',(DEVICE,2,json.dumps(settings),utc_now()))
        self.payload['settings_version']=1
        response = self.send().json()
        self.assertEqual(response['settings']['version'],2)
        self.assertEqual(response['next_poll_s'],40)

    def test_unconfigured_device(self):
        with connect() as db:
            db.execute('DELETE FROM device_settings')
        response = self.send().json()
        self.assertIsNone(response['settings'])
        self.assertEqual(response['next_poll_s'],30)

    def test_contact_does_not_replace_reading(self):
        self.assertEqual(self.contact(),(None,'2020-01-01T00:00:00.000Z'))
        self.send()
        seen, reading = self.contact()
        self.assertIsNotNone(seen)
        self.assertEqual(reading,'2020-01-01T00:00:00.000Z')

    def test_calibration_poll(self):
        self.payload['mode']='calibration'
        self.payload['calibration_progress']={
            'session_id':'demo-session','channel':'ph','step':1,
            'raw_value':7.0,'display_value':7.1,'stable':True,
            'state':'stabilising','result':None,'last_update_utc':utc_now()}
        self.assertEqual(self.send().json()['next_poll_s'],5)
        self.assertTrue(self.state()['calibration_progress']['stable'])
        self.payload['mode']='online'
        self.payload['calibration_progress']=None
        self.assertEqual(self.send().json()['next_poll_s'],30)
        self.assertIsNone(self.state()['calibration_progress'])

    def test_optional_absent_preserves_state(self):
        self.payload['results_pending']=['a']
        self.send()
        self.payload.pop('results_pending')
        self.send()
        self.assertEqual(self.state()['results_pending'],['a'])
        self.payload['results_pending']=[]
        self.send()
        self.assertEqual(self.state()['results_pending'],[])

    def test_wrong_token(self):
        self.assertEqual(self.send('wrong').status_code,401)
        self.assertIsNone(self.state())
        self.assertIsNone(self.contact()[0])

    def test_wrong_device(self):
        self.payload['device_id']='z1b2c3d4e5f6'
        self.assertEqual(self.send().status_code,403)
        self.assertIsNone(self.state())

    def test_disabled(self):
        with connect() as db:
            db.execute("UPDATE devices SET status='disabled'")
        self.assertEqual(self.send().status_code,403)
        self.assertIsNone(self.state())

    def test_invalid_schema_updates_contact_only(self):
        self.payload.pop('mode')
        self.assertEqual(self.send().status_code,400)
        self.assertIsNotNone(self.contact()[0])
        self.assertIsNone(self.state())

    def test_anchor_from_different_boot(self):
        self.payload['time_anchor']['boot_id']=2
        self.assertEqual(self.send().status_code,400)

    def test_unsynchronised_clock(self):
        self.payload['time_valid']=False
        self.payload['time_anchor']=None
        self.assertEqual(self.send().status_code,200)
        self.assertIsNone(self.state()['time_anchor'])

    def test_duplicate_output(self):
        self.payload['outputs']*=2
        self.assertEqual(self.send().status_code,400)

    def test_invalid_auto_expiry(self):
        self.payload['outputs'][0]['mode_expires_at']=utc_now()
        self.assertEqual(self.send().status_code,400)

    def test_invalid_numeric_type(self):
        self.payload['settings_version']='1'
        self.assertEqual(self.send().status_code,400)

    def test_oversized_request(self):
        self.payload['padding']='a'*65536
        self.assertEqual(self.send().status_code,413)

    def test_invalid_json(self):
        r = self.client.post('/v1/device/sync',content='{',
                headers={'Authorization':'Bearer '+self.token,'Content-Type':'application/json'})
        self.assertEqual(r.status_code,400)

    def test_reading_does_not_erase_sync_state(self):
        self.send()
        old = self.state()
        reading = {'device_id':DEVICE,'fw':'demo-0.1','readings':[
            {'boot_id':1,'seq':1,'ts':utc_now(),'uptime_s':60,'interval_s':60,
             'values':{'ph':7.2},'status':{'ph':'ok'},'cal_id':0,
             'cal_overdue':[],'outputs':[],'flags':[]}]}
        r = self.client.post('/v1/device/readings',json=reading,
                            headers={'Authorization':'Bearer '+self.token})
        self.assertEqual(r.json()['results'][0]['result'],'accepted')
        self.assertEqual(self.state(),old)
        self.assertNotEqual(self.contact()[1],'2020-01-01T00:00:00.000Z')


class TestUpgrade(unittest.TestCase):
    def test_migration_001_to_002_preserves_data(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/'legacy.db'
            with connect(path) as db:
                sql = Path('backend/migrations/001_initial.sql').read_text(encoding='utf-8')
                db.executescript(sql)
                db.execute('CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)')
                db.execute('INSERT INTO schema_migrations VALUES (1,?)',(utc_now(),))
                stamp=utc_now()
                db.execute('INSERT INTO farms VALUES (?,?,?)',(FARM,'Old farm',stamp))
                db.execute('INSERT INTO ponds VALUES (?,?,?,?)',(POND,FARM,'Old pond',stamp))
                db.execute('INSERT INTO devices (id,farm_id,pond_id,status,token_hash,created_at) VALUES (?,?,?,?,?,?)',
                           (DEVICE,FARM,POND,'active','old-hash',stamp))
                db.execute('''INSERT INTO readings (device_id,pond_id,boot_id,seq,ts_source,received_at,
                    interval_s,uptime_s,values_json,status_json,cal_id,cal_overdue_json,outputs_json,flags_json,created_at)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                    (DEVICE,POND,1,1,'unknown',stamp,60,60,'{"ph":7.2}','{"ph":"ok"}',0,'[]','[]','[]',stamp))
            migrate(path)
            migrate(path)
            with connect(path) as db:
                self.assertEqual(db.execute('SELECT COUNT(*) FROM schema_migrations').fetchone()[0],2)
                self.assertEqual(db.execute('SELECT token_hash FROM devices').fetchone()[0],'old-hash')
                self.assertEqual(db.execute('SELECT values_json FROM readings').fetchone()[0],'{"ph":7.2}')
                self.assertEqual(db.execute('SELECT COUNT(*) FROM device_sync_state').fetchone()[0],0)
