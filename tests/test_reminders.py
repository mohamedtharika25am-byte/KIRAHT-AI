import datetime
import os
import sys
import unittest
from unittest.mock import patch

WORKSPACE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if WORKSPACE not in sys.path:
    sys.path.insert(0, WORKSPACE)

import reminder_tools


class TestRemindersAndAlarms(unittest.TestCase):
    def test_normalize_time_formats(self):
        self.assertEqual(reminder_tools.normalize_time_str("7:05 am"), "07:05")
        self.assertEqual(reminder_tools.normalize_time_str("9:30 pm"), "21:30")
        self.assertEqual(reminder_tools.normalize_time_str("18:45"), "18:45")
        self.assertIsNone(reminder_tools.normalize_time_str("25:99"))

    def test_alarm_due_stale_snooze_and_latest_actions(self):
        now = datetime.datetime.now()
        cur_hhmm = now.strftime("%H:%M")
        yesterday = (now - datetime.timedelta(days=1)).strftime("%Y-%m-%d")

        mem_store = {
            "prayer_times": {
                "fajr": {"name": "Fajr", "time": "05:00", "enabled": False, "last_triggered": ""},
            },
            "alarms": [
                {
                    "id": "alarm_test_1",
                    "title": "Wake Up",
                    "time": cur_hhmm,
                    "repeat": "daily",
                    "enabled": True,
                    "last_fired_date": None,
                    "snooze_until": "23:59",
                    "snooze_date": yesterday,
                }
            ],
            "custom_reminders": [],
            "settings": {"pre_prayer_minutes": 0, "default_snooze_minutes": 5},
            "last_triggered_id": "",
        }

        with patch("reminder_tools.load_reminders", side_effect=lambda: mem_store), \
             patch("reminder_tools.save_reminders", return_value=True):
            due = reminder_tools.check_due_reminders()
            self.assertEqual(len(due), 1)
            self.assertEqual(due[0]["id"], "alarm_test_1")

            ok_snz, msg_snz = reminder_tools.record_reminder_response("latest", "deny", snooze_minutes=5)
            self.assertTrue(ok_snz)
            self.assertIn("snoozed", msg_snz.lower())

            ok_acc, _ = reminder_tools.record_reminder_response("latest", "accept")
            self.assertTrue(ok_acc)

    def test_timer_intent(self):
        handled, kind, _, payload = reminder_tools.handle_reminder_intent("set timer for 3 minutes")
        self.assertTrue(handled)
        self.assertEqual(kind, "timer")
        self.assertTrue(payload.startswith("__TIMER__:180:"))


if __name__ == "__main__":
    unittest.main()
