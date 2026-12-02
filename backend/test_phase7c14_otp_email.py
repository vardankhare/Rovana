"""
Phase 7C-14 Comprehensive OTP Email Delivery & Verification Regression Suite.
Uses mocked smtplib transports exclusively (never sends real emails or touches live DB).
"""

from datetime import datetime, timedelta, timezone
import io
import os
from pathlib import Path
import re
import shutil
import smtplib
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import backend.app.database as app_db  # noqa: E402
from backend.app import mailer as mailer_mod  # noqa: E402
from backend.app import main as main_mod  # noqa: E402
from backend.app.auth_jwt import hash_otp_code  # noqa: E402
from backend.app.models import EmailVerificationModel, UserModel  # noqa: E402
from backend.app.routers import auth as auth_router  # noqa: E402


def _extract_otp_from_raw_mime(raw_msg: str) -> str:
    match = re.search(r"verification code is:\s*(\d{6})", raw_msg)
    if match:
        return match.group(1)
    fallback = re.search(r"\b(\d{6})\b", raw_msg)
    assert fallback, f"Could not find 6-digit OTP in MIME payload:\n{raw_msg[:300]}"
    return fallback.group(1)


class TestPhase7C14OtpEmailDelivery(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmpdir = tempfile.mkdtemp(prefix="rovana_phase7c14_test_")
        cls._db_path = os.path.join(cls._tmpdir, "phase7c14.db")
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
        cls._orig_auth_get_db = auth_router.get_db

        cls._test_engine = create_engine(
            cls._db_url, connect_args={"check_same_thread": False, "timeout": 10.0}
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

        import backend.app.routers.admin_ops as admin_ops_mod
        import backend.app.routers.bookings as bookings_mod
        import backend.app.routers.shared_trips as shared_trips_mod

        cls._patched_modules = [
            main_mod,
            auth_router,
            bookings_mod,
            shared_trips_mod,
            admin_ops_mod,
        ]
        main_mod.engine = cls._test_engine
        main_mod.SessionLocal = cls._TestSessionLocal

        def _override_get_db():
            db = cls._TestSessionLocal()
            try:
                yield db
            finally:
                db.close()

        cls._override_get_db = _override_get_db
        main_mod.app.dependency_overrides[app_db.get_db] = _override_get_db
        for mod in cls._patched_modules:
            if hasattr(mod, "get_db"):
                main_mod.app.dependency_overrides[mod.get_db] = _override_get_db
        auth_router.get_db = _override_get_db

        cls._client_cm = TestClient(main_mod.app)
        cls.client = cls._client_cm.__enter__()

    @classmethod
    def tearDownClass(cls) -> None:
        try:
            cls._client_cm.__exit__(None, None, None)
        except Exception:
            pass
        for mod in cls._patched_modules:
            if hasattr(mod, "get_db"):
                main_mod.app.dependency_overrides.pop(mod.get_db, None)
        main_mod.app.dependency_overrides.pop(app_db.get_db, None)
        auth_router.get_db = cls._orig_auth_get_db
        app_db.engine = cls._orig_engine
        app_db.SessionLocal = cls._orig_session_local
        main_mod.engine = cls._orig_engine
        main_mod.SessionLocal = cls._orig_session_local
        cls._test_engine.dispose()
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    @staticmethod
    def _smtp_env(**overrides) -> dict:
        base = {
            "ENVIRONMENT": "production",
            "JWT_SECRET_KEY": "phase7c14_test_only_strong_secret_key_never_use_in_production_abc",
            "CORS_ORIGINS": "https://rovana.example",
            "NEXT_PUBLIC_API_URL": "https://rovana.example/api/v1",
            "ADMIN_EMAILS": "admin@rovana.example",
            "ALLOW_DEV_CONSOLE_OTP": "false",
            "ALLOW_RUNTIME_SMTP_CONFIG": "false",
            "ENABLE_HTTPS": "true",
            "ENABLE_HSTS": "true",
            "SMTP_HOST": "smtp.rovana.example",
            "SMTP_PORT": "587",
            "SMTP_USERNAME": "mailer@rovana.example",
            "SMTP_PASSWORD": "test-only-smtp-password",
            "SMTP_FROM_EMAIL": "noreply@rovana.example",
            "SMTP_TLS": "true",
            "SMTP_SSL": "false",
        }
        base.update(overrides)
        return base

    def test_01_multi_user_unique_otps_email_specificity_and_smtp_tls_ssl(self) -> None:
        sent_messages = []

        class _FakeSMTP:
            def __init__(self, host, port, timeout=10):
                self.host = host
                self.port = port
                self.timeout = timeout
                self.ehlo_calls = 0
                self.starttls_calls = 0
                self.login_args = None
                self.quit_calls = 0

            def ehlo(self):
                self.ehlo_calls += 1

            def starttls(self):
                self.starttls_calls += 1

            def login(self, user, password):
                self.login_args = (user, password)

            def sendmail(self, sender, recipients, raw_msg):
                sent_messages.append({
                    "transport": "STARTTLS" if self.starttls_calls else "SSL_OR_PLAIN",
                    "host": self.host,
                    "port": self.port,
                    "sender": sender,
                    "recipients": list(recipients),
                    "login": self.login_args,
                    "raw": raw_msg,
                    "otp": _extract_otp_from_raw_mime(raw_msg),
                    "starttls_calls": self.starttls_calls,
                })

            def quit(self):
                self.quit_calls += 1

        email_alice = f"alice_{uuid.uuid4().hex[:8]}@commuter.test"
        email_bob = f"bob_{uuid.uuid4().hex[:8]}@commuter.test"

        captured_stdout = io.StringIO()
        with patch.dict(os.environ, self._smtp_env()), patch(
            "backend.app.mailer.smtplib.SMTP", side_effect=_FakeSMTP
        ), patch("sys.stdout", new=captured_stdout):
            r_alice = self.client.post(
                "/api/v1/auth/send-code",
                json={"email": email_alice, "verification_type": "signup"},
            )
            r_bob = self.client.post(
                "/api/v1/auth/send-code",
                json={"email": email_bob, "verification_type": "signup"},
            )

        self.assertEqual(r_alice.status_code, 200, r_alice.text)
        self.assertEqual(r_bob.status_code, 200, r_bob.text)
        self.assertTrue(r_alice.json()["is_smtp_sent"])
        self.assertEqual(r_alice.json()["delivery_mode"], "smtp")
        self.assertIn("@commuter.test", r_alice.json()["masked_email"])
        self.assertNotIn("alice_", r_alice.json()["masked_email"])

        self.assertEqual(len(sent_messages), 2)
        msg_a, msg_b = sent_messages[0], sent_messages[1]
        self.assertEqual(msg_a["recipients"], [email_alice])
        self.assertEqual(msg_b["recipients"], [email_bob])
        self.assertEqual(msg_a["sender"], "noreply@rovana.example")
        self.assertEqual(msg_a["login"], ("mailer@rovana.example", "test-only-smtp-password"))
        self.assertEqual(msg_a["starttls_calls"], 1)
        self.assertEqual(len(msg_a["otp"]), 6)
        self.assertEqual(len(msg_b["otp"]), 6)
        self.assertNotEqual(msg_a["otp"], msg_b["otp"])

        # OTP & SMTP password MUST NEVER leak into API responses or stdout logs
        logs = captured_stdout.getvalue()
        self.assertNotIn(msg_a["otp"], r_alice.text)
        self.assertNotIn(msg_a["otp"], logs)
        self.assertNotIn("test-only-smtp-password", logs)

        # User A's OTP CANNOT verify User B's account
        cross_email = self.client.post(
            "/api/v1/auth/verify-code",
            json={"email": email_bob, "code": msg_a["otp"], "full_name": "Bob Cross"},
        )
        self.assertEqual(cross_email.status_code, 400, cross_email.text)

        # Valid verification succeeds and cannot be reused
        ok_alice = self.client.post(
            "/api/v1/auth/verify-code",
            json={"email": email_alice, "code": msg_a["otp"], "full_name": "Alice Test"},
        )
        self.assertEqual(ok_alice.status_code, 200, ok_alice.text)
        self.assertTrue(ok_alice.json().get("token"))

        reuse_alice = self.client.post(
            "/api/v1/auth/verify-code",
            json={"email": email_alice, "code": msg_a["otp"], "full_name": "Alice Test"},
        )
        self.assertEqual(reuse_alice.status_code, 400, reuse_alice.text)

        # Port 465 / SMTP_SSL=true transport support
        ssl_mock = MagicMock()
        email_ssl = f"ssl_{uuid.uuid4().hex[:8]}@commuter.test"
        with patch.dict(
            os.environ,
            self._smtp_env(SMTP_PORT="465", SMTP_SSL="true", SMTP_TLS="false"),
        ), patch("backend.app.mailer.smtplib.SMTP_SSL", return_value=ssl_mock) as ssl_cls:
            r_ssl = self.client.post(
                "/api/v1/auth/send-code",
                json={"email": email_ssl, "verification_type": "signup"},
            )
        self.assertEqual(r_ssl.status_code, 200, r_ssl.text)
        ssl_cls.assert_called_once_with("smtp.rovana.example", 465, timeout=10)
        ssl_mock.login.assert_called_once()
        ssl_mock.sendmail.assert_called_once()

    def test_02_cooldown_resend_fresh_otp_expiry_and_attempt_limits(self) -> None:
        email = f"resend_{uuid.uuid4().hex[:8]}@commuter.test"
        sent = []

        def _capture_smtp(host, port, timeout=10):
            srv = MagicMock()
            srv.sendmail.side_effect = lambda sender, recips, raw: sent.append(
                _extract_otp_from_raw_mime(raw)
            )
            return srv

        with patch.dict(os.environ, self._smtp_env()), patch(
            "backend.app.mailer.smtplib.SMTP", side_effect=_capture_smtp
        ):
            r1 = self.client.post(
                "/api/v1/auth/send-code",
                json={"email": email, "verification_type": "signup"},
            )
            self.assertEqual(r1.status_code, 200, r1.text)
            first_otp = sent[-1]

            # Immediate resend enforces 60s cooldown (429)
            r_cool = self.client.post(
                "/api/v1/auth/resend-code",
                json={"email": email, "verification_type": "signup"},
            )
            self.assertEqual(r_cool.status_code, 429, r_cool.text)

            # Backdate prior verification record > 60s so resend succeeds with a FRESH OTP
            with self._TestSessionLocal() as db:
                row = (
                    db.query(EmailVerificationModel)
                    .filter(EmailVerificationModel.email == email, EmailVerificationModel.is_used == False)
                    .first()
                )
                self.assertIsNotNone(row)
                row.created_at = datetime.now(timezone.utc) - timedelta(seconds=75)
                db.commit()

            r2 = self.client.post(
                "/api/v1/auth/resend-code",
                json={"email": email, "verification_type": "signup"},
            )
            self.assertEqual(r2.status_code, 200, r2.text)
            second_otp = sent[-1]

        # Old OTP invalidated, fresh OTP works cleanly
        self.assertNotEqual(first_otp, second_otp)
        old_attempt = self.client.post(
            "/api/v1/auth/verify-code", json={"email": email, "code": first_otp}
        )
        self.assertEqual(old_attempt.status_code, 400)

        # Wrong OTP rejected; expired OTP rejected
        wrong_otp = "000000" if second_otp != "000000" else "999999"
        wrong_resp = self.client.post(
            "/api/v1/auth/verify-code", json={"email": email, "code": wrong_otp}
        )
        self.assertEqual(wrong_resp.status_code, 400)

        fresh_ok = self.client.post(
            "/api/v1/auth/verify-code",
            json={"email": email, "code": second_otp, "full_name": "Resend User"},
        )
        self.assertEqual(fresh_ok.status_code, 200, fresh_ok.text)

        # Expired OTP rejection
        exp_email = f"expired_{uuid.uuid4().hex[:8]}@commuter.test"
        with self._TestSessionLocal() as db:
            db.add(
                EmailVerificationModel(
                    id=f"ver_exp_{uuid.uuid4().hex[:8]}",
                    email=exp_email,
                    code=hash_otp_code("654321"),
                    verification_type="signup",
                    expires_at=datetime.now(timezone.utc) - timedelta(minutes=2),
                    attempts=0,
                    max_attempts=5,
                    is_used=False,
                    delivery_status="sent",
                    created_at=datetime.now(timezone.utc) - timedelta(minutes=12),
                )
            )
            db.commit()
        exp_resp = self.client.post(
            "/api/v1/auth/verify-code", json={"email": exp_email, "code": "654321"}
        )
        self.assertEqual(exp_resp.status_code, 400)

    def test_03_smtp_failure_and_production_console_otp_prohibition(self) -> None:
        # 1. Production cannot enable ALLOW_DEV_CONSOLE_OTP
        with patch.dict(os.environ, self._smtp_env(ALLOW_DEV_CONSOLE_OTP="true")):
            self.assertFalse(mailer_mod.is_dev_console_otp_enabled())
            with self.assertRaises(RuntimeError):
                main_mod.validate_production_configuration()

        # 2. SMTP failure fails closed (503) without storing a broken/simulated OTP
        fail_email = f"smtp_fail_{uuid.uuid4().hex[:8]}@commuter.test"
        with patch.dict(os.environ, self._smtp_env()), patch(
            "backend.app.mailer.smtplib.SMTP",
            side_effect=smtplib.SMTPAuthenticationError(535, b"Invalid credentials"),
        ):
            r_fail = self.client.post(
                "/api/v1/auth/send-code",
                json={"email": fail_email, "verification_type": "signup"},
            )
        self.assertEqual(r_fail.status_code, 503, r_fail.text)
        with self._TestSessionLocal() as db:
            self.assertEqual(
                db.query(EmailVerificationModel).filter(EmailVerificationModel.email == fail_email).count(),
                0,
            )

        # 3. Verify frontend nginx rate limits cover /resend-code as well as /send-code
        nginx_conf = (
            Path(__file__).resolve().parent.parent / "deploy" / "nginx" / "nginx.https.conf.template"
        ).read_text(encoding="utf-8")
        self.assertIn("location = /api/v1/auth/resend-code", nginx_conf)


if __name__ == "__main__":
    unittest.main()
