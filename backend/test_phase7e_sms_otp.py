"""
Phase 7E Mobile Number Registration & Real SMS OTP Verification Regression Suite.
Tests international phone validation, Twilio & MSG91 HTTP API transports (mocked httpx),
salted HMAC OTP hashing, expiry, single-use replay prevention, rate limits, duplicate
phone protection, honest SMS failure handling, Alembic migration, and JWT integration.
"""

from datetime import datetime, timedelta, timezone
import io
import os
from pathlib import Path
import re
import shutil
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
from backend.app import sms as sms_mod  # noqa: E402
from backend.app.auth_jwt import hash_otp_code  # noqa: E402
from backend.app.models import PhoneVerificationModel, UserModel  # noqa: E402
from backend.app.routers import auth as auth_router  # noqa: E402


def _extract_otp_from_sms_text(text: str) -> str:
    match = re.search(r"verification code is\s*(\d{6})", text, re.IGNORECASE)
    if match:
        return match.group(1)
    fallback = re.search(r"\b(\d{6})\b", text)
    assert fallback, f"Could not find 6-digit OTP in SMS body: {text!r}"
    return fallback.group(1)


class TestPhase7ESmsOtpAuthentication(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmpdir = tempfile.mkdtemp(prefix="rovana_phase7e_sms_")
        cls._db_path = os.path.join(cls._tmpdir, "phase7e.db")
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
    def _twilio_env(**overrides) -> dict:
        base = {
            "ENVIRONMENT": "production",
            "SMS_PROVIDER": "twilio",
            "TWILIO_ACCOUNT_SID": "AC" + "1" * 32,
            "TWILIO_AUTH_TOKEN": "test_twilio_auth_token_never_hardcode_real",
            "TWILIO_FROM_NUMBER": "+14155550199",
            "TWILIO_MESSAGING_SERVICE_SID": "",
        }
        base.update(overrides)
        return base

    @staticmethod
    def _msg91_env(**overrides) -> dict:
        base = {
            "ENVIRONMENT": "production",
            "SMS_PROVIDER": "msg91",
            "MSG91_AUTH_KEY": "msg91_test_only_auth_key_value",
            "MSG91_TEMPLATE_ID": "67401ab12345",
            "MSG91_SENDER_ID": "ROVANA",
        }
        base.update(overrides)
        return base

    def test_01_international_phone_validation_and_normalization(self) -> None:
        ok, e164, err = sms_mod.normalize_and_validate_phone("98765 43210", "+91")
        self.assertTrue(ok, err)
        self.assertEqual(e164, "+919876543210")

        ok_leading_zero, e164_lz, _ = sms_mod.normalize_and_validate_phone("09876543210", "+91")
        self.assertTrue(ok_leading_zero)
        self.assertEqual(e164_lz, "+919876543210")

        ok_us, e164_us, _ = sms_mod.normalize_and_validate_phone("(415) 555-2671", "+1")
        self.assertTrue(ok_us)
        self.assertEqual(e164_us, "+14155552671")

        ok_uk, e164_uk, _ = sms_mod.normalize_and_validate_phone("7911123456", "+44")
        self.assertTrue(ok_uk)
        self.assertEqual(e164_uk, "+447911123456")

        for bad_num, bad_cc in [
            ("12345", "+91"),          # Invalid India prefix & short
            ("5876543210", "+91"),     # India mobile must start 6-9
            ("abc9876543", "+91"),     # Letters rejected
            ("9876543210", None),      # Missing country code
            ("9876543210", "+00"),     # Invalid country code
        ]:
            bad_ok, bad_e164, bad_err = sms_mod.normalize_and_validate_phone(bad_num, bad_cc)
            self.assertFalse(bad_ok)
            self.assertIsNone(bad_e164)
            self.assertTrue(bad_err)

    def test_02_twilio_and_msg91_sms_delivery_registration_and_session_lifecycle(self) -> None:
        sent_sms = []

        def _make_httpx_client(*_args, **_kwargs):
            client_cm = MagicMock()
            client = MagicMock()

            def _fake_post(url, data=None, json=None, auth=None, headers=None):
                resp = MagicMock()
                resp.status_code = 201 if "twilio.com" in url else 200
                resp.content = b'{"sid":"SMtest123","type":"success","message":"req_msg91_1"}'
                if "twilio.com" in url:
                    resp.json.return_value = {"sid": f"SM_{uuid.uuid4().hex[:8]}"}
                    sent_sms.append({
                        "provider": "twilio",
                        "url": url,
                        "to": data["To"],
                        "from": data.get("From"),
                        "otp": _extract_otp_from_sms_text(data["Body"]),
                        "auth": auth,
                    })
                else:
                    resp.json.return_value = {"type": "success", "message": "msg91_req_1"}
                    rec = json["recipients"][0]
                    sent_sms.append({
                        "provider": "msg91",
                        "url": url,
                        "to": "+" + rec["mobiles"],
                        "otp": rec["otp"],
                        "authkey": headers.get("authkey"),
                    })
                return resp

            client.post.side_effect = _fake_post
            client_cm.__enter__.return_value = client
            client_cm.__exit__.return_value = False
            return client_cm

        num_in = f"98{uuid.uuid4().int % 100000000:08d}"
        e164_in = f"+91{num_in}"
        captured_stdout = io.StringIO()

        with patch.dict(os.environ, self._twilio_env()), patch(
            "backend.app.sms.httpx.Client", side_effect=_make_httpx_client
        ), patch("sys.stdout", new=captured_stdout):
            status_res = self.client.get("/api/v1/auth/sms-status")
            self.assertEqual(status_res.status_code, 200)
            self.assertTrue(status_res.json()["is_configured"])
            self.assertEqual(status_res.json()["provider"], "twilio")

            send_res = self.client.post(
                "/api/v1/auth/phone/send-code",
                json={"country_code": "+91", "phone_number": num_in, "verification_type": "signup"},
            )
            self.assertEqual(send_res.status_code, 200, send_res.text)
            body = send_res.json()
            self.assertTrue(body["is_sms_sent"])
            self.assertEqual(body["delivery_mode"], "sms")
            self.assertEqual(body["provider"], "twilio")

            otp_in = sent_sms[-1]["otp"]
            self.assertEqual(sent_sms[-1]["to"], e164_in)

            # OTP and auth token MUST NEVER leak in API responses or stdout logs
            logs = captured_stdout.getvalue()
            self.assertNotIn(otp_in, send_res.text)
            self.assertNotIn(otp_in, logs)
            self.assertNotIn("test_twilio_auth_token_never_hardcode_real", logs)

            # Stored hash is salted HMAC, not plaintext OTP
            with self._TestSessionLocal() as db:
                row = (
                    db.query(PhoneVerificationModel)
                    .filter(PhoneVerificationModel.phone_e164 == e164_in)
                    .first()
                )
                self.assertIsNotNone(row)
                self.assertTrue(row.code.startswith("hmac_sha256$"))
                self.assertNotEqual(row.code, otp_in)

            # Complete mobile signup (without email!)
            verify_res = self.client.post(
                "/api/v1/auth/phone/verify-code",
                json={
                    "country_code": "+91",
                    "phone_number": num_in,
                    "code": otp_in,
                    "full_name": "Aarav Mehta",
                    "verification_type": "signup",
                },
            )
            self.assertEqual(verify_res.status_code, 200, verify_res.text)
            vdata = verify_res.json()
            self.assertTrue(vdata["token"])
            self.assertEqual(vdata["user"]["phone"], e164_in)
            self.assertTrue(vdata["user"]["phone_verified"])
            self.assertIsNone(vdata["user"]["email"])

            # Token works on /auth/me and revokes on /auth/logout
            me_res = self.client.get(
                "/api/v1/auth/me",
                headers={"Authorization": f"Bearer {vdata['token']}"},
            )
            self.assertEqual(me_res.status_code, 200)
            self.assertTrue(me_res.json()["user"]["phone_verified"])

            logout_res = self.client.post(
                "/api/v1/auth/logout",
                headers={"Authorization": f"Bearer {vdata['token']}"},
            )
            self.assertEqual(logout_res.status_code, 200)
            revoked_me = self.client.get(
                "/api/v1/auth/me",
                headers={"Authorization": f"Bearer {vdata['token']}"},
            )
            self.assertEqual(revoked_me.status_code, 401)

            # Reusing same OTP is blocked
            reuse_res = self.client.post(
                "/api/v1/auth/phone/verify-code",
                json={
                    "country_code": "+91",
                    "phone_number": num_in,
                    "code": otp_in,
                    "full_name": "Aarav Replay",
                    "verification_type": "signup",
                },
            )
            self.assertEqual(reuse_res.status_code, 400)

        # Also test MSG91 India DLT provider path with US/India login flow
        with patch.dict(os.environ, self._msg91_env()), patch(
            "backend.app.sms.httpx.Client", side_effect=_make_httpx_client
        ):
            # Backdate prior verification record so cooldown does not block login test
            with self._TestSessionLocal() as db:
                db.query(PhoneVerificationModel).filter(
                    PhoneVerificationModel.phone_e164 == e164_in
                ).update({"created_at": datetime.now(timezone.utc) - timedelta(seconds=120)})
                db.commit()

            login_send = self.client.post(
                "/api/v1/auth/phone/send-code",
                json={"country_code": "+91", "phone_number": num_in, "verification_type": "login"},
            )
            self.assertEqual(login_send.status_code, 200, login_send.text)
            self.assertEqual(login_send.json()["provider"], "msg91")

            login_otp = sent_sms[-1]["otp"]
            login_verify = self.client.post(
                "/api/v1/auth/phone/verify-code",
                json={
                    "country_code": "+91",
                    "phone_number": num_in,
                    "code": login_otp,
                    "verification_type": "login",
                },
            )
            self.assertEqual(login_verify.status_code, 200, login_verify.text)
            self.assertEqual(login_verify.json()["user"]["full_name"], "Aarav Mehta")

    def test_03_duplicate_phone_prevention_and_login_unknown_number(self) -> None:
        sent = []

        def _fake_client(*_a, **_kw):
            cm = MagicMock()
            cl = MagicMock()

            def _post(url, data=None, **_kwargs):
                sent.append(_extract_otp_from_sms_text(data["Body"]))
                r = MagicMock()
                r.status_code = 201
                r.content = b'{"sid":"SMdup"}'
                r.json.return_value = {"sid": "SMdup"}
                return r

            cl.post.side_effect = _post
            cm.__enter__.return_value = cl
            cm.__exit__.return_value = False
            return cm

        num = f"97{uuid.uuid4().int % 100000000:08d}"
        e164 = f"+91{num}"

        with patch.dict(os.environ, self._twilio_env()), patch(
            "backend.app.sms.httpx.Client", side_effect=_fake_client
        ):
            r1 = self.client.post(
                "/api/v1/auth/phone/send-code",
                json={"country_code": "+91", "phone_number": num, "verification_type": "signup"},
            )
            self.assertEqual(r1.status_code, 200)
            v1 = self.client.post(
                "/api/v1/auth/phone/verify-code",
                json={
                    "country_code": "+91",
                    "phone_number": num,
                    "code": sent[-1],
                    "full_name": "First Owner",
                    "verification_type": "signup",
                },
            )
            self.assertEqual(v1.status_code, 200)

            # Backdate so resend succeeds, then verify second signup attempt rejects duplicate (409)
            with self._TestSessionLocal() as db:
                db.query(PhoneVerificationModel).filter(
                    PhoneVerificationModel.phone_e164 == e164
                ).update({"created_at": datetime.now(timezone.utc) - timedelta(seconds=90)})
                db.commit()

            r2 = self.client.post(
                "/api/v1/auth/phone/send-code",
                json={"country_code": "+91", "phone_number": num, "verification_type": "signup"},
            )
            self.assertEqual(r2.status_code, 200)
            dup_verify = self.client.post(
                "/api/v1/auth/phone/verify-code",
                json={
                    "country_code": "+91",
                    "phone_number": num,
                    "code": sent[-1],
                    "full_name": "Duplicate Attacker",
                    "verification_type": "signup",
                },
            )
            self.assertEqual(dup_verify.status_code, 409, dup_verify.text)

            # Unregistered phone login rejects cleanly with 404 after OTP proof
            unknown_num = f"96{uuid.uuid4().int % 100000000:08d}"
            r3 = self.client.post(
                "/api/v1/auth/phone/send-code",
                json={"country_code": "+91", "phone_number": unknown_num, "verification_type": "login"},
            )
            self.assertEqual(r3.status_code, 200)
            v_unknown = self.client.post(
                "/api/v1/auth/phone/verify-code",
                json={
                    "country_code": "+91",
                    "phone_number": unknown_num,
                    "code": sent[-1],
                    "verification_type": "login",
                },
            )
            self.assertEqual(v_unknown.status_code, 404)

    def test_04_expiry_wrong_attempts_cooldown_and_rate_limits(self) -> None:
        sent = []

        def _fake_client(*_a, **_kw):
            cm = MagicMock()
            cl = MagicMock()

            def _post(url, data=None, **_kwargs):
                sent.append(_extract_otp_from_sms_text(data["Body"]))
                r = MagicMock()
                r.status_code = 201
                r.content = b'{"sid":"SMlim"}'
                r.json.return_value = {"sid": "SMlim"}
                return r

            cl.post.side_effect = _post
            cm.__enter__.return_value = cl
            cm.__exit__.return_value = False
            return cm

        num = f"95{uuid.uuid4().int % 100000000:08d}"
        e164 = f"+91{num}"

        with patch.dict(os.environ, self._twilio_env()), patch(
            "backend.app.sms.httpx.Client", side_effect=_fake_client
        ):
            r_send = self.client.post(
                "/api/v1/auth/phone/send-code",
                json={"country_code": "+91", "phone_number": num, "verification_type": "signup"},
            )
            self.assertEqual(r_send.status_code, 200)

            # 1. Immediate resend hits 60s cooldown (429)
            r_cool = self.client.post(
                "/api/v1/auth/phone/resend-code",
                json={"country_code": "+91", "phone_number": num, "verification_type": "signup"},
            )
            self.assertEqual(r_cool.status_code, 429)

            # 2. Five wrong OTP guesses exhaust max_attempts and invalidate OTP
            wrong = "000000" if sent[-1] != "000000" else "999999"
            for _ in range(5):
                bad_v = self.client.post(
                    "/api/v1/auth/phone/verify-code",
                    json={
                        "country_code": "+91",
                        "phone_number": num,
                        "code": wrong,
                        "full_name": "Attempt User",
                        "verification_type": "signup",
                    },
                )
                self.assertEqual(bad_v.status_code, 400)

            # Real OTP can no longer be used after lockout
            locked_ok = self.client.post(
                "/api/v1/auth/phone/verify-code",
                json={
                    "country_code": "+91",
                    "phone_number": num,
                    "code": sent[-1],
                    "full_name": "Attempt User",
                    "verification_type": "signup",
                },
            )
            self.assertEqual(locked_ok.status_code, 400)

            # 3. Rolling 15-minute burst cap (5 sends -> 6th fails 429 even past 60s cooldown)
            now = datetime.now(timezone.utc)
            with self._TestSessionLocal() as db:
                db.query(PhoneVerificationModel).filter(
                    PhoneVerificationModel.phone_e164 == e164
                ).update({"created_at": now - timedelta(seconds=120)})
                for idx in range(4):
                    db.add(
                        PhoneVerificationModel(
                            id=f"pver_cap_{idx}_{uuid.uuid4().hex[:6]}",
                            phone_e164=e164,
                            code=hash_otp_code("111222"),
                            verification_type="signup",
                            expires_at=now + timedelta(minutes=8),
                            attempts=0,
                            max_attempts=5,
                            is_used=True,
                            delivery_status="sent",
                            provider="twilio",
                            created_at=now - timedelta(minutes=3 + idx),
                        )
                    )
                db.commit()

            r_cap = self.client.post(
                "/api/v1/auth/phone/send-code",
                json={"country_code": "+91", "phone_number": num, "verification_type": "signup"},
            )
            self.assertEqual(r_cap.status_code, 429)

        # 4. Expired OTP is rejected cleanly
        exp_num = f"94{uuid.uuid4().int % 100000000:08d}"
        exp_e164 = f"+91{exp_num}"
        with self._TestSessionLocal() as db:
            db.add(
                PhoneVerificationModel(
                    id=f"pver_exp_{uuid.uuid4().hex[:6]}",
                    phone_e164=exp_e164,
                    code=hash_otp_code("777888"),
                    verification_type="signup",
                    expires_at=datetime.now(timezone.utc) - timedelta(minutes=1),
                    attempts=0,
                    max_attempts=5,
                    is_used=False,
                    delivery_status="sent",
                    provider="twilio",
                    created_at=datetime.now(timezone.utc) - timedelta(minutes=11),
                )
            )
            db.commit()

        r_exp = self.client.post(
            "/api/v1/auth/phone/verify-code",
            json={
                "country_code": "+91",
                "phone_number": exp_num,
                "code": "777888",
                "full_name": "Expired User",
                "verification_type": "signup",
            },
        )
        self.assertEqual(r_exp.status_code, 400)

    def test_05_sms_provider_failures_fail_closed_with_no_console_bypass(self) -> None:
        fail_num = f"93{uuid.uuid4().int % 100000000:08d}"
        fail_e164 = f"+91{fail_num}"

        # 1. Missing / placeholder SMS config fails closed (503) even in development
        with patch.dict(
            os.environ,
            {
                "ENVIRONMENT": "development",
                "ALLOW_DEV_CONSOLE_OTP": "true",
                "SMS_PROVIDER": "twilio",
                "TWILIO_ACCOUNT_SID": "CHANGE_ME_TWILIO_ACCOUNT_SID",
                "TWILIO_AUTH_TOKEN": "",
                "TWILIO_FROM_NUMBER": "",
            },
        ):
            r_unconf = self.client.post(
                "/api/v1/auth/phone/send-code",
                json={"country_code": "+91", "phone_number": fail_num, "verification_type": "signup"},
            )
            self.assertEqual(r_unconf.status_code, 503)

        # 2. HTTP 500 or network failure from Twilio fails closed (503) with zero broken DB records
        def _failing_client(*_a, **_kw):
            cm = MagicMock()
            cl = MagicMock()
            resp = MagicMock()
            resp.status_code = 500
            resp.content = b'{"message":"Upstream gateway error"}'
            cl.post.return_value = resp
            cm.__enter__.return_value = cl
            cm.__exit__.return_value = False
            return cm

        with patch.dict(os.environ, self._twilio_env()), patch(
            "backend.app.sms.httpx.Client", side_effect=_failing_client
        ):
            r_fail = self.client.post(
                "/api/v1/auth/phone/send-code",
                json={"country_code": "+91", "phone_number": fail_num, "verification_type": "signup"},
            )
            self.assertEqual(r_fail.status_code, 503)

        with self._TestSessionLocal() as db:
            self.assertEqual(
                db.query(PhoneVerificationModel)
                .filter(PhoneVerificationModel.phone_e164 == fail_e164)
                .count(),
                0,
            )

        # 3. Verify nginx template covers phone OTP rate limits
        nginx_conf = (
            Path(__file__).resolve().parent.parent / "deploy" / "nginx" / "nginx.https.conf.template"
        ).read_text(encoding="utf-8")
        self.assertIn("location = /api/v1/auth/phone/send-code", nginx_conf)
        self.assertIn("location = /api/v1/auth/phone/verify-code", nginx_conf)

    def test_06_configuration_diagnostics_msg91_defaults_gmail_app_pw_and_startup_logs(self) -> None:
        # 1. MSG91 is default SMS provider, SMS_ENABLED=false disables cleanly without leaking secrets
        with patch.dict(
            os.environ,
            {
                "SMS_PROVIDER": "",
                "SMS_ENABLED": "false",
                "MSG91_AUTH_KEY": "",
                "MSG91_TEMPLATE_ID": "",
                "MSG91_SENDER_ID": "",
            },
        ):
            self.assertEqual(sms_mod.get_sms_provider(), "msg91")
            st = self.client.get("/api/v1/auth/sms-status").json()
            self.assertEqual(st["provider"], "msg91")
            self.assertEqual(st["delivery_mode"], "disabled")
            self.assertFalse(st["is_configured"])

            r_dis = self.client.post(
                "/api/v1/auth/phone/send-code",
                json={"country_code": "+91", "phone_number": "9876543210", "verification_type": "signup"},
            )
            self.assertEqual(r_dis.status_code, 503)
            self.assertIn("disabled", r_dis.json()["detail"].lower())

        # 2. Missing MSG91 credentials list exact missing fields without fake success
        with patch.dict(
            os.environ,
            {
                "SMS_PROVIDER": "msg91",
                "SMS_ENABLED": "true",
                "MSG91_AUTH_KEY": "CHANGE_ME_MSG91_AUTH_KEY",
                "MSG91_TEMPLATE_ID": "",
                "MSG91_SENDER_ID": "CHANGE_ME_MSG91_SENDER_ID",
            },
        ):
            diag = sms_mod.get_sms_config_diagnostics()
            self.assertFalse(diag["configured"])
            self.assertIn("MSG91_AUTH_KEY", diag["missing_fields"])
            self.assertIn("MSG91_TEMPLATE_ID", diag["missing_fields"])
            self.assertIn("MSG91_SENDER_ID", diag["missing_fields"])

            r_cfg = self.client.post(
                "/api/v1/auth/phone/send-code",
                json={"country_code": "+91", "phone_number": "9876543210", "verification_type": "signup"},
            )
            self.assertEqual(r_cfg.status_code, 503)
            self.assertIn("not configured", r_cfg.json()["detail"].lower())
            self.assertIn("MSG91_AUTH_KEY", r_cfg.json()["detail"])

        # 3. Distinguishable MSG91 provider delivery error when credentials are present
        def _msg91_401(*_a, **_kw):
            cm = MagicMock()
            cl = MagicMock()
            resp = MagicMock()
            resp.status_code = 401
            resp.content = b'{"type":"error","message":"Authentication failure"}'
            resp.json.return_value = {"type": "error", "message": "Authentication failure"}
            cl.post.return_value = resp
            cm.__enter__.return_value = cl
            cm.__exit__.return_value = False
            return cm

        with patch.dict(os.environ, {**self._msg91_env(), "SMS_ENABLED": "true"}), patch(
            "backend.app.sms.httpx.Client", side_effect=_msg91_401
        ):
            r_gw_err = self.client.post(
                "/api/v1/auth/phone/send-code",
                json={"country_code": "+91", "phone_number": "9876543211", "verification_type": "signup"},
            )
            self.assertEqual(r_gw_err.status_code, 503)
            self.assertIn("delivery failed", r_gw_err.json()["detail"].lower())
            self.assertNotIn("msg91_test_only_auth_key_value", r_gw_err.text)

        # 4. Gmail 16-char App Password spacing normalization & startup readiness logging without secret leakage
        buf = io.StringIO()
        with patch.dict(
            os.environ,
            {
                "ENVIRONMENT": "production",
                "JWT_SECRET_KEY": "phase7e_test_only_strong_secret_key_never_use_in_production_xyz",
                "CORS_ORIGINS": "https://app.rovana.example",
                "ALLOW_DEV_CONSOLE_OTP": "false",
                "ALLOW_RUNTIME_SMTP_CONFIG": "false",
                "SMTP_HOST": "smtp.gmail.com",
                "SMTP_PORT": "587",
                "SMTP_USERNAME": "founder@rovana.example",
                "SMTP_PASSWORD": "abcd efgh ijkl mnop",
                "SMTP_FROM_EMAIL": "founder@rovana.example",
                "SMTP_TLS": "true",
                "SMTP_SSL": "false",
                **self._msg91_env(),
                "SMS_ENABLED": "true",
            },
        ), patch("sys.stdout", new=buf):
            _host, _port, _user, resolved_pw, _from = mailer_mod.get_effective_smtp_config()
            self.assertEqual(resolved_pw, "abcdefghijklmnop")
            self.assertTrue(mailer_mod.is_valid_smtp_config())
            main_mod.validate_production_configuration()
            readiness = main_mod.log_configuration_readiness()
            self.assertTrue(readiness["smtp"]["configured"])
            self.assertTrue(readiness["sms"]["configured"])

        out_logs = buf.getvalue()
        self.assertIn("email_otp=CONFIGURED", out_logs)
        self.assertIn("sms_otp=CONFIGURED (provider=MSG91)", out_logs)
        self.assertNotIn("abcdefghijklmnop", out_logs)
        self.assertNotIn("msg91_test_only_auth_key_value", out_logs)

    def test_07_dev_browser_otp_only_in_development_and_blocked_in_production(self) -> None:
        # 1. Production MUST reject ALLOW_DEV_BROWSER_OTP=true at startup & disable helper
        with patch.dict(
            os.environ,
            {
                "ENVIRONMENT": "production",
                "JWT_SECRET_KEY": "phase7e_test_only_strong_secret_key_never_use_in_production_xyz",
                "CORS_ORIGINS": "https://app.rovana.example",
                "ALLOW_DEV_CONSOLE_OTP": "false",
                "ALLOW_DEV_BROWSER_OTP": "true",
                "ALLOW_RUNTIME_SMTP_CONFIG": "false",
                "SMTP_HOST": "smtp.rovana.example",
                "SMTP_PORT": "587",
                "SMTP_USERNAME": "mailer@rovana.example",
                "SMTP_PASSWORD": "test-only-smtp-password",
                "SMTP_FROM_EMAIL": "noreply@rovana.example",
            },
        ):
            self.assertFalse(mailer_mod.is_dev_browser_otp_enabled())
            self.assertFalse(sms_mod.is_dev_browser_sms_otp_enabled())
            with self.assertRaises(RuntimeError):
                main_mod.validate_production_configuration()

        # 2. Local development with ALLOW_DEV_BROWSER_OTP=true lets user verify email & mobile without external creds
        dev_email = f"local_preview_{uuid.uuid4().hex[:8]}@rovana.local"
        dev_num = f"92{uuid.uuid4().int % 100000000:08d}"
        with patch.dict(
            os.environ,
            {
                "ENVIRONMENT": "development",
                "ALLOW_DEV_BROWSER_OTP": "true",
                "ALLOW_DEV_CONSOLE_OTP": "false",
                "SMS_ENABLED": "true",
                "SMTP_HOST": "",
                "SMTP_USERNAME": "",
                "SMTP_PASSWORD": "",
                "SMTP_FROM_EMAIL": "",
                "MSG91_AUTH_KEY": "",
                "MSG91_TEMPLATE_ID": "",
                "MSG91_SENDER_ID": "",
            },
        ):
            em_send = self.client.post(
                "/api/v1/auth/send-code",
                json={"email": dev_email, "verification_type": "signup"},
            )
            self.assertEqual(em_send.status_code, 200, em_send.text)
            em_json = em_send.json()
            self.assertEqual(em_json["delivery_mode"], "dev_browser")
            self.assertEqual(len(em_json["dev_otp_code"]), 6)

            em_verify = self.client.post(
                "/api/v1/auth/verify-code",
                json={"email": dev_email, "code": em_json["dev_otp_code"], "full_name": "Preview Commuter"},
            )
            self.assertEqual(em_verify.status_code, 200, em_verify.text)
            self.assertTrue(em_verify.json()["token"])

            ph_send = self.client.post(
                "/api/v1/auth/phone/send-code",
                json={"country_code": "+91", "phone_number": dev_num, "verification_type": "signup"},
            )
            self.assertEqual(ph_send.status_code, 200, ph_send.text)
            ph_json = ph_send.json()
            self.assertEqual(ph_json["delivery_mode"], "dev_browser")
            self.assertEqual(len(ph_json["dev_otp_code"]), 6)

            ph_verify = self.client.post(
                "/api/v1/auth/phone/verify-code",
                json={
                    "country_code": "+91",
                    "phone_number": dev_num,
                    "code": ph_json["dev_otp_code"],
                    "full_name": "Preview Mobile",
                    "verification_type": "signup",
                },
            )
            self.assertEqual(ph_verify.status_code, 200, ph_verify.text)
            self.assertTrue(ph_verify.json()["token"])
            self.assertTrue(ph_verify.json()["user"]["phone_verified"])


if __name__ == "__main__":
    unittest.main()
