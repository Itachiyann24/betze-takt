"""Database and simulation tests (temporary SQLite file). Run: python -m unittest discover -s tests -v"""
import tempfile
import time
import unittest
from pathlib import Path

from backend import db
from simulation.crowd import simulate


class SimulationTest(unittest.TestCase):
    def test_betze_takt_reduces_waiting(self):
        ohne, mit = simulate(False)["summary"], simulate(True)["summary"]
        self.assertLess(mit["avg_wait_min"], ohne["avg_wait_min"])
        self.assertLess(mit["peak_waiting"], ohne["peak_waiting"])

    def test_bus_lane_reduces_waiting_further(self):
        mit, lane = simulate(True)["summary"], simulate(True, bus_lane=True)["summary"]
        self.assertLess(lane["avg_wait_min"], mit["avg_wait_min"])

    def test_queues_empty_before_the_last_swk_shuttle(self):
        # SWK: last shuttle 1 h 30 after the match -> reference must be (almost) empty by then
        self.assertLessEqual(simulate(False)["summary"]["cleared_minute"], 100)


class DatabaseTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "test.db"
        db.init(self.path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_schema_has_ten_stops(self):
        with db.connect(self.path) as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM stops").fetchone()[0], 10)

    def test_seed_and_history(self):
        db.seed_simulations(self.path)
        db.seed_simulations(self.path)   # second call must not duplicate
        mid = db.new_live_match(time.time(), "17:20", self.path)
        with db.connect(self.path) as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM matches WHERE kind='reference'").fetchone()[0], 1)
            con.executemany("INSERT INTO counts (match_id, ts, minute, stop_id, waiting, boardings) VALUES (?,?,?,?,?,?)",
                            [(mid, 0, 1.2, "A", 100, 5), (mid, 0, 1.8, "A", 140, 5), (mid, 0, 2.1, "B", 50, 0)])
            con.execute("INSERT INTO slots (match_id, ts, minute, status, stop_id, departure, group_size) "
                        "VALUES (?,?,?,?,?,?,?)", (mid, 0, 3, "stay", "A", "17:55", 4))
        h = db.history(mid, self.path)
        self.assertEqual(h["live"]["minutes"], [1, 2])
        self.assertEqual(h["live"]["stops"]["A"], [120, 120])   # minute 2: last known A value
        self.assertEqual(h["live"]["total"], [120, 170])
        self.assertEqual(h["slots"]["stay"], [4])
        self.assertGreater(max(h["reference"]["total"]), max(h["forecast"]["total"]))

    def test_history_includes_app_fans(self):
        mid = db.new_live_match(time.time(), "17:20", self.path)
        with db.connect(self.path) as con:
            con.execute("INSERT INTO slots (match_id, ts, minute, status, stop_id, departure, group_size, wait_from, wait_until) "
                        "VALUES (?,?,?,?,?,?,?,?,?)", (mid, 0, 0, "now", "B", "17:27", 6, 4, 7))
            con.execute("INSERT INTO counts (match_id, ts, minute, stop_id, waiting, boardings) VALUES (?,?,?,?,?,?)",
                        (mid, 0, 5.0, "B", 100, 0))
        h = db.history(mid, self.path, now_minute=9)
        self.assertEqual(h["live"]["minutes"], list(range(10)))
        self.assertEqual(h["live"]["app_total"], [0, 0, 0, 0, 6, 6, 6, 0, 0, 0])
        self.assertEqual(h["live"]["stops"]["B"], [0, 0, 0, 0, 6, 106, 106, 100, 100, 100])

    def test_rejects_invalid_group_size(self):
        import sqlite3
        with self.assertRaises(sqlite3.IntegrityError):
            with db.connect(self.path) as con:
                con.execute("INSERT INTO slots (ts, status, group_size) VALUES (0, 'now', 50)")


if __name__ == "__main__":
    unittest.main()
