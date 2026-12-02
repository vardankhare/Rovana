"""
Normalized Shared Trips API Router (Day 6 Phase 2D).
Privacy-safe trip inspection for participants/driver and validated lifecycle transitions.
"""

from typing import List
from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from ..auth_jwt import get_current_user
from ..database import get_db
from ..models import UserModel
from ..schemas_normalized import (
    SharedTripDetailResponse,
    TripAbortRequest,
    TripSafetyIncidentResponse,
    TripSafetyReportRequest,
)
from ..services import booking_service, lifecycle_service, safety_service

router = APIRouter(prefix="/shared-trips", tags=["Normalized Shared Trips"])


@router.get("/{trip_id}", response_model=SharedTripDetailResponse)
def get_shared_trip_details(
    trip_id: str,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Retrieve shared trip details with privacy-safe anonymized participant summaries."""
    return booking_service.get_authorized_shared_trip(
        db=db,
        current_user=current_user,
        trip_id=trip_id,
    )


@router.post("/{trip_id}/start", response_model=SharedTripDetailResponse)
def start_shared_trip(
    trip_id: str,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Transition an eligible upcoming shared trip to `in_progress` (driver or admin)."""
    trip = lifecycle_service.transition_trip_status(
        db=db,
        current_user=current_user,
        trip_id=trip_id,
        target_status="in_progress",
    )
    return booking_service.serialize_shared_trip_detail(trip, str(current_user.id))


@router.post("/{trip_id}/complete", response_model=SharedTripDetailResponse)
def complete_shared_trip(
    trip_id: str,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Transition an active shared trip to `completed` (driver or admin)."""
    trip = lifecycle_service.transition_trip_status(
        db=db,
        current_user=current_user,
        trip_id=trip_id,
        target_status="completed",
    )
    return booking_service.serialize_shared_trip_detail(trip, str(current_user.id))


@router.post("/{trip_id}/abort", response_model=SharedTripDetailResponse)
def abort_shared_trip(
    trip_id: str,
    payload: TripAbortRequest,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Safely abort an `in_progress` trip (breakdown/emergency/ops failure; driver or admin)."""
    trip = lifecycle_service.abort_in_progress_trip(
        db=db,
        current_user=current_user,
        trip_id=trip_id,
        reason=payload.reason,
        mark_vehicle_maintenance=payload.mark_vehicle_maintenance,
    )
    return booking_service.serialize_shared_trip_detail(trip, str(current_user.id))


@router.post(
    "/{trip_id}/emergency",
    response_model=TripSafetyIncidentResponse,
    status_code=status.HTTP_201_CREATED,
)
def report_trip_emergency(
    trip_id: str,
    payload: TripSafetyReportRequest,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Record an authenticated trip safety/emergency report and notify available admins."""
    return safety_service.report_trip_emergency(
        db=db,
        current_user=current_user,
        trip_id=trip_id,
        payload=payload,
    )


@router.get("/{trip_id}/emergency", response_model=List[TripSafetyIncidentResponse])
def list_trip_emergencies(
    trip_id: str,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List safety incident reports for this trip scoped cleanly by participant/driver/admin role."""
    return safety_service.list_trip_emergencies(
        db=db,
        current_user=current_user,
        trip_id=trip_id,
    )
