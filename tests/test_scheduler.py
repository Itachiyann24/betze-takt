"""Unit tests for the slot logic. Run: python3 -m unittest discover -s tests -v"""
import unittest

from backend.scheduler import SEATS_PER_SHUTTLE, State

NOW = 17 * 60  # 17:00, final whistle


class SchedulerTest(unittest.TestCase):
    def setUp(self):
        self.s = State()

    def test_train_gets_hbf_shuttle_in_time(self):
        r = self.s.assign_slot(train_time="17:45", now=NOW)
        self.assertEqual(r["status"], "train_ok")
        self.assertEqual(r["destination"], "Hbf")

    def test_train_too_early_is_flagged(self):
        r = self.s.assign_slot(train_time="17:05", now=NOW)
        self.assertEqual(r["status"], "train_risk")

    def test_reduced_mobility_gets_accessible_stop(self):
        r = self.s.assign_slot(reduced_mobility=True, now=NOW)
        self.assertEqual(r["status"], "priority")
        self.assertNotEqual(r["stop"], "B")  # stop B is not step-free

    def test_stay_bonus_departs_30_minutes_later(self):
        r = self.s.assign_slot(choice="stay", now=NOW)
        self.assertTrue(r["bonus"])
        self.assertGreaterEqual(r["departure"], "17:30")

    def test_walk_needs_no_seat(self):
        r = self.s.assign_slot(choice="walk", now=NOW)
        self.assertEqual(r["status"], "walk")
        self.assertNotIn("stop", r)

    def test_info_only_mode_gives_no_slot(self):
        self.s.info_only = True
        self.assertEqual(self.s.assign_slot(now=NOW)["status"], "info_only")

    def test_closed_stop_is_never_used(self):
        self.s.closed_stops.add("C")
        for _ in range(50):
            self.assertNotEqual(self.s.assign_slot(now=NOW).get("stop"), "C")

    def test_shuttle_is_never_overbooked(self):
        for _ in range(400):
            self.s.assign_slot(group_size=4, now=NOW)
        for normal, prio in self.s.booked.values():
            self.assertLessEqual(normal + prio, SEATS_PER_SHUTTLE)

    def test_crowded_stop_triggers_recommendation(self):
        self.s.set_count("B", waiting=700)
        d = self.s.dashboard()
        self.assertEqual([x for x in d["stops"] if x["id"] == "B"][0]["level"], "red")
        self.assertTrue(d["recommendations"])


if __name__ == "__main__":
    unittest.main()
