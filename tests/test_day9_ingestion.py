import copy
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


class TestIngestion(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = patch.dict(os.environ, {'AQUA_DB_PATH': str(Path(self.tmp.name)/'test.db')})
        self.env.start()
        self.addCleanup(self.env.stop)
        migrate()
        migrate()
        self.token = 'local-test-token-not-for-deployment'
        with connect() as db:
            now = utc_now()
            db.execute('INSERT INTO farms VALUES (?,?,?)',(FARM,'Test farm',now))
            db.execute('INSERT INTO ponds VALUES (?,?,?,?)',(POND,FARM,'Test pond',now))
            db.execute('INSERT INTO devices (id,farm_id,pond_id,status,token_hash,created_at) VALUES (?,?,?,?,?,?)',
                       (DEVICE,FARM,POND,'active',token_hash(self.token),now))
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.payload = {'device_id':DEVICE,'fw':'test','readings':[{
            'boot_id':1,'seq':1,'ts':utc_now(),'uptime_s':60,'interval_s':60,
            'values':{'temp_c':27.5,'ph':7.2,'turb_pct':20},
            'status':{'temp_c':'ok','ph':'ok','turb_pct':'ok'},'cal_id':0,'cal_overdue':[],
            'outputs':[{'id':1,'requested_state':'off','disconnect_state':'unknown','mode':'auto','source':'auto'}], 'flags':[]}]}

    def send(self, payload=None, token=None):
        return self.client.post('/v1/device/readings',json=self.payload if payload is None else payload,
                                headers={'Authorization':'Bearer '+(self.token if token is None else token)})

    def count(self, table='readings'):
        with connect() as db:
            return db.execute('SELECT COUNT(*) FROM '+table).fetchone()[0]

    def test_accepted_persists(self):
        r = self.send()
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.json()['results'][0]['result'],'accepted')
        self.assertEqual(self.count(),1)
        self.assertEqual(self.count('pending_rule_work'),1)

    def test_retry_duplicate(self):
        self.send()
        self.assertEqual(self.send().json()['results'][0]['result'],'duplicate')
        self.assertEqual(self.count(),1)
        self.assertEqual(self.count('pending_rule_work'),1)

    def test_batch_partial(self):
        p = copy.deepcopy(self.payload)
        bad = copy.deepcopy(p['readings'][0]); bad['seq']=2; bad['values']['ph']=20
        p['readings'].append(bad)
        r = self.send(p)
        self.assertEqual(r.status_code,200)
        self.assertEqual([x['result'] for x in r.json()['results']],['accepted','rejected'])
        self.assertEqual(r.json()['results'][1]['code'],'value_out_of_range')
        self.assertEqual(self.count(),1)

    def test_fault_null(self):
        r = self.payload['readings'][0]; r['values']['ph']=None; r['status']['ph']='fault_disconnected'
        self.assertEqual(self.send().json()['results'][0]['result'],'accepted')

    def test_fault_number_rejected(self):
        self.payload['readings'][0]['status']['ph']='fault_disconnected'
        self.assertEqual(self.send().json()['results'][0]['code'],'status_value_mismatch')
        self.assertEqual(self.count(),0)

    def test_bad_token(self):
        self.assertEqual(self.send(token='wrong').status_code,401)
        self.assertEqual(self.count(),0)

    def test_wrong_device(self):
        self.payload['device_id']='z1b2c3d4e5f6'
        self.assertEqual(self.send().status_code,403)

    def test_disabled(self):
        with connect() as db: db.execute("UPDATE devices SET status='disabled'")
        self.assertEqual(self.send().status_code,403)

    def test_unknown_time(self):
        r=self.payload['readings'][0]; r['ts']=None; r['flags']=['time_unsynced']
        self.assertEqual(self.send().json()['results'][0]['result'],'accepted')
        with connect() as db:
            row=db.execute('SELECT ts,ts_source FROM readings').fetchone()
            self.assertEqual(tuple(row),(None,'unknown'))

    def test_schema_error(self):
        self.payload['readings']=[]
        self.assertEqual(self.send().status_code,400)

    def test_different_boot(self):
        self.send(); self.payload['readings'][0]['boot_id']=2
        self.assertEqual(self.send().json()['results'][0]['result'],'accepted')
        self.assertEqual(self.count(),2)

    def test_migration_repeatable(self):
        self.assertEqual(self.count('schema_migrations'),1)

    def test_oversize(self):
        self.payload['padding']='a'*65536
        self.assertEqual(self.send().status_code,413)

    def test_foreign_key(self):
        import sqlite3
        with self.assertRaises(sqlite3.IntegrityError):
            with connect() as db: db.execute('UPDATE devices SET pond_id=?',('missing',))
