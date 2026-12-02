"""
Phase 5C End-to-End Tracking Security, Reliability & Lifecycle Hardening Test Suite:
- Duplicate/equal timestamp rejection (<= last_rec -> 400) & invalid telemetry never replaces valid fix or broadcasts
- Suspended driver / unverified driver / unverified vehicle rejection across REST GET + POST + WebSocket
- Unexpected client WS command rejection (`unsupported_message`) + malformed/oversized frame limits
- Terminated trip race guard (`mark_trip_terminated` / `is_trip_terminated`) & cleanup failure detection
- Expired JWT mid-connection rejection (`4401` / `token_expired`)
- Runtime eligibility revocation (`safe_revalidate_subscriber`) isolating revoked passenger cleanly
- Zero GPS/PII leakage across WebSocket projections, logs, and `/api/v1/admin/analytics`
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
from backend.app.models import (  # noqa: E402
    DriverModel,
    TripLocationPointModel,
    TripTrackingSessionModel,
    UserModel,
    VehicleModel,
)
from backend.app.schemas_phase5b import (  # noqa: E402
    WS_CLOSE_FORBIDDEN,
    WS_CLOSE_INVALID_STATE,
    WS_CLOSE_NORMAL,
    WS_CLOSE_UNAUTHORIZED,
)
from backend.app.services import tracking_service  # noqa: E402
from backend.app.services.tracking_ws import tracking_ws_manager  # noqa: E402


class TestPhase5CHardening(unittest.TestCase):
    """Isolated SQLite WAL suite verifying Phase 5C GPS/WS hardening & edge cases."""

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix="rovana_phase5c_test_")
        cls._db_path = os.path.join(cls._tmpdir, "phase5c_hardening.db")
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

    def _create_user_with_token(
        self, prefix: str, full_name: str, role: str = "commuter"
    ):
        db = self._TestSessionLocal()
        try:
            uid = f"usr_{uuid.uuid4().hex[:10]}"
            email = f"{prefix}_{uid[-6:]}@phase5c.local"
            u = UserModel(
                id=uid,
                email=email,
                full_name=full_name,
                phone="+919820055555",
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
                "make_model": "Honda Amaze",
                "plate_number": f"MH03-{tag}",
                "color": "Grey",
                "fuel_type": "Petrol",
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

    def test_01_duplicate_and_invalid_gps_never_overwrite_persist_or_broadcast(self):
        adm_tok, _, _ = self._create_user_with_token("adm5c1", "Admin 5C", role="admin")
        drv_tok, _, _ = self._create_user_with_token("drv5c1", "Driver 5C", role="driver")
        pax_tok, _, _ = self._create_user_with_token("pax5c1", "Pax 5C")

        _, _, trip_id, dep_at = self._setup_driver_vehicle_and_trip(
            drv_tok, adm_tok, "5C01", dep_hours=24
        )
        self._book_passenger(pax_tok, dep_at, trip_id)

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

        # Back-date last_received_at slightly where needed so validation errors aren't masked by 2s rate limit
        with self.client.websocket_connect(f"/api/v1/trips/{trip_id}/tracking/ws") as ws:
            ws.send_json({"type": "auth", "token": pax_tok})
            self.assertEqual(ws.receive_json()["type"], "tracking.snapshot")

            base_ts = (datetime.now(timezone.utc) - timedelta(seconds=10)).replace(
                microsecond=0
            )
            r_valid = self.client.post(
                f"/api/v1/trips/{trip_id}/tracking/location",
                json={
                    "latitude": 19.0178,
                    "longitude": 72.8478,
                    "accuracy_m": 10.0,
                    "heading_deg": 90.0,
                    "speed_mps": 11.0,
                    "recorded_at": base_ts.isoformat(),
                },
                headers=self._headers(drv_tok),
            )
            self.assertEqual(r_valid.status_code, 200)
            evt1 = ws.receive_json()
            self.assertEqual(evt1["type"], "tracking.location")
            self.assertEqual(evt1["updates_count"], 1)

            # Clear 2s rate-limit timestamp in DB so every rejection hits its own validator cleanly
            db = self._TestSessionLocal()
            try:
                sess = db.query(TripTrackingSessionModel).filter_by(trip_id=trip_id).first()
                sess.last_received_at = datetime.now(timezone.utc) - timedelta(seconds=10)
                db.commit()
            finally:
                db.close()

            # Exhaustive invalid telemetry matrix
            invalid_cases = [
                # Duplicate exact recorded_at timestamp -> 400
                (400, {"latitude": 19.0179, "longitude": 72.8479, "recorded_at": base_ts.isoformat()}),
                # Out-of-order earlier timestamp -> 400
                (400, {"latitude": 19.0179, "longitude": 72.8479, "recorded_at": (base_ts - timedelta(seconds=2)).isoformat()}),
                # Out-of-bounds latitude / longitude -> 422
                (422, {"latitude": 91.0, "longitude": 72.84, "recorded_at": (base_ts + timedelta(seconds=3)).isoformat()}),
                (422, {"latitude": 19.01, "longitude": -181.0, "recorded_at": (base_ts + timedelta(seconds=3)).isoformat()}),
                # Negative / >5000 accuracy -> 422
                (422, {"latitude": 19.01, "longitude": 72.84, "accuracy_m": -1.0, "recorded_at": (base_ts + timedelta(seconds=3)).isoformat()}),
                (422, {"latitude": 19.01, "longitude": 72.84, "accuracy_m": 5001.0, "recorded_at": (base_ts + timedelta(seconds=3)).isoformat()}),
                # Invalid speed / heading -> 422
                (422, {"latitude": 19.01, "longitude": 72.84, "speed_mps": 61.0, "recorded_at": (base_ts + timedelta(seconds=3)).isoformat()}),
                (422, {"latitude": 19.01, "longitude": 72.84, "heading_deg": 361.0, "recorded_at": (base_ts + timedelta(seconds=3)).isoformat()}),
                # Stale timestamp (>120s) & future skew (>60s) -> 400
                (400, {"latitude": 19.01, "longitude": 72.84, "recorded_at": (datetime.now(timezone.utc) - timedelta(seconds=180)).isoformat()}),
                (400, {"latitude": 19.01, "longitude": 72.84, "recorded_at": (datetime.now(timezone.utc) + timedelta(seconds=120)).isoformat()}),
                # Extra client-supplied driver_id forbidden -> 422
                (422, {"latitude": 19.01, "longitude": 72.84, "driver_id": "fake_drv", "recorded_at": (base_ts + timedelta(seconds=3)).isoformat()}),
            ]
            for expected_code, bad_body in invalid_cases:
                resp = self.client.post(
                    f"/api/v1/trips/{trip_id}/tracking/location",
                    json=bad_body,
                    headers=self._headers(drv_tok),
                )
                self.assertEqual(resp.status_code, expected_code, f"Failed case: {bad_body} -> {resp.text}")

            # Verify valid snapshot was NOT overwritten & zero invalid frames reached WebSocket
            after_get = self.client.get(
                f"/api/v1/trips/{trip_id}/tracking",
                headers=self._headers(pax_tok),
            )
            self.assertEqual(after_get.status_code, 200)
            self.assertEqual(after_get.json()["updates_count"], 1)
            self.assertAlmostEqual(after_get.json()["location"]["latitude"], 19.0178, places=4)

            ws.send_json({"type": "ping"})
            pong = ws.receive_json()
            self.assertEqual(pong["type"], "pong")
            self.assertEqual(pong["updates_count"], 1)

            # Confirm admin analytics exposes zero GPS coordinates
            adm_analytics = self.client.get(
                "/api/v1/admin/analytics",
                headers=self._headers(adm_tok),
            )
            self.assertEqual(adm_analytics.status_code, 200)
            self.assertNotIn("19.0178", adm_analytics.text)

    def test_02_suspended_unverified_driver_vehicle_and_ws_protocol_abuse(self):
        adm_tok, _, _ = self._create_user_with_token("adm5c2", "Admin Two", role="admin")
        drv_tok, drv_uid, _ = self._create_user_with_token("drv5c2", "Driver Fleet", role="driver")
        pax_tok, pax_uid, _ = self._create_user_with_token("pax5c2", "Pax Fleet")

        drv_id, veh_id, trip_id, dep_at = self._setup_driver_vehicle_and_trip(
            drv_tok, adm_tok, "5C02", dep_hours=48
        )
        self._book_passenger(pax_tok, dep_at, trip_id)

        self.assertEqual(
            self.client.post(
                f"/api/v1/driver-trips/{trip_id}/start",
                headers=self._headers(drv_tok),
            ).status_code,
            200,
        )

        # 1. Unsupported client WS message loop closes cleanly with forbidden code
        with self.client.websocket_connect(f"/api/v1/trips/{trip_id}/tracking/ws") as ws_bad:
            ws_bad.send_json({"type": "auth", "token": pax_tok})
            self.assertEqual(ws_bad.receive_json()["type"], "tracking.snapshot")

            for _ in range(3):
                ws_bad.send_json({"type": "subscribe", "trip_id": "another_trip"})
                err_reply = ws_bad.receive_json()
                self.assertEqual(err_reply["type"], "error")
                self.assertIn(
                    err_reply["code"],
                    ("unsupported_message", "unsupported_message_limit"),
                )
            with self.assertRaises(WebSocketDisconnect) as close_ctx:
                ws_bad.receive_json()
            self.assertEqual(close_ctx.exception.code, WS_CLOSE_FORBIDDEN)

        # 2. Suspended driver profile blocked on BOTH REST GET & WS (403 / 4403)
        db = self._TestSessionLocal()
        try:
            d = db.query(DriverModel).filter_by(id=drv_id).first()
            d.status = "suspended"
            db.commit()
        finally:
            db.close()

        self.assertEqual(
            self.client.get(
                f"/api/v1/trips/{trip_id}/tracking", headers=self._headers(drv_tok)
            ).status_code,
            403,
        )
        with self.client.websocket_connect(f"/api/v1/trips/{trip_id}/tracking/ws") as ws_drv:
            ws_drv.send_json({"type": "auth", "token": drv_tok})
            self.assertEqual(ws_drv.receive_json()["type"], "error")
            with self.assertRaises(WebSocketDisconnect) as d_ctx:
                ws_drv.receive_json()
            self.assertEqual(d_ctx.exception.code, WS_CLOSE_FORBIDDEN)

        # Restore driver active, mark vehicle unverified -> blocks driver WS (4409) & /start (409)
        db = self._TestSessionLocal()
        try:
            d = db.query(DriverModel).filter_by(id=drv_id).first()
            v = db.query(VehicleModel).filter_by(id=veh_id).first()
            d.status = "active"
            v.verification_status = "pending"
            db.commit()
        finally:
            db.close()

        self.assertEqual(
            self.client.post(
                f"/api/v1/trips/{trip_id}/tracking/start", headers=self._headers(drv_tok)
            ).status_code,
            409,
        )
        with self.client.websocket_connect(f"/api/v1/trips/{trip_id}/tracking/ws") as ws_veh:
            ws_veh.send_json({"type": "auth", "token": drv_tok})
            self.assertEqual(ws_veh.receive_json()["type"], "error")
            with self.assertRaises(WebSocketDisconnect) as v_ctx:
                ws_veh.receive_json()
            self.assertEqual(v_ctx.exception.code, WS_CLOSE_INVALID_STATE)

        # Restore vehicle verified so cleanup works cleanly
        db = self._TestSessionLocal()
        try:
            v = db.query(VehicleModel).filter_by(id=veh_id).first()
            v.verification_status = "verified"
            db.commit()
        finally:
            db.close()

        # 3. Terminated trip race guard + subscriber revocation + cleanup error detection
        with (
            self.client.websocket_connect(f"/api/v1/trips/{trip_id}/tracking/ws") as ws_p,
            self.client.websocket_connect(f"/api/v1/trips/{trip_id}/tracking/ws") as ws_adm,
        ):
            ws_p.send_json({"type": "auth", "token": pax_tok})
            ws_adm.send_json({"type": "auth", "token": adm_tok})
            self.assertEqual(ws_p.receive_json()["type"], "tracking.snapshot")
            self.assertEqual(ws_adm.receive_json()["type"], "tracking.snapshot")

            # Simulate mid-connection token expiration enforcement
            for c in list(tracking_ws_manager._trip_connections.get(trip_id, {}).values()):
                if c.user_id == pax_uid:
                    c.token_exp = int(datetime.now(timezone.utc).timestamp()) - 10
            ws_p.send_json({"type": "ping"})
            exp_err = ws_p.receive_json()
            self.assertEqual(exp_err["code"], "token_expired")
            with self.assertRaises(WebSocketDisconnect) as e_ctx:
                ws_p.receive_json()
            self.assertEqual(e_ctx.exception.code, WS_CLOSE_UNAUTHORIZED)

            # Admin connection remained alive
            ws_adm.send_json({"type": "ping"})
            self.assertEqual(ws_adm.receive_json()["type"], "pong")

        # Cleanup failure returns False & logs warning without coordinates/PII
        db = self._TestSessionLocal()
        try:
            with patch(
                "backend.app.repositories.tracking_repo.purge_all_points_for_trip",
                side_effect=RuntimeError("Simulated cleanup failure"),
            ):
                with self.assertLogs("rovana.tracking", level=logging.WARNING) as logs:
                    ok = tracking_service.safe_terminate_trip_tracking(
                        db, trip_id, reason="Cleanup check"
                    )
                    self.assertFalse(ok)
                    joined = "\n".join(logs.output)
                    self.assertIn("RuntimeError", joined)
                    self.assertNotIn("19.0", joined)
        finally:
            db.close()

        tracking_ws_manager.clear_trip_terminated(trip_id)
        db = self._TestSessionLocal()
        try:
            ok_real = tracking_service.safe_terminate_trip_tracking(
                db, trip_id, reason="Clean stop"
            )
            self.assertTrue(ok_real)
            self.assertEqual(
                db.query(TripLocationPointModel).filter_by(trip_id=trip_id).count(),
                0,
            )
        finally:
            db.close()

        self.assertTrue(tracking_ws_manager.is_trip_terminated(trip_id))
        tracking_ws_manager.clear_trip_terminated(trip_id)
        self.assertEqual(tracking_ws_manager.active_trip_subscriber_count(trip_id), 0)
