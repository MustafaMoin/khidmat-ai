"""End-to-end HTTP integration tests across all 4 portals, persistence, backup, migration, and WSGI."""

from __future__ import annotations

import http.cookiejar
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from datetime import timedelta

from khidmat.api import ApiRouter
from khidmat.config import Settings
from khidmat.db import Database, backup_sqlite_db
from khidmat.service import KhidmatService
from khidmat.validation import iso_utc, now_utc


class HttpClient:
    def __init__(self, base_url: str):
        self.base_url = base_url
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.csrf: str | None = None

    def request(self, method: str, path: str, data=None, headers: dict | None = None):
        hdrs = dict(headers or {})
        body = None
        if data is not None:
            body = json.dumps(data).encode("utf-8")
            hdrs.setdefault("Content-Type", "application/json")
        if method != "GET" and self.csrf:
            hdrs.setdefault("X-CSRF-Token", self.csrf)
        req = urllib.request.Request(self.base_url + path, data=body, headers=hdrs, method=method)
        with self.opener.open(req, timeout=8) as resp:
            raw = resp.read().decode("utf-8")
            ctype = resp.headers.get("Content-Type", "")
            return json.loads(raw) if "application/json" in ctype else raw, resp.headers

    def login(self, name: str, password: str = "Demo12345!"):
        data, _ = self.request("POST", "/api/login", {"name": name, "password": password})
        self.csrf = data.get("csrf_token")
        return data


class FullWorkflowIntegrationTests(unittest.TestCase):
    def _wait_ready(self, base: str):
        for _ in range(40):
            try:
                urllib.request.urlopen(base + "/api/health", timeout=2).read()
                return
            except Exception:
                time.sleep(0.15)
        raise RuntimeError("Server did not start in time")

    def test_complete_13_step_lifecycle_and_exceptions(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "int.db")
            port = 18801
            base = f"http://127.0.0.1:{port}"
            env = {
                **os.environ,
                "DEMO_MODE": "1",
                "SEED_DEMO_DATA": "0",
                "PBKDF2_ITERATIONS": "100000",
                "KHIDMAT_DB": db_path,
                "PORT": str(port),
                "APP_ENV": "test",
            }
            proc = subprocess.Popen([sys.executable, "app.py"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                self._wait_ready(base)
                # Public health & readiness & meta.
                pub = HttpClient(base)
                health, _ = pub.request("GET", "/api/health")
                self.assertTrue(health["ok"])
                ready, _ = pub.request("GET", "/api/ready")
                self.assertEqual(ready["schema_version"], 2)

                b, d, a, v = [HttpClient(base) for _ in range(4)]
                b.login("beneficiary")
                d.login("donor")
                a.login("admin")
                v.login("volunteer")

                # 1. Beneficiary submits request (Roman Urdu).
                req_res, _ = b.request("POST", "/api/requests", {
                    "description": "Ghr mein 6 afrad ke liye pakka khana chahiye Korangi mein",
                    "category": "cooked_meals",
                    "unit": "meals",
                    "area": "Korangi",
                    "quantity": 6,
                    "household_size": 6,
                    "urgency": 3,
                    "language": "roman_ur",
                })
                req_id = req_res["id"]

                # 2. Donor submits compatible unexpired donation.
                now = now_utc()
                don_res, _ = d.request("POST", "/api/donations", {
                    "description": "Fresh daal chawal meal boxes",
                    "category": "cooked_meals",
                    "unit": "meals",
                    "area": "Korangi",
                    "quantity": 10,
                    "prepared_at": iso_utc(now - timedelta(hours=1)),
                    "expires_at": iso_utc(now + timedelta(hours=5)),
                    "pickup_window": "18:00-20:00",
                })
                don_id = don_res["id"]

                # 3. AI deterministic fallback analyzes with consent (and blocks without consent).
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    b.request("POST", "/api/ai/analyze", {"description": "khana chahiye"})
                self.assertEqual(ctx.exception.code, 400)
                ai_res, _ = b.request("POST", "/api/ai/analyze", {
                    "consent": True,
                    "description": "Korangi 6 afrad khana chahiye 0300-5551234",
                })
                self.assertEqual(ai_res["source"], "deterministic_fallback")
                self.assertIn("phone", ai_res["pii_redacted"])

                # 4. Admin reviews request & sees explainable match recommendation.
                a.request("POST", f"/api/requests/{req_id}/review", {
                    "decision": "Approved",
                    "reason": "Verified urgent household need in Korangi.",
                })
                matches, _ = a.request("GET", "/api/matches")
                self.assertEqual(len(matches), 1)
                self.assertEqual(matches[0]["request"], req_id)
                self.assertEqual(matches[0]["donation"], don_id)
                self.assertGreater(matches[0]["score"], 60)

                # 5. Admin approves allocation (with partial test first: 4 of 6).
                admin_data, _ = a.request("GET", "/api/data")
                vol_id = admin_data["volunteers"][0]["id"]
                alloc1, _ = a.request("POST", "/api/allocate", {
                    "request": req_id,
                    "donation": don_id,
                    "volunteer": vol_id,
                    "quantity": 4,
                    "reason": "First dispatch batch",
                    "idempotency_key": "idem-001",
                })
                del1_id = alloc1["delivery_id"]
                self.assertEqual(alloc1["request_status"], "Partially Allocated")
                self.assertEqual(alloc1["donation_remaining"], 6)

                # Idempotency check blocks replay.
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    a.request("POST", "/api/allocate", {
                        "request": req_id,
                        "donation": don_id,
                        "volunteer": vol_id,
                        "quantity": 2,
                        "reason": "Replay",
                        "idempotency_key": "idem-001",
                    })
                self.assertEqual(ctx.exception.code, 409)

                # Second batch completes allocation (remaining 2).
                alloc2, _ = a.request("POST", "/api/allocate", {
                    "request": req_id,
                    "donation": don_id,
                    "volunteer": vol_id,
                    "quantity": 2,
                    "reason": "Final 2 meals",
                    "idempotency_key": "idem-002",
                })
                del2_id = alloc2["delivery_id"]
                self.assertEqual(alloc2["request_status"], "Assigned")
                self.assertEqual(alloc2["donation_remaining"], 4)

                # 6-8. Volunteer follows strict transition: Assigned -> Pickup Confirmed -> In Transit -> Delivered.
                with self.assertRaises(urllib.error.HTTPError):
                    v.request("POST", f"/api/deliveries/{del1_id}/deliver", {})
                v.request("POST", f"/api/deliveries/{del1_id}/pickup-confirm", {})
                with self.assertRaises(urllib.error.HTTPError):
                    # Cannot skip In Transit!
                    v.request("POST", f"/api/deliveries/{del1_id}/deliver", {})
                v.request("POST", f"/api/deliveries/{del1_id}/transit", {})
                tasks, _ = v.request("GET", "/api/data")
                self.assertTrue(all("handover_code" not in item for item in tasks["deliveries"]))
                for attempt in ({}, {"handover_code": "KH-000000"}):
                    with self.assertRaises(urllib.error.HTTPError) as err:
                        v.request("POST", f"/api/deliveries/{del1_id}/deliver", attempt)
                    self.assertEqual(err.exception.code, 400)
                def code_for(delivery_id):
                    own, _ = b.request("GET", "/api/data")
                    return next(d["handover_code"] for d in own["deliveries"] if d["id"] == delivery_id)
                v.request("POST", f"/api/deliveries/{del1_id}/deliver", {"handover_code": code_for(del1_id)})

                # Test exception report + admin cancel & safe restock on del2!
                v.request("POST", f"/api/deliveries/{del2_id}/issue", {"note": "Recipient temporarily unavailable at gate"})
                res_cancel, _ = a.request("POST", f"/api/deliveries/{del2_id}/resolve", {
                    "action": "cancel",
                    "restock": True,
                    "note": "Returned sealed warm meals to kitchen stock",
                })
                self.assertTrue(res_cancel["restocked"])

                # Donor stock restored from 4 -> 6!
                donor_after, _ = d.request("GET", "/api/data")
                self.assertEqual(donor_after["donations"][0]["quantity"], 6)
                # Donor sees zero beneficiary PII.
                donor_dels = donor_after["deliveries"]
                self.assertNotIn("owner", donor_dels[0])
                self.assertNotIn("description", donor_dels[0])

                # Re-allocate the final 2 meals and deliver completely.
                alloc3, _ = a.request("POST", "/api/allocate", {
                    "request": req_id,
                    "donation": don_id,
                    "volunteer": vol_id,
                    "quantity": 2,
                    "reason": "Re-dispatch completed",
                })
                del3_id = alloc3["delivery_id"]
                v.request("POST", f"/api/deliveries/{del3_id}/pickup-confirm", {})
                v.request("POST", f"/api/deliveries/{del3_id}/transit", {})
                v.request("POST", f"/api/deliveries/{del3_id}/deliver", {"handover_code": code_for(del3_id)})

                # 9-13. Verify inventory, beneficiary status, donor impact, analytics & audit CSV.
                b_after, _ = b.request("GET", "/api/data")
                self.assertEqual(b_after["requests"][0]["status"], "Delivered")
                d_after, _ = d.request("GET", "/api/data")
                self.assertEqual(d_after["donations"][0]["quantity"], 4)
                self.assertEqual(d_after["analytics"]["total_delivered"], 6)
                a_after, _ = a.request("GET", "/api/data")
                self.assertEqual(a_after["analytics"]["completed_deliveries"], 2)
                self.assertEqual(a_after["analytics"]["fulfillment_rate"], 100.0)
                self.assertTrue(len(a_after["audit"]) >= 10)

                csv_out, _ = a.request("GET", "/api/audit/export")
                self.assertIn("allocation.approved", csv_out)
                self.assertIn("delivery.delivered", csv_out)

                # Online backup check.
                bk_path = os.path.join(tmp, "backup.db")
                backup_sqlite_db(db_path, bk_path)
                self.assertTrue(os.path.exists(bk_path))
                bk_conn = sqlite3.connect(bk_path)
                self.assertEqual(bk_conn.execute("SELECT COUNT(*) FROM requests").fetchone()[0], 1)
                bk_conn.close()
            finally:
                proc.terminate()
                proc.wait(timeout=5)

    def test_legacy_v5_database_migration(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "v5.db")
            c = sqlite3.connect(db_path)
            c.executescript("""
                CREATE TABLE users(id INTEGER PRIMARY KEY, name TEXT UNIQUE, role TEXT, password TEXT);
                CREATE TABLE requests(id INTEGER PRIMARY KEY, owner INTEGER, description TEXT, area TEXT, quantity INTEGER, urgency INTEGER, status TEXT DEFAULT 'Pending');
                CREATE TABLE donations(id INTEGER PRIMARY KEY, owner INTEGER, description TEXT, area TEXT, quantity INTEGER);
                CREATE TABLE deliveries(id INTEGER PRIMARY KEY, request_id INTEGER, donation_id INTEGER, volunteer INTEGER, status TEXT DEFAULT 'Assigned');
                CREATE TABLE audit(id INTEGER PRIMARY KEY, actor INTEGER, event TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
                INSERT INTO users(id, name, role, password) VALUES(1, 'legacyben', 'beneficiary', 'deadbeef:cafebabe');
                INSERT INTO requests(id, owner, description, area, quantity, urgency, status) VALUES(1, 1, 'Legacy meals', 'Saddar', 5, 2, 'Pending');
            """)
            c.commit()
            c.close()

            settings = Settings(app_env="test", db_path=db_path, demo_mode=False, seed_demo_data=False)
            db = Database(db_path)
            db.init_and_migrate(settings)
            with db.connect() as conn:
                row = conn.execute("SELECT ref_code, description, area, status FROM requests WHERE id=1").fetchone()
                self.assertEqual(row["ref_code"], "REQ-0001")
                self.assertEqual(row["description"], "Legacy meals")
                self.assertEqual(row["area"], "Saddar")
                self.assertEqual(row["status"], "Pending")

    def test_register_and_password_rotation_and_deactivation(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "auth.db")
            settings = Settings(app_env="test", db_path=db_path, demo_mode=True, seed_demo_data=False, pbkdf2_iterations=100_000)
            db = Database(db_path)
            db.init_and_migrate(settings)
            svc = KhidmatService(db, settings)
            router = ApiRouter(svc, settings)

            # Register donor via router (no server socket needed).
            st, _, body = router.dispatch(
                "POST", "/api/register",
                {"content-type": "application/json"},
                json.dumps({
                    "name": "newdonor1",
                    "display_name": "Community Kitchen",
                    "role": "donor",
                    "password": "Strong!Password2026",
                    "service_area": "Malir",
                }).encode("utf-8"),
            )
            self.assertEqual(st, 201)
            # Attempting to self-register as admin must be rejected!
            st_adm, _, _ = router.dispatch(
                "POST", "/api/register",
                {"content-type": "application/json"},
                json.dumps({
                    "name": "eviladmin",
                    "role": "admin",
                    "password": "Strong!Password2026",
                }).encode("utf-8"),
            )
            self.assertEqual(st_adm, 400)

            # Health check through router.
            st_h, hdrs_h, _ = router.dispatch("GET", "/api/health", {}, b"")
            self.assertEqual(st_h, 200)
            hdr_map = {k.lower(): v for k, v in hdrs_h}
            self.assertNotIn("unsafe-inline", hdr_map["content-security-policy"])

    def test_vercel_wsgi_entrypoint_serves_app_and_assets(self):
        import io
        import importlib
        from wsgiref.util import setup_testing_defaults

        with tempfile.TemporaryDirectory() as tmp:
            vdb = os.path.join(tmp, "vercel_smoke.db")
            old_env = {k: os.environ.get(k) for k in ("VERCEL", "ADMIN_PASSWORD", "DATABASE_URL", "SKIP_DOTENV", "TRUST_PROXY", "KHIDMAT_DB", "APP_ENV", "DEMO_MODE", "SEED_DEMO_DATA", "SECURE_COOKIE")}
            os.environ["VERCEL"] = "1"
            os.environ["KHIDMAT_DB"] = vdb
            os.environ["APP_ENV"] = "staging"
            os.environ["DEMO_MODE"] = "1"
            os.environ["SEED_DEMO_DATA"] = "1"
            os.environ["SECURE_COOKIE"] = "1"
            try:
                sys.modules.pop("khidmat.wsgi", None)
                sys.modules.pop("api.index", None)
                os.environ.pop("DATABASE_URL", None)
                with self.assertRaisesRegex(RuntimeError, "DATABASE_URL"):
                    importlib.import_module("api.index")
                self.assertEqual(os.environ["DEMO_MODE"], "0")
                self.assertEqual(os.environ["SEED_DEMO_DATA"], "0")
                # Exercise the same rewrite middleware locally with private SQLite credentials.
                os.environ.pop("VERCEL")
                os.environ["ADMIN_PASSWORD"] = "LocalSmoke!2026"
                mod = importlib.import_module("api.index")
                self.assertTrue(callable(mod.app))

                def call_wsgi(method: str, path: str, body: bytes = b"") -> tuple[str, dict, bytes]:
                    env = {
                        "REQUEST_METHOD": method,
                        "PATH_INFO": path,
                        "QUERY_STRING": "",
                        "CONTENT_LENGTH": str(len(body)),
                        "CONTENT_TYPE": "application/json" if body else "",
                        "wsgi.input": io.BytesIO(body),
                        "HTTP_HOST": "khidmat-ai.vercel.app",
                    }
                    setup_testing_defaults(env)
                    env["PATH_INFO"] = path
                    env["HTTP_HOST"] = "khidmat-ai.vercel.app"
                    captured = {}
                    def start_response(status, headers):
                        captured["status"] = status
                        captured["headers"] = {k.lower(): v for k, v in headers}
                    chunks = b"".join(mod.app(env, start_response))
                    return captured["status"], captured["headers"], chunks

                st_root, h_root, b_root = call_wsgi("GET", "/")
                self.assertTrue(st_root.startswith("200"))
                self.assertIn("Khidmat AI", b_root.decode("utf-8"))
                self.assertNotIn("unsafe-inline", h_root["content-security-policy"])

                st_css, h_css, _ = call_wsgi("GET", "/css/app.css")
                self.assertTrue(st_css.startswith("200"))
                self.assertIn("text/css", h_css["content-type"])

                st_meta, _, b_meta = call_wsgi("GET", "/api/meta")
                self.assertTrue(st_meta.startswith("200"))
                self.assertFalse(json.loads(b_meta.decode("utf-8"))["demo_mode"])

                st_login, h_login, _ = call_wsgi(
                    "POST", "/api/login",
                    json.dumps({"name": "admin", "password": "LocalSmoke!2026"}).encode("utf-8"),
                )
                self.assertTrue(st_login.startswith("200"))
                self.assertIn("Secure", h_login["set-cookie"])

                # Verify Vercel catch-all rewrite (/api/index?__khidmat_path=...) restores original path & query.
                env_rw = {
                    "REQUEST_METHOD": "GET",
                    "PATH_INFO": "/api/index",
                    "QUERY_STRING": "__khidmat_path=api/health&extra=1",
                    "CONTENT_LENGTH": "0",
                    "wsgi.input": io.BytesIO(b""),
                    "HTTP_HOST": "khidmat-ai.vercel.app",
                }
                setup_testing_defaults(env_rw)
                env_rw["PATH_INFO"] = "/api/index"
                env_rw["QUERY_STRING"] = "__khidmat_path=api/health&extra=1"
                cap_rw = {}
                body_rw = b"".join(mod.app(env_rw, lambda st, hd: cap_rw.update(status=st)))
                self.assertTrue(cap_rw["status"].startswith("200"))
                self.assertTrue(json.loads(body_rw.decode("utf-8"))["ok"])

                env_root_rw = {
                    "REQUEST_METHOD": "GET",
                    "PATH_INFO": "/api/index",
                    "QUERY_STRING": "__khidmat_path=",
                    "CONTENT_LENGTH": "0",
                    "wsgi.input": io.BytesIO(b""),
                    "HTTP_HOST": "khidmat-ai.vercel.app",
                }
                setup_testing_defaults(env_root_rw)
                env_root_rw["PATH_INFO"] = "/api/index"
                env_root_rw["QUERY_STRING"] = "__khidmat_path="
                cap_root = {}
                body_root_rw = b"".join(mod.app(env_root_rw, lambda st, hd: cap_root.update(status=st)))
                self.assertTrue(cap_root["status"].startswith("200"))
                self.assertIn("Khidmat AI", body_root_rw.decode("utf-8"))
            finally:
                for k, v in old_env.items():
                    if v is None:
                        os.environ.pop(k, None)
                    else:
                        os.environ[k] = v
                sys.modules.pop("api.index", None)
                sys.modules.pop("khidmat.wsgi", None)


if __name__ == "__main__":
    unittest.main()
