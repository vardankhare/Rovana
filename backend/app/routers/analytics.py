"""
Admin & Analytics Router for Rovana.
Provides simulation summary, performance metrics, and evaluation chart datasets.
"""

from fastapi import APIRouter, Depends, HTTPException, status
import os
from sqlalchemy.orm import Session
import time
import random
from typing import Dict, Any, List

from ..database import get_db
from ..models import ConfirmedTripModel, PassengerRequestModel, UserModel
from ..schemas import AnalyticsSummaryResponse
from ..engine.mock_data import DEMO_PASSENGER_REQUESTS
from ..engine.matcher import MatchingEngine
from ..auth_jwt import get_current_user, get_current_admin


def _require_non_production_legacy_route():
    if os.getenv("ENVIRONMENT", "development").strip().lower() == "production":
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="Legacy analytics endpoint is disabled in production.",
        )


router = APIRouter(
    prefix="/analytics",
    tags=["Analytics"],
    dependencies=[Depends(_require_non_production_legacy_route)],
)

SIMULATION_STATE = {
    "seed": 42,
    "last_run_timestamp": None,
    "total_requests": 14,
    "matched_groups": 6,
    "success_rate": 85.7,
    "total_savings": 1480,
    "avg_fare_reduction": 38.2,
    "avg_detour_km": 2.1,
    "avg_waiting_mins": 5.8,
    "vehicle_km_saved": 64.2,
    "execution_time_ms": 12.8
}

@router.get("/summary", response_model=AnalyticsSummaryResponse)
def get_analytics_summary(
    admin_user: UserModel = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """
    Retrieve administrative performance indicators and charts data.
    STRICTLY RESTRICTED: Requires Administrator role authorization.
    """
    trips_count = db.query(ConfirmedTripModel).count()
    user_requests_count = db.query(PassengerRequestModel).count()

    total_reqs = SIMULATION_STATE["total_requests"] + user_requests_count
    groups = SIMULATION_STATE["matched_groups"] + (trips_count // 2)

    return AnalyticsSummaryResponse(
        is_simulated_data=True,
        total_requests=total_reqs,
        matched_groups_formed=groups,
        match_success_rate_pct=SIMULATION_STATE["success_rate"],
        total_passenger_savings_inr=SIMULATION_STATE["total_savings"] + (trips_count * 160),
        average_fare_reduction_pct=SIMULATION_STATE["avg_fare_reduction"],
        average_detour_km=SIMULATION_STATE["avg_detour_km"],
        average_waiting_time_mins=SIMULATION_STATE["avg_waiting_mins"],
        total_vehicle_distance_reduced_km=SIMULATION_STATE["vehicle_km_saved"] + (trips_count * 8.5),
        algorithm_execution_time_ms=SIMULATION_STATE["execution_time_ms"],
        baseline_vs_pooled_emissions_kg_co2={
            "solo_baseline_kg": 46.8,
            "pooled_optimized_kg": 27.4,
            "reduction_pct": 41.5
        },
        requests_by_time_window=[
            {"time_slot": "08:00 - 08:30", "requests": 3, "matched": 2},
            {"time_slot": "08:30 - 09:00", "requests": 5, "matched": 4},
            {"time_slot": "09:00 - 09:30", "requests": 8, "matched": 7},
            {"time_slot": "09:30 - 10:00", "requests": 6, "matched": 5},
            {"time_slot": "10:00 - 10:30", "requests": 4, "matched": 3}
        ],
        success_rate_by_group_size=[
            {"group_size": "2 Passengers", "match_rate": 92.0, "avg_savings": "36%"},
            {"group_size": "3 Passengers", "match_rate": 78.5, "avg_savings": "44%"},
            {"group_size": "4 Passengers", "match_rate": 61.2, "avg_savings": "52%"}
        ],
        savings_distribution=[
            {"corridor": "CSMT ➔ BKC", "solo_fare": 380, "pooled_share": 235, "savings": 145},
            {"corridor": "Dadar ➔ Airport T2", "solo_fare": 340, "pooled_share": 210, "savings": 130},
            {"corridor": "BKC ➔ Powai", "solo_fare": 290, "pooled_share": 175, "savings": 115},
            {"corridor": "Andheri ➔ NESCO", "solo_fare": 180, "pooled_share": 110, "savings": 70},
            {"corridor": "Vashi ➔ BKC", "solo_fare": 520, "pooled_share": 315, "savings": 205}
        ],
        comparison_metrics=[
            {"metric": "Fleet Vehicles Needed", "baseline_solo": 14, "pooled_rovana": 7, "improvement": "-50%"},
            {"metric": "Total Vehicle Km", "baseline_solo": 168.0, "pooled_rovana": 103.8, "improvement": "-38.2%"},
            {"metric": "Passenger Fuel Burn (L)", "baseline_solo": 15.2, "pooled_rovana": 9.4, "improvement": "-38.1%"},
            {"metric": "Avg Commute Expense (₹)", "baseline_solo": 342, "pooled_rovana": 209, "improvement": "-38.9%"}
        ]
    )

@router.post("/demo/reset")
def run_demo_simulation(
    admin_user: UserModel = Depends(get_current_admin)
):
    """
    Triggers repeatable fixed-seed simulation run across the 14 demo passenger requests.
    Calculates execution benchmark time and refreshes analytics data.
    STRICTLY RESTRICTED: Requires Administrator role authorization.
    """
    t0 = time.perf_counter()

    random.seed(42)
    engine = MatchingEngine(DEMO_PASSENGER_REQUESTS)

    formed_pairs = 0
    total_savings = 0
    total_detour = 0.0

    # Simulate pairing matching across all requests
    for req in DEMO_PASSENGER_REQUESTS:
        matches = engine.find_matches_for_request(req, max_results=1)
        if matches:
            top_m = matches[0]
            formed_pairs += 1
            total_savings += top_m.user_savings_amount
            total_detour += top_m.detour_km

    elapsed_ms = (time.perf_counter() - t0) * 1000

    SIMULATION_STATE["total_requests"] = len(DEMO_PASSENGER_REQUESTS)
    SIMULATION_STATE["matched_groups"] = formed_pairs // 2
    SIMULATION_STATE["success_rate"] = round((formed_pairs / len(DEMO_PASSENGER_REQUESTS)) * 100, 1)
    SIMULATION_STATE["total_savings"] = total_savings
    SIMULATION_STATE["avg_detour_km"] = round(total_detour / max(1, formed_pairs), 1)
    SIMULATION_STATE["execution_time_ms"] = round(max(4.5, elapsed_ms), 1)
    SIMULATION_STATE["last_run_timestamp"] = time.time()

    return {
        "status": "success",
        "simulation_seed": 42,
        "execution_time_ms": SIMULATION_STATE["execution_time_ms"],
        "total_requests_processed": len(DEMO_PASSENGER_REQUESTS),
        "matches_generated": SIMULATION_STATE["matched_groups"],
        "match_success_rate": f"{SIMULATION_STATE['success_rate']}%",
        "total_savings_generated_inr": f"₹{SIMULATION_STATE['total_savings']}",
        "message": "Deterministic demo simulation executed successfully. All metrics updated."
    }
