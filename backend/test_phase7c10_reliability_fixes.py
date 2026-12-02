"""
Phase 7C-10 Regression Test Suite for Critical Ride & Database Reliability Fixes:
1. Prevent concurrent Branch B ride acceptance / double-booking & driver/vehicle overlaps.
2. Disable Base.metadata.create_all() in production, require Alembic migration readiness,
   and run idempotent migrations cleanly in container entrypoint.
3. Safe authorized abort path for `in_progress` trips without falsely marking `completed`.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, inspect
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
os.environ.setdefault(
    "JWT_SECRET_KEY",
    "test_only_64_char_secret_key_for_isolated_test_suite_0123456789abcdef",
)

import backend.app.database as app_db  # noqa: E402
import backend.app.main as main_mod  # noqa: E402
from backend.app.auth_jwt import create_access_token  # noqa: E402
from backend.app.models import (  # noqa: E402
    DriverModel,
    FleetApprovalLogModel,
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
from backend.app.repositories import booking_repo  # noqa: E402
from backend import docker_entrypoint  # noqa: E402


class TestPhase7C10ReliabilityFixes(unittest.TestCase):
    """Isolated WAL-mode SQLite regression tests for Phase 7C-10 deployment blockers."""

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix="rovana_phase7c10_test_")
        cls._db_path = os.path.join(cls._tmpdir, "phase7c10.db")
        cls._db_url = "sqlite:///" + cls._db_path.replace("\\", "/")

        backend_dir = os.path.abspath(os.path.dirname(__file__))
        env = dict(os.environ, DATABASE_URL=cls._db_url)
        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=backend_dir,
            env=env,
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

        cls._orig_engine = app_db.engine
        cls._orig_session_local = app_db.SessionLocal
        cls._orig_main_engine = main_mod.engine
        cls._orig_main_session_local = main_mod.SessionLocal

        cls._test_engine = create_engine(
            cls._db_url, connect_args={"check_same_thread": False, "timeout": 15.0}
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
        main_mod.engine = cls._test_engine
        main_mod.SessionLocal = cls._TestSessionLocal

        def _override_get_db():
            db = cls._TestSessionLocal()
            try:
                yield db
            finally:
                db.close()

        main_mod.app.dependency_overrides[app_db.get_db] = _override_get_db
        cls._client_cm = TestClient(main_mod.app)
        cls.client = cls._client_cm.__enter__()

    @classmethod
    def tearDownClass(cls):
        try:
            cls._client_cm.__exit__(None, None, None)
            main_mod.app.dependency_overrides.pop(app_db.get_db, None)
            cls._test_engine.dispose()
            app_db.engine = cls._orig_engine
            app_db.SessionLocal = cls._orig_session_local
            main_mod.engine = cls._orig_main_engine
            main_mod.SessionLocal = cls._orig_main_session_local
        finally:
            shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def _create_user(self, label: str, *, role: str = "commuter") -> tuple[str, dict]:
        uid = f"usr_{uuid.uuid4().hex[:10]}"
        email = f"{uid}@phase7c10.local"
        with self._TestSessionLocal() as db:
            db.add(
                UserModel(
                    id=uid,
                    email=email,
                    full_name=label,
                    role=role,
                    is_verified=True,
                    is_active=True,
                    created_at=datetime.now(timezone.utc),
                )
            )
            db.commit()
        token = create_access_token({"sub": uid, "email": email, "role": role, "name": label})
        return uid, {"Authorization": f"Bearer {token}"}

    def _seed_driver_and_vehicle(
        self,
        *,
        plate: Optional[str] = None,
        seats: int = 4,
    ) -> tuple[str, str, str, dict]:
        drv_uid, drv_hdrs = self._create_user(f"Driver {uuid.uuid4().hex[:4]}", role="driver")
        drv_id = f"drv_{uuid.uuid4().hex[:8]}"
        veh_id = f"veh_{uuid.uuid4().hex[:8]}"
        now = datetime.now(timezone.utc)
        with self._TestSessionLocal() as db:
            db.add(
                DriverModel(
                    id=drv_id,
                    user_id=drv_uid,
                    license_number=f"MH02-LIC-{uuid.uuid4().hex[:8].upper()}",
                    status="active",
                    verification_status="verified",
                    verified_at=now,
                    rating=4.9,
                    total_trips=0,
                    created_at=now,
                    updated_at=now,
                )
            )
            db.add(
                VehicleModel(
                    id=veh_id,
                    driver_id=drv_id,
                    category="SUV" if seats >= 5 else "Sedan",
                    make_model="Maruti Ertiga" if seats >= 5 else "Maruti Dzire",
                    plate_number=plate or f"MH-02-{uuid.uuid4().hex[:4].upper()}",
                    color="White",
                    fuel_type="CNG",
                    total_seat_capacity=seats + 1,
                    passenger_seat_capacity=seats,
                    luggage_capacity=4,
                    wheelchair_accessible=True,
                    status="active",
                    verification_status="verified",
                    verified_at=now,
                    created_at=now,
                    updated_at=now,
                )
            )
            db.commit()
        return drv_uid, drv_id, veh_id, drv_hdrs

    def _clean_operational_rows(self):
        with self._TestSessionLocal() as db:
            db.query(TripLocationPointModel).delete()
            db.query(TripTrackingSessionModel).delete()
            db.query(TripStopModel).delete()
            db.query(TripBookingModel).delete()
            db.query(MatchOfferModel).delete()
            db.query(TripModel).delete()
            db.query(RideRequestModel).delete()
            db.query(FleetApprovalLogModel).delete()
            db.query(VehicleModel).delete()
            db.query(DriverModel).delete()
            db.commit()

    # ------------------------------------------------------------------
    # Issue 1: Concurrent Branch B acceptance & driver/vehicle overlap
    # ------------------------------------------------------------------
    def test_01_branch_b_concurrent_candidate_and_overlap_guards(self):
        self._clean_operational_rows()
        _, drv1_id, veh1_id, _ = self._seed_driver_and_vehicle(seats=4)

        _, hdr_a = self._create_user("Rider Alpha")
        _, hdr_b = self._create_user("Rider Beta")
        _, hdr_c = self._create_user("Rider Gamma")
        dep = (datetime.now(timezone.utc) + timedelta(hours=3)).replace(microsecond=0)

        r_a = self.client.post(
            "/api/v1/ride-requests",
            json={"pickup_location_id": "dadar", "drop_location_id": "airport_t2", "departure_at": dep.isoformat()},
            headers=hdr_a,
        ).json()["id"]
        r_b = self.client.post(
            "/api/v1/ride-requests",
            json={"pickup_location_id": "bandra_stn", "drop_location_id": "airport_t2", "departure_at": (dep + timedelta(minutes=3)).isoformat()},
            headers=hdr_b,
        ).json()["id"]
        r_c = self.client.post(
            "/api/v1/ride-requests",
            json={"pickup_location_id": "dadar", "drop_location_id": "airport_t2", "departure_at": (dep + timedelta(minutes=2)).isoformat()},
            headers=hdr_c,
        ).json()["id"]

        run_a = self.client.post("/api/v1/match-offers/run", json={"request_id": r_a}, headers=hdr_a).json()
        run_c = self.client.post("/api/v1/match-offers/run", json={"request_id": r_c}, headers=hdr_c).json()

        with self._TestSessionLocal() as db:
            off_ab = (
                db.query(MatchOfferModel)
                .filter_by(requester_request_id=r_a, candidate_request_id=r_b, status="pending")
                .first()
            )
            off_cb = (
                db.query(MatchOfferModel)
                .filter_by(requester_request_id=r_c, candidate_request_id=r_b, status="pending")
                .first()
            )
            self.assertIsNotNone(off_ab, run_a)
            self.assertIsNotNone(off_cb, run_c)
            off_ab_id = off_ab.id
            off_cb_id = off_cb.id

        # 1a. Concurrent acceptance targeting the same peer candidate r_b -> strictly 1 wins (201), 1 conflicts (409)
        barrier = threading.Barrier(2)

        def _accept(item):
            oid, hdrs = item
            local = TestClient(main_mod.app)
            barrier.wait()
            return local.post(f"/api/v1/match-offers/{oid}/accept", headers=hdrs).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            codes = sorted(pool.map(_accept, [(off_ab_id, hdr_a), (off_cb_id, hdr_c)]))
        self.assertEqual(codes, [201, 409], f"Expected [201, 409], got {codes}")

        with self._TestSessionLocal() as db:
            accepted_for_b = (
                db.query(MatchOfferModel)
                .filter(
                    MatchOfferModel.candidate_request_id == r_b,
                    MatchOfferModel.target_trip_id.is_(None),
                    MatchOfferModel.status == "accepted",
                )
                .count()
            )
            self.assertEqual(accepted_for_b, 1)
            self.assertEqual(db.query(TripModel).count(), 1)
            created_trip = db.query(TripModel).one()
            self.assertIsNotNone(created_trip.estimated_arrival_at)

        # 1b. Schedule overlap guard in Branch B: stale peer offer targeting already-busy vehicle/driver fails with 409
        _, hdr_d = self._create_user("Rider Delta")
        _, hdr_e = self._create_user("Rider Epsilon")
        r_d = self.client.post(
            "/api/v1/ride-requests",
            json={"pickup_location_id": "csmt", "drop_location_id": "bkc", "departure_at": (dep + timedelta(minutes=5)).isoformat()},
            headers=hdr_d,
        ).json()["id"]
        r_e = self.client.post(
            "/api/v1/ride-requests",
            json={"pickup_location_id": "churchgate", "drop_location_id": "bkc", "departure_at": (dep + timedelta(minutes=6)).isoformat()},
            headers=hdr_e,
        ).json()["id"]

        # With only drv1/veh1 in DB and already assigned to created_trip at dep, matching skips busy veh1!
        run_d_busy = self.client.post("/api/v1/match-offers/run", json={"request_id": r_d}, headers=hdr_d).json()
        self.assertEqual(
            [o for o in run_d_busy["offers"] if o["offer_type"] == "peer_request"],
            [],
        )

        # Even if a stale pending Branch B offer existed pointing at veh1 for an overlapping departure, Branch B accept rejects 409!
        now = datetime.now(timezone.utc)
        stale_off_id = f"off_overlap_{uuid.uuid4().hex[:8]}"
        d_uid = created_trip.bookings[0].user_id if False else None
        with self._TestSessionLocal() as db:
            req_d = db.query(RideRequestModel).filter_by(id=r_d).one()
            db.add(
                MatchOfferModel(
                    id=stale_off_id,
                    requester_user_id=req_d.user_id,
                    requester_request_id=r_d,
                    candidate_request_id=r_e,
                    target_trip_id=None,
                    proposed_vehicle_id=veh1_id,
                    status="pending",
                    match_score=88,
                    overlap_pct=85.0,
                    detour_km=1.0,
                    estimated_pooled_distance_km=12.0,
                    estimated_pooled_duration_min=35,
                    estimated_solo_fare_inr=300,
                    estimated_pooled_fare_inr=200,
                    estimated_total_fare_inr=380,
                    expires_at=now + timedelta(minutes=20),
                    created_at=now,
                    updated_at=now,
                )
            )
            db.commit()

        overlap_acc = self.client.post(f"/api/v1/match-offers/{stale_off_id}/accept", headers=hdr_d)
        self.assertEqual(overlap_acc.status_code, 409, overlap_acc.text)

        # Adding a second idle verified driver + vehicle allows matching & Branch B dispatch cleanly
        _, drv2_id, veh2_id, _ = self._seed_driver_and_vehicle(seats=4)
        run_d_free = self.client.post("/api/v1/match-offers/run", json={"request_id": r_d}, headers=hdr_d).json()
        peer_d = [o for o in run_d_free["offers"] if o["offer_type"] == "peer_request"]
        self.assertGreaterEqual(len(peer_d), 1)
        acc_d2 = self.client.post(f"/api/v1/match-offers/{peer_d[0]['id']}/accept", headers=hdr_d)
        self.assertEqual(acc_d2.status_code, 201, acc_d2.text)
        with self._TestSessionLocal() as db:
            tr2 = db.query(TripModel).filter_by(id=acc_d2.json()["trip_id"]).one()
            self.assertEqual(tr2.vehicle_id, veh2_id)
            self.assertEqual(tr2.driver_id, drv2_id)

        # 1c. PostgreSQL dialect mock verifies targeted row locks for RideRequest, Driver, Vehicle
        locked_models = []

        class _MockQuery:
            def __init__(self, model):
                self.model = model

            def options(self, *_a):
                return self

            def filter(self, *_a):
                return self

            def with_for_update(self, of=None):
                locked_models.append(of or self.model)
                return self

            def first(self):
                return self.model()

        class _PgSession:
            class _Bind:
                class _Dialect:
                    name = "postgresql"
                dialect = _Dialect()
            bind = _Bind()

            def query(self, model):
                return _MockQuery(model)

        pg_s = _PgSession()
        booking_repo.lock_ride_requests_for_write(pg_s, ["r2", "r1"])
        booking_repo.lock_driver_for_write(pg_s, drv1_id)
        booking_repo.lock_vehicle_for_write(pg_s, veh1_id)
        self.assertEqual(locked_models, [RideRequestModel, RideRequestModel, DriverModel, VehicleModel])

    # ------------------------------------------------------------------
    # Issue 2: Production startup does not run create_all() & verifies Alembic
    # ------------------------------------------------------------------
    def test_02_production_startup_alembic_guard_and_entrypoint(self):
        with tempfile.TemporaryDirectory(prefix="rovana_p7c10_mig_") as tmpdir:
            fresh_db = Path(tmpdir) / "fresh_prod.db"
            fresh_url = "sqlite:///" + str(fresh_db).replace("\\", "/")
            fresh_engine = create_engine(fresh_url, connect_args={"check_same_thread": False})
            try:
                prod_env = {
                    "ENVIRONMENT": "production",
                    "CORS_ORIGINS": "https://app.rovana.example",
                    "JWT_SECRET_KEY": "c" * 64,
                    "ALLOW_DEV_CONSOLE_OTP": "false",
                    "ALLOW_RUNTIME_SMTP_CONFIG": "false",
                    "SMTP_HOST": "smtp.rovana.example",
                    "SMTP_PORT": "587",
                    "SMTP_USER": "noreply@rovana.example",
                    "SMTP_PASSWORD": "test_only_smtp_password_not_real",
                    "SMTP_FROM": "noreply@rovana.example",
                }
                orig_e, orig_sl = main_mod.engine, main_mod.SessionLocal
                FreshSession = sessionmaker(autocommit=False, autoflush=False, bind=fresh_engine)
                main_mod.engine = fresh_engine
                main_mod.SessionLocal = FreshSession
                try:
                    with patch.dict(os.environ, prod_env):
                        with self.assertRaises(RuntimeError) as ctx:
                            with TestClient(main_mod.app):
                                pass
                        self.assertIn("alembic", str(ctx.exception).lower())

                    # Confirm Base.metadata.create_all() was NOT invoked on fresh prod DB
                    self.assertEqual(inspect(fresh_engine).get_table_names(), [])

                    # Subsequent Alembic migration runs cleanly on that untouched empty DB
                    backend_dir = Path(__file__).resolve().parent
                    subprocess.run(
                        [sys.executable, "-m", "alembic", "upgrade", "head"],
                        cwd=str(backend_dir),
                        env=dict(os.environ, DATABASE_URL=fresh_url),
                        check=True,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                    )
                    self.assertIn("alembic_version", inspect(fresh_engine).get_table_names())

                    # Now production startup passes cleanly
                    with patch.dict(os.environ, prod_env):
                        with TestClient(main_mod.app) as prod_client:
                            r_ready = prod_client.get("/api/v1/ready")
                            self.assertEqual(r_ready.status_code, 200)
                finally:
                    main_mod.engine = orig_e
                    main_mod.SessionLocal = orig_sl
            finally:
                fresh_engine.dispose()

        # Verify docker_entrypoint runs alembic before uvicorn, and skips recursion on direct alembic command
        with (
            patch.object(sys, "argv", ["docker_entrypoint.py", "uvicorn", "backend.app.main:app"]),
            patch("backend.docker_entrypoint.subprocess.run") as mock_sub,
            patch("backend.docker_entrypoint.os.execvp") as mock_exec,
        ):
            docker_entrypoint.main()
            mock_sub.assert_called_once_with(
                ["alembic", "-c", "/app/backend/alembic.ini", "upgrade", "head"], check=True
            )
            mock_exec.assert_called_once_with("uvicorn", ["uvicorn", "backend.app.main:app"])

        with (
            patch.object(sys, "argv", ["docker_entrypoint.py", "alembic", "upgrade", "head"]),
            patch("backend.docker_entrypoint.subprocess.run") as mock_sub,
            patch("backend.docker_entrypoint.os.execvp") as mock_exec,
        ):
            docker_entrypoint.main()
            mock_sub.assert_not_called()
            mock_exec.assert_called_once_with("alembic", ["alembic", "upgrade", "head"])

    # ------------------------------------------------------------------
    # Issue 3: Safe in_progress trip abort path
    # ------------------------------------------------------------------
    def test_03_in_progress_trip_abort_authorization_and_state_consistency(self):
        self._clean_operational_rows()
        drv_uid, drv_id, veh_id, drv_hdr = self._seed_driver_and_vehicle(seats=4)
        _, other_drv_id, _, other_drv_hdr = self._seed_driver_and_vehicle(seats=4)
        _, adm_hdr = self._create_user("Ops Admin", role="admin")
        pax_uid, pax_hdr = self._create_user("Boarded Rider")
        outsider_uid, outsider_hdr = self._create_user("Outsider Rider")

        dep = (datetime.now(timezone.utc) + timedelta(hours=4)).replace(microsecond=0)
        pub = self.client.post(
            "/api/v1/driver-trips",
            json={
                "vehicle_id": veh_id,
                "origin_location_id": "dadar",
                "destination_location_id": "airport_t2",
                "scheduled_departure_at": dep.isoformat(),
                "seat_capacity": 3,
            },
            headers=drv_hdr,
        )
        self.assertEqual(pub.status_code, 201, pub.text)
        trip_id = pub.json()["id"]

        # Upcoming trip cannot be aborted (409)
        self.assertEqual(
            self.client.post(
                f"/api/v1/driver-trips/{trip_id}/abort",
                json={"reason": "Too early to abort"},
                headers=drv_hdr,
            ).status_code,
            409,
        )

        # Passenger books a seat onto trip_id
        req_id = self.client.post(
            "/api/v1/ride-requests",
            json={"pickup_location_id": "dadar", "drop_location_id": "airport_t2", "departure_at": dep.isoformat()},
            headers=pax_hdr,
        ).json()["id"]
        run_p = self.client.post("/api/v1/match-offers/run", json={"request_id": req_id}, headers=pax_hdr).json()
        sh_off = next(o for o in run_p["offers"] if o["offer_type"] == "shared_trip")
        acc = self.client.post(f"/api/v1/match-offers/{sh_off['id']}/accept", headers=pax_hdr)
        self.assertEqual(acc.status_code, 201, acc.text)
        bk_id = acc.json()["id"]

        # Driver starts trip -> in_progress, booking becomes boarded, live tracking starts
        st = self.client.post(f"/api/v1/driver-trips/{trip_id}/start", headers=drv_hdr)
        self.assertEqual(st.status_code, 200, st.text)
        self.assertEqual(st.json()["status"], "in_progress")

        # Mark first stop completed to verify history preservation on abort + ingest GPS point
        with self._TestSessionLocal() as db:
            first_stop = (
                db.query(TripStopModel)
                .filter_by(trip_id=trip_id)
                .order_by(TripStopModel.sequence_order.asc())
                .first()
            )
            first_stop.status = "completed"
            first_stop.actual_arrival_at = datetime.now(timezone.utc)
            first_stop_id = first_stop.id
            db.commit()

        trk_start = self.client.post(
            f"/api/v1/trips/{trip_id}/tracking/start",
            headers=drv_hdr,
        )
        self.assertEqual(trk_start.status_code, 200, trk_start.text)

        loc_up = self.client.post(
            f"/api/v1/trips/{trip_id}/tracking/location",
            json={
                "latitude": 19.0178,
                "longitude": 72.8478,
                "accuracy_m": 12.0,
                "recorded_at": datetime.now(timezone.utc).isoformat(),
            },
            headers=drv_hdr,
        )
        self.assertEqual(loc_up.status_code, 200, loc_up.text)

        # Authorization checks: boarded passenger, outsider, and unrelated driver blocked (403)
        for bad_hdr in (pax_hdr, outsider_hdr, other_drv_hdr):
            self.assertEqual(
                self.client.post(
                    f"/api/v1/shared-trips/{trip_id}/abort",
                    json={"reason": "Unauthorized abort"},
                    headers=bad_hdr,
                ).status_code,
                403,
            )
        self.assertEqual(
            self.client.post(
                f"/api/v1/admin/trips/{trip_id}/abort",
                json={"reason": "Non admin blocked"},
                headers=drv_hdr,
            ).status_code,
            403,
        )

        # Empty/too-short reason rejected (422)
        self.assertEqual(
            self.client.post(
                f"/api/v1/driver-trips/{trip_id}/abort",
                json={"reason": "x"},
                headers=drv_hdr,
            ).status_code,
            422,
        )

        # Normal pre-departure cancel still returns 409 on in_progress trip
        self.assertEqual(
            self.client.post(
                f"/api/v1/driver-trips/{trip_id}/cancel",
                json={"reason": "Normal cancel"},
                headers=drv_hdr,
            ).status_code,
            409,
        )

        # Driver aborts in_progress trip due to vehicle breakdown with maintenance flag
        ab_res = self.client.post(
            f"/api/v1/driver-trips/{trip_id}/abort",
            json={"reason": "Engine breakdown on Western Express Highway", "mark_vehicle_maintenance": True},
            headers=drv_hdr,
        )
        self.assertEqual(ab_res.status_code, 200, ab_res.text)
        ab_data = ab_res.json()
        self.assertEqual(ab_data["status"], "cancelled")
        self.assertIsNotNone(ab_data["started_at"])
        self.assertIsNone(ab_data["completed_at"])
        self.assertIsNotNone(ab_data["cancelled_at"])
        self.assertIn("Engine breakdown on Western Express Highway", ab_data["cancellation_reason"])
        self.assertEqual(ab_data["seats_booked"], 0)

        with self._TestSessionLocal() as db:
            # Driver stats must NOT falsely count aborted trip as completed
            drv_row = db.query(DriverModel).filter_by(id=drv_id).one()
            self.assertEqual(drv_row.total_trips, 0)

            # Vehicle placed into maintenance with audit log & blocked from immediate re-publish
            veh_row = db.query(VehicleModel).filter_by(id=veh_id).one()
            self.assertEqual(veh_row.status, "maintenance")
            log_row = (
                db.query(FleetApprovalLogModel)
                .filter_by(entity_type="vehicle", entity_id=veh_id, action="status_changed")
                .first()
            )
            self.assertIsNotNone(log_row)

            # Booking transitioned cleanly from boarded -> cancelled with reason; request/offer cancelled
            bk_row = db.query(TripBookingModel).filter_by(id=bk_id).one()
            self.assertEqual(bk_row.status, "cancelled")
            self.assertIsNotNone(bk_row.cancelled_at)
            self.assertIsNone(bk_row.completed_at)
            self.assertIn("Engine breakdown", bk_row.cancellation_reason)
            self.assertEqual(db.query(RideRequestModel).filter_by(id=req_id).one().status, "cancelled")
            self.assertEqual(db.query(MatchOfferModel).filter_by(id=sh_off["id"]).one().status, "cancelled")

            # Stop history preserved: Stop 1 stays 'completed', remaining unfinished stops become 'cancelled'
            s1 = db.query(TripStopModel).filter_by(id=first_stop_id).one()
            self.assertEqual(s1.status, "completed")
            unfinished_stops = (
                db.query(TripStopModel)
                .filter(TripStopModel.trip_id == trip_id, TripStopModel.id != first_stop_id)
                .all()
            )
            self.assertTrue(all(st.status == "cancelled" for st in unfinished_stops))

            # Tracking stopped & coordinate snapshot/points purged
            trk = db.query(TripTrackingSessionModel).filter_by(trip_id=trip_id).one()
            self.assertEqual(trk.status, "stopped")
            self.assertIsNone(trk.last_latitude)
            self.assertEqual(db.query(TripLocationPointModel).filter_by(trip_id=trip_id).count(), 0)

            # Abort notifications dispatched cleanly
            notifs = db.query(NotificationModel).filter_by(event_key="trip_aborted").all()
            self.assertEqual({n.user_id for n in notifs}, {drv_uid, pax_uid})

        # Double-abort & post-abort completion rejected (409)
        self.assertEqual(
            self.client.post(
                f"/api/v1/driver-trips/{trip_id}/abort",
                json={"reason": "Retry abort"},
                headers=drv_hdr,
            ).status_code,
            409,
        )
        self.assertEqual(
            self.client.post(f"/api/v1/shared-trips/{trip_id}/complete", headers=adm_hdr).status_code,
            409,
        )
        # Vehicle in maintenance cannot publish a new trip (409)
        self.assertEqual(
            self.client.post(
                "/api/v1/driver-trips",
                json={
                    "vehicle_id": veh_id,
                    "origin_location_id": "dadar",
                    "destination_location_id": "airport_t2",
                    "scheduled_departure_at": (dep + timedelta(hours=3)).isoformat(),
                    "seat_capacity": 3,
                },
                headers=drv_hdr,
            ).status_code,
            409,
        )

        # Admin abort without maintenance flag keeps second vehicle active and frees driver schedule
        _, drv2_uid, veh2_id, drv2_hdr = self._seed_driver_and_vehicle(seats=4)
        pub2 = self.client.post(
            "/api/v1/driver-trips",
            json={
                "vehicle_id": veh2_id,
                "origin_location_id": "csmt",
                "destination_location_id": "bkc",
                "scheduled_departure_at": dep.isoformat(),
                "seat_capacity": 3,
            },
            headers=drv2_hdr,
        ).json()
        self.assertEqual(
            self.client.post(f"/api/v1/driver-trips/{pub2['id']}/start", headers=drv2_hdr).status_code,
            200,
        )
        adm_ab = self.client.post(
            f"/api/v1/admin/trips/{pub2['id']}/abort",
            json={"reason": "Road closure operations emergency", "mark_vehicle_maintenance": False},
            headers=adm_hdr,
        )
        self.assertEqual(adm_ab.status_code, 200, adm_ab.text)
        self.assertEqual(adm_ab.json()["status"], "cancelled")
        with self._TestSessionLocal() as db:
            self.assertEqual(db.query(VehicleModel).filter_by(id=veh2_id).one().status, "active")


if __name__ == "__main__":
    unittest.main()
