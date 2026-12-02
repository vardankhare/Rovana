"""
End-to-End Integration, Consistency, Security, and Concurrency Tests for Day 7 Phase 3D.
Exercises real multi-role HTTP flows (Passenger, Driver, Admin) against isolated WAL SQLite DBs.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import os
import subprocess
import sys
import tempfile
import threading
import unittest
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, os.path.abspath(os.path.dirname(__file__) + "/.."))

from backend.app.auth_jwt import create_access_token
from backend.app.database import get_db
from backend.app.main import app
from backend.app.models import MatchOfferModel, TripBookingModel, TripModel, UserModel
from backend.app.services.location_service import ensure_canonical_locations


class TestPhase3DEndToEndIntegration(unittest.TestCase):
    """Full passenger-driver-admin E2E integration & stabilization tests."""

    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.tmp_db_path = os.path.join(self._tmpdir.name, "phase3d_e2e.db")
        backend_dir = os.path.abspath(os.path.dirname(__file__))

        env = dict(
            os.environ,
            DATABASE_URL="sqlite:///" + self.tmp_db_path.replace("\\", "/"),
        )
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
        email = f"{uid}@rovana-e2e.local"
        phone = f"+9198200{uuid.uuid4().int % 100000:05d}"
        db = self.TestingSessionLocal()
        try:
            db.add(
                UserModel(
                    id=uid,
                    email=email,
                    full_name=full_name,
                    phone=phone,
                    role=role,
                    is_verified=True,
                )
            )
            db.commit()
        finally:
            db.close()
        token = create_access_token(
            {"sub": uid, "email": email, "role": role, "name": full_name}
        )
        return uid, email, phone, {"Authorization": f"Bearer {token}"}

    def test_complete_passenger_driver_admin_e2e_workflow(self):
        uid_p1, email_p1, phone_p1, headers_p1 = self._create_user("Meera Passenger")
        uid_p2, email_p2, _, headers_p2 = self._create_user("Kabir CoRider")
        uid_p3, _, _, headers_p3 = self._create_user("Rhea Reclaimer")
        uid_p4, _, _, headers_p4 = self._create_user("Nikhil LateSearcher")
        uid_d, email_d, phone_d, headers_d = self._create_user("Suresh Driver")
        _, _, _, headers_admin = self._create_user("Asha Admin", role="admin")

        dep = datetime.now(timezone.utc) + timedelta(hours=3)
        fut_exp = (datetime.now(timezone.utc) + timedelta(days=365)).isoformat()

        # 1. Driver onboards profile and registers vehicle (both start pending)
        d_res = self.client.post(
            "/api/v1/drivers",
            json={
                "license_number": "MH01-E2E-8899",
                "license_expiry": fut_exp,
                "experience_years": 6,
                "home_city": "Mumbai",
                "bio": "South to Airport weekday driver",
            },
            headers=headers_d,
        )
        self.assertEqual(d_res.status_code, 201, d_res.text)
        drv_id = d_res.json()["id"]
        self.assertFalse(d_res.json()["can_publish_rides"])

        v_res = self.client.post(
            "/api/v1/vehicles",
            json={
                "category": "SUV",
                "make_model": "Maruti Ertiga ZXi",
                "plate_number": "MH01-E2E-4455",
                "color": "Sage White",
                "fuel_type": "CNG Hybrid",
                "total_seat_capacity": 7,
                "passenger_seat_capacity": 5,
                "luggage_capacity": 4,
                "wheelchair_accessible": True,
            },
            headers=headers_d,
        )
        self.assertEqual(v_res.status_code, 201, v_res.text)
        veh_id = v_res.json()["id"]
        self.assertFalse(v_res.json()["is_eligible_for_trips"])

        # 2. Unapproved driver and unverified vehicle cannot publish rides
        unauth_pub = self.client.post(
            "/api/v1/driver-trips",
            json={
                "vehicle_id": veh_id,
                "origin_location_id": "csmt",
                "destination_location_id": "airport_t2",
                "scheduled_departure_at": dep.isoformat(),
                "seat_capacity": 4,
            },
            headers=headers_d,
        )
        self.assertEqual(unauth_pub.status_code, 403)

        # Admin approves driver only -> vehicle still pending -> 409
        self.assertEqual(
            self.client.post(
                f"/api/v1/admin/fleet/drivers/{drv_id}/review",
                json={"decision": "approve", "reason": "License verified"},
                headers=headers_admin,
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.post(
                "/api/v1/driver-trips",
                json={
                    "vehicle_id": veh_id,
                    "origin_location_id": "csmt",
                    "destination_location_id": "airport_t2",
                    "scheduled_departure_at": dep.isoformat(),
                    "seat_capacity": 4,
                },
                headers=headers_d,
            ).status_code,
            409,
        )

        # Admin verifies vehicle -> user role upgraded and fleet becomes eligible
        self.assertEqual(
            self.client.post(
                f"/api/v1/admin/fleet/vehicles/{veh_id}/review",
                json={"decision": "approve", "reason": "Inspection clear"},
                headers=headers_admin,
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.get("/api/v1/auth/me", headers=headers_d).json()["user"]["role"],
            "driver",
        )

        # 3. Publish normalized trip with intermediate waypoint
        pub_res = self.client.post(
            "/api/v1/driver-trips",
            json={
                "vehicle_id": veh_id,
                "origin_location_id": "csmt",
                "destination_location_id": "airport_t2",
                "waypoint_location_ids": ["dadar"],
                "scheduled_departure_at": dep.isoformat(),
                "seat_capacity": 4,
                "luggage_capacity_units": 4,
                "accessibility_available": True,
                "driver_notes": "Gate 2 Express pickup",
            },
            headers=headers_d,
        )
        self.assertEqual(pub_res.status_code, 201, pub_res.text)
        trip_id = pub_res.json()["id"]
        self.assertEqual(len(pub_res.json()["stops"]), 3)

        # Duplicate / overlapping trip schedule blocked (409)
        overlap_res = self.client.post(
            "/api/v1/driver-trips",
            json={
                "vehicle_id": veh_id,
                "origin_location_id": "dadar",
                "destination_location_id": "bkc",
                "scheduled_departure_at": (dep + timedelta(minutes=10)).isoformat(),
                "seat_capacity": 2,
            },
            headers=headers_d,
        )
        self.assertEqual(overlap_res.status_code, 409)

        # 4. Passenger 1 creates request, runs matching, retrieves offer, accepts
        req1_res = self.client.post(
            "/api/v1/ride-requests",
            json={
                "pickup_location_id": "dadar",
                "drop_location_id": "airport_t2",
                "departure_at": dep.isoformat(),
                "time_window_mins": 30,
                "seat_count": 2,
                "max_detour_km": 6.0,
                "luggage_tier": "cabin",
                "accessibility_needed": True,
            },
            headers=headers_p1,
        )
        self.assertEqual(req1_res.status_code, 201)
        req1_id = req1_res.json()["id"]

        run1 = self.client.post(
            "/api/v1/match-offers/run",
            json={"request_id": req1_id},
            headers=headers_p1,
        )
        self.assertEqual(run1.status_code, 200)
        offers_p1 = self.client.get(
            f"/api/v1/match-offers?request_id={req1_id}", headers=headers_p1
        ).json()
        off1 = next(o for o in offers_p1 if o["offer_type"] == "shared_trip")

        acc1 = self.client.post(
            f"/api/v1/match-offers/{off1['id']}/accept", headers=headers_p1
        )
        self.assertEqual(acc1.status_code, 201, acc1.text)
        bk1 = acc1.json()
        self.assertEqual(bk1["trip_id"], trip_id)
        self.assertEqual(bk1["seats_allocated"], 2)
        self.assertEqual(bk1["trip"]["seats_booked"], 2)
        self.assertEqual(bk1["trip"]["available_seats"], 2)

        # Waypoint + passenger stops flow forward from driver origin -> driver destination
        bk1_stops = bk1["stops"]
        self.assertEqual(bk1_stops[0]["stop_type"], "waypoint")
        self.assertEqual(bk1_stops[-1]["stop_type"], "waypoint")
        self.assertIn("Chhatrapati Shivaji Maharaj Terminus", bk1_stops[0]["location_name"])
        self.assertIn("Airport", bk1_stops[-1]["location_name"])
        pick_seq = next(s["sequence_order"] for s in bk1_stops if s["stop_type"] == "pickup")
        drop_seq = next(s["sequence_order"] for s in bk1_stops if s["stop_type"] == "dropoff")
        self.assertLess(pick_seq, drop_seq)

        # Privacy & visibility checks across passenger, driver, shared-trip
        p1_list = self.client.get("/api/v1/bookings", headers=headers_p1).json()
        self.assertEqual(len(p1_list), 1)
        shared_view = self.client.get(
            f"/api/v1/shared-trips/{trip_id}", headers=headers_p1
        )
        self.assertEqual(shared_view.status_code, 200)
        self.assertNotIn("MH01-E2E-4455", shared_view.text)
        self.assertNotIn("MH01-E2E-8899", shared_view.text)
        self.assertNotIn(email_d, shared_view.text)
        self.assertNotIn(phone_d, shared_view.text)

        drv_trip_view = self.client.get(
            f"/api/v1/driver-trips/{trip_id}", headers=headers_d
        )
        self.assertEqual(drv_trip_view.status_code, 200)
        self.assertEqual(len(drv_trip_view.json()["passengers"]), 1)
        self.assertNotIn(uid_p1, drv_trip_view.text)
        self.assertNotIn(email_p1, drv_trip_view.text)
        self.assertNotIn(phone_p1, drv_trip_view.text)

        # 5. Passenger 1 cancels -> seats released, driver scheduled trip REMAINS UPCOMING!
        can1 = self.client.post(
            f"/api/v1/bookings/{bk1['id']}/cancel",
            json={"reason": "Flight rescheduled"},
            headers=headers_p1,
        )
        self.assertEqual(can1.status_code, 200, can1.text)
        self.assertEqual(can1.json()["status"], "cancelled")
        self.assertEqual(can1.json()["trip"]["status"], "upcoming")
        self.assertEqual(can1.json()["trip"]["seats_booked"], 0)
        self.assertEqual(can1.json()["trip"]["available_seats"], 4)

        # Driver waypoint sequence restored 1..3
        drv_after_cancel = self.client.get(
            f"/api/v1/driver-trips/{trip_id}", headers=headers_d
        ).json()
        self.assertEqual(drv_after_cancel["status"], "upcoming")
        active_wps = [s for s in drv_after_cancel["stops"] if s["status"] != "cancelled"]
        self.assertEqual([s["sequence_order"] for s in active_wps], [1, 2, 3])
        self.assertTrue(all(s["stop_type"] == "waypoint" for s in active_wps))

        # Clearing optional driver_notes via explicit null works cleanly
        cleared_notes = self.client.patch(
            f"/api/v1/driver-trips/{trip_id}",
            json={"driver_notes": None},
            headers=headers_d,
        )
        self.assertEqual(cleared_notes.status_code, 200)
        self.assertIsNone(cleared_notes.json()["driver_notes"])

        # 6. P2 and P3 match the freed open trip and pool together!
        req2_id = self.client.post(
            "/api/v1/ride-requests",
            json={
                "pickup_location_id": "dadar",
                "drop_location_id": "airport_t2",
                "departure_at": dep.isoformat(),
                "seat_count": 2,
                "max_detour_km": 6.0,
            },
            headers=headers_p2,
        ).json()["id"]
        req3_id = self.client.post(
            "/api/v1/ride-requests",
            json={
                "pickup_location_id": "bandra_stn",
                "drop_location_id": "airport_t2",
                "departure_at": (dep + timedelta(minutes=5)).isoformat(),
                "seat_count": 2,
                "max_detour_km": 6.0,
            },
            headers=headers_p3,
        ).json()["id"]

        off2 = next(
            o
            for o in self.client.post(
                "/api/v1/match-offers/run", json={"request_id": req2_id}, headers=headers_p2
            ).json()["offers"]
            if o["offer_type"] == "shared_trip"
        )
        bk2 = self.client.post(
            f"/api/v1/match-offers/{off2['id']}/accept", headers=headers_p2
        )
        self.assertEqual(bk2.status_code, 201, bk2.text)

        off3 = next(
            o
            for o in self.client.post(
                "/api/v1/match-offers/run", json={"request_id": req3_id}, headers=headers_p3
            ).json()["offers"]
            if o["offer_type"] == "shared_trip"
        )
        bk3 = self.client.post(
            f"/api/v1/match-offers/{off3['id']}/accept", headers=headers_p3
        )
        self.assertEqual(bk3.status_code, 201, bk3.text)
        self.assertEqual(bk3.json()["trip"]["seats_booked"], 4)
        self.assertEqual(bk3.json()["trip"]["available_seats"], 0)

        # Verify reconciled fares sum to trip total_pooled_fare_inr across P2 + P3
        db = self.TestingSessionLocal()
        try:
            t_row = db.query(TripModel).filter_by(id=trip_id).one()
            active_bks = (
                db.query(TripBookingModel)
                .filter_by(trip_id=trip_id, status="confirmed")
                .all()
            )
            self.assertEqual(len(active_bks), 2)
            self.assertEqual(sum(b.pooled_fare_inr for b in active_bks), t_row.total_pooled_fare_inr)
        finally:
            db.close()

        # Shared trip view shows P2/P3 active and P1 historical privacy-safely
        shared_p2 = self.client.get(
            f"/api/v1/shared-trips/{trip_id}", headers=headers_p2
        ).json()
        self.assertEqual(shared_p2["seats_booked"], 4)
        self.assertEqual(len(shared_p2["passengers"]), 3)
        self.assertNotIn(email_p2, str(shared_p2))

        # 7. Driver executes lifecycle: start -> in_progress -> complete
        started = self.client.post(f"/api/v1/driver-trips/{trip_id}/start", headers=headers_d)
        self.assertEqual(started.status_code, 200)
        self.assertEqual(started.json()["status"], "in_progress")
        self.assertEqual(
            self.client.get(f"/api/v1/bookings/{bk2.json()['id']}", headers=headers_p2).json()["status"],
            "boarded",
        )
        # In-progress booking cannot be cancelled (409)
        self.assertEqual(
            self.client.post(
                f"/api/v1/bookings/{bk2.json()['id']}/cancel", headers=headers_p2
            ).status_code,
            409,
        )

        completed = self.client.post(
            f"/api/v1/driver-trips/{trip_id}/complete", headers=headers_d
        )
        self.assertEqual(completed.status_code, 200)
        self.assertEqual(completed.json()["status"], "completed")
        self.assertEqual(
            self.client.get(f"/api/v1/bookings/{bk2.json()['id']}", headers=headers_p2).json()["status"],
            "completed",
        )
        self.assertEqual(
            self.client.get(f"/api/v1/bookings/{bk1['id']}", headers=headers_p1).json()["status"],
            "cancelled",
        )
        self.assertEqual(
            self.client.get("/api/v1/drivers/me", headers=headers_d).json()["total_trips"],
            1,
        )

        # 8. Publish a second future trip then cancel it -> neither completed nor cancelled trip matches P4
        later_dep = (dep + timedelta(hours=3)).isoformat()
        pub2 = self.client.post(
            "/api/v1/driver-trips",
            json={
                "vehicle_id": veh_id,
                "origin_location_id": "dadar",
                "destination_location_id": "airport_t2",
                "scheduled_departure_at": later_dep,
                "seat_capacity": 3,
            },
            headers=headers_d,
        )
        self.assertEqual(pub2.status_code, 201)
        trip2_id = pub2.json()["id"]
        self.assertEqual(
            self.client.post(
                f"/api/v1/driver-trips/{trip2_id}/cancel",
                json={"reason": "Maintenance"},
                headers=headers_d,
            ).status_code,
            200,
        )

        req4_id = self.client.post(
            "/api/v1/ride-requests",
            json={
                "pickup_location_id": "dadar",
                "drop_location_id": "airport_t2",
                "departure_at": later_dep,
                "seat_count": 1,
            },
            headers=headers_p4,
        ).json()["id"]
        run4 = self.client.post(
            "/api/v1/match-offers/run",
            json={"request_id": req4_id},
            headers=headers_p4,
        ).json()
        self.assertEqual(run4["offers_count"], 0)

    def test_lifecycle_consistency_suspension_revalidation_and_security_boundaries(self):
        _, _, _, headers_d = self._create_user("Security Driver")
        _, _, _, headers_p = self._create_user("Security Passenger")
        _, _, _, headers_other = self._create_user("Attacker User")
        _, _, _, headers_admin = self._create_user("Security Admin", role="admin")

        fut_exp = (datetime.now(timezone.utc) + timedelta(days=365)).isoformat()
        drv = self.client.post(
            "/api/v1/drivers",
            json={
                "license_number": "MH01-SEC-7777",
                "license_expiry": fut_exp,
                "experience_years": 3,
                "home_city": "Mumbai",
            },
            headers=headers_d,
        ).json()
        veh = self.client.post(
            "/api/v1/vehicles",
            json={
                "category": "Sedan",
                "make_model": "Honda City",
                "plate_number": "MH01-SEC-1010",
                "fuel_type": "Petrol",
                "total_seat_capacity": 5,
                "passenger_seat_capacity": 4,
                "luggage_capacity": 2,
                "wheelchair_accessible": False,
            },
            headers=headers_d,
        ).json()

        # Approve both
        self.assertEqual(
            self.client.post(
                f"/api/v1/admin/fleet/drivers/{drv['id']}/review",
                json={"decision": "approve"},
                headers=headers_admin,
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.post(
                f"/api/v1/admin/fleet/vehicles/{veh['id']}/review",
                json={"decision": "approve"},
                headers=headers_admin,
            ).status_code,
            200,
        )

        # Capability upgrade (wheelchair_accessible False -> True) resets verification to pending
        cap_edit = self.client.patch(
            f"/api/v1/vehicles/{veh['id']}",
            json={"wheelchair_accessible": True},
            headers=headers_d,
        )
        self.assertEqual(cap_edit.status_code, 200)
        self.assertEqual(cap_edit.json()["verification_status"], "pending")

        # Re-approve vehicle and publish trip
        self.client.post(
            f"/api/v1/admin/fleet/vehicles/{veh['id']}/review",
            json={"decision": "approve"},
            headers=headers_admin,
        )
        dep = (datetime.now(timezone.utc) + timedelta(hours=4)).isoformat()
        trip = self.client.post(
            "/api/v1/driver-trips",
            json={
                "vehicle_id": veh["id"],
                "origin_location_id": "csmt",
                "destination_location_id": "airport_t2",
                "scheduled_departure_at": dep,
                "seat_capacity": 3,
            },
            headers=headers_d,
        ).json()

        # Passenger gets pending match offer
        req_id = self.client.post(
            "/api/v1/ride-requests",
            json={
                "pickup_location_id": "csmt",
                "drop_location_id": "airport_t2",
                "departure_at": dep,
                "seat_count": 1,
            },
            headers=headers_p,
        ).json()["id"]
        offer_id = self.client.post(
            "/api/v1/match-offers/run",
            json={"request_id": req_id},
            headers=headers_p,
        ).json()["offers"][0]["id"]

        # Suspending driver blocks trip edits (403) and trip start (403), while blocking offer accept (409)
        self.client.post(
            f"/api/v1/admin/fleet/drivers/{drv['id']}/review",
            json={"decision": "suspend", "reason": "Document check"},
            headers=headers_admin,
        )
        self.assertEqual(
            self.client.patch(
                f"/api/v1/driver-trips/{trip['id']}",
                json={"seat_capacity": 2},
                headers=headers_d,
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                f"/api/v1/driver-trips/{trip['id']}/start", headers=headers_d
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                f"/api/v1/match-offers/{offer_id}/accept", headers=headers_p
            ).status_code,
            409,
        )

        # Reactivate -> verify vehicle rejection permanently expires stale pending offers on read
        self.client.post(
            f"/api/v1/admin/fleet/drivers/{drv['id']}/review",
            json={"decision": "reactivate"},
            headers=headers_admin,
        )
        self.client.post(
            f"/api/v1/admin/fleet/vehicles/{veh['id']}/review",
            json={"decision": "reject", "reason": "Insurance lapsed"},
            headers=headers_admin,
        )
        offers_after_reject = self.client.get(
            "/api/v1/match-offers?include_expired=true", headers=headers_p
        ).json()
        self.assertEqual(offers_after_reject[0]["status"], "expired")
        self.assertEqual(
            self.client.post(
                f"/api/v1/match-offers/{offer_id}/accept", headers=headers_p
            ).status_code,
            400,
        )

        # Ownership & auth checks
        self.assertEqual(
            self.client.get(f"/api/v1/driver-trips/{trip['id']}", headers=headers_other).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                f"/api/v1/admin/fleet/vehicles/{veh['id']}/review",
                json={"decision": "approve"},
                headers=headers_other,
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(
                "/api/v1/drivers/me",
                headers={"Authorization": "Bearer invalid.jwt.token"},
            ).status_code,
            401,
        )

    def test_concurrent_multi_rider_acceptance_on_driver_published_trip(self):
        _, _, _, headers_d = self._create_user("Concurrent Fleet Driver")
        _, _, _, headers_admin = self._create_user("Concurrent Fleet Admin", role="admin")
        fut_exp = (datetime.now(timezone.utc) + timedelta(days=365)).isoformat()

        drv = self.client.post(
            "/api/v1/drivers",
            json={"license_number": "MH01-CNC-5555", "license_expiry": fut_exp},
            headers=headers_d,
        ).json()
        veh = self.client.post(
            "/api/v1/vehicles",
            json={
                "category": "Sedan",
                "make_model": "Maruti Dzire",
                "plate_number": "MH01-CNC-5555",
                "total_seat_capacity": 5,
                "passenger_seat_capacity": 4,
                "luggage_capacity": 3,
            },
            headers=headers_d,
        ).json()
        self.client.post(
            f"/api/v1/admin/fleet/drivers/{drv['id']}/review",
            json={"decision": "approve"},
            headers=headers_admin,
        )
        self.client.post(
            f"/api/v1/admin/fleet/vehicles/{veh['id']}/review",
            json={"decision": "approve"},
            headers=headers_admin,
        )

        dep = (datetime.now(timezone.utc) + timedelta(hours=5)).isoformat()
        trip = self.client.post(
            "/api/v1/driver-trips",
            json={
                "vehicle_id": veh["id"],
                "origin_location_id": "dadar",
                "destination_location_id": "airport_t2",
                "scheduled_departure_at": dep,
                "seat_capacity": 2,
            },
            headers=headers_d,
        ).json()

        contenders = []
        for idx in range(3):
            _, _, _, hdrs = self._create_user(f"Race Rider {idx}")
            req_id = self.client.post(
                "/api/v1/ride-requests",
                json={
                    "pickup_location_id": "dadar",
                    "drop_location_id": "airport_t2",
                    "departure_at": dep,
                    "seat_count": 2,
                },
                headers=hdrs,
            ).json()["id"]
            offers = self.client.post(
                "/api/v1/match-offers/run",
                json={"request_id": req_id},
                headers=hdrs,
            ).json()["offers"]
            shared_offer = next(o for o in offers if o["offer_type"] == "shared_trip")
            contenders.append((hdrs, shared_offer["id"]))

        barrier = threading.Barrier(len(contenders))

        def _accept(item):
            hdrs, off_id = item
            local_client = TestClient(app)
            barrier.wait()
            return local_client.post(f"/api/v1/match-offers/{off_id}/accept", headers=hdrs)

        with ThreadPoolExecutor(max_workers=3) as pool:
            results = list(pool.map(_accept, contenders))

        codes = sorted(r.status_code for r in results)
        self.assertEqual(codes, [201, 409, 409], f"Unexpected concurrent statuses: {codes}")

        db = self.TestingSessionLocal()
        try:
            t_row = db.query(TripModel).filter_by(id=trip["id"]).one()
            self.assertEqual(t_row.seats_booked, 2)
            self.assertEqual(
                db.query(TripBookingModel).filter_by(trip_id=trip["id"], status="confirmed").count(),
                1,
            )
            self.assertEqual(
                db.query(MatchOfferModel).filter_by(target_trip_id=trip["id"], status="accepted").count(),
                1,
            )
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main()
