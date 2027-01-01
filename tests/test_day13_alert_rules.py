import copy
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from pydantic import ValidationError
from backend.alert_rules import classify, recovered
from backend.database import connect, migrate, utc_now
from backend.device_api import token_hash
from backend.limit_models import Limits
from backend.main import app
from backend.rule_worker import process_pending
from backend.setup_alert_demo import provision_limits
from backend.setup_demo import FARM, POND, DEVICE
from backend.time_anchors import format_utc
from experiments.send_alert_demo import sample_readings

PH = dict(low_crit=6.5, low_warn=6.8, high_warn=8.2, high_crit=8.5, hysteresis=0.1)


class TestLimits(unittest.TestCase):
    def test_inclusive_boundaries(self):
        for value, expected in ((6.5,'critical'),(8.5,'critical'),(6.8,'warning'),
                                (8.2,'warning'),(7.0,'good'),(None,'no_data')):
            self.assertEqual(classify(value, PH),expected)

    def test_no_upper_limit(self):
        limits = dict(low_crit=3.0,low_warn=5.0,high_warn=None,high_crit=None,hysteresis=0.3)
        self.assertEqual(classify(20,Limits(**limits).model_dump()),'good')
        self.assertEqual(classify(3,limits),'critical')

    def test_order_and_hysteresis_validation(self):
        for changes in (dict(low_crit=7.0),dict(high_warn=6.8),dict(hysteresis=0),
                        dict(hysteresis=-1),dict(low_warn=True),dict(low_crit=float('inf'))):
            with self.assertRaises(ValidationError):
                Limits(**(PH | changes))

    def test_exact_recovery_margin(self):
        self.assertFalse(recovered(6.89,PH,'warn'))
        self.assertTrue(recovered(6.9,PH,'warn'))
        self.assertTrue(recovered(8.1,PH,'warn'))
        self.assertFalse(recovered(8.11,PH,'warn'))


class TestAlertWorker(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        env=patch.dict(os.environ, {'AQUA_DB_PATH':str(Path(temp.name)/'test.db')})
        env.start(); self.addCleanup(env.stop)
        migrate()
        self.token='local-rule-test-token'
        with connect() as db:
            db.execute('INSERT INTO farms VALUES (?,?,?)',(FARM,'Test farm',utc_now()))
            db.execute('INSERT INTO ponds VALUES (?,?,?,?)',(POND,FARM,'Test pond',utc_now()))
            db.execute('INSERT INTO devices (id,farm_id,pond_id,status,token_hash,created_at) VALUES (?,?,?,?,?,?)',
                       (DEVICE,FARM,POND,'active',token_hash(self.token),utc_now()))
        with patch('builtins.print'):
            provision_limits()
        self.client=TestClient(app); self.addCleanup(self.client.close)
        self.now=datetime.now(timezone.utc)-timedelta(seconds=10)
        self.base=self.now-timedelta(minutes=12)
        self.seq=0

    def reading(self,value=None,status='ok',minute=None,key='ph'):
        self.seq+=1
        return dict(boot_id=123,seq=self.seq,ts=format_utc(self.base+timedelta(minutes=self.seq if minute is None else minute)),
                    uptime_s=self.seq*60,interval_s=60,values={key:value},status={key:status},
                    cal_id=0,cal_overdue=[],outputs=[],flags=[])

    def upload(self,readings):
        res=self.client.post('/v1/device/readings',json={'device_id':DEVICE,'fw':'test','readings':readings},
                             headers={'Authorization':'Bearer '+self.token})
        self.assertEqual(res.status_code,200,res.text)
        return [r['result'] for r in res.json()['results']]

    def step(self,*values):
        self.assertEqual(self.upload([self.reading(v) for v in values]),['accepted']*len(values))
        self.assertEqual(process_pending(),len(values))

    def rows(self,table):
        with connect() as db:
            return [dict(r) for r in db.execute('SELECT * FROM '+table+' ORDER BY rowid')]

    def alert(self):
        rows=self.rows('alerts')
        self.assertEqual(len(rows),1)
        return rows[0]

    def test_warning_persistence(self):
        self.step(6.7,6.7)
        self.assertEqual(self.rows('alerts'),[])
        self.step(6.7)
        self.assertEqual(self.alert()['severity'],'warning')
        self.assertEqual(len(json.loads(self.alert()['trigger_readings_json'])),3)

    def test_good_resets_counter(self):
        self.step(6.7,6.7,7,6.7,6.7)
        self.assertEqual(self.rows('alerts'),[])
        self.step(6.7)
        self.assertEqual(self.alert()['state'],'open')

    def test_critical_persistence(self):
        self.step(6.4)
        self.assertEqual(self.rows('alerts'),[])
        self.step(6.4)
        self.assertEqual(self.alert()['severity'],'critical')

    def test_same_record_escalates(self):
        self.step(6.7,6.7,6.7)
        original=self.alert()['id']
        self.step(6.4,6.4)
        self.assertEqual(self.alert()['id'],original)
        self.assertEqual(self.alert()['severity'],'critical')
        self.assertEqual([r['detail'] for r in self.rows('alert_history')],['raised','escalated'])

    def test_near_limit_not_clear(self):
        self.step(6.7,6.7,6.7,6.85,6.85,6.85)
        self.assertEqual(self.alert()['state'],'open')
        self.step(6.9,6.9)
        self.assertEqual(self.alert()['state'],'open')
        self.step(6.9)
        self.assertEqual(self.alert()['state'],'cleared')

    def test_critical_downgrade_and_clear(self):
        self.step(6.7,6.7,6.7,6.4,6.4,6.7,6.7)
        self.assertEqual(self.alert()['severity'],'critical')
        self.step(6.7)
        self.assertEqual(self.alert()['severity'],'warning')
        self.step(7,7,7)
        self.assertEqual(self.alert()['state'],'cleared')
        self.assertEqual([r['detail'] for r in self.rows('alert_history')],
                          ['raised','escalated','downgraded','cleared'])

    def test_critical_direct_clear(self):
        self.step(6.4,6.4,7,7,7)
        self.assertEqual(self.alert()['state'],'cleared')
        self.assertEqual([r['detail'] for r in self.rows('alert_history')],['raised','cleared'])

    def test_downgrade_preserves_acknowledgement(self):
        self.step(6.4,6.4)
        with connect() as db:
            db.execute("UPDATE alerts SET state='acknowledged',acknowledged_by='test-user',acknowledged_at=?",(utc_now(),))
        self.step(6.7,6.7,6.7)
        self.assertEqual(self.alert()['state'],'acknowledged')
        self.assertEqual(self.alert()['severity'],'warning')
        self.step(6.4,6.4)
        self.assertEqual(self.alert()['state'],'open')
        self.assertIsNone(self.alert()['acknowledged_at'])

    def test_fault_preserves_limit_persistence(self):
        readings=[self.reading(6.7), self.reading(6.7),self.reading(None,'fault_disconnected'),self.reading(6.7)]
        self.upload(readings); process_pending()
        self.assertEqual(self.alert()['type'],'limit_breach')

    def test_fault_alert_and_recovery(self):
        self.upload([self.reading(None,'fault_no_response') for _ in range(2)]); process_pending()
        self.assertEqual(self.rows('alerts'),[])
        self.upload([self.reading(None,'fault_no_response')]); process_pending()
        self.assertEqual(self.alert()['type'],'sensor_fault')
        self.step(7,7,7)
        self.assertEqual(self.alert()['state'],'cleared')

    def test_sampling_gap_resets(self):
        self.step(6.7,6.7)
        self.upload([self.reading(6.7,minute=6)]); process_pending()
        self.assertEqual(self.rows('alerts'),[])

    def test_duplicate_upload_and_worker(self):
        body=sample_readings(100,now=self.now)['readings']
        self.assertEqual(self.upload(body),['accepted']*11)
        self.assertEqual(self.upload(body),['duplicate']*11)
        self.assertEqual(process_pending(),11)
        self.assertEqual(process_pending(),0)
        self.assertEqual(len(self.rows('rule_evaluations')),11)
        self.assertEqual(self.alert()['state'],'cleared')

    def test_historical_alert_does_not_clear_live(self):
        self.step(6.7,6.7,6.7)
        for v in (7,7,7):
            r=self.reading(v,minute=-20+self.seq)
            self.upload([r])
        process_pending()
        self.assertEqual(self.alert()['state'],'open')
        self.assertEqual(self.alert()['detected_late'],0)

    def test_historical_breach_separate_record(self):
        self.step(6.7,6.7,6.7)
        self.upload([self.reading(6.4,minute=-20),self.reading(6.4,minute=-19)])
        self.assertEqual(process_pending(),2)
        rows=self.rows('alerts')
        self.assertEqual([(r['severity'],r['detected_late'],r['notify_count']) for r in rows],
                         [('warning',0,0),('critical',1,0)])

    def test_unknown_timestamp_waits(self):
        row=self.reading(6.7)
        row['ts']=None; row['flags']=['time_unsynced']
        self.upload([row])
        self.assertEqual(process_pending(),0)
        self.assertEqual(len(self.rows('pending_rule_work')),1)

    def test_unconfigured_channel(self):
        self.upload([self.reading(99,key='turb_pct') for _ in range(3)])
        process_pending()
        self.assertEqual(self.rows('alerts'),[])
        self.assertEqual(json.loads(self.rows('rule_evaluations')[0]['outcome_json'])[0]['classification'],'unconfigured')

    def test_per_channel_counters(self):
        self.step(6.7,6.7)
        self.upload([self.reading(23,key='temp_c')]); process_pending()
        self.assertEqual(self.rows('alerts'),[])
        self.step(6.7)
        self.assertEqual(self.alert()['parameter'],'ph')

    def test_seed_does_not_overwrite(self):
        with connect() as db:
            db.execute("UPDATE pond_limits SET low_warn=6.9 WHERE parameter='ph'")
        with patch('builtins.print'):
            provision_limits()
        self.assertEqual(next(r for r in self.rows('pond_limits') if r['parameter']=='ph')['low_warn'],6.9)

    def test_transaction_rollback(self):
        self.upload([self.reading(6.7) for _ in range(3)])
        from backend.alert_rules import evaluate_reading
        calls=0
        def fail_after_one(db,r,now):
            nonlocal calls
            calls+=1
            if calls==2: raise RuntimeError('simulated crash')
            return evaluate_reading(db,r,now)
        with patch('backend.rule_worker.evaluate_reading',side_effect=fail_after_one):
            with self.assertRaises(RuntimeError):
                process_pending()
        self.assertEqual(len(self.rows('pending_rule_work')),3)
        self.assertEqual(self.rows('rule_evaluations'),[])
        self.assertEqual(self.rows('rule_counters'),[])
        self.assertEqual(process_pending(),3)
        self.assertEqual(self.alert()['state'],'open')
