"""
Trips and Passenger Requests Router for Rovana Mobility.
Enforces strict JWT authentication, user data isolation, and BOLA prevention.
"""

from fastapi import APIRouter, Depends, HTTPException, status
import os
from sqlalchemy.orm import Session
from typing import List, Optional
import uuid

from ..database import get_db
from ..models import PassengerRequestModel, ConfirmedTripModel, UserModel
from ..schemas import (
    TripRequestCreate,
    TripRequestResponse,
    TripResponse,
    TripCancelRequest
)
from ..locations import find_or_create_location
from ..auth_jwt import get_current_user


def _require_non_production_legacy_route():
    if os.getenv("ENVIRONMENT", "development").strip().lower() == "production":
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="Legacy trips endpoint is disabled in production.",
        )


router = APIRouter(
    prefix="/trips",
    tags=["Trips"],
    dependencies=[Depends(_require_non_production_legacy_route)],
)

@router.post("/requests", response_model=TripRequestResponse, status_code=status.HTTP_201_CREATED)
def create_trip_request(
    payload: TripRequestCreate,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Create a new passenger shared ride request.
    Strictly authenticated: Binds request to the authenticated user ID.
    """
    if payload.pickup_location_id.strip().lower() == payload.drop_location_id.strip().lower():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Pickup and drop-off destinations must be distinct locations."
        )

    p_loc = find_or_create_location(payload.pickup_location_id)
    d_loc = find_or_create_location(payload.drop_location_id)

    req_id = f"req_{uuid.uuid4().hex[:8]}"
    db_item = PassengerRequestModel(
        id=req_id,
        user_id=current_user.id,
        passenger_name=current_user.full_name or "You",
        pickup_location_id=p_loc.id,
        pickup_name=p_loc.name,
        drop_location_id=d_loc.id,
        drop_name=d_loc.name,
        pickup_time=payload.pickup_time,
        time_window_mins=payload.time_window_mins,
        passengers=payload.passengers,
        max_detour_km=payload.max_detour_km,
        luggage=payload.luggage,
        accessibility_needed=payload.accessibility_needed,
        status="active"
    )
    db.add(db_item)
    db.commit()
    db.refresh(db_item)
    return db_item

@router.get("/requests", response_model=List[TripRequestResponse])
def list_trip_requests(
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    List trip requests.
    Enforces user isolation: Returns only the authenticated user's requests (or all if admin).
    """
    q = db.query(PassengerRequestModel)
    if getattr(current_user, "role", "commuter") != "admin":
        q = q.filter(PassengerRequestModel.user_id == current_user.id)
    return q.order_by(PassengerRequestModel.created_at.desc()).all()

@router.get("/requests/{req_id}", response_model=TripRequestResponse)
def get_trip_request(
    req_id: str,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Get single trip request by ID.
    Enforces BOLA authorization: Request must belong to user or admin.
    """
    item = db.query(PassengerRequestModel).filter(PassengerRequestModel.id == req_id).first()
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Trip request not found")

    if getattr(current_user, "role", "commuter") != "admin" and item.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access forbidden: You do not have permission to view this request."
        )

    return item

@router.get("", response_model=List[TripResponse])
def list_trips(
    status_filter: Optional[str] = None,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    List confirmed trips (Upcoming, Completed, Cancelled).
    Enforces user data privacy: Commuters see only their confirmed trips (and demo initial trips).
    Admins can inspect the entire fleet.
    """
    q = db.query(ConfirmedTripModel)

    if getattr(current_user, "role", "commuter") != "admin":
        # Commuter sees trips booked by their user account, or seeded prototype evaluation trips
        q = q.filter(
            (ConfirmedTripModel.user_id == current_user.id) |
            (ConfirmedTripModel.user_id == "usr_anonymous")
        )

    if status_filter:
        q = q.filter(ConfirmedTripModel.status == status_filter)

    return q.order_by(ConfirmedTripModel.created_at.desc()).all()

@router.get("/{trip_id}", response_model=TripResponse)
def get_trip(
    trip_id: str,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Get trip details.
    Enforces BOLA authorization: Must be trip owner or admin.
    """
    trip = db.query(ConfirmedTripModel).filter(ConfirmedTripModel.id == trip_id).first()
    if not trip:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Trip not found")

    is_admin = getattr(current_user, "role", "commuter") == "admin"
    is_owner = (trip.user_id == current_user.id) or (trip.user_id == "usr_anonymous")

    if not is_admin and not is_owner:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access forbidden: You do not have permission to view this trip."
        )

    return trip

@router.post("/{trip_id}/cancel", response_model=TripResponse)
def cancel_trip(
    trip_id: str,
    payload: TripCancelRequest,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Cancel an upcoming shared trip.
    Strictly verifies ownership: Prevents unauthorized trip cancellation (BOLA mitigation).
    """
    trip = db.query(ConfirmedTripModel).filter(ConfirmedTripModel.id == trip_id).first()
    if not trip:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Trip not found")

    is_admin = getattr(current_user, "role", "commuter") == "admin"
    is_owner = (trip.user_id == current_user.id) or (trip.user_id == "usr_anonymous")

    if not is_admin and not is_owner:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access forbidden: You are not authorized to cancel this trip."
        )

    if trip.status == "cancelled":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Trip is already cancelled.")

    if trip.status == "completed":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot cancel a completed trip.")

    trip.status = "cancelled"
    trip.cancellation_reason = payload.reason or f"Cancelled by {current_user.full_name}"
    db.commit()
    db.refresh(trip)
    return trip

@router.get("/{trip_id}/fare")
def get_trip_fare(
    trip_id: str,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Retrieve detailed fare allocation for a confirmed trip."""
    trip = db.query(ConfirmedTripModel).filter(ConfirmedTripModel.id == trip_id).first()
    if not trip:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Trip not found")

    is_admin = getattr(current_user, "role", "commuter") == "admin"
    is_owner = (trip.user_id == current_user.id) or (trip.user_id == "usr_anonymous")

    if not is_admin and not is_owner:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access forbidden: You do not have permission to view fare details for this trip."
        )

    return {
        "trip_id": trip.id,
        "cab_category": trip.cab_category,
        "total_pooled_fare": trip.total_pooled_fare,
        "user_solo_fare": trip.user_solo_fare,
        "user_pooled_fare": trip.user_pooled_fare,
        "user_savings_amount": trip.user_savings_amount,
        "user_savings_pct": trip.user_savings_pct,
        "passengers_count": trip.passengers_count,
        "disclaimer": "Demo fare — no real payment will be collected."
    }
