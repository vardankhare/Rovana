"""
Phase 6C Production Security & Deployment Readiness Verification Suite.
Tests isolated WAL SQLite + HTTP security headers, /api/v1/ready database probe,
CORS wildcard rejection, production configuration failsafes, and WebSocket origin checks.
"""

import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from backend.app.database import Base, get_db
from backend.app.main import (
    app,
    get_validated_cors_origins,
    is_production_environment,
    validate_production_configuration,
)
from backend.app.services.tracking_ws import _get_allowed_origins, is_ws_origin_allowed


class TestPhase6CSecurityReadiness(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.TemporaryDirectory()
        cls._db_path = os.path.join(cls._tmpdir.name, "phase6c_security.db")
        cls._db_url = "sqlite:///" + cls._db_path.replace("\\", "/")

        backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__)))
        env = dict(os.environ, DATABASE_URL=cls._db_url)
        res = subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=backend_dir,
            env=env,
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            raise RuntimeError(f"Alembic upgrade failed: {res.stderr}")

        cls._engine = create_engine(cls._db_url, connect_args={"check_same_thread": False})

        @event.listens_for(cls._engine, "connect")
        def _pragmas(conn, _):
            cur = conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA journal_mode=WAL")
            cur.close()

        cls._TestSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=cls._engine)

        def _override_get_db():
            db = cls._TestSessionLocal()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = _override_get_db
        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls):
        app.dependency_overrides.clear()
        cls._engine.dispose()
        cls._tmpdir.cleanup()

    def test_01_security_headers_and_readiness_endpoint(self):
        health = self.client.get("/api/v1/health")
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.headers.get("x-content-type-options"), "nosniff")
        self.assertEqual(health.headers.get("x-frame-options"), "DENY")
        self.assertEqual(
            health.headers.get("referrer-policy"), "strict-origin-when-cross-origin"
        )
        self.assertIn("geolocation=(self)", health.headers.get("permissions-policy", ""))
        self.assertEqual(health.headers.get("cache-control"), "no-store")

        ready = self.client.get("/api/v1/ready")
        self.assertEqual(ready.status_code, 200)
        self.assertEqual(ready.json()["status"], "ready")
        self.assertEqual(ready.json()["database"], "connected")

        # Simulated DB outage returns clean 503 without internal stack/config leakage
        class _BrokenSession:
            def execute(self, *_args, **_kwargs):
                raise RuntimeError("sqlite file locked / unreachable")

        def _broken_db():
            yield _BrokenSession()

        prev = app.dependency_overrides.get(get_db)
        app.dependency_overrides[get_db] = _broken_db
        try:
            down = self.client.get("/api/v1/ready")
            self.assertEqual(down.status_code, 503)
            self.assertEqual(down.json()["status"], "unavailable")
            self.assertNotIn("RuntimeError", down.text)
            self.assertNotIn("sqlite file locked", down.text)
        finally:
            if prev is not None:
                app.dependency_overrides[get_db] = prev

    def test_02_production_configuration_and_cors_ws_origin_failsafes(self):
        # Wildcard '*' in CORS_ORIGINS is strictly rejected
        with patch.dict(os.environ, {"CORS_ORIGINS": "*"}):
            with self.assertRaises(RuntimeError):
                get_validated_cors_origins()
            self.assertNotIn("*", _get_allowed_origins())
            self.assertFalse(is_ws_origin_allowed("https://evil.example"))

        # Production fails closed on insecure dev toggles, missing SMTP, & placeholder secret
        base_prod = {
            "ENVIRONMENT": "production",
            "CORS_ORIGINS": "https://app.rovana.example",
            "JWT_SECRET_KEY": "a" * 64,
            "ALLOW_DEV_CONSOLE_OTP": "false",
            "ALLOW_RUNTIME_SMTP_CONFIG": "false",
            "SMTP_HOST": "smtp.rovana.example",
            "SMTP_PORT": "587",
            "SMTP_USER": "noreply@rovana.example",
            "SMTP_PASSWORD": "test_only_smtp_password_not_real",
            "SMTP_FROM": "noreply@rovana.example",
        }
        with patch.dict(os.environ, base_prod):
            self.assertTrue(is_production_environment())
            validate_production_configuration()

        for bad_smtp in [
            {"SMTP_HOST": "", "SMTP_USER": "", "SMTP_PASSWORD": ""},
            {"SMTP_HOST": "smtp.example.com", "SMTP_USER": "your-email@gmail.com", "SMTP_PASSWORD": "CHANGE_ME"},
        ]:
            with patch.dict(os.environ, {**base_prod, **bad_smtp}):
                with self.assertRaises(RuntimeError):
                    validate_production_configuration()

        with patch.dict(os.environ, {**base_prod, "ALLOW_DEV_CONSOLE_OTP": "true"}):
            with self.assertRaises(RuntimeError):
                validate_production_configuration()

        with patch.dict(os.environ, {**base_prod, "ALLOW_RUNTIME_SMTP_CONFIG": "true"}):
            with self.assertRaises(RuntimeError):
                validate_production_configuration()

        with patch.dict(os.environ, {**base_prod, "CORS_ORIGINS": ""}):
            with self.assertRaises(RuntimeError):
                validate_production_configuration()

        with patch.dict(
            os.environ,
            {**base_prod, "JWT_SECRET_KEY": "replace-with-secure-64-char-random-hex-secret"},
        ):
            with self.assertRaises(RuntimeError):
                validate_production_configuration()

        # HTTPS / HSTS consistency guards in production
        with patch.dict(
            os.environ,
            {**base_prod, "ENABLE_HTTPS": "false", "ENABLE_HSTS": "true"},
        ):
            with self.assertRaises(RuntimeError):
                validate_production_configuration()

        with patch.dict(
            os.environ,
            {
                **base_prod,
                "ENABLE_HTTPS": "true",
                "ENABLE_HSTS": "true",
                "CORS_ORIGINS": "http://app.rovana.example",
            },
        ):
            with self.assertRaises(RuntimeError):
                validate_production_configuration()

        with patch.dict(
            os.environ,
            {
                **base_prod,
                "ENABLE_HTTPS": "true",
                "ENABLE_HSTS": "true",
                "NEXT_PUBLIC_API_URL": "http://app.rovana.example/api/v1",
            },
        ):
            with self.assertRaises(RuntimeError):
                validate_production_configuration()

        with patch.dict(
            os.environ,
            {
                **base_prod,
                "ENABLE_HTTPS": "true",
                "ENABLE_HSTS": "true",
                "CORS_ORIGINS": "https://app.rovana.example",
                "NEXT_PUBLIC_API_URL": "https://app.rovana.example/api/v1",
            },
        ):
            validate_production_configuration()

        # Local development remains operational over HTTP
        with patch.dict(
            os.environ,
            {"ENVIRONMENT": "development", "CORS_ORIGINS": "http://localhost:3000"},
        ):
            self.assertFalse(is_production_environment())
            validate_production_configuration()
