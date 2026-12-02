"""
Isolated Temporary-Database Tests for Day 7 Phase 3C:
- Driver Profile Onboarding, Duplicate Prevention, Availability Updates & BOLA
- Vehicle Registration, Ownership Isolation, Capacity Bounds & Re-Verification on Structural Edit
- Manual Admin Approval, Rejection, Suspension, Audit Logging & Self-Approval Prevention
- Ride Publishing Eligibility, Capacity & Hub Validation, Updates with Booked Seat Guards, and Cancellation Cascade
- End-to-End Matching & Atomic Booking Acceptance Revalidation + Driver Self-Booking Prevention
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

sys.path.insert(0, os.path.abspath(os.path.dirname(__file__) + "/.."))

from backend.app.auth_jwt import create_access_token
from backend.app.database import get_db
from backend.app.main import app
from backend.app.models import TripModel, UserModel
from backend.app.services.location_service import ensure_canonical_locations


class TestPhase3CDriverFleetPublishing(unittest.TestCase):
    """Comprehensive Phase 3C backend tests using isolated WAL SQLite databases."""

    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.tmp_db_path = os.path.join(self._tmpdir.name, "phase3c_test.db")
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
        token = create_access_token(
            {"sub": uid, "email": email, "role": role, "name": full_name}
        )
        return uid, email, {"Authorization": f"Bearer {token}"}

    def _onboard_driver_and_vehicle(self, headers_drv, license_no="MH01-2026-DRV1", plate="MH01AB1234"):
        fut_exp = (datetime.now(timezone.utc) + timedelta(days=365)).isoformat()
        d_res = self.client.post(
            "/api/v1/drivers",
            json={
                "license_number": license_no,
                "license_expiry": fut_exp,
                "experience_years": 4,
                "home_city": "Mumbai",
                "bio": "Western Express corridor driver",
            },
            headers=headers_drv,
        )
        self.assertEqual(d_res.status_code, 201, d_res.text)
        drv = d_res.json()

        v_res = self.client.post(
            "/api/v1/vehicles",
            json={
                "category": "SUV",
                "make_model": "Maruti Ertiga ZXi",
                "plate_number": plate,
                "color": "White",
                "fuel_type": "CNG",
                "total_seat_capacity": 7,
                "passenger_seat_capacity": 4,
                "luggage_capacity": 4,
                "wheelchair_accessible": True,
            },
            headers=headers_drv,
        )
        self.assertEqual(v_res.status_code, 201, v_res.text)
        veh = v_res.json()
        return drv, veh

    def test_driver_profile_onboarding_duplicate_self_approval_and_rbac(self):
        # 1. Unauthenticated requests rejected
        self.assertEqual(self.client.get("/api/v1/drivers/me").status_code, 401)
        self.assertEqual(self.client.get("/api/v1/admin/fleet/drivers").status_code, 401)

        _, _, headers_comm = self._create_user("Arjun Commuter", role="commuter")
        _, _, headers_admin = self._create_user("Priya Admin", role="admin")
        _, _, headers_other_admin = self._create_user("Vikram Admin", role="admin")

        # 2. Client spoofing of protected fields rejected via extra="forbid"
        spoof_res = self.client.post(
            "/api/v1/drivers",
            json={
                "license_number": "MH02SPOOF99",
                "user_id": "someone_else",
                "verification_status": "verified",
            },
            headers=headers_comm,
        )
        self.assertEqual(spoof_res.status_code, 422)

        # 3. Valid onboarding creates pending profile bound strictly to JWT user
        fut_exp = (datetime.now(timezone.utc) + timedelta(days=300)).isoformat()
        res = self.client.post(
            "/api/v1/drivers",
            json={
                "license_number": "mh02 2026 9988",
                "license_expiry": fut_exp,
                "experience_years": 5,
            },
            headers=headers_comm,
        )
        self.assertEqual(res.status_code, 201, res.text)
        drv = res.json()
        self.assertEqual(drv["license_number"], "MH02 2026 9988")
        self.assertEqual(drv["status"], "pending_verification")
        self.assertEqual(drv["verification_status"], "pending")
        self.assertEqual(drv["approval_state"], "pending")
        self.assertFalse(drv["can_publish_rides"])
        self.assertEqual(len(drv["approval_logs"]), 1)

        # 4. Duplicate driver profile prevented (409)
        dup_res = self.client.post(
            "/api/v1/drivers",
            json={"license_number": "MH02OTHER111"},
            headers=headers_comm,
        )
        self.assertEqual(dup_res.status_code, 409)

        # 5. Unapproved driver cannot self-activate via PATCH /drivers/me (403)
        self.assertEqual(
            self.client.patch(
                "/api/v1/drivers/me",
                json={"status": "active"},
                headers=headers_comm,
            ).status_code,
            403,
        )

        # 6. Commuter cannot access admin fleet review endpoints (403)
        self.assertEqual(
            self.client.get("/api/v1/admin/fleet/drivers", headers=headers_comm).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                f"/api/v1/admin/fleet/drivers/{drv['id']}/review",
                json={"decision": "approve"},
                headers=headers_comm,
            ).status_code,
            403,
        )

        # 7. Admin self-approval strictly blocked (403)
        admin_drv_res = self.client.post(
            "/api/v1/drivers",
            json={"license_number": "MH01ADMIN01"},
            headers=headers_admin,
        )
        self.assertEqual(admin_drv_res.status_code, 201)
        admin_drv_id = admin_drv_res.json()["id"]
        self_approve = self.client.post(
            f"/api/v1/admin/fleet/drivers/{admin_drv_id}/review",
            json={"decision": "approve"},
            headers=headers_admin,
        )
        self.assertEqual(self_approve.status_code, 403)

        # 8. Different admin can approve; reject + resubmit + approve transitions work
        reject_res = self.client.post(
            f"/api/v1/admin/fleet/drivers/{drv['id']}/review",
            json={"decision": "reject", "reason": "License image clarity mismatch"},
            headers=headers_other_admin,
        )
        self.assertEqual(reject_res.status_code, 200)
        self.assertEqual(reject_res.json()["approval_state"], "rejected")

        resubmit_res = self.client.patch(
            "/api/v1/drivers/me",
            json={"experience_years": 6, "resubmit_for_review": True},
            headers=headers_comm,
        )
        self.assertEqual(resubmit_res.status_code, 200)
        self.assertEqual(resubmit_res.json()["approval_state"], "pending")

        approve_res = self.client.post(
            f"/api/v1/admin/fleet/drivers/{drv['id']}/review",
            json={"decision": "approve", "reason": "Manual verification complete"},
            headers=headers_admin,
        )
        self.assertEqual(approve_res.status_code, 200)
        self.assertEqual(approve_res.json()["approval_state"], "approved")
        self.assertTrue(len(approve_res.json()["approval_logs"]) >= 4)

        # Verified driver can toggle inactive / active availability safely
        inact = self.client.patch(
            "/api/v1/drivers/me",
            json={"status": "inactive"},
            headers=headers_comm,
        )
        self.assertEqual(inact.status_code, 200)
        self.assertEqual(inact.json()["approval_state"], "inactive")
        self.assertFalse(inact.json()["can_publish_rides"])

    def test_vehicle_registration_ownership_capacity_and_reverification(self):
        _, _, headers_d1 = self._create_user("Driver One")
        _, _, headers_d2 = self._create_user("Driver Two")
        _, _, headers_admin = self._create_user("Fleet Admin", role="admin")

        drv1, veh1 = self._onboard_driver_and_vehicle(
            headers_d1, license_no="MH01DRV111", plate="MH01CAR1111"
        )
        self._onboard_driver_and_vehicle(
            headers_d2, license_no="MH01DRV222", plate="MH01CAR2222"
        )

        # Initial vehicle is strictly pending & ineligible
        self.assertEqual(veh1["verification_status"], "pending")
        self.assertFalse(veh1["is_eligible_for_trips"])

        # Driver Two cannot inspect or modify Driver One's vehicle (403 BOLA)
        self.assertEqual(
            self.client.get(f"/api/v1/vehicles/{veh1['id']}", headers=headers_d2).status_code,
            403,
        )
        self.assertEqual(
            self.client.patch(
                f"/api/v1/vehicles/{veh1['id']}",
                json={"color": "Black"},
                headers=headers_d2,
            ).status_code,
            403,
        )

        # Invalid passenger capacity >= total seat capacity rejected (422)
        bad_veh = self.client.post(
            "/api/v1/vehicles",
            json={
                "category": "Sedan",
                "make_model": "Tata Tigor EV",
                "plate_number": "MH01BAD999",
                "total_seat_capacity": 4,
                "passenger_seat_capacity": 4,
            },
            headers=headers_d1,
        )
        self.assertEqual(bad_veh.status_code, 422)

        # Admin approves driver + vehicle
        self.assertEqual(
            self.client.post(
                f"/api/v1/admin/fleet/drivers/{drv1['id']}/review",
                json={"decision": "approve"},
                headers=headers_admin,
            ).status_code,
            200,
        )
        v_app = self.client.post(
            f"/api/v1/admin/fleet/vehicles/{veh1['id']}/review",
            json={"decision": "approve", "reason": "RC validated"},
            headers=headers_admin,
        )
        self.assertEqual(v_app.status_code, 200)
        self.assertEqual(v_app.json()["verification_status"], "verified")

        # Structural edit resets verification back to pending (never silently stays verified)
        edit_res = self.client.patch(
            f"/api/v1/vehicles/{veh1['id']}",
            json={"passenger_seat_capacity": 5},
            headers=headers_d1,
        )
        self.assertEqual(edit_res.status_code, 200)
        self.assertEqual(edit_res.json()["verification_status"], "pending")
        self.assertFalse(edit_res.json()["is_eligible_for_trips"])

    def test_trip_publishing_matching_booking_self_booking_and_suspension_guards(self):
        uid_d, _, headers_d = self._create_user("Suresh Driver")
        _, _, headers_other_d = self._create_user("Other Driver")
        uid_p, _, headers_p = self._create_user("Meera Passenger")
        _, _, headers_admin = self._create_user("Chief Admin", role="admin")

        drv, veh = self._onboard_driver_and_vehicle(
            headers_d, license_no="MH01PUB111", plate="MH01PUB1111"
        )
        self._onboard_driver_and_vehicle(
            headers_other_d, license_no="MH01PUB222", plate="MH01PUB2222"
        )

        dep = (datetime.now(timezone.utc) + timedelta(hours=3)).isoformat()

        # 1. Pending driver & unverified vehicle CANNOT publish trip (403)
        self.assertEqual(
            self.client.post(
                "/api/v1/driver-trips",
                json={
                    "vehicle_id": veh["id"],
                    "origin_location_id": "csmt",
                    "destination_location_id": "airport_t2",
                    "scheduled_departure_at": dep,
                    "seat_capacity": 3,
                },
                headers=headers_d,
            ).status_code,
            403,
        )

        # Approve driver only -> vehicle still unverified -> publish blocked (409)
        self.client.post(
            f"/api/v1/admin/fleet/drivers/{drv['id']}/review",
            json={"decision": "approve"},
            headers=headers_admin,
        )
        self.assertEqual(
            self.client.post(
                "/api/v1/driver-trips",
                json={
                    "vehicle_id": veh["id"],
                    "origin_location_id": "csmt",
                    "destination_location_id": "airport_t2",
                    "scheduled_departure_at": dep,
                    "seat_capacity": 3,
                },
                headers=headers_d,
            ).status_code,
            409,
        )

        # Passenger creates ride request -> unapproved/unpublished fleet produces zero open-trip matches
        req_res = self.client.post(
            "/api/v1/ride-requests",
            json={
                "pickup_location_id": "csmt",
                "drop_location_id": "airport_t2",
                "departure_at": dep,
                "time_window_mins": 30,
                "seat_count": 2,
                "max_detour_km": 6.0,
                "luggage_tier": "cabin",
                "accessibility_needed": True,
            },
            headers=headers_p,
        )
        self.assertEqual(req_res.status_code, 201)
        req_id = req_res.json()["id"]

        # Approve vehicle -> now eligible!
        self.client.post(
            f"/api/v1/admin/fleet/vehicles/{veh['id']}/review",
            json={"decision": "approve"},
            headers=headers_admin,
        )

        # Exceeding vehicle passenger capacity (4) rejected (422)
        over_cap = self.client.post(
            "/api/v1/driver-trips",
            json={
                "vehicle_id": veh["id"],
                "origin_location_id": "csmt",
                "destination_location_id": "airport_t2",
                "scheduled_departure_at": dep,
                "seat_capacity": 5,
            },
            headers=headers_d,
        )
        self.assertEqual(over_cap.status_code, 422)

        # Valid publish with intermediate hub waypoint succeeds (201)
        pub_res = self.client.post(
            "/api/v1/driver-trips",
            json={
                "vehicle_id": veh["id"],
                "origin_location_id": "csmt",
                "destination_location_id": "airport_t2",
                "waypoint_location_ids": ["dadar"],
                "scheduled_departure_at": dep,
                "seat_capacity": 3,
                "luggage_capacity_units": 3,
                "accessibility_available": True,
                "driver_notes": "Expressway corridor via Dadar",
            },
            headers=headers_d,
        )
        self.assertEqual(pub_res.status_code, 201, pub_res.text)
        trip = pub_res.json()
        self.assertEqual(trip["seat_capacity"], 3)
        self.assertEqual(len(trip["stops"]), 3)
        self.assertTrue(all(st["stop_type"] == "waypoint" for st in trip["stops"]))

        # Ownership BOLA on published trips: other driver cannot view/update/cancel (403)
        self.assertEqual(
            self.client.get(f"/api/v1/driver-trips/{trip['id']}", headers=headers_other_d).status_code,
            403,
        )
        self.assertEqual(
            self.client.patch(
                f"/api/v1/driver-trips/{trip['id']}",
                json={"seat_capacity": 2},
                headers=headers_other_d,
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                f"/api/v1/driver-trips/{trip['id']}/cancel",
                json={"reason": "Unauthorized"},
                headers=headers_other_d,
            ).status_code,
            403,
        )

        # Driver matching own request NEVER matches their own published trip
        drv_own_req = self.client.post(
            "/api/v1/ride-requests",
            json={
                "pickup_location_id": "csmt",
                "drop_location_id": "airport_t2",
                "departure_at": dep,
                "seat_count": 1,
            },
            headers=headers_d,
        )
        self.assertEqual(drv_own_req.status_code, 201)
        drv_run = self.client.post(
            "/api/v1/match-offers/run",
            json={"request_id": drv_own_req.json()["id"]},
            headers=headers_d,
        )
        self.assertEqual(drv_run.status_code, 200)
        # Only passenger Meera's peer request could appear, NEVER driver's own Trip
        self.assertFalse(
            any(o["offer_type"] == "shared_trip" for o in drv_run.json()["offers"])
        )

        # Passenger runs matching -> finds published driver trip!
        p_run = self.client.post(
            "/api/v1/match-offers/run",
            json={"request_id": req_id},
            headers=headers_p,
        )
        self.assertEqual(p_run.status_code, 200, p_run.text)
        trip_offers = [o for o in p_run.json()["offers"] if o["offer_type"] == "shared_trip"]
        self.assertEqual(len(trip_offers), 1)
        offer_id = trip_offers[0]["id"]

        # Suspending driver AFTER match offer creation blocks stale offer acceptance cleanly (409)
        self.assertEqual(
            self.client.post(
                f"/api/v1/admin/fleet/drivers/{drv['id']}/review",
                json={"decision": "suspend", "reason": "Temporary safety review"},
                headers=headers_admin,
            ).status_code,
            200,
        )
        stale_acc = self.client.post(
            f"/api/v1/match-offers/{offer_id}/accept",
            headers=headers_p,
        )
        self.assertEqual(stale_acc.status_code, 409)

        # Reactivating driver restores eligibility -> passenger accepts atomically (201)
        self.assertEqual(
            self.client.post(
                f"/api/v1/admin/fleet/drivers/{drv['id']}/review",
                json={"decision": "reactivate", "reason": "Cleared"},
                headers=headers_admin,
            ).status_code,
            200,
        )
        acc_res = self.client.post(
            f"/api/v1/match-offers/{offer_id}/accept",
            headers=headers_p,
        )
        self.assertEqual(acc_res.status_code, 201, acc_res.text)
        bkg = acc_res.json()
        self.assertEqual(bkg["seats_allocated"], 2)
        self.assertEqual(bkg["trip"]["seats_booked"], 2)
        # Privacy check: driver license & vehicle plate absent from commuter booking response
        raw_text = acc_res.text
        self.assertNotIn("MH01PUB111", raw_text)
        self.assertNotIn("MH01PUB1111", raw_text)

        # Driver view shows anonymized passenger booking (no email/phone/user_id)
        d_trip_detail = self.client.get(
            f"/api/v1/driver-trips/{trip['id']}",
            headers=headers_d,
        )
        self.assertEqual(d_trip_detail.status_code, 200)
        d_json = d_trip_detail.json()
        self.assertEqual(d_json["seats_booked"], 2)
        self.assertEqual(len(d_json["passengers"]), 1)
        self.assertNotIn(uid_p, d_trip_detail.text)
        self.assertNotIn("+91", d_trip_detail.text)

        # Unsafe driver updates blocked while seats_booked == 2:
        # 1) Shrinking capacity below seats_booked (409)
        self.assertEqual(
            self.client.patch(
                f"/api/v1/driver-trips/{trip['id']}",
                json={"seat_capacity": 1},
                headers=headers_d,
            ).status_code,
            409,
        )
        # 2) Shifting departure/route when booked (409)
        self.assertEqual(
            self.client.patch(
                f"/api/v1/driver-trips/{trip['id']}",
                json={"origin_location_id": "bkc"},
                headers=headers_d,
            ).status_code,
            409,
        )
        # 3) Disabling wheelchair accessibility needed by booked rider (409)
        self.assertEqual(
            self.client.patch(
                f"/api/v1/driver-trips/{trip['id']}",
                json={"accessibility_available": False},
                headers=headers_d,
            ).status_code,
            409,
        )

        # Driver cancels upcoming trip -> cascades booking & preserves history safely
        cancel_res = self.client.post(
            f"/api/v1/driver-trips/{trip['id']}/cancel",
            json={"reason": "Vehicle flat tire"},
            headers=headers_d,
        )
        self.assertEqual(cancel_res.status_code, 200)
        self.assertEqual(cancel_res.json()["status"], "cancelled")
        self.assertEqual(cancel_res.json()["seats_booked"], 0)

        # Passenger booking history preserved cleanly as cancelled
        p_bkg = self.client.get(f"/api/v1/bookings/{bkg['id']}", headers=headers_p)
        self.assertEqual(p_bkg.status_code, 200)
        self.assertEqual(p_bkg.json()["status"], "cancelled")
        self.assertIn("Vehicle flat tire", p_bkg.json()["cancellation_reason"])

        # Illegal backward update / double cancel rejected (409)
        self.assertEqual(
            self.client.post(
                f"/api/v1/driver-trips/{trip['id']}/cancel",
                json={"reason": "Retry"},
                headers=headers_d,
            ).status_code,
            409,
        )
        self.assertEqual(
            self.client.patch(
                f"/api/v1/driver-trips/{trip['id']}",
                json={"driver_notes": "Late edit"},
                headers=headers_d,
            ).status_code,
            409,
        )

    def test_trip_start_complete_blocks_subsequent_cancellation(self):
        _, _, headers_d = self._create_user("StartStop Driver")
        _, _, headers_admin = self._create_user("Lifecycle Admin", role="admin")
        drv, veh = self._onboard_driver_and_vehicle(
            headers_d, license_no="MH01LCY111", plate="MH01LCY1111"
        )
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
        dep = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
        pub = self.client.post(
            "/api/v1/driver-trips",
            json={
                "vehicle_id": veh["id"],
                "origin_location_id": "dadar",
                "destination_location_id": "airport_t2",
                "scheduled_departure_at": dep,
                "seat_capacity": 3,
            },
            headers=headers_d,
        )
        self.assertEqual(pub.status_code, 201)
        tid = pub.json()["id"]

        # Start trip -> in_progress -> update/cancel blocked (409)
        st = self.client.post(f"/api/v1/driver-trips/{tid}/start", headers=headers_d)
        self.assertEqual(st.status_code, 200)
        self.assertEqual(st.json()["status"], "in_progress")
        self.assertEqual(
            self.client.post(
                f"/api/v1/driver-trips/{tid}/cancel",
                json={"reason": "Mid trip"},
                headers=headers_d,
            ).status_code,
            409,
        )

        # Complete trip -> increments driver total_trips
        comp = self.client.post(f"/api/v1/driver-trips/{tid}/complete", headers=headers_d)
        self.assertEqual(comp.status_code, 200)
        self.assertEqual(comp.json()["status"], "completed")
        me = self.client.get("/api/v1/drivers/me", headers=headers_d).json()
        self.assertEqual(me["total_trips"], 1)


if __name__ == "__main__":
    unittest.main()
