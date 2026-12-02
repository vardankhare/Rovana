"""
Phase 7C-8 Regression Test Suite for Critical Deployment Blocker Fixes:
1. Disable unsafe legacy routes (/trips, /matches, /analytics) and demo seeding in production.
2. Require valid SMTP configuration in production and fail closed on OTP delivery errors
   without invalidating prior valid OTPs or leaking codes.
3. Serialize OTP verification attempts atomically under concurrency, enforce Nginx OTP rate limits,
   and avoid disclosing user suspension status on unauthenticated /auth/send-code.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import shutil
import smtplib
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
os.environ.setdefault(
    "JWT_SECRET_KEY",
    "test_only_64_char_secret_key_for_isolated_test_suite_0123456789abcdef",
)

import backend.app.database as app_db  # noqa: E402
import backend.app.mailer as mailer_mod  # noqa: E402
import backend.app.main as main_mod  # noqa: E402
from backend.app.auth_jwt import create_access_token, hash_otp_code  # noqa: E402
from backend.app.models import (  # noqa: E402
    ConfirmedTripModel,
    EmailVerificationModel,
    UserModel,
)


class TestPhase7C8BlockersRegression(unittest.TestCase):
    """Isolated WAL-mode SQLite regression tests for P0/P1 deployment blockers."""

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix="rovana_phase7c8_test_")
        cls._db_path = os.path.join(cls._tmpdir, "phase7c8.db")
        cls._db_url = "sqlite:///" + cls._db_path.replace("\\", "/")

        backend_dir = os.path.abspath(os.path.dirname(__file__))
        env = dict(os.environ, DATABASE_URL=cls._db_url)
        subprocess.run(
            ["alembic", "upgrade", "head"],
            cwd=backend_dir,
            env=env,
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

        cls._orig_engine = app_db.engine
        cls._orig_session_local = app_db.SessionLocal
        cls._orig_main_engine = main_mod.engine
        cls._orig_main_session_local = main_mod.SessionLocal
        cls._orig_runtime_smtp = mailer_mod._RUNTIME_SMTP_OVERRIDE

        cls._test_engine = create_engine(
            cls._db_url, connect_args={"check_same_thread": False, "timeout": 15.0}
        )

        @event.listens_for(cls._test_engine, "connect")
        def _pragmas(dbapi_conn, _):
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA busy_timeout=5000")
            cur.execute("PRAGMA journal_mode=WAL")
            cur.close()

        cls._TestSessionLocal = sessionmaker(
            autocommit=False, autoflush=False, bind=cls._test_engine
        )
        app_db.engine = cls._test_engine
        app_db.SessionLocal = cls._TestSessionLocal
        main_mod.engine = cls._test_engine
        main_mod.SessionLocal = cls._TestSessionLocal

        def _override_get_db():
            db = cls._TestSessionLocal()
            try:
                yield db
            finally:
                db.close()

        main_mod.app.dependency_overrides[app_db.get_db] = _override_get_db
        cls._client_cm = TestClient(main_mod.app)
        cls.client = cls._client_cm.__enter__()

    @classmethod
    def tearDownClass(cls):
        try:
            cls._client_cm.__exit__(None, None, None)
            main_mod.app.dependency_overrides.pop(app_db.get_db, None)
            cls._test_engine.dispose()
            app_db.engine = cls._orig_engine
            app_db.SessionLocal = cls._orig_session_local
            main_mod.engine = cls._orig_main_engine
            main_mod.SessionLocal = cls._orig_main_session_local
            mailer_mod._RUNTIME_SMTP_OVERRIDE = cls._orig_runtime_smtp
        finally:
            shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def _prod_env(self, **overrides):
        env = {
            "ENVIRONMENT": "production",
            "CORS_ORIGINS": "https://app.rovana.example",
            "JWT_SECRET_KEY": "b" * 64,
            "ALLOW_DEV_CONSOLE_OTP": "false",
            "ALLOW_RUNTIME_SMTP_CONFIG": "false",
            "SMTP_HOST": "smtp.rovana.example",
            "SMTP_PORT": "587",
            "SMTP_USER": "noreply@rovana.example",
            "SMTP_PASSWORD": "test_only_smtp_password_not_real",
            "SMTP_FROM": "noreply@rovana.example",
        }
        env.update(overrides)
        return env

    def _create_user(self, *, active: bool = True, role: str = "commuter") -> tuple[str, str, str]:
        uid = f"usr_{uuid.uuid4().hex[:10]}"
        email = f"{uid}@phase7c8.local"
        with self._TestSessionLocal() as db:
            db.add(
                UserModel(
                    id=uid,
                    email=email,
                    full_name=f"User {uid[-4:]}",
                    role=role,
                    is_verified=True,
                    is_active=active,
                    created_at=datetime.now(timezone.utc),
                )
            )
            db.commit()
        token = create_access_token({"sub": uid, "email": email, "role": role, "name": uid})
        return uid, email, token

    def _insert_otp(self, email: str, code: str, *, minutes_ago: int = 2) -> str:
        ver_id = f"ver_{uuid.uuid4().hex[:10]}"
        created = datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)
        with self._TestSessionLocal() as db:
            db.add(
                EmailVerificationModel(
                    id=ver_id,
                    email=email.strip().lower(),
                    code=hash_otp_code(code),
                    verification_type="login",
                    expires_at=datetime.now(timezone.utc) + timedelta(minutes=10),
                    attempts=0,
                    max_attempts=5,
                    is_used=False,
                    delivery_status="sent",
                    created_at=created,
                )
            )
            db.commit()
        return ver_id

    # ------------------------------------------------------------------
    # Issue 1: Legacy routes & unconditional demo seeding disabled in prod
    # ------------------------------------------------------------------
    def test_01_legacy_routes_and_demo_seeding_disabled_in_production(self):
        _, _, commuter_tok = self._create_user(active=True, role="commuter")
        _, _, admin_tok = self._create_user(active=True, role="admin")
        commuter_hdrs = {"Authorization": f"Bearer {commuter_tok}"}
        admin_hdrs = {"Authorization": f"Bearer {admin_tok}"}

        # In production: all legacy prototype endpoints fail closed with 410 Gone even when authenticated
        with patch.dict(os.environ, self._prod_env()):
            for method, path, payload, hdrs in [
                ("GET", "/api/v1/trips", None, commuter_hdrs),
                ("GET", "/api/v1/trips/requests", None, commuter_hdrs),
                ("GET", "/api/v1/matches", None, commuter_hdrs),
                ("POST", "/api/v1/matches/run", {"request_id": "req_missing"}, commuter_hdrs),
                ("GET", "/api/v1/analytics/summary", None, admin_hdrs),
                ("POST", "/api/v1/analytics/demo/reset", None, admin_hdrs),
            ]:
                resp = (
                    self.client.get(path, headers=hdrs)
                    if method == "GET"
                    else self.client.request(method, path, json=payload, headers=hdrs)
                )
                self.assertEqual(resp.status_code, 410, f"{method} {path} -> {resp.status_code}: {resp.text}")

            # seed_initial_demo_data() must insert zero demo rows in production
            with self._TestSessionLocal() as db:
                db.query(ConfirmedTripModel).delete()
                db.commit()
            main_mod.seed_initial_demo_data()
            with self._TestSessionLocal() as db:
                self.assertEqual(db.query(ConfirmedTripModel).count(), 0)

            # Modern normalized endpoints remain operational in production
            dep = (datetime.now(timezone.utc) + timedelta(days=2)).replace(microsecond=0)
            rr = self.client.post(
                "/api/v1/ride-requests",
                json={
                    "pickup_location_id": "dadar",
                    "drop_location_id": "airport_t2",
                    "departure_at": dep.isoformat(),
                    "time_window_mins": 30,
                    "seat_count": 1,
                    "max_detour_km": 5.0,
                    "luggage_tier": "cabin",
                    "accessibility_needed": False,
                },
                headers=commuter_hdrs,
            )
            self.assertEqual(rr.status_code, 201, rr.text)

        # In development: legacy routes and explicit demo seeding still work when safe
        with patch.dict(os.environ, {"ENVIRONMENT": "development"}):
            self.assertEqual(self.client.get("/api/v1/trips", headers=commuter_hdrs).status_code, 200)
            self.assertEqual(self.client.get("/api/v1/matches", headers=commuter_hdrs).status_code, 200)
            self.assertEqual(self.client.get("/api/v1/analytics/summary", headers=admin_hdrs).status_code, 200)
            main_mod.seed_initial_demo_data()
            with self._TestSessionLocal() as db:
                self.assertGreater(db.query(ConfirmedTripModel).count(), 0)

    # ------------------------------------------------------------------
    # Issue 2: SMTP enforcement & fail-closed OTP delivery preservation
    # ------------------------------------------------------------------
    def test_02_otp_delivery_failure_handling_and_smtp_requirements(self):
        # Production startup validation fails closed without valid non-placeholder SMTP
        with patch.dict(os.environ, self._prod_env(SMTP_HOST="", SMTP_USER="", SMTP_PASSWORD="")):
            with self.assertRaises(RuntimeError):
                main_mod.validate_production_configuration()
            r_unconf = self.client.post(
                "/api/v1/auth/send-code",
                json={"email": "noprod_smtp@phase7c8.local", "verification_type": "login"},
            )
            self.assertEqual(r_unconf.status_code, 503, r_unconf.text)

        # Pre-issue a valid OTP for a user (2 minutes old so 60s resend cooldown passes)
        _, email, _ = self._create_user(active=True)
        old_ver_id = self._insert_otp(email, "424242", minutes_ago=2)

        # Simulate SMTP relay failure during replacement OTP send in BOTH production & development
        for env_overrides in [
            self._prod_env(),
            {
                "ENVIRONMENT": "development",
                "SMTP_HOST": "smtp.rovana.example",
                "SMTP_PORT": "587",
                "SMTP_USER": "noreply@rovana.example",
                "SMTP_PASSWORD": "test_only_smtp_password_not_real",
                "SMTP_FROM": "noreply@rovana.example",
            },
        ]:
            with patch.dict(os.environ, env_overrides):
                with patch("backend.app.mailer.smtplib.SMTP", side_effect=smtplib.SMTPException("relay down")):
                    r_fail = self.client.post(
                        "/api/v1/auth/send-code",
                        json={"email": email, "verification_type": "login"},
                    )
                self.assertEqual(r_fail.status_code, 503, r_fail.text)
                self.assertNotIn("424242", r_fail.text)

            # Prior valid OTP MUST remain active (is_used=False) and no failed replacement row added
            with self._TestSessionLocal() as db:
                old_rec = db.query(EmailVerificationModel).filter(
                    EmailVerificationModel.id == old_ver_id
                ).first()
                self.assertIsNotNone(old_rec)
                self.assertFalse(old_rec.is_used)
                active_count = db.query(EmailVerificationModel).filter(
                    EmailVerificationModel.email == email,
                    EmailVerificationModel.is_used == False,
                ).count()
                self.assertEqual(active_count, 1)

        # Verify the preserved prior OTP still succeeds cleanly
        verify_ok = self.client.post(
            "/api/v1/auth/verify-code",
            json={"email": email, "code": "424242"},
        )
        self.assertEqual(verify_ok.status_code, 200, verify_ok.text)
        self.assertTrue(verify_ok.json().get("token"))

        # Development without SMTP and without ALLOW_DEV_CONSOLE_OTP=true fails closed (503)
        with patch.dict(
            os.environ,
            {
                "ENVIRONMENT": "development",
                "ALLOW_DEV_CONSOLE_OTP": "false",
                "SMTP_HOST": "",
                "SMTP_USER": "",
                "SMTP_USERNAME": "",
                "SMTP_PASSWORD": "",
                "SMTP_FROM": "",
                "SMTP_FROM_EMAIL": "",
            },
        ):
            r_unconf_dev = self.client.post(
                "/api/v1/auth/send-code",
                json={"email": "dev_unconf@phase7c8.local", "verification_type": "signup"},
            )
            self.assertEqual(r_unconf_dev.status_code, 503, r_unconf_dev.text)

        # Development without SMTP allows local console simulation ONLY when ALLOW_DEV_CONSOLE_OTP=true
        with patch.dict(
            os.environ,
            {
                "ENVIRONMENT": "development",
                "ALLOW_DEV_CONSOLE_OTP": "true",
                "SMTP_HOST": "",
                "SMTP_USER": "",
                "SMTP_USERNAME": "",
                "SMTP_PASSWORD": "",
                "SMTP_FROM": "",
                "SMTP_FROM_EMAIL": "",
            },
        ):
            r_dev = self.client.post(
                "/api/v1/auth/send-code",
                json={"email": "dev_local_otp@phase7c8.local", "verification_type": "signup"},
            )
            self.assertEqual(r_dev.status_code, 200, r_dev.text)
            self.assertFalse(r_dev.json()["is_smtp_sent"])
            self.assertEqual(r_dev.json()["delivery_mode"], "console_dev")

    # ------------------------------------------------------------------
    # Issue 3: Atomic concurrent OTP attempt serialization, Nginx limits, suspension privacy
    # ------------------------------------------------------------------
    def test_03_concurrent_otp_attempt_serialization_and_no_suspension_disclosure(self):
        # 3a. Concurrent wrong OTP guesses cannot bypass 5-attempt lockout
        _, race_email, _ = self._create_user(active=True)
        ver_id = self._insert_otp(race_email, "778899", minutes_ago=2)

        def _submit_wrong(i: int):
            return self.client.post(
                "/api/v1/auth/verify-code",
                json={"email": race_email, "code": f"00000{i % 10}"},
            ).status_code

        with ThreadPoolExecutor(max_workers=10) as pool:
            statuses = list(pool.map(_submit_wrong, range(10)))

        self.assertTrue(all(st == 400 for st in statuses), f"Expected all 400s, got {statuses}")
        with self._TestSessionLocal() as db:
            rec = db.query(EmailVerificationModel).filter(EmailVerificationModel.id == ver_id).first()
            self.assertIsNotNone(rec)
            self.assertEqual(rec.attempts, 5)
            self.assertTrue(rec.is_used)

        # Submitting the real code afterwards must fail because OTP is invalidated
        real_after = self.client.post(
            "/api/v1/auth/verify-code",
            json={"email": race_email, "code": "778899"},
        )
        self.assertEqual(real_after.status_code, 400, real_after.text)

        # 3b. Suspended account does not leak suspension on unauthenticated /send-code,
        # never gets an OTP stored, and /verify-code blocks login (403) without token
        _, susp_email, _ = self._create_user(active=False)
        with patch.dict(os.environ, self._prod_env()):
            with patch("backend.app.mailer.smtplib.SMTP") as mock_smtp:
                send_susp = self.client.post(
                    "/api/v1/auth/send-code",
                    json={"email": susp_email, "verification_type": "login"},
                )
            mock_smtp.assert_not_called()
        self.assertEqual(send_susp.status_code, 200, send_susp.text)
        self.assertNotIn("suspend", send_susp.text.lower())

        with self._TestSessionLocal() as db:
            self.assertEqual(
                db.query(EmailVerificationModel).filter(EmailVerificationModel.email == susp_email).count(),
                0,
            )

        self._insert_otp(susp_email, "135791", minutes_ago=2)
        verify_susp = self.client.post(
            "/api/v1/auth/verify-code",
            json={"email": susp_email, "code": "135791"},
        )
        self.assertEqual(verify_susp.status_code, 403, verify_susp.text)
        self.assertNotIn("token", verify_susp.json())

        # 3c. Verify Postgres FOR UPDATE row lock and Nginx OTP rate limits are configured
        auth_src = (Path(__file__).resolve().parent / "app" / "routers" / "auth.py").read_text(encoding="utf-8")
        self.assertIn("with_for_update()", auth_src)

        nginx_conf = (Path(__file__).resolve().parent.parent / "deploy" / "nginx" / "nginx.conf").read_text(
            encoding="utf-8"
        )
        self.assertIn("zone=rovana_auth_send_limit:10m rate=5r/m", nginx_conf)
        self.assertIn("zone=rovana_auth_verify_limit:10m rate=12r/m", nginx_conf)
        self.assertIn("location = /api/v1/auth/send-code", nginx_conf)
        self.assertIn("location = /api/v1/auth/verify-code", nginx_conf)


if __name__ == "__main__":
    unittest.main()
