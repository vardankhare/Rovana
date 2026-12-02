"""
Phase 4B Integration & Security Test Suite:
- Persistent notification CRUD, pagination, unread count, read/read-all, soft delete, expired archival
- Strict authentication (401/403), BOLA isolation, invalid filter/pagination validation
- Sensitive PII / URL metadata redaction
- End-to-end event integration across matching, booking accept/cancel, idempotency,
  trip start/complete/cancel, driver/vehicle onboarding/review/reverification/status,
  and admin user suspension/reactivation
- Zero notifications on failed/rolled-back transactions
- Fault isolation: simulated notification write failure never breaks booking/trip transactions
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
    NotificationModel,
    TripBookingModel,
    TripModel,
    UserModel,
)
from backend.app.routers import auth as auth_router  # noqa: E402
from backend.app.services.notification_service import (  # noqa: E402
    PendingNotificationSpec,
    create_notification,
    sanitize_metadata,
)


class TestPhase4BNotifications(unittest.TestCase):
    """Isolated WAL-mode SQLite Alembic DB suite for Phase 4B Persistent Notifications."""

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix="rovana_phase4b_test_")
        cls._db_path = os.path.join(cls._tmpdir, "phase4b_notifications.db")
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
            email = f"{email_prefix}_{uid[-6:]}@phase4b.local"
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

    def _notifs_for(self, token: str, **params):
        res = self.client.get(
            "/api/v1/notifications",
            params=params,
            headers=self._headers(token),
        )
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()

    def _unread_for(self, token: str) -> int:
        res = self.client.get(
            "/api/v1/notifications/unread-count",
            headers=self._headers(token),
        )
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()["unread_count"]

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
                "bio": "Phase 4B verified driver",
            },
            headers=self._headers(drv_token),
        )
        self.assertEqual(r_drv.status_code, 201, r_drv.text)
        drv_id = r_drv.json()["id"]

        r_veh = self.client.post(
            "/api/v1/vehicles",
            json={
                "category": "Sedan",
                "make_model": "Honda City",
                "plate_number": plate_num,
                "color": "White",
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
                json={"decision": "approve", "reason": "Verified DL"},
                headers=self._headers(admin_token),
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.post(
                f"/api/v1/admin/fleet/vehicles/{veh_id}/review",
                json={"decision": "approve", "reason": "Verified RC"},
                headers=self._headers(admin_token),
            ).status_code,
            200,
        )
        return drv_id, veh_id

    def test_01_auth_validation_and_metadata_redaction(self):
        tok_a, uid_a, _, _ = self._create_user_with_token("u_a", "Asha Nair")

        # 1. Unauthenticated requests -> 401
        self.assertEqual(self.client.get("/api/v1/notifications").status_code, 401)
        self.assertEqual(
            self.client.get("/api/v1/notifications/unread-count").status_code, 401
        )
        self.assertEqual(
            self.client.post("/api/v1/notifications/read-all").status_code, 401
        )
        self.assertEqual(
            self.client.post("/api/v1/notifications/ntf_missing/read").status_code, 401
        )
        self.assertEqual(
            self.client.delete("/api/v1/notifications/ntf_missing").status_code, 401
        )

        # 2. Query & pagination validation
        self.assertEqual(
            self.client.get(
                "/api/v1/notifications?category=invalid_cat",
                headers=self._headers(tok_a),
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.get(
                "/api/v1/notifications?limit=0",
                headers=self._headers(tok_a),
            ).status_code,
            422,
        )
        self.assertEqual(
            self.client.get(
                "/api/v1/notifications?limit=51",
                headers=self._headers(tok_a),
            ).status_code,
            422,
        )
        self.assertEqual(
            self.client.get(
                "/api/v1/notifications?offset=-1",
                headers=self._headers(tok_a),
            ).status_code,
            422,
        )

        # 3. Metadata sanitizer redacts sensitive keys, PII, plates, URLs
        cleaned = sanitize_metadata(
            {
                "seat_count": 2,
                "email": "secret@example.com",
                "phone": "+919820012345",
                "plate_number": "MH01AB1234",
                "token": "eyJhbGciOiJIUzI1NiJ9.payload.sig",
                "redirect_url": "https://evil.example/phish",
                "otp": "998877",
                "note_safe": "Passenger confirmed",
                "note_leak": "Call +919820012345 or MH01AB1234 at https://x.io",
            }
        )
        self.assertEqual(cleaned.get("seat_count"), 2)
        self.assertEqual(cleaned.get("note_safe"), "Passenger confirmed")
        for forbidden in ("email", "phone", "plate_number", "token", "redirect_url", "otp"):
            self.assertNotIn(forbidden, cleaned)
        serialized_clean = str(cleaned)
        self.assertNotIn("secret@example.com", serialized_clean)
        self.assertNotIn("9820012345", serialized_clean)
        self.assertNotIn("MH01AB1234", serialized_clean)
        self.assertNotIn("https://", serialized_clean)

        # Verify empty list initially
        res_init = self._notifs_for(tok_a)
        self.assertEqual(res_init["total"], 0)
        self.assertEqual(res_init["unread_count"], 0)
        self.assertEqual(res_init["items"], [])
        self.assertTrue(uid_a.startswith("usr_"))

    def test_02_bola_read_lifecycle_soft_delete_and_expiry(self):
        tok_a, uid_a, _, _ = self._create_user_with_token("bola_a", "Rohan Mehta")
        tok_b, _, _, _ = self._create_user_with_token("bola_b", "Kiran Rao")

        db = self._TestSessionLocal()
        try:
            n1 = create_notification(
                db,
                PendingNotificationSpec(
                    user_id=uid_a,
                    category="booking",
                    event_key="booking_confirmed",
                    title="Booking Confirmed",
                    message="Your booking is active.",
                    related_entity_type="booking",
                    related_entity_id="bk_test_1",
                    metadata={"seat_count": 1},
                ),
            )
            n2 = create_notification(
                db,
                PendingNotificationSpec(
                    user_id=uid_a,
                    category="trip",
                    event_key="trip_started",
                    title="Trip Started",
                    message="Your shared ride has departed.",
                    related_entity_type="shared_trip",
                    related_entity_id="tr_test_1",
                    metadata={"origin": "CSMT"},
                ),
            )
            n_exp = create_notification(
                db,
                PendingNotificationSpec(
                    user_id=uid_a,
                    category="match",
                    event_key="match_offer_available",
                    title="Old Match Offer",
                    message="This offer expired earlier.",
                    related_entity_type="match_offer",
                    related_entity_id="mo_exp_1",
                    expires_at=datetime.now(timezone.utc) - timedelta(minutes=10),
                ),
            )
            db.commit()
            self.assertIsNotNone(n1)
            self.assertIsNotNone(n2)
            self.assertIsNotNone(n_exp)
            n1_id, n2_id, n_exp_id = n1.id, n2.id, n_exp.id
        finally:
            db.close()

        # User B BOLA isolation checks
        self.assertEqual(self._unread_for(tok_b), 0)
        self.assertEqual(self._notifs_for(tok_b)["total"], 0)
        self.assertEqual(
            self.client.post(
                f"/api/v1/notifications/{n1_id}/read", headers=self._headers(tok_b)
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.delete(
                f"/api/v1/notifications/{n1_id}", headers=self._headers(tok_b)
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                "/api/v1/notifications/ntf_nonexistent/read",
                headers=self._headers(tok_a),
            ).status_code,
            404,
        )

        # Expired notification is auto-archived when User A checks unread count / list
        self.assertEqual(self._unread_for(tok_a), 2)
        list_active = self._notifs_for(tok_a)
        self.assertEqual(list_active["total"], 2)
        active_ids = {item["id"] for item in list_active["items"]}
        self.assertEqual(active_ids, {n1_id, n2_id})
        self.assertNotIn(n_exp_id, active_ids)

        # Filter by category & limit/offset pagination
        trip_only = self._notifs_for(tok_a, category="trip")
        self.assertEqual(trip_only["total"], 1)
        self.assertEqual(trip_only["items"][0]["id"], n2_id)

        paged = self._notifs_for(tok_a, limit=1, offset=1)
        self.assertEqual(paged["total"], 2)
        self.assertEqual(len(paged["items"]), 1)

        # Mark n1 read (and test idempotent repeat)
        r_read1 = self.client.post(
            f"/api/v1/notifications/{n1_id}/read", headers=self._headers(tok_a)
        )
        self.assertEqual(r_read1.status_code, 200, r_read1.text)
        self.assertTrue(r_read1.json()["is_read"])
        self.assertIsNotNone(r_read1.json()["read_at"])
        first_read_at = r_read1.json()["read_at"]
        self.assertEqual(self._unread_for(tok_a), 1)

        r_read1_again = self.client.post(
            f"/api/v1/notifications/{n1_id}/read", headers=self._headers(tok_a)
        )
        self.assertEqual(r_read1_again.status_code, 200)
        self.assertEqual(r_read1_again.json()["read_at"], first_read_at)

        unread_only = self._notifs_for(tok_a, is_read="false")
        self.assertEqual(unread_only["total"], 1)
        self.assertEqual(unread_only["items"][0]["id"], n2_id)

        # Mark all remaining read
        r_all = self.client.post(
            "/api/v1/notifications/read-all", headers=self._headers(tok_a)
        )
        self.assertEqual(r_all.status_code, 200, r_all.text)
        self.assertEqual(r_all.json()["marked_count"], 1)
        self.assertEqual(r_all.json()["unread_count"], 0)

        # Soft delete n2
        r_del = self.client.delete(
            f"/api/v1/notifications/{n2_id}", headers=self._headers(tok_a)
        )
        self.assertEqual(r_del.status_code, 200, r_del.text)
        self.assertTrue(r_del.json()["deleted"])
        self.assertEqual(r_del.json()["id"], n2_id)
        self.assertEqual(r_del.json()["unread_count"], 0)

        # Subsequent delete or read of archived notification -> 404
        self.assertEqual(
            self.client.delete(
                f"/api/v1/notifications/{n2_id}", headers=self._headers(tok_a)
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                f"/api/v1/notifications/{n2_id}/read", headers=self._headers(tok_a)
            ).status_code,
            404,
        )

        # Archived rows appear only when include_archived=true
        with_arch = self._notifs_for(tok_a, include_archived="true")
        self.assertEqual(with_arch["total"], 3)

    def test_03_matching_dedupe_booking_idempotency_and_fault_isolation(self):
        adm_tok, adm_uid, _, _ = self._create_user_with_token(
            "adm4b", "Admin Lead", role="admin"
        )
        drv_tok, drv_uid, _, drv_phone = self._create_user_with_token(
            "drv4b", "Suresh Kamat", role="driver", phone="+919811112222"
        )
        p1_tok, p1_uid, p1_email, p1_phone = self._create_user_with_token(
            "p1_4b", "Priya Kulkarni", phone="+919822223333"
        )
        p2_tok, p2_uid, _, _ = self._create_user_with_token(
            "p2_4b", "Siddharth Joshi", phone="+919833334444"
        )

        plate = "MH01-P4B-1001"
        drv_id, veh_id = self._register_and_verify_driver_vehicle(
            drv_tok, adm_tok, "DL-P4B-0001", plate, seats=(5, 4)
        )

        # Admin must have received driver + vehicle review notifications; driver received approval notifications
        adm_notifs = self._notifs_for(adm_tok)["items"]
        adm_keys = {n["event_key"] for n in adm_notifs}
        self.assertIn("admin_driver_review_needed", adm_keys)
        self.assertIn("admin_vehicle_review_needed", adm_keys)

        drv_notifs_init = self._notifs_for(drv_tok)["items"]
        drv_keys_init = {n["event_key"] for n in drv_notifs_init}
        self.assertIn("driver_approved", drv_keys_init)
        self.assertIn("vehicle_approved", drv_keys_init)
        # Plate number must NEVER appear in driver/admin notifications
        self.assertNotIn(plate, str(adm_notifs))
        self.assertNotIn(plate, str(drv_notifs_init))

        # Admin self-approval attempt fails cleanly (403) and produces ZERO notifications
        self_drv = self.client.post(
            "/api/v1/drivers",
            json={"license_number": "DL-ADM-4B-SELF"},
            headers=self._headers(adm_tok),
        )
        self.assertEqual(self_drv.status_code, 201)
        count_before_failed_review = self._notifs_for(adm_tok)["total"]
        failed_self = self.client.post(
            f"/api/v1/admin/fleet/drivers/{self_drv.json()['id']}/review",
            json={"decision": "approve", "reason": "Self review blocked"},
            headers=self._headers(adm_tok),
        )
        self.assertEqual(failed_self.status_code, 403)
        self.assertEqual(self._notifs_for(adm_tok)["total"], count_before_failed_review)

        # Driver publishes future shared trip
        dep_at = (datetime.now(timezone.utc) + timedelta(days=2)).replace(
            hour=9, minute=30, second=0, microsecond=0
        )
        tr_res = self.client.post(
            "/api/v1/driver-trips",
            json={
                "vehicle_id": veh_id,
                "origin_location_id": "csmt",
                "destination_location_id": "airport_t2",
                "waypoint_location_ids": ["dadar"],
                "scheduled_departure_at": dep_at.isoformat(),
                "seat_capacity": 4,
                "luggage_capacity_units": 3,
                "accessibility_available": True,
            },
            headers=self._headers(drv_tok),
        )
        self.assertEqual(tr_res.status_code, 201, tr_res.text)
        trip_id = tr_res.json()["id"]

        # Passenger 1 creates ride request and runs matching twice -> ONLY ONE match notification!
        req1 = self.client.post(
            "/api/v1/ride-requests",
            json={
                "pickup_location_id": "csmt",
                "drop_location_id": "airport_t2",
                "departure_at": dep_at.isoformat(),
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

        p1_after_run1 = self._notifs_for(p1_tok)
        self.assertEqual(p1_after_run1["total"], 1)
        self.assertEqual(p1_after_run1["items"][0]["event_key"], "match_offer_available")
        self.assertEqual(p1_after_run1["items"][0]["related_entity_id"], off1["id"])

        # Second matching run on same request -> deduplicated, zero duplicate notification
        self.assertEqual(
            self.client.post(
                "/api/v1/match-offers/run",
                json={"request_id": req1["id"]},
                headers=self._headers(p1_tok),
            ).status_code,
            200,
        )
        self.assertEqual(self._notifs_for(p1_tok)["total"], 1)

        # Bad match run (nonexistent request) -> 404, zero notifications
        self.assertEqual(
            self.client.post(
                "/api/v1/match-offers/run",
                json={"request_id": "rr_does_not_exist"},
                headers=self._headers(p2_tok),
            ).status_code,
            404,
        )
        self.assertEqual(self._notifs_for(p2_tok)["total"], 0)

        # Passenger 1 accepts offer -> passenger booking_confirmed + driver_new_booking (no PII!)
        drv_count_before_bk = self._notifs_for(drv_tok)["total"]
        acc1 = self.client.post(
            f"/api/v1/match-offers/{off1['id']}/accept",
            headers=self._headers(p1_tok),
        )
        self.assertIn(acc1.status_code, (200, 201), acc1.text)
        bk1_id = acc1.json()["id"]

        p1_notifs_acc = self._notifs_for(p1_tok)
        self.assertEqual(p1_notifs_acc["total"], 2)
        self.assertEqual(p1_notifs_acc["items"][0]["event_key"], "booking_confirmed")
        self.assertEqual(p1_notifs_acc["items"][0]["related_entity_id"], bk1_id)

        drv_notifs_acc = self._notifs_for(drv_tok)
        self.assertEqual(drv_notifs_acc["total"], drv_count_before_bk + 1)
        drv_latest = drv_notifs_acc["items"][0]
        self.assertEqual(drv_latest["event_key"], "driver_new_booking")
        self.assertEqual(drv_latest["related_entity_id"], trip_id)
        for pii in ("Priya Kulkarni", p1_email, p1_phone, drv_phone):
            self.assertNotIn(pii, str(drv_latest))

        # Idempotent retry of accept -> MUST NOT emit duplicate booking notifications!
        acc1_retry = self.client.post(
            f"/api/v1/match-offers/{off1['id']}/accept",
            headers=self._headers(p1_tok),
        )
        self.assertIn(acc1_retry.status_code, (200, 201))
        self.assertEqual(self._notifs_for(p1_tok)["total"], 2)
        self.assertEqual(self._notifs_for(drv_tok)["total"], drv_count_before_bk + 1)

        # Passenger 1 cancels booking -> booking_cancelled + driver_booking_cancelled
        cancel1 = self.client.post(
            f"/api/v1/bookings/{bk1_id}/cancel",
            json={"reason": "Change of plans"},
            headers=self._headers(p1_tok),
        )
        self.assertEqual(cancel1.status_code, 200, cancel1.text)
        self.assertEqual(self._notifs_for(p1_tok)["items"][0]["event_key"], "booking_cancelled")
        self.assertEqual(
            self._notifs_for(drv_tok)["items"][0]["event_key"], "driver_booking_cancelled"
        )

        # Failed second cancel emits zero notifications
        p1_total_pre_fail = self._notifs_for(p1_tok)["total"]
        self.assertGreaterEqual(
            self.client.post(
                f"/api/v1/bookings/{bk1_id}/cancel",
                json={"reason": "Retry cancel"},
                headers=self._headers(p1_tok),
            ).status_code,
            400,
        )
        self.assertEqual(self._notifs_for(p1_tok)["total"], p1_total_pre_fail)

        # FAULT ISOLATION PROOF: Passenger 2 accepts match even if notification DB insert throws!
        req2 = self.client.post(
            "/api/v1/ride-requests",
            json={
                "pickup_location_id": "dadar",
                "drop_location_id": "airport_t2",
                "departure_at": dep_at.isoformat(),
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

        with patch(
            "backend.app.services.notification_service._create_single_in_session",
            side_effect=RuntimeError("Simulated notification write outage"),
        ):
            acc2 = self.client.post(
                f"/api/v1/match-offers/{off2['id']}/accept",
                headers=self._headers(p2_tok),
            )
        self.assertIn(acc2.status_code, (200, 201), acc2.text)
        bk2_id = acc2.json()["id"]

        # Verify booking and seat count actually committed cleanly despite notification outage
        db = self._TestSessionLocal()
        try:
            bk_row = db.query(TripBookingModel).filter(TripBookingModel.id == bk2_id).first()
            tr_row = db.query(TripModel).filter(TripModel.id == trip_id).first()
            self.assertIsNotNone(bk_row)
            self.assertEqual(bk_row.status, "confirmed")
            self.assertEqual(tr_row.seats_booked, 2)
        finally:
            db.close()

    def test_04_trip_lifecycle_fleet_status_and_admin_moderation_events(self):
        adm_tok, _, _, _ = self._create_user_with_token(
            "adm4b_2", "Ops Admin", role="admin"
        )
        drv_tok, _, _, _ = self._create_user_with_token(
            "drv4b_2", "Vikram Patil", role="driver"
        )
        p_tok, p_uid, _, _ = self._create_user_with_token(
            "p4b_2", "Ananya Verma"
        )

        drv_id, veh_id = self._register_and_verify_driver_vehicle(
            drv_tok, adm_tok, "DL-P4B-2002", "MH02-P4B-2002", seats=(5, 4)
        )

        # Vehicle maintenance -> active status notifications
        self.assertEqual(
            self.client.post(
                f"/api/v1/admin/fleet/vehicles/{veh_id}/status",
                json={"status": "maintenance", "reason": "Brake inspection"},
                headers=self._headers(adm_tok),
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.post(
                f"/api/v1/admin/fleet/vehicles/{veh_id}/status",
                json={"status": "active", "reason": "Inspection passed"},
                headers=self._headers(adm_tok),
            ).status_code,
            200,
        )
        drv_fleet_keys = [
            n["event_key"] for n in self._notifs_for(drv_tok, category="driver_fleet")["items"]
        ]
        self.assertGreaterEqual(len(drv_fleet_keys), 4)
        self.assertNotIn("MH02-P4B-2002", str(self._notifs_for(drv_tok)))

        # Driver modifies sensitive capability -> resets vehicle to pending & alerts admin
        adm_rev_count_before = len(
            [
                n
                for n in self._notifs_for(adm_tok)["items"]
                if n["event_key"] == "admin_vehicle_review_needed"
            ]
        )
        patch_veh = self.client.patch(
            f"/api/v1/vehicles/{veh_id}",
            json={"passenger_seat_capacity": 3},
            headers=self._headers(drv_tok),
        )
        self.assertEqual(patch_veh.status_code, 200)
        self.assertEqual(patch_veh.json()["verification_status"], "pending")
        adm_rev_count_after = len(
            [
                n
                for n in self._notifs_for(adm_tok)["items"]
                if n["event_key"] == "admin_vehicle_review_needed"
            ]
        )
        self.assertEqual(adm_rev_count_after, adm_rev_count_before + 1)

        # Re-approve vehicle for trip publishing
        self.assertEqual(
            self.client.post(
                f"/api/v1/admin/fleet/vehicles/{veh_id}/review",
                json={"decision": "approve", "reason": "Seat capacity verified"},
                headers=self._headers(adm_tok),
            ).status_code,
            200,
        )

        dep1 = (datetime.now(timezone.utc) + timedelta(days=2)).replace(
            hour=11, minute=0, second=0, microsecond=0
        )
        dep2 = dep1 + timedelta(days=1)
        dep3 = dep2 + timedelta(days=1)

        def _publish_book(dep_dt):
            tr = self.client.post(
                "/api/v1/driver-trips",
                json={
                    "vehicle_id": veh_id,
                    "origin_location_id": "csmt",
                    "destination_location_id": "airport_t2",
                    "scheduled_departure_at": dep_dt.isoformat(),
                    "seat_capacity": 3,
                },
                headers=self._headers(drv_tok),
            ).json()
            rr = self.client.post(
                "/api/v1/ride-requests",
                json={
                    "pickup_location_id": "csmt",
                    "drop_location_id": "airport_t2",
                    "departure_at": dep_dt.isoformat(),
                    "time_window_mins": 20,
                    "seat_count": 1,
                },
                headers=self._headers(p_tok),
            ).json()
            run = self.client.post(
                "/api/v1/match-offers/run",
                json={"request_id": rr["id"]},
                headers=self._headers(p_tok),
            ).json()
            off = next(o for o in run["offers"] if o.get("offer_type") == "shared_trip")
            bk = self.client.post(
                f"/api/v1/match-offers/{off['id']}/accept",
                headers=self._headers(p_tok),
            ).json()
            return tr["id"], bk["id"]

        tr1_id, bk1_id = _publish_book(dep1)
        tr2_id, _ = _publish_book(dep2)
        tr3_id, _ = _publish_book(dep3)

        # 1. Start + complete tr1 -> both passenger and driver get trip_started & trip_completed
        self.assertEqual(
            self.client.post(
                f"/api/v1/driver-trips/{tr1_id}/start", headers=self._headers(drv_tok)
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.post(
                f"/api/v1/driver-trips/{tr1_id}/complete", headers=self._headers(drv_tok)
            ).status_code,
            200,
        )
        p_trip_events = [
            n["event_key"] for n in self._notifs_for(p_tok, category="trip")["items"]
        ]
        self.assertIn("trip_started", p_trip_events)
        self.assertIn("trip_completed", p_trip_events)
        d_trip_events = [
            n["event_key"] for n in self._notifs_for(drv_tok, category="trip")["items"]
        ]
        self.assertIn("trip_started", d_trip_events)
        self.assertIn("trip_completed", d_trip_events)
        self.assertTrue(bk1_id.startswith("tb_") or len(bk1_id) > 0)

        # 2. Driver cancels tr2 -> both get trip_cancelled
        self.assertEqual(
            self.client.post(
                f"/api/v1/driver-trips/{tr2_id}/cancel",
                json={"reason": "Vehicle flat tire"},
                headers=self._headers(drv_tok),
            ).status_code,
            200,
        )
        # 3. Admin cancels tr3 -> both get trip_cancelled
        self.assertEqual(
            self.client.post(
                f"/api/v1/admin/trips/{tr3_id}/cancel",
                json={"reason": "Route closed by traffic police"},
                headers=self._headers(adm_tok),
            ).status_code,
            200,
        )
        p_cancelled_count = len(
            [
                n
                for n in self._notifs_for(p_tok, category="trip")["items"]
                if n["event_key"] == "trip_cancelled"
            ]
        )
        self.assertEqual(p_cancelled_count, 2)

        # 4. Admin suspends & reactivates passenger -> account_suspended & account_reactivated
        self.assertEqual(
            self.client.post(
                f"/api/v1/admin/users/{p_uid}/suspend",
                json={"reason": "Policy review"},
                headers=self._headers(adm_tok),
            ).status_code,
            200,
        )
        # While suspended, notification endpoint rejects inactive token (401/403)
        self.assertIn(
            self.client.get(
                "/api/v1/notifications/unread-count", headers=self._headers(p_tok)
            ).status_code,
            (401, 403),
        )
        self.assertEqual(
            self.client.post(
                f"/api/v1/admin/users/{p_uid}/reactivate",
                json={"note": "Verified clear"},
                headers=self._headers(adm_tok),
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.get(
                "/api/v1/notifications/unread-count", headers=self._headers(p_tok)
            ).status_code,
            401,
        )
        with self._TestSessionLocal() as s:
            reactivated_user = s.query(UserModel).filter(UserModel.id == p_uid).first()
            p_tok_reactivated = create_access_token(
                {
                    "sub": reactivated_user.id,
                    "email": reactivated_user.email,
                    "role": reactivated_user.role,
                    "name": reactivated_user.full_name,
                    "tv": int(getattr(reactivated_user, "token_version", 1) or 1),
                }
            )
        p_account_keys = [
            n["event_key"]
            for n in self._notifs_for(p_tok_reactivated, category="account")["items"]
        ]
        self.assertIn("account_suspended", p_account_keys)
        self.assertIn("account_reactivated", p_account_keys)


if __name__ == "__main__":
    unittest.main()
