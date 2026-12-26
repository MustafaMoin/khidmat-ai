"""Defensive security tests: RBAC, IDOR, CSRF, Origin, XSS/SQLi, headers, concurrency, lockout, prod guards."""

from __future__ import annotations

import json
import os
import tempfile
import threading
import unittest
from datetime import timedelta
from unittest.mock import patch

from khidmat.api import ApiRouter
from khidmat.config import Settings, load_settings
from khidmat.db import Database
from khidmat.service import KhidmatService
from khidmat.validation import AppError, iso_utc, now_utc


class SecurityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "sec.db")
        self.settings = Settings(
            app_env="test",
            db_path=self.db_path,
            demo_mode=True,
            seed_demo_data=False,
            pbkdf2_iterations=100_000,
            rate_limit_max_attempts=20,
            account_lock_threshold=4,
            account_lock_seconds=120,
        )
        self.db = Database(self.db_path)
        self.db.init_and_migrate(self.settings)
        self.svc = KhidmatService(self.db, self.settings)
        self.router = ApiRouter(self.svc, self.settings)

    def tearDown(self):
        self.tmp.cleanup()

    def _login(self, name: str, pw: str = "Demo12345!", ip: str = "127.0.0.1") -> tuple[str, str]:
        st, hdrs, body = self.router.dispatch(
            "POST", "/api/login",
            {"content-type": "application/json", "host": "127.0.0.1:8000"},
            json.dumps({"name": name, "password": pw}).encode("utf-8"),
            ip,
        )
        self.assertEqual(st, 200)
        cookie = [v for k, v in hdrs if k.lower() == "set-cookie"][0].split(";")[0]
        csrf = json.loads(body.decode("utf-8"))["csrf_token"]
        return cookie, csrf

    def test_production_refuses_demo_mode(self):
        with patch.dict(os.environ, {"APP_ENV": "production", "DEMO_MODE": "1"}, clear=False):
            with self.assertRaises(RuntimeError):
                load_settings()

    def test_strict_csp_and_security_headers_no_unsafe_inline(self):
        st, hdrs, _ = self.router.dispatch("GET", "/", {"host": "127.0.0.1:8000"}, b"")
        self.assertEqual(st, 200)
        h = {k.lower(): v for k, v in hdrs}
        self.assertIn("content-security-policy", h)
        self.assertNotIn("unsafe-inline", h["content-security-policy"])
        self.assertEqual(h["x-frame-options"], "DENY")
        self.assertEqual(h["x-content-type-options"], "nosniff")
        self.assertEqual(h["referrer-policy"], "no-referrer")

    def test_csrf_and_origin_enforcement(self):
        cookie, csrf = self._login("beneficiary")
        # Cross-origin rejected.
        st_ori, _, _ = self.router.dispatch(
            "POST", "/api/requests",
            {"content-type": "application/json", "host": "127.0.0.1:8000", "origin": "https://evil.example", "cookie": cookie, "x-csrf-token": csrf},
            json.dumps({"description": "Meals", "area": "Korangi", "quantity": 2, "urgency": 1}).encode("utf-8"),
        )
        self.assertEqual(st_ori, 403)

        # Missing CSRF header with same-origin browser header rejected.
        st_miss, _, _ = self.router.dispatch(
            "POST", "/api/requests",
            {"content-type": "application/json", "host": "127.0.0.1:8000", "origin": "http://127.0.0.1:8000", "cookie": cookie},
            json.dumps({"description": "Meals", "area": "Korangi", "quantity": 2, "urgency": 1}).encode("utf-8"),
        )
        self.assertEqual(st_miss, 403)

        # Wrong CSRF token rejected.
        st_bad, _, _ = self.router.dispatch(
            "POST", "/api/requests",
            {"content-type": "application/json", "host": "127.0.0.1:8000", "cookie": cookie, "x-csrf-token": "wrong"},
            json.dumps({"description": "Meals", "area": "Korangi", "quantity": 2, "urgency": 1}).encode("utf-8"),
        )
        self.assertEqual(st_bad, 403)

    def test_logout_clears_cookie_and_revokes_session(self):
        cookie, csrf = self._login("donor")
        st, hdrs, _ = self.router.dispatch(
            "POST", "/api/logout",
            {"content-type": "application/json", "host": "127.0.0.1:8000", "cookie": cookie, "x-csrf-token": csrf},
            b"{}",
        )
        self.assertEqual(st, 200)
        sc = [v for k, v in hdrs if k.lower() == "set-cookie"][0]
        self.assertIn("Max-Age=0", sc)
        # Replaying revoked cookie must return 401.
        st_after, _, _ = self.router.dispatch("GET", "/api/data", {"cookie": cookie}, b"")
        self.assertEqual(st_after, 401)

    def test_account_lockout_on_repeated_failures(self):
        for i in range(3):
            st, _, _ = self.router.dispatch(
                "POST", "/api/login",
                {"content-type": "application/json", "host": "127.0.0.1:8000"},
                json.dumps({"name": "admin", "password": f"WrongPass!{i}"}).encode("utf-8"),
                "10.0.0.2",
            )
            self.assertEqual(st, 401)
        # 4th failure triggers lockout.
        st_lock, _, _ = self.router.dispatch(
            "POST", "/api/login",
            {"content-type": "application/json", "host": "127.0.0.1:8000"},
            json.dumps({"name": "admin", "password": "WrongPass!Final"}).encode("utf-8"),
            "10.0.0.2",
        )
        self.assertEqual(st_lock, 429)
        # Even the right password is rejected while locked.
        st_right, _, _ = self.router.dispatch(
            "POST", "/api/login",
            {"content-type": "application/json", "host": "127.0.0.1:8000"},
            json.dumps({"name": "admin", "password": "Demo12345!"}).encode("utf-8"),
            "10.0.0.2",
        )
        self.assertEqual(st_right, 429)

    def test_rbac_idor_sqli_path_traversal_and_expired_block(self):
        bc, bcsrf = self._login("beneficiary")
        dc, dcsrf = self._login("donor")
        ac, acsrf = self._login("admin")

        # Cross-role access blocked.
        self.assertEqual(self.router.dispatch("GET", "/api/matches", {"cookie": bc}, b"")[0], 403)
        self.assertEqual(self.router.dispatch("GET", "/api/audit/export", {"cookie": dc}, b"")[0], 403)

        # Path traversal blocked.
        self.assertEqual(self.router.dispatch("GET", "/../app.py", {"host": "127.0.0.1:8000"}, b"")[0], 404)
        self.assertEqual(self.router.dispatch("GET", "/%2e%2e/app.py", {"host": "127.0.0.1:8000"}, b"")[0], 404)

        # Transfer-Encoding rejected.
        st_te, _, _ = self.router.dispatch(
            "POST", "/api/requests",
            {"content-type": "application/json", "transfer-encoding": "chunked", "cookie": bc, "x-csrf-token": bcsrf},
            b"{}",
        )
        self.assertEqual(st_te, 400)

        # Oversized payload rejected (413).
        st_big, _, _ = self.router.dispatch(
            "POST", "/api/requests",
            {"content-type": "application/json", "cookie": bc, "x-csrf-token": bcsrf},
            b"{" + b"a" * (self.settings.max_body_bytes + 50) + b"}",
        )
        self.assertEqual(st_big, 413)

        # SQL injection payload stored safely as literal data (table intact).
        sqli = "'; DROP TABLE requests; --"
        st_sqli, _, body_sqli = self.router.dispatch(
            "POST", "/api/requests",
            {"content-type": "application/json", "cookie": bc, "x-csrf-token": bcsrf},
            json.dumps({"description": sqli, "area": "Saddar", "quantity": 3, "urgency": 1}).encode("utf-8"),
        )
        self.assertEqual(st_sqli, 200)
        rid = json.loads(body_sqli.decode())["id"]

        # Create another beneficiary; confirm IDOR edit blocked (404).
        st_r2, hdrs_r2, body_r2 = self.router.dispatch(
            "POST", "/api/register",
            {"content-type": "application/json"},
            json.dumps({"name": "ben_two", "display_name": "B2", "role": "beneficiary", "password": "Safe!Password9"}).encode("utf-8"),
        )
        self.assertEqual(st_r2, 201)
        c2 = [v for k, v in hdrs_r2 if k.lower() == "set-cookie"][0].split(";")[0]
        csrf2 = json.loads(body_r2.decode())["csrf_token"]
        st_idor, _, _ = self.router.dispatch(
            "PATCH", f"/api/requests/{rid}",
            {"content-type": "application/json", "cookie": c2, "x-csrf-token": csrf2},
            json.dumps({"action": "withdraw"}).encode("utf-8"),
        )
        self.assertEqual(st_idor, 404)

        # Expired donation creation rejected (400).
        st_exp, _, _ = self.router.dispatch(
            "POST", "/api/donations",
            {"content-type": "application/json", "cookie": dc, "x-csrf-token": dcsrf},
            json.dumps({
                "description": "Old food",
                "category": "cooked_meals",
                "area": "Saddar",
                "quantity": 5,
                "expires_at": iso_utc(now_utc() - timedelta(hours=1)),
            }).encode("utf-8"),
        )
        self.assertEqual(st_exp, 400)

        # Malformed cookie does not crash server.
        st_ck, _, _ = self.router.dispatch("GET", "/api/data", {"cookie": "sid=bad;;;\"broken="}, b"")
        self.assertEqual(st_ck, 401)

    def test_concurrent_allocation_prevents_over_allocation(self):
        # Set up 2 requests needing 6 meals each, and 1 donation with ONLY 6 meals total.
        ben_s = self.svc.login({"name": "beneficiary", "password": "Demo12345!"})
        don_s = self.svc.login({"name": "donor", "password": "Demo12345!"})
        adm_s = self.svc.login({"name": "admin", "password": "Demo12345!"})
        ben_ctx = self.svc.get_session(ben_s["session_token"])
        don_ctx = self.svc.get_session(don_s["session_token"])
        adm_ctx = self.svc.get_session(adm_s["session_token"])
        vol_id = self.svc.get_dashboard_data(adm_ctx)["volunteers"][0]["id"]

        r1 = self.svc.create_request(ben_ctx, {"description": "Household Alpha meals", "area": "Korangi", "quantity": 6, "urgency": 3})["id"]
        r2 = self.svc.create_request(ben_ctx, {"description": "Household Beta dinner", "area": "Korangi", "quantity": 6, "urgency": 3})["id"]
        d1 = self.svc.create_donation(don_ctx, {"description": "Single batch of 6 boxes", "area": "Korangi", "quantity": 6})["id"]

        barrier = threading.Barrier(2)
        outcomes = []
        lock = threading.Lock()

        def worker(req_id):
            barrier.wait()
            try:
                self.svc.allocate(adm_ctx, {"request": req_id, "donation": d1, "volunteer": vol_id, "quantity": 6, "reason": "Race test"})
                res = "ok"
            except AppError:
                res = "rejected"
            with lock:
                outcomes.append(res)

        t1 = threading.Thread(target=worker, args=(r1,))
        t2 = threading.Thread(target=worker, args=(r2,))
        t1.start(); t2.start(); t1.join(); t2.join()

        self.assertEqual(sorted(outcomes), ["ok", "rejected"])
        # Final donation quantity must be strictly 0 (never negative!).
        d_final = self.svc.get_dashboard_data(don_ctx)["donations"][0]
        self.assertEqual(d_final["quantity"], 0)
        self.assertEqual(d_final["status"], "Allocated")


if __name__ == "__main__":
    unittest.main()
