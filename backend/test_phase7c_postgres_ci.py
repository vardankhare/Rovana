"""
Phase 7C Real PostgreSQL Migration, Integrity & Multi-Connection Concurrency Tests.
Strictly activates ONLY when `ROVANA_CI_POSTGRES_URL` points to an isolated test/CI
PostgreSQL instance (`localhost`, `127.0.0.1`, or `postgres` host). Skips safely when
run on SQLite-only local workstations without touching `backend/app/rovana.db`.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import subprocess
import sys
import threading
import unittest
from urllib.parse import urlparse
import uuid

from fastapi import HTTPException
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def validate_ci_postgres_url(raw_url: str) -> str:
    """Refuse any non-PostgreSQL or non-local/non-CI database URL."""
    url = (raw_url or "").strip()
    if not url:
        raise ValueError("Empty PostgreSQL URL.")
    parsed = urlparse(url)
    if parsed.scheme not in ("postgresql+psycopg", "postgresql", "postgresql+psycopg2"):
        raise ValueError(f"Unsupported database scheme for PG CI tests: {parsed.scheme}")
    host = (parsed.hostname or "").lower()
    if host not in ("localhost", "127.0.0.1", "postgres"):
        raise ValueError(f"Refusing non-isolated PostgreSQL host: {host!r}")
    db_name = (parsed.path or "").lstrip("/").lower()
    if not any(tok in db_name for tok in ("test", "ci", "rovana")):
        raise ValueError(f"Refusing non-test database name: {db_name!r}")
    return url


def _reset_and_migrate_postgres(pg_url: str) -> None:
    """Execute Alembic migrations against the isolated CI PostgreSQL database."""
    env = os.environ.copy()
    env["DATABASE_URL"] = pg_url
    env.setdefault("ENVIRONMENT", "development")
    proc = subprocess.run(
        ["alembic", "-c", "backend/alembic.ini", "upgrade", "head"],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"Alembic PostgreSQL upgrade failed:\n{proc.stdout}\n{proc.stderr}")


class TestPhase7CRealPostgresCI(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        raw_pg = os.getenv("ROVANA_CI_POSTGRES_URL", "").strip()
        if not raw_pg:
            raise unittest.SkipTest(
                "ROVANA_CI_POSTGRES_URL not set; skipping live PostgreSQL daemon tests on local SQLite workstation."
            )
        cls.pg_url = validate_ci_postgres_url(raw_pg)
        _reset_and_migrate_postgres(cls.pg_url)
        cls.engine = create_engine(cls.pg_url, pool_pre_ping=True, pool_size=10, max_overflow=10)
        cls.Session = sessionmaker(autocommit=False, autoflush=False, bind=cls.engine)

        from backend.app.services.location_service import ensure_canonical_locations

        with cls.Session() as db:
            ensure_canonical_locations(db)

    @classmethod
    def tearDownClass(cls) -> None:
        if hasattr(cls, "engine"):
            cls.engine.dispose()

    def _create_user(self, db, email_prefix: str, role: str = "commuter"):
        from backend.app.models import UserModel

        uid = f"usr_{uuid.uuid4().hex[:12]}"
        user = UserModel(
            id=uid,
            email=f"{email_prefix}_{uuid.uuid4().hex[:8]}@ci.rovana.test",
            full_name=f"CI {role.title()}",
            role=role,
            is_verified=True,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return user

    def test_01_alembic_schema_boolean_defaults_constraints_and_timestamps(self) -> None:
        insp = inspect(self.engine)
        tables = set(insp.get_table_names())
        expected = {
            "alembic_version",
            "users",
            "locations",
            "drivers",
            "vehicles",
            "ride_requests",
            "trips",
            "match_offers",
            "trip_bookings",
            "trip_stops",
            "notifications",
            "trip_tracking_sessions",
            "trip_location_points",
            "trip_safety_incidents",
        }
        self.assertTrue(expected.issubset(tables), f"Missing tables: {expected - tables}")

        with self.Session() as db:
            ver = db.execute(text("SELECT version_num FROM alembic_version")).fetchall()
            self.assertEqual(ver, [("7c12a1b2c3d4",)])

            # Verify boolean defaults on users.is_active & notifications.is_read
            u = self._create_user(db, "bool_check", "commuter")
            self.assertIs(u.is_active, True)

            # ck_notifications_read_timestamp MUST reject is_read=true with NULL read_at in PostgreSQL
            with self.assertRaises(IntegrityError):
                db.execute(
                    text(
                        "INSERT INTO notifications (id, user_id, category, event_key, title, message, is_read, read_at, created_at) "
                        "VALUES (:id, :uid, 'trip', 'ci_test', 'T', 'M', true, NULL, NOW())"
                    ),
                    {"id": str(uuid.uuid4()), "uid": u.id},
                )
                db.commit()
            db.rollback()

            # Valid notification with read_at succeeds and respects timezone-aware timestamps
            nid = str(uuid.uuid4())
            db.execute(
                text(
                    "INSERT INTO notifications (id, user_id, category, event_key, title, message, created_at) "
                    "VALUES (:id, :uid, 'trip', 'ci_test', 'T', 'M', NOW())"
                ),
                {"id": nid, "uid": u.id},
            )
            db.commit()
            row = db.execute(
                text("SELECT is_read, created_at FROM notifications WHERE id = :id"),
                {"id": nid},
            ).fetchone()
            self.assertIs(row[0], False)
            self.assertIsNotNone(row[1].tzinfo)

    def test_02_postgresql_booking_concurrency_and_seat_capacity_invariant(self) -> None:
        from backend.app.models import DriverModel, TripModel, VehicleModel
        from backend.app.schemas_normalized import MatchOfferRunRequest, NormalizedRideRequestCreate
        from backend.app.services import booking_service, matching_service, ride_request_service

        dep_at = datetime.now(timezone.utc) + timedelta(hours=3)
        with self.Session() as db:
            drv_user = self._create_user(db, "pg_drv", "driver")
            drv = DriverModel(
                id=str(uuid.uuid4()),
                user_id=drv_user.id,
                license_number=f"PG-DL-{uuid.uuid4().hex[:8]}",
                status="active",
                verification_status="verified",
                verified_at=datetime.now(timezone.utc),
                experience_years=5,
                home_city="Mumbai",
            )
            db.add(drv)
            db.flush()

            veh = VehicleModel(
                id=str(uuid.uuid4()),
                driver_id=drv.id,
                category="Mini",
                make_model="Tata Punch PG",
                plate_number=f"MHPG{uuid.uuid4().hex[:6]}".upper(),
                fuel_type="EV",
                total_seat_capacity=2,
                passenger_seat_capacity=1,
                luggage_capacity=6,
                wheelchair_accessible=False,
                status="active",
                verification_status="verified",
                verified_at=datetime.now(timezone.utc),
            )
            db.add(veh)
            db.flush()

            trip = TripModel(
                id=str(uuid.uuid4()),
                driver_id=drv.id,
                vehicle_id=veh.id,
                origin_location_id="csmt",
                destination_location_id="airport_t2",
                status="upcoming",
                scheduled_departure_at=dep_at,
                seat_capacity=1,
                seats_booked=0,
                total_distance_km=24.0,
                total_duration_min=65,
                total_pooled_fare_inr=450,
            )
            db.add(trip)
            db.commit()
            trip_id = trip.id

            # Create 3 competing passengers matching the SAME 1-seat trip
            competitors = []
            for idx in range(3):
                pu = self._create_user(db, f"pg_comp_{idx}", "commuter")
                rr = ride_request_service.create_user_ride_request(
                    db,
                    pu,
                    NormalizedRideRequestCreate(
                        pickup_location_id="csmt",
                        drop_location_id="airport_t2",
                        departure_at=dep_at,
                        time_window_mins=30,
                        seat_count=1,
                        max_detour_km=6.0,
                        luggage_tier="small",
                    ),
                )
                run_res = matching_service.run_matching_for_request(db, pu, rr.id, max_results=5)
                off = next(o for o in run_res.offers if o.offer_type == "shared_trip")
                competitors.append((pu.id, off.id))

        # Execute simultaneous accept_match_offer calls on separate PostgreSQL connections via Barrier
        barrier = threading.Barrier(len(competitors))

        def attempt_accept(item):
            user_id, offer_id = item
            from backend.app.models import UserModel

            with self.Session() as tdb:
                usr = tdb.query(UserModel).filter(UserModel.id == user_id).first()
                barrier.wait(timeout=10)
                try:
                    bk, _ = booking_service.accept_match_offer(tdb, usr, offer_id)
                    return ("ok", bk.id)
                except HTTPException as exc:
                    return ("rejected", exc.status_code)

        with ThreadPoolExecutor(max_workers=len(competitors)) as pool:
            outcomes = list(pool.map(attempt_accept, competitors))

        wins = [o for o in outcomes if o[0] == "ok"]
        rejections = [o for o in outcomes if o[0] == "rejected"]
        self.assertEqual(len(wins), 1, f"Expected exactly 1 concurrent winner on PostgreSQL, got {outcomes}")
        self.assertEqual(len(rejections), 2)

        with self.Session() as db:
            final_trip = db.execute(
                text("SELECT seats_booked, seat_capacity FROM trips WHERE id = :id"),
                {"id": trip_id},
            ).fetchone()
            self.assertEqual(final_trip[0], 1)
            self.assertEqual(final_trip[1], 1)
            active_bookings = db.execute(
                text(
                    "SELECT COUNT(*) FROM trip_bookings WHERE trip_id = :id AND status IN ('pending','confirmed','boarded')"
                ),
                {"id": trip_id},
            ).scalar()
            self.assertEqual(active_bookings, 1)

    def test_03_postgresql_duplicate_request_offer_locking_and_tracking_lifecycle(self) -> None:
        from backend.app.models import DriverModel, TripModel, UserModel, VehicleModel
        from backend.app.schemas_normalized import NormalizedRideRequestCreate
        from backend.app.schemas_phase5a import TrackingLocationUpdateRequest
        from backend.app.services import (
            booking_service,
            matching_service,
            ride_request_service,
            tracking_service,
        )

        dep_at = datetime.now(timezone.utc) + timedelta(hours=5)
        with self.Session() as db:
            drv_user = self._create_user(db, "pg_drv2", "driver")
            drv = DriverModel(
                id=str(uuid.uuid4()),
                user_id=drv_user.id,
                license_number=f"PG-DL2-{uuid.uuid4().hex[:8]}",
                status="active",
                verification_status="verified",
                verified_at=datetime.now(timezone.utc),
                experience_years=6,
                home_city="Mumbai",
            )
            db.add(drv)
            db.flush()

            veh = VehicleModel(
                id=str(uuid.uuid4()),
                driver_id=drv.id,
                category="Sedan",
                make_model="Honda City PG",
                plate_number=f"MHP2{uuid.uuid4().hex[:6]}".upper(),
                fuel_type="Petrol",
                total_seat_capacity=5,
                passenger_seat_capacity=4,
                luggage_capacity=6,
                wheelchair_accessible=False,
                status="active",
                verification_status="verified",
                verified_at=datetime.now(timezone.utc),
            )
            db.add(veh)
            db.flush()

            trips = []
            for _ in range(2):
                tr = TripModel(
                    id=str(uuid.uuid4()),
                    driver_id=drv.id,
                    vehicle_id=veh.id,
                    origin_location_id="csmt",
                    destination_location_id="airport_t2",
                    status="upcoming",
                    scheduled_departure_at=dep_at,
                    seat_capacity=4,
                    seats_booked=0,
                    total_distance_km=24.0,
                    total_duration_min=65,
                    total_pooled_fare_inr=450,
                )
                db.add(tr)
                trips.append(tr)
            db.commit()

            pu = self._create_user(db, "pg_dup", "commuter")
            rr = ride_request_service.create_user_ride_request(
                db,
                pu,
                NormalizedRideRequestCreate(
                    pickup_location_id="csmt",
                    drop_location_id="airport_t2",
                    departure_at=dep_at,
                    time_window_mins=30,
                    seat_count=1,
                    max_detour_km=6.0,
                    luggage_tier="small",
                ),
            )
            run_res = matching_service.run_matching_for_request(db, pu, rr.id, max_results=5)
            self.assertGreaterEqual(len(run_res.offers), 2)
            offer_ids = [run_res.offers[0].id, run_res.offers[1].id]
            pu_id = pu.id
            rr_id = rr.id
            drv_uid = drv_user.id

        # Same passenger concurrently tries accepting two different offers for one ride_request_id
        barrier = threading.Barrier(2)

        def accept_sibling(off_id: str):
            with self.Session() as tdb:
                usr = tdb.query(UserModel).filter(UserModel.id == pu_id).first()
                barrier.wait(timeout=10)
                try:
                    bk, _ = booking_service.accept_match_offer(tdb, usr, off_id)
                    return ("ok", bk.trip_id)
                except HTTPException as exc:
                    return ("rejected", exc.status_code)

        with ThreadPoolExecutor(max_workers=2) as pool:
            res = list(pool.map(accept_sibling, offer_ids))

        wins = [r for r in res if r[0] == "ok"]
        self.assertEqual(len(wins), 1, f"Duplicate booking occurred for single ride request: {res}")
        won_trip_id = wins[0][1]

        # Exercise tracking session start -> GPS fix -> stop & point purge on PostgreSQL
        with self.Session() as db:
            db.execute(
                text("UPDATE trips SET status = 'in_progress', updated_at = NOW() WHERE id = :id"),
                {"id": won_trip_id},
            )
            db.commit()
            duser = db.query(UserModel).filter(UserModel.id == drv_uid).first()
            tracking_service.start_trip_tracking(db, duser, won_trip_id)
            upd = tracking_service.ingest_trip_location(
                db,
                duser,
                won_trip_id,
                TrackingLocationUpdateRequest(
                    latitude=19.0178,
                    longitude=72.8478,
                    accuracy_m=10.0,
                    speed_mps=10.5,
                    recorded_at=datetime.now(timezone.utc) - timedelta(seconds=10),
                ),
            )
            self.assertIsNotNone(upd.location)
            tracking_service.stop_trip_tracking(db, duser, won_trip_id, reason="CI lifecycle complete")
            pts = db.execute(
                text("SELECT COUNT(*) FROM trip_location_points WHERE trip_id = :id"),
                {"id": won_trip_id},
            ).scalar()
            self.assertEqual(pts, 0)
