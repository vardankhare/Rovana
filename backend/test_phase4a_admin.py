"""
Phase 4A Comprehensive Integration & Security Test Suite:
- Admin Platform Analytics accuracy & zero-PII enforcement
- Admin Trip Management (filters, search, detail, transactional cancel propagation, unsafe state blocks)
- Admin User Management (pagination, search, masked email projection, suspend/reactivate, auth & matching eligibility)
- Admin Fleet Operations (filters, detail, vehicle status lifecycle, conflict & self-approval guards)
- Admin Booking & Match Offer Oversight (pagination, filtering, redacted projections, expired offer sync)
- Security & Authorization boundaries (401/403 RBAC, BOLA, pagination abuse, search length, no privilege escalation)
"""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import backend.app.database as app_db  # noqa: E402
from backend.app.auth_jwt import create_access_token  # noqa: E402
from backend.app.main import app  # noqa: E402
from backend.app.models import (  # noqa: E402
    EmailVerificationModel,
    MatchOfferModel,
    RideRequestModel,
    TripBookingModel,
    TripModel,
    UserModel,
)
from backend.app.routers import auth as auth_router  # noqa: E402


class TestPhase4AAdminOperations(unittest.TestCase):
    """Isolated WAL-mode SQLite Alembic DB suite for Phase 4A Admin Operations."""

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix="rovana_phase4a_test_")
        cls._db_path = os.path.join(cls._tmpdir, "phase4a_admin.db")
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
        cls._orig_auth_get_db = auth_router.get_db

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
        import backend.app.routers.admin_fleet as admin_fleet_mod
        import backend.app.routers.admin_ops as admin_ops_mod
        import backend.app.routers.bookings as bookings_mod
        import backend.app.routers.driver_trips as driver_trips_mod
        import backend.app.routers.drivers as drivers_mod
        import backend.app.routers.match_offers as match_offers_mod
        import backend.app.routers.ride_requests as ride_requests_mod
        import backend.app.routers.shared_trips as shared_trips_mod
        import backend.app.routers.vehicles as vehicles_mod

        cls._patched_modules = [
            main_mod,
            auth_router,
            ride_requests_mod,
            match_offers_mod,
            bookings_mod,
            shared_trips_mod,
            drivers_mod,
            vehicles_mod,
            admin_fleet_mod,
            admin_ops_mod,
            driver_trips_mod,
        ]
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
        self,
        email_prefix: str,
        full_name: str,
        role: str = "commuter",
        phone: str = "+919820012345",
    ):
        db = self._TestSessionLocal()
        try:
            uid = f"usr_{uuid.uuid4().hex[:10]}"
            email = f"{email_prefix}_{uid[-6:]}@phase4a.local"
            u = UserModel(
                id=uid,
                email=email,
                full_name=full_name,
                phone=phone,
                role=role,
                is_verified=True,
                is_active=True,
            )
            db.add(u)
            db.commit()
            token = create_access_token(
                {"sub": uid, "email": email, "role": role, "name": full_name}
            )
            return token, uid, email, phone
        finally:
            db.close()

    def _headers(self, token: str):
        return {"Authorization": f"Bearer {token}"}

    def _register_and_verify_driver_vehicle(
        self,
        drv_token: str,
        admin_token: str,
        license_num: str,
        plate_num: str,
        seats: tuple[int, int] = (5, 4),
    ):
        r_drv = self.client.post(
            "/api/v1/drivers",
            json={
                "license_number": license_num,
                "license_expiry": (
                    datetime.now(timezone.utc) + timedelta(days=900)
                ).isoformat(),
                "experience_years": 6,
                "home_city": "Mumbai",
                "bio": "Phase 4A test driver",
            },
            headers=self._headers(drv_token),
        )
        self.assertEqual(r_drv.status_code, 201, r_drv.text)
        drv_id = r_drv.json()["id"]

        r_veh = self.client.post(
            "/api/v1/vehicles",
            json={
                "category": "Sedan",
                "make_model": "Honda City Hybrid",
                "plate_number": plate_num,
                "color": "Silver",
                "fuel_type": "Hybrid",
                "total_seat_capacity": seats[0],
                "passenger_seat_capacity": seats[1],
                "luggage_capacity": 4,
                "wheelchair_accessible": True,
            },
            headers=self._headers(drv_token),
        )
        self.assertEqual(r_veh.status_code, 201, r_veh.text)
        veh_id = r_veh.json()["id"]

        self.assertEqual(
            self.client.post(
                f"/api/v1/admin/fleet/drivers/{drv_id}/review",
                json={"decision": "approve", "reason": "License checked"},
                headers=self._headers(admin_token),
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.post(
                f"/api/v1/admin/fleet/vehicles/{veh_id}/review",
                json={"decision": "approve", "reason": "RC verified"},
                headers=self._headers(admin_token),
            ).status_code,
            200,
        )
        return drv_id, veh_id

    def test_01_authorization_validation_and_sensitive_projections(self):
        comm_tok, comm_id, _, _ = self._create_user_with_token("comm_auth", "Neha Kulkarni")
        drv_tok, _, _, _ = self._create_user_with_token("drv_auth", "Vikram Desai", role="driver")
        adm_tok, adm_id, _, _ = self._create_user_with_token("adm_auth", "Primary Admin", role="admin")

        # 1. Unauthenticated -> 401 and Non-Admin -> 403 across all Phase 4A endpoints
        endpoints_get = [
            "/api/v1/admin/analytics",
            "/api/v1/admin/trips",
            "/api/v1/admin/users",
            "/api/v1/admin/bookings",
            "/api/v1/admin/match-offers",
            "/api/v1/admin/fleet/drivers",
            "/api/v1/admin/fleet/vehicles",
        ]
        for ep in endpoints_get:
            self.assertEqual(self.client.get(ep).status_code, 401, ep)
            self.assertEqual(
                self.client.get(ep, headers=self._headers(comm_tok)).status_code, 403, ep
            )
            self.assertEqual(
                self.client.get(ep, headers=self._headers(drv_tok)).status_code, 403, ep
            )

        endpoints_post = [
            (f"/api/v1/admin/trips/nonexistent/cancel", {"reason": "Policy test"}),
            (f"/api/v1/admin/users/{comm_id}/suspend", {"reason": "Abuse check"}),
            (f"/api/v1/admin/users/{comm_id}/reactivate", {"note": "Restore"}),
            (f"/api/v1/admin/fleet/vehicles/veh_none/status", {"status": "maintenance", "reason": "Inspection"}),
        ]
        for ep, payload in endpoints_post:
            self.assertEqual(self.client.post(ep, json=payload).status_code, 401, ep)
            self.assertEqual(
                self.client.post(ep, json=payload, headers=self._headers(comm_tok)).status_code,
                403,
                ep,
            )

        # 2. Pagination abuse & search validation
        self.assertEqual(
            self.client.get("/api/v1/admin/users?limit=0", headers=self._headers(adm_tok)).status_code,
            422,
        )
        self.assertEqual(
            self.client.get("/api/v1/admin/users?limit=101", headers=self._headers(adm_tok)).status_code,
            422,
        )
        self.assertEqual(
            self.client.get("/api/v1/admin/trips?offset=-1", headers=self._headers(adm_tok)).status_code,
            422,
        )
        self.assertEqual(
            self.client.get(
                f"/api/v1/admin/trips?q={'X' * 85}", headers=self._headers(adm_tok)
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.get(
                "/api/v1/admin/trips?status=bogus_state", headers=self._headers(adm_tok)
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.get(
                "/api/v1/admin/users?role=superuser", headers=self._headers(adm_tok)
            ).status_code,
            400,
        )

        # 3. Privilege / admin protection: no user delete endpoint; no role-change extra fields; no self-suspend
        self.assertIn(
            self.client.delete(
                f"/api/v1/admin/users/{comm_id}", headers=self._headers(adm_tok)
            ).status_code,
            (404, 405),
        )
        self.assertEqual(
            self.client.post(
                f"/api/v1/admin/users/{comm_id}/suspend",
                json={"reason": "Attempt escalate", "role": "admin"},
                headers=self._headers(adm_tok),
            ).status_code,
            422,
        )
        self.assertEqual(
            self.client.post(
                f"/api/v1/admin/users/{adm_id}/suspend",
                json={"reason": "Self suspend attempt"},
                headers=self._headers(adm_tok),
            ).status_code,
            403,
        )

    def test_02_end_to_end_admin_analytics_trip_cancellation_fleet_and_oversight(self):
        adm1_tok, _, _, _ = self._create_user_with_token("adm1", "Ops Admin One", role="admin")
        adm2_tok, _, _, _ = self._create_user_with_token("adm2", "Ops Admin Two", role="admin")
        drv1_tok, drv1_uid, drv1_email, drv1_phone = self._create_user_with_token(
            "drv1", "Suresh Patil"
        )
        drv2_tok, _, _, _ = self._create_user_with_token("drv2", "Mahesh Sawant")
        p1_tok, p1_uid, p1_email, p1_phone = self._create_user_with_token(
            "p1", "Aarav Mehta", phone="+919800011111"
        )
        p2_tok, p2_uid, p2_email, p2_phone = self._create_user_with_token(
            "p2", "Priya Joshi", phone="+919800022222"
        )

        # Approve Driver 1 + Vehicle 1
        drv1_id, veh1_id = self._register_and_verify_driver_vehicle(
            drv1_tok, adm1_tok, "MH01-P4A-1111", "MH01-P4A-9901"
        )
        # Driver 2 stays pending verification + Vehicle 2 rejected
        r_d2 = self.client.post(
            "/api/v1/drivers",
            json={"license_number": "MH02-P4A-2222", "experience_years": 2, "home_city": "Mumbai"},
            headers=self._headers(drv2_tok),
        )
        self.assertEqual(r_d2.status_code, 201)
        drv2_id = r_d2.json()["id"]
        r_v2 = self.client.post(
            "/api/v1/vehicles",
            json={
                "category": "Mini",
                "make_model": "Maruti Alto",
                "plate_number": "MH02-P4A-8802",
                "fuel_type": "CNG",
                "total_seat_capacity": 4,
                "passenger_seat_capacity": 3,
                "luggage_capacity": 1,
                "wheelchair_accessible": False,
            },
            headers=self._headers(drv2_tok),
        )
        self.assertEqual(r_v2.status_code, 201)
        veh2_id = r_v2.json()["id"]
        self.assertEqual(
            self.client.post(
                f"/api/v1/admin/fleet/vehicles/{veh2_id}/review",
                json={"decision": "reject", "reason": "Blurry RC scan"},
                headers=self._headers(adm1_tok),
            ).status_code,
            200,
        )

        # Fleet admin search, filters, detail & vehicle status management
        fleet_search = self.client.get(
            "/api/v1/admin/fleet/drivers?approval_state=approved&q=Suresh",
            headers=self._headers(adm1_tok),
        )
        self.assertEqual(fleet_search.status_code, 200)
        self.assertEqual(len(fleet_search.json()), 1)
        drv1_detail = self.client.get(
            f"/api/v1/admin/fleet/drivers/{drv1_id}", headers=self._headers(adm1_tok)
        )
        self.assertEqual(drv1_detail.status_code, 200)
        self.assertEqual(len(drv1_detail.json()["vehicles"]), 1)
        self.assertGreaterEqual(len(drv1_detail.json()["approval_logs"]), 2)

        # Set Vehicle 1 to maintenance -> back to active cleanly (since no trips yet)
        veh_maint = self.client.post(
            f"/api/v1/admin/fleet/vehicles/{veh1_id}/status",
            json={"status": "maintenance", "reason": "Scheduled brake check"},
            headers=self._headers(adm1_tok),
        )
        self.assertEqual(veh_maint.status_code, 200)
        self.assertEqual(veh_maint.json()["status"], "maintenance")
        self.assertEqual(
            self.client.post(
                f"/api/v1/admin/fleet/vehicles/{veh1_id}/status",
                json={"status": "active", "reason": "Maintenance completed"},
                headers=self._headers(adm1_tok),
            ).json()["status"],
            "active",
        )

        # Driver 1 publishes TWO upcoming trips on distinct future days
        day1_dep = (datetime.now(timezone.utc) + timedelta(days=2)).replace(
            hour=9, minute=0, second=0, microsecond=0
        )
        day2_dep = day1_dep + timedelta(days=1)

        tr1 = self.client.post(
            "/api/v1/driver-trips",
            json={
                "vehicle_id": veh1_id,
                "origin_location_id": "csmt",
                "destination_location_id": "airport_t2",
                "waypoint_location_ids": ["dadar"],
                "scheduled_departure_at": day1_dep.isoformat(),
                "seat_capacity": 4,
                "luggage_capacity_units": 3,
                "accessibility_available": True,
                "driver_notes": "Day 1 express",
            },
            headers=self._headers(drv1_tok),
        ).json()
        tr2 = self.client.post(
            "/api/v1/driver-trips",
            json={
                "vehicle_id": veh1_id,
                "origin_location_id": "dadar",
                "destination_location_id": "bkc",
                "scheduled_departure_at": day2_dep.isoformat(),
                "seat_capacity": 4,
            },
            headers=self._headers(drv1_tok),
        ).json()
        day3_dep = day2_dep + timedelta(days=1)
        tr3 = self.client.post(
            "/api/v1/driver-trips",
            json={
                "vehicle_id": veh1_id,
                "origin_location_id": "bandra_stn",
                "destination_location_id": "bkc",
                "scheduled_departure_at": day3_dep.isoformat(),
                "seat_capacity": 4,
            },
            headers=self._headers(drv1_tok),
        ).json()

        # Putting veh1 into maintenance while upcoming trips exist must return 409 Conflict
        self.assertEqual(
            self.client.post(
                f"/api/v1/admin/fleet/vehicles/{veh1_id}/status",
                json={"status": "maintenance", "reason": "Blocked by active trip"},
                headers=self._headers(adm1_tok),
            ).status_code,
            409,
        )

        # Passenger 1 & 2 match and book Trip 1
        req1 = self.client.post(
            "/api/v1/ride-requests",
            json={
                "pickup_location_id": "csmt",
                "drop_location_id": "airport_t2",
                "departure_at": day1_dep.isoformat(),
                "time_window_mins": 30,
                "seat_count": 1,
                "max_detour_km": 6.0,
                "luggage_tier": "cabin",
                "accessibility_needed": False,
            },
            headers=self._headers(p1_tok),
        ).json()
        run1 = self.client.post(
            "/api/v1/match-offers/run",
            json={"request_id": req1["id"]},
            headers=self._headers(p1_tok),
        ).json()
        off1 = next(o for o in run1["offers"] if o.get("offer_type") == "shared_trip")
        bk1 = self.client.post(
            f"/api/v1/match-offers/{off1['id']}/accept", headers=self._headers(p1_tok)
        ).json()

        req2 = self.client.post(
            "/api/v1/ride-requests",
            json={
                "pickup_location_id": "dadar",
                "drop_location_id": "airport_t2",
                "departure_at": day1_dep.isoformat(),
                "time_window_mins": 30,
                "seat_count": 2,
                "max_detour_km": 6.0,
                "luggage_tier": "cabin",
                "accessibility_needed": False,
            },
            headers=self._headers(p2_tok),
        ).json()
        run2 = self.client.post(
            "/api/v1/match-offers/run",
            json={"request_id": req2["id"]},
            headers=self._headers(p2_tok),
        ).json()
        off2 = next(o for o in run2["offers"] if o.get("offer_type") == "shared_trip")
        bk2 = self.client.post(
            f"/api/v1/match-offers/{off2['id']}/accept", headers=self._headers(p2_tok)
        ).json()

        # Create an expired offer & another pending offer for analytics coverage
        db = self._TestSessionLocal()
        try:
            req_extra = RideRequestModel(
                id="rr_p4a_exp",
                user_id=p1_uid,
                pickup_location_id="bandra_stn",
                drop_location_id="bkc",
                departure_at=day2_dep,
                time_window_mins=20,
                seat_count=1,
                status="active",
            )
            db.add(req_extra)
            db.flush()
            db.add(
                MatchOfferModel(
                    id="mo_p4a_expired",
                    requester_user_id=p1_uid,
                    requester_request_id="rr_p4a_exp",
                    target_trip_id=tr2["id"],
                    status="pending",
                    match_score=75,
                    overlap_pct=60.0,
                    estimated_solo_fare_inr=180,
                    estimated_pooled_fare_inr=115,
                    estimated_total_fare_inr=180,
                    created_at=datetime.now(timezone.utc) - timedelta(hours=2),
                    expires_at=datetime.now(timezone.utc) - timedelta(minutes=30),
                )
            )
            db.add(
                MatchOfferModel(
                    id="mo_p4a_pending",
                    requester_user_id=p1_uid,
                    requester_request_id="rr_p4a_exp",
                    target_trip_id=tr3["id"],
                    status="pending",
                    match_score=80,
                    overlap_pct=70.0,
                    estimated_solo_fare_inr=180,
                    estimated_pooled_fare_inr=115,
                    estimated_total_fare_inr=180,
                    created_at=datetime.now(timezone.utc),
                    expires_at=datetime.now(timezone.utc) + timedelta(minutes=25),
                )
            )
            db.commit()
        finally:
            db.close()

        # Verify trip filtering by date + wildcard safety
        date_str = day1_dep.date().isoformat()
        trips_filtered = self.client.get(
            f"/api/v1/admin/trips?status=upcoming&departure_date={date_str}&q=Airport",
            headers=self._headers(adm1_tok),
        )
        self.assertEqual(trips_filtered.status_code, 200)
        self.assertEqual(trips_filtered.json()["total"], 1)
        self.assertEqual(trips_filtered.json()["items"][0]["id"], tr1["id"])
        self.assertEqual(trips_filtered.json()["items"][0]["seats_booked"], 3)

        # Search wildcard '%' should be treated literally (not matching everything)
        wildcard_res = self.client.get(
            "/api/v1/admin/trips?q=%25%25%25", headers=self._headers(adm1_tok)
        )
        self.assertEqual(wildcard_res.status_code, 200)
        self.assertEqual(wildcard_res.json()["total"], 0)

        # Verify trip detail redaction (zero plates, emails, phones)
        tr1_detail = self.client.get(
            f"/api/v1/admin/trips/{tr1['id']}", headers=self._headers(adm1_tok)
        )
        self.assertEqual(tr1_detail.status_code, 200)
        self.assertEqual(len(tr1_detail.json()["bookings"]), 2)
        for secret in (
            p1_email, p2_email, drv1_email, p1_phone, p2_phone, drv1_phone, "MH01-P4A-9901"
        ):
            self.assertNotIn(secret, tr1_detail.text)

        # Admin cancels Trip 1 -> propagates to bookings, requests, offers, stops, seats_booked == 0
        cancel_tr1 = self.client.post(
            f"/api/v1/admin/trips/{tr1['id']}/cancel",
            json={"reason": "Safety corridor closure"},
            headers=self._headers(adm2_tok),
        )
        self.assertEqual(cancel_tr1.status_code, 200, cancel_tr1.text)
        c_data = cancel_tr1.json()
        self.assertEqual(c_data["status"], "cancelled")
        self.assertEqual(c_data["seats_booked"], 0)
        self.assertIn("Safety corridor closure", c_data["cancellation_reason"])
        self.assertTrue(all(b["status"] == "cancelled" for b in c_data["bookings"]))
        self.assertTrue(all(s["status"] == "cancelled" for s in c_data["stops"]))

        # Verify passengers see cancelled booking cleanly on passenger endpoints & requests
        self.assertEqual(
            self.client.get(f"/api/v1/bookings/{bk1['id']}", headers=self._headers(p1_tok)).json()["status"],
            "cancelled",
        )
        self.assertEqual(
            self.client.get(f"/api/v1/bookings/{bk2['id']}", headers=self._headers(p2_tok)).json()["status"],
            "cancelled",
        )
        self.assertEqual(
            self.client.get(f"/api/v1/ride-requests/{req1['id']}", headers=self._headers(p1_tok)).json()["status"],
            "cancelled",
        )

        # Double cancelling trip returns 409 Conflict
        self.assertEqual(
            self.client.post(
                f"/api/v1/admin/trips/{tr1['id']}/cancel",
                json={"reason": "Duplicate cancel"},
                headers=self._headers(adm2_tok),
            ).status_code,
            409,
        )

        # Driver starts Trip 2 -> In_progress trip CANNOT be cancelled by admin (409)
        self.assertEqual(
            self.client.post(
                f"/api/v1/driver-trips/{tr2['id']}/start", headers=self._headers(drv1_tok)
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.post(
                f"/api/v1/admin/trips/{tr2['id']}/cancel",
                json={"reason": "Should fail while in progress"},
                headers=self._headers(adm1_tok),
            ).status_code,
            409,
        )

        # Check Read-Only Booking & Offer Oversight + Analytics exact alignment
        bk_ov = self.client.get(
            f"/api/v1/admin/bookings?trip_id={tr1['id']}&status=cancelled",
            headers=self._headers(adm1_tok),
        )
        self.assertEqual(bk_ov.status_code, 200)
        self.assertEqual(bk_ov.json()["total"], 2)
        self.assertNotIn(p1_email, bk_ov.text)
        self.assertNotIn(p1_phone, bk_ov.text)

        off_ov = self.client.get(
            "/api/v1/admin/match-offers?include_expired=true",
            headers=self._headers(adm1_tok),
        )
        self.assertEqual(off_ov.status_code, 200)
        off_statuses = {o["status"] for o in off_ov.json()["items"]}
        self.assertIn("expired", off_statuses)
        self.assertIn("pending", off_statuses)
        self.assertIn("cancelled", off_statuses)

        # Verify authoritative DB metrics directly against SQL counts
        db = self._TestSessionLocal()
        try:
            expected_users = db.query(UserModel).count()
            expected_drivers = db.query(UserModel).join(UserModel.driver_profile).count()
            expected_trips = db.query(TripModel).count()
            expected_bookings = db.query(TripBookingModel).count()
        finally:
            db.close()

        analytics = self.client.get(
            "/api/v1/admin/analytics", headers=self._headers(adm1_tok)
        ).json()
        self.assertEqual(analytics["total_users"], expected_users)
        self.assertEqual(analytics["total_driver_profiles"], expected_drivers)
        self.assertGreaterEqual(analytics["approved_drivers"], 1)
        self.assertGreaterEqual(analytics["pending_driver_approvals"], 1)
        self.assertEqual(analytics["total_published_trips"], expected_trips)
        self.assertGreaterEqual(analytics["active_trips"], 1)
        self.assertGreaterEqual(analytics["cancelled_trips"], 1)
        self.assertEqual(analytics["total_bookings"], expected_bookings)
        self.assertGreaterEqual(analytics["cancelled_bookings"], 2)
        self.assertGreaterEqual(analytics["pending_match_offers"], 1)
        self.assertGreaterEqual(analytics["expired_match_offers"], 1)
        self.assertNotIn(p1_email, str(analytics))

    def test_03_user_pagination_suspension_auth_lockout_and_reactivation(self):
        adm_tok, _, adm_email, _ = self._create_user_with_token("adm_u", "User Admin", role="admin")
        u_tok, u_id, u_email, u_phone = self._create_user_with_token(
            "rider_susp", "Rohan Verma", phone="+919911223344"
        )
        p_other_tok, _, _, _ = self._create_user_with_token("rider_peer", "Sneha Iyer")

        # Rider creates an active ride request before suspension
        dep = (datetime.now(timezone.utc) + timedelta(days=3)).replace(
            hour=10, minute=0, second=0, microsecond=0
        )
        req_susp = self.client.post(
            "/api/v1/ride-requests",
            json={
                "pickup_location_id": "dadar",
                "drop_location_id": "airport_t2",
                "departure_at": dep.isoformat(),
                "time_window_mins": 30,
                "seat_count": 1,
                "max_detour_km": 5.0,
                "luggage_tier": "cabin",
                "accessibility_needed": False,
            },
            headers=self._headers(u_tok),
        )
        self.assertEqual(req_susp.status_code, 201)

        # User list pagination & zero sensitive field leakage
        page1 = self.client.get(
            "/api/v1/admin/users?limit=2&offset=0&q=Rohan",
            headers=self._headers(adm_tok),
        )
        self.assertEqual(page1.status_code, 200)
        body = page1.json()
        self.assertEqual(body["total"], 1)
        row = body["items"][0]
        self.assertEqual(row["id"], u_id)
        self.assertTrue(row["email_masked"].endswith("@phase4a.local"))
        self.assertIn("***", row["email_masked"])
        self.assertNotIn(u_email, page1.text)
        self.assertNotIn(u_phone, page1.text)

        # Suspend Rohan's account
        susp_res = self.client.post(
            f"/api/v1/admin/users/{u_id}/suspend",
            json={"reason": "Repeated policy abuse"},
            headers=self._headers(adm_tok),
        )
        self.assertEqual(susp_res.status_code, 200, susp_res.text)
        self.assertFalse(susp_res.json()["is_active"])
        self.assertEqual(susp_res.json()["account_status"], "suspended")

        # 1. Existing JWT is immediately rejected with 403 across auth & user endpoints
        self.assertEqual(
            self.client.get("/api/v1/auth/me", headers=self._headers(u_tok)).status_code,
            403,
        )
        self.assertEqual(
            self.client.get("/api/v1/ride-requests", headers=self._headers(u_tok)).status_code,
            403,
        )

        # 2. OTP dispatch /send-code for suspended user avoids status disclosure (generic 200, no OTP stored),
        # while /verify-code blocks login (403) without issuing a JWT
        with self._TestSessionLocal() as s:
            before_otp_count = s.query(EmailVerificationModel).filter(
                EmailVerificationModel.email == u_email
            ).count()
        with patch.dict(
            os.environ,
            {"ENVIRONMENT": "development", "ALLOW_DEV_CONSOLE_OTP": "true"},
        ):
            send_susp_res = self.client.post(
                "/api/v1/auth/send-code", json={"email": u_email, "verification_type": "login"}
            )
        self.assertEqual(send_susp_res.status_code, 200, send_susp_res.text)
        self.assertNotIn("suspend", send_susp_res.text.lower())
        with self._TestSessionLocal() as s:
            after_otp_count = s.query(EmailVerificationModel).filter(
                EmailVerificationModel.email == u_email
            ).count()
            self.assertEqual(after_otp_count, before_otp_count)
            from backend.app.auth_jwt import hash_otp_code

            s.add(
                EmailVerificationModel(
                    id=f"ver_susp_{uuid.uuid4().hex[:8]}",
                    email=u_email,
                    code=hash_otp_code("654321"),
                    verification_type="login",
                    expires_at=datetime.now(timezone.utc) + timedelta(minutes=10),
                    attempts=0,
                    max_attempts=5,
                    is_used=False,
                    delivery_status="sent",
                    created_at=datetime.now(timezone.utc),
                )
            )
            s.commit()
        verify_susp_res = self.client.post(
            "/api/v1/auth/verify-code", json={"email": u_email, "code": "654321"}
        )
        self.assertEqual(verify_susp_res.status_code, 403, verify_susp_res.text)
        self.assertNotIn("token", verify_susp_res.json())

        # 3. Suspended commuter's active request is excluded from peer matching
        req_peer = self.client.post(
            "/api/v1/ride-requests",
            json={
                "pickup_location_id": "dadar",
                "drop_location_id": "airport_t2",
                "departure_at": dep.isoformat(),
                "time_window_mins": 30,
                "seat_count": 1,
                "max_detour_km": 5.0,
                "luggage_tier": "cabin",
                "accessibility_needed": False,
            },
            headers=self._headers(p_other_tok),
        ).json()
        peer_run = self.client.post(
            "/api/v1/match-offers/run",
            json={"request_id": req_peer["id"]},
            headers=self._headers(p_other_tok),
        ).json()
        self.assertEqual(
            [o for o in peer_run["offers"] if o.get("offer_type") == "peer_request"],
            [],
        )

        # Double suspension -> 409 Conflict
        self.assertEqual(
            self.client.post(
                f"/api/v1/admin/users/{u_id}/suspend",
                json={"reason": "Again"},
                headers=self._headers(adm_tok),
            ).status_code,
            409,
        )

        # Reactivate Rohan's account -> pre-suspension token stays revoked (401),
        # while a fresh login restores access cleanly (200)
        react_res = self.client.post(
            f"/api/v1/admin/users/{u_id}/reactivate",
            json={"note": "Appeal approved"},
            headers=self._headers(adm_tok),
        )
        self.assertEqual(react_res.status_code, 200)
        self.assertTrue(react_res.json()["is_active"])
        self.assertEqual(react_res.json()["account_status"], "active")
        self.assertEqual(
            self.client.get("/api/v1/auth/me", headers=self._headers(u_tok)).status_code,
            401,
        )
        with self._TestSessionLocal() as s:
            s.add(
                EmailVerificationModel(
                    id=f"ver_react_{uuid.uuid4().hex[:8]}",
                    email=u_email,
                    code=hash_otp_code("246810"),
                    verification_type="login",
                    expires_at=datetime.now(timezone.utc) + timedelta(minutes=10),
                    attempts=0,
                    max_attempts=5,
                    is_used=False,
                    delivery_status="sent",
                    created_at=datetime.now(timezone.utc),
                )
            )
            s.commit()
        verify_react_res = self.client.post(
            "/api/v1/auth/verify-code", json={"email": u_email, "code": "246810"}
        )
        self.assertEqual(verify_react_res.status_code, 200, verify_react_res.text)
        new_u_tok = verify_react_res.json()["token"]
        self.assertEqual(
            self.client.get("/api/v1/auth/me", headers=self._headers(new_u_tok)).status_code,
            200,
        )

        # Admin account cannot be suspended even by admin (403)
        adm2_tok, adm2_id, _, _ = self._create_user_with_token("adm_sec", "Other Admin", role="admin")
        self.assertEqual(
            self.client.post(
                f"/api/v1/admin/users/{adm2_id}/suspend",
                json={"reason": "Lockout admin"},
                headers=self._headers(adm_tok),
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.get("/api/v1/auth/me", headers=self._headers(adm2_tok)).status_code,
            200,
        )


if __name__ == "__main__":
    unittest.main()
