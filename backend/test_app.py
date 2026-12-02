"""
Comprehensive Unit and Integration Test Suite for Rovana Backend.
Tests:
1. Spatial calculations and corridor overlap
2. Fare calculation and exact reconciliation invariant
3. Matching engine constraints (capacity, detour, time window)
4. API workflow: Request -> Matches -> Accept -> My Trips -> Cancel
5. Analytics and demo reset simulation
"""

import unittest
import sys
import os
import uuid
import tempfile
from unittest.mock import patch
from datetime import datetime, timezone, timedelta

# Add parent path to import app
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from sqlalchemy import create_engine, text, event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from backend.app.engine.geo import (
    haversine_distance,
    estimate_road_distance,
    calculate_route_overlap,
    calculate_bearing
)
from backend.app.engine.fare_calculator import (
    calculate_solo_fare,
    calculate_pooled_fare_total,
    calculate_fare_allocation
)
from backend.app.engine.matcher import (
    MatchingEngine,
    solve_optimal_sequence,
    time_str_to_minutes
)
from fastapi.testclient import TestClient
from backend.app.main import app, seed_initial_demo_data
from backend.app.database import SessionLocal, Base
from backend.app.models import (
    UserModel,
    EmailVerificationModel,
    ConfirmedTripModel,
    PassengerRequestModel,
    LocationModel,
    DriverModel,
    VehicleModel,
    RideRequestModel,
    TripModel,
    MatchOfferModel,
    TripBookingModel,
    TripStopModel,
)
from backend.app.auth_jwt import create_access_token, hash_otp_code, verify_otp_hash
from backend.app.mailer import send_verification_email as real_send_email

class TestRovanaCore(unittest.TestCase):

    def test_haversine_and_road_distance(self):
        # CSMT to BKC is approx 12-14 km direct
        csmt_lat, csmt_lon = 18.9401, 72.8347
        bkc_lat, bkc_lon = 19.0657, 72.8687
        direct = haversine_distance(csmt_lat, csmt_lon, bkc_lat, bkc_lon)
        self.assertTrue(12.0 <= direct <= 16.0, f"Unexpected direct distance: {direct}")

        road = estimate_road_distance(csmt_lat, csmt_lon, bkc_lat, bkc_lon)
        self.assertTrue(road > direct, "Road distance should include urban circuity")

    def test_route_overlap(self):
        # CSMT -> BKC vs Churchgate -> BKC (highly overlapping corridor)
        csmt = (18.9401, 72.8347)
        chg = (18.9322, 72.8264)
        bkc = (19.0657, 72.8687)

        overlap = calculate_route_overlap(csmt, bkc, chg, bkc)
        self.assertGreater(overlap, 0.50, f"Expected high corridor overlap, got {overlap}")

    def test_fare_calculation_reconciliation(self):
        """CRITICAL INVARIANT: sum of allocated fares MUST EXACTLY equal total_pooled_fare."""
        passengers = [
            {"passenger_id": "P1", "passenger_name": "Rider 1", "solo_distance_km": 14.2, "solo_duration_min": 35, "detour_km": 1.5},
            {"passenger_id": "P2", "passenger_name": "Rider 2", "solo_distance_km": 11.0, "solo_duration_min": 28, "detour_km": 2.0},
        ]
        pooled_dist = 18.5
        pooled_dur = 45

        summary = calculate_fare_allocation(passengers, pooled_dist, pooled_dur, category="Sedan")

        allocated_sum = sum(b.pooled_fare for b in summary.passenger_breakdowns)
        self.assertEqual(
            allocated_sum,
            summary.total_pooled_fare,
            f"Reconciliation error: sum={allocated_sum} != total={summary.total_pooled_fare}"
        )
        self.assertTrue(summary.allocation_reconciled)

        # Verify savings
        for b in summary.passenger_breakdowns:
            self.assertLess(b.pooled_fare, b.solo_fare, "Pooled fare must be strictly less than solo fare")
            self.assertGreater(b.savings_amount, 0)

    def test_solve_optimal_sequence_precedence(self):
        stops_input = [
            {"type": "dropoff", "passenger_id": "P1", "lat": 19.1, "lng": 72.8},
            {"type": "pickup", "passenger_id": "P1", "lat": 18.9, "lng": 72.8},
            {"type": "dropoff", "passenger_id": "P2", "lat": 19.2, "lng": 72.9},
            {"type": "pickup", "passenger_id": "P2", "lat": 19.0, "lng": 72.8},
        ]
        seq, dist = solve_optimal_sequence(stops_input)

        p1_pick = next(i for i, s in enumerate(seq) if s["passenger_id"] == "P1" and s["type"] == "pickup")
        p1_drop = next(i for i, s in enumerate(seq) if s["passenger_id"] == "P1" and s["type"] == "dropoff")
        p2_pick = next(i for i, s in enumerate(seq) if s["passenger_id"] == "P2" and s["type"] == "pickup")
        p2_drop = next(i for i, s in enumerate(seq) if s["passenger_id"] == "P2" and s["type"] == "dropoff")

        self.assertLess(p1_pick, p1_drop, "P1 pickup must occur before P1 dropoff")
        self.assertLess(p2_pick, p2_drop, "P2 pickup must occur before P2 dropoff")

    def test_matching_engine_filters(self):
        engine = MatchingEngine()
        user_req = {
            "id": "test_user",
            "pickup_location_id": "csmt",
            "drop_location_id": "bkc",
            "pickup_time": "09:30",
            "time_window_mins": 25,
            "passengers": 1,
            "max_detour_km": 4.5,
            "status": "active"
        }
        matches = engine.find_matches_for_request(user_req)
        self.assertGreater(len(matches), 0, "Should discover compatible matches along CSMT-BKC corridor")

        for m in matches:
            self.assertLessEqual(m.detour_km, user_req["max_detour_km"] + 0.1)
            self.assertGreater(m.user_savings_pct, 15.0)
            self.assertTrue(len(m.compatibility_reasons) > 0)

class TestRovanaAPI(unittest.TestCase):

    def setUp(self):
        self._client_cm = TestClient(app)
        self.client = self._client_cm.__enter__()
        self.created_emails = []
        self.created_req_ids = []
        self.created_trip_ids = []

    def tearDown(self):
        try:
            db = SessionLocal()
            try:
                if self.created_trip_ids:
                    db.query(ConfirmedTripModel).filter(ConfirmedTripModel.id.in_(self.created_trip_ids)).delete(synchronize_session=False)
                if self.created_req_ids:
                    db.query(PassengerRequestModel).filter(PassengerRequestModel.id.in_(self.created_req_ids)).delete(synchronize_session=False)
                if self.created_emails:
                    db.query(EmailVerificationModel).filter(EmailVerificationModel.email.in_(self.created_emails)).delete(synchronize_session=False)
                    db.query(UserModel).filter(UserModel.email.in_(self.created_emails)).delete(synchronize_session=False)
                db.commit()
            finally:
                db.close()
        finally:
            self._client_cm.__exit__(None, None, None)

    def _send_code_capturing_pin(self, email: str, verification_type: str = "signup"):
        captured = {}

        def _spy_send(to_email: str, code: str, verification_type: str = "signup"):
            captured["code"] = code
            return real_send_email(to_email=to_email, code=code, verification_type=verification_type)

        with (
            patch.dict(os.environ, {"ENVIRONMENT": "development", "ALLOW_DEV_CONSOLE_OTP": "true"}),
            patch("backend.app.routers.auth.send_verification_email", side_effect=_spy_send),
        ):
            resp = self.client.post("/api/v1/auth/send-code", json={
                "email": email,
                "verification_type": verification_type
            })
        return resp, captured.get("code")

    def _authenticate_test_user(self, role: str = "commuter"):
        email = f"test_{role}_{uuid.uuid4().hex[:8]}@rovana-test.local"
        self.created_emails.append(email)

        send_resp, raw_code = self._send_code_capturing_pin(email, "signup")
        self.assertEqual(send_resp.status_code, 200)
        send_data = send_resp.json()
        # Verify OTP is NEVER leaked in response
        self.assertNotIn("demo_verification_code", send_data)
        self.assertNotIn("code", send_data)
        self.assertIsNotNone(raw_code)
        self.assertEqual(len(raw_code), 6)

        # Verify OTP stored in DB is salted HMAC-SHA256 hash, NOT plaintext
        db = SessionLocal()
        try:
            rec = db.query(EmailVerificationModel).filter(
                EmailVerificationModel.email == email,
                EmailVerificationModel.is_used == False
            ).order_by(EmailVerificationModel.created_at.desc()).first()
            self.assertIsNotNone(rec)
            self.assertTrue(rec.code.startswith("hmac_sha256$"))
            self.assertNotEqual(rec.code, raw_code)
            self.assertNotIn(raw_code, rec.code)
        finally:
            db.close()

        verify_resp = self.client.post("/api/v1/auth/verify-code", json={
            "email": email,
            "code": raw_code,
            "full_name": f"Test {role.title()}"
        })
        self.assertEqual(verify_resp.status_code, 200)
        v_data = verify_resp.json()
        token = v_data["token"]
        user_id = v_data["user"]["id"]

        if role == "admin":
            db = SessionLocal()
            try:
                user = db.query(UserModel).filter(UserModel.id == user_id).first()
                user.role = "admin"
                db.commit()
            finally:
                db.close()
            token = create_access_token({"sub": user_id, "email": email, "role": "admin", "name": "Test Admin"})

        return token, user_id, email

    def test_database_integrity_pragmas_and_idempotent_seeding(self):
        db = SessionLocal()
        try:
            self.assertEqual(db.execute(text("PRAGMA foreign_keys")).scalar(), 1)
            self.assertEqual(db.execute(text("PRAGMA journal_mode")).scalar().lower(), "wal")
            self.assertEqual(db.execute(text("PRAGMA busy_timeout")).scalar(), 5000)

            before_count = db.query(ConfirmedTripModel).count()
        finally:
            db.close()

        # Calling seed repeatedly must never insert duplicate seed rows
        seed_initial_demo_data()
        db = SessionLocal()
        try:
            after_count = db.query(ConfirmedTripModel).count()
            self.assertEqual(before_count, after_count)
        finally:
            db.close()

        # Isolated temporary test database initialization safety
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_url = f"sqlite:///{os.path.join(tmpdir, 'isolated_test.db')}"
            tmp_engine = create_engine(tmp_url, connect_args={"check_same_thread": False})
            Base.metadata.create_all(bind=tmp_engine)
            with tmp_engine.connect() as conn:
                tbls = [r[0] for r in conn.execute(text("SELECT name FROM sqlite_master WHERE type='table'")).fetchall()]
                self.assertIn("users", tbls)
                self.assertIn("confirmed_trips", tbls)
            tmp_engine.dispose()

        # Unhashed OTP format must be rejected cleanly
        self.assertFalse(verify_otp_hash("123456", "123456"))

    def test_public_endpoints_remain_accessible(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertEqual(self.client.get("/api/v1/health").status_code, 200)
        loc_resp = self.client.get("/api/v1/locations")
        self.assertEqual(loc_resp.status_code, 200)
        self.assertGreaterEqual(len(loc_resp.json()), 10)
        smtp_resp = self.client.get("/api/v1/auth/smtp-status")
        self.assertEqual(smtp_resp.status_code, 200)
        self.assertNotIn("host", smtp_resp.json())
        self.assertNotIn("user_masked", smtp_resp.json())

    def test_unauthenticated_requests_rejected(self):
        protected_gets = [
            "/api/v1/auth/me",
            "/api/v1/trips",
            "/api/v1/trips/requests",
            "/api/v1/matches",
            "/api/v1/analytics/summary",
        ]
        for path in protected_gets:
            resp = self.client.get(path)
            self.assertEqual(resp.status_code, 401, f"Expected 401 for unauthenticated GET {path}")

        protected_posts = [
            ("/api/v1/trips/requests", {"pickup_location_id": "csmt", "drop_location_id": "bkc", "pickup_time": "09:30"}),
            ("/api/v1/matches/run", {}),
            ("/api/v1/matches/match_1/accept", {}),
            ("/api/v1/analytics/demo/reset", {}),
            ("/api/v1/auth/smtp-config", {"smtp_host": "evil.com", "smtp_port": 587, "smtp_user": "a", "smtp_password": "b"}),
        ]
        for path, body in protected_posts:
            resp = self.client.post(path, json=body)
            self.assertEqual(resp.status_code, 401, f"Expected 401 for unauthenticated POST {path}")

    def test_invalid_and_expired_jwt_rejected(self):
        _, user_id, email = self._authenticate_test_user("commuter")

        # 1. Tampered token
        bad_resp = self.client.get("/api/v1/auth/me", headers={"Authorization": "Bearer invalid.jwt.token"})
        self.assertEqual(bad_resp.status_code, 401)

        # 2. Expired token
        expired_token = create_access_token(
            {"sub": user_id, "email": email, "role": "commuter"},
            expires_delta=timedelta(seconds=-10)
        )
        exp_resp = self.client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired_token}"})
        self.assertEqual(exp_resp.status_code, 401)

    def test_otp_security_limits_expiration_and_reuse(self):
        email = f"otp_sec_{uuid.uuid4().hex[:8]}@rovana-test.local"
        self.created_emails.append(email)

        # 1. Request OTP & capture transient out-of-band code
        r1, real_code = self._send_code_capturing_pin(email, "login")
        self.assertEqual(r1.status_code, 200)
        self.assertNotIn("demo_verification_code", r1.json())
        self.assertIsNotNone(real_code)

        # 2. Immediate repeat triggers 429 rate limit
        with patch.dict(os.environ, {"ENVIRONMENT": "development", "ALLOW_DEV_CONSOLE_OTP": "true"}):
            r2 = self.client.post("/api/v1/auth/send-code", json={"email": email, "verification_type": "login"})
        self.assertEqual(r2.status_code, 429)

        # 3. 5 wrong attempts invalidate the code
        for i in range(5):
            wrong = self.client.post("/api/v1/auth/verify-code", json={"email": email, "code": "000000"})
            self.assertEqual(wrong.status_code, 400)

        # Even using the real captured code must fail now because attempts exceeded
        db = SessionLocal()
        try:
            rec = db.query(EmailVerificationModel).filter(EmailVerificationModel.email == email).first()
            self.assertTrue(rec.is_used)
            self.assertTrue(rec.code.startswith("hmac_sha256$"))
        finally:
            db.close()

        locked_attempt = self.client.post("/api/v1/auth/verify-code", json={"email": email, "code": real_code})
        self.assertEqual(locked_attempt.status_code, 400)

        # 4. Expired OTP fails cleanly (also stored hashed)
        exp_email = f"otp_exp_{uuid.uuid4().hex[:8]}@rovana-test.local"
        self.created_emails.append(exp_email)
        db = SessionLocal()
        try:
            db.add(EmailVerificationModel(
                id=f"ver_exp_{uuid.uuid4().hex[:6]}",
                email=exp_email,
                code=hash_otp_code("123456"),
                verification_type="login",
                expires_at=datetime.now(timezone.utc) - timedelta(minutes=1),
                attempts=0,
                max_attempts=5,
                is_used=False,
                created_at=datetime.now(timezone.utc) - timedelta(minutes=11)
            ))
            db.commit()
        finally:
            db.close()
        exp_resp = self.client.post("/api/v1/auth/verify-code", json={"email": exp_email, "code": "123456"})
        self.assertEqual(exp_resp.status_code, 400)

        # 5. Single-use invalidation: reused valid OTP fails cleanly
        reuse_email = f"otp_reuse_{uuid.uuid4().hex[:8]}@rovana-test.local"
        self.created_emails.append(reuse_email)
        r3, pin3 = self._send_code_capturing_pin(reuse_email, "login")
        self.assertEqual(r3.status_code, 200)
        ok_resp = self.client.post("/api/v1/auth/verify-code", json={"email": reuse_email, "code": pin3})
        self.assertEqual(ok_resp.status_code, 200)
        reuse_resp = self.client.post("/api/v1/auth/verify-code", json={"email": reuse_email, "code": pin3})
        self.assertEqual(reuse_resp.status_code, 400)

    def test_authenticated_workflow_and_bola_isolation(self):
        token_a, _, _ = self._authenticate_test_user("commuter")
        token_b, _, _ = self._authenticate_test_user("commuter")
        headers_a = {"Authorization": f"Bearer {token_a}"}
        headers_b = {"Authorization": f"Bearer {token_b}"}

        # 1. User A creates request
        create_resp = self.client.post(
            "/api/v1/trips/requests",
            json={
                "pickup_location_id": "dadar",
                "drop_location_id": "airport_t2",
                "pickup_time": "09:30",
                "time_window_mins": 25,
                "passengers": 1,
                "max_detour_km": 4.0,
                "luggage": "Cabin Bag"
            },
            headers=headers_a
        )
        self.assertEqual(create_resp.status_code, 201)
        req_id = create_resp.json()["id"]
        self.created_req_ids.append(req_id)

        # 2. User B cannot inspect User A's request (403 Forbidden)
        bola_req = self.client.get(f"/api/v1/trips/requests/{req_id}", headers=headers_b)
        self.assertEqual(bola_req.status_code, 403)

        # 3. User A runs matching & accepts match
        match_resp = self.client.post("/api/v1/matches/run", json={"request_id": req_id}, headers=headers_a)
        self.assertEqual(match_resp.status_code, 200)
        match_id = match_resp.json()[0]["match_id"]

        accept_resp = self.client.post(f"/api/v1/matches/{match_id}/accept", headers=headers_a)
        self.assertEqual(accept_resp.status_code, 200)
        trip_id = accept_resp.json()["id"]
        self.created_trip_ids.append(trip_id)

        # 4. User B cannot view or cancel User A's confirmed trip (403 Forbidden)
        self.assertEqual(self.client.get(f"/api/v1/trips/{trip_id}", headers=headers_b).status_code, 403)
        self.assertEqual(
            self.client.post(f"/api/v1/trips/{trip_id}/cancel", json={"reason": "Hijack"}, headers=headers_b).status_code,
            403
        )

        # 5. User A cancels own trip successfully
        cancel_resp = self.client.post(
            f"/api/v1/trips/{trip_id}/cancel",
            json={"reason": "Schedule changed"},
            headers=headers_a
        )
        self.assertEqual(cancel_resp.status_code, 200)
        self.assertEqual(cancel_resp.json()["status"], "cancelled")

    def test_admin_rbac_and_smtp_authorization(self):
        commuter_token, _, _ = self._authenticate_test_user("commuter")
        admin_token, _, _ = self._authenticate_test_user("admin")

        # Commuter blocked from admin analytics & simulation reset (403 Forbidden)
        self.assertEqual(
            self.client.get("/api/v1/analytics/summary", headers={"Authorization": f"Bearer {commuter_token}"}).status_code,
            403
        )
        self.assertEqual(
            self.client.post("/api/v1/analytics/demo/reset", headers={"Authorization": f"Bearer {commuter_token}"}).status_code,
            403
        )
        self.assertEqual(
            self.client.post(
                "/api/v1/auth/smtp-config",
                json={"smtp_host": "smtp.test", "smtp_port": 587, "smtp_user": "u", "smtp_password": "p"},
                headers={"Authorization": f"Bearer {commuter_token}"}
            ).status_code,
            403
        )

        # Admin succeeds
        summary_resp = self.client.get("/api/v1/analytics/summary", headers={"Authorization": f"Bearer {admin_token}"})
        self.assertEqual(summary_resp.status_code, 200)
        self.assertTrue(summary_resp.json()["is_simulated_data"])

        sim_resp = self.client.post("/api/v1/analytics/demo/reset", headers={"Authorization": f"Bearer {admin_token}"})
        self.assertEqual(sim_resp.status_code, 200)
        self.assertEqual(sim_resp.json()["simulation_seed"], 42)


class TestNormalizedSchemaPhase2B(unittest.TestCase):
    """Isolated verification of Day 6 Phase 2B Alembic schema, constraints, and relationships."""

    def test_alembic_normalized_schema_constraints_and_relationships(self):
        import subprocess
        from sqlalchemy.orm import sessionmaker as sa_sessionmaker

        backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__)))
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_db = os.path.join(tmpdir, "normalized_schema_test.db")
            env = dict(os.environ, DATABASE_URL="sqlite:///" + tmp_db.replace("\\", "/"))
            subprocess.run(["alembic", "upgrade", "head"], cwd=backend_dir, env=env, check=True)

            eng = create_engine("sqlite:///" + tmp_db.replace("\\", "/"))

            @event.listens_for(eng, "connect")
            def _configure_fk(dbapi_conn, _):
                cur = dbapi_conn.cursor()
                cur.execute("PRAGMA foreign_keys=ON")
                cur.execute("PRAGMA busy_timeout=5000")
                cur.close()

            try:
                with eng.connect() as conn:
                    tbls = {r[0] for r in conn.execute(text("SELECT name FROM sqlite_master WHERE type='table'")).fetchall()}
                    for required_tbl in (
                        "users", "passenger_requests", "confirmed_trips",
                        "locations", "drivers", "vehicles", "ride_requests",
                        "trips", "match_offers", "trip_bookings", "trip_stops", "alembic_version",
                    ):
                        self.assertIn(required_tbl, tbls)

                LocalSession = sa_sessionmaker(bind=eng, autoflush=False)
                s = LocalSession()
                try:
                    now = datetime.now(timezone.utc)
                    u_drv = UserModel(id="usr_drv", email="drv@test.local", full_name="Driver", role="driver")
                    u1 = UserModel(id="usr_1", email="u1@test.local", full_name="Rider One", role="commuter")
                    u2 = UserModel(id="usr_2", email="u2@test.local", full_name="Rider Two", role="commuter")
                    loc1 = LocationModel(id="dadar", code="DDR", name="Dadar", category="Station", latitude=19.0178, longitude=72.8478)
                    loc2 = LocationModel(id="bandra", code="BND", name="Bandra", category="Station", latitude=19.0544, longitude=72.8402)
                    loc3 = LocationModel(id="t2", code="BOM2", name="Airport T2", category="Airport", latitude=19.0974, longitude=72.8744)
                    s.add_all([u_drv, u1, u2, loc1, loc2, loc3])
                    s.flush()

                    drv = DriverModel(id="drv_1", user_id="usr_drv", license_number="MH02-111", status="active", verification_status="verified", verified_at=now)
                    s.add(drv)
                    s.flush()

                    # Duplicate driver for same user rejected
                    sp = s.begin_nested()
                    with self.assertRaises(IntegrityError):
                        s.add(DriverModel(id="drv_dup", user_id="usr_drv", license_number="MH02-222"))
                        s.flush()
                    sp.rollback()

                    veh = VehicleModel(id="veh_1", driver_id="drv_1", category="SUV", make_model="Ertiga", plate_number="MH02AA1111", total_seat_capacity=7, passenger_seat_capacity=6)
                    s.add(veh)
                    s.flush()

                    # Passenger seat capacity must be strictly less than total capacity
                    sp = s.begin_nested()
                    with self.assertRaises(IntegrityError):
                        s.add(VehicleModel(id="veh_bad", driver_id="drv_1", category="Sedan", make_model="Dzire", plate_number="MH02BB2222", total_seat_capacity=4, passenger_seat_capacity=4))
                        s.flush()
                    sp.rollback()

                    r1 = RideRequestModel(id="rr_1", user_id="usr_1", pickup_location_id="dadar", drop_location_id="t2", departure_at=now + timedelta(hours=1), seat_count=1)
                    r2 = RideRequestModel(id="rr_2", user_id="usr_2", pickup_location_id="bandra", drop_location_id="t2", departure_at=now + timedelta(hours=1), seat_count=2)
                    s.add_all([r1, r2])
                    s.flush()

                    # Unrelated user cannot own another user's request match offer
                    sp = s.begin_nested()
                    with self.assertRaises(IntegrityError):
                        s.add(MatchOfferModel(
                            id="mo_bad", requester_user_id="usr_2", requester_request_id="rr_1", candidate_request_id="rr_2",
                            match_score=88, overlap_pct=80.0, estimated_solo_fare_inr=300, estimated_pooled_fare_inr=190, estimated_total_fare_inr=360,
                            expires_at=now + timedelta(minutes=15),
                        ))
                        s.flush()
                    sp.rollback()

                    off = MatchOfferModel(
                        id="mo_1", requester_user_id="usr_1", requester_request_id="rr_1", candidate_request_id="rr_2",
                        proposed_vehicle_id="veh_1", status="accepted", accepted_at=now + timedelta(minutes=1),
                        match_score=90, overlap_pct=82.0, estimated_solo_fare_inr=340, estimated_pooled_fare_inr=210, estimated_total_fare_inr=390,
                        expires_at=now + timedelta(minutes=15), created_at=now,
                    )
                    trip = TripModel(
                        id="tr_1", driver_id="drv_1", vehicle_id="veh_1", origin_location_id="dadar", destination_location_id="t2",
                        status="upcoming", scheduled_departure_at=now + timedelta(hours=1), seat_capacity=6, seats_booked=3,
                    )
                    s.add_all([off, trip])
                    s.flush()

                    b1 = TripBookingModel(id="bk_1", trip_id="tr_1", user_id="usr_1", ride_request_id="rr_1", match_offer_id="mo_1", seats_allocated=1, solo_fare_inr=340, pooled_fare_inr=210)
                    b2 = TripBookingModel(id="bk_2", trip_id="tr_1", user_id="usr_2", ride_request_id="rr_2", seats_allocated=2, solo_fare_inr=260, pooled_fare_inr=180)
                    s.add_all([b1, b2])
                    s.flush()

                    # Duplicate active booking for same request blocked
                    sp = s.begin_nested()
                    with self.assertRaises(IntegrityError):
                        s.add(TripBookingModel(id="bk_dup", trip_id="tr_1", user_id="usr_1", ride_request_id="rr_1", solo_fare_inr=340, pooled_fare_inr=210))
                        s.flush()
                    sp.rollback()

                    s.add_all([
                        TripStopModel(id="s1", trip_id="tr_1", booking_id="bk_1", location_id="dadar", sequence_order=1, stop_type="pickup", location_name="Dadar", latitude=19.0178, longitude=72.8478),
                        TripStopModel(id="s2", trip_id="tr_1", booking_id="bk_2", location_id="bandra", sequence_order=2, stop_type="pickup", location_name="Bandra", latitude=19.0544, longitude=72.8402),
                        TripStopModel(id="s3", trip_id="tr_1", booking_id="bk_2", location_id="t2", sequence_order=3, stop_type="dropoff", location_name="T2", latitude=19.0974, longitude=72.8744),
                        TripStopModel(id="s4", trip_id="tr_1", booking_id="bk_1", location_id="t2", sequence_order=4, stop_type="dropoff", location_name="T2", latitude=19.0974, longitude=72.8744),
                    ])
                    s.commit()

                    # Cancel booking b2: retains historical row and permits replacement active booking
                    b2.status = "cancelled"
                    b2.cancelled_at = now + timedelta(minutes=2)
                    b2.cancellation_reason = "User cancelled"
                    trip.seats_booked -= 2
                    s.commit()

                    s.add(TripBookingModel(id="bk_2_re", trip_id="tr_1", user_id="usr_2", ride_request_id="rr_2", seats_allocated=1, solo_fare_inr=260, pooled_fare_inr=180))
                    trip.seats_booked += 1
                    s.commit()

                    s.refresh(trip)
                    self.assertEqual(len(trip.bookings), 3)
                    self.assertEqual(len(trip.stops), 4)
                finally:
                    s.close()
            finally:
                eng.dispose()


from backend.test_phase2c_matching import TestPhase2CDatabaseMatching  # noqa: E402, F401
from backend.test_phase2d_bookings import TestPhase2DBookingsAndLifecycle  # noqa: E402, F401
from backend.test_phase3c_driver_fleet import TestPhase3CDriverFleetPublishing  # noqa: E402, F401
from backend.test_phase3d_e2e import TestPhase3DEndToEndIntegration  # noqa: E402, F401
from backend.test_phase4a_admin import TestPhase4AAdminOperations  # noqa: E402, F401
from backend.test_phase4b_notifications import TestPhase4BNotifications  # noqa: E402, F401
from backend.test_phase5a_tracking import TestPhase5ATracking  # noqa: E402, F401
from backend.test_phase5b_ws_tracking import TestPhase5BWebSocketTracking  # noqa: E402, F401
from backend.test_phase5c_hardening import TestPhase5CHardening  # noqa: E402, F401
from backend.test_phase5d_diagnostics import TestPhase5DDiagnostics  # noqa: E402, F401
from backend.test_phase6c_security import TestPhase6CSecurityReadiness  # noqa: E402, F401
from backend.test_phase6d_deployment import TestPhase6DDeploymentAndPortability  # noqa: E402, F401
from backend.test_phase6e_route_progress import (  # noqa: E402, F401
    TestPhase6EIntegrationEndToEnd,
    TestPhase6ERouteProgressEngine,
)
from backend.test_phase6f_simulation_reliability import (  # noqa: E402, F401
    TestPhase6FEndToEndSimulationAndReliability,
)
from backend.test_phase7c_ci_pipeline import (  # noqa: E402, F401
    TestPhase7CCIPipelineConfiguration,
)
from backend.test_phase7c_postgres_ci import (  # noqa: E402, F401
    TestPhase7CRealPostgresCI,
)
from backend.test_phase7c8_security_fixes import (  # noqa: E402, F401
    TestPhase7C8BlockersRegression,
)
from backend.test_phase7c10_reliability_fixes import (  # noqa: E402, F401
    TestPhase7C10ReliabilityFixes,
)
from backend.test_phase7c12_gap_closure import (  # noqa: E402, F401
    TestPhase7C12GapClosure,
)
from backend.test_phase7c14_otp_email import (  # noqa: E402, F401
    TestPhase7C14OtpEmailDelivery,
)


if __name__ == "__main__":
    unittest.main()
