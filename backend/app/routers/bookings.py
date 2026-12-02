"""
Normalized Bookings API Router (Day 6 Phase 2D).
Authenticated endpoints for listing, inspecting, and cancelling bookings atomically.
"""

from typing import List, Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..auth_jwt import get_current_user
from ..database import get_db
from ..models import UserModel
from ..schemas_normalized import BookingCancelRequest, BookingDetailResponse
from ..services import booking_service

router = APIRouter(prefix="/bookings", tags=["Normalized Bookings"])


@router.get("", response_model=List[BookingDetailResponse])
def list_my_bookings(
    status_filter: Optional[str] = Query(None, alias="status"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List normalized bookings belonging to the authenticated user (or all for admin)."""
    return booking_service.list_user_bookings(
        db=db,
        current_user=current_user,
        status_filter=status_filter,
        limit=limit,
        offset=offset,
    )


@router.get("/{booking_id}", response_model=BookingDetailResponse)
def get_booking_details(
    booking_id: str,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Retrieve a single authorized normalized booking with privacy-safe trip and stops."""
    return booking_service.get_authorized_booking(
        db=db,
        current_user=current_user,
        booking_id=booking_id,
    )


@router.post("/{booking_id}/cancel", response_model=BookingDetailResponse)
def cancel_booking(
    booking_id: str,
    payload: Optional[BookingCancelRequest] = None,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Atomically cancel an eligible booking, release trip seats, and preserve history."""
    reason = payload.reason if payload else None
    return booking_service.cancel_authorized_booking(
        db=db,
        current_user=current_user,
        booking_id=booking_id,
        reason=reason,
    )
