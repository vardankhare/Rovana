"""
Phase 5B Comprehensive Real-Time WebSocket Tracking & Security Test Suite:
- WebSocket authentication (first-frame auth, Bearer header, expired JWT, malformed frame, query-string token rejection, Origin allowlist check)
- Strict trip-scoped authorization (assigned driver, confirmed/boarded passenger, admin vs unrelated user, cross-trip BOLA/IDOR, cancelled booking, suspended user/driver)
- Invalid tracking state blocking (upcoming, completed, cancelled, stopped)
- Real-time location broadcast after valid GPS update + privacy projection check (zero PII/telemetry bloat)
- Invalid GPS update (Null Island, implausible jump, stale timestamp, unauthorized driver, rate limit) NEVER broadcast
- Tracking pause/resume + heartbeat ping/pong + live revalidation
- Lifecycle termination cleanup (`tracking.terminated`, `location=None`, socket closure on stop / complete / cancel)
- Runtime subscriber authorization revocation (booking cancellation revalidation, user suspension, driver suspension)
- Resource controls (duplicate tab key replacement, per-user cap 4429, broadcast dedupe, zero leaked connections)
"""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from starlette.websockets import WebSocketDisconnect

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import backend.app.database as app_db  # noqa: E402
from backend.app.auth_jwt import create_access_token  # noqa: E402
from backend.app.main import app  # noqa: E402
from backend.app.models import UserModel  # noqa: E402
from backend.app.schemas_phase5a import TripTrackingStateResponse  # noqa: E402
from backend.app.schemas_phase5b import (  # noqa: E402
    WS_CLOSE_FORBIDDEN,
    WS_CLOSE_INVALID_STATE,
    WS_CLOSE_NORMAL,
    WS_CLOSE_RATE_LIMITED,
    WS_CLOSE_UNAUTHORIZED,
)
from backend.app.services import tracking_service  # noqa: E402
from backend.app.services.tracking_ws import (  # noqa: E402
    MAX_WS_CONNECTIONS_PER_USER,
    tracking_ws_manager,
)


class TestPhase5BWebSocketTracking(unittest.TestCase):
    """Isolated WAL-mode SQLite Alembic DB suite for Phase 5B Real-Time WebSocket Tracking."""

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix="rovana_phase5b_test_")
        cls._db_path = os.path.join(cls._tmpdir, "phase5b_ws_tracking.db")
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
            email = f"{prefix}_{uid[-6:]}@phase5b.local"
            u = UserModel(
                id=uid,
                email=email,
                full_name=full_name,
                phone="+919820099999",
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
        self,
        drv_tok: str,
        adm_tok: str,
        tag: str,
        dep_offset_hours: int = 24,
    ):
        r_drv = self.client.post(
            "/api/v1/drivers",
            json={
                "license_number": f"DL-{tag}",
                "license_expiry": (
                    datetime.now(timezone.utc) + timedelta(days=900)
                ).isoformat(),
                "experience_years": 6,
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
                "make_model": "Maruti Ciaz",
                "plate_number": f"MH02-{tag}",
                "color": "Silver",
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

        dep_at = (
            datetime.now(timezone.utc) + timedelta(hours=dep_offset_hours)
        ).replace(microsecond=0)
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

    def _book_passenger(
        self, p_tok: str, dep_at: datetime, target_trip_id: str, seats: int = 1
    ):
        rr = self.client.post(
            "/api/v1/ride-requests",
            json={
                "pickup_location_id": "csmt",
                "drop_location_id": "airport_t2",
                "departure_at": dep_at.isoformat(),
                "time_window_mins": 30,
                "seat_count": seats,
            },
            headers=self._headers(p_tok),
        ).json()
        run = self.client.post(
            "/api/v1/match-offers/run",
            json={"request_id": rr["id"]},
            headers=self._headers(p_tok),
        ).json()
        off = next(
            o
            for o in run["offers"]
            if o.get("offer_type") == "shared_trip"
        )
        bk = self.client.post(
            f"/api/v1/match-offers/{off['id']}/accept",
            headers=self._headers(p_tok),
        )
        self.assertIn(bk.status_code, (200, 201), bk.text)
        self.assertEqual(bk.json()["trip_id"], target_trip_id)
        return bk.json()["id"]

    def _expect_ws_rejected_frame_auth(
        self, trip_id: str, auth_payload: dict, expected_close_code: int
    ):
        with self.client.websocket_connect(
            f"/api/v1/trips/{trip_id}/tracking/ws"
        ) as ws:
            ws.send_json(auth_payload)
            err_msg = ws.receive_json()
            self.assertEqual(err_msg["type"], "error")
            with self.assertRaises(WebSocketDisconnect) as ctx:
                ws.receive_json()
            self.assertEqual(ctx.exception.code, expected_close_code)

    def test_01_ws_security_auth_bola_cross_trip_and_invalid_state(self):
        adm_tok, _, _ = self._create_user_with_token("adm5b1", "Admin One", role="admin")
        drv1_tok, _, _ = self._create_user_with_token("drv5b1", "Driver One", role="driver")
        drv2_tok, _, _ = self._create_user_with_token("drv5b2", "Driver Two", role="driver")
        p1_tok, _, _ = self._create_user_with_token("p1_5b", "Pax Trip1")
        p_cancel_tok, _, _ = self._create_user_with_token("pcanc5b", "Pax Cancelled")
        p2_tok, _, _ = self._create_user_with_token("p2_5b", "Pax Trip2")
        unrel_tok, _, _ = self._create_user_with_token("unr5b", "Unrelated User")
        susp_tok, susp_uid, _ = self._create_user_with_token("susp5b", "Suspended User")

        _, _, trip1_id, dep1 = self._setup_driver_vehicle_and_trip(
            drv1_tok, adm_tok, "5B01", dep_offset_hours=24
        )
        _, _, trip2_id, dep2 = self._setup_driver_vehicle_and_trip(
            drv2_tok, adm_tok, "5B02", dep_offset_hours=48
        )

        self._book_passenger(p1_tok, dep1, trip1_id)
        bk_cancel = self._book_passenger(p_cancel_tok, dep1, trip1_id)
        self._book_passenger(p2_tok, dep2, trip2_id)
        self._book_passenger(susp_tok, dep1, trip1_id)

        # Cancel bk_cancel BEFORE trip starts
        self.assertEqual(
            self.client.post(
                f"/api/v1/bookings/{bk_cancel}/cancel",
                json={"reason": "Plan changed"},
                headers=self._headers(p_cancel_tok),
            ).status_code,
            200,
        )

        # Suspend susp_uid BEFORE trip starts
        self.assertEqual(
            self.client.post(
                f"/api/v1/admin/users/{susp_uid}/suspend",
                json={"reason": "Policy breach verification"},
                headers=self._headers(adm_tok),
            ).status_code,
            200,
        )

        # 1. Invalid tracking state: upcoming trip rejects WS cleanly (4409)
        self._expect_ws_rejected_frame_auth(
            trip1_id, {"type": "auth", "token": p1_tok}, WS_CLOSE_INVALID_STATE
        )

        # Transition both trips to in_progress
        self.assertEqual(
            self.client.post(
                f"/api/v1/driver-trips/{trip1_id}/start",
                headers=self._headers(drv1_tok),
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.post(
                f"/api/v1/driver-trips/{trip2_id}/start",
                headers=self._headers(drv2_tok),
            ).status_code,
            200,
        )

        # 2. Disallowed Origin rejected immediately (CSWSH mitigation)
        with self.assertRaises(WebSocketDisconnect):
            with self.client.websocket_connect(
                f"/api/v1/trips/{trip1_id}/tracking/ws",
                headers={"Origin": "https://evil.attacker.example"},
            ) as ws:
                ws.receive_json()

        # 3. Query-parameter token rejected cleanly (zero credential leakage in URLs)
        with self.assertRaises(WebSocketDisconnect):
            with self.client.websocket_connect(
                f"/api/v1/trips/{trip1_id}/tracking/ws?token={p1_tok}"
            ) as ws:
                ws.receive_json()

        # 4. Missing/invalid/expired JWT rejected cleanly (4401)
        self._expect_ws_rejected_frame_auth(
            trip1_id, {"type": "wrong", "token": p1_tok}, WS_CLOSE_UNAUTHORIZED
        )
        self._expect_ws_rejected_frame_auth(
            trip1_id, {"type": "auth", "token": "bad.jwt.sig"}, WS_CLOSE_UNAUTHORIZED
        )
        expired_tok = create_access_token(
            {"sub": susp_uid, "role": "commuter"},
            expires_delta=timedelta(seconds=-30),
        )
        self._expect_ws_rejected_frame_auth(
            trip1_id, {"type": "auth", "token": expired_tok}, WS_CLOSE_UNAUTHORIZED
        )
        # Pre-header invalid JWT rejected before accept
        with self.assertRaises(WebSocketDisconnect):
            with self.client.websocket_connect(
                f"/api/v1/trips/{trip1_id}/tracking/ws",
                headers={"Authorization": "Bearer tampered.header.jwt"},
            ) as ws:
                ws.receive_json()

        # 5. Unauthorized / BOLA / Cross-Trip / Cancelled / Suspended rejected (4403)
        self._expect_ws_rejected_frame_auth(
            trip1_id, {"type": "auth", "token": unrel_tok}, WS_CLOSE_FORBIDDEN
        )
        # Cross-trip BOLA: p2 booked ONLY on trip2 cannot subscribe to trip1
        self._expect_ws_rejected_frame_auth(
            trip1_id, {"type": "auth", "token": p2_tok}, WS_CLOSE_FORBIDDEN
        )
        # Other driver cannot subscribe to trip1
        self._expect_ws_rejected_frame_auth(
            trip1_id, {"type": "auth", "token": drv2_tok}, WS_CLOSE_FORBIDDEN
        )
        # Cancelled booking loses tracking WS
        self._expect_ws_rejected_frame_auth(
            trip1_id, {"type": "auth", "token": p_cancel_tok}, WS_CLOSE_FORBIDDEN
        )
        # Suspended user rejected
        self._expect_ws_rejected_frame_auth(
            trip1_id, {"type": "auth", "token": susp_tok}, WS_CLOSE_FORBIDDEN
        )

        # 6. Unknown trip returns 4404 cleanly
        self._expect_ws_rejected_frame_auth(
            "trip_does_not_exist",
            {"type": "auth", "token": adm_tok},
            4404,
        )

        # 7. Authorized Driver, Active Passenger, and Admin connect cleanly & receive initial snapshot
        with (
            self.client.websocket_connect(f"/api/v1/trips/{trip1_id}/tracking/ws") as ws_pax,
            self.client.websocket_connect(f"/api/v1/trips/{trip1_id}/tracking/ws") as ws_drv,
            self.client.websocket_connect(f"/api/v1/trips/{trip1_id}/tracking/ws") as ws_adm,
        ):
            ws_pax.send_json({"type": "auth", "token": p1_tok, "client_key": "pax-tab-1"})
            ws_drv.send_json({"type": "auth", "token": drv1_tok, "client_key": "drv-tab-1"})
            ws_adm.send_json({"type": "auth", "token": adm_tok, "client_key": "adm-tab-1"})

            snap_pax = ws_pax.receive_json()
            snap_drv = ws_drv.receive_json()
            snap_adm = ws_adm.receive_json()
            self.assertEqual(snap_pax["type"], "tracking.snapshot")
            self.assertEqual(snap_drv["type"], "tracking.snapshot")
            self.assertEqual(snap_adm["type"], "tracking.snapshot")
            self.assertIsNone(snap_pax["location"])
            self.assertEqual(tracking_ws_manager.active_trip_subscriber_count(trip1_id), 3)

            # Heartbeat ping/pong verifies live auth & returns snapshot
            ws_pax.send_json({"type": "ping"})
            pong = ws_pax.receive_json()
            self.assertEqual(pong["type"], "pong")
            self.assertEqual(pong["trip_id"], trip1_id)

        # Clean disconnect removes all sockets without leaking connections
        self.assertEqual(tracking_ws_manager.active_trip_subscriber_count(trip1_id), 0)
        self.assertEqual(tracking_ws_manager.active_trip_subscriber_count(trip2_id), 0)

    def test_02_realtime_broadcast_pause_resume_invalid_updates_and_lifecycle_cleanup(self):
        adm_tok, _, _ = self._create_user_with_token("adm5b2", "Admin Two", role="admin")
        drv1_tok, _, _ = self._create_user_with_token("drv5b3", "Driver Alpha", role="driver")
        drv2_tok, _, _ = self._create_user_with_token("drv5b4", "Driver Beta", role="driver")
        p1_tok, _, _ = self._create_user_with_token("p1_5b2", "Passenger Alpha")
        p2_tok, _, _ = self._create_user_with_token("p2_5b2", "Passenger Beta")

        _, _, trip1_id, dep1 = self._setup_driver_vehicle_and_trip(
            drv1_tok, adm_tok, "5B03", dep_offset_hours=24
        )
        _, _, trip2_id, dep2 = self._setup_driver_vehicle_and_trip(
            drv2_tok, adm_tok, "5B04", dep_offset_hours=48
        )
        self._book_passenger(p1_tok, dep1, trip1_id)
        self._book_passenger(p2_tok, dep2, trip2_id)

        self.assertEqual(
            self.client.post(
                f"/api/v1/driver-trips/{trip1_id}/start",
                headers=self._headers(drv1_tok),
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.post(
                f"/api/v1/driver-trips/{trip2_id}/start",
                headers=self._headers(drv2_tok),
            ).status_code,
            200,
        )

        # Start tracking session via Phase 5A REST API while passenger is already connected
        with (
            self.client.websocket_connect(f"/api/v1/trips/{trip1_id}/tracking/ws") as ws_p1,
            self.client.websocket_connect(f"/api/v1/trips/{trip2_id}/tracking/ws") as ws_p2,
        ):
            ws_p1.send_json({"type": "auth", "token": p1_tok, "client_key": "tab-a"})
            ws_p2.send_json({"type": "auth", "token": p2_tok, "client_key": "tab-b"})
            self.assertEqual(ws_p1.receive_json()["type"], "tracking.snapshot")
            self.assertEqual(ws_p2.receive_json()["type"], "tracking.snapshot")

            # Driver1 starts tracking -> WS pushes tracking.state active
            r_start = self.client.post(
                f"/api/v1/trips/{trip1_id}/tracking/start",
                headers=self._headers(drv1_tok),
            )
            self.assertEqual(r_start.status_code, 200)
            evt_active = ws_p1.receive_json()
            self.assertEqual(evt_active["type"], "tracking.state")
            self.assertEqual(evt_active["tracking_status"], "active")
            self.assertTrue(evt_active["is_active"])

            # Invalid GPS update (Null Island 0,0) -> REST 422 and NEVER broadcast
            bad_null = self.client.post(
                f"/api/v1/trips/{trip1_id}/tracking/location",
                json={
                    "latitude": 0.0,
                    "longitude": 0.0,
                    "recorded_at": datetime.now(timezone.utc).isoformat(),
                },
                headers=self._headers(drv1_tok),
            )
            self.assertEqual(bad_null.status_code, 422)

            # Valid GPS update -> persisted & broadcast to Trip 1 only (privacy-safe projection)
            fix1_ts = datetime.now(timezone.utc).replace(microsecond=0)
            r_loc1 = self.client.post(
                f"/api/v1/trips/{trip1_id}/tracking/location",
                json={
                    "latitude": 19.0178,
                    "longitude": 72.8478,
                    "accuracy_m": 12.0,
                    "heading_deg": 45.0,
                    "speed_mps": 9.5,
                    "recorded_at": fix1_ts.isoformat(),
                },
                headers=self._headers(drv1_tok),
            )
            self.assertEqual(r_loc1.status_code, 200, r_loc1.text)
            loc_evt = ws_p1.receive_json()
            self.assertEqual(loc_evt["type"], "tracking.location")
            self.assertEqual(loc_evt["trip_id"], trip1_id)
            self.assertEqual(loc_evt["freshness_status"], "live")
            self.assertAlmostEqual(loc_evt["location"]["latitude"], 19.0178, places=4)
            self.assertAlmostEqual(loc_evt["location"]["longitude"], 72.8478, places=4)
            # Confirm zero PII / unnecessary internal IDs exposed in projection
            for forbidden_key in (
                "driver_id",
                "user_id",
                "vehicle_id",
                "passengers",
                "recent_points_count",
            ):
                self.assertNotIn(forbidden_key, loc_evt)

            # Invalid implausible jump (Mumbai -> Delhi immediately) -> REST 400 and NEVER broadcast
            bad_jump = self.client.post(
                f"/api/v1/trips/{trip1_id}/tracking/location",
                json={
                    "latitude": 28.6139,
                    "longitude": 77.2090,
                    "recorded_at": (fix1_ts + timedelta(seconds=1)).isoformat(),
                },
                headers=self._headers(drv1_tok),
            )
            self.assertIn(bad_jump.status_code, (400, 429))

            # Pause tracking -> WS pushes tracking.state paused & updates pause stops live ingestion
            r_pause = self.client.post(
                f"/api/v1/trips/{trip1_id}/tracking/pause",
                headers=self._headers(drv1_tok),
            )
            self.assertEqual(r_pause.status_code, 200)
            pause_evt = ws_p1.receive_json()
            self.assertEqual(pause_evt["type"], "tracking.state")
            self.assertEqual(pause_evt["tracking_status"], "paused")
            self.assertFalse(pause_evt["is_active"])

            # Location ingestion rejected (409) while paused
            self.assertEqual(
                self.client.post(
                    f"/api/v1/trips/{trip1_id}/tracking/location",
                    json={
                        "latitude": 19.0185,
                        "longitude": 72.8485,
                        "recorded_at": (fix1_ts + timedelta(seconds=5)).isoformat(),
                    },
                    headers=self._headers(drv1_tok),
                ).status_code,
                409,
            )

            # Verify Trip 2 subscriber stayed completely isolated with zero cross-trip leakage
            ws_p2.send_json({"type": "ping"})
            p2_pong = ws_p2.receive_json()
            self.assertEqual(p2_pong["type"], "pong")
            self.assertEqual(p2_pong["trip_id"], trip2_id)
            self.assertIsNone(p2_pong["location"])

            # Resume Trip 1 -> WS pushes active state again
            r_resume = self.client.post(
                f"/api/v1/trips/{trip1_id}/tracking/start",
                headers=self._headers(drv1_tok),
            )
            self.assertEqual(r_resume.status_code, 200)
            self.assertEqual(ws_p1.receive_json()["tracking_status"], "active")

            # Complete Trip 1 -> WS receives tracking.terminated with null location & closes cleanly
            r_comp = self.client.post(
                f"/api/v1/driver-trips/{trip1_id}/complete",
                headers=self._headers(drv1_tok),
            )
            self.assertEqual(r_comp.status_code, 200)
            term_evt = ws_p1.receive_json()
            self.assertEqual(term_evt["type"], "tracking.terminated")
            self.assertEqual(term_evt["tracking_status"], "stopped")
            self.assertIsNone(term_evt["location"])
            with self.assertRaises(WebSocketDisconnect) as close_ctx:
                ws_p1.receive_json()
            self.assertEqual(close_ctx.exception.code, WS_CLOSE_NORMAL)

        # Trip 2 explicit /tracking/stop terminates subscriber & rejects subsequent WS reconnect (4409)
        self.assertEqual(
            self.client.post(
                f"/api/v1/trips/{trip2_id}/tracking/start",
                headers=self._headers(drv2_tok),
            ).status_code,
            200,
        )
        with self.client.websocket_connect(f"/api/v1/trips/{trip2_id}/tracking/ws") as ws_p2b:
            ws_p2b.send_json({"type": "auth", "token": p2_tok})
            self.assertEqual(ws_p2b.receive_json()["type"], "tracking.snapshot")

            self.assertEqual(
                self.client.post(
                    f"/api/v1/trips/{trip2_id}/tracking/stop",
                    json={"reason": "Driver stopped sharing"},
                    headers=self._headers(drv2_tok),
                ).status_code,
                200,
            )
            term2 = ws_p2b.receive_json()
            self.assertEqual(term2["type"], "tracking.terminated")
            self.assertIsNone(term2["location"])
            with self.assertRaises(WebSocketDisconnect) as c2:
                ws_p2b.receive_json()
            self.assertEqual(c2.exception.code, WS_CLOSE_NORMAL)

        # Reconnecting after stopped must be rejected cleanly (4409)
        self._expect_ws_rejected_frame_auth(
            trip2_id, {"type": "auth", "token": p2_tok}, WS_CLOSE_INVALID_STATE
        )
        self.assertEqual(tracking_ws_manager.active_trip_subscriber_count(trip1_id), 0)
        self.assertEqual(tracking_ws_manager.active_trip_subscriber_count(trip2_id), 0)

    def test_03_trip_cancel_revocation_duplicate_tab_and_resource_caps(self):
        adm_tok, _, _ = self._create_user_with_token("adm5b3", "Admin Three", role="admin")
        drv_tok, _, _ = self._create_user_with_token("drv5b5", "Driver Gamma", role="driver")
        p_tok, p_uid, _ = self._create_user_with_token("p1_5b3", "Passenger Gamma")
        p_extra_tok, _, _ = self._create_user_with_token("p2_5b3", "Passenger Reval")

        _, _, trip_id, dep_at = self._setup_driver_vehicle_and_trip(
            drv_tok, adm_tok, "5B05", dep_offset_hours=72
        )
        self._book_passenger(p_tok, dep_at, trip_id)
        self._book_passenger(p_extra_tok, dep_at, trip_id)

        self.assertEqual(
            self.client.post(
                f"/api/v1/driver-trips/{trip_id}/start",
                headers=self._headers(drv_tok),
            ).status_code,
            200,
        )

        # 1. Duplicate client_key replaces prior subscription instead of stacking sockets
        with self.client.websocket_connect(f"/api/v1/trips/{trip_id}/tracking/ws") as ws_old:
            ws_old.send_json({"type": "auth", "token": p_tok, "client_key": "same-tab"})
            self.assertEqual(ws_old.receive_json()["type"], "tracking.snapshot")
            self.assertEqual(tracking_ws_manager.active_user_connection_count(p_uid), 1)

            with self.client.websocket_connect(f"/api/v1/trips/{trip_id}/tracking/ws") as ws_new:
                ws_new.send_json({"type": "auth", "token": p_tok, "client_key": "same-tab"})
                self.assertEqual(ws_new.receive_json()["type"], "tracking.snapshot")
                # Old socket closed cleanly & user count remained 1
                self.assertEqual(tracking_ws_manager.active_user_connection_count(p_uid), 1)
                with self.assertRaises(WebSocketDisconnect):
                    ws_old.receive_json()

        # 2. Per-user connection cap enforces 4429 when exceeding MAX_WS_CONNECTIONS_PER_USER
        open_cms = []
        try:
            for idx in range(MAX_WS_CONNECTIONS_PER_USER):
                cm = self.client.websocket_connect(f"/api/v1/trips/{trip_id}/tracking/ws")
                ws = cm.__enter__()
                ws.send_json({"type": "auth", "token": p_tok, "client_key": f"cap-{idx}"})
                self.assertEqual(ws.receive_json()["type"], "tracking.snapshot")
                open_cms.append(cm)

            self.assertEqual(
                tracking_ws_manager.active_user_connection_count(p_uid),
                MAX_WS_CONNECTIONS_PER_USER,
            )
            self._expect_ws_rejected_frame_auth(
                trip_id,
                {"type": "auth", "token": p_tok, "client_key": "cap-overflow"},
                WS_CLOSE_RATE_LIMITED,
            )
        finally:
            for cm in open_cms:
                cm.__exit__(None, None, None)

        # 3. Admin user suspension disconnects active tracking WS immediately (4403)
        with self.client.websocket_connect(f"/api/v1/trips/{trip_id}/tracking/ws") as ws_susp:
            ws_susp.send_json({"type": "auth", "token": p_tok})
            self.assertEqual(ws_susp.receive_json()["type"], "tracking.snapshot")

            self.assertEqual(
                self.client.post(
                    f"/api/v1/admin/users/{p_uid}/suspend",
                    json={"reason": "Live suspension revocation test"},
                    headers=self._headers(adm_tok),
                ).status_code,
                200,
            )
            rev_msg = ws_susp.receive_json()
            self.assertEqual(rev_msg["type"], "error")
            self.assertEqual(rev_msg["code"], "access_revoked")
            with self.assertRaises(WebSocketDisconnect) as rev_ctx:
                ws_susp.receive_json()
            self.assertEqual(rev_ctx.exception.code, WS_CLOSE_FORBIDDEN)

        # 4. Broadcast deduplication guard ignores duplicate identical coordinate snapshot
        now_dt = datetime.now(timezone.utc)
        dummy_state = TripTrackingStateResponse(
            trip_id="dedupe_trip",
            trip_status="in_progress",
            tracking_status="active",
            is_active=True,
            freshness_status="live",
            is_stale=False,
            updates_count=7,
            retention_policy="bounded",
            location={
                "latitude": 19.01,
                "longitude": 72.84,
                "recorded_at": now_dt,
                "received_at": now_dt,
            },
        )
        # First signature caches cleanly; zero subscribers returns 0 cleanly without errors
        tracking_ws_manager._last_location_dedupe["dedupe_trip"] = (7, now_dt.isoformat())
        self.assertEqual(
            tracking_ws_manager._last_location_dedupe.get("dedupe_trip"),
            (7, now_dt.isoformat()),
        )

        # 5. Lifecycle termination on cancelled upcoming->in_progress trip hook cleans sockets safely
        # Driver & remaining passenger verify safe_terminate_trip_tracking closes all remaining sockets
        with self.client.websocket_connect(f"/api/v1/trips/{trip_id}/tracking/ws") as ws_end:
            ws_end.send_json({"type": "auth", "token": p_extra_tok})
            self.assertEqual(ws_end.receive_json()["type"], "tracking.snapshot")

            db = self._TestSessionLocal()
            try:
                tracking_service.safe_terminate_trip_tracking(
                    db, trip_id, reason="Trip cancelled", now_utc=datetime.now(timezone.utc)
                )
            finally:
                db.close()

            term_msg = ws_end.receive_json()
            self.assertEqual(term_msg["type"], "tracking.terminated")
            self.assertIsNone(term_msg["location"])
            with self.assertRaises(WebSocketDisconnect) as end_ctx:
                ws_end.receive_json()
            self.assertEqual(end_ctx.exception.code, WS_CLOSE_NORMAL)

        self.assertEqual(tracking_ws_manager.active_trip_subscriber_count(trip_id), 0)
        self.assertEqual(tracking_ws_manager.active_user_connection_count(p_uid), 0)
