"""
Phase 7C-12 Regression Test Suite for Final Critical Gap Closure:
1. Server-side JWT session revocation (`POST /api/v1/auth/logout`, `token_version` check across REST & WS,
   and permanent pre-suspension token invalidation even after reactivation).
2. Strict operational driver & vehicle verification + non-expired license gates across matching, publishing,
   admin approval, offer acceptance, and trip start.
3. Persistent trip safety / emergency reporting (`POST/GET /shared-trips/{id}/emergency`, admin oversight &
   acknowledgement) notifying active administrators without fabricating external emergency dispatch.
"""

from datetime import datetime, timedelta, timezone
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from starlette.websockets import WebSocketDisconnect

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
os.environ.setdefault(
    "JWT_SECRET_KEY",
    "test_only_64_char_secret_key_for_isolated_test_suite_0123456789abcdef",
)

import backend.app.database as app_db  # noqa: E402
import backend.app.main as main_mod  # noqa: E402
from backend.app.auth_jwt import create_access_token, decode_access_token  # noqa: E402
from backend.app.models import (  # noqa: E402
    DriverModel,
    EmailVerificationModel,
    MatchOfferModel,
    NotificationModel,
    RideRequestModel,
    TripBookingModel,
    TripModel,
    TripSafetyIncidentModel,
    UserModel,
    VehicleModel,
)
from backend.app.auth_jwt import hash_otp_code  # noqa: E402
from backend.app.schemas_phase5b import WS_CLOSE_UNAUTHORIZED  # noqa: E402


class TestPhase7C12GapClosure(unittest.TestCase):
    """Isolated WAL SQLite regression tests for Phase 7C-12."""

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix="rovana_phase7c12_test_")
        cls._db_path = os.path.join(cls._tmpdir, "phase7c12.db")
        cls._db_url = "sqlite:///" + cls._db_path.replace("\\", "/")

        backend_dir = os.path.abspath(os.path.dirname(__file__))
        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=backend_dir,
            env=dict(os.environ, DATABASE_URL=cls._db_url),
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

    def _create_user(self, label: str, *, role: str = "commuter") -> tuple[str, str, str]:
        uid = f"usr_{uuid.uuid4().hex[:10]}"
        email = f"{uid}@phase7c12.local"
        with self._TestSessionLocal() as db:
            db.add(
                UserModel(
                    id=uid,
                    email=email,
                    full_name=label,
                    role=role,
                    is_verified=True,
                    is_active=True,
                    token_version=1,
                    created_at=datetime.now(timezone.utc),
                )
            )
            db.commit()
        token = create_access_token({"sub": uid, "email": email, "role": role, "name": label, "tv": 1})
        return uid, email, token

    def _clean_rows(self):
        with self._TestSessionLocal() as db:
            db.query(TripSafetyIncidentModel).delete()
            db.query(NotificationModel).delete()
            db.query(TripBookingModel).delete()
            db.query(MatchOfferModel).delete()
            db.query(TripModel).delete()
            db.query(RideRequestModel).delete()
            db.query(VehicleModel).delete()
            db.query(DriverModel).delete()
            db.commit()

    # ------------------------------------------------------------------
    # 1. Server-side JWT Session Revocation / Logout & Suspension
    # ------------------------------------------------------------------
    def test_01_jwt_logout_revocation_and_suspension_token_invalidation(self):
        self._clean_rows()
        uid, email, old_token = self._create_user("Session User")
        _, _, adm_token = self._create_user("Session Admin", role="admin")
        old_hdrs = {"Authorization": f"Bearer {old_token}"}
        adm_hdrs = {"Authorization": f"Bearer {adm_token}"}

        # Sanity check: issued token contains tv/jti and authenticates
        claims = decode_access_token(old_token)
        self.assertEqual(claims.get("tv"), 1)
        self.assertTrue(claims.get("jti"))
        self.assertEqual(self.client.get("/api/v1/auth/me", headers=old_hdrs).status_code, 200)

        # Logout invalidates server-side session version immediately
        out_res = self.client.post("/api/v1/auth/logout", headers=old_hdrs)
        self.assertEqual(out_res.status_code, 200, out_res.text)
        self.assertTrue(out_res.json()["success"])

        # Reusing logged-out token fails 401 on REST AND on WebSocket handshake
        self.assertEqual(self.client.get("/api/v1/auth/me", headers=old_hdrs).status_code, 401)
        self.assertEqual(self.client.post("/api/v1/auth/logout", headers=old_hdrs).status_code, 401)
        with self.client.websocket_connect("/api/v1/trips/tr_any/tracking/ws") as ws:
            ws.send_json({"type": "auth", "token": old_token})
            err = ws.receive_json()
            self.assertEqual(err["type"], "error")
            with self.assertRaises(WebSocketDisconnect) as d_ctx:
                ws.receive_json()
            self.assertEqual(d_ctx.exception.code, WS_CLOSE_UNAUTHORIZED)

        # Re-login via OTP issues fresh JWT with incremented token_version=2 that succeeds
        now = datetime.now(timezone.utc)
        with self._TestSessionLocal() as db:
            db.add(
                EmailVerificationModel(
                    id=f"ver_{uuid.uuid4().hex[:8]}",
                    email=email,
                    code=hash_otp_code("246810"),
                    verification_type="login",
                    expires_at=now + timedelta(minutes=10),
                    attempts=0,
                    max_attempts=5,
                    is_used=False,
                    delivery_status="sent",
                    created_at=now,
                )
            )
            db.commit()

        ver_res = self.client.post(
            "/api/v1/auth/verify-code", json={"email": email, "code": "246810"}
        )
        self.assertEqual(ver_res.status_code, 200, ver_res.text)
        fresh_token = ver_res.json()["token"]
        self.assertEqual(decode_access_token(fresh_token).get("tv"), 2)
        fresh_hdrs = {"Authorization": f"Bearer {fresh_token}"}
        self.assertEqual(self.client.get("/api/v1/auth/me", headers=fresh_hdrs).status_code, 200)

        # Suspending user blocks token immediately (403) AND permanently revokes pre-suspension token
        # even if the account is later reactivated (401)!
        susp = self.client.post(
            f"/api/v1/admin/users/{uid}/suspend",
            json={"reason": "Security policy violation"},
            headers=adm_hdrs,
        )
        self.assertEqual(susp.status_code, 200, susp.text)
        self.assertEqual(self.client.get("/api/v1/auth/me", headers=fresh_hdrs).status_code, 403)

        react = self.client.post(
            f"/api/v1/admin/users/{uid}/reactivate",
            json={"note": "Reviewed cleanly"},
            headers=adm_hdrs,
        )
        self.assertEqual(react.status_code, 200, react.text)
        self.assertEqual(self.client.get("/api/v1/auth/me", headers=fresh_hdrs).status_code, 401)

    # ------------------------------------------------------------------
    # 2. Driver & Vehicle Verification + License Expiry Enforcement
    # ------------------------------------------------------------------
    def test_02_driver_vehicle_verification_and_license_expiry_gates(self):
        self._clean_rows()
        drv_uid, _, drv_tok = self._create_user("Pending Driver", role="driver")
        _, _, adm_tok = self._create_user("Fleet Admin", role="admin")
        _, _, r1_tok = self._create_user("Commuter One")
        _, _, r2_tok = self._create_user("Commuter Two")
        drv_hdr = {"Authorization": f"Bearer {drv_tok}"}
        adm_hdr = {"Authorization": f"Bearer {adm_tok}"}
        r1_hdr = {"Authorization": f"Bearer {r1_tok}"}
        r2_hdr = {"Authorization": f"Bearer {r2_tok}"}

        fut_exp = (datetime.now(timezone.utc) + timedelta(days=90)).isoformat()
        # Register driver + vehicle (both start pending verification)
        d_res = self.client.post(
            "/api/v1/drivers",
            json={
                "license_number": "MH02-GATE-1010",
                "license_expiry": fut_exp,
                "experience_years": 4,
                "home_city": "Mumbai",
            },
            headers=drv_hdr,
        )
        self.assertEqual(d_res.status_code, 201, d_res.text)
        drv_id = d_res.json()["id"]

        v_res = self.client.post(
            "/api/v1/vehicles",
            json={
                "category": "Sedan",
                "make_model": "Honda City",
                "plate_number": "MH02GT1010",
                "total_seat_capacity": 5,
                "passenger_seat_capacity": 4,
            },
            headers=drv_hdr,
        )
        self.assertEqual(v_res.status_code, 201, v_res.text)
        veh_id = v_res.json()["id"]

        dep = (datetime.now(timezone.utc) + timedelta(hours=3)).isoformat()
        # Unverified driver/vehicle cannot publish trip (403)
        self.assertEqual(
            self.client.post(
                "/api/v1/driver-trips",
                json={
                    "vehicle_id": veh_id,
                    "origin_location_id": "dadar",
                    "destination_location_id": "airport_t2",
                    "scheduled_departure_at": dep,
                    "seat_capacity": 3,
                },
                headers=drv_hdr,
            ).status_code,
            403,
        )

        # While only unverified vehicles exist, peer matching must NOT produce offers using them
        req1 = self.client.post(
            "/api/v1/ride-requests",
            json={"pickup_location_id": "dadar", "drop_location_id": "airport_t2", "departure_at": dep},
            headers=r1_hdr,
        ).json()["id"]
        self.client.post(
            "/api/v1/ride-requests",
            json={"pickup_location_id": "bandra_stn", "drop_location_id": "airport_t2", "departure_at": dep},
            headers=r2_hdr,
        )
        run_unverified = self.client.post(
            "/api/v1/match-offers/run", json={"request_id": req1}, headers=r1_hdr
        ).json()
        self.assertEqual(run_unverified["offers_count"], 0)

        # Even in empty fleet, production mode must refuse unassigned fallback offers
        with patch.dict(os.environ, {"ENVIRONMENT": "production"}):
            with self._TestSessionLocal() as db:
                db.query(VehicleModel).delete()
                db.commit()
            run_empty_prod = self.client.post(
                "/api/v1/match-offers/run", json={"request_id": req1}, headers=r1_hdr
            ).json()
            self.assertEqual(run_empty_prod["offers_count"], 0)

        # Re-insert vehicle, force driver license expired -> admin approval blocked (400)!
        now = datetime.now(timezone.utc)
        with self._TestSessionLocal() as db:
            db.add(
                VehicleModel(
                    id=veh_id,
                    driver_id=drv_id,
                    category="Sedan",
                    make_model="Honda City",
                    plate_number="MH02GT1010",
                    total_seat_capacity=5,
                    passenger_seat_capacity=4,
                    luggage_capacity=3,
                    status="active",
                    verification_status="pending",
                    created_at=now,
                    updated_at=now,
                )
            )
            db.query(DriverModel).filter_by(id=drv_id).update(
                {"license_expiry": now - timedelta(days=1)}
            )
            db.commit()

        bad_app = self.client.post(
            f"/api/v1/admin/fleet/drivers/{drv_id}/review",
            json={"decision": "approve", "reason": "Manual check"},
            headers=adm_hdr,
        )
        self.assertEqual(bad_app.status_code, 400, bad_app.text)

        # Restore valid future license -> admin approves driver & vehicle -> matching & publishing work
        with self._TestSessionLocal() as db:
            db.query(DriverModel).filter_by(id=drv_id).update(
                {"license_expiry": now + timedelta(days=90)}
            )
            db.commit()
        self.assertEqual(
            self.client.post(
                f"/api/v1/admin/fleet/drivers/{drv_id}/review",
                json={"decision": "approve"},
                headers=adm_hdr,
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.post(
                f"/api/v1/admin/fleet/vehicles/{veh_id}/review",
                json={"decision": "approve"},
                headers=adm_hdr,
            ).status_code,
            200,
        )

        pub_ok = self.client.post(
            "/api/v1/driver-trips",
            json={
                "vehicle_id": veh_id,
                "origin_location_id": "dadar",
                "destination_location_id": "airport_t2",
                "scheduled_departure_at": dep,
                "seat_capacity": 3,
            },
            headers=drv_hdr,
        )
        self.assertEqual(pub_ok.status_code, 201, pub_ok.text)
        trip_id = pub_ok.json()["id"]

        # If previously verified driver's license later expires, publishing/starting & matching are blocked!
        with self._TestSessionLocal() as db:
            db.query(DriverModel).filter_by(id=drv_id).update(
                {"license_expiry": now - timedelta(hours=1)}
            )
            db.commit()
        self.assertEqual(
            self.client.post(f"/api/v1/driver-trips/{trip_id}/start", headers=drv_hdr).status_code,
            403,
        )
        run_expired = self.client.post(
            "/api/v1/match-offers/run", json={"request_id": req1}, headers=r1_hdr
        ).json()
        self.assertEqual(run_expired["offers_count"], 0)

    # ------------------------------------------------------------------
    # 3. Authenticated Trip Emergency / Safety Incident Reporting
    # ------------------------------------------------------------------
    def test_03_trip_emergency_safety_reporting_and_admin_ack(self):
        self._clean_rows()
        drv_uid, _, drv_tok = self._create_user("Safety Driver", role="driver")
        adm_uid, _, adm_tok = self._create_user("Safety Admin", role="admin")
        pax_uid, _, pax_tok = self._create_user("Safety Passenger")
        out_uid, _, out_tok = self._create_user("Outsider User")
        drv_hdr = {"Authorization": f"Bearer {drv_tok}"}
        adm_hdr = {"Authorization": f"Bearer {adm_tok}"}
        pax_hdr = {"Authorization": f"Bearer {pax_tok}"}
        out_hdr = {"Authorization": f"Bearer {out_tok}"}

        now = datetime.now(timezone.utc)
        drv_id = f"drv_saf_{uuid.uuid4().hex[:6]}"
        veh_id = f"veh_saf_{uuid.uuid4().hex[:6]}"
        trip_id = f"tr_saf_{uuid.uuid4().hex[:6]}"
        bk_id = f"bk_saf_{uuid.uuid4().hex[:6]}"
        with self._TestSessionLocal() as db:
            db.add(
                DriverModel(
                    id=drv_id,
                    user_id=drv_uid,
                    license_number=f"MH02-SAF-{uuid.uuid4().hex[:6].upper()}",
                    license_expiry=now + timedelta(days=90),
                    status="active",
                    verification_status="verified",
                    verified_at=now,
                )
            )
            db.add(
                VehicleModel(
                    id=veh_id,
                    driver_id=drv_id,
                    category="Sedan",
                    make_model="Swift Dzire",
                    plate_number=f"MH02{uuid.uuid4().hex[:4].upper()}",
                    total_seat_capacity=5,
                    passenger_seat_capacity=4,
                    luggage_capacity=3,
                    status="active",
                    verification_status="verified",
                    verified_at=now,
                )
            )
            db.add(
                TripModel(
                    id=trip_id,
                    driver_id=drv_id,
                    vehicle_id=veh_id,
                    origin_location_id="dadar",
                    destination_location_id="airport_t2",
                    status="in_progress",
                    scheduled_departure_at=now - timedelta(minutes=10),
                    started_at=now - timedelta(minutes=8),
                    seat_capacity=4,
                    seats_booked=1,
                )
            )
            db.add(
                TripBookingModel(
                    id=bk_id,
                    trip_id=trip_id,
                    user_id=pax_uid,
                    status="boarded",
                    seats_allocated=1,
                    solo_fare_inr=300,
                    pooled_fare_inr=200,
                )
            )
            db.commit()

        # Unauthenticated rejected (401) and non-participant outsider rejected (403)
        self.assertEqual(
            self.client.post(
                f"/api/v1/shared-trips/{trip_id}/emergency",
                json={"incident_type": "sos_emergency", "severity": "critical", "description": "Need admin help"},
            ).status_code,
            401,
        )
        self.assertEqual(
            self.client.post(
                f"/api/v1/shared-trips/{trip_id}/emergency",
                json={"incident_type": "sos_emergency", "severity": "critical", "description": "Unauthorized caller"},
                headers=out_hdr,
            ).status_code,
            403,
        )

        # Active boarded passenger reports critical SOS with coordinates -> 201 Created
        sos_res = self.client.post(
            f"/api/v1/shared-trips/{trip_id}/emergency",
            json={
                "incident_type": "sos_emergency",
                "severity": "critical",
                "description": "Driver stopped abruptly in isolated stretch near highway exit.",
                "latitude": 19.055,
                "longitude": 72.851,
            },
            headers=pax_hdr,
        )
        self.assertEqual(sos_res.status_code, 201, sos_res.text)
        inc_data = sos_res.json()
        inc_id = inc_data["id"]
        self.assertEqual(inc_data["status"], "open")
        self.assertEqual(inc_data["reporter_role"], "passenger")
        self.assertGreaterEqual(inc_data["admins_notified_count"], 1)
        self.assertIn("does not contact police", inc_data["notice"].lower())

        # Persistent incident & admin notification created cleanly
        with self._TestSessionLocal() as db:
            saved = db.query(TripSafetyIncidentModel).filter_by(id=inc_id).one()
            self.assertEqual(saved.trip_id, trip_id)
            adm_notif = (
                db.query(NotificationModel)
                .filter_by(user_id=adm_uid, event_key="trip_safety_emergency")
                .first()
            )
            self.assertIsNotNone(adm_notif)

        # Passenger can inspect own trip emergency reports; driver & admin can view trip safety log
        self.assertEqual(
            len(self.client.get(f"/api/v1/shared-trips/{trip_id}/emergency", headers=pax_hdr).json()),
            1,
        )
        self.assertEqual(
            len(self.client.get(f"/api/v1/shared-trips/{trip_id}/emergency", headers=drv_hdr).json()),
            1,
        )
        self.assertEqual(
            len(self.client.get("/api/v1/admin/safety-incidents?status=open", headers=adm_hdr).json()),
            1,
        )

        # Admin acknowledges & resolves cleanly; non-admin blocked (403)
        self.assertEqual(
            self.client.post(
                f"/api/v1/admin/safety-incidents/{inc_id}/acknowledge",
                json={"status": "acknowledged"},
                headers=pax_hdr,
            ).status_code,
            403,
        )
        ack = self.client.post(
            f"/api/v1/admin/safety-incidents/{inc_id}/acknowledge",
            json={"status": "resolved", "resolution_notes": "Admin contacted driver and passenger safely."},
            headers=adm_hdr,
        )
        self.assertEqual(ack.status_code, 200, ack.text)
        self.assertEqual(ack.json()["status"], "resolved")
        self.assertEqual(
            self.client.post(
                f"/api/v1/admin/safety-incidents/{inc_id}/acknowledge",
                json={"status": "acknowledged"},
                headers=adm_hdr,
            ).status_code,
            409,
        )


if __name__ == "__main__":
    unittest.main()
