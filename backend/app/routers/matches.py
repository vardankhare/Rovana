"""
Matching Engine Router: matching execution, candidate listing, acceptance, and rejection.
Enforces authentication on match acceptance and user request ownership.
"""

from fastapi import APIRouter, Depends, HTTPException, status
import os
from sqlalchemy.orm import Session
from typing import List, Dict, Any, Optional
import uuid

from ..database import get_db
from ..models import PassengerRequestModel, ConfirmedTripModel, UserModel
from ..schemas import MatchRunRequest, MatchAcceptRequest, MatchRejectRequest, TripResponse
from ..engine.matcher import MatchingEngine, MatchCandidateResult
from ..engine.mock_data import DEMO_PASSENGER_REQUESTS
from ..locations import find_or_create_location
from ..auth_jwt import get_current_user, get_optional_current_user


def _require_non_production_legacy_route():
    if os.getenv("ENVIRONMENT", "development").strip().lower() == "production":
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="Legacy matches endpoint is disabled in production.",
        )


router = APIRouter(
    prefix="/matches",
    tags=["Matches"],
    dependencies=[Depends(_require_non_production_legacy_route)],
)

# In-memory store of recent candidate match options keyed by match_id
CACHE_MATCHES: Dict[str, MatchCandidateResult] = {}
LAST_RUN_MATCHES: List[MatchCandidateResult] = []

@router.post("/run", response_model=List[MatchCandidateResult])
def run_matching(
    payload: MatchRunRequest,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Executes deterministic matching engine for an authenticated user ride request.
    """
    global CACHE_MATCHES, LAST_RUN_MATCHES

    user_req_dict = None
    if payload.request_id:
        db_req = db.query(PassengerRequestModel).filter(PassengerRequestModel.id == payload.request_id).first()
        if not db_req:
            raise HTTPException(status_code=404, detail="Request ID not found")

        if getattr(current_user, "role", "commuter") != "admin":
            if db_req.user_id not in (current_user.id, "usr_anonymous"):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Access forbidden: You cannot run matching on another passenger's request."
                )

        user_req_dict = {
            "id": db_req.id,
            "pickup_location_id": db_req.pickup_location_id,
            "drop_location_id": db_req.drop_location_id,
            "pickup_time": db_req.pickup_time,
            "time_window_mins": db_req.time_window_mins,
            "passengers": db_req.passengers,
            "max_detour_km": db_req.max_detour_km,
            "status": "active"
        }
    elif payload.custom_request:
        c = payload.custom_request
        user_req_dict = {
            "id": current_user.id,
            "pickup_location_id": c.pickup_location_id,
            "drop_location_id": c.drop_location_id,
            "pickup_time": c.pickup_time,
            "time_window_mins": c.time_window_mins,
            "passengers": c.passengers,
            "max_detour_km": c.max_detour_km,
            "status": "active"
        }
    else:
        user_req_dict = {
            "id": current_user.id,
            "pickup_location_id": "csmt",
            "drop_location_id": "bkc",
            "pickup_time": "09:30",
            "time_window_mins": 25,
            "passengers": 1,
            "max_detour_km": 4.0,
            "status": "active"
        }

    engine = MatchingEngine()
    results = engine.find_matches_for_request(user_req_dict)

    # Cache matches for retrieval and acceptance
    for m in results:
        CACHE_MATCHES[m.match_id] = m
    LAST_RUN_MATCHES = results

    return results

@router.get("", response_model=List[MatchCandidateResult])
def get_current_matches(
    current_user: UserModel = Depends(get_current_user),
):
    """Retrieve the most recently calculated candidate matches. Strictly authenticated."""
    global LAST_RUN_MATCHES
    if not LAST_RUN_MATCHES:
        # Generate initial matches for default Mumbai corridor
        engine = MatchingEngine()
        default_req = {
            "id": current_user.id,
            "pickup_location_id": "csmt",
            "drop_location_id": "bkc",
            "pickup_time": "09:30",
            "time_window_mins": 25,
            "passengers": 1,
            "max_detour_km": 4.0,
            "status": "active"
        }
        LAST_RUN_MATCHES = engine.find_matches_for_request(default_req)
        for m in LAST_RUN_MATCHES:
            CACHE_MATCHES[m.match_id] = m

    return LAST_RUN_MATCHES

@router.get("/{match_id}", response_model=MatchCandidateResult)
def get_match_by_id(
    match_id: str,
    current_user: UserModel = Depends(get_current_user),
):
    """Retrieve single match candidate details. Strictly authenticated."""
    if match_id not in CACHE_MATCHES:
        found = next((m for m in LAST_RUN_MATCHES if m.match_id == match_id), None)
        if not found:
            raise HTTPException(status_code=404, detail="Match not found")
        CACHE_MATCHES[match_id] = found

    return CACHE_MATCHES[match_id]

@router.post("/{match_id}/accept", response_model=TripResponse)
def accept_match(
    match_id: str,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Accepts a candidate shared ride proposal.
    Strictly authenticated: Locks confirmed trip to authenticated user ID.
    Transitions match state into an active confirmed trip and adds it to 'My Trips'.
    """
    if match_id not in CACHE_MATCHES:
        # Try to find in LAST_RUN_MATCHES
        found = next((m for m in LAST_RUN_MATCHES if m.match_id == match_id), None)
        if not found:
            raise HTTPException(status_code=404, detail="Match offer is no longer valid.")
        CACHE_MATCHES[match_id] = found

    m = CACHE_MATCHES[match_id]

    # Check if a trip for this match already exists for this user
    existing = db.query(ConfirmedTripModel).filter(
        ConfirmedTripModel.match_id == match_id,
        ConfirmedTripModel.user_id == current_user.id
    ).first()
    if existing:
        if existing.status == "cancelled":
            existing.status = "upcoming"
            existing.cancellation_reason = None
            db.commit()
            db.refresh(existing)
        return existing

    u_pick = next((s for s in m.stops if s.is_user and s.type == "pickup"), m.stops[0])
    u_drop = next((s for s in m.stops if s.is_user and s.type == "dropoff"), m.stops[-1])

    trip_id = f"ROV-{uuid.uuid4().hex[:6].upper()}"
    new_trip = ConfirmedTripModel(
        id=trip_id,
        user_id=current_user.id,
        request_id=f"req_{current_user.id[:6]}",
        match_id=m.match_id,
        status="upcoming",
        cab_category=m.cab_category,
        vehicle_model=m.vehicle_model,
        vehicle_plate=m.vehicle_plate,
        driver_name=m.driver_name,
        driver_avatar=m.driver_avatar,
        driver_rating=m.driver_rating,
        pickup_name=u_pick.location_name,
        drop_name=u_drop.location_name,
        pickup_time=m.estimated_pickup_time,
        dropoff_time=m.estimated_dropoff_time,
        duration_min=m.total_journey_duration_min,
        distance_km=m.detour_km + 10.0,
        user_solo_fare=m.user_solo_fare,
        user_pooled_fare=m.user_pooled_fare,
        user_savings_amount=m.user_savings_amount,
        user_savings_pct=m.user_savings_pct,
        total_pooled_fare=m.total_pooled_fare,
        passengers_count=m.filled_seats,
        stops_json=[s.model_dump() for s in m.stops],
        co_passengers_json=m.co_passengers
    )

    db.add(new_trip)
    db.commit()
    db.refresh(new_trip)
    return new_trip

@router.post("/{match_id}/reject")
def reject_match(
    match_id: str,
    current_user: UserModel = Depends(get_current_user)
):
    """
    Rejects a candidate match and returns alternative available options.
    Strictly authenticated.
    """
    global LAST_RUN_MATCHES
    if match_id in CACHE_MATCHES:
        del CACHE_MATCHES[match_id]
    LAST_RUN_MATCHES = [m for m in LAST_RUN_MATCHES if m.match_id != match_id]
    return {
        "status": "rejected",
        "match_id": match_id,
        "remaining_alternatives_count": len(LAST_RUN_MATCHES),
        "message": "Match declined. Showing next best compatible journeys."
    }
