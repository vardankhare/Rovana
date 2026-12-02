"""
Isolated Database & API Integration Tests for Day 6 Phase 2C:
- Service/Repository Layer & Normalized Ride Requests
- Real Database-Backed Peer & Trip Matching (zero mock_data, zero usr_anonymous)
- Persistent Match Offers, Deduplication, Expiration & Invalidation
- Security: BOLA Isolation, PII Redaction, Input Validation, Client Spoofing Defense
"""

from datetime import datetime, timedelta, timezone
import os
import subprocess
import sys
import tempfile
import unittest
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.app.auth_jwt import create_access_token
from backend.app.database import get_db
from backend.app.main import app
from backend.app.models import (
    DriverModel,
    LocationModel,
    MatchOfferModel,
    PassengerRequestModel,
    RideRequestModel,
    TripBookingModel,
    TripModel,
    TripStopModel,
    UserModel,
    VehicleModel,
)
from backend.app.services.location_service import ensure_canonical_locations


class TestPhase2CDatabaseMatching(unittest.TestCase):
    """End-to-end verification of Phase 2C matching using isolated temporary SQLite DBs."""

    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.tmp_db_path = os.path.join(self._tmpdir.name, "phase2c_test.db")
        backend_dir = os.path.abspath(os.path.dirname(__file__))

        env = dict(os.environ, DATABASE_URL="sqlite:///" + self.tmp_db_path.replace("\\", "/"))
        subprocess.run(["alembic", "upgrade", "head"], cwd=backend_dir, env=env, check=True)

        self.engine = create_engine(
            "sqlite:///" + self.tmp_db_path.replace("\\", "/"),
            connect_args={"check_same_thread": False},
        )

        @event.listens_for(self.engine, "connect")
        def _set_sqlite_pragmas(dbapi_conn, _):
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA busy_timeout=5000")
            cur.close()

        self.TestingSessionLocal = sessionmaker(
            autocommit=False, autoflush=False, bind=self.engine
        )

        # Seed only non-personal geographic transit hubs (zero fake users/requests/trips)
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

    def _create_user_and_headers(self, full_name: str, role: str = "commuter"):
        uid = f"usr_{uuid.uuid4().hex[:8]}"
        email = f"{uid}@rovana-test.local"
        db = self.TestingSessionLocal()
        try:
            user = UserModel(
                id=uid,
                email=email,
                full_name=full_name,
                phone="+919999900000",
                role=role,
                is_verified=True,
            )
            db.add(user)
            db.commit()
        finally:
            db.close()
        token = create_access_token({"sub": uid, "email": email, "role": role, "name": full_name})
        return uid, email, {"Authorization": f"Bearer {token}"}

    def test_request_creation_validation_ownership_and_security(self):
        # 1. Unauthenticated access rejected cleanly
        self.assertEqual(self.client.get("/api/v1/ride-requests").status_code, 401)
        self.assertEqual(self.client.get("/api/v1/match-offers").status_code, 401)
        self.assertEqual(
            self.client.post(
                "/api/v1/match-offers/run", json={"request_id": "missing"}
            ).status_code,
            401,
        )

        uid_a, _, headers_a = self._create_user_and_headers("Alice Commuter")
        uid_b, _, headers_b = self._create_user_and_headers("Bob Commuter")
        future_dep = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()

        # 2. Invalid / identical / unknown locations and bad inputs rejected
        bad_same = self.client.post(
            "/api/v1/ride-requests",
            json={
                "pickup_location_id": "csmt",
                "drop_location_id": "csmt",
                "departure_at": future_dep,
            },
            headers=headers_a,
        )
        self.assertEqual(bad_same.status_code, 422)

        bad_unknown = self.client.post(
            "/api/v1/ride-requests",
            json={
                "pickup_location_id": "nonexistent_place",
                "drop_location_id": "bkc",
                "departure_at": future_dep,
            },
            headers=headers_a,
        )
        self.assertEqual(bad_unknown.status_code, 400)

        bad_past = self.client.post(
            "/api/v1/ride-requests",
            json={
                "pickup_location_id": "csmt",
                "drop_location_id": "bkc",
                "departure_at": (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(),
            },
            headers=headers_a,
        )
        self.assertEqual(bad_past.status_code, 400)

        bad_luggage = self.client.post(
            "/api/v1/ride-requests",
            json={
                "pickup_location_id": "csmt",
                "drop_location_id": "bkc",
                "departure_at": future_dep,
                "luggage_tier": "grand_piano",
            },
            headers=headers_a,
        )
        self.assertEqual(bad_luggage.status_code, 422)

        # 3. Client-supplied user_id spoofing ignored; auth user_id bound securely
        create_resp = self.client.post(
            "/api/v1/ride-requests",
            json={
                "user_id": uid_b,  # attempted spoof
                "pickup_location_id": "dadar",
                "drop_location_id": "airport_t2",
                "departure_at": future_dep,
                "time_window_mins": 25,
                "seat_count": 1,
                "max_detour_km": 4.0,
                "luggage_tier": "Cabin Bag (1 bag)",
            },
            headers=headers_a,
        )
        self.assertEqual(create_resp.status_code, 201)
        req_data = create_resp.json()
        self.assertEqual(req_data["luggage_tier"], "cabin")
        self.assertEqual(req_data["status"], "active")
        self.assertNotIn("user_id", req_data)  # unnecessary internal ownership field omitted

        db = self.TestingSessionLocal()
        try:
            saved = db.query(RideRequestModel).filter_by(id=req_data["id"]).one()
            self.assertEqual(saved.user_id, uid_a)
        finally:
            db.close()

        # 4. Listing & cross-user BOLA isolation
        self.assertEqual(len(self.client.get("/api/v1/ride-requests", headers=headers_a).json()), 1)
        self.assertEqual(len(self.client.get("/api/v1/ride-requests", headers=headers_b).json()), 0)
        self.assertEqual(
            self.client.get(f"/api/v1/ride-requests/{req_data['id']}", headers=headers_b).status_code,
            403,
        )

    def test_real_db_matching_exclusions_privacy_and_isolation(self):
        uid_a, email_a, headers_a = self._create_user_and_headers("Aarav SecretName")
        uid_b, email_b, headers_b = self._create_user_and_headers("Sneha ConfidentialName")
        _, _, headers_c = self._create_user_and_headers("Vikram OppositeDir")
        _, _, headers_d = self._create_user_and_headers("Meera Cancelled")
        uid_e, _, _ = self._create_user_and_headers("Karan Expired")

        dep = datetime.now(timezone.utc) + timedelta(hours=3)

        # User A creates two requests along same corridor (must NEVER self-match!)
        r_a1 = self.client.post(
            "/api/v1/ride-requests",
            json={
                "pickup_location_id": "dadar",
                "drop_location_id": "airport_t2",
                "departure_at": dep.isoformat(),
                "time_window_mins": 25,
                "seat_count": 1,
                "max_detour_km": 4.5,
            },
            headers=headers_a,
        ).json()["id"]
        self.client.post(
            "/api/v1/ride-requests",
            json={
                "pickup_location_id": "bandra_stn",
                "drop_location_id": "airport_t2",
                "departure_at": (dep + timedelta(minutes=5)).isoformat(),
                "time_window_mins": 25,
                "seat_count": 1,
                "max_detour_km": 4.5,
            },
            headers=headers_a,
        )

        # User B: eligible DB co-rider along compatible corridor & time window
        r_b = self.client.post(
            "/api/v1/ride-requests",
            json={
                "pickup_location_id": "bandra_stn",
                "drop_location_id": "airport_t2",
                "departure_at": (dep + timedelta(minutes=8)).isoformat(),
                "time_window_mins": 25,
                "seat_count": 1,
                "max_detour_km": 4.5,
                "luggage_tier": "small",
            },
            headers=headers_b,
        ).json()["id"]

        # User C: opposite travel direction (Airport T2 -> CSMT) -> excluded
        self.client.post(
            "/api/v1/ride-requests",
            json={
                "pickup_location_id": "airport_t2",
                "drop_location_id": "csmt",
                "departure_at": dep.isoformat(),
            },
            headers=headers_c,
        )

        # User D: cancelled request -> excluded
        r_d = self.client.post(
            "/api/v1/ride-requests",
            json={
                "pickup_location_id": "bandra_stn",
                "drop_location_id": "airport_t2",
                "departure_at": (dep + timedelta(minutes=4)).isoformat(),
            },
            headers=headers_d,
        ).json()["id"]

        # Seed User E expired request + legacy anonymous row in DB -> both must be excluded!
        db = self.TestingSessionLocal()
        try:
            db.query(RideRequestModel).filter_by(id=r_d).update({"status": "cancelled"})
            db.add(
                RideRequestModel(
                    id=str(uuid.uuid4()),
                    user_id=uid_e,
                    pickup_location_id="bandra_stn",
                    drop_location_id="airport_t2",
                    departure_at=datetime.now(timezone.utc) - timedelta(hours=1),
                    time_window_mins=15,
                    status="active",
                )
            )
            db.add(
                PassengerRequestModel(
                    id="req_legacy_anon_1",
                    user_id="usr_anonymous",
                    passenger_name="Legacy Anonymous",
                    pickup_location_id="bandra_stn",
                    pickup_name="Bandra",
                    drop_location_id="airport_t2",
                    drop_name="T2",
                    pickup_time="09:30",
                    status="active",
                )
            )
            db.commit()
        finally:
            db.close()

        # Run matching for User A's primary request
        run_resp = self.client.post(
            "/api/v1/match-offers/run",
            json={"request_id": r_a1},
            headers=headers_a,
        )
        self.assertEqual(run_resp.status_code, 200)
        run_data = run_resp.json()
        self.assertEqual(run_data["offers_count"], 1, f"Expected strictly User B match, got {run_data}")

        offer = run_data["offers"][0]
        offer_id = offer["id"]
        self.assertEqual(offer["status"], "pending")
        self.assertEqual(offer["offer_type"], "peer_request")
        self.assertGreater(offer["match_score"], 50)
        self.assertGreater(offer["estimated_savings_inr"], 0)

        # Strict privacy: no emails, raw candidate user_ids, candidate names, or candidate request_ids exposed
        serialized_text = str(offer)
        self.assertNotIn(email_b, serialized_text)
        self.assertNotIn(uid_b, serialized_text)
        self.assertNotIn(r_b, serialized_text)
        self.assertNotIn("ConfidentialName", serialized_text)
        self.assertNotIn(email_a, serialized_text)

        # User B cannot run matching on User A's request or inspect/invalidate User A's offer
        self.assertEqual(
            self.client.post("/api/v1/match-offers/run", json={"request_id": r_a1}, headers=headers_b).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(f"/api/v1/match-offers/{offer_id}", headers=headers_b).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(f"/api/v1/match-offers/{offer_id}/invalidate", headers=headers_b).status_code,
            403,
        )
        self.assertEqual(len(self.client.get("/api/v1/match-offers", headers=headers_b).json()), 0)

        # Cancelled request cannot run matching
        self.assertEqual(
            self.client.post("/api/v1/match-offers/run", json={"request_id": r_d}, headers=headers_d).status_code,
            400,
        )

    def test_deduplication_midnight_crossing_expiration_and_invalidation(self):
        _, _, headers_a = self._create_user_and_headers("Midnight User A")
        _, _, headers_b = self._create_user_and_headers("Midnight User B")
        _, _, headers_c = self._create_user_and_headers("Outside Window User C")

        # Anchor strictly in the future cleanly crossing UTC midnight (23:55 -> 00:08)
        tomorrow_date = (datetime.now(timezone.utc) + timedelta(days=2)).date()
        dep_2355 = datetime(tomorrow_date.year, tomorrow_date.month, tomorrow_date.day, 23, 55, tzinfo=timezone.utc)
        dep_0008 = dep_2355 + timedelta(minutes=13)  # next day 00:08 UTC
        dep_0045 = dep_2355 + timedelta(minutes=50)  # outside 20-min tolerance

        r_a = self.client.post(
            "/api/v1/ride-requests",
            json={
                "pickup_location_id": "csmt",
                "drop_location_id": "bkc",
                "departure_at": dep_2355.isoformat(),
                "time_window_mins": 20,
                "max_detour_km": 4.0,
            },
            headers=headers_a,
        ).json()["id"]
        self.client.post(
            "/api/v1/ride-requests",
            json={
                "pickup_location_id": "churchgate",
                "drop_location_id": "bkc",
                "departure_at": dep_0008.isoformat(),
                "time_window_mins": 20,
                "max_detour_km": 4.0,
            },
            headers=headers_b,
        )
        self.client.post(
            "/api/v1/ride-requests",
            json={
                "pickup_location_id": "churchgate",
                "drop_location_id": "bkc",
                "departure_at": dep_0045.isoformat(),
                "time_window_mins": 20,
                "max_detour_km": 4.0,
            },
            headers=headers_c,
        )

        # 1. Run twice -> matches only 00:08 (midnight wrap succeeds, 00:45 excluded) and deduplicates!
        run1 = self.client.post("/api/v1/match-offers/run", json={"request_id": r_a}, headers=headers_a).json()
        run2 = self.client.post("/api/v1/match-offers/run", json={"request_id": r_a}, headers=headers_a).json()
        self.assertEqual(run1["offers_count"], 1)
        self.assertEqual(run2["offers_count"], 1)
        offer_id = run1["offers"][0]["id"]
        self.assertEqual(run2["offers"][0]["id"], offer_id)

        db = self.TestingSessionLocal()
        try:
            self.assertEqual(db.query(MatchOfferModel).filter_by(requester_request_id=r_a).count(), 1)
        finally:
            db.close()

        # 2. Stale offer expiry handling
        db = self.TestingSessionLocal()
        try:
            offer_row = db.query(MatchOfferModel).filter_by(id=offer_id).one()
            offer_row.created_at = datetime.now(timezone.utc) - timedelta(minutes=30)
            offer_row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
            db.commit()
        finally:
            db.close()

        # Retrieving default list hides newly expired offer; detail GET reflects expired status cleanly
        self.assertEqual(len(self.client.get("/api/v1/match-offers", headers=headers_a).json()), 0)
        detail = self.client.get(f"/api/v1/match-offers/{offer_id}", headers=headers_a).json()
        self.assertEqual(detail["status"], "expired")

        # 3. Fresh run creates a new active offer (old one was expired), then invalidation cancels without creating a Trip
        run3 = self.client.post("/api/v1/match-offers/run", json={"request_id": r_a}, headers=headers_a).json()
        self.assertEqual(run3["offers_count"], 1)
        new_offer_id = run3["offers"][0]["id"]
        self.assertNotEqual(new_offer_id, offer_id)

        inv_resp = self.client.post(
            f"/api/v1/match-offers/{new_offer_id}/invalidate",
            json={"reason": "No longer needed"},
            headers=headers_a,
        )
        self.assertEqual(inv_resp.status_code, 200)
        self.assertEqual(inv_resp.json()["status"], "cancelled")

        # Re-running after explicit invalidation does not resurrect cancelled target
        run4 = self.client.post("/api/v1/match-offers/run", json={"request_id": r_a}, headers=headers_a).json()
        self.assertEqual(run4["offers_count"], 0)

        db = self.TestingSessionLocal()
        try:
            self.assertEqual(db.query(TripBookingModel).count(), 0)
        finally:
            db.close()

    def test_trip_capacity_luggage_and_accessibility_constraints(self):
        uid_drv, _, _ = self._create_user_and_headers("Verified Driver", role="driver")
        uid_p_existing, _, _ = self._create_user_and_headers("Existing Trip Rider")
        _, _, headers_req_access = self._create_user_and_headers("Wheelchair Rider")
        _, _, headers_req_3seats = self._create_user_and_headers("Group Of Three")
        _, _, headers_req_2seats = self._create_user_and_headers("Pair For Shared Trip")

        now = datetime.now(timezone.utc)
        dep = now + timedelta(hours=4)

        db = self.TestingSessionLocal()
        try:
            drv = DriverModel(
                id="drv_verified_1",
                user_id=uid_drv,
                license_number="MH01-VER-9999",
                status="active",
                verification_status="verified",
                verified_at=now,
            )
            db.add(drv)
            db.flush()

            # Vehicle 1: Compact Mini (4 passenger seats, 1 luggage unit, NOT accessible)
            v_mini = VehicleModel(
                id="veh_mini_1",
                driver_id=drv.id,
                category="Mini",
                make_model="WagonR",
                plate_number="MH01MN1001",
                total_seat_capacity=5,
                passenger_seat_capacity=4,
                luggage_capacity=1,
                wheelchair_accessible=False,
                status="active",
                verification_status="verified",
                verified_at=now,
            )
            # Vehicle 2: Wheelchair-accessible SUV (6 passenger seats, 4 luggage units)
            v_suv = VehicleModel(
                id="veh_suv_1",
                driver_id=drv.id,
                category="SUV",
                make_model="Ertiga Accessible",
                plate_number="MH01SV2002",
                total_seat_capacity=7,
                passenger_seat_capacity=6,
                luggage_capacity=4,
                wheelchair_accessible=True,
                status="active",
                verification_status="verified",
                verified_at=now,
            )
            db.add_all([v_mini, v_suv])
            db.flush()

            # Existing shared upcoming Trip on SUV with 4/6 seats occupied (2 seats left!)
            open_trip = TripModel(
                id="trip_open_suv",
                driver_id=drv.id,
                vehicle_id=v_suv.id,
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
            # Completed trip (must NEVER match!)
            completed_trip = TripModel(
                id="trip_done_suv",
                driver_id=drv.id,
                vehicle_id=v_suv.id,
                origin_location_id="dadar",
                destination_location_id="airport_t2",
                status="completed",
                scheduled_departure_at=dep,
                completed_at=now,
                seat_capacity=6,
                seats_booked=2,
            )
            db.add_all([open_trip, completed_trip])
            db.commit()
        finally:
            db.close()

        # Group of 3 seats cannot fit in remaining 2 seats of open_trip (0 offers)
        r_3seats = self.client.post(
            "/api/v1/ride-requests",
            json={
                "pickup_location_id": "bandra_stn",
                "drop_location_id": "airport_t2",
                "departure_at": dep.isoformat(),
                "seat_count": 3,
                "luggage_tier": "none",
            },
            headers=headers_req_3seats,
        ).json()["id"]
        res_3 = self.client.post("/api/v1/match-offers/run", json={"request_id": r_3seats}, headers=headers_req_3seats).json()
        self.assertEqual(res_3["offers_count"], 0)

        # Pair of 2 seats with wheelchair accessibility + cabin bag fits remaining 2 seats on open accessible SUV trip!
        r_2access = self.client.post(
            "/api/v1/ride-requests",
            json={
                "pickup_location_id": "bandra_stn",
                "drop_location_id": "airport_t2",
                "departure_at": (dep + timedelta(minutes=5)).isoformat(),
                "seat_count": 2,
                "luggage_tier": "cabin",
                "accessibility_needed": True,
            },
            headers=headers_req_access,
        ).json()["id"]
        res_acc = self.client.post("/api/v1/match-offers/run", json={"request_id": r_2access}, headers=headers_req_access).json()
        # Matches open_trip cleanly (r_3seats + r_2access = 5 seats, fits SUV cleanly? wait: r_3seats also fits peer match on SUV!)
        trip_offers = [o for o in res_acc["offers"] if o["offer_type"] == "shared_trip"]
        self.assertEqual(len(trip_offers), 1)
        self.assertTrue(trip_offers[0]["vehicle_summary"]["wheelchair_accessible"])
        self.assertEqual(trip_offers[0]["vehicle_summary"]["category"], "SUV")

        # Mark SUV inactive -> only non-accessible Mini remains -> accessibility_needed=True gets ZERO offers!
        db = self.TestingSessionLocal()
        try:
            db.query(VehicleModel).filter_by(id="veh_suv_1").update({"status": "inactive"})
            db.commit()
        finally:
            db.close()

        # Clear pending offers by invalidating them first, then verify zero accessible matches remain
        for o in res_acc["offers"]:
            self.client.post(f"/api/v1/match-offers/{o['id']}/invalidate", headers=headers_req_access)

        # New request for another user needing accessibility along same corridor matches 0 when only Mini is active
        r_2mini_test = self.client.post(
            "/api/v1/ride-requests",
            json={
                "pickup_location_id": "dadar",
                "drop_location_id": "airport_t2",
                "departure_at": dep.isoformat(),
                "seat_count": 1,
                "luggage_tier": "small",
                "accessibility_needed": True,
            },
            headers=headers_req_2seats,
        ).json()["id"]
        res_mini = self.client.post("/api/v1/match-offers/run", json={"request_id": r_2mini_test}, headers=headers_req_2seats).json()
        self.assertEqual(res_mini["offers_count"], 0)

        # Explicit luggage capacity constraint check: Mini has luggage_capacity=1,
        # so 'large' (2 units) cannot match onto Mini fleet even without accessibility_needed.
        _, _, headers_lug1 = self._create_user_and_headers("Heavy Luggage Rider")
        _, _, headers_lug2 = self._create_user_and_headers("Cabin Luggage Rider")
        r_lug1 = self.client.post(
            "/api/v1/ride-requests",
            json={
                "pickup_location_id": "csmt",
                "drop_location_id": "bkc",
                "departure_at": dep.isoformat(),
                "seat_count": 1,
                "luggage_tier": "large",
            },
            headers=headers_lug1,
        ).json()["id"]
        self.client.post(
            "/api/v1/ride-requests",
            json={
                "pickup_location_id": "churchgate",
                "drop_location_id": "bkc",
                "departure_at": dep.isoformat(),
                "seat_count": 1,
                "luggage_tier": "cabin",
            },
            headers=headers_lug2,
        )
        res_lug = self.client.post("/api/v1/match-offers/run", json={"request_id": r_lug1}, headers=headers_lug1).json()
        self.assertEqual(res_lug["offers_count"], 0)
