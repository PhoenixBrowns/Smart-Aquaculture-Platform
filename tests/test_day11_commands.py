import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from backend.main import app
from backend.database import migrate, connect, utc_now
from backend.device_api import token_hash
from backend.setup_demo import FARM, POND, DEVICE
from backend.setup_sync_demo import provision_settings
from backend.commands import queue_aerator, cancel_queued, deliver_commands, inspect_commands, record_result
from experiments.send_sync import sample_sync
from experiments.simulate_commands import simulate


class TestCommands(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/'db.sqlite'
        env = patch.dict(os.environ,{'AQUA_DB_PATH':str(self.path)})
        env.start()
        self.addCleanup(env.stop)
        migrate()
        self.token='test-device-token'
        with connect() as db:
            db.execute('INSERT INTO farms VALUES (?,?,?)',(FARM,'Test',utc_now()))
            db.execute('INSERT INTO ponds VALUES (?,?,?,?)',(POND,FARM,'Test',utc_now()))
            db.execute('INSERT INTO devices (id,farm_id,pond_id,status,token_hash,created_at) VALUES (?,?,?,?,?,?)',
                       (DEVICE,FARM,POND,'active',token_hash(self.token),utc_now()))
        provision_settings()
        self.client=TestClient(app)
        self.addCleanup(self.client.close)

    def queue(self, mode='manual_on', now=None):
        return queue_aerator(DEVICE,{'output':1,'mode':mode,'duration_s':None if mode=='auto' else 900},now=now)

    def sync(self):
        r=self.client.post('/v1/device/sync',json=sample_sync(),headers={'Authorization':'Bearer '+self.token})
        self.assertEqual(r.status_code,200)
        return r.json()['commands']

    def result(self, status='done', **changes):
        result={'device_id':DEVICE,'status':status,'code':None if status=='done' else 'demo_reason',
                'message':'demo result','completed_at':utc_now(),'details':{'simulated':True}}
        result.update(changes)
        return result

    def report(self, command_id, result, token=None):
        return self.client.post('/v1/device/commands/'+command_id+'/result',json=result,
                                headers={'Authorization':'Bearer '+(self.token if token is None else token)})

    def item(self, command_id, now=None):
        return next(x for x in inspect_commands(DEVICE,now=now) if x['id']==command_id)

    def test_delivery_and_replay(self):
        cid=self.queue()
        self.assertEqual(self.item(cid)['state'],'queued')
        first=self.sync()
        self.assertEqual(first[0]['id'],cid)
        self.assertEqual(first,self.sync())
        row=self.item(cid)
        self.assertEqual(row['state'],'delivered')
        self.assertEqual([x['to_state'] for x in row['history']],['queued','delivered'])

    def test_done_and_identical_retry(self):
        cid=self.queue(); self.sync()
        result=self.result()
        self.assertEqual(self.report(cid,result).json(),{})
        self.assertEqual(self.report(cid,result).status_code,200)
        row=self.item(cid)
        self.assertEqual(row['state'],'done')
        self.assertEqual(len(row['reports']),1)
        self.assertEqual(self.sync(),[])

    def test_conflict_persisted_once(self):
        cid=self.queue(); self.sync()
        self.report(cid,self.result())
        conflict=self.result('failed')
        self.assertEqual(self.report(cid,conflict).status_code,409)
        self.assertEqual(self.report(cid,conflict).status_code,409)
        row=self.item(cid)
        self.assertEqual(row['state'],'done')
        self.assertEqual([x['disposition'] for x in row['reports']],['applied','conflict'])

    def test_supersede_only_queued(self):
        a=self.queue(); b=self.queue('manual_off')
        self.assertEqual(self.item(a)['state'],'cancelled')
        self.assertEqual(self.item(a)['superseded_by'],b)
        self.assertEqual([x['id'] for x in self.sync()],[b])
        c=self.queue('auto')
        self.assertEqual([x['id'] for x in self.sync()],[b,c])
        self.assertEqual(self.item(b)['state'],'delivered')

    def test_cancel_queued_only(self):
        a=self.queue()
        self.assertTrue(cancel_queued(DEVICE,a))
        self.assertEqual(self.sync(),[])
        b=self.queue(); self.sync()
        self.assertFalse(cancel_queued(DEVICE,b))

    def test_timeout_and_retry(self):
        t=datetime.now(timezone.utc)-timedelta(seconds=120)
        cid=self.queue(now=t)
        with connect() as db:
            db.execute('BEGIN IMMEDIATE')
            deliver_commands(db,DEVICE,t)
        self.assertEqual(self.item(cid,now=t+timedelta(seconds=89))['state'],'delivered')
        self.assertEqual(self.item(cid,now=t+timedelta(seconds=90))['state'],'unconfirmed')
        self.assertEqual(self.sync()[0]['id'],cid)
        self.assertEqual(self.report(cid,self.result()).status_code,200)
        self.assertEqual(self.item(cid)['state'],'done')

    def test_expired_not_sent(self):
        cid=self.queue(now=datetime.now(timezone.utc)-timedelta(minutes=10))
        self.assertEqual(self.sync(),[])
        self.assertEqual(self.item(cid)['state'],'expired')

    def test_late_result_preserves_terminal_state(self):
        t=datetime.now(timezone.utc)-timedelta(minutes=11)
        cid=self.queue(now=t)
        with connect() as db:
            db.execute('BEGIN IMMEDIATE')
            deliver_commands(db,DEVICE,t)
        result=self.result()
        self.assertEqual(self.report(cid,result).status_code,200)
        self.assertEqual(self.report(cid,result).status_code,200)
        row=self.item(cid)
        self.assertEqual(row['state'],'expired')
        self.assertEqual(row['reports'][0]['disposition'],'late')
        self.assertEqual(len(row['reports']),1)
        self.assertEqual(self.sync(),[])

    def test_late_conflict(self):
        cid=self.queue()
        cancel_queued(DEVICE,cid)
        self.assertEqual(self.report(cid,self.result()).status_code,200)
        self.assertEqual(self.report(cid,self.result('failed')).status_code,409)
        self.assertEqual(self.item(cid)['state'],'cancelled')

    def test_wrong_credentials_and_identity(self):
        cid=self.queue(); self.sync()
        self.assertEqual(self.report(cid,self.result(),token='wrong').status_code,401)
        self.assertEqual(self.report(cid,self.result(device_id='zzzzzzzzzzzz')).status_code,403)
        self.assertEqual(self.item(cid)['reports'],[])

    def test_cross_device_result_and_delivery(self):
        cid=self.queue()
        other='zzzzzzzzzzzz'
        with connect() as db:
            db.execute('INSERT INTO devices (id,farm_id,pond_id,status,token_hash,created_at) VALUES (?,?,?,?,?,?)',
                       (other,FARM,POND,'active',token_hash('second-token'),utc_now()))
        body=sample_sync(); body['device_id']=other
        received=self.client.post('/v1/device/sync',json=body,headers={'Authorization':'Bearer second-token'})
        self.assertEqual(received.json()['commands'],[])
        self.sync()
        self.assertEqual(self.report(cid,self.result(device_id=other),token='second-token').status_code,404)
        self.assertEqual(self.item(cid)['state'],'delivered')

    def test_unknown_command(self):
        self.assertEqual(self.report('missing',self.result()).status_code,404)

    def test_queued_result_rejected(self):
        cid=self.queue()
        self.assertEqual(self.report(cid,self.result()).status_code,400)
        self.assertEqual(self.item(cid)['reports'],[])

    def test_result_schema(self):
        cid=self.queue(); self.sync()
        self.assertEqual(self.report(cid,self.result('rejected',code=None)).status_code,400)
        self.assertEqual(self.report(cid,self.result(completed_at=None)).status_code,400)
        self.assertEqual(self.report(cid,self.result(completed_at='bad')).status_code,400)
        self.assertEqual(self.report(cid,self.result(completed_at=None,details={'boot_id':1,'uptime_s':5})).status_code,200)

    def test_rejected_and_failed(self):
        for status in ('rejected','failed','expired'):
            cid=self.queue(); self.sync()
            self.assertEqual(self.report(cid,self.result(status)).status_code,200)
            self.assertEqual(self.item(cid)['state'],status)

    def test_invalid_params(self):
        for params in ({'output':1,'mode':'manual_on','duration_s':59},
                       {'output':1,'mode':'auto','duration_s':100},
                       {'output':2,'mode':'auto','duration_s':None},
                       {'output':True,'mode':'auto','duration_s':None}):
            with self.assertRaises(ValueError):
                queue_aerator(DEVICE,params)

    def test_result_updates_seen_not_reading(self):
        cid=self.queue(); self.sync()
        with connect() as db:
            db.execute("UPDATE devices SET last_seen_at=NULL,last_reading_at='old' WHERE id=?",(DEVICE,))
        self.report(cid,self.result())
        with connect() as db:
            row=db.execute('SELECT last_seen_at,last_reading_at FROM devices WHERE id=?',(DEVICE,)).fetchone()
        self.assertIsNotNone(row['last_seen_at'])
        self.assertEqual(row['last_reading_at'],'old')

    def test_simulator_persistent_replay(self):
        cid=self.queue()
        cmd=self.sync()[0]
        p=self.path.with_name('sim.sqlite')
        first,applied=simulate(cmd,path=p)
        again,reapplied=simulate(cmd,path=p)
        self.assertTrue(applied)
        self.assertFalse(reapplied)
        self.assertEqual(first,again)
        with connect(p) as db:
            self.assertEqual(db.execute('SELECT SUM(effect_count) FROM simulated_results').fetchone()[0],1)

    def test_simulator_deadline_and_manual_expiry(self):
        t=datetime.now(timezone.utc).replace(microsecond=0)
        cid=self.queue(now=t)
        with connect() as db:
            db.execute('BEGIN IMMEDIATE')
            cmd=deliver_commands(db,DEVICE,t)[0]
        p=self.path.with_name('sim.sqlite')
        result,applied=simulate(cmd,path=p,now=t+timedelta(minutes=10))
        self.assertFalse(applied); self.assertEqual(result['status'],'expired')
        #a distinct command starts one second before its deadline and can have a longer manual duration
        cmd['id']='another'
        result,applied=simulate(cmd,path=p,now=t+timedelta(minutes=10,seconds=-1))
        self.assertTrue(applied)
        self.assertGreater(result['details']['mode_expires_at'],cmd['expires_at'])

    def test_simulated_safety_rejection(self):
        cid=self.queue(); cmd=self.sync()[0]
        result,effect=simulate(cmd,reject=True,path=self.path.with_name('sim.sqlite'))
        self.assertFalse(effect)
        self.assertEqual(result['status'],'rejected')
        self.assertEqual(self.report(cid,result).status_code,200)
        self.assertEqual(self.item(cid)['state'],'rejected')


if __name__=='__main__':
    unittest.main()
