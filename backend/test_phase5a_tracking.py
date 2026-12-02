"""
Phase 5A Comprehensive Integration & Security Test Suite: Live GPS Tracking Infrastructure
- Tracking lifecycle tied strictly to TripModel ('in_progress' only; terminal trips block tracking)
- Driver/admin/active-passenger authorization, BOLA/IDOR cross-trip blocking, cancelled booking denial
- Suspended/unverified driver & vehicle restrictions
- Strict coordinate/accuracy/heading/speed validation, Null Island rejection, client driver_id forbid
- Rate limit (429), stale timestamp rejection, out-of-order rejection, implausible jump detection
- Bounded point retention (<= 20 points / <= 60 min) and full cleanup on stop/complete/cancel
- Non-blocking fault tolerance on start hook & booking/seat isolation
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

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import backend.app.database as app_db  # noqa: E402
from backend.app.auth_jwt import create_access_token  # noqa: E402
from backend.app.main import app  # noqa: E402
from backend.app.models import (  # noqa: E402
    TripLocationPointModel,
    TripTrackingSessionModel,
    UserModel,
)
from backend.app.schemas_phase5a import LocationUpdateRequest  # noqa: E402
from backend.app.services import tracking_service  # noqa: E402


class TestPhase5ATracking(unittest.TestCase):
    """Isolated WAL-mode SQLite Alembic DB suite for Phase 5A Live GPS Tracking."""

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix="rovana_phase5a_test_")
        cls._db_path = os.path.join(cls._tmpdir, "phase5a_tracking.db")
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
            email = f"{prefix}_{uid[-6:]}@phase5a.local"
            u = UserModel(
                id=uid,
                email=email,
                full_name=full_name,
                phone="+919820012345",
                role=role,
                is_verified=True,
                is_active=True,
            )
            db.add(u)
            db.commit()
            token = create_access_token(
                {"sub": uid, "email": email, "role": role, "name": full_name}
            )
            return token, uid
        finally:
            db.close()

    def _headers(self, token: str):
        return {"Authorization": f"Bearer {token}"}

    def _setup_driver_vehicle_and_trip(self, drv_tok: str, adm_tok: str, tag: str):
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
                "make_model": "Honda City",
                "plate_number": f"MH01-{tag}",
                "color": "White",
                "fuel_type": "Hybrid",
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

        dep_at = (datetime.now(timezone.utc) + timedelta(days=1)).replace(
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

    def _book_passenger(self, p_tok: str, dep_at: datetime, seats: int = 1):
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
        off = next(o for o in run["offers"] if o.get("offer_type") == "shared_trip")
        bk = self.client.post(
            f"/api/v1/match-offers/{off['id']}/accept",
            headers=self._headers(p_tok),
        )
        self.assertIn(bk.status_code, (200, 201), bk.text)
        return bk.json()["id"]

    def test_01_auth_authorization_lifecycle_and_privacy_isolation(self):
        adm_tok, _ = self._create_user_with_token("adm5a", "Ops Admin", role="admin")
        drv_tok, _ = self._create_user_with_token("drv5a", "Driver One", role="driver")
        other_drv_tok, _ = self._create_user_with_token("odrv5a", "Other Driver", role="driver")
        p1_tok, _ = self._create_user_with_token("p1_5a", "Passenger Active")
        p2_tok, _ = self._create_user_with_token("p2_5a", "Passenger Cancel")
        unrel_tok, _ = self._create_user_with_token("unrel5a", "Unrelated User")

        drv_id, _, trip_id, dep_at = self._setup_driver_vehicle_and_trip(
            drv_tok, adm_tok, "P5A1"
        )
        bk1_id = self._book_passenger(p1_tok, dep_at, seats=1)
        bk2_id = self._book_passenger(p2_tok, dep_at, seats=1)
        # p2 cancels booking BEFORE trip starts -> loses active eligibility for tracking
        self.assertEqual(
            self.client.post(
                f"/api/v1/bookings/{bk2_id}/cancel",
                json={"reason": "No longer travelling"},
                headers=self._headers(p2_tok),
            ).status_code,
            200,
        )

        # 1. Unauthenticated access rejected cleanly (401)
        self.assertEqual(self.client.get(f"/api/v1/trips/{trip_id}/tracking").status_code, 401)
        self.assertEqual(self.client.post(f"/api/v1/trips/{trip_id}/tracking/start").status_code, 401)
        self.assertEqual(self.client.post(f"/api/v1/trips/{trip_id}/tracking/pause").status_code, 401)
        self.assertEqual(self.client.post(f"/api/v1/trips/{trip_id}/tracking/stop").status_code, 401)
        self.assertEqual(
            self.client.post(
                f"/api/v1/trips/{trip_id}/tracking/location",
                json={"latitude": 19.01, "longitude": 72.84, "recorded_at": datetime.now(timezone.utc).isoformat()},
            ).status_code,
            401,
        )

        # 2. Upcoming trip cannot start or ingest GPS (409); retrieval returns inactive + null location
        self.assertEqual(
            self.client.post(
                f"/api/v1/trips/{trip_id}/tracking/start",
                headers=self._headers(drv_tok),
            ).status_code,
            409,
        )
        pre_get = self.client.get(
            f"/api/v1/trips/{trip_id}/tracking", headers=self._headers(p1_tok)
        )
        self.assertEqual(pre_get.status_code, 200)
        self.assertFalse(pre_get.json()["is_active"])
        self.assertIsNone(pre_get.json()["location"])

        # 3. Start trip -> initializes 'not_started' tracking session cleanly without errors
        self.assertEqual(
            self.client.post(
                f"/api/v1/driver-trips/{trip_id}/start",
                headers=self._headers(drv_tok),
            ).status_code,
            200,
        )
        after_start = self.client.get(
            f"/api/v1/trips/{trip_id}/tracking", headers=self._headers(p1_tok)
        ).json()
        self.assertEqual(after_start["tracking_status"], "not_started")
        self.assertFalse(after_start["is_active"])
        self.assertIsNone(after_start["location"])

        # Cannot ingest before tracking is activated (409)
        self.assertEqual(
            self.client.post(
                f"/api/v1/trips/{trip_id}/tracking/location",
                json={
                    "latitude": 18.95,
                    "longitude": 72.83,
                    "recorded_at": datetime.now(timezone.utc).isoformat(),
                },
                headers=self._headers(drv_tok),
            ).status_code,
            409,
        )

        # Unauthorized users blocked (403): unrelated, cancelled passenger, other driver, passenger calling start
        for bad_tok in (unrel_tok, p2_tok, other_drv_tok):
            self.assertEqual(
                self.client.get(
                    f"/api/v1/trips/{trip_id}/tracking", headers=self._headers(bad_tok)
                ).status_code,
                403,
            )
            self.assertEqual(
                self.client.post(
                    f"/api/v1/trips/{trip_id}/tracking/start",
                    headers=self._headers(bad_tok),
                ).status_code,
                403,
            )
        self.assertEqual(
            self.client.post(
                f"/api/v1/trips/{trip_id}/tracking/start",
                headers=self._headers(p1_tok),
            ).status_code,
            403,
        )

        # Driver activates live tracking (repeated call is idempotent -> single DB session row)
        s1 = self.client.post(
            f"/api/v1/trips/{trip_id}/tracking/start", headers=self._headers(drv_tok)
        )
        self.assertEqual(s1.status_code, 200)
        self.assertTrue(s1.json()["is_active"])
        self.assertEqual(s1.json()["tracking_status"], "active")
        self.assertEqual(s1.json()["freshness_status"], "awaiting_signal")

        s2 = self.client.post(
            f"/api/v1/trips/{trip_id}/tracking/start", headers=self._headers(drv_tok)
        )
        self.assertEqual(s2.status_code, 200)

        db = self._TestSessionLocal()
        try:
            cnt = (
                db.query(TripTrackingSessionModel)
                .filter(TripTrackingSessionModel.trip_id == trip_id)
                .count()
            )
            self.assertEqual(cnt, 1)
        finally:
            db.close()

        # Valid GPS update succeeds; active passenger, driver, and admin receive it
        now = datetime.now(timezone.utc)
        upd = self.client.post(
            f"/api/v1/trips/{trip_id}/tracking/location",
            json={
                "latitude": 18.9612,
                "longitude": 72.8388,
                "recorded_at": now.isoformat(),
                "accuracy_m": 12.0,
                "heading_deg": 15.0,
                "speed_mps": 9.5,
            },
            headers=self._headers(drv_tok),
        )
        self.assertEqual(upd.status_code, 200, upd.text)
        self.assertEqual(upd.json()["freshness_status"], "live")
        self.assertFalse(upd.json()["is_stale"])
        self.assertAlmostEqual(upd.json()["location"]["latitude"], 18.9612, places=4)

        for auth_tok in (p1_tok, adm_tok, drv_tok):
            r = self.client.get(
                f"/api/v1/trips/{trip_id}/tracking", headers=self._headers(auth_tok)
            )
            self.assertEqual(r.status_code, 200)
            self.assertAlmostEqual(r.json()["location"]["longitude"], 72.8388, places=4)

        # Admin analytics must NEVER expose live GPS coordinates
        analytics = self.client.get(
            "/api/v1/admin/analytics", headers=self._headers(adm_tok)
        )
        self.assertEqual(analytics.status_code, 200)
        self.assertNotIn("18.9612", analytics.text)
        self.assertNotIn("72.8388", analytics.text)

        # Suspended driver cannot push further GPS updates (403)
        self.assertEqual(
            self.client.post(
                f"/api/v1/admin/fleet/drivers/{drv_id}/review",
                json={"decision": "suspend", "reason": "Safety audit"},
                headers=self._headers(adm_tok),
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.post(
                f"/api/v1/trips/{trip_id}/tracking/location",
                json={
                    "latitude": 18.97,
                    "longitude": 72.84,
                    "recorded_at": datetime.now(timezone.utc).isoformat(),
                },
                headers=self._headers(drv_tok),
            ).status_code,
            403,
        )

        # Reactivate driver, verify bk1 unaffected, and complete trip -> terminates tracking & purges points!
        self.assertEqual(
            self.client.post(
                f"/api/v1/admin/fleet/drivers/{drv_id}/review",
                json={"decision": "reactivate", "reason": "Audit cleared"},
                headers=self._headers(adm_tok),
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.post(
                f"/api/v1/driver-trips/{trip_id}/complete",
                headers=self._headers(drv_tok),
            ).status_code,
            200,
        )

        # Booking completed intact; tracking stopped & location completely cleared/inaccessible
        self.assertEqual(
            self.client.get(f"/api/v1/bookings/{bk1_id}", headers=self._headers(p1_tok)).json()["status"],
            "completed",
        )
        # Active-booking requirement revokes passenger live-tracking polling once booking completes (403)
        self.assertEqual(
            self.client.get(
                f"/api/v1/trips/{trip_id}/tracking", headers=self._headers(p1_tok)
            ).status_code,
            403,
        )
        # Trip owner/admin sees stopped state with zero coordinates retained
        for owner_tok in (drv_tok, adm_tok):
            term = self.client.get(
                f"/api/v1/trips/{trip_id}/tracking", headers=self._headers(owner_tok)
            )
            self.assertEqual(term.status_code, 200)
            self.assertEqual(term.json()["tracking_status"], "stopped")
            self.assertFalse(term.json()["is_active"])
            self.assertIsNone(term.json()["location"])
        self.assertEqual(
            self.client.post(
                f"/api/v1/trips/{trip_id}/tracking/location",
                json={
                    "latitude": 19.01,
                    "longitude": 72.84,
                    "recorded_at": datetime.now(timezone.utc).isoformat(),
                },
                headers=self._headers(drv_tok),
            ).status_code,
            409,
        )

        db = self._TestSessionLocal()
        try:
            pts_left = (
                db.query(TripLocationPointModel)
                .filter(TripLocationPointModel.trip_id == trip_id)
                .count()
            )
            self.assertEqual(pts_left, 0)
        finally:
            db.close()

    def test_02_validation_rate_limit_jump_guard_stale_retention_and_cancellation(self):
        adm_tok, _ = self._create_user_with_token("adm5a_2", "Admin Ops", role="admin")
        drv_tok, drv_uid = self._create_user_with_token("drv5a_2", "Driver Two", role="driver")
        p_tok, _ = self._create_user_with_token("p5a_2", "Passenger Two")

        _, _, trip_id, dep_at = self._setup_driver_vehicle_and_trip(
            drv_tok, adm_tok, "P5A2"
        )
        self._book_passenger(p_tok, dep_at, seats=1)

        # Start trip & tracking
        self.assertEqual(
            self.client.post(
                f"/api/v1/driver-trips/{trip_id}/start", headers=self._headers(drv_tok)
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.post(
                f"/api/v1/trips/{trip_id}/tracking/start", headers=self._headers(drv_tok)
            ).status_code,
            200,
        )

        # 1. Invalid inputs -> 422 / 400 (NaN, out-of-range, null island, bad accuracy/heading/speed, extra client driver_id, stale/future)
        now = datetime.now(timezone.utc)
        bad_payloads = [
            {"latitude": 95.0, "longitude": 72.8, "recorded_at": now.isoformat()},
            {"latitude": 19.0, "longitude": -185.0, "recorded_at": now.isoformat()},
            {"latitude": 0.0, "longitude": 0.0, "recorded_at": now.isoformat()},
            {"latitude": 19.0, "longitude": 72.8, "accuracy_m": -1.0, "recorded_at": now.isoformat()},
            {"latitude": 19.0, "longitude": 72.8, "accuracy_m": 6000.0, "recorded_at": now.isoformat()},
            {"latitude": 19.0, "longitude": 72.8, "heading_deg": 370.0, "recorded_at": now.isoformat()},
            {"latitude": 19.0, "longitude": 72.8, "speed_mps": 90.0, "recorded_at": now.isoformat()},
            {"latitude": 19.0, "longitude": 72.8, "driver_id": "spoof", "recorded_at": now.isoformat()},
        ]
        for bp in bad_payloads:
            self.assertEqual(
                self.client.post(
                    f"/api/v1/trips/{trip_id}/tracking/location",
                    json=bp,
                    headers=self._headers(drv_tok),
                ).status_code,
                422,
                bp,
            )

        # Stale & future skew rejected (400)
        self.assertEqual(
            self.client.post(
                f"/api/v1/trips/{trip_id}/tracking/location",
                json={
                    "latitude": 19.0,
                    "longitude": 72.84,
                    "recorded_at": (now - timedelta(seconds=180)).isoformat(),
                },
                headers=self._headers(drv_tok),
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.post(
                f"/api/v1/trips/{trip_id}/tracking/location",
                json={
                    "latitude": 19.0,
                    "longitude": 72.84,
                    "recorded_at": (now + timedelta(seconds=120)).isoformat(),
                },
                headers=self._headers(drv_tok),
            ).status_code,
            400,
        )

        # 2. Rapid HTTP consecutive calls hit 429 rate limit
        r_ok = self.client.post(
            f"/api/v1/trips/{trip_id}/tracking/location",
            json={"latitude": 18.9500, "longitude": 72.8350, "recorded_at": now.isoformat()},
            headers=self._headers(drv_tok),
        )
        self.assertEqual(r_ok.status_code, 200)

        r_fast = self.client.post(
            f"/api/v1/trips/{trip_id}/tracking/location",
            json={
                "latitude": 18.9505,
                "longitude": 72.8352,
                "recorded_at": (now + timedelta(milliseconds=300)).isoformat(),
            },
            headers=self._headers(drv_tok),
        )
        self.assertEqual(r_fast.status_code, 429)

        # 3. Bounded retention & deterministic jump/staleness service checks
        db = self._TestSessionLocal()
        try:
            drv_user = db.query(UserModel).filter(UserModel.id == drv_uid).first()
            base_t = now + timedelta(seconds=5)
            # Out-of-order recorded_at rejected (400)
            with self.assertRaises(Exception) as exc_ooo:
                tracking_service.ingest_driver_location(
                    db,
                    drv_user,
                    trip_id,
                    LocationUpdateRequest(
                        latitude=18.951,
                        longitude=72.836,
                        recorded_at=now - timedelta(seconds=10),
                    ),
                    now_utc=base_t,
                )
            self.assertEqual(getattr(exc_ooo.exception, "status_code", None), 400)

            # Implausible jump (CSMT -> Pune ~120km in 5 seconds) rejected (400)
            with self.assertRaises(Exception) as exc_jump:
                tracking_service.ingest_driver_location(
                    db,
                    drv_user,
                    trip_id,
                    LocationUpdateRequest(
                        latitude=18.5204,
                        longitude=73.8567,
                        recorded_at=base_t,
                    ),
                    now_utc=base_t,
                )
            self.assertEqual(getattr(exc_jump.exception, "status_code", None), 400)

            # Ingest 24 gradual valid points -> bounded retention keeps <= 20 points!
            for idx in range(1, 25):
                step_t = now + timedelta(seconds=idx * 4)
                tracking_service.ingest_driver_location(
                    db,
                    drv_user,
                    trip_id,
                    LocationUpdateRequest(
                        latitude=18.9500 + idx * 0.0005,
                        longitude=72.8350 + idx * 0.0002,
                        recorded_at=step_t,
                        accuracy_m=10.0,
                    ),
                    now_utc=step_t,
                )

            pt_count = (
                db.query(TripLocationPointModel)
                .filter(TripLocationPointModel.trip_id == trip_id)
                .count()
            )
            self.assertLessEqual(pt_count, 20)

            # Check staleness classification when 60s elapse without updates
            stale_view = tracking_service.get_trip_tracking_state(
                db,
                drv_user,
                trip_id,
                now_utc=now + timedelta(seconds=24 * 4 + 60),
            )
            self.assertTrue(stale_view.is_stale)
            self.assertEqual(stale_view.freshness_status, "stale")
        finally:
            db.close()

        # 4. Pause & Stop lifecycle + Cancelled trip stops upcoming session cleanly
        p_res = self.client.post(
            f"/api/v1/trips/{trip_id}/tracking/pause", headers=self._headers(drv_tok)
        )
        self.assertEqual(p_res.status_code, 200)
        self.assertEqual(p_res.json()["tracking_status"], "paused")
        self.assertEqual(p_res.json()["freshness_status"], "paused")
        # Pause blocks coordinate updates (409)
        self.assertEqual(
            self.client.post(
                f"/api/v1/trips/{trip_id}/tracking/location",
                json={"latitude": 19.01, "longitude": 72.84, "recorded_at": datetime.now(timezone.utc).isoformat()},
                headers=self._headers(drv_tok),
            ).status_code,
            409,
        )

        # Explicit stop purges coordinates and points cleanly; repeat stop is idempotent
        stop_res = self.client.post(
            f"/api/v1/trips/{trip_id}/tracking/stop",
            json={"reason": "Driver manual stop"},
            headers=self._headers(drv_tok),
        )
        self.assertEqual(stop_res.status_code, 200)
        self.assertEqual(stop_res.json()["tracking_status"], "stopped")
        self.assertIsNone(stop_res.json()["location"])
        self.assertEqual(stop_res.json()["recent_points_count"], 0)
        self.assertEqual(
            self.client.post(
                f"/api/v1/trips/{trip_id}/tracking/stop", headers=self._headers(drv_tok)
            ).status_code,
            200,
        )

        # Test driver cancel cleanly terminates tracking even on upcoming cancelled trip
        drv3_tok, _ = self._create_user_with_token("drv5a_3", "Driver Three", role="driver")
        _, _, trip2_id, _ = self._setup_driver_vehicle_and_trip(
            drv3_tok, adm_tok, "P5A3"
        )
        self.assertEqual(
            self.client.post(
                f"/api/v1/driver-trips/{trip2_id}/cancel",
                json={"reason": "Cancelled prior to departure"},
                headers=self._headers(drv3_tok),
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.post(
                f"/api/v1/trips/{trip2_id}/tracking/start", headers=self._headers(drv3_tok)
            ).status_code,
            409,
        )

    def test_03_tracking_hook_failure_never_corrupts_trip_or_booking_state(self):
        from unittest.mock import patch

        adm_tok, _ = self._create_user_with_token("adm5a_3", "Ops Lead", role="admin")
        drv_tok, _ = self._create_user_with_token("drv5a_4", "Driver Four", role="driver")
        p_tok, _ = self._create_user_with_token("p5a_4", "Passenger Four")

        _, _, trip_id, dep_at = self._setup_driver_vehicle_and_trip(
            drv_tok, adm_tok, "P5A4"
        )
        bk_id = self._book_passenger(p_tok, dep_at, seats=1)

        with patch(
            "backend.app.repositories.tracking_repo.get_session_by_trip_id",
            side_effect=RuntimeError("Simulated tracking DB error"),
        ):
            r_start = self.client.post(
                f"/api/v1/driver-trips/{trip_id}/start",
                headers=self._headers(drv_tok),
            )
        self.assertEqual(r_start.status_code, 200, r_start.text)
        self.assertEqual(r_start.json()["status"], "in_progress")
        self.assertEqual(
            self.client.get(
                f"/api/v1/bookings/{bk_id}", headers=self._headers(p_tok)
            ).json()["status"],
            "boarded",
        )


if __name__ == "__main__":
    unittest.main()
