import copy
import json
import os
import tempfile
import unittest
from datetime import datetime,timedelta,timezone
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from backend.main import app
from backend.database import migrate,connect,utc_now
from backend.device_api import token_hash
from backend.setup_demo import FARM,POND,DEVICE
from backend.time_anchors import format_utc
from experiments.send_events import sample_events
from experiments.send_sync import sample_sync


class TestEvents(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env=patch.dict(os.environ,{'AQUA_DB_PATH':str(Path(tmp.name)/'test.db')})
        env.start(); self.addCleanup(env.stop)
        migrate()
        self.token='local-event-test-token'
        with connect() as db:
            db.execute('INSERT INTO farms VALUES (?,?,?)',(FARM,'Test farm',utc_now()))
            db.execute('INSERT INTO ponds VALUES (?,?,?,?)',(POND,FARM,'Test pond',utc_now()))
            db.execute('INSERT INTO devices (id,farm_id,pond_id,status,token_hash,created_at) VALUES (?,?,?,?,?,?)',
                       (DEVICE,FARM,POND,'active',token_hash(self.token),utc_now()))
        self.client=TestClient(app); self.addCleanup(self.client.close)
        self.payload=sample_events(12)

    def send(self,payload=None,token=None):
        return self.client.post('/v1/device/events',json=self.payload if payload is None else payload,
                                headers={'Authorization':'Bearer '+(self.token if token is None else token)})

    def rows(self):
        with connect() as db:
            return [dict(x) for x in db.execute('SELECT * FROM device_events ORDER BY id')]

    def count(self,table):
        with connect() as db:
            return db.execute('SELECT COUNT(*) FROM '+table).fetchone()[0]

    def sync(self,boot=12,anchor_utc=None,token=None,device_id=DEVICE):
        body=sample_sync(boot_id=boot)
        body['device_id']=device_id
        body['time_anchor']['anchor_utc']=anchor_utc or utc_now()
        r=self.client.post('/v1/device/sync',json=body,
                          headers={'Authorization':'Bearer '+(self.token if token is None else token)})
        self.assertEqual(r.status_code,200)
        return body['time_anchor']['anchor_utc']

    def reading(self,boot=12,seq=1):
        b={'device_id':DEVICE,'fw':'test','readings':[{
            'boot_id':boot,'seq':seq,'ts':None,'uptime_s':30,'interval_s':60,
            'values':{'ph':7.2},'status':{'ph':'ok'},'cal_id':0,
            'cal_overdue':[],'outputs':[],'flags':['time_unsynced']}]}
        r=self.client.post('/v1/device/readings',json=b,headers={'Authorization':'Bearer '+self.token})
        self.assertEqual(r.json()['results'][0]['result'],'accepted')

    def other_device(self):
        other='zzzzzzzzzzzz'
        with connect() as db:
            db.execute('INSERT INTO devices (id,farm_id,pond_id,status,token_hash,created_at) VALUES (?,?,?,?,?,?)',
                       (other,FARM,POND,'active',token_hash('second-token'),utc_now()))
        return other

    def test_two_events_accepted(self):
        r=self.send()
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.json()['results'],[{'event_id':'12-1','result':'accepted'},
                                             {'event_id':'12-2','result':'accepted'}])
        self.assertEqual(self.count('device_events'),2)
        self.assertEqual(self.count('pending_event_work'),2)

    def test_retry_no_duplicate_or_work(self):
        self.send()
        self.assertEqual([x['result'] for x in self.send().json()['results']],['duplicate','duplicate'])
        self.assertEqual(self.count('device_events'),2)
        self.assertEqual(self.count('pending_event_work'),2)

    def test_mixed_batch(self):
        self.send()
        self.payload['events'][1]['event_id']='12-3'
        self.assertEqual([x['result'] for x in self.send().json()['results']],['duplicate','accepted'])
        self.assertEqual(self.count('device_events'),3)

    def test_same_id_different_device(self):
        self.send()
        self.payload['device_id']=self.other_device()
        self.assertEqual(self.send(token='second-token').json()['results'][0]['result'],'accepted')
        self.assertEqual(self.count('device_events'),4)

    def test_duplicate_id_preserves_original(self):
        self.send()
        self.payload['events'][0]['data']['code']='fault_stuck'
        self.assertEqual(self.send().json()['results'][0]['result'],'duplicate')
        self.assertEqual(json.loads(self.rows()[0]['data_json'])['code'],'fault_disconnected')

    def test_batch_atomic_validation(self):
        self.payload['events'][1]['severity']='warning'
        self.assertEqual(self.send().status_code,400)
        self.assertEqual(self.count('device_events'),0)
        self.assertEqual(self.count('pending_event_work'),0)

    def test_identity_boot_mismatch(self):
        self.payload['events'][0]['event_id']='13-1'
        self.assertEqual(self.send().status_code,400)

    def test_invalid_counter_format(self):
        self.payload['events'][0]['event_id']='12-01'
        self.assertEqual(self.send().status_code,400)

    def test_wrong_token(self):
        self.assertEqual(self.send(token='wrong').status_code,401)
        self.assertEqual(self.count('device_events'),0)

    def test_wrong_device(self):
        self.payload['device_id']='zzzzzzzzzzzz'
        self.assertEqual(self.send().status_code,403)

    def test_disabled_device(self):
        with connect() as db:
            db.execute("UPDATE devices SET status='disabled'")
        self.assertEqual(self.send().status_code,403)

    def test_empty_and_too_many(self):
        for n in (0,51):
            self.payload['events']=sample_events(12)['events'][:1]*n
            self.assertEqual(self.send().status_code,400)

    def test_maximum_batch(self):
        event=self.payload['events'][0]
        self.payload['events']=[dict(event,event_id=f'12-{i}') for i in range(50)]
        self.assertEqual(self.send().status_code,200)
        self.assertEqual(self.count('device_events'),50)

    def test_invalid_type_data(self):
        for key,value in [('type','invalid'),('data',{'channel':'bad','code':'fault_range'}),
                          ('data',{'channel':'ph','code':'ok'}),('data',{})]:
            body=copy.deepcopy(self.payload)
            body['events'][0][key]=value
            self.assertEqual(self.send(body).status_code,400)

    def test_timestamp_validation(self):
        for ts in ('not a time','2026-01-01T00:00:00Z','2026-02-30T00:00:00.000Z'):
            body=copy.deepcopy(self.payload)
            body['events'][0]['ts']=ts
            self.assertEqual(self.send(body).status_code,400)

    def test_unknown_optional_fields(self):
        self.payload['extra']='ignored'
        self.payload['events'][0]['extra']=True
        self.payload['events'][0]['data']['extra']='ignored'
        self.assertEqual(self.send().status_code,200)
        self.assertNotIn('extra',json.loads(self.rows()[0]['data_json']))

    def test_auth_contact_does_not_change_reading(self):
        with connect() as db:
            db.execute("UPDATE devices SET last_reading_at='old'")
        self.send()
        with connect() as db:
            row=db.execute('SELECT last_seen_at,last_reading_at FROM devices').fetchone()
        self.assertIsNotNone(row['last_seen_at']); self.assertEqual(row['last_reading_at'],'old')

    def test_body_too_large(self):
        self.payload['padding']='x'*65536
        self.assertEqual(self.send().status_code,413)

    def test_unknown_time_without_anchor(self):
        self.payload['events'][0]['ts']=None
        self.send()
        row=self.rows()[0]
        self.assertIsNone(row['ts']); self.assertIsNone(row['original_ts'])
        self.assertEqual(row['ts_source'],'unknown'); self.assertIsNotNone(row['received_at'])

    def test_estimate_at_ingestion(self):
        anchor=self.sync()
        self.payload['events'][0]['ts']=None
        self.send()
        row=self.rows()[0]
        expected=format_utc(datetime.fromisoformat(anchor.replace('Z','+00:00'))-timedelta(seconds=30))
        self.assertEqual(row['ts'],expected); self.assertEqual(row['ts_source'],'estimated')
        self.assertIsNone(row['original_ts'])

    def test_later_anchor_repairs_unknown_only(self):
        self.payload['events'][0]['ts']=None
        self.send()
        second=self.rows()[1]
        self.sync(boot=13)
        self.assertIsNone(self.rows()[0]['ts'])
        self.sync()
        self.assertEqual(self.rows()[0]['ts_source'],'estimated')
        self.assertEqual(self.rows()[1]['ts'],second['ts'])
        self.assertEqual(self.rows()[1]['ts_source'],'device')
        self.assertEqual(self.count('pending_event_work'),2)

    def test_different_device_anchor_not_used(self):
        other=self.other_device()
        self.sync(token='second-token',device_id=other)
        self.payload['events'][0]['ts']=None
        self.send()
        self.assertEqual(self.rows()[0]['ts_source'],'unknown')

    def test_implausible_anchor_ignored(self):
        bad=format_utc(datetime.now(timezone.utc)+timedelta(hours=1))
        self.sync(anchor_utc=bad)
        self.assertEqual(self.count('device_time_anchors'),0)
        self.payload['events'][0]['ts']=None
        self.send(); self.assertIsNone(self.rows()[0]['ts'])

    def test_extreme_uptime_does_not_overflow(self):
        self.sync()
        self.payload['events'][0]['ts']=None
        self.payload['events'][0]['uptime_s']=9223372036854775807
        self.assertEqual(self.send().status_code,200)
        self.assertIsNone(self.rows()[0]['ts'])

    def test_readings_repaired_and_flags_preserved(self):
        self.reading()
        with connect() as db:
            self.assertIsNone(db.execute('SELECT ts FROM readings').fetchone()[0])
        self.sync()
        self.reading(seq=2)
        self.reading(boot=13)
        with connect() as db:
            rows=db.execute('SELECT ts,ts_source,flags_json FROM readings ORDER BY id').fetchall()
        self.assertEqual([r['ts_source'] for r in rows],['estimated','estimated','unknown'])
        self.assertEqual([json.loads(r['flags_json']) for r in rows],[['time_unsynced']]*3)

    def test_all_event_type_schemas(self):
        cases=[
            ('boot','info',{'reset_reason':'power_on','fw':'1','hw':'demo','self_test':[{'name':'clock','result':'pass'}]}),
            ('mode_change','info',{'from':'boot','to':'online','reason':'ready'}),
            ('channel_fault','warning',{'channel':'ph','code':'fault_range'}),
            ('channel_recovered','info',{'channel':'ph'}),
            ('calibration','info',{'channel':'ph','procedure':'two_point','accepted':True,'reason':None,'old_cal_id':0,'new_cal_id':1,
                                   'slope':1.0,'offset':0,'reference_values':[4,7],'temp_c':25}),
            ('output_change','info',{'output':1,'from':'off','to':'on','source':'cloud','disconnect_state':'unknown'}),
            ('aerator_no_load','error',{'output':1}),
            ('settings_applied','info',{'version':1}),
            ('settings_rejected','warning',{'version':2,'reason':'invalid settings'}),
            ('firmware','info',{'from_version':'1','to_version':'2','result':'installed'}),
            ('buffer_overflow','warning',{'lost':10}),
            ('network_outage','info',{'duration_s':60}),
            ('time_sync','info',{'offset_ms':-3000}),
            ('readings_rejected','warning',{'count':2,'first_code':'invalid_field'}),
            ('credential_rotated','info',{}),
        ]
        self.payload['events']=[{'event_id':f'12-{i}','boot_id':12,'uptime_s':60,'ts':utc_now(),
                                 'type':typ,'severity':severity,'data':data}
                                for i,(typ,severity,data) in enumerate(cases)]
        self.assertEqual(self.send().status_code,200)
        self.assertEqual(self.count('device_events'),15)
        self.assertEqual(json.loads(self.rows()[1]['data_json'])['from'],'boot')


if __name__=='__main__':
    unittest.main()
