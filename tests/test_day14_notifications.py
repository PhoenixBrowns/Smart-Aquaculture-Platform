import os
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from backend.main import app
from backend.database import connect
from backend.alert_admin import acknowledge, add_note, set_repeat
from backend.notifications import schedule_reminders, simulate_due
from backend.setup_demo import POND
from backend.time_anchors import parse_utc, format_utc
from experiments.day14_lifecycle_demo import Demo, seed


class TestNotificationLifecycle(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p=patch.dict(os.environ,{'AQUA_DB_PATH':str(Path(self.tmp.name)/'test.db')})
        p.start(); self.addCleanup(p.stop)
        with patch('builtins.print'):
            seed()
        self.client=TestClient(app); self.addCleanup(self.client.close)
        self.d=Demo(self.client)
        self.d.feed_many(0,[6.7]*3)
        self.id=self.d.alerts()[0]['id']

    def rows(self, table):
        with connect() as db:
            return [dict(r) for r in db.execute('SELECT * FROM '+table+' ORDER BY rowid')]

    def kinds(self):
        return [r['kind'] for r in self.rows('notification_outbox')]

    def send(self,minute,fail=False):
        return simulate_due(now=self.d.at(minute),fail=fail)

    def reminder(self,minute):
        return schedule_reminders(now=self.d.at(minute))

    def test_raised_is_planned_not_delivered(self):
        self.assertEqual(self.kinds(),['raised'])
        self.assertEqual(self.rows('notification_outbox')[0]['status'],'queued')
        self.assertEqual(self.d.alerts()[0]['notify_count'],0)
        self.assertEqual(self.rows('notification_attempts'),[])

    def test_simulated_delivery_once(self):
        self.assertEqual(len(self.send(2)),1)
        self.assertEqual(self.send(2),[])
        self.assertEqual(self.d.alerts()[0]['notify_count'],1)
        self.assertEqual(self.rows('notification_outbox')[0]['status'],'simulated_sent')
        self.assertEqual(len(self.rows('notification_attempts')),1)

    def test_ack_identity_and_history(self):
        self.send(2)
        self.assertTrue(acknowledge(self.id,'Phoenix',now=self.d.at(3)))
        self.assertFalse(acknowledge(self.id,'Other',now=self.d.at(4)))
        alert=self.d.alerts()[0]
        self.assertEqual((alert['state'],alert['acknowledged_by'],alert['acknowledged_at']),
                         ('acknowledged','Phoenix',self.d.at(3)))
        self.assertEqual(self.rows('alert_history')[-1]['actor'],'Phoenix')
        self.assertEqual(self.reminder(100),0)

    def test_ack_cancels_unsent(self):
        acknowledge(self.id,'Phoenix',now=self.d.at(3))
        self.assertEqual(self.send(4),[])
        self.assertEqual(self.rows('notification_outbox')[0]['status'],'cancelled')

    def test_ack_rejects_missing_or_cleared(self):
        self.d.feed_many(3,[7]*3)
        for aid in ('missing',self.id):
            with self.assertRaises(ValueError):
                acknowledge(aid,'Phoenix',now=self.d.at(6))

    def test_escalation_overrides_ack_and_suppression(self):
        self.send(2)
        acknowledge(self.id,'Phoenix',now=self.d.at(3))
        self.d.feed_many(4,[6.4]*2)
        self.assertEqual(self.kinds(),['raised','escalated'])
        self.assertEqual(self.send(5)[0]['kind'],'escalated')
        self.assertEqual(self.d.alerts()[0]['state'],'open')
        self.assertEqual(self.d.alerts()[0]['notify_count'],2)
        self.assertIsNone(self.d.alerts()[0]['acknowledged_by'])

    def test_acknowledged_downgrade_no_new_notice(self):
        self.send(2)
        self.d.feed_many(3,[6.4]*2); self.send(4)
        acknowledge(self.id,'Phoenix',now=self.d.at(5))
        self.d.feed_many(6,[6.7]*3)
        self.assertEqual(self.kinds(),['raised','escalated'])
        self.assertEqual(self.d.alerts()[0]['state'],'acknowledged')
        self.assertEqual(self.d.alerts()[0]['severity'],'warning')

    def test_recovery_only_after_simulated_success(self):
        self.send(2)
        self.d.feed_many(3,[7]*3)
        self.assertEqual(self.kinds(),['raised','recovery'])
        self.assertEqual(self.send(5)[0]['kind'],'recovery')
        self.assertEqual(self.d.alerts()[0]['notify_count'],1)

    def test_stale_unsent_warning_cancelled_on_clear(self):
        self.d.feed_many(3,[7]*3)
        self.assertEqual(self.kinds(),['raised'])
        self.assertEqual(self.rows('notification_outbox')[0]['status'],'cancelled')
        self.assertEqual(self.send(5),[])

    def test_reopen_at_exact_ten_minutes(self):
        self.send(2); self.d.feed_many(3,[7]*3); self.send(5)
        self.d.feed_many(13,[6.7]*3)
        self.assertEqual(len(self.d.alerts()),1)
        self.assertEqual(self.d.alerts()[0]['id'],self.id)
        self.assertEqual(self.d.alerts()[0]['reopen_count'],1)
        self.assertIsNone(self.d.alerts()[0]['cleared_at'])
        self.assertEqual(self.kinds(),['raised','recovery'])

    def test_reopen_after_ten_creates_new(self):
        self.d.feed_many(3,[7]*3)
        self.d.feed_many(14,[6.7]*3)
        self.assertEqual(len(self.d.alerts()),2)
        self.assertNotEqual(self.d.alerts()[1]['id'],self.id)

    def test_reopen_higher_severity_not_suppressed(self):
        self.send(2); self.d.feed_many(3,[7]*3); self.send(5)
        self.d.feed_many(6,[6.4]*2)
        self.assertEqual(self.kinds(),['raised','recovery','reopened'])
        self.assertEqual(self.send(7)[0]['severity'],'critical')

    def test_reopen_cancels_old_pending_recovery(self):
        self.send(2); self.d.feed_many(3,[7]*3)
        self.d.feed_many(6,[6.7]*3)
        self.assertEqual(self.rows('notification_outbox')[-1]['status'],'cancelled')

    def test_no_recovery_for_suppressed_reopen_cycle(self):
        self.send(2); self.d.feed_many(3,[7]*3); self.send(5)
        self.d.feed_many(6,[6.7]*3); self.d.feed_many(9,[7]*3)
        self.assertEqual(self.kinds(),['raised','recovery'])

    def test_reminder_boundary_and_maximum(self):
        self.send(2)
        self.assertEqual(self.reminder(31),0)
        for minute in (32,62,92):
            self.assertEqual(self.reminder(minute),1)
            self.assertEqual(self.reminder(minute),0)
            self.assertEqual(self.send(minute)[0]['kind'],'reminder')
        self.assertEqual(self.reminder(122),0)
        self.assertEqual(self.d.alerts()[0]['notify_count'],4)

    def test_custom_repeat_interval(self):
        self.send(2)
        set_repeat(POND,5)
        self.assertEqual(self.reminder(6),0)
        self.assertEqual(self.reminder(7),1)
        for minutes in (0,241,True,4.5):
            with self.assertRaises(ValueError):
                set_repeat(POND,minutes)

    def test_retry_schedule_and_terminal_failure(self):
        t=parse_utc(self.d.at(2))
        for attempt,seconds in enumerate((0,30,150,750),1):
            now=format_utc(t+timedelta(seconds=seconds))
            result=simulate_due(now=now,fail=True)
            self.assertEqual(result[0]['attempt'],attempt)
            self.assertEqual(simulate_due(now=now,fail=True),[])
        self.assertEqual(self.rows('notification_outbox')[0]['status'],'failed')
        self.assertEqual(len(self.rows('notification_attempts')),4)
        self.assertEqual(self.d.alerts()[0]['notify_count'],0)

    def test_retry_then_success(self):
        self.send(2,fail=True)
        self.assertEqual(self.send(2),[])
        self.assertEqual(self.send(3)[0]['attempt'],2)
        self.assertEqual(self.d.alerts()[0]['notify_count'],1)
        self.assertEqual([r['outcome'] for r in self.rows('notification_attempts')],
                         ['simulated_failure','simulated_success'])

    def test_notes_on_cleared_alert(self):
        self.d.feed_many(3,[7]*3)
        add_note(self.id,'Phoenix','Recovered',now=self.d.at(6))
        self.assertEqual(self.rows('alert_notes')[0]['text'],'Recovered')
        for text in ('','   ','x'*1001):
            with self.assertRaises(ValueError):
                add_note(self.id,'Phoenix',text)

    def test_historical_alert_never_queues_notice(self):
        # Out-of-order readings form a separate historical critical alert.
        self.d.feed_many(0,[6.4]*2)
        self.assertEqual(len(self.d.alerts()),2)
        self.assertEqual(self.kinds(),['raised'])

    def test_escalation_cancels_stale_unsent_warning(self):
        self.d.feed_many(3,[6.4]*2)
        notices=self.rows('notification_outbox')
        self.assertEqual([r['status'] for r in notices],['cancelled','queued'])
        self.assertEqual([r['kind'] for r in self.send(4)],['escalated'])

    def test_no_timer_reminder_while_attempt_is_pending(self):
        self.assertEqual(self.reminder(99),0)
        self.assertEqual(self.kinds(),['raised'])

    def test_atomic_notification_creation_on_failure(self):
        # Failed outbox insert must roll back the escalation and evaluation.
        with patch('backend.alert_rules.enqueue',side_effect=RuntimeError('simulated crash')):
            self.d.feed(3,6.4)
            with self.assertRaises(RuntimeError):
                self.d.feed(4,6.4)
        self.assertEqual(self.d.alerts()[0]['severity'],'warning')
        self.assertEqual(self.kinds(),['raised'])
        from backend.rule_worker import process_pending
        self.assertEqual(process_pending(now=self.d.at(4)),1)
        self.assertEqual(self.kinds(),['raised','escalated'])

    def test_reopen_reminder_uses_previous_notification_clock(self):
        self.send(2); self.d.feed_many(3,[7]*3); self.send(5)
        self.d.feed_many(6,[6.7]*3)
        self.assertEqual(self.reminder(31),0)
        self.assertEqual(self.reminder(32),1)
        self.assertEqual(self.send(32)[0]['kind'],'reminder')
