"""Unit tests for the slot logic. Run: python3 -m unittest discover -s tests -v"""
import unittest

from backend.scheduler import KANT_DETOUR_MIN, SEATS_PER_SHUTTLE, TRAFFIC_DELAY_MIN, State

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

    def test_long_queue_sends_fans_to_another_stop(self):
        self.s.set_count("C", waiting=600)
        self.assertNotEqual(self.s.assign_slot(now=NOW)["stop"], "C")

    def test_priority_fans_skip_the_queue(self):
        self.s.set_count("A", waiting=600)
        self.s.set_count("C", waiting=600)
        r = self.s.assign_slot(reduced_mobility=True, now=NOW)
        self.assertEqual(r["departure"], "17:00")

    def test_train_after_midnight_is_ok(self):
        r = self.s.assign_slot(train_time="00:15", now=23 * 60)
        self.assertEqual(r["status"], "train_ok")

    def test_invalid_train_time_is_ignored(self):
        r = self.s.assign_slot(train_time="25:99", now=NOW)
        self.assertEqual(r["status"], "now")

    def test_kantstrasse_closed_adds_detour(self):
        normal_a, normal_c = self.s.travel_time("A"), self.s.travel_time("C")
        self.s.kantstrasse_closed = True
        self.assertEqual(self.s.travel_time("A"), normal_a + KANT_DETOUR_MIN)
        self.assertEqual(self.s.travel_time("C"), normal_c)  # C avoids Kantstrasse

    def test_group_gets_one_shared_departure(self):
        r = self.s.assign_slot(group_size=12, now=NOW)
        self.assertEqual(r["group_size"], 12)
        normal, _ = self.s.booked[(r["stop"], NOW)]
        self.assertEqual(normal, 12)

    def test_priority_seats_are_kept_free_for_priority_fans(self):
        for _ in range(100):
            self.s.assign_slot(group_size=4, now=NOW)
        r = self.s.assign_slot(train_time="17:45", now=NOW)
        self.assertEqual(r["departure"], "17:00")
        self.assertEqual(r["status"], "train_ok")

    def test_bus_lane_removes_traffic_delay(self):
        stuck = self.s.travel_time("A")
        self.s.bus_lane = True
        self.assertEqual(self.s.travel_time("A"), stuck - TRAFFIC_DELAY_MIN)

    def test_crowded_stop_recommends_bus_lane_until_active(self):
        self.s.set_count("B", waiting=700)
        self.assertTrue(any("voie réservée" in r for r in self.s.dashboard()["recommendations"]))
        self.s.bus_lane = True
        self.assertFalse(any("voie réservée" in r for r in self.s.dashboard()["recommendations"]))


if __name__ == "__main__":
    unittest.main()
