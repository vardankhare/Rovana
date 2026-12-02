"""
Service layer for creating, validating, and retrieving normalized `RideRequestModel` records.
Ownership is always derived from authenticated `UserModel` context.
"""

from datetime import datetime, timedelta, timezone
from typing import List, Optional
import uuid

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from ..models import RideRequestModel, UserModel
from ..repositories import ride_request_repo
from ..schemas_normalized import NormalizedRideRequestCreate
from .location_service import validate_distinct_active_locations
from .matching_config import normalize_luggage_tier


def ensure_utc(dt: datetime) -> datetime:
    """Normalize SQLite naive datetimes cleanly into UTC timezone-aware datetimes."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def create_user_ride_request(
    db: Session,
    current_user: UserModel,
    payload: NormalizedRideRequestCreate,
    now_utc: Optional[datetime] = None,
) -> RideRequestModel:
    """
    Create a validated normalized ride request strictly owned by `current_user`.
    Rejects past departure windows, invalid locations, identical routes, and invalid luggage tiers.
    """
    now = now_utc or datetime.now(timezone.utc)
    dep_utc = ensure_utc(payload.departure_at)

    # Reject departure requests stale by more than 5 minutes
    if dep_utc < now - timedelta(minutes=5):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Departure time cannot be in the past.",
        )

    try:
        luggage_tier = normalize_luggage_tier(payload.luggage_tier)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    pickup, drop = validate_distinct_active_locations(
        db, payload.pickup_location_id, payload.drop_location_id
    )

    ride_request = RideRequestModel(
        id=str(uuid.uuid4()),
        user_id=current_user.id,
        pickup_location_id=pickup.id,
        drop_location_id=drop.id,
        departure_at=dep_utc,
        time_window_mins=payload.time_window_mins,
        seat_count=payload.seat_count,
        max_detour_km=payload.max_detour_km,
        luggage_tier=luggage_tier,
        accessibility_needed=bool(payload.accessibility_needed),
        status="active",
    )
    created = ride_request_repo.create(db, ride_request)
    # Reload with locations populated
    return ride_request_repo.get_by_id(db, created.id) or created


def list_user_ride_requests(
    db: Session,
    current_user: UserModel,
    status_filter: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
    now_utc: Optional[datetime] = None,
) -> List[RideRequestModel]:
    """List normalized ride requests visible to `current_user` after expiring elapsed active requests."""
    now = now_utc or datetime.now(timezone.utc)
    ride_request_repo.expire_past_active_requests(db, now)

    allowed_statuses = {"active", "matched", "cancelled", "expired"}
    if status_filter and status_filter not in allowed_statuses:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid status filter '{status_filter}'. Allowed: {sorted(allowed_statuses)}.",
        )

    is_admin = getattr(current_user, "role", "commuter") == "admin"
    scoped_user_id = None if is_admin else current_user.id
    return ride_request_repo.list_for_user(
        db, user_id=scoped_user_id, status_filter=status_filter, limit=limit, offset=offset
    )


def get_authorized_ride_request(
    db: Session,
    current_user: UserModel,
    request_id: str,
    require_eligible_for_matching: bool = False,
    now_utc: Optional[datetime] = None,
) -> RideRequestModel:
    """
    Fetch a normalized ride request and enforce BOLA ownership (`owner or admin`).
    Optionally enforces that the request is currently active and unexpired.
    """
    now = now_utc or datetime.now(timezone.utc)
    req = ride_request_repo.get_by_id(db, request_id)
    if not req:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Normalized ride request not found.",
        )

    is_admin = getattr(current_user, "role", "commuter") == "admin"
    if not is_admin and req.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access forbidden: you do not have permission to access this ride request.",
        )

    if require_eligible_for_matching:
        if req.status != "active":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Ride request with status '{req.status}' is not eligible for matching.",
            )
        dep_utc = ensure_utc(req.departure_at)
        if dep_utc + timedelta(minutes=req.time_window_mins) < now:
            req.status = "expired"
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Ride request departure window has expired.",
            )

    return req
