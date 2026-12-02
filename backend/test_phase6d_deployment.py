"""
Phase 6D Deployment Artifacts, Reverse Proxy, Backup/Restore & PostgreSQL Portability Tests.
Runs completely isolated from backend/app/rovana.db without requiring Docker, Nginx, or PostgreSQL daemons.
"""

import os
from pathlib import Path
import re
import sqlite3
import tempfile
import unittest

from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable

from backend.app.database import engine_kwargs
from backend.app.models import (
    DriverModel,
    LocationModel,
    MatchOfferModel,
    NotificationModel,
    RideRequestModel,
    TripBookingModel,
    TripLocationPointModel,
    TripModel,
    TripStopModel,
    TripTrackingSessionModel,
    UserModel,
    VehicleModel,
)
from backend.app.repositories import booking_repo
from scripts.db.backup_sqlite import backup_sqlite_database
from scripts.db.postgres_backup_restore import (
    build_pg_dump_command,
    build_pg_restore_command,
)
from scripts.db.restore_sqlite import restore_sqlite_database

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestPhase6DDeploymentAndPortability(unittest.TestCase):
    def test_01_docker_compose_nginx_and_env_deploy_artifacts(self):
        dockerignore = (REPO_ROOT / ".dockerignore").read_text(encoding="utf-8")
        for pat in (".env", "*.db", "*.db-wal", "*.db-shm", "backend/backups/", "frontend/node_modules/"):
            self.assertIn(pat, dockerignore)

        backend_df = (REPO_ROOT / "backend" / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("USER rovana", backend_df)
        self.assertIn('ENTRYPOINT ["python", "/app/backend/docker_entrypoint.py"]', backend_df)
        self.assertIn('"--workers", "1"', backend_df)
        self.assertIn("/api/v1/ready", backend_df)
        self.assertNotIn("COPY .env", backend_df)

        frontend_df = (REPO_ROOT / "frontend" / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("USER nextjs", frontend_df)
        self.assertIn("NEXT_OUTPUT_STANDALONE=true", frontend_df)
        self.assertIn("/manifest.webmanifest", frontend_df)
        self.assertNotIn("JWT_SECRET_KEY", frontend_df)

        compose = (REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
        self.assertIn("${JWT_SECRET_KEY:?JWT_SECRET_KEY must be set", compose)
        self.assertIn("${CORS_ORIGINS:?CORS_ORIGINS must define explicit frontend origin(s)}", compose)
        self.assertIn("${POSTGRES_PASSWORD:?POSTGRES_PASSWORD must be set", compose)
        self.assertIn('profiles: ["postgres"]', compose)
        self.assertNotIn("redis", compose.lower())
        # Ensure postgres and backend only use internal network & never publish ports publicly
        self.assertNotIn("5432:5432", compose)
        self.assertNotIn("8000:8000", compose)
        self.assertNotIn("3000:3000", compose)
        # Ensure Docker Compose forwards both SMTP and MSG91/Twilio SMS env vars to backend
        backend_section = compose.split("\n  backend:\n")[1].split("\n  # Optional future PostgreSQL")[0]
        for env_key in (
            "SMTP_HOST",
            "SMTP_PORT",
            "SMTP_USERNAME",
            "SMTP_PASSWORD",
            "SMTP_FROM_EMAIL",
            "SMS_ENABLED",
            "SMS_PROVIDER",
            "MSG91_AUTH_KEY",
            "MSG91_TEMPLATE_ID",
            "MSG91_SENDER_ID",
        ):
            self.assertIn(env_key, backend_section)
        # Frontend container must never receive backend SMTP or SMS secrets
        frontend_section = compose.split("\n  frontend:\n")[1].split("\n  backend:\n")[0]
        self.assertNotIn("SMTP_PASSWORD", frontend_section)
        self.assertNotIn("MSG91_AUTH_KEY", frontend_section)

        nginx_conf = (REPO_ROOT / "deploy" / "nginx" / "nginx.conf").read_text(encoding="utf-8")
        self.assertIn("server_tokens off;", nginx_conf)
        self.assertIn("location ~ ^/api/v1/trips/[^/]+/tracking/ws$", nginx_conf)
        self.assertIn("proxy_set_header Upgrade $http_upgrade;", nginx_conf)
        self.assertIn("proxy_set_header Connection $connection_upgrade;", nginx_conf)
        # Ensure WebSocket location re-declares forwarding headers instead of losing parent server headers
        ws_block = nginx_conf.split("location ~ ^/api/v1/trips/[^/]+/tracking/ws$")[1].split("}")[0]
        self.assertIn("proxy_set_header Host $host;", ws_block)
        self.assertIn("proxy_set_header X-Real-IP $remote_addr;", ws_block)
        self.assertIn("proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;", ws_block)
        self.assertIn("proxy_set_header X-Forwarded-Proto $scheme;", ws_block)
        self.assertIn("proxy_read_timeout 3600s;", nginx_conf)
        self.assertIn("limit_req_zone $binary_remote_addr zone=rovana_auth_send_limit:10m rate=5r/m;", nginx_conf)
        self.assertIn("limit_req_zone $binary_remote_addr zone=rovana_auth_verify_limit:10m rate=12r/m;", nginx_conf)
        self.assertIn("limit_req_status 429;", nginx_conf)
        self.assertIn("location = /api/v1/auth/send-code", nginx_conf)
        self.assertIn("location = /api/v1/auth/verify-code", nginx_conf)
        self.assertIn("location /api/", nginx_conf)
        self.assertIn("location = /sw.js", nginx_conf)
        # Ensure active HTTP block does NOT emit HSTS without TLS
        active_lines = [
            ln for ln in nginx_conf.splitlines() if not ln.lstrip().startswith("#")
        ]
        self.assertNotIn("Strict-Transport-Security", "\n".join(active_lines))

        env_deploy = (REPO_ROOT / ".env.deploy.example").read_text(encoding="utf-8")
        self.assertIn("ENVIRONMENT=production", env_deploy)
        self.assertIn("JWT_SECRET_KEY=CHANGE_ME", env_deploy)
        self.assertIn("CORS_ORIGINS=https://", env_deploy)
        self.assertIn("NEXT_PUBLIC_API_URL=https://", env_deploy)
        self.assertIn("ENABLE_HTTPS=true", env_deploy)
        self.assertIn("ENABLE_HSTS=true", env_deploy)
        self.assertIn("TLS_CERT_PATH=/etc/nginx/certs/fullchain.pem", env_deploy)
        self.assertIn("TLS_KEY_PATH=/etc/nginx/certs/privkey.pem", env_deploy)
        self.assertIn("ALLOW_RUNTIME_SMTP_CONFIG=false", env_deploy)
        self.assertIn("ALLOW_DEV_CONSOLE_OTP=false", env_deploy)
        self.assertIn("EXPOSE_API_DOCS=false", env_deploy)
        self.assertNotIn("postgresql://postgres:postgres@", env_deploy)

    def test_02_isolated_sqlite_wal_backup_and_restore_safeguards(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            src = tmp / "source_wal.db"
            bak = tmp / "backups" / "source_wal_bak.db"
            tgt = tmp / "restore_target.db"

            # Create isolated WAL-mode DB with FK constraints
            conn = sqlite3.connect(str(src))
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, label TEXT NOT NULL)")
            conn.execute("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)")
            conn.execute("INSERT INTO alembic_version VALUES ('a1f3c5d7e901')")
            conn.execute("INSERT INTO items VALUES (1, 'Rovana Test Row')")
            conn.commit()
            conn.close()

            # 1. Online WAL-safe backup succeeds cleanly
            res = backup_sqlite_database(src, bak)
            self.assertEqual(res["integrity_check"], [("ok",)])
            self.assertEqual(res["foreign_key_check"], [])
            self.assertEqual(res["alembic_version"], [("a1f3c5d7e901",)])

            # 2. Backup refuses silent overwrite without --force
            with self.assertRaises(FileExistsError):
                backup_sqlite_database(src, bak)

            # 3. Restore defaults to verify-only without creating/modifying target
            dry = restore_sqlite_database(bak, tgt)
            self.assertFalse(dry["restored"])
            self.assertFalse(tgt.exists())

            # 4. Restoring onto existing target without --confirm-overwrite is blocked
            tgt_conn = sqlite3.connect(str(tgt))
            tgt_conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, label TEXT NOT NULL)")
            tgt_conn.execute("INSERT INTO items VALUES (99, 'Old Row')")
            tgt_conn.commit()
            tgt_conn.close()

            with self.assertRaises(FileExistsError):
                restore_sqlite_database(bak, tgt, execute=True, confirm_overwrite=False)

            # 5. Confirmed restore replaces target AND preserves pre-restore snapshot
            executed = restore_sqlite_database(
                bak, tgt, execute=True, confirm_overwrite=True
            )
            self.assertTrue(executed["restored"])
            self.assertIsNotNone(executed["safety_snapshot"])
            self.assertTrue(Path(executed["safety_snapshot"]).exists())

            check_conn = sqlite3.connect(str(tgt))
            rows = check_conn.execute("SELECT label FROM items").fetchall()
            check_conn.close()
            self.assertEqual(rows, [("Rovana Test Row",)])

        dump_cmd = build_pg_dump_command(Path("rovana.dump"))
        self.assertEqual(dump_cmd[:2], ["pg_dump", "--format=custom"])
        rest_cmd = build_pg_restore_command(Path("rovana.dump"), clean=True)
        self.assertIn("--exit-on-error", rest_cmd)
        self.assertIn("--clean", rest_cmd)

    def test_03_postgresql_dialect_portability_and_blocker_detection(self):
        pg_dialect = postgresql.dialect()

        # Verify all normalized & extended tables compile cleanly to PostgreSQL DDL without SQLite boolean literals
        for model in (
            UserModel,
            LocationModel,
            DriverModel,
            VehicleModel,
            RideRequestModel,
            TripModel,
            MatchOfferModel,
            TripBookingModel,
            TripStopModel,
            NotificationModel,
            TripTrackingSessionModel,
            TripLocationPointModel,
        ):
            ddl = str(CreateTable(model.__table__).compile(dialect=pg_dialect))
            self.assertIn("CREATE TABLE", ddl)
            self.assertNotIn("BOOLEAN DEFAULT 1", ddl)
            self.assertNotIn("BOOLEAN DEFAULT 0", ddl)
            self.assertNotIn("is_read = 0", ddl)

        # Phase 4A/4B migrations now use portable sa.true()/sa.false()/NOT is_read
        m4a = (
            REPO_ROOT
            / "backend"
            / "alembic"
            / "versions"
            / "4f8c2a9b1e30_admin_user_suspension_phase4a.py"
        ).read_text(encoding="utf-8")
        self.assertIn("sa.true()", m4a)
        self.assertNotIn("sa.text('1')", m4a)

        m4b = (
            REPO_ROOT
            / "backend"
            / "alembic"
            / "versions"
            / "8d2b4e6f9a10_persistent_notifications_phase4b.py"
        ).read_text(encoding="utf-8")
        self.assertIn("sa.false()", m4b)
        self.assertIn("NOT is_read OR read_at IS NOT NULL", m4b)
        self.assertNotIn("sa.text('0')", m4b)
        self.assertNotIn("is_read = 0", m4b)

        # Verify SQLite pragma kwargs only attach to sqlite engine config
        self.assertIn("check_same_thread", engine_kwargs.get("connect_args", {}))

        # Verify booking_repo uses targeted FOR UPDATE(of=...) locking on postgresql dialect
        class _FakeQuery:
            def __init__(self):
                self.for_update_of = None
            def options(self, *_a):
                return self
            def filter(self, *_a):
                return self
            def with_for_update(self, of=None):
                self.for_update_of = of
                return self
            def first(self):
                return None

        class _FakeDialect:
            name = "postgresql"

        class _FakeBind:
            dialect = _FakeDialect()

        fake_q = _FakeQuery()

        class _FakeSession:
            bind = _FakeBind()
            def query(self, *_a):
                return fake_q

        booking_repo.lock_trip_for_write(_FakeSession(), "tr_test")
        self.assertIs(fake_q.for_update_of, TripModel)

        fake_q_offer = _FakeQuery()
        fake_q_req = _FakeQuery()

        class _MultiSession:
            bind = _FakeBind()
            def query(self, model_cls):
                return fake_q_offer if model_cls is MatchOfferModel else fake_q_req

        booking_repo.get_offer_for_booking(_MultiSession(), "off_1", for_update=True)
        self.assertIs(fake_q_offer.for_update_of, MatchOfferModel)
        booking_repo.lock_ride_request_for_write(_MultiSession(), "req_1")
        self.assertIs(fake_q_req.for_update_of, RideRequestModel)

    def test_04_https_tls_redirect_websocket_and_hsts_safeguards(self):
        https_tpl = (REPO_ROOT / "deploy" / "nginx" / "nginx.https.conf.template").read_text(
            encoding="utf-8"
        )
        # Port 80 redirects all HTTP traffic to HTTPS without emitting HSTS on HTTP
        port80_block = https_tpl.split("listen 80;")[1].split("listen 443 ssl;")[0]
        self.assertIn("return 301 https://$host$request_uri;", port80_block)
        self.assertNotIn("Strict-Transport-Security", port80_block)

        # Port 443 TLS listener terminates external cert/key and enables HSTS + HTTP/2
        port443_block = https_tpl.split("listen 443 ssl;")[1]
        self.assertIn("http2 on;", port443_block)
        self.assertIn("ssl_certificate     ${TLS_CERT_PATH};", port443_block)
        self.assertIn("ssl_certificate_key ${TLS_KEY_PATH};", port443_block)
        self.assertIn("ssl_protocols       TLSv1.2 TLSv1.3;", port443_block)
        self.assertIn(
            'add_header Strict-Transport-Security "max-age=31536000; includeSubDomains" always;',
            port443_block,
        )

        # WebSocket proxy headers, upgrades, and timeouts preserved cleanly over HTTPS/WSS
        self.assertIn("location ~ ^/api/v1/trips/[^/]+/tracking/ws$", port443_block)
        ws_https = port443_block.split("location ~ ^/api/v1/trips/[^/]+/tracking/ws$")[1].split("}")[0]
        for required_hdr in (
            "proxy_pass http://rovana_backend;",
            "proxy_set_header Host $host;",
            "proxy_set_header X-Real-IP $remote_addr;",
            "proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;",
            "proxy_set_header X-Forwarded-Proto $scheme;",
            "proxy_set_header Upgrade $http_upgrade;",
            "proxy_set_header Connection $connection_upgrade;",
            "proxy_read_timeout 3600s;",
            "proxy_send_timeout 3600s;",
            "proxy_buffering off;",
        ):
            self.assertIn(required_hdr, ws_https)

        # OTP rate-limit locations and HSTS preservation in sub-locations with add_header
        self.assertIn("location = /api/v1/auth/send-code", port443_block)
        self.assertIn("location = /api/v1/auth/verify-code", port443_block)
        self.assertIn("location = /sw.js", port443_block)
        self.assertIn("location /api/", port443_block)

        # Entrypoint script uses LF endings, verifies cert/key existence on ENABLE_HTTPS=true, and preserves HTTP mode
        start_sh_bytes = (REPO_ROOT / "deploy" / "nginx" / "start_nginx.sh").read_bytes()
        self.assertNotIn(b"\r", start_sh_bytes)
        start_sh = start_sh_bytes.decode("utf-8")
        self.assertIn('if [ "$ENABLE_HTTPS" = "true" ]', start_sh)
        self.assertIn('if [ ! -s "$TLS_CERT_PATH" ] || [ ! -s "$TLS_KEY_PATH" ]', start_sh)
        self.assertIn("envsubst '${SERVER_NAME} ${TLS_CERT_PATH} ${TLS_KEY_PATH}'", start_sh)
        self.assertIn("cp /etc/nginx/rovana-http.conf /etc/nginx/nginx.conf", start_sh)
        self.assertNotIn("openssl req", start_sh.lower())

        # Docker Compose exposes 80/443 on proxy only and mounts external TLS certs read-only
        compose = (REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
        self.assertIn('"80:80"', compose)
        self.assertIn('"443:443"', compose)
        self.assertIn("${TLS_CERTS_DIR:-./deploy/nginx/certs}:/etc/nginx/certs:ro", compose)
        self.assertIn("ENABLE_HTTPS: ${ENABLE_HTTPS:-false}", compose)

        # Ensure zero cert/key material committed and both .gitignore + .dockerignore exclude certs/keys
        for ignore_name in (".gitignore", ".dockerignore"):
            ig = (REPO_ROOT / ignore_name).read_text(encoding="utf-8")
            for pat in ("*.pem", "*.key", "*.crt"):
                self.assertIn(pat, ig)
        certs_dir = REPO_ROOT / "deploy" / "nginx" / "certs"
        self.assertTrue(certs_dir.is_dir())
        self.assertEqual([p.name for p in certs_dir.iterdir()], [".gitkeep"])
