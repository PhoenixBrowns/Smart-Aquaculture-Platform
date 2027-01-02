"""Run a complete virtual-time alert lifecycle on an isolated temporary database."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import os
import tempfile
from unittest.mock import patch
from fastapi.testclient import TestClient
from backend.main import app
from backend.database import connect, migrate
from backend.setup_demo import FARM, POND, DEVICE
from backend.device_api import token_hash
from backend.setup_alert_demo import provision_limits
from backend.rule_worker import process_pending
from backend.alert_admin import acknowledge, add_note
from backend.notifications import schedule_reminders, simulate_due
from backend.time_anchors import format_utc

TOKEN='isolated-simulation-token'


class Demo:
    """Test-only clock; neither system time nor the user's saved database is changed."""
    def __init__(self, client):
        self.client=client
        self.start=datetime.now(timezone.utc).replace(microsecond=0)
        self.seq=0

    def at(self, minute):
        return format_utc(self.start+timedelta(minutes=minute))

    def feed(self, minute, ph):
        self.seq+=1
        now=self.start+timedelta(minutes=minute)

        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return now.astimezone(tz) if tz else now.replace(tzinfo=None)

        body={'device_id':DEVICE,'fw':'sim','readings':[{
            'boot_id':1,'seq':self.seq,'ts':self.at(minute),'uptime_s':minute*60,
            'interval_s':60,'values':{'ph':ph},'status':{'ph':'ok'},'cal_id':0,
            'cal_overdue':[],'outputs':[],'flags':[]}]}
        with patch('backend.device_api.datetime',Clock), patch('backend.device_api.utc_now',return_value=self.at(minute)):
            res=self.client.post('/v1/device/readings',json=body,headers={'Authorization':'Bearer '+TOKEN})
        assert res.status_code==200 and res.json()['results'][0]['result']=='accepted',res.text
        assert process_pending(now=self.at(minute))==1

    def alerts(self):
        with connect() as db:
            return [dict(row) for row in db.execute('SELECT * FROM alerts ORDER BY raised_at,id')]

    def send(self, minute, expected):
        schedule_reminders(now=self.at(minute))
        outcomes=simulate_due(now=self.at(minute))
        actual=[x['kind'] for x in outcomes]
        assert actual==expected,(actual,expected)
        print(f'T+{minute:03d} min | notifications: {", ".join(actual) or "none"} (simulated)')

    def feed_many(self, start, values):
        for offset,value in enumerate(values):
            self.feed(start+offset,value)


def seed():
    migrate()
    with connect() as db:
        db.execute('INSERT INTO farms VALUES (?,?,?)',(FARM,'Demo farm','2026-01-01T00:00:00.000Z'))
        db.execute('INSERT INTO ponds VALUES (?,?,?,?)',(POND,FARM,'Demo pond','2026-01-01T00:00:00.000Z'))
        db.execute('INSERT INTO devices (id,farm_id,pond_id,status,token_hash,created_at) VALUES (?,?,?,?,?,?)',
                   (DEVICE,FARM,POND,'active',token_hash(TOKEN),'2026-01-01T00:00:00.000Z'))
    provision_limits()


def main():
    with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,{'AQUA_DB_PATH':str(Path(tmp)/'day14.db')}):
        seed()
        with TestClient(app) as client:
            d=Demo(client)
            d.feed_many(0,[6.7]*3)
            aid=d.alerts()[0]['id']
            d.send(2,['raised'])
            assert acknowledge(aid,'Phoenix',now=d.at(3))
            add_note(aid,'Phoenix','Checking pond conditions.',now=d.at(3))
            print('T+003 min | Acknowledged by Phoenix')
            d.feed_many(4,[6.4]*2)
            assert d.alerts()[0]['state']=='open'
            d.send(5,['escalated'])
            d.feed_many(6,[6.7]*3)
            d.send(8,[])
            d.feed_many(9,[7.0]*3)
            d.send(11,['recovery'])
            d.feed_many(12,[6.7]*3)
            assert len(d.alerts())==1 and d.alerts()[0]['reopen_count']==1
            print('T+014 min | REOPENED: same alert ID')
            d.send(14,[])
            d.send(44,['reminder'])
            d.send(74,['reminder'])
            d.send(104,[])
            d.feed_many(105,[7.0]*3)
            d.send(107,['recovery'])
            d.feed_many(118,[6.7]*3)
            assert len(d.alerts())==2 and d.alerts()[1]['id']!=aid
            print('T+120 min | NEW alert ID (more than 10 minutes after clearing)')
            d.send(120,['raised'])
            with connect() as db:
                print('\nAlert records:',db.execute('SELECT COUNT(*) FROM alerts').fetchone()[0])
                print('First alert notification count:',d.alerts()[0]['notify_count'])
                print('First alert lifecycle:',', '.join(r['detail'] for r in db.execute(
                      'SELECT detail FROM alert_history WHERE alert_id=? ORDER BY id',(aid,))))
                print('Notes:',db.execute('SELECT COUNT(*) FROM alert_notes').fetchone()[0])
            print('PASS — simulation only; temporary database removed on exit.')


if __name__=='__main__':
    main()
