"""Unit tests for the slot logic. Run: python -m unittest discover -s tests -v"""
import math
import unittest

from backend.scheduler import FULL_WAIT_MIN, KANT_DETOUR_MIN, STOPS, TRAFFIC_DELAY_MIN, State, priority_seats

NOW = 17 * 60 + 20  # 17:20, final whistle
HBF_STOPS = {s for s, v in STOPS.items() if v["dest"] == "Hbf"}
NOT_ACCESSIBLE = {s for s, v in STOPS.items() if not v["accessible"]}


class SchedulerTest(unittest.TestCase):
    def setUp(self):
        self.s = State()

    def test_ten_stops_with_coordinates(self):
        self.assertEqual(len(STOPS), 10)
        for v in STOPS.values():
            self.assertTrue(49.42 < v["lat"] < 49.45 and 7.76 < v["lon"] < 7.79)
        self.assertAlmostEqual(sum(v["share"] for v in STOPS.values()), 1.0, places=6)

    def test_train_gets_hbf_shuttle_in_time(self):
        r = self.s.assign_slot(train_time="18:12", now=NOW)
        self.assertEqual(r["status"], "train_ok")
        self.assertIn(r["stop"], HBF_STOPS)

    def test_train_too_early_is_flagged(self):
        r = self.s.assign_slot(train_time="17:25", now=NOW)
        self.assertEqual(r["status"], "train_risk")

    def test_reduced_mobility_gets_accessible_stop(self):
        for _ in range(30):
            r = self.s.assign_slot(reduced_mobility=True, now=NOW)
            self.assertEqual(r["status"], "priority")
            self.assertNotIn(r["stop"], NOT_ACCESSIBLE)

    def test_stay_bonus_departs_30_minutes_later(self):
        r = self.s.assign_slot(choice="stay", now=NOW)
        self.assertTrue(r["bonus"])
        self.assertGreaterEqual(r["departure"], "17:50")

    def test_walk_needs_no_seat(self):
        r = self.s.assign_slot(choice="walk", now=NOW)
        self.assertEqual(r["status"], "walk")
        self.assertNotIn("stop", r)

    def test_departure_leaves_time_to_walk_to_the_stop(self):
        r = self.s.assign_slot(now=NOW)
        h, m = map(int, r["departure"].split(":"))
        self.assertGreaterEqual(h * 60 + m, NOW + STOPS[r["stop"]]["walk"])

    def test_info_only_mode_gives_no_slot(self):
        self.s.info_only = True
        self.assertEqual(self.s.assign_slot(now=NOW)["status"], "info_only")

    def test_closed_stop_is_never_used(self):
        self.s.closed_stops.add("J")
        for _ in range(80):
            self.assertNotEqual(self.s.assign_slot(now=NOW).get("stop"), "J")

    def test_shuttle_is_never_overbooked(self):
        for _ in range(600):
            self.s.assign_slot(group_size=4, now=NOW)
        for (stop, _), (normal, prio) in self.s.booked.items():
            self.assertLessEqual(normal + prio, STOPS[stop]["seats"])
            self.assertLessEqual(prio, priority_seats(stop))

    # --- Overloaded stop (fans already queueing) -------------------------
    def test_overloaded_stop_is_avoided(self):
        self.s.set_count("J", waiting=1500)   # Hbf bus station packed
        for _ in range(30):
            self.assertNotEqual(self.s.assign_slot(now=NOW).get("stop"), "J")

    def test_queue_delays_departure_when_destination_is_forced(self):
        self.s.set_count("A", waiting=1800)   # ceil(1800 / 110) = 17 buses x 3 min = 51 min
        r = self.s.assign_slot(destination="P+R KL-Ost", now=NOW)
        self.assertEqual(r["stop"], "A")
        self.assertGreaterEqual(r["departure"], "18:11")

    def test_priority_fans_skip_the_queue(self):
        for s in HBF_STOPS:
            self.s.set_count(s, waiting=1500)
        r = self.s.assign_slot(train_time="18:12", now=NOW)
        self.assertIn(r["stop"], HBF_STOPS)
        self.assertEqual(r["status"], "train_ok")

    # --- Train time ------------------------------------------------------
    def test_invalid_train_time_is_ignored(self):
        r = self.s.assign_slot(train_time="25:99", now=NOW)
        self.assertNotIn(r["status"], ("train_ok", "train_risk"))

    def test_train_after_midnight(self):
        r = self.s.assign_slot(train_time="00:30", now=22 * 60 + 30)   # evening match
        self.assertEqual(r["status"], "train_ok")

    # --- Dashboard -------------------------------------------------------
    def test_crowded_stop_triggers_recommendation(self):
        self.s.set_count("A", waiting=1800)
        d = self.s.dashboard()
        self.assertEqual([x for x in d["stops"] if x["id"] == "A"][0]["level"], "red")
        self.assertTrue(d["recommendations"])

    def test_dashboard_actions_are_structured(self):
        self.s.set_count("A", waiting=1800)
        a = STOPS["A"]
        ok_people = a["seats"] * FULL_WAIT_MIN // a["headway"]   # people served within FULL_WAIT_MIN
        expected = math.ceil((1800 - ok_people) / a["seats"])
        actions = self.s.dashboard()["actions"]
        self.assertIn({"type": "extra_shuttles", "stop": "A", "count": expected}, actions)
        redirect = [a for a in actions if a["type"] == "redirect"][0]
        self.assertEqual(redirect["from"], "A")
        self.assertNotEqual(redirect["to"], "A")

    def test_reports_turn_a_stop_red(self):
        for _ in range(5):
            self.s.report_crowded("D")
        self.assertEqual([x for x in self.s.dashboard()["stops"] if x["id"] == "D"][0]["level"], "red")

    # --- Ported from Yann's tests on main (#2, #6, #7) ---------------------
    def test_kantstrasse_closed_adds_detour(self):
        normal_a, normal_b = self.s.travel_time("A"), self.s.travel_time("B")
        self.s.kantstrasse_closed = True
        self.assertEqual(self.s.travel_time("A"), normal_a + KANT_DETOUR_MIN)
        self.assertEqual(self.s.travel_time("B"), normal_b)   # B avoids Kantstrasse

    def test_group_gets_one_shared_departure(self):
        r = self.s.assign_slot(group_size=12, now=NOW)
        self.assertEqual(r["group_size"], 12)
        h, m = map(int, r["departure"].split(":"))
        normal, _ = self.s.booked[(r["stop"], h * 60 + m)]
        self.assertEqual(normal, 12)

    def test_priority_seats_are_kept_free_for_priority_fans(self):
        for _ in range(300):
            self.s.assign_slot(group_size=4, now=NOW)
        r = self.s.assign_slot(train_time="18:12", now=NOW)
        self.assertEqual(r["status"], "train_ok")

    def test_bus_lane_removes_traffic_delay(self):
        stuck = self.s.travel_time("A")
        self.s.bus_lane = True
        self.assertEqual(self.s.travel_time("A"), stuck - TRAFFIC_DELAY_MIN)

    def test_crowded_stop_recommends_bus_lane_until_active(self):
        self.s.set_count("A", waiting=1800)
        self.assertIn({"type": "bus_lane", "minutes": TRAFFIC_DELAY_MIN}, self.s.dashboard()["actions"])
        self.s.bus_lane = True
        self.assertFalse(any(a["type"] == "bus_lane" for a in self.s.dashboard()["actions"]))

    def test_dashboard_shows_bookings_per_stop(self):
        r = self.s.assign_slot(group_size=3, now=NOW)
        stop = [x for x in self.s.dashboard(NOW)["stops"] if x["id"] == r["stop"]][0]
        self.assertEqual(stop["booked"], 3)
        self.assertEqual(stop["next_departure"], r["departure"])
        later = [x for x in self.s.dashboard(NOW + 200)["stops"] if x["id"] == r["stop"]][0]
        self.assertEqual(later["booked"], 0)   # departed buses no longer count

    # --- What fans enter drives the stats ---------------------------------
    def test_every_choice_is_counted(self):
        self.s.assign_slot(choice="now", group_size=2, now=NOW)
        self.s.assign_slot(choice="stay", group_size=3, now=NOW)
        self.s.assign_slot(choice="walk", group_size=4, now=NOW)
        self.s.assign_slot(train_time="18:12", now=NOW)
        k = self.s.dashboard(NOW)["kpi"]
        self.assertEqual((k["now"], k["stay_bonus"], k["walk"], k["priority"]), (2, 3, 4, 1))
        self.assertEqual(k["requests"], 10)
        self.assertEqual(k["slots"], 6)   # everyone except the walkers got a seat

    def test_app_fan_waits_at_the_stop_until_the_bus_leaves(self):
        r = self.s.assign_slot(choice="now", group_size=5, now=NOW)
        h, m = map(int, r["departure"].split(":"))
        dep = h * 60 + m
        self.assertEqual(r["wait_from"], NOW)                                     # counted as soon as booked
        self.assertEqual(self.s.app_waiting(r["stop"], NOW - 1), 0)
        self.assertEqual(self.s.app_waiting(r["stop"], NOW), 5)                   # on the way / at the stop
        self.assertEqual(self.s.app_waiting(r["stop"], dep), 0)                  # bus has left
        stop = [x for x in self.s.dashboard(r["wait_from"])["stops"] if x["id"] == r["stop"]][0]
        self.assertEqual((stop["waiting"], stop["waiting_app"]), (5, 5))

    def test_stay_bonus_fans_wait_in_the_stadium_first(self):
        r = self.s.assign_slot(choice="stay", now=NOW)
        self.assertGreaterEqual(r["wait_from"], NOW + 30)
        self.assertEqual(self.s.dashboard(NOW + 5)["kpi"]["waiting_app"], 0)

    def test_many_app_fans_turn_a_stop_red(self):
        self.s.app_fans.append(("D", NOW, NOW + 60, 400))   # 400 people at Betzenberg (700/h)
        self.assertEqual(self.s.level("D", now=NOW + 1), "red")
        self.assertNotEqual(self.s.assign_slot(now=NOW + 1)["stop"], "D")   # next fans go elsewhere

    def test_dashboard_marks_kantstrasse_detour(self):
        self.s.kantstrasse_closed = True
        stops = {x["id"]: x for x in self.s.dashboard()["stops"]}
        self.assertTrue(stops["A"]["detour"])
        self.assertFalse(stops["B"]["detour"])   # B does not use the Kantstrasse


if __name__ == "__main__":
    unittest.main()
