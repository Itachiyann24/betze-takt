"""Admin login tests (temporary SQLite file). Run: python -m unittest discover -s tests -v"""
import tempfile
import time
import unittest
from pathlib import Path

from backend import auth, db

TEST_PASSWORD = "test-pass-123"   # test value only


class PasswordTest(unittest.TestCase):
    def test_hash_is_salted_and_verifies(self):
        h1, h2 = auth.hash_password(TEST_PASSWORD), auth.hash_password(TEST_PASSWORD)
        self.assertNotEqual(h1, h2)                 # random salt
        self.assertNotIn(TEST_PASSWORD, h1)         # never stored in clear
        self.assertTrue(auth.verify_password(TEST_PASSWORD, h1))
        self.assertFalse(auth.verify_password("wrong-pass", h1))
        self.assertFalse(auth.verify_password(TEST_PASSWORD, "garbage"))


class AccountTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "auth.db"
        db.init(self.path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_create_authenticate_delete(self):
        auth.create_admin("polizei", TEST_PASSWORD, self.path)
        self.assertEqual(auth.list_admins(self.path), ["polizei"])
        self.assertTrue(auth.authenticate("polizei", TEST_PASSWORD, self.path))
        self.assertFalse(auth.authenticate("polizei", "wrong-pass", self.path))
        self.assertFalse(auth.authenticate("nobody", TEST_PASSWORD, self.path))
        self.assertTrue(auth.delete_admin("polizei", self.path))
        self.assertFalse(auth.authenticate("polizei", TEST_PASSWORD, self.path))

    def test_short_password_is_refused(self):
        with self.assertRaises(ValueError):
            auth.create_admin("polizei", "short", self.path)

    def test_session_lifecycle_and_expiry(self):
        auth.create_admin("stadt", TEST_PASSWORD, self.path)
        token = auth.create_session("stadt", self.path)
        self.assertEqual(auth.session_user(token, self.path), "stadt")
        with db.connect(self.path) as con:   # token itself is never stored
            self.assertEqual(con.execute("SELECT COUNT(*) FROM sessions WHERE token_hash = ?", (token,)).fetchone()[0], 0)
        auth.delete_session(token, self.path)
        self.assertIsNone(auth.session_user(token, self.path))
        token = auth.create_session("stadt", self.path)
        with db.connect(self.path) as con:
            con.execute("UPDATE sessions SET expires_ts = ?", (time.time() - 1,))
        self.assertIsNone(auth.session_user(token, self.path))

    def test_new_password_logs_out_old_sessions(self):
        auth.create_admin("swk", TEST_PASSWORD, self.path)
        token = auth.create_session("swk", self.path)
        auth.create_admin("swk", "another-pass-456", self.path)
        self.assertIsNone(auth.session_user(token, self.path))


class LoginApiTest(unittest.TestCase):
    """The real API, pointed at a temporary database."""

    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient
        cls.tmp = tempfile.TemporaryDirectory()
        cls.old_db = db.DEFAULT_DB
        db.DEFAULT_DB = Path(cls.tmp.name) / "api.db"
        from backend import main
        cls.main = main
        main.POLICE_KEY = ""
        cls.old_login = main.LOGIN_REQUIRED
        main.LOGIN_REQUIRED = True   # these tests cover DASHBOARD_LOGIN=1
        cls.old_crowd = main.DEMO_CROWD
        main.DEMO_CROWD = False      # keep these API tests independent of the built-in crowd
        db.init()
        main.match_id = db.new_live_match(time.time(), main.clock.whistle_clock)   # a match in THIS test database
        db.init()
        auth.create_admin("polizei", TEST_PASSWORD)
        cls.client = TestClient(main.app)

    @classmethod
    def tearDownClass(cls):
        cls.main.LOGIN_REQUIRED = cls.old_login
        cls.main.DEMO_CROWD = cls.old_crowd
        db.DEFAULT_DB = cls.old_db
        cls.tmp.cleanup()

    def setUp(self):
        self.client.cookies.clear()
        self.main._login_fails.clear()

    def test_controls_need_login(self):
        self.assertEqual(self.client.post("/api/police", json={"info_only": True}).status_code, 401)
        self.assertEqual(self.client.post("/api/reset", json={}).status_code, 401)
        self.assertFalse(self.client.get("/api/me").json()["logged_in"])

    def test_login_then_controls_then_logout(self):
        r = self.client.post("/api/login", json={"username": "polizei", "password": TEST_PASSWORD})
        self.assertEqual(r.status_code, 200)
        cookie = r.headers["set-cookie"].lower()
        self.assertIn("httponly", cookie)
        self.assertIn("samesite=strict", cookie)
        self.assertEqual(self.client.get("/api/me").json()["username"], "polizei")
        self.assertEqual(self.client.post("/api/police", json={"bus_lane": True}).status_code, 200)
        events = self.client.get("/api/history").json()["events"]
        self.assertEqual(events[-1]["admin"], "polizei")
        self.client.post("/api/logout")
        self.assertEqual(self.client.post("/api/police", json={"bus_lane": False}).status_code, 401)

    def test_wrong_password_and_rate_limit(self):
        for _ in range(5):
            r = self.client.post("/api/login", json={"username": "polizei", "password": "wrong-pass"})
            self.assertEqual(r.status_code, 401)
        r = self.client.post("/api/login", json={"username": "polizei", "password": TEST_PASSWORD})
        self.assertEqual(r.status_code, 429)   # blocked even with the right password

    def test_qr_codes_point_to_public_address(self):
        urls = self.client.get("/api/qr-info").json()
        self.assertEqual(urls["fan"], self.main.PUBLIC_URL + "/")
        self.assertEqual(urls["dashboard"], self.main.PUBLIC_URL + "/dashboard")
        r = self.client.get("/qr/dashboard.png")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers["content-type"], "image/png")

    def test_fan_request_reaches_the_dashboard(self):
        slot = self.client.post("/api/slot", json={"group_size": 3, "choice": "stay"}).json()
        recent = self.client.get("/api/history").json()["recent_slots"][0]
        self.assertEqual((recent["status"], recent["stop_id"], recent["group_size"]), ("stay", slot["stop"], 3))
        stop = [s for s in self.client.get("/api/dashboard").json()["stops"] if s["id"] == slot["stop"]][0]
        self.assertGreaterEqual(stop["booked"], 3)
        self.assertIsNotNone(stop["next_departure"])

    def test_fan_choices_move_every_kpi(self):
        before = self.client.get("/api/dashboard").json()["kpi"]
        for body in ({"choice": "now", "group_size": 2}, {"choice": "stay"}, {"choice": "walk", "group_size": 3},
                     {"train_time": "23:59"}, {"reduced_mobility": True}):
            self.assertEqual(self.client.post("/api/slot", json=body).status_code, 200)
        self.client.post("/api/report", json={"stop": "A"}, headers={"X-Forwarded-For": "10.9.9.9"})
        k = self.client.get("/api/dashboard").json()["kpi"]
        diff = {key: k[key] - before[key] for key in ("requests", "now", "stay_bonus", "walk", "priority", "reports")}
        self.assertEqual(diff, {"requests": 8, "now": 2, "stay_bonus": 1, "walk": 3, "priority": 2, "reports": 1})

    def test_police_change_reaches_the_fan_page(self):
        self.client.post("/api/login", json={"username": "polizei", "password": TEST_PASSWORD})
        self.client.post("/api/police", json={"close_stop": "J", "info_only": True})
        d = self.client.get("/api/dashboard").json()   # the fan page reads the same endpoint
        self.assertTrue(d["police"]["info_only"])
        self.assertEqual([s for s in d["stops"] if s["id"] == "J"][0]["level"], "closed")
        self.assertEqual(self.client.post("/api/slot", json={}).json()["status"], "info_only")
        self.client.post("/api/police", json={"open_stop": "J", "info_only": False})

    def test_open_dashboard_without_login(self):
        """Default (no DASHBOARD_LOGIN): police use the dashboard without logging in."""
        self.main.LOGIN_REQUIRED = False
        try:
            me = self.client.get("/api/me").json()
            self.assertTrue(me["logged_in"])
            self.assertFalse(me["login_required"])
            self.assertEqual(self.client.post("/api/police", json={"bus_lane": True}).status_code, 200)
            self.assertEqual(self.client.get("/api/history").json()["events"][-1]["admin"], self.main.OPEN_USER)
            self.client.post("/api/police", json={"bus_lane": False})
        finally:
            self.main.LOGIN_REQUIRED = True

    def test_login_is_off_by_default(self):
        import os
        self.assertNotIn(os.environ.get("DASHBOARD_LOGIN", "").lower(), ("1", "true", "yes", "ja", "on"))
        self.assertFalse(self.old_login)   # value read from the environment when the API started

    def test_default_public_address_is_the_ngrok_domain(self):
        self.assertEqual(self.main.DEFAULT_PUBLIC_URL, "https://overshoot-saline-debtor.ngrok-free.dev")


if __name__ == "__main__":
    unittest.main()


class BuiltInCrowdTest(unittest.TestCase):
    """Without sensors (e.g. on Render) the API computes the crowd itself, on the shared demo clock."""

    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient
        cls.tmp = tempfile.TemporaryDirectory()
        cls.old_db = db.DEFAULT_DB
        db.DEFAULT_DB = Path(cls.tmp.name) / "crowd.db"
        from backend import main
        cls.main = main
        db.init()
        db.seed_simulations()
        cls.old = (main.DEMO_CROWD, main.LOGIN_REQUIRED, main.POLICE_KEY)
        main.DEMO_CROWD, main.LOGIN_REQUIRED, main.POLICE_KEY = True, False, ""
        cls.client = TestClient(main.app)

    @classmethod
    def tearDownClass(cls):
        cls.main.DEMO_CROWD, cls.main.LOGIN_REQUIRED, cls.main.POLICE_KEY = cls.old
        db.DEFAULT_DB = cls.old_db
        cls.tmp.cleanup()

    def setUp(self):
        self.client.post("/api/reset", json={})
        self.main._crowd["external_ts"] = 0.0
        self.main.clock.real_start -= 20 * 60   # jump to match minute 20 (speed x1)

    def test_numbers_appear_without_sensors(self):
        d = self.client.get("/api/dashboard").json()
        self.assertEqual(d["crowd_source"], "model")
        self.assertGreater(d["kpi"]["waiting"], 1000)
        self.assertTrue(any(s["level"] != "green" for s in d["stops"]))

    def test_graph_is_filled_for_minutes_nobody_watched(self):
        h = self.client.get("/api/history").json()
        self.assertGreaterEqual(len(h["live"]["minutes"]), 20)
        self.assertGreater(max(h["live"]["total"]), 1000)

    def test_closed_stop_empties_and_lane_lowers_the_queues(self):
        before = self.client.get("/api/dashboard").json()["kpi"]["waiting"]
        self.client.post("/api/police", json={"close_stop": "A"})
        a = [s for s in self.client.get("/api/dashboard").json()["stops"] if s["id"] == "A"][0]
        self.assertEqual(a["waiting"], 0)
        self.client.post("/api/police", json={"open_stop": "A", "bus_lane": True})
        self.main._crowd["mix_ts"] -= 60   # let the lane take full effect
        after = self.client.get("/api/dashboard").json()["kpi"]["waiting"]
        self.assertLess(after, before)
        self.client.post("/api/police", json={"bus_lane": False})

    def test_real_counts_take_over(self):
        self.client.post("/api/counts", json={"counts": [{"stop": s, "waiting": 7} for s in "ABCDEFGHIJ"]})
        d = self.client.get("/api/dashboard").json()
        self.assertEqual(d["crowd_source"], "counts")
        self.assertEqual(d["kpi"]["waiting"], 70)
