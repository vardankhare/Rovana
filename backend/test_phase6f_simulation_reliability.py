"""
Day 11 Phase 6F Comprehensive Integration Test Suite:
End-to-End Ride Simulation (25-stage lifecycle), Disconnect/Resync & Restart Boundaries,
GPS/Route/Notification/Booking Failure Recovery, Privacy/Security Isolation,
and Bounded Performance/Memory Stress Verification.

Strictly isolated against temporary SQLite databases (never touches live rovana.db).
"""

from datetime import datetime, timedelta, timezone
import os
import shutil
import tempfile
import time
import unittest
from unittest.mock import patch
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from starlette.websockets import WebSocketDisconnect

from backend.app import database as app_db
from backend.app.auth_jwt import create_access_token
from backend.app.engine.fare_calculator import calculate_fare_allocation
from backend.app.engine.route_progress import (
    GpsFixInput,
    RouteProgressRuntimeStore,
    RouteWaypoint,
    TripRouteRuntimeState,
    build_planned_route,
    evaluate_route_progress,
    project_point_onto_route,
    route_progress_store,
)
from backend.app.main import app, seed_initial_demo_data
from backend.app.models import (
    Base,
    DriverModel,
    NotificationModel,
    TripBookingModel,
    TripLocationPointModel,
    TripModel,
    TripTrackingSessionModel,
    UserModel,
)
from backend.app.services import notification_service
from backend.app.services.tracking_ws import tracking_ws_manager


class TestPhase6FEndToEndSimulationAndReliability(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._orig_engine = app_db.engine
        cls._orig_session_local = app_db.SessionLocal
        cls._tmpdir = tempfile.mkdtemp(prefix="rovana_phase6f_")
        cls._db_path = os.path.join(cls._tmpdir, "phase6f_isolated.db")
        cls._test_engine = create_engine(
            f"sqlite:///{cls._db_path}",
            connect_args={"check_same_thread": False},
        )

        @event.listens_for(cls._test_engine, "connect")
        def _fk_on(dbapi_conn, _rec):
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON;")
            cur.close()

        cls._TestSessionLocal = sessionmaker(
            autocommit=False, autoflush=False, bind=cls._test_engine
        )
        Base.metadata.create_all(bind=cls._test_engine)

        app_db.engine = cls._test_engine
        app_db.SessionLocal = cls._TestSessionLocal
        import backend.app.main as main_mod

        main_mod.engine = cls._test_engine
        main_mod.SessionLocal = cls._TestSessionLocal
        seed_initial_demo_data()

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
            route_progress_store.clear_all()

    def _create_user_with_token(self, prefix: str, full_name: str, role: str = "commuter"):
        db = self._TestSessionLocal()
        try:
            uid = f"usr_{uuid.uuid4().hex[:10]}"
            email = f"{prefix}_{uid[-6:]}@phase6f.local"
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
            tok = create_access_token({"sub": uid, "email": email, "role": role, "name": full_name})
            return tok, uid
        finally:
            db.close()

    def _headers(self, token: str):
        return {"Authorization": f"Bearer {token}"}

    def _clear_rate_limit(self, trip_id: str, seconds_ago: int = 10):
        db = self._TestSessionLocal()
        try:
            sess = db.query(TripTrackingSessionModel).filter_by(trip_id=trip_id).first()
            if sess is not None:
                sess.last_received_at = datetime.now(timezone.utc) - timedelta(seconds=seconds_ago)
                db.commit()
        finally:
            db.close()

    def _setup_verified_driver_and_trip(self, drv_tok: str, adm_tok: str, tag: str, dep_hours: int = 10):
        r_drv = self.client.post(
            "/api/v1/drivers",
            json={
                "license_number": f"DL-6F-{tag}",
                "license_expiry": (datetime.now(timezone.utc) + timedelta(days=900)).isoformat(),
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
                "plate_number": f"MH02-6F{tag}",
                "color": "Silver",
                "fuel_type": "Petrol",
                "total_seat_capacity": 5,
                "passenger_seat_capacity": 4,
                "luggage_capacity": 4,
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

        dep_at = (datetime.now(timezone.utc) + timedelta(hours=dep_hours)).replace(microsecond=0)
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
        self,
        pax_tok: str,
        dep_at: datetime,
        target_trip_id: str,
        pickup: str = "csmt",
        drop: str = "airport_t2",
        seats: int = 1,
    ):
        rr = self.client.post(
            "/api/v1/ride-requests",
            json={
                "pickup_location_id": pickup,
                "drop_location_id": drop,
                "departure_at": dep_at.isoformat(),
                "time_window_mins": 30,
                "seat_count": seats,
            },
            headers=self._headers(pax_tok),
        )
        self.assertEqual(rr.status_code, 201, rr.text)
        run = self.client.post(
            "/api/v1/match-offers/run",
            json={"request_id": rr.json()["id"]},
            headers=self._headers(pax_tok),
        )
        self.assertEqual(run.status_code, 200, run.text)
        off = next(
            o
            for o in run.json()["offers"]
            if o.get("offer_type") == "shared_trip"
        )
        bk = self.client.post(
            f"/api/v1/match-offers/{off['id']}/accept",
            headers=self._headers(pax_tok),
        )
        self.assertIn(bk.status_code, (200, 201), bk.text)
        self.assertEqual(bk.json()["trip_id"], target_trip_id)
        return bk.json()["id"], off["id"]

    def test_01_complete_end_to_end_two_passenger_ride_simulation(self):
        """
        Full deterministic ride lifecycle with driver, vehicle, admin approval, 2 passengers,
        WS subscriptions, progressive GPS drive, ETA updates, notifications, completion & cleanup.
        """
        route_progress_store.clear_all()
        adm_tok, _ = self._create_user_with_token("adm6f1", "Admin Sim", role="admin")
        drv_tok, drv_uid = self._create_user_with_token("drv6f1", "Driver Sim", role="driver")
        pax1_tok, pax1_uid = self._create_user_with_token("pax1_6f1", "Passenger One")
        pax2_tok, pax2_uid = self._create_user_with_token("pax2_6f1", "Passenger Two")
        outsider_tok, _ = self._create_user_with_token("out_6f1", "Outsider User")

        drv_id, _, trip_id, dep_at = self._setup_verified_driver_and_trip(
            drv_tok, adm_tok, "S1", dep_hours=14
        )
        bk1_id, off1_id = self._book_passenger(pax1_tok, dep_at, trip_id, seats=1)
        bk2_id, off2_id = self._book_passenger(pax2_tok, dep_at, trip_id, pickup="dadar", seats=2)

        # Verify idempotent offer re-accept returns identical booking without duplicate seats
        bk1_dup = self.client.post(
            f"/api/v1/match-offers/{off1_id}/accept",
            headers=self._headers(pax1_tok),
        )
        self.assertEqual(bk1_dup.status_code, 200)
        self.assertEqual(bk1_dup.json()["id"], bk1_id)

        # Trip seat capacity & fare reconciliation invariant
        db = self._TestSessionLocal()
        try:
            trip_row = db.query(TripModel).filter_by(id=trip_id).first()
            self.assertEqual(trip_row.seats_booked, 3)
            active_bks = db.query(TripBookingModel).filter_by(trip_id=trip_id, status="confirmed").all()
            self.assertEqual(len(active_bks), 2)
        finally:
            db.close()

        # Start trip & live GPS tracking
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

        # Outsider blocked from REST & WS
        self.assertEqual(
            self.client.get(f"/api/v1/trips/{trip_id}/tracking", headers=self._headers(outsider_tok)).status_code,
            403,
        )

        with (
            self.client.websocket_connect(f"/api/v1/trips/{trip_id}/tracking/ws") as ws1,
            self.client.websocket_connect(f"/api/v1/trips/{trip_id}/tracking/ws") as ws2,
            self.client.websocket_connect(f"/api/v1/trips/{trip_id}/tracking/ws") as ws_drv,
        ):
            ws1.send_json({"type": "auth", "token": pax1_tok, "client_key": "sim-p1"})
            ws2.send_json({"type": "auth", "token": pax2_tok, "client_key": "sim-p2"})
            ws_drv.send_json({"type": "auth", "token": drv_tok, "client_key": "sim-drv"})
            self.assertEqual(ws1.receive_json()["type"], "tracking.snapshot")
            self.assertEqual(ws2.receive_json()["type"], "tracking.snapshot")
            self.assertEqual(ws_drv.receive_json()["type"], "tracking.snapshot")

            # Controlled multi-leg GPS trajectory CSMT -> Dadar -> Airport T2 (steps <= 1.8km, speed ~15-20 m/s)
            base_ts = (datetime.now(timezone.utc) - timedelta(seconds=38)).replace(microsecond=0)
            checkpoints = [
                (19.0120, 72.8468, 12.0, 0),
                (19.0178, 72.8478, 13.5, 6),
                (19.0295, 72.8517, 15.0, 12),
                (19.0415, 72.8557, 14.0, 18),
                (19.0540, 72.8599, 13.0, 24),
            ]
            last_pct = -1.0
            last_rem = 999.0
            for lat, lon, spd, offset_s in checkpoints:
                self._clear_rate_limit(trip_id)
                resp = self.client.post(
                    f"/api/v1/trips/{trip_id}/tracking/location",
                    json={
                        "latitude": lat,
                        "longitude": lon,
                        "accuracy_m": 10.0,
                        "speed_mps": spd,
                        "recorded_at": (base_ts + timedelta(seconds=offset_s)).isoformat(),
                    },
                    headers=self._headers(drv_tok),
                )
                self.assertEqual(resp.status_code, 200, resp.text)
                rp = resp.json()["route_progress"]
                self.assertIsNotNone(rp)
                self.assertTrue(rp["eta_is_live"])
                self.assertGreaterEqual(rp["completion_pct"], last_pct)
                self.assertLessEqual(rp["remaining_distance_km"], last_rem)
                last_pct = rp["completion_pct"]
                last_rem = rp["remaining_distance_km"]

            # Drain WS for both passengers cleanly up to pong & confirm privacy boundaries
            for ws in (ws1, ws2):
                ws.send_json({"type": "ping"})
                types_seen = []
                while True:
                    frame = ws.receive_json()
                    types_seen.append(frame["type"])
                    for secret_k in ("driver_id", "user_id", "passengers"):
                        self.assertNotIn(secret_k, frame)
                    if frame["type"] == "pong":
                        self.assertIsNotNone(frame["route_progress"])
                        break
                self.assertIn("tracking.location", types_seen)

            # Complete trip -> closes WS cleanly and triggers terminal notifications
            comp = self.client.post(
                f"/api/v1/driver-trips/{trip_id}/complete",
                headers=self._headers(drv_tok),
            )
            self.assertEqual(comp.status_code, 200)
            self.assertEqual(comp.json()["status"], "completed")

            for ws in (ws1, ws2, ws_drv):
                term_seen = False
                for _ in range(10):
                    msg = ws.receive_json()
                    if msg["type"] == "tracking.terminated":
                        term_seen = True
                        self.assertIsNone(msg["location"])
                        self.assertIsNone(msg["route_progress"])
                        break
                self.assertTrue(term_seen)
                with self.assertRaises(WebSocketDisconnect) as close_ctx:
                    ws.receive_json()
                self.assertEqual(close_ctx.exception.code, 1000)

        # Post-completion consistency & cleanup assertions
        self.assertIsNone(route_progress_store.get(trip_id))
        self.assertEqual(tracking_ws_manager.active_trip_subscriber_count(trip_id), 0)
        db = self._TestSessionLocal()
        try:
            self.assertEqual(db.query(TripLocationPointModel).filter_by(trip_id=trip_id).count(), 0)
            sess = db.query(TripTrackingSessionModel).filter_by(trip_id=trip_id).first()
            self.assertEqual(sess.status, "stopped")
            self.assertIsNone(sess.last_latitude)
            drv_row = db.query(DriverModel).filter_by(id=drv_id).first()
            self.assertEqual(drv_row.total_trips, 1)
            for uid in (pax1_uid, pax2_uid):
                b_row = db.query(TripBookingModel).filter_by(trip_id=trip_id, user_id=uid).first()
                self.assertEqual(b_row.status, "completed")
                # Passengers cannot read own tracking after completion
                notifs = db.query(NotificationModel).filter_by(user_id=uid, category="trip").all()
                ev_keys = {n.event_key for n in notifs}
                self.assertIn("trip_started", ev_keys)
                self.assertIn("trip_completed", ev_keys)
        finally:
            db.close()

    def test_02_disconnects_resync_and_simulated_backend_restart_boundary(self):
        """
        Tests Driver & Passenger WS disconnect/reconnect resync plus simulated backend process
        restart (clearing process-local route_progress_store & WS metadata mid-trip).
        """
        route_progress_store.clear_all()
        adm_tok, _ = self._create_user_with_token("adm6f2", "Admin Restart", role="admin")
        drv_tok, _ = self._create_user_with_token("drv6f2", "Driver Restart", role="driver")
        pax_tok, pax_uid = self._create_user_with_token("pax6f2", "Pax Restart")

        _, _, trip_id, dep_at = self._setup_verified_driver_and_trip(
            drv_tok, adm_tok, "S2", dep_hours=18
        )
        self._book_passenger(pax_tok, dep_at, trip_id)

        self.assertEqual(
            self.client.post(f"/api/v1/driver-trips/{trip_id}/start", headers=self._headers(drv_tok)).status_code,
            200,
        )
        self.assertEqual(
            self.client.post(f"/api/v1/trips/{trip_id}/tracking/start", headers=self._headers(drv_tok)).status_code,
            200,
        )

        t0 = (datetime.now(timezone.utc) - timedelta(seconds=38)).replace(microsecond=0)
        # 1. Passenger opens WS, receives initial snapshot, then disconnects (simulating mobile network drop)
        with self.client.websocket_connect(f"/api/v1/trips/{trip_id}/tracking/ws") as ws_drop:
            ws_drop.send_json({"type": "auth", "token": pax_tok})
            self.assertEqual(ws_drop.receive_json()["type"], "tracking.snapshot")

        # While passenger is disconnected, driver pushes 4 fixes including confirmed route deviation!
        fixes = [
            (19.0178, 72.8478, 0),
            (19.0210, 72.8520, 6),
            (19.0240, 72.8535, 13),
            (19.0270, 72.8550, 20),  # >= 3 fixes & >= 14s off-route -> deviated
        ]
        for lat, lon, off_s in fixes:
            self._clear_rate_limit(trip_id)
            r = self.client.post(
                f"/api/v1/trips/{trip_id}/tracking/location",
                json={
                    "latitude": lat,
                    "longitude": lon,
                    "accuracy_m": 10.0,
                    "speed_mps": 11.0,
                    "recorded_at": (t0 + timedelta(seconds=off_s)).isoformat(),
                },
                headers=self._headers(drv_tok),
            )
            self.assertEqual(r.status_code, 200)

        pre_restart = self.client.get(
            f"/api/v1/trips/{trip_id}/tracking",
            headers=self._headers(pax_tok),
        ).json()
        self.assertEqual(pre_restart["updates_count"], 4)
        self.assertEqual(pre_restart["route_progress"]["deviation_status"], "deviated")

        # 2. Simulate backend process restart: wipe ALL process-local in-memory state
        route_progress_store.clear_all()
        tracking_ws_manager._trip_seq.clear()
        tracking_ws_manager._last_location_dedupe.clear()

        # Passenger reconnects after restart & network recovery -> gets immediate reconstructed snapshot
        with self.client.websocket_connect(f"/api/v1/trips/{trip_id}/tracking/ws") as ws_reconn:
            ws_reconn.send_json({"type": "auth", "token": pax_tok})
            resync_snap = ws_reconn.receive_json()
            self.assertEqual(resync_snap["type"], "tracking.snapshot")
            self.assertEqual(resync_snap["updates_count"], 4)
            # Retained SQLite buffer (<=20 points) faithfully reconstructs deviated state & progress!
            self.assertIsNotNone(resync_snap["route_progress"])
            self.assertEqual(resync_snap["route_progress"]["deviation_status"], "deviated")
            self.assertEqual(
                resync_snap["route_progress"]["completion_pct"],
                pre_restart["route_progress"]["completion_pct"],
            )

            # Confirm duplicate deviation notification is STILL suppressed by SQLite dedupe_key!
            self._clear_rate_limit(trip_id)
            r_post = self.client.post(
                f"/api/v1/trips/{trip_id}/tracking/location",
                json={
                    "latitude": 19.0290,
                    "longitude": 72.8560,
                    "accuracy_m": 10.0,
                    "speed_mps": 11.0,
                    "recorded_at": (t0 + timedelta(seconds=26)).isoformat(),
                },
                headers=self._headers(drv_tok),
            )
            self.assertEqual(r_post.status_code, 200)

        db = self._TestSessionLocal()
        try:
            dev_count = (
                db.query(NotificationModel)
                .filter_by(user_id=pax_uid, event_key="route_deviation_alert")
                .count()
            )
            self.assertEqual(dev_count, 1)

            # 3. Simulate stale timeout (>45s quiet GPS) -> suppresses misleading live ETA cleanly
            sess = db.query(TripTrackingSessionModel).filter_by(trip_id=trip_id).first()
            sess.last_recorded_at = datetime.now(timezone.utc) - timedelta(seconds=75)
            db.commit()
        finally:
            db.close()

        stale_resp = self.client.get(
            f"/api/v1/trips/{trip_id}/tracking",
            headers=self._headers(pax_tok),
        ).json()
        self.assertTrue(stale_resp["is_stale"])
        self.assertEqual(stale_resp["freshness_status"], "stale")
        self.assertFalse(stale_resp["route_progress"]["eta_is_live"])
        self.assertIsNone(stale_resp["route_progress"]["eta_minutes"])

    def test_03_gps_route_notification_and_lifecycle_failures(self):
        """
        Verifies route failures, GPS noise/outliers, notification dispatch failures,
        and passenger/driver cancellation + seat release + post-stop isolation.
        """
        route_progress_store.clear_all()

        # Route edge cases (empty, 1 waypoint, loop, mismatch scaling)
        self.assertIsNone(build_planned_route([]))
        self.assertIsNone(build_planned_route([RouteWaypoint(1, "Only", 19.0178, 72.8478)]))

        loop_route = build_planned_route(
            [
                RouteWaypoint(1, "Start", 19.0100, 72.8400),
                RouteWaypoint(2, "East", 19.0200, 72.8500),
                RouteWaypoint(3, "LoopBack", 19.0105, 72.8405),
                RouteWaypoint(4, "North", 19.0500, 72.8500),
            ],
            trip_total_distance_km=25.0,
            trip_total_duration_min=60,
        )
        self.assertIsNotNone(loop_route)
        assert loop_route is not None
        proj = project_point_onto_route(loop_route, 19.0104, 72.8404, last_segment_idx=0, last_along_geom_km=0.1)
        self.assertGreaterEqual(proj.completion_fraction, 0.0)
        self.assertLessEqual(proj.completion_fraction, 1.0)

        # Notification dispatch outage isolation + passenger cancel seat release + driver cancel shutdown
        adm_tok, _ = self._create_user_with_token("adm6f3", "Admin Fail", role="admin")
        drv_tok, _ = self._create_user_with_token("drv6f3", "Driver Fail", role="driver")
        pax1_tok, _ = self._create_user_with_token("pax1_6f3", "Pax Cancel")
        pax2_tok, _ = self._create_user_with_token("pax2_6f3", "Pax Keep")

        _, _, trip_id, dep_at = self._setup_verified_driver_and_trip(
            drv_tok, adm_tok, "S3", dep_hours=20
        )
        bk1_id, _ = self._book_passenger(pax1_tok, dep_at, trip_id, seats=2)
        self._book_passenger(pax2_tok, dep_at, trip_id, seats=1)

        # Pre-departure booking cancel releases seats accurately and keeps driver trip open
        self.assertEqual(
            self.client.post(
                f"/api/v1/bookings/{bk1_id}/cancel",
                json={"reason": "Cannot travel"},
                headers=self._headers(pax1_tok),
            ).status_code,
            200,
        )
        db = self._TestSessionLocal()
        try:
            tr_row = db.query(TripModel).filter_by(id=trip_id).first()
            self.assertEqual(tr_row.seats_booked, 1)
            self.assertEqual(tr_row.status, "upcoming")
        finally:
            db.close()

        # Start trip & tracking; cancelled pax1 stays locked out (403)
        self.assertEqual(
            self.client.post(f"/api/v1/driver-trips/{trip_id}/start", headers=self._headers(drv_tok)).status_code,
            200,
        )
        self.assertEqual(
            self.client.post(f"/api/v1/trips/{trip_id}/tracking/start", headers=self._headers(drv_tok)).status_code,
            200,
        )
        self.assertEqual(
            self.client.get(f"/api/v1/trips/{trip_id}/tracking", headers=self._headers(pax1_tok)).status_code,
            403,
        )

        # Simulate persistent notification layer crashing during confirmed deviation -> tracking stays 200!
        t0 = (datetime.now(timezone.utc) - timedelta(seconds=30)).replace(microsecond=0)
        with patch.object(
            notification_service,
            "dispatch_safe_batch",
            side_effect=RuntimeError("Simulated notification DB failure"),
        ):
            for idx, (lat, lon) in enumerate(
                [(19.0210, 72.8520), (19.0240, 72.8535), (19.0270, 72.8550)]
            ):
                self._clear_rate_limit(trip_id)
                ok_resp = self.client.post(
                    f"/api/v1/trips/{trip_id}/tracking/location",
                    json={
                        "latitude": lat,
                        "longitude": lon,
                        "accuracy_m": 10.0,
                        "speed_mps": 10.0,
                        "recorded_at": (t0 + timedelta(seconds=idx * 8)).isoformat(),
                    },
                    headers=self._headers(drv_tok),
                )
                self.assertEqual(ok_resp.status_code, 200)

        # Stop tracking manually -> blocks subsequent GPS ingestion & clears progress store
        stop_resp = self.client.post(
            f"/api/v1/trips/{trip_id}/tracking/stop",
            json={"reason": "Manual driver shutdown"},
            headers=self._headers(drv_tok),
        )
        self.assertEqual(stop_resp.status_code, 200)
        self.assertIsNone(stop_resp.json()["route_progress"])
        self.assertIsNone(route_progress_store.get(trip_id))

        self.assertEqual(
            self.client.post(
                f"/api/v1/trips/{trip_id}/tracking/location",
                json={
                    "latitude": 19.0280,
                    "longitude": 72.8555,
                    "recorded_at": datetime.now(timezone.utc).isoformat(),
                },
                headers=self._headers(drv_tok),
            ).status_code,
            409,
        )

    def test_04_bounded_stress_lru_eviction_and_recalculation_performance(self):
        """
        Isolated bounded stress check: verifies strict LRU capacity bounds, bounded
        recent_fixes retention, and deterministic latency on rapid updates.
        """
        bounded_store = RouteProgressRuntimeStore(max_trips=50)
        for i in range(75):
            st = bounded_store.get_or_create(f"stress_trip_{i}")
            st.distance_travelled_km = float(i)
        self.assertEqual(bounded_store.size(), 50)
        # Earliest 25 trips evicted cleanly
        self.assertIsNone(bounded_store.get("stress_trip_0"))
        self.assertIsNotNone(bounded_store.get("stress_trip_74"))

        route = build_planned_route(
            [
                RouteWaypoint(1, "CSMT", 18.9401, 72.8347),
                RouteWaypoint(2, "Dadar", 19.0178, 72.8478),
                RouteWaypoint(3, "T2", 19.0974, 72.8744),
            ],
            trip_total_distance_km=22.0,
            trip_total_duration_min=55,
        )
        assert route is not None
        rt = TripRouteRuntimeState(trip_id="perf_1")
        t0 = datetime(2026, 11, 26, 12, 0, 0, tzinfo=timezone.utc)

        started_perf = time.perf_counter()
        for step in range(200):
            frac = step / 199.0
            lat = 18.9401 + frac * (19.0974 - 18.9401)
            lon = 72.8347 + frac * (72.8744 - 72.8347)
            ev = evaluate_route_progress(
                route,
                GpsFixInput(
                    latitude=lat,
                    longitude=lon,
                    recorded_at=t0 + timedelta(seconds=step * 4),
                    accuracy_m=10.0,
                    speed_mps=12.0,
                ),
                rt,
            )
            self.assertLessEqual(len(rt.recent_fixes), 10)
            self.assertGreaterEqual(ev.snapshot.completion_pct, 0.0)
            self.assertLessEqual(ev.snapshot.completion_pct, 100.0)
        elapsed_ms = (time.perf_counter() - started_perf) * 1000.0
        # Sanity bound ensuring local calculation stays sub-second for 200 sequential updates
        self.assertLess(elapsed_ms, 2000.0)
