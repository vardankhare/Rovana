"""
Driver Ride Publishing & Trip Lifecycle Router (Day 7 Phase 3C).
Restricted strictly to approved active drivers managing their own published trips.
"""

from typing import List, Optional
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from ..auth_jwt import get_current_user
from ..database import get_db
from ..models import UserModel
from ..schemas_normalized import TripAbortRequest
from ..schemas_phase3c import (
    DriverTripCancelRequest,
    DriverTripDetailResponse,
    DriverTripPublishCreate,
    DriverTripUpdate,
)
from ..services import driver_trip_service, lifecycle_service

router = APIRouter(prefix="/driver-trips", tags=["Driver Trip Publishing"])


@router.post(
    "",
    response_model=DriverTripDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
def publish_driver_trip(
    payload: DriverTripPublishCreate,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Publish a normalized shared trip using an approved driver's verified vehicle."""
    return driver_trip_service.publish_driver_trip(db, current_user, payload)


@router.get("", response_model=List[DriverTripDetailResponse])
def list_my_published_trips(
    status_filter: Optional[str] = Query(None, alias="status"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List normalized trips published by the authenticated driver."""
    return driver_trip_service.list_driver_trips(
        db=db,
        current_user=current_user,
        status_filter=status_filter,
        limit=limit,
        offset=offset,
    )


@router.get("/{trip_id}", response_model=DriverTripDetailResponse)
def get_my_published_trip(
    trip_id: str,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Retrieve a single published trip enforcing driver ownership."""
    return driver_trip_service.get_driver_trip(db, current_user, trip_id)


@router.patch("/{trip_id}", response_model=DriverTripDetailResponse)
def update_my_published_trip(
    trip_id: str,
    payload: DriverTripUpdate,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Update permitted fields of an upcoming published trip without stranding booked seats."""
    return driver_trip_service.update_driver_trip(db, current_user, trip_id, payload)


@router.post("/{trip_id}/cancel", response_model=DriverTripDetailResponse)
def cancel_my_published_trip(
    trip_id: str,
    payload: Optional[DriverTripCancelRequest] = None,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Cancel an upcoming published trip and cascade-cancel pending offers/bookings cleanly."""
    reason = payload.reason if payload else None
    return driver_trip_service.cancel_driver_trip(db, current_user, trip_id, reason)


@router.post("/{trip_id}/start", response_model=DriverTripDetailResponse)
def start_my_published_trip(
    trip_id: str,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Transition an eligible upcoming trip to 'in_progress'."""
    trip = lifecycle_service.transition_trip_status(
        db=db,
        current_user=current_user,
        trip_id=trip_id,
        target_status="in_progress",
    )
    return driver_trip_service.get_driver_trip(db, current_user, trip.id)


@router.post("/{trip_id}/complete", response_model=DriverTripDetailResponse)
def complete_my_published_trip(
    trip_id: str,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Transition an active trip to 'completed' and update driver statistics."""
    trip = lifecycle_service.transition_trip_status(
        db=db,
        current_user=current_user,
        trip_id=trip_id,
        target_status="completed",
    )
    return driver_trip_service.get_driver_trip(db, current_user, trip.id)


@router.post("/{trip_id}/abort", response_model=DriverTripDetailResponse)
def abort_my_published_trip(
    trip_id: str,
    payload: TripAbortRequest,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Safely abort an `in_progress` trip due to breakdown or emergency."""
    trip = lifecycle_service.abort_in_progress_trip(
        db=db,
        current_user=current_user,
        trip_id=trip_id,
        reason=payload.reason,
        mark_vehicle_maintenance=payload.mark_vehicle_maintenance,
    )
    return driver_trip_service.get_driver_trip(db, current_user, trip.id)
