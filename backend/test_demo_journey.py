"""
End-to-End Test Suite for Rovana Guided Interactive Demo Journey
(`Search -> Discover Match -> Match & Accept -> Confirm Booking -> Driver Accepts ->
Pickup & Arrival -> Start Trip -> In-Trip Checkpoints -> Complete Ride -> Reset Demo`).

Verifies complete lifecycle transitions, mathematical fare reconciliation,
live route progress evaluation, production isolation, and zero database side effects.
"""

import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

os.environ.setdefault(
    "JWT_SECRET_KEY",
    "test_rovana_secret_key_for_demo_journey_suite_32chars_min",
)
os.environ["ENVIRONMENT"] = "development"

from backend.app.database import SessionLocal  # noqa: E402
from backend.app.main import app  # noqa: E402
from backend.app.models import (  # noqa: E402
    ConfirmedTripModel,
    RideRequestModel,
    TripBookingModel,
    TripModel,
    TripSafetyIncidentModel,
    UserModel,
)


class TestDemoJourneyLifecycle(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def _snapshot_db_counts(self) -> dict:
        db = SessionLocal()
        try:
            return {
                "users": db.query(UserModel).count(),
                "ride_requests": db.query(RideRequestModel).count(),
                "bookings": db.query(TripBookingModel).count(),
                "shared_trips": db.query(TripModel).count(),
                "confirmed_trips": db.query(ConfirmedTripModel).count(),
                "safety_incidents": db.query(TripSafetyIncidentModel).count(),
            }
        finally:
            db.close()

    def test_01_full_9_stage_demo_lifecycle_and_reset_isolation(self) -> None:
        sid = "test_demo_judge_01"
        other_sid = "test_demo_judge_02"
        before_counts = self._snapshot_db_counts()

        # Always start cleanly from reset
        r_reset_init = self.client.post(
            "/api/v1/demo-journey/action",
            json={"session_id": sid, "action": "reset"},
        )
        self.assertEqual(r_reset_init.status_code, 200)
        s1 = r_reset_init.json()
        self.assertTrue(s1["is_demo"])
        self.assertEqual(s1["stage_index"], 1)
        self.assertEqual(s1["stage_key"], "search")
        self.assertEqual(s1["scenario"]["passenger_a"]["destination"], "Powai, Mumbai (Hiranandani / IIT)")
        self.assertEqual(s1["scenario"]["passenger_b"]["name"], "Aarav Mehta")
        self.assertEqual(s1["scenario"]["passenger_b"]["destination"], "Andheri East, Mumbai (Chakala / Marol)")
        self.assertEqual(s1["vehicle"]["registration_number"], "MH-02-DEMO-4821")

        # Put a second session into stage 2 to ensure reset only resets target session
        r_other = self.client.post(
            "/api/v1/demo-journey/action",
            json={"session_id": other_sid, "action": "find_shared_ride"},
        )
        self.assertEqual(r_other.status_code, 200)
        self.assertEqual(r_other.json()["stage_index"], 2)

        # Out-of-order guard: cannot start_ride directly from Stage 1
        r_invalid = self.client.post(
            "/api/v1/demo-journey/action",
            json={"session_id": sid, "action": "start_ride"},
        )
        self.assertEqual(r_invalid.status_code, 409)

        # Stage 1 -> 2: Find Shared Ride
        r2 = self.client.post(
            "/api/v1/demo-journey/action",
            json={"session_id": sid, "action": "find_shared_ride"},
        )
        self.assertEqual(r2.status_code, 200)
        s2 = r2.json()
        self.assertEqual(s2["stage_index"], 2)
        self.assertEqual(s2["stage_key"], "discover_match")
        self.assertIsNotNone(s2["match_offer"])
        self.assertGreater(s2["scenario"]["corridor"]["overlap_pct"], 0)
        self.assertTrue(s2["fare_summary"]["allocation_reconciled"])
        breakdowns = s2["fare_summary"]["passenger_breakdowns"]
        self.assertEqual(
            sum(row["pooled_fare"] for row in breakdowns),
            s2["fare_summary"]["total_pooled_fare"],
        )

        # Stage 2 -> 3: Accept Match
        r3 = self.client.post(
            "/api/v1/demo-journey/action",
            json={"session_id": sid, "action": "accept_match"},
        )
        self.assertEqual(r3.status_code, 200)
        s3 = r3.json()
        self.assertEqual(s3["stage_index"], 3)
        self.assertEqual(s3["stage_key"], "match_and_accept")

        # Stage 3 -> 4: Confirm Booking
        r4 = self.client.post(
            "/api/v1/demo-journey/action",
            json={"session_id": sid, "action": "confirm_booking"},
        )
        self.assertEqual(r4.status_code, 200)
        s4 = r4.json()
        self.assertEqual(s4["stage_index"], 4)
        self.assertEqual(s4["stage_key"], "booking_confirmed")
        self.assertEqual(s4["booking_status"], "confirmed")
        self.assertEqual(s4["trip_status"], "scheduled")
        self.assertIsNotNone(s4["booking"])

        # Stage 4 -> 5: Driver Accepts
        r5 = self.client.post(
            "/api/v1/demo-journey/action",
            json={"session_id": sid, "action": "driver_accept"},
        )
        self.assertEqual(r5.status_code, 200)
        s5 = r5.json()
        self.assertEqual(s5["stage_index"], 5)
        self.assertEqual(s5["stage_key"], "driver_accepted")
        self.assertTrue(s5["accepted_by_driver"])
        self.assertEqual(s5["driver"]["display_name"], "Vikramaditya S. Deshmukh")

        # Stage 5 -> 6: Simulate Driver Arrival
        r6 = self.client.post(
            "/api/v1/demo-journey/action",
            json={"session_id": sid, "action": "simulate_arrival"},
        )
        self.assertEqual(r6.status_code, 200)
        s6 = r6.json()
        self.assertEqual(s6["stage_index"], 6)
        self.assertEqual(s6["stage_key"], "pickup_arrival")
        self.assertTrue(s6["pickup_confirmed"])
        self.assertEqual(s6["stops"][0]["status"], "arrived")

        # Stage 6 -> 7: Start Ride
        r7 = self.client.post(
            "/api/v1/demo-journey/action",
            json={"session_id": sid, "action": "start_ride"},
        )
        self.assertEqual(r7.status_code, 200)
        s7 = r7.json()
        self.assertEqual(s7["stage_index"], 7)
        self.assertEqual(s7["stage_key"], "start_trip")
        self.assertEqual(s7["trip_status"], "in_progress")
        self.assertEqual(s7["booking_status"], "boarded")
        self.assertIsNotNone(s7["route_progress"])

        # Stage 7 -> 8 (Checkpoint 1, 2 [Aarav alights], 3) + Demo safety test
        r8_1 = self.client.post(
            "/api/v1/demo-journey/action",
            json={"session_id": sid, "action": "advance_trip"},
        )
        self.assertEqual(r8_1.status_code, 200)
        self.assertEqual(r8_1.json()["stage_index"], 8)
        self.assertEqual(r8_1.json()["in_trip_step"], 1)

        r8_2 = self.client.post(
            "/api/v1/demo-journey/action",
            json={"session_id": sid, "action": "advance_trip"},
        )
        self.assertEqual(r8_2.status_code, 200)
        s8_2 = r8_2.json()
        self.assertEqual(s8_2["in_trip_step"], 2)
        self.assertTrue(s8_2["scenario"]["passenger_b"]["alighted"])
        self.assertEqual(s8_2["stops"][1]["status"], "completed")

        r_safety = self.client.post(
            "/api/v1/demo-journey/action",
            json={
                "session_id": sid,
                "action": "report_demo_safety",
                "safety_note": "Judge verification safety check",
            },
        )
        self.assertEqual(r_safety.status_code, 200)
        self.assertEqual(len(r_safety.json()["safety_reports"]), 1)

        r8_3 = self.client.post(
            "/api/v1/demo-journey/action",
            json={"session_id": sid, "action": "advance_trip"},
        )
        self.assertEqual(r8_3.status_code, 200)
        self.assertEqual(r8_3.json()["in_trip_step"], 3)

        # Stage 8 -> 9: Complete Ride
        r9 = self.client.post(
            "/api/v1/demo-journey/action",
            json={"session_id": sid, "action": "complete_ride"},
        )
        self.assertEqual(r9.status_code, 200)
        s9 = r9.json()
        self.assertEqual(s9["stage_index"], 9)
        self.assertEqual(s9["stage_key"], "completed")
        self.assertEqual(s9["trip_status"], "completed")
        self.assertEqual(s9["booking_status"], "completed")
        self.assertEqual(s9["stops"][2]["status"], "completed")
        self.assertGreaterEqual(s9["route_progress"]["completion_pct"], 99.0)

        # Reset Demo: resets ONLY sid back to Stage 1
        r_final_reset = self.client.post(
            "/api/v1/demo-journey/action",
            json={"session_id": sid, "action": "reset"},
        )
        self.assertEqual(r_final_reset.status_code, 200)
        reset_state = r_final_reset.json()
        self.assertEqual(reset_state["stage_index"], 1)
        self.assertEqual(reset_state["booking_status"], "not_booked")
        self.assertEqual(reset_state["trip_status"], "not_started")
        self.assertEqual(len(reset_state["safety_reports"]), 0)

        # Verify second session stayed untouched at Stage 2
        r_other_check = self.client.get(f"/api/v1/demo-journey/state?session_id={other_sid}")
        self.assertEqual(r_other_check.status_code, 200)
        self.assertEqual(r_other_check.json()["stage_index"], 2)

        # Verify ZERO real database records were added or altered
        after_counts = self._snapshot_db_counts()
        self.assertEqual(before_counts, after_counts)

    def test_02_demo_journey_blocked_in_production_environment(self) -> None:
        with patch.dict(os.environ, {"ENVIRONMENT": "production"}):
            res_get = self.client.get("/api/v1/demo-journey/state?session_id=prod_chk")
            res_post = self.client.post(
                "/api/v1/demo-journey/action",
                json={"session_id": "prod_chk", "action": "find_shared_ride"},
            )
            self.assertEqual(res_get.status_code, 403)
            self.assertEqual(res_post.status_code, 403)
            res_drivers = self.client.get("/api/v1/demo-journey/drivers")
            self.assertEqual(res_drivers.status_code, 403)

    def test_03_demo_drivers_showcase_filtering_and_isolation(self) -> None:
        from backend.app.models import DriverModel, VehicleModel

        db = SessionLocal()
        try:
            real_drivers_before = db.query(DriverModel).count()
            real_vehicles_before = db.query(VehicleModel).count()
        finally:
            db.close()

        res_all = self.client.get("/api/v1/demo-journey/drivers")
        self.assertEqual(res_all.status_code, 200)
        data = res_all.json()
        self.assertTrue(data["is_demo"])
        self.assertGreaterEqual(data["total_count"], 6)
        self.assertEqual(len(data["drivers"]), data["total_count"])

        # Verify variety of categories, fictional plates, and complete driver/vehicle fields
        categories = {d["vehicle"]["category"] for d in data["drivers"]}
        self.assertTrue({"Sedan", "SUV", "Hatchback"}.issubset(categories))
        for drv in data["drivers"]:
            self.assertTrue(drv["is_demo"])
            self.assertTrue(drv["id"].startswith("DEMO-DRV-"))
            self.assertIn("DEMO", drv["vehicle"]["registration_number"])
            self.assertEqual(drv["vehicle"]["model_3d_url"], "/models/rovana-showcase-car.glb")
            embed = drv["vehicle"].get("external_3d_embed")
            self.assertIsNotNone(embed)
            self.assertEqual(embed["provider"], "Sketchfab")
            self.assertTrue(embed["embed_url"].startswith("https://sketchfab.com/models/"))

        # Availability & vehicle category filters + search
        res_avail_suv = self.client.get(
            "/api/v1/demo-journey/drivers?availability=on_trip&category=SUV"
        )
        self.assertEqual(res_avail_suv.status_code, 200)
        self.assertEqual(len(res_avail_suv.json()["drivers"]), 1)
        self.assertEqual(res_avail_suv.json()["drivers"][0]["full_name"], "Harpreet S. Gill")

        res_ev_search = self.client.get("/api/v1/demo-journey/drivers?search=Tigor%20EV")
        self.assertEqual(res_ev_search.status_code, 200)
        self.assertEqual(len(res_ev_search.json()["drivers"]), 1)
        self.assertEqual(res_ev_search.json()["drivers"][0]["full_name"], "Anjali R. Kulkarni")

        db = SessionLocal()
        try:
            self.assertEqual(db.query(DriverModel).count(), real_drivers_before)
            self.assertEqual(db.query(VehicleModel).count(), real_vehicles_before)
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main()
