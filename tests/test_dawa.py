# -*- coding: utf-8 -*-
"""Tests for dawa.py — run with: python -m unittest discover -s tests"""

import datetime as dt
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import dawa  # noqa: E402


def make_schedule():
    return {
        "settings": {"window_minutes": 90, "snooze_minutes": 10, "refill_alert_days": 5},
        "slots": {"breakfast": "08:30", "morning": "09:00", "lunch": "15:00", "dinner": "21:00"},
        "meds": [
            {"id": "a", "name": "دوا أ", "dose": "قرص", "slot": "breakfast",
             "pills_left": 10, "pills_per_dose": 1, "status": "active"},
            {"id": "b", "name": "دوا ب", "dose": "قرص", "times": ["09:00", "21:00"],
             "pills_left": 20, "pills_per_dose": 1, "status": "active"},
            {"id": "c", "name": "دوا ج", "dose": "قرص", "status": "substitute"},
        ],
    }


class TestTimes(unittest.TestCase):
    def test_parse_time(self):
        self.assertEqual(dawa._parse_time("08:30"), dt.time(8, 30))
        self.assertEqual(dawa._parse_time("0830"), dt.time(8, 30))
        with self.assertRaises(ValueError):
            dawa._parse_time("نص")

    def test_arabic_time(self):
        self.assertEqual(dawa.arabic_time("08:30"), "تمانية ونص الصبح")
        self.assertEqual(dawa.arabic_time("09:00"), "تسعة الصبح")
        self.assertEqual(dawa.arabic_time("21:00"), "تسعة بالليل")
        self.assertEqual(dawa.arabic_time("15:00"), "تلاتة بعد الضهر")

    def test_arabic_duration(self):
        self.assertEqual(dawa.arabic_duration(0), "دلوقتي")
        self.assertEqual(dawa.arabic_duration(1), "بعد دقيقة")
        self.assertEqual(dawa.arabic_duration(10), "بعد 10 دقيقة")
        self.assertEqual(dawa.arabic_duration(60), "بعد ساعة")
        self.assertEqual(dawa.arabic_duration(75), "بعد ساعة و15 دقيقة")


class TestOccurrences(unittest.TestCase):
    def test_occurrences_sorted_and_complete(self):
        schedule = make_schedule()
        occs = dawa.occurrences_for_date(schedule, dt.date(2026, 12, 5))
        self.assertEqual(len(occs), 3)  # a@08:30, b@09:00, b@21:00
        self.assertEqual([o.clock for o in occs], ["08:30", "09:00", "21:00"])

    def test_substitutes_never_occur(self):
        schedule = make_schedule()
        occs = dawa.occurrences_for_date(schedule, dt.date(2026, 12, 5))
        self.assertNotIn("c", {o.med_id for o in occs})


class TestDue(unittest.TestCase):
    def test_due_inside_window(self):
        schedule = make_schedule()
        state = {"doses": {}, "refill_alerts": {}}
        now = dt.datetime(2026, 12, 5, 8, 45)
        due = dawa.due_occurrences(schedule, state, now)
        self.assertEqual([o.med_id for o in due], ["a"])

    def test_not_due_before_time(self):
        schedule = make_schedule()
        state = {"doses": {}, "refill_alerts": {}}
        now = dt.datetime(2026, 12, 5, 8, 0)
        self.assertEqual(dawa.due_occurrences(schedule, state, now), [])

    def test_expired_after_window(self):
        schedule = make_schedule()
        state = {"doses": {}, "refill_alerts": {}}
        now = dt.datetime(2026, 12, 5, 10, 45)
        self.assertEqual(dawa.due_occurrences(schedule, state, now), [])

    def test_taken_not_due(self):
        schedule = make_schedule()
        occ = dawa.occurrences_for_date(schedule, dt.date(2026, 12, 5))[0]
        state = {"doses": {occ.key: {"status": "taken"}}, "refill_alerts": {}}
        now = dt.datetime(2026, 12, 5, 8, 45)
        self.assertEqual(dawa.due_occurrences(schedule, state, now), [])

    def test_snooze_blocks_until(self):
        schedule = make_schedule()
        occ = dawa.occurrences_for_date(schedule, dt.date(2026, 12, 5))[0]
        now = dt.datetime(2026, 12, 5, 8, 45)
        until = dawa.snooze_dose({"doses": {}, "refill_alerts": {}}, occ, 10, now)
        state = {"doses": {occ.key: {"status": "snoozed", "snooze_until": until.isoformat()}},
                 "refill_alerts": {}}
        self.assertEqual(dawa.due_occurrences(schedule, state, now + dt.timedelta(minutes=5)), [])
        self.assertEqual(len(dawa.due_occurrences(schedule, state, now + dt.timedelta(minutes=11))), 1)


class TestNext(unittest.TestCase):
    def test_next_occurrence(self):
        schedule = make_schedule()
        state = {"doses": {}, "refill_alerts": {}}
        now = dt.datetime(2026, 12, 5, 10, 0)
        occ = dawa.next_occurrence(schedule, state, now)
        self.assertEqual((occ.med_id, occ.clock), ("b", "21:00"))

    def test_next_rolls_to_tomorrow(self):
        schedule = make_schedule()
        state = {"doses": {}, "refill_alerts": {}}
        now = dt.datetime(2026, 12, 5, 22, 0)
        occ = dawa.next_occurrence(schedule, state, now)
        self.assertEqual(occ.when.date(), dt.date(2026, 12, 6))


class TestStock(unittest.TestCase):
    def test_days_left(self):
        schedule = make_schedule()
        med = schedule["meds"][1]  # twice a day, 20 tablets
        self.assertAlmostEqual(dawa.days_left(med, schedule["slots"]), 10.0)

    def test_mark_taken_decrements(self):
        schedule = make_schedule()
        state = {"doses": {}, "refill_alerts": {}}
        occ = dawa.occurrences_for_date(schedule, dt.date(2026, 12, 5))[1]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "schedule.json"
            dawa.save_schedule(schedule, path)
            dawa.mark_dose(schedule, state, occ, "taken", dt.datetime(2026, 12, 5, 9, 5))
        self.assertEqual(schedule["meds"][1]["pills_left"], 19)

    def test_refill_alert(self):
        schedule = make_schedule()
        schedule["meds"][1]["pills_left"] = 8  # 4 days left, alert window is 5
        alerts = dawa.refill_alerts(schedule, dt.date(2026, 12, 5))
        self.assertEqual([m["id"] for m, _, _ in alerts], ["b"])


class TestStore(unittest.TestCase):
    def test_state_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state.json"
            state = {"doses": {}, "refill_alerts": {}}
            dawa.save_state(state, path)
            self.assertTrue(path.exists())
            loaded = dawa.load_state(path)
            self.assertEqual(loaded["doses"], {})

    def test_schedule_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "schedule.json"
            schedule = make_schedule()
            dawa.save_schedule(schedule, path)
            loaded = dawa.load_schedule(path)
            self.assertEqual(len(loaded["meds"]), 3)
            self.assertEqual(loaded["slots"]["dinner"], "21:00")


class TestRealSchedule(unittest.TestCase):
    def test_repo_schedule_loads(self):
        path = Path(__file__).resolve().parent.parent / "schedule.json"
        if not path.exists():
            self.skipTest("schedule.json not present")
        schedule = dawa.load_schedule(path)
        occs = dawa.occurrences_for_date(schedule, dt.date(2026, 12, 5))
        self.assertGreaterEqual(len(occs), 10)
        for med in schedule["meds"]:
            if med.get("status") == "active":
                self.assertTrue(
                    dawa._normalise_times(med, schedule["slots"]),
                    "active medicine without a time: %s" % med.get("name"),
                )


if __name__ == "__main__":
    unittest.main()

class TestVersion(unittest.TestCase):
    def test_version_format(self):
        self.assertRegex(dawa.VERSION, r"^\d+\.\d+\.\d+$")

    def test_version_spoken_says_name_and_digits(self):
        text = dawa.version_spoken()
        self.assertIn(dawa.APP_NAME, text)
        self.assertIn("نقطة", text)
        for part in dawa.VERSION.split("."):
            self.assertIn(part, text)

    def test_version_answer_contains_version(self):
        self.assertIn(dawa.VERSION, dawa.version_answer())

    def test_parser_reports_version(self):
        parser = dawa.build_parser()
        with self.assertRaises(SystemExit) as ctx:
            parser.parse_args(["--version"])
        self.assertEqual(ctx.exception.code, 0)
