"""
Comprehensive Phase 6E Test Suite:
Live GPS Route Progress, Smoothed ETA Recalculation, Stateful Deviation & Recovery,
WebSocket Event Streaming, Deduplicated Notifications & Authorization/Cleanup Security.
Strictly uses isolated tempfile SQLite database (never touches live backend/app/rovana.db).
"""

from datetime import datetime, timedelta, timezone
import os
import shutil
import tempfile
import unittest
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from starlette.websockets import WebSocketDisconnect

from backend.app import database as app_db
from backend.app.auth_jwt import create_access_token
from backend.app.engine.route_progress import (
    GpsFixInput,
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
    NotificationModel,
    TripTrackingSessionModel,
    UserModel,
)
from backend.app.services.tracking_ws import tracking_ws_manager


class TestPhase6ERouteProgressEngine(unittest.TestCase):
    def _sample_route(self):
        # Corridor along South -> Central -> Suburbs Mumbai (~15-18 km total)
        waypoints = [
            RouteWaypoint(1, "CSMT", 18.9401, 72.8347, "waypoint", "completed"),
            RouteWaypoint(2, "Dadar", 19.0178, 72.8478, "pickup", "pending"),
            RouteWaypoint(3, "Bandra", 19.0544, 72.8402, "waypoint", "pending"),
            RouteWaypoint(4, "Mumbai Airport T2", 19.0974, 72.8744, "dropoff", "pending"),
        ]
        route = build_planned_route(waypoints, trip_total_distance_km=22.0, trip_total_duration_min=55)
        self.assertIsNotNone(route)
        return route

    def test_01_route_construction_projection_monotonicity_and_stationary_guard(self):
        route = self._sample_route()
        assert route is not None

        # Cancelled and duplicate consecutive waypoints filtered cleanly
        dup_route = build_planned_route(
            [
                RouteWaypoint(1, "A", 18.9401, 72.8347, "waypoint", "pending"),
                RouteWaypoint(2, "A dup", 18.9401, 72.8347, "pickup", "pending"),
                RouteWaypoint(3, "Cancelled", 19.5000, 72.9000, "pickup", "cancelled"),
                RouteWaypoint(4, "B", 19.0178, 72.8478, "dropoff", "pending"),
            ]
        )
        self.assertIsNotNone(dup_route)
        assert dup_route is not None
        self.assertEqual(len(dup_route.segments), 1)

        # Projection near Dadar vertex (~segment 0 end / segment 1 start)
        proj_dadar = project_point_onto_route(route, 19.0178, 72.8478)
        self.assertLess(proj_dadar.cross_track_distance_m, 20.0)
        self.assertGreater(proj_dadar.completion_fraction, 0.35)
        self.assertLess(proj_dadar.completion_fraction, 0.65)

        t0 = datetime(2026, 11, 26, 10, 0, 0, tzinfo=timezone.utc)
        rt = TripRouteRuntimeState(trip_id="unit_1")

        # Initial point near CSMT -> Dadar (approx 30% along leg 0)
        ev1 = evaluate_route_progress(
            route,
            GpsFixInput(18.9650, 72.8390, t0, accuracy_m=10.0, speed_mps=10.0),
            rt,
        )
        self.assertGreater(ev1.snapshot.distance_travelled_km, 0.0)
        self.assertGreater(ev1.snapshot.completion_pct, 0.0)
        self.assertTrue(ev1.snapshot.eta_is_live)
        self.assertIsNotNone(ev1.snapshot.eta_minutes)

        # Advance to Dadar
        ev2 = evaluate_route_progress(
            route,
            GpsFixInput(19.0178, 72.8478, t0 + timedelta(minutes=8), accuracy_m=8.0, speed_mps=11.0),
            rt,
        )
        self.assertGreater(ev2.snapshot.distance_travelled_km, ev1.snapshot.distance_travelled_km)
        self.assertEqual(ev2.snapshot.deviation_status, "on_route")

        # Stationary period with slight <20m GPS jitter -> progress holds without creeping
        ev3 = evaluate_route_progress(
            route,
            GpsFixInput(19.01775, 72.84775, t0 + timedelta(minutes=8, seconds=20), accuracy_m=15.0, speed_mps=0.2),
            rt,
        )
        self.assertTrue(ev3.snapshot.is_stationary)
        self.assertEqual(ev3.snapshot.distance_travelled_km, ev2.snapshot.distance_travelled_km)
        self.assertIsNotNone(ev3.snapshot.eta_minutes)  # No zero-division blowup!

        # Minor backward jitter (~120m) rejected by monotonic progress guard
        ev4 = evaluate_route_progress(
            route,
            GpsFixInput(19.0165, 72.8476, t0 + timedelta(minutes=8, seconds=26), accuracy_m=20.0, speed_mps=4.0),
            rt,
        )
        self.assertEqual(ev4.snapshot.distance_travelled_km, ev2.snapshot.distance_travelled_km)

        # Sustained verified backtrack (>= 3 high-accuracy points >= 350m back) adjusts progress honestly
        for idx, lat in enumerate((19.0080, 19.0050, 19.0020), start=1):
            ev_back = evaluate_route_progress(
                route,
                GpsFixInput(lat, 72.8455, t0 + timedelta(minutes=8, seconds=30 + idx * 5), accuracy_m=10.0, speed_mps=8.0),
                rt,
            )
        self.assertLess(ev_back.snapshot.distance_travelled_km, ev2.snapshot.distance_travelled_km)

    def test_02_smoothed_eta_stale_suppression_and_deviation_recovery_hysteresis(self):
        route = self._sample_route()
        assert route is not None
        t0 = datetime(2026, 11, 26, 11, 0, 0, tzinfo=timezone.utc)
        rt = TripRouteRuntimeState(trip_id="unit_dev")

        # Start on corridor near Dadar -> Bandra
        evaluate_route_progress(
            route,
            GpsFixInput(19.0178, 72.8478, t0, accuracy_m=10.0, speed_mps=12.0),
            rt,
        )

        # Low-accuracy noisy reading far east -> classified 'uncertain_signal', NOT deviated
        noisy = evaluate_route_progress(
            route,
            GpsFixInput(19.0250, 72.8600, t0 + timedelta(seconds=6), accuracy_m=220.0, speed_mps=9.0),
            rt,
        )
        self.assertEqual(noisy.snapshot.signal_quality, "low")
        self.assertEqual(noisy.snapshot.deviation_status, "uncertain_signal")
        self.assertFalse(noisy.snapshot.is_deviated)
        self.assertFalse(noisy.deviation_just_confirmed)

        # Single valid outlier off-route -> 'potential_deviation', NEVER confirmed immediately
        off1 = evaluate_route_progress(
            route,
            GpsFixInput(19.0260, 72.8550, t0 + timedelta(seconds=12), accuracy_m=10.0, speed_mps=10.0),
            rt,
        )
        self.assertEqual(off1.snapshot.deviation_status, "potential_deviation")
        self.assertFalse(off1.deviation_just_confirmed)
        self.assertFalse(off1.notify_deviation)

        # Point 2 off-route (8s since off1 < 12s min duration) -> still awaiting confirmation
        off2 = evaluate_route_progress(
            route,
            GpsFixInput(19.0275, 72.8560, t0 + timedelta(seconds=20), accuracy_m=10.0, speed_mps=10.0),
            rt,
        )
        self.assertEqual(off2.snapshot.deviation_status, "potential_deviation")
        self.assertFalse(off2.deviation_just_confirmed)

        # Point 3 off-route (>= 3 fixes & >= 12s duration & ~1.2km off-route) -> confirmed deviation!
        off3 = evaluate_route_progress(
            route,
            GpsFixInput(19.0290, 72.8570, t0 + timedelta(seconds=28), accuracy_m=10.0, speed_mps=10.0),
            rt,
        )
        self.assertEqual(off3.snapshot.deviation_status, "deviated")
        self.assertTrue(off3.snapshot.is_deviated)
        self.assertTrue(off3.deviation_just_confirmed)
        self.assertTrue(off3.notify_deviation)

        # Continued off-route reading stays deviated without spamming duplicate deviation notification
        off4 = evaluate_route_progress(
            route,
            GpsFixInput(19.0310, 72.8575, t0 + timedelta(seconds=34), accuracy_m=10.0, speed_mps=10.0),
            rt,
        )
        self.assertTrue(off4.snapshot.is_deviated)
        self.assertFalse(off4.deviation_just_confirmed)
        self.assertFalse(off4.notify_deviation)

        # Hysteresis check: returning to ~130m off-route (inside deadband 90..180m) keeps deviated cleanly
        deadband = evaluate_route_progress(
            route,
            GpsFixInput(19.0355, 72.8453, t0 + timedelta(seconds=42), accuracy_m=10.0, speed_mps=10.0),
            rt,
        )
        self.assertTrue(deadband.snapshot.is_deviated)

        # Recovery fix #1 inside <90m -> still needs consecutive confirmation (#2)
        rec1 = evaluate_route_progress(
            route,
            GpsFixInput(19.0361, 72.8440, t0 + timedelta(seconds=50), accuracy_m=10.0, speed_mps=10.0),
            rt,
        )
        self.assertLess(rec1.snapshot.distance_from_route_m, 90.0)
        self.assertFalse(rec1.recovery_just_confirmed)

        # Recovery fix #2 inside <90m -> confirmed recovery!
        rec2 = evaluate_route_progress(
            route,
            GpsFixInput(19.0410, 72.8430, t0 + timedelta(seconds=56), accuracy_m=10.0, speed_mps=10.0),
            rt,
        )
        self.assertEqual(rec2.snapshot.deviation_status, "recovered")
        self.assertFalse(rec2.snapshot.is_deviated)
        self.assertTrue(rec2.recovery_just_confirmed)
        self.assertTrue(rec2.notify_recovery)

        # Stale/paused mode suppresses misleading live ETA while retaining progress %
        stale_eval = evaluate_route_progress(
            route,
            GpsFixInput(19.0420, 72.8428, t0 + timedelta(seconds=62), accuracy_m=10.0, speed_mps=10.0),
            rt,
            is_stale_or_paused=True,
        )
        self.assertFalse(stale_eval.snapshot.eta_is_live)
        self.assertIsNone(stale_eval.snapshot.eta_minutes)
        self.assertEqual(stale_eval.snapshot.eta_source, "stale_suppressed")
        self.assertGreater(stale_eval.snapshot.completion_pct, 0.0)


class TestPhase6EIntegrationEndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._orig_engine = app_db.engine
        cls._orig_session_local = app_db.SessionLocal
        cls._tmpdir = tempfile.mkdtemp(prefix="rovana_phase6e_")
        cls._db_path = os.path.join(cls._tmpdir, "phase6e_test.db")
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
            email = f"{prefix}_{uid[-6:]}@phase6e.local"
            u = UserModel(
                id=uid,
                email=email,
                full_name=full_name,
                phone="+919820066666",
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

    def test_01_live_progress_eta_ws_events_deviation_notifications_and_cleanup(self):
        route_progress_store.clear_all()
        adm_tok, _ = self._create_user_with_token("adm6e", "Admin 6E", role="admin")
        drv_tok, drv_uid = self._create_user_with_token("drv6e", "Driver 6E", role="driver")
        pax_tok, pax_uid = self._create_user_with_token("pax6e", "Pax 6E")
        outsider_tok, _ = self._create_user_with_token("out6e", "Outsider 6E")

        # Register & approve driver + vehicle
        r_drv = self.client.post(
            "/api/v1/drivers",
            json={
                "license_number": "DL-6E-001",
                "license_expiry": (datetime.now(timezone.utc) + timedelta(days=800)).isoformat(),
                "experience_years": 7,
                "home_city": "Mumbai",
            },
            headers=self._headers(drv_tok),
        )
        self.assertEqual(r_drv.status_code, 201)
        drv_id = r_drv.json()["id"]

        r_veh = self.client.post(
            "/api/v1/vehicles",
            json={
                "category": "Sedan",
                "make_model": "Maruti Ciaz",
                "plate_number": "MH01-6E01",
                "color": "White",
                "fuel_type": "Petrol",
                "total_seat_capacity": 5,
                "passenger_seat_capacity": 4,
                "luggage_capacity": 3,
                "wheelchair_accessible": False,
            },
            headers=self._headers(drv_tok),
        )
        self.assertEqual(r_veh.status_code, 201)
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

        dep_at = (datetime.now(timezone.utc) + timedelta(hours=12)).replace(microsecond=0)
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
        trip_id = r_tr.json()["id"]

        # Book passenger
        rr = self.client.post(
            "/api/v1/ride-requests",
            json={
                "pickup_location_id": "csmt",
                "drop_location_id": "airport_t2",
                "departure_at": dep_at.isoformat(),
                "time_window_mins": 30,
                "seat_count": 1,
            },
            headers=self._headers(pax_tok),
        ).json()
        run = self.client.post(
            "/api/v1/match-offers/run",
            json={"request_id": rr["id"]},
            headers=self._headers(pax_tok),
        ).json()
        off = next(o for o in run["offers"] if o.get("offer_type") == "shared_trip")
        bk = self.client.post(
            f"/api/v1/match-offers/{off['id']}/accept",
            headers=self._headers(pax_tok),
        )
        self.assertIn(bk.status_code, (200, 201))

        # Start trip & start live tracking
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

        # Non-participant outsider blocked from reading tracking / route_progress
        self.assertEqual(
            self.client.get(
                f"/api/v1/trips/{trip_id}/tracking",
                headers=self._headers(outsider_tok),
            ).status_code,
            403,
        )

        with self.client.websocket_connect(f"/api/v1/trips/{trip_id}/tracking/ws") as ws_pax:
            ws_pax.send_json({"type": "auth", "token": pax_tok})
            snap0 = ws_pax.receive_json()
            self.assertEqual(snap0["type"], "tracking.snapshot")
            self.assertIsNone(snap0["route_progress"])

            base_ts = (datetime.now(timezone.utc) - timedelta(seconds=42)).replace(microsecond=0)

            # Update #1: approaching Dadar -> returns route_progress in REST + tracking.location
            r1 = self.client.post(
                f"/api/v1/trips/{trip_id}/tracking/location",
                json={
                    "latitude": 19.0140,
                    "longitude": 72.8472,
                    "accuracy_m": 10.0,
                    "speed_mps": 9.0,
                    "recorded_at": base_ts.isoformat(),
                },
                headers=self._headers(drv_tok),
            )
            self.assertEqual(r1.status_code, 200, r1.text)
            rp1 = r1.json()["route_progress"]
            self.assertIsNotNone(rp1)
            self.assertTrue(rp1["eta_is_live"])
            self.assertGreater(rp1["remaining_distance_km"], 5.0)
            evt1 = ws_pax.receive_json()
            self.assertEqual(evt1["type"], "tracking.location")
            self.assertIsNotNone(evt1["route_progress"])

            # Update #2: advance past Dadar (emits tracking.location + route_progress / eta_updated)
            self._clear_rate_limit(trip_id)
            r2 = self.client.post(
                f"/api/v1/trips/{trip_id}/tracking/location",
                json={
                    "latitude": 19.0178,
                    "longitude": 72.8478,
                    "accuracy_m": 10.0,
                    "speed_mps": 18.0,
                    "recorded_at": (base_ts + timedelta(seconds=10)).isoformat(),
                },
                headers=self._headers(drv_tok),
            )
            self.assertEqual(r2.status_code, 200)
            rp2 = r2.json()["route_progress"]
            self.assertGreater(rp2["completion_pct"], rp1["completion_pct"])
            self.assertLess(rp2["remaining_distance_km"], rp1["remaining_distance_km"])

            seen_types = set()
            ws_pax.send_json({"type": "ping"})
            while True:
                msg = ws_pax.receive_json()
                seen_types.add(msg["type"])
                if msg["type"] == "pong":
                    break
            self.assertIn("tracking.location", seen_types)
            self.assertTrue(bool(seen_types & {"route_progress", "eta_updated"}))

            # Single outlier off-route (~320m East) -> potential_deviation ONLY, ZERO deviation notifications
            self._clear_rate_limit(trip_id)
            r_out1 = self.client.post(
                f"/api/v1/trips/{trip_id}/tracking/location",
                json={
                    "latitude": 19.0210,
                    "longitude": 72.8520,
                    "accuracy_m": 10.0,
                    "speed_mps": 10.0,
                    "recorded_at": (base_ts + timedelta(seconds=16)).isoformat(),
                },
                headers=self._headers(drv_tok),
            )
            self.assertEqual(r_out1.status_code, 200)
            self.assertEqual(r_out1.json()["route_progress"]["deviation_status"], "potential_deviation")
            self.assertFalse(r_out1.json()["route_progress"]["is_deviated"])

            # Off-route #2 (t+23s) and #3 (t+30s -> elapsed 14s >= 12s) -> confirms route_deviation
            self._clear_rate_limit(trip_id)
            r_out2 = self.client.post(
                f"/api/v1/trips/{trip_id}/tracking/location",
                json={
                    "latitude": 19.0240,
                    "longitude": 72.8535,
                    "accuracy_m": 10.0,
                    "speed_mps": 10.0,
                    "recorded_at": (base_ts + timedelta(seconds=23)).isoformat(),
                },
                headers=self._headers(drv_tok),
            )
            self.assertEqual(r_out2.status_code, 200)
            self._clear_rate_limit(trip_id)
            r_out3 = self.client.post(
                f"/api/v1/trips/{trip_id}/tracking/location",
                json={
                    "latitude": 19.0270,
                    "longitude": 72.8550,
                    "accuracy_m": 10.0,
                    "speed_mps": 10.0,
                    "recorded_at": (base_ts + timedelta(seconds=30)).isoformat(),
                },
                headers=self._headers(drv_tok),
            )
            self.assertEqual(r_out3.status_code, 200)
            self.assertEqual(r_out3.json()["route_progress"]["deviation_status"], "deviated")
            self.assertTrue(r_out3.json()["route_progress"]["is_deviated"])

            # Confirm 'route_deviation' WS event arrived
            ws_pax.send_json({"type": "ping"})
            dev_types = set()
            while True:
                msg = ws_pax.receive_json()
                dev_types.add(msg["type"])
                if msg["type"] == "pong":
                    break
            self.assertIn("route_deviation", dev_types)

            # Verify exactly 1 deduplicated deviation notification per passenger/driver (no raw coords)
            pax_notifs = self.client.get(
                "/api/v1/notifications", headers=self._headers(pax_tok)
            ).json()["items"]
            dev_notifs = [n for n in pax_notifs if n["event_key"] == "route_deviation_alert"]
            self.assertEqual(len(dev_notifs), 1)
            self.assertNotIn("19.0270", dev_notifs[0]["message"])

            # Recovery: 2 consecutive points back on Dadar -> Airport T2 corridor (<90m) -> 'route_recovered'
            self._clear_rate_limit(trip_id)
            r_rec1 = self.client.post(
                f"/api/v1/trips/{trip_id}/tracking/location",
                json={
                    "latitude": 19.0310,
                    "longitude": 72.8522,
                    "accuracy_m": 10.0,
                    "speed_mps": 11.0,
                    "recorded_at": (base_ts + timedelta(seconds=36)).isoformat(),
                },
                headers=self._headers(drv_tok),
            )
            self.assertEqual(r_rec1.status_code, 200)
            self._clear_rate_limit(trip_id)
            r_rec2 = self.client.post(
                f"/api/v1/trips/{trip_id}/tracking/location",
                json={
                    "latitude": 19.0350,
                    "longitude": 72.8536,
                    "accuracy_m": 10.0,
                    "speed_mps": 11.0,
                    "recorded_at": (base_ts + timedelta(seconds=41)).isoformat(),
                },
                headers=self._headers(drv_tok),
            )
            self.assertEqual(r_rec2.status_code, 200)
            self.assertEqual(r_rec2.json()["route_progress"]["deviation_status"], "recovered")
            self.assertFalse(r_rec2.json()["route_progress"]["is_deviated"])

            ws_pax.send_json({"type": "ping"})
            rec_types = set()
            while True:
                msg = ws_pax.receive_json()
                rec_types.add(msg["type"])
                if msg["type"] == "pong":
                    break
            self.assertIn("route_recovered", rec_types)

            # Confirm pause suppresses live ETA cleanly
            self.assertEqual(
                self.client.post(
                    f"/api/v1/trips/{trip_id}/tracking/pause",
                    headers=self._headers(drv_tok),
                ).status_code,
                200,
            )
            paused_get = self.client.get(
                f"/api/v1/trips/{trip_id}/tracking",
                headers=self._headers(pax_tok),
            ).json()
            self.assertIsNotNone(paused_get["route_progress"])
            self.assertFalse(paused_get["route_progress"]["eta_is_live"])
            self.assertIsNone(paused_get["route_progress"]["eta_minutes"])

            # Complete trip -> closes WS, purges buffered state & route_progress_store, returns None
            self.assertEqual(
                self.client.post(
                    f"/api/v1/driver-trips/{trip_id}/complete",
                    headers=self._headers(drv_tok),
                ).status_code,
                200,
            )

        self.assertIsNone(route_progress_store.get(trip_id))
        ended_drv_resp = self.client.get(
            f"/api/v1/trips/{trip_id}/tracking",
            headers=self._headers(drv_tok),
        )
        self.assertEqual(ended_drv_resp.status_code, 200)
        ended_drv = ended_drv_resp.json()
        self.assertIsNone(ended_drv["location"])
        self.assertIsNone(ended_drv["route_progress"])
        self.assertEqual(
            self.client.get(
                f"/api/v1/trips/{trip_id}/tracking",
                headers=self._headers(pax_tok),
            ).status_code,
            403,
        )
        self.assertEqual(tracking_ws_manager.active_trip_subscriber_count(trip_id), 0)

        # Confirm recovery notification row created safely once
        db = self._TestSessionLocal()
        try:
            rec_rows = (
                db.query(NotificationModel)
                .filter(
                    NotificationModel.user_id == pax_uid,
                    NotificationModel.event_key == "route_recovery_alert",
                )
                .all()
            )
            self.assertEqual(len(rec_rows), 1)
        finally:
            db.close()
