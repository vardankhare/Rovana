"""Repository SQL aggregation & paginated query helpers for Phase 4A Admin Operations."""

from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy import func, or_
from sqlalchemy.orm import Session, aliased, joinedload

from ..models import (
    DriverModel,
    LocationModel,
    MatchOfferModel,
    RideRequestModel,
    TripBookingModel,
    TripModel,
    UserModel,
    VehicleModel,
)
from . import match_offer_repo


MAX_SEARCH_LEN = 80


def sanitize_search_query(raw: Optional[str]) -> Optional[str]:
    """Validate and trim admin search query inputs safely without raising 500s on wildcards."""
    if raw is None:
        return None
    cleaned = raw.strip()
    if not cleaned:
        return None
    if len(cleaned) > MAX_SEARCH_LEN:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Search query must not exceed {MAX_SEARCH_LEN} characters.",
        )
    if any(ord(ch) < 32 for ch in cleaned):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Search query contains invalid control characters.",
        )
    return cleaned


def like_pattern(term: str) -> str:
    """Escape SQL LIKE metacharacters so user-supplied `%` or `_` are treated literally."""
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def fetch_platform_analytics_aggregates(
    db: Session,
    now_utc: datetime,
) -> Dict[str, Any]:
    """Run compact SQL GROUP BY / SUM aggregations across normalized tables."""
    # Ensure pending expired offers reflect accurate real-time expiry before aggregation
    match_offer_repo.expire_stale_offers(db, now_utc)

    # 1. Users grouped by role & is_active
    user_rows = (
        db.query(
            UserModel.role,
            UserModel.is_active,
            func.count(UserModel.id),
        )
        .group_by(UserModel.role, UserModel.is_active)
        .all()
    )

    # 2. Drivers grouped by status & verification_status
    driver_rows = (
        db.query(
            DriverModel.status,
            DriverModel.verification_status,
            func.count(DriverModel.id),
        )
        .group_by(DriverModel.status, DriverModel.verification_status)
        .all()
    )

    # 3. Vehicles grouped by status & verification_status
    vehicle_rows = (
        db.query(
            VehicleModel.status,
            VehicleModel.verification_status,
            func.count(VehicleModel.id),
        )
        .group_by(VehicleModel.status, VehicleModel.verification_status)
        .all()
    )

    # 4. Trips grouped by status with seat & pooled fare totals
    trip_rows = (
        db.query(
            TripModel.status,
            func.count(TripModel.id),
            func.coalesce(func.sum(TripModel.seat_capacity), 0),
            func.coalesce(func.sum(TripModel.seats_booked), 0),
            func.coalesce(func.sum(TripModel.total_pooled_fare_inr), 0),
        )
        .group_by(TripModel.status)
        .all()
    )

    # 5. Bookings grouped by status with savings totals
    booking_rows = (
        db.query(
            TripBookingModel.status,
            func.count(TripBookingModel.id),
            func.coalesce(func.sum(TripBookingModel.savings_amount_inr), 0),
        )
        .group_by(TripBookingModel.status)
        .all()
    )

    # 6. Ride requests grouped by status
    req_rows = (
        db.query(RideRequestModel.status, func.count(RideRequestModel.id))
        .group_by(RideRequestModel.status)
        .all()
    )

    # 7. Match offers grouped by status
    offer_rows = (
        db.query(MatchOfferModel.status, func.count(MatchOfferModel.id))
        .group_by(MatchOfferModel.status)
        .all()
    )

    return {
        "user_rows": user_rows,
        "driver_rows": driver_rows,
        "vehicle_rows": vehicle_rows,
        "trip_rows": trip_rows,
        "booking_rows": booking_rows,
        "req_rows": req_rows,
        "offer_rows": offer_rows,
    }


def list_admin_trips(
    db: Session,
    status_filter: Optional[str] = None,
    departure_date: Optional[date] = None,
    q: Optional[str] = None,
    limit: int = 20,
    offset: int = 0,
) -> Tuple[List[TripModel], int]:
    """Query paginated trips for admin oversight with status, UTC departure date, and search filters."""
    origin_loc = aliased(LocationModel)
    dest_loc = aliased(LocationModel)

    query = (
        db.query(TripModel)
        .outerjoin(origin_loc, TripModel.origin_location_id == origin_loc.id)
        .outerjoin(dest_loc, TripModel.destination_location_id == dest_loc.id)
        .outerjoin(TripModel.driver)
        .outerjoin(DriverModel.user)
        .outerjoin(TripModel.vehicle)
    )

    if status_filter:
        query = query.filter(TripModel.status == status_filter)

    if departure_date is not None:
        day_start = datetime(
            departure_date.year, departure_date.month, departure_date.day, tzinfo=timezone.utc
        )
        day_end = day_start + timedelta(days=1)
        query = query.filter(
            TripModel.scheduled_departure_at >= day_start,
            TripModel.scheduled_departure_at < day_end,
        )

    if q:
        pat = like_pattern(q)
        query = query.filter(
            or_(
                TripModel.id.ilike(pat, escape="\\"),
                origin_loc.name.ilike(pat, escape="\\"),
                dest_loc.name.ilike(pat, escape="\\"),
                VehicleModel.make_model.ilike(pat, escape="\\"),
                VehicleModel.category.ilike(pat, escape="\\"),
                UserModel.full_name.ilike(pat, escape="\\"),
            )
        )

    total = int(query.count())
    items = (
        query.options(
            joinedload(TripModel.driver).joinedload(DriverModel.user),
            joinedload(TripModel.vehicle),
            joinedload(TripModel.origin_location),
            joinedload(TripModel.destination_location),
            joinedload(TripModel.stops),
            joinedload(TripModel.bookings),
        )
        .order_by(TripModel.scheduled_departure_at.desc(), TripModel.created_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return items, total


def list_admin_users(
    db: Session,
    role_filter: Optional[str] = None,
    is_active_filter: Optional[bool] = None,
    q: Optional[str] = None,
    limit: int = 20,
    offset: int = 0,
) -> Tuple[List[UserModel], Dict[str, Tuple[int, int]], int]:
    """Query paginated users with safe identifier filtering and batched activity counts."""
    query = db.query(UserModel)

    if role_filter:
        query = query.filter(UserModel.role == role_filter)
    if is_active_filter is not None:
        query = query.filter(UserModel.is_active == is_active_filter)
    if q:
        pat = like_pattern(q)
        query = query.filter(
            or_(
                UserModel.id.ilike(pat, escape="\\"),
                UserModel.full_name.ilike(pat, escape="\\"),
                UserModel.email.ilike(pat, escape="\\"),
            )
        )

    total = int(query.count())
    users = (
        query.options(joinedload(UserModel.driver_profile).joinedload(DriverModel.vehicles))
        .order_by(UserModel.created_at.desc(), UserModel.id.asc())
        .offset(offset)
        .limit(limit)
        .all()
    )

    counts: Dict[str, Tuple[int, int]] = {}
    if users:
        uids = [str(u.id) for u in users]
        req_counts = dict(
            db.query(RideRequestModel.user_id, func.count(RideRequestModel.id))
            .filter(RideRequestModel.user_id.in_(uids))
            .group_by(RideRequestModel.user_id)
            .all()
        )
        bk_counts = dict(
            db.query(TripBookingModel.user_id, func.count(TripBookingModel.id))
            .filter(TripBookingModel.user_id.in_(uids))
            .group_by(TripBookingModel.user_id)
            .all()
        )
        for uid in uids:
            counts[uid] = (int(req_counts.get(uid, 0)), int(bk_counts.get(uid, 0)))

    return users, counts, total


def list_admin_bookings(
    db: Session,
    status_filter: Optional[str] = None,
    trip_id_filter: Optional[str] = None,
    q: Optional[str] = None,
    limit: int = 20,
    offset: int = 0,
) -> Tuple[List[TripBookingModel], int]:
    """Query paginated booking oversight rows joined with trip corridor info."""
    origin_loc = aliased(LocationModel)
    dest_loc = aliased(LocationModel)

    query = (
        db.query(TripBookingModel)
        .join(TripBookingModel.trip)
        .outerjoin(origin_loc, TripModel.origin_location_id == origin_loc.id)
        .outerjoin(dest_loc, TripModel.destination_location_id == dest_loc.id)
    )

    if status_filter:
        query = query.filter(TripBookingModel.status == status_filter)
    if trip_id_filter:
        query = query.filter(TripBookingModel.trip_id == trip_id_filter.strip())
    if q:
        pat = like_pattern(q)
        query = query.filter(
            or_(
                TripBookingModel.id.ilike(pat, escape="\\"),
                TripBookingModel.trip_id.ilike(pat, escape="\\"),
                origin_loc.name.ilike(pat, escape="\\"),
                dest_loc.name.ilike(pat, escape="\\"),
            )
        )

    total = int(query.count())
    items = (
        query.options(
            joinedload(TripBookingModel.trip).joinedload(TripModel.origin_location),
            joinedload(TripBookingModel.trip).joinedload(TripModel.destination_location),
            joinedload(TripBookingModel.ride_request).joinedload(RideRequestModel.pickup_location),
            joinedload(TripBookingModel.ride_request).joinedload(RideRequestModel.drop_location),
        )
        .order_by(TripBookingModel.created_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return items, total


def list_admin_match_offers(
    db: Session,
    now_utc: datetime,
    status_filter: Optional[str] = None,
    include_expired: bool = True,
    q: Optional[str] = None,
    limit: int = 20,
    offset: int = 0,
) -> Tuple[List[MatchOfferModel], int]:
    """Sync stale offer expiry cleanly and return paginated read-only offer oversight."""
    match_offer_repo.expire_stale_offers(db, now_utc)

    p_loc = aliased(LocationModel)
    d_loc = aliased(LocationModel)

    query = (
        db.query(MatchOfferModel)
        .join(MatchOfferModel.requester_request)
        .outerjoin(p_loc, RideRequestModel.pickup_location_id == p_loc.id)
        .outerjoin(d_loc, RideRequestModel.drop_location_id == d_loc.id)
    )

    if status_filter:
        query = query.filter(MatchOfferModel.status == status_filter)
    elif not include_expired:
        query = query.filter(MatchOfferModel.status != "expired")

    if q:
        pat = like_pattern(q)
        query = query.filter(
            or_(
                MatchOfferModel.id.ilike(pat, escape="\\"),
                MatchOfferModel.requester_request_id.ilike(pat, escape="\\"),
                MatchOfferModel.target_trip_id.ilike(pat, escape="\\"),
                p_loc.name.ilike(pat, escape="\\"),
                d_loc.name.ilike(pat, escape="\\"),
            )
        )

    total = int(query.count())
    items = (
        query.options(
            joinedload(MatchOfferModel.requester_request).joinedload(RideRequestModel.pickup_location),
            joinedload(MatchOfferModel.requester_request).joinedload(RideRequestModel.drop_location),
            joinedload(MatchOfferModel.requester_user),
        )
        .order_by(MatchOfferModel.created_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return items, total
