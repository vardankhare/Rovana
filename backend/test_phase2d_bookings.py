"""
Isolated Temporary-Database Tests for Day 6 Phase 2D:
- Match Offer Acceptance -> Shared Trip & Booking Materialization
- SQLite BEGIN IMMEDIATE Concurrency & Atomic Seat Reservation
- Idempotent Retry, Rollback Safety, Self-Booking Defense
- Booking Cancellation, Atomic Seat Release, Double-Cancellation Guard
- Valid & Illegal Trip/Booking Lifecycle Transitions & Privacy Redaction
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.app.auth_jwt import create_access_token
from backend.app.database import get_db
from backend.app.main import app
from backend.app.models import (
    DriverModel,
    MatchOfferModel,
    RideRequestModel,
    TripBookingModel,
    TripModel,
    TripStopModel,
    UserModel,
    VehicleModel,
)
from backend.app.services.location_service import ensure_canonical_locations


class TestPhase2DBookingsAndLifecycle(unittest.TestCase):
    """Comprehensive Phase 2D tests using isolated file-backed WAL SQLite databases."""

    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.tmp_db_path = os.path.join(self._tmpdir.name, "phase2d_test.db")
        backend_dir = os.path.abspath(os.path.dirname(__file__))

        env = dict(os.environ, DATABASE_URL="sqlite:///" + self.tmp_db_path.replace("\\", "/"))
        subprocess.run(["alembic", "upgrade", "head"], cwd=backend_dir, env=env, check=True)

        self.engine = create_engine(
            "sqlite:///" + self.tmp_db_path.replace("\\", "/"),
            connect_args={"check_same_thread": False, "timeout": 10.0},
        )

        @event.listens_for(self.engine, "connect")
        def _set_sqlite_pragmas(dbapi_conn, _):
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA busy_timeout=5000")
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA synchronous=NORMAL")
            cur.close()

        self.TestingSessionLocal = sessionmaker(
            autocommit=False, autoflush=False, bind=self.engine
        )

        db = self.TestingSessionLocal()
        try:
            ensure_canonical_locations(db)
        finally:
            db.close()

        def _override_get_db():
            db_sess = self.TestingSessionLocal()
            try:
                yield db_sess
            finally:
                db_sess.close()

        self._prev_overrides = dict(app.dependency_overrides)
        app.dependency_overrides[get_db] = _override_get_db
        self.client = TestClient(app)

    def tearDown(self):
        app.dependency_overrides.clear()
        app.dependency_overrides.update(self._prev_overrides)
        self.engine.dispose()
        self._tmpdir.cleanup()

    def _create_user(self, full_name: str, role: str = "commuter"):
        uid = f"usr_{uuid.uuid4().hex[:8]}"
        email = f"{uid}@rovana-test.local"
        db = self.TestingSessionLocal()
        try:
            db.add(
                UserModel(
                    id=uid,
                    email=email,
                    full_name=full_name,
                    phone="+919820012345",
                    role=role,
                    is_verified=True,
                )
            )
            db.commit()
        finally:
            db.close()
        token = create_access_token({"sub": uid, "email": email, "role": role, "name": full_name})
        return uid, email, {"Authorization": f"Bearer {token}"}

    def _seed_verified_driver_and_vehicle(
        self,
        driver_name: str = "Rajesh V. Sharma",
        category: str = "SUV",
        total_seats: int = 7,
        passenger_seats: int = 6,
        luggage_cap: int = 5,
        wheelchair: bool = True,
        plate: str = "MH-02-SECRET-777",
    ):
        uid_d, email_d, headers_d = self._create_user(driver_name, role="driver")
        now = datetime.now(timezone.utc)
        db = self.TestingSessionLocal()
        try:
            drv = DriverModel(
                id=f"drv_{uuid.uuid4().hex[:8]}",
                user_id=uid_d,
                license_number=f"DL-{uuid.uuid4().hex[:8]}",
                status="active",
                verification_status="verified",
                verified_at=now,
                rating=4.9,
                total_trips=12,
            )
            db.add(drv)
            db.flush()
            veh = VehicleModel(
                id=f"veh_{uuid.uuid4().hex[:8]}",
                driver_id=drv.id,
                category=category,
                make_model="Maruti Ertiga ZXi",
                plate_number=plate,
                color="White",
                fuel_type="CNG Hybrid",
                total_seat_capacity=total_seats,
                passenger_seat_capacity=passenger_seats,
                luggage_capacity=luggage_cap,
                wheelchair_accessible=wheelchair,
                status="active",
                verification_status="verified",
                verified_at=now,
            )
            db.add(veh)
            db.commit()
            return drv.id, veh.id, uid_d, email_d, headers_d
        finally:
            db.close()

    def test_offer_acceptance_multi_passenger_joining_idempotency_and_privacy(self):
        # Unauthenticated calls rejected
        self.assertEqual(self.client.post("/api/v1/match-offers/off_x/accept").status_code, 401)
        self.assertEqual(self.client.get("/api/v1/bookings").status_code, 401)
        self.assertEqual(self.client.get("/api/v1/bookings/bk_x").status_code, 401)
        self.assertEqual(self.client.post("/api/v1/bookings/bk_x/cancel").status_code, 401)
        self.assertEqual(self.client.get("/api/v1/shared-trips/tr_x").status_code, 401)

        drv_id, veh_id, uid_d, email_d, headers_d = self._seed_verified_driver_and_vehicle(
            plate="MH-02-PRIV-9090"
        )
        uid_a, email_a, headers_a = self._create_user("Aarav Mehta")
        uid_b, email_b, headers_b = self._create_user("Sneha Kulkarni")
        uid_c, _, headers_c = self._create_user("Outsider Charlie")

        dep = datetime.now(timezone.utc) + timedelta(hours=2)

        r_a = self.client.post(
            "/api/v1/ride-requests",
            json={
                "pickup_location_id": "dadar",
                "drop_location_id": "airport_t2",
                "departure_at": dep.isoformat(),
                "time_window_mins": 30,
                "seat_count": 1,
                "max_detour_km": 5.0,
            },
            headers=headers_a,
        ).json()["id"]

        r_b = self.client.post(
            "/api/v1/ride-requests",
            json={
                "pickup_location_id": "bandra_stn",
                "drop_location_id": "airport_t2",
                "departure_at": (dep + timedelta(minutes=6)).isoformat(),
                "time_window_mins": 30,
                "seat_count": 2,
                "max_detour_km": 5.0,
            },
            headers=headers_b,
        ).json()["id"]

        # 1. User A runs matching -> gets peer offer paired with User B on real verified vehicle
        run_a = self.client.post(
            "/api/v1/match-offers/run", json={"request_id": r_a}, headers=headers_a
        ).json()
        self.assertEqual(run_a["offers_count"], 1)
        off_a_id = run_a["offers"][0]["id"]

        # 2. User A accepts -> creates Trip + Booking_A + Stops (201 Created)
        acc_a = self.client.post(f"/api/v1/match-offers/{off_a_id}/accept", headers=headers_a)
        self.assertEqual(acc_a.status_code, 201, acc_a.text)
        bk_a = acc_a.json()
        trip_id = bk_a["trip_id"]
        self.assertEqual(bk_a["status"], "confirmed")
        self.assertEqual(bk_a["seats_allocated"], 1)
        self.assertEqual(bk_a["trip"]["seats_booked"], 1)
        self.assertEqual(bk_a["trip"]["available_seats"], 5)
        self.assertEqual(len(bk_a["stops"]), 2)
        self.assertEqual(bk_a["trip"]["driver"]["display_name"], "Rajesh S.")

        # 3. Idempotent retry returns 200 OK with exact same booking ID & seat count unchanged
        retry_a = self.client.post(f"/api/v1/match-offers/{off_a_id}/accept", headers=headers_a)
        self.assertEqual(retry_a.status_code, 200)
        self.assertEqual(retry_a.json()["id"], bk_a["id"])
        self.assertEqual(retry_a.json()["trip"]["seats_booked"], 1)

        # 4. User B runs matching -> now discovers the open shared TripModel created by User A!
        run_b = self.client.post(
            "/api/v1/match-offers/run", json={"request_id": r_b}, headers=headers_b
        ).json()
        trip_offers = [o for o in run_b["offers"] if o["offer_type"] == "shared_trip"]
        self.assertEqual(len(trip_offers), 1)

        acc_b = self.client.post(
            f"/api/v1/match-offers/{trip_offers[0]['id']}/accept", headers=headers_b
        )
        self.assertEqual(acc_b.status_code, 201, acc_b.text)
        bk_b = acc_b.json()
        self.assertEqual(bk_b["trip_id"], trip_id)
        self.assertEqual(bk_b["seats_allocated"], 2)
        self.assertEqual(bk_b["trip"]["seats_booked"], 3)
        self.assertEqual(bk_b["trip"]["available_seats"], 3)
        self.assertEqual(len(bk_b["stops"]), 4)
        self.assertEqual([s["sequence_order"] for s in bk_b["stops"]], [1, 2, 3, 4])

        # Verify mathematical fare reconciliation on multi-passenger shared trip!
        db = self.TestingSessionLocal()
        try:
            trip_row = db.query(TripModel).filter_by(id=trip_id).one()
            bks = db.query(TripBookingModel).filter_by(trip_id=trip_id, status="confirmed").all()
            self.assertEqual(len(bks), 2)
            self.assertEqual(sum(b.pooled_fare_inr for b in bks), trip_row.total_pooled_fare_inr)
        finally:
            db.close()

        # 5. Privacy & authorization checks on bookings & shared-trips
        trip_view_a = self.client.get(f"/api/v1/shared-trips/{trip_id}", headers=headers_a)
        self.assertEqual(trip_view_a.status_code, 200)
        trip_text = trip_view_a.text
        for forbidden_secret in (
            uid_a, uid_b, uid_d, email_a, email_b, email_d,
            "9820012345", "MH-02-PRIV-9090", "Sneha Kulkarni", "Sharma",
        ):
            self.assertNotIn(forbidden_secret, trip_text)

        self.assertEqual(self.client.get(f"/api/v1/bookings/{bk_a['id']}", headers=headers_b).status_code, 403)
        self.assertEqual(self.client.get(f"/api/v1/shared-trips/{trip_id}", headers=headers_c).status_code, 403)
        self.assertEqual(len(self.client.get("/api/v1/bookings", headers=headers_a).json()), 1)

    def test_auth_self_booking_stale_expired_and_invalid_offers_rejected(self):
        _, veh_id, _, _, headers_d = self._seed_verified_driver_and_vehicle()
        uid_a, _, headers_a = self._create_user("Alice")
        uid_b, _, headers_b = self._create_user("Bob")
        dep = datetime.now(timezone.utc) + timedelta(hours=3)

        r_a = self.client.post(
            "/api/v1/ride-requests",
            json={"pickup_location_id": "csmt", "drop_location_id": "bkc", "departure_at": dep.isoformat()},
            headers=headers_a,
        ).json()["id"]
        r_b = self.client.post(
            "/api/v1/ride-requests",
            json={"pickup_location_id": "churchgate", "drop_location_id": "bkc", "departure_at": dep.isoformat()},
            headers=headers_b,
        ).json()["id"]

        off_a = self.client.post(
            "/api/v1/match-offers/run", json={"request_id": r_a}, headers=headers_a
        ).json()["offers"][0]["id"]

        # 1. Cross-user offer accept -> 403 Forbidden
        self.assertEqual(
            self.client.post(f"/api/v1/match-offers/{off_a}/accept", headers=headers_b).status_code,
            403,
        )

        # 2. Stale offer where candidate request was cancelled -> 409 Conflict, 0 partial rows
        db = self.TestingSessionLocal()
        try:
            db.query(RideRequestModel).filter_by(id=r_b).update({"status": "cancelled"})
            db.commit()
        finally:
            db.close()

        stale_resp = self.client.post(f"/api/v1/match-offers/{off_a}/accept", headers=headers_a)
        self.assertEqual(stale_resp.status_code, 409)

        # Restore r_b, verify expired offer -> 400 Bad Request + marked 'expired' cleanly
        db = self.TestingSessionLocal()
        try:
            db.query(RideRequestModel).filter_by(id=r_b).update({"status": "active"})
            db.query(MatchOfferModel).filter_by(id=off_a).update({
                "created_at": datetime.now(timezone.utc) - timedelta(minutes=30),
                "expires_at": datetime.now(timezone.utc) - timedelta(minutes=1),
            })
            db.commit()
        finally:
            db.close()

        exp_resp = self.client.post(f"/api/v1/match-offers/{off_a}/accept", headers=headers_a)
        self.assertEqual(exp_resp.status_code, 400)
        self.assertEqual(
            self.client.get(f"/api/v1/match-offers/{off_a}", headers=headers_a).json()["status"],
            "expired",
        )

        # 3. Cancelled/invalidated offer -> 400 Bad Request
        off_a2 = self.client.post(
            "/api/v1/match-offers/run", json={"request_id": r_a}, headers=headers_a
        ).json()["offers"][0]["id"]
        self.assertEqual(
            self.client.post(f"/api/v1/match-offers/{off_a2}/invalidate", headers=headers_a).status_code,
            200,
        )
        self.assertEqual(
            self.client.post(f"/api/v1/match-offers/{off_a2}/accept", headers=headers_a).status_code,
            400,
        )

        # 4. Self-booking protection: driver tries to book passenger seat on driver's own vehicle
        r_drv = self.client.post(
            "/api/v1/ride-requests",
            json={"pickup_location_id": "csmt", "drop_location_id": "bkc", "departure_at": dep.isoformat()},
            headers=headers_d,
        ).json()["id"]
        off_drv = self.client.post(
            "/api/v1/match-offers/run", json={"request_id": r_drv}, headers=headers_d
        ).json()["offers"][0]["id"]
        self.assertEqual(
            self.client.post(f"/api/v1/match-offers/{off_drv}/accept", headers=headers_d).status_code,
            409,
        )

        db = self.TestingSessionLocal()
        try:
            self.assertEqual(db.query(TripBookingModel).count(), 0)
            self.assertEqual(db.query(TripModel).count(), 0)
        finally:
            db.close()

    def test_duplicate_booking_accessibility_luggage_and_concurrent_seat_allocation(self):
        drv_id, veh_id, _, _, _ = self._seed_verified_driver_and_vehicle(
            category="SUV", total_seats=7, passenger_seats=6, luggage_cap=3, wheelchair=True
        )
        now = datetime.now(timezone.utc)
        dep = now + timedelta(hours=3)

        # Create an open Trip with 4/6 seats occupied -> strictly ONLY 2 passenger seats remaining!
        db = self.TestingSessionLocal()
        try:
            trip = TripModel(
                id="trip_conc_1",
                driver_id=drv_id,
                vehicle_id=veh_id,
                origin_location_id="dadar",
                destination_location_id="airport_t2",
                status="upcoming",
                scheduled_departure_at=dep,
                seat_capacity=6,
                seats_booked=4,
                total_distance_km=12.0,
                total_duration_min=35,
                total_pooled_fare_inr=360,
            )
            db.add(trip)
            db.commit()
        finally:
            db.close()

        # 4 separate users each have a 2-seat pending match_offer targeting trip_conc_1
        # Only 1 of the 4 concurrent accept calls may succeed!
        contenders = []
        for idx in range(4):
            uid, _, headers = self._create_user(f"Concurrent Rider {idx}")
            r_id = self.client.post(
                "/api/v1/ride-requests",
                json={
                    "pickup_location_id": "bandra_stn",
                    "drop_location_id": "airport_t2",
                    "departure_at": (dep + timedelta(minutes=2)).isoformat(),
                    "seat_count": 2,
                    "luggage_tier": "cabin",
                    "accessibility_needed": True,
                },
                headers=headers,
            ).json()["id"]
            run_data = self.client.post(
                "/api/v1/match-offers/run", json={"request_id": r_id}, headers=headers
            ).json()
            trip_offer = next(o for o in run_data["offers"] if o["offer_type"] == "shared_trip")
            contenders.append((uid, headers, r_id, trip_offer["id"]))

        barrier = threading.Barrier(len(contenders))

        def _concurrent_accept(item):
            _, headers, _, offer_id = item
            # Fresh TestClient per worker thread for true concurrent HTTP + DB lock contention
            local_client = TestClient(app)
            barrier.wait()
            return local_client.post(f"/api/v1/match-offers/{offer_id}/accept", headers=headers)

        with ThreadPoolExecutor(max_workers=4) as pool:
            responses = list(pool.map(_concurrent_accept, contenders))

        codes = sorted(r.status_code for r in responses)
        self.assertEqual(codes, [201, 409, 409, 409], f"Unexpected concurrent status codes: {codes}")

        # Verify authoritative DB invariants after concurrent storm: no overbooking!
        db = self.TestingSessionLocal()
        try:
            trip_row = db.query(TripModel).filter_by(id="trip_conc_1").one()
            self.assertEqual(trip_row.seats_booked, 6)
            self.assertLessEqual(trip_row.seats_booked, trip_row.seat_capacity)
            self.assertEqual(
                db.query(TripBookingModel).filter_by(trip_id="trip_conc_1", status="confirmed").count(),
                1,
            )
        finally:
            db.close()

        # Test duplicate trip booking by same winner user using a second ride request
        winner_idx = next(i for i, r in enumerate(responses) if r.status_code == 201)
        win_uid, win_headers, _, _ = contenders[winner_idx]
        db = self.TestingSessionLocal()
        try:
            # Make room cleanly on another open trip to isolate duplicate-user check
            t_dup = TripModel(
                id="trip_dup_chk",
                driver_id=drv_id,
                vehicle_id=veh_id,
                origin_location_id="csmt",
                destination_location_id="bkc",
                status="upcoming",
                scheduled_departure_at=dep,
                seat_capacity=6,
                seats_booked=0,
            )
            r_dup1 = RideRequestModel(
                id="r_dup1", user_id=win_uid, pickup_location_id="csmt", drop_location_id="bkc",
                departure_at=dep, seat_count=1, luggage_tier="large", accessibility_needed=True,
            )
            r_dup2 = RideRequestModel(
                id="r_dup2", user_id=win_uid, pickup_location_id="csmt", drop_location_id="bkc",
                departure_at=dep, seat_count=1, luggage_tier="cabin", accessibility_needed=True,
            )
            off_d1 = MatchOfferModel(
                id="off_d1", requester_user_id=win_uid, requester_request_id="r_dup1",
                target_trip_id="trip_dup_chk", proposed_vehicle_id=veh_id, status="pending",
                match_score=90, overlap_pct=85.0, estimated_solo_fare_inr=300,
                estimated_pooled_fare_inr=200, estimated_total_fare_inr=300,
                created_at=now, expires_at=now + timedelta(minutes=15),
            )
            off_d2 = MatchOfferModel(
                id="off_d2", requester_user_id=win_uid, requester_request_id="r_dup2",
                target_trip_id="trip_dup_chk", proposed_vehicle_id=veh_id, status="pending",
                match_score=90, overlap_pct=85.0, estimated_solo_fare_inr=300,
                estimated_pooled_fare_inr=200, estimated_total_fare_inr=300,
                created_at=now, expires_at=now + timedelta(minutes=15),
            )
            db.add_all([t_dup, r_dup1, r_dup2, off_d1, off_d2])
            db.commit()
        finally:
            db.close()

        self.assertEqual(
            self.client.post("/api/v1/match-offers/off_d1/accept", headers=win_headers).status_code,
            201,
        )
        # Same user cannot create second active booking on same trip
        self.assertEqual(
            self.client.post("/api/v1/match-offers/off_d2/accept", headers=win_headers).status_code,
            409,
        )

        # Revalidation at accept time: accessibility or luggage violation after offer issue -> 409!
        uid_z, _, headers_z = self._create_user("Wheelchair Checked Rider")
        db = self.TestingSessionLocal()
        try:
            r_z = RideRequestModel(
                id="r_z_acc", user_id=uid_z, pickup_location_id="csmt", drop_location_id="bkc",
                departure_at=dep, seat_count=1, luggage_tier="large", accessibility_needed=True,
            )
            off_z = MatchOfferModel(
                id="off_z_acc", requester_user_id=uid_z, requester_request_id="r_z_acc",
                target_trip_id="trip_dup_chk", proposed_vehicle_id=veh_id, status="pending",
                match_score=90, overlap_pct=85.0, estimated_solo_fare_inr=300,
                estimated_pooled_fare_inr=200, estimated_total_fare_inr=300,
                created_at=now, expires_at=now + timedelta(minutes=15),
            )
            db.add_all([r_z, off_z])
            # Simulate vehicle downgraded / lost wheelchair access (or insufficient trunk space: r_dup1 used 2 + large 2 = 4 > 3)
            db.commit()
        finally:
            db.close()

        # Luggage overflow at acceptance (2 used + 2 requested = 4 > 3 capacity) -> 409!
        self.assertEqual(
            self.client.post("/api/v1/match-offers/off_z_acc/accept", headers=headers_z).status_code,
            409,
        )

        # Also verify accessibility failure when luggage fits but vehicle becomes non-accessible
        db = self.TestingSessionLocal()
        try:
            db.query(RideRequestModel).filter_by(id="r_z_acc").update({"luggage_tier": "none"})
            db.query(VehicleModel).filter_by(id=veh_id).update({"wheelchair_accessible": False})
            db.commit()
        finally:
            db.close()
        self.assertEqual(
            self.client.post("/api/v1/match-offers/off_z_acc/accept", headers=headers_z).status_code,
            409,
        )

    def test_transaction_rollback_on_failure(self):
        _, _, _, _, _ = self._seed_verified_driver_and_vehicle()
        _, _, headers_a = self._create_user("Rollback User A")
        _, _, headers_b = self._create_user("Rollback User B")
        dep = datetime.now(timezone.utc) + timedelta(hours=2)

        r_a = self.client.post(
            "/api/v1/ride-requests",
            json={"pickup_location_id": "csmt", "drop_location_id": "bkc", "departure_at": dep.isoformat()},
            headers=headers_a,
        ).json()["id"]
        self.client.post(
            "/api/v1/ride-requests",
            json={"pickup_location_id": "churchgate", "drop_location_id": "bkc", "departure_at": dep.isoformat()},
            headers=headers_b,
        )

        off_id = self.client.post(
            "/api/v1/match-offers/run", json={"request_id": r_a}, headers=headers_a
        ).json()["offers"][0]["id"]

        # Inject IntegrityError right after Trip/Booking insertion before commit -> must rollback completely!
        with patch(
            "backend.app.services.booking_service._resequence_stops_and_recalculate_fares",
            side_effect=IntegrityError("forced", {}, Exception("forced")),
        ):
            fail_resp = self.client.post(f"/api/v1/match-offers/{off_id}/accept", headers=headers_a)
            self.assertEqual(fail_resp.status_code, 409)

        db = self.TestingSessionLocal()
        try:
            self.assertEqual(db.query(TripModel).count(), 0)
            self.assertEqual(db.query(TripBookingModel).count(), 0)
            self.assertEqual(db.query(TripStopModel).count(), 0)
            self.assertEqual(db.query(MatchOfferModel).filter_by(id=off_id).one().status, "pending")
            self.assertEqual(db.query(RideRequestModel).filter_by(id=r_a).one().status, "active")
        finally:
            db.close()

    def test_booking_cancellation_seat_release_and_trip_lifecycle(self):
        drv_id, veh_id, _, _, headers_d = self._seed_verified_driver_and_vehicle(
            category="Sedan", total_seats=5, passenger_seats=4
        )
        _, _, headers_a = self._create_user("Rider A Cancel")
        _, _, headers_b = self._create_user("Rider B Keep")
        _, _, headers_c = self._create_user("Rider C Reclaim")
        dep = datetime.now(timezone.utc) + timedelta(hours=3)

        r_a = self.client.post(
            "/api/v1/ride-requests",
            json={
                "pickup_location_id": "dadar",
                "drop_location_id": "airport_t2",
                "departure_at": dep.isoformat(),
                "seat_count": 2,
                "max_detour_km": 6.0,
            },
            headers=headers_a,
        ).json()["id"]
        r_b = self.client.post(
            "/api/v1/ride-requests",
            json={
                "pickup_location_id": "bandra_stn",
                "drop_location_id": "airport_t2",
                "departure_at": (dep + timedelta(minutes=5)).isoformat(),
                "seat_count": 2,
                "max_detour_km": 6.0,
            },
            headers=headers_b,
        ).json()["id"]

        off_a = self.client.post(
            "/api/v1/match-offers/run", json={"request_id": r_a}, headers=headers_a
        ).json()["offers"][0]["id"]
        bk_a = self.client.post(f"/api/v1/match-offers/{off_a}/accept", headers=headers_a).json()
        trip_id = bk_a["trip_id"]

        # Rider B joins same trip (now 4/4 passenger seats filled!)
        run_b = self.client.post(
            "/api/v1/match-offers/run", json={"request_id": r_b}, headers=headers_b
        ).json()
        off_b = next(o["id"] for o in run_b["offers"] if o["offer_type"] == "shared_trip")
        bk_b = self.client.post(f"/api/v1/match-offers/{off_b}/accept", headers=headers_b).json()
        self.assertEqual(bk_b["trip"]["seats_booked"], 4)
        self.assertEqual(bk_b["trip"]["available_seats"], 0)

        # Unauthorized user cannot cancel Rider A's booking
        self.assertEqual(
            self.client.post(
                f"/api/v1/bookings/{bk_a['id']}/cancel",
                json={"reason": "Hijack"},
                headers=headers_b,
            ).status_code,
            403,
        )

        # Rider A cancels booking -> releases 2 seats, preserves history, updates stops & states
        can_a = self.client.post(
            f"/api/v1/bookings/{bk_a['id']}/cancel",
            json={"reason": "Meeting rescheduled"},
            headers=headers_a,
        )
        self.assertEqual(can_a.status_code, 200, can_a.text)
        can_data = can_a.json()
        self.assertEqual(can_data["status"], "cancelled")
        self.assertEqual(can_data["cancellation_reason"], "Meeting rescheduled")
        self.assertIsNotNone(can_data["cancelled_at"])
        self.assertEqual(can_data["trip"]["seats_booked"], 2)
        self.assertEqual(can_data["trip"]["available_seats"], 2)
        self.assertEqual(can_data["trip"]["status"], "upcoming")

        # Double cancellation rejected with 409 Conflict and seats NOT released again
        dbl_can = self.client.post(
            f"/api/v1/bookings/{bk_a['id']}/cancel",
            json={"reason": "Second attempt"},
            headers=headers_a,
        )
        self.assertEqual(dbl_can.status_code, 409)
        self.assertEqual(
            self.client.get(f"/api/v1/shared-trips/{trip_id}", headers=headers_b).json()["seats_booked"],
            2,
        )

        # Rider C can now reserve the freed 2 seats!
        r_c = self.client.post(
            "/api/v1/ride-requests",
            json={
                "pickup_location_id": "dadar",
                "drop_location_id": "airport_t2",
                "departure_at": dep.isoformat(),
                "seat_count": 2,
                "max_detour_km": 6.0,
            },
            headers=headers_c,
        ).json()["id"]
        run_c = self.client.post(
            "/api/v1/match-offers/run", json={"request_id": r_c}, headers=headers_c
        ).json()
        off_c = next(o["id"] for o in run_c["offers"] if o["offer_type"] == "shared_trip")
        bk_c = self.client.post(f"/api/v1/match-offers/{off_c}/accept", headers=headers_c).json()
        self.assertEqual(bk_c["trip"]["seats_booked"], 4)

        # Commuter cannot start/complete trip (403 Forbidden)
        self.assertEqual(
            self.client.post(f"/api/v1/shared-trips/{trip_id}/start", headers=headers_b).status_code,
            403,
        )

        # Assigned driver starts trip -> transitions active confirmed bookings to boarded
        started = self.client.post(f"/api/v1/shared-trips/{trip_id}/start", headers=headers_d)
        self.assertEqual(started.status_code, 200)
        self.assertEqual(started.json()["status"], "in_progress")

        # Cannot cancel booking once trip is in_progress / boarded (409 Conflict)
        self.assertEqual(
            self.client.post(
                f"/api/v1/bookings/{bk_b['id']}/cancel", json={"reason": "Late"}, headers=headers_b
            ).status_code,
            409,
        )

        # Assigned driver completes trip -> active bookings & stops completed, cancelled bk_a preserved!
        done = self.client.post(f"/api/v1/shared-trips/{trip_id}/complete", headers=headers_d)
        self.assertEqual(done.status_code, 200)
        self.assertEqual(done.json()["status"], "completed")
        self.assertEqual(
            self.client.get(f"/api/v1/bookings/{bk_b['id']}", headers=headers_b).json()["status"],
            "completed",
        )
        self.assertEqual(
            self.client.get(f"/api/v1/bookings/{bk_a['id']}", headers=headers_a).json()["status"],
            "cancelled",
        )

        # Illegal backward transition (completed -> in_progress) rejected with 409 Conflict
        self.assertEqual(
            self.client.post(f"/api/v1/shared-trips/{trip_id}/start", headers=headers_d).status_code,
            409,
        )

        # All-bookings-cancelled cancels parent unstarted trip cleanly
        r_solo_cancel = self.client.post(
            "/api/v1/ride-requests",
            json={"pickup_location_id": "csmt", "drop_location_id": "bkc", "departure_at": dep.isoformat()},
            headers=headers_a,
        ).json()["id"]
        r_partner = self.client.post(
            "/api/v1/ride-requests",
            json={"pickup_location_id": "churchgate", "drop_location_id": "bkc", "departure_at": dep.isoformat()},
            headers=headers_b,
        ).json()["id"]
        off_sc = self.client.post(
            "/api/v1/match-offers/run", json={"request_id": r_solo_cancel}, headers=headers_a
        ).json()["offers"][0]["id"]
        bk_sc = self.client.post(f"/api/v1/match-offers/{off_sc}/accept", headers=headers_a).json()
        sc_trip_id = bk_sc["trip_id"]
        self.client.post(
            f"/api/v1/bookings/{bk_sc['id']}/cancel", json={"reason": "Changed mind"}, headers=headers_a
        )
        trip_after_all_cancel = self.client.get(
            f"/api/v1/shared-trips/{sc_trip_id}", headers=headers_a
        ).json()
        self.assertEqual(trip_after_all_cancel["status"], "cancelled")
        self.assertEqual(trip_after_all_cancel["seats_booked"], 0)
        # Cancelled trip cannot be completed (409 Conflict)
        self.assertEqual(
            self.client.post(f"/api/v1/shared-trips/{sc_trip_id}/complete", headers=headers_d).status_code,
            409,
        )
