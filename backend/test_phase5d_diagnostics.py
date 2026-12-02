"""
Phase 5D Tracking Operational Readiness, Observability & Diagnostics Test Suite:
- Bounded in-memory event ring buffer & privacy-safe logging (zero GPS/JWT/PII)
- GPS & WebSocket rejection classification, lifecycle events, and cleanup failure tracking
- Admin operational endpoint RBAC (`GET /api/v1/admin/tracking/health`: 401, 403 pax/driver, 200 admin)
- Live DB + WS health aggregation (active, live, stale, awaiting GPS, paused, subscribers, degraded/warning/healthy)
- Complete fault isolation when diagnostics recording fails
"""

import logging
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from starlette.websockets import WebSocketDisconnect

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import backend.app.database as app_db  # noqa: E402
from backend.app.auth_jwt import create_access_token  # noqa: E402
from backend.app.main import app  # noqa: E402
from backend.app.models import TripTrackingSessionModel, UserModel  # noqa: E402
from backend.app.services import tracking_service  # noqa: E402
from backend.app.services.tracking_diagnostics import (  # noqa: E402
    TrackingDiagnosticsRecorder,
    tracking_diagnostics,
)
from backend.app.services.tracking_ws import tracking_ws_manager  # noqa: E402


class TestPhase5DDiagnostics(unittest.TestCase):
    """Isolated SQLite WAL suite verifying Phase 5D observability & admin health diagnostics."""

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix="rovana_phase5d_test_")
        cls._db_path = os.path.join(cls._tmpdir, "phase5d_diagnostics.db")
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

        import backend.app.main as main_mod

        main_mod.engine = cls._test_engine
        main_mod.SessionLocal = cls._TestSessionLocal

        def _override_get_db():
            db = cls._TestSessionLocal()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[app_db.get_db] = _override_get_db
        cls._client_cm = TestClient(app)
        cls.client = cls._client_cm.__enter__()

    @classmethod
    def tearDownClass(cls):
        try:
            cls._client_cm.__exit__(None, None, None)
            app.dependency_overrides.pop(app_db.get_db, None)
            cls._test_engine.dispose()
            app_db.engine = cls._orig_engine
            app_db.SessionLocal = cls._orig_session_local
            import backend.app.main as main_mod

            main_mod.engine = cls._orig_engine
            main_mod.SessionLocal = cls._orig_session_local
        finally:
            shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        tracking_diagnostics.reset()

    def _create_user_with_token(
        self, prefix: str, full_name: str, role: str = "commuter"
    ):
        db = self._TestSessionLocal()
        try:
            uid = f"usr_{uuid.uuid4().hex[:10]}"
            email = f"{prefix}_{uid[-6:]}@phase5d.local"
            u = UserModel(
                id=uid,
                email=email,
                full_name=full_name,
                phone="+919820077777",
                role=role,
                is_verified=True,
                is_active=True,
            )
            db.add(u)
            db.commit()
            token = create_access_token(
                {"sub": uid, "email": email, "role": role, "name": full_name}
            )
            return token, uid, email
        finally:
            db.close()

    def _headers(self, token: str):
        return {"Authorization": f"Bearer {token}"}

    def _setup_driver_vehicle_and_trip(
        self, drv_tok: str, adm_tok: str, tag: str, dep_hours: int = 24
    ):
        r_drv = self.client.post(
            "/api/v1/drivers",
            json={
                "license_number": f"DL-{tag}",
                "license_expiry": (
                    datetime.now(timezone.utc) + timedelta(days=900)
                ).isoformat(),
                "experience_years": 5,
                "home_city": "Mumbai",
            },
            headers=self._headers(drv_tok),
        )
        self.assertEqual(r_drv.status_code, 201, r_drv.text)
        drv_id = r_drv.json()["id"]

        r_veh = self.client.post(
            "/api/v1/vehicles",
            json={
                "category": "Sedan",
                "make_model": "Tata Tigor",
                "plate_number": f"MH04-{tag}",
                "color": "Blue",
                "fuel_type": "EV",
                "total_seat_capacity": 5,
                "passenger_seat_capacity": 4,
                "luggage_capacity": 3,
                "wheelchair_accessible": False,
            },
            headers=self._headers(drv_tok),
        )
        self.assertEqual(r_veh.status_code, 201, r_veh.text)
        veh_id = r_veh.json()["id"]

        self.assertEqual(
            self.client.post(
                f"/api/v1/admin/fleet/drivers/{drv_id}/review",
                json={"decision": "approve", "reason": "Verified DL"},
                headers=self._headers(adm_tok),
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.post(
                f"/api/v1/admin/fleet/vehicles/{veh_id}/review",
                json={"decision": "approve", "reason": "Verified RC"},
                headers=self._headers(adm_tok),
            ).status_code,
            200,
        )

        dep_at = (datetime.now(timezone.utc) + timedelta(hours=dep_hours)).replace(
            microsecond=0
        )
        r_tr = self.client.post(
            "/api/v1/driver-trips",
            json={
                "vehicle_id": veh_id,
                "origin_location_id": "csmt",
                "destination_location_id": "airport_t2",
                "waypoint_location_ids": ["dadar"],
                "scheduled_departure_at": dep_at.isoformat(),
                "seat_capacity": 4,
            },
            headers=self._headers(drv_tok),
        )
        self.assertEqual(r_tr.status_code, 201, r_tr.text)
        return drv_id, veh_id, r_tr.json()["id"], dep_at

    def _book_passenger(self, p_tok: str, dep_at: datetime, target_trip_id: str):
        rr = self.client.post(
            "/api/v1/ride-requests",
            json={
                "pickup_location_id": "csmt",
                "drop_location_id": "airport_t2",
                "departure_at": dep_at.isoformat(),
                "time_window_mins": 30,
                "seat_count": 1,
            },
            headers=self._headers(p_tok),
        ).json()
        run = self.client.post(
            "/api/v1/match-offers/run",
            json={"request_id": rr["id"]},
            headers=self._headers(p_tok),
        ).json()
        off = next(o for o in run["offers"] if o.get("offer_type") == "shared_trip")
        bk = self.client.post(
            f"/api/v1/match-offers/{off['id']}/accept",
            headers=self._headers(p_tok),
        )
        self.assertIn(bk.status_code, (200, 201), bk.text)
        self.assertEqual(bk.json()["trip_id"], target_trip_id)
        return bk.json()["id"]

    def test_01_bounded_recorder_privacy_and_fault_isolation(self):
        recorder = TrackingDiagnosticsRecorder(max_events=10)
        with self.assertLogs("rovana.tracking.obs", level=logging.INFO) as logs:
            for i in range(25):
                recorder.record_event(
                    event_name="tracking_location_rejected",
                    category="ingestion",
                    severity="warning",
                    reason_code="invalid_coordinates",
                    trip_id=f"trip_secret_{i:02d}",
                    participant_role="driver",
                    detail_summary=f"Rejected bad fix #{i}",
                )

        snap = recorder.snapshot()
        self.assertEqual(snap["buffer_capacity"], 10)
        self.assertEqual(snap["buffer_size"], 10)
        self.assertEqual(snap["gps_rejections"], 25)
        self.assertEqual(len(snap["recent_events"]), 10)
        joined_logs = "\n".join(logs.output)
        self.assertIn("tracking_location_rejected", joined_logs)
        self.assertIn("invalid_coordinates", joined_logs)
        # Ensure trip refs are masked and zero coordinates/emails exist
        self.assertNotIn("trip_secret_01", joined_logs)

    def test_02_admin_tracking_health_rbac_metrics_classifications_and_isolation(self):
        adm_tok, _, adm_email = self._create_user_with_token("adm5d", "Ops Admin 5D", role="admin")
        drv_tok, _, drv_email = self._create_user_with_token("drv5d", "Driver 5D", role="driver")
        pax_tok, _, pax_email = self._create_user_with_token("pax5d", "Passenger 5D")

        _, _, trip_id, dep_at = self._setup_driver_vehicle_and_trip(
            drv_tok, adm_tok, "5D01", dep_hours=24
        )
        self._book_passenger(pax_tok, dep_at, trip_id)

        # 1. Endpoint strictly requires admin (401 unauth, 403 pax/driver)
        self.assertEqual(self.client.get("/api/v1/admin/tracking/health").status_code, 401)
        self.assertEqual(
            self.client.get(
                "/api/v1/admin/tracking/health", headers=self._headers(pax_tok)
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(
                "/api/v1/admin/tracking/health", headers=self._headers(drv_tok)
            ).status_code,
            403,
        )

        # Initial empty healthy state
        h0 = self.client.get(
            "/api/v1/admin/tracking/health", headers=self._headers(adm_tok)
        )
        self.assertEqual(h0.status_code, 200, h0.text)
        self.assertEqual(h0.json()["overall_status"], "healthy")
        self.assertEqual(h0.json()["in_progress_trips_count"], 0)

        # 2. Start trip & start tracking -> awaiting_gps_sessions_count == 1
        self.assertEqual(
            self.client.post(
                f"/api/v1/driver-trips/{trip_id}/start",
                headers=self._headers(drv_tok),
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.post(
                f"/api/v1/trips/{trip_id}/tracking/start",
                headers=self._headers(drv_tok),
            ).status_code,
            200,
        )

        h1 = self.client.get(
            "/api/v1/admin/tracking/health", headers=self._headers(adm_tok)
        ).json()
        self.assertEqual(h1["active_sessions_count"], 1)
        self.assertEqual(h1["awaiting_gps_sessions_count"], 1)
        self.assertEqual(h1["sessions_without_subscribers_count"], 1)

        # 3. Connect authorized passenger WS + trigger rejected WS & invalid GPS -> classified accurately
        with self.client.websocket_connect(f"/api/v1/trips/{trip_id}/tracking/ws") as ws_pax:
            ws_pax.send_json({"type": "auth", "token": pax_tok})
            self.assertEqual(ws_pax.receive_json()["type"], "tracking.snapshot")

            # Trigger unauthorized WS rejection (query-param token -> auth_failure)
            with self.assertRaises(WebSocketDisconnect):
                with self.client.websocket_connect(
                    f"/api/v1/trips/{trip_id}/tracking/ws?token={pax_tok}"
                ) as bad_ws:
                    bad_ws.receive_json()

            # Valid GPS update -> live_sessions_count == 1 & total_active_ws_connections == 1
            now_iso = datetime.now(timezone.utc).isoformat()
            self.assertEqual(
                self.client.post(
                    f"/api/v1/trips/{trip_id}/tracking/location",
                    json={"latitude": 19.0178, "longitude": 72.8478, "speed_mps": 10.0, "recorded_at": now_iso},
                    headers=self._headers(drv_tok),
                ).status_code,
                200,
            )
            self.assertEqual(ws_pax.receive_json()["type"], "tracking.location")

            # Invalid speed GPS rejection -> classified under invalid_speed & overall_status == 'warning'
            self.assertEqual(
                self.client.post(
                    f"/api/v1/trips/{trip_id}/tracking/location",
                    json={"latitude": 19.0180, "longitude": 72.8480, "speed_mps": 99.0, "recorded_at": now_iso},
                    headers=self._headers(drv_tok),
                ).status_code,
                422,
            )

            h2_resp = self.client.get(
                "/api/v1/admin/tracking/health", headers=self._headers(adm_tok)
            )
            self.assertEqual(h2_resp.status_code, 200)
            h2 = h2_resp.json()
            self.assertEqual(h2["overall_status"], "warning")
            self.assertEqual(h2["live_sessions_count"], 1)
            self.assertEqual(h2["total_active_ws_connections"], 1)
            self.assertEqual(h2["sessions_with_subscribers_count"], 1)
            self.assertGreaterEqual(h2["recent_gps_rejections_count"], 1)
            self.assertGreaterEqual(h2["recent_ws_rejections_count"], 1)
            gps_reasons = {r["reason_code"] for r in h2["gps_rejection_reasons"]}
            ws_reasons = {r["reason_code"] for r in h2["ws_rejection_reasons"]}
            self.assertIn("invalid_speed", gps_reasons)
            self.assertIn("auth_failure", ws_reasons)

            # Strictly verify privacy: zero coordinates, emails, or raw unmasked trip UUID in response
            h2_text = h2_resp.text
            for secret in ("19.0178", "72.8478", adm_email, drv_email, pax_email, trip_id):
                self.assertNotIn(secret, h2_text)

        # 4. Simulate stale GPS fix (> 45s old) -> stale_sessions_count == 1
        db = self._TestSessionLocal()
        try:
            sess = db.query(TripTrackingSessionModel).filter_by(trip_id=trip_id).first()
            sess.last_recorded_at = datetime.now(timezone.utc) - timedelta(seconds=90)
            db.commit()
        finally:
            db.close()

        h3 = self.client.get(
            "/api/v1/admin/tracking/health", headers=self._headers(adm_tok)
        ).json()
        self.assertEqual(h3["stale_sessions_count"], 1)
        self.assertEqual(h3["live_sessions_count"], 0)

        # 5. Pause + Resume + Diagnostic Failure Isolation: ingestion & lifecycle still work if diagnostics fail
        self.assertEqual(
            self.client.post(
                f"/api/v1/trips/{trip_id}/tracking/pause",
                headers=self._headers(drv_tok),
            ).status_code,
            200,
        )
        with patch.object(
            tracking_diagnostics,
            "record_event",
            side_effect=RuntimeError("Diagnostics crashed"),
        ):
            r_resume = self.client.post(
                f"/api/v1/trips/{trip_id}/tracking/start",
                headers=self._headers(drv_tok),
            )
            self.assertEqual(r_resume.status_code, 200)

        ev_names = [e["event_name"] for e in h3["recent_events"]]
        self.assertIn("tracking_session_started", ev_names)

        # 6. Cleanup failure -> overall_status becomes 'degraded'
        db = self._TestSessionLocal()
        try:
            with patch(
                "backend.app.repositories.tracking_repo.purge_all_points_for_trip",
                side_effect=RuntimeError("Disk error during purge"),
            ):
                ok = tracking_service.safe_terminate_trip_tracking(
                    db, trip_id, reason="Test cleanup fail"
                )
                self.assertFalse(ok)
        finally:
            db.close()

        h4 = self.client.get(
            "/api/v1/admin/tracking/health", headers=self._headers(adm_tok)
        ).json()
        self.assertEqual(h4["overall_status"], "degraded")
        self.assertEqual(h4["recent_cleanup_failures_count"], 1)

        # Final clean termination
        tracking_ws_manager.clear_trip_terminated(trip_id)
        db = self._TestSessionLocal()
        try:
            self.assertTrue(
                tracking_service.safe_terminate_trip_tracking(db, trip_id, reason="Clean finish")
            )
        finally:
            db.close()
        self.assertEqual(tracking_ws_manager.active_trip_subscriber_count(trip_id), 0)
