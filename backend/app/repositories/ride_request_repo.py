"""Repository queries for normalized `ride_requests`, open `trips`, and fleet `vehicles`."""

from datetime import datetime, timezone
from typing import List, Optional
from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from ..models import (
    DriverModel,
    MatchOfferModel,
    RideRequestModel,
    TripBookingModel,
    TripModel,
    UserModel,
    VehicleModel,
)


def create(db: Session, item: RideRequestModel) -> RideRequestModel:
    """Persist a new normalized ride request row."""
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


def get_by_id(db: Session, request_id: str) -> Optional[RideRequestModel]:
    """Fetch a normalized ride request along with pickup/drop locations."""
    return (
        db.query(RideRequestModel)
        .options(
            joinedload(RideRequestModel.pickup_location),
            joinedload(RideRequestModel.drop_location),
        )
        .filter(RideRequestModel.id == request_id)
        .first()
    )


def list_for_user(
    db: Session,
    user_id: Optional[str],
    status_filter: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
) -> List[RideRequestModel]:
    """List normalized ride requests scoped by user_id (or all if user_id is None for admin)."""
    q = db.query(RideRequestModel).options(
        joinedload(RideRequestModel.pickup_location),
        joinedload(RideRequestModel.drop_location),
    )
    if user_id is not None:
        q = q.filter(RideRequestModel.user_id == user_id)
    if status_filter:
        q = q.filter(RideRequestModel.status == status_filter)
    return (
        q.order_by(RideRequestModel.departure_at.desc(), RideRequestModel.created_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )


def expire_past_active_requests(db: Session, cutoff_utc: datetime) -> int:
    """
    Mark active requests whose departure window has elapsed as 'expired' before matching.
    Note: evaluates candidate rows cleanly in UTC to handle SQLite naive/aware timestamps safely.
    """
    active_rows = (
        db.query(RideRequestModel)
        .filter(RideRequestModel.status == "active")
        .all()
    )
    expired_count = 0
    for row in active_rows:
        dep = row.departure_at
        if dep.tzinfo is None:
            dep = dep.replace(tzinfo=cutoff_utc.tzinfo)
        from datetime import timedelta
        if dep + timedelta(minutes=row.time_window_mins) < cutoff_utc:
            row.status = "expired"
            expired_count += 1
    if expired_count > 0:
        db.commit()
    return expired_count


def list_eligible_peer_candidates(
    db: Session,
    exclude_user_id: str,
    exclude_request_id: str,
    window_start_utc: datetime,
    window_end_utc: datetime,
) -> List[RideRequestModel]:
    """
    Query active real user ride requests within a broad time window,
    strictly excluding the requester's own user_id/request_id and any candidate
    already paired into an active accepted Branch B peer match offer.
    """
    already_paired_cand_ids = (
        db.query(MatchOfferModel.candidate_request_id)
        .filter(
            MatchOfferModel.candidate_request_id.isnot(None),
            MatchOfferModel.target_trip_id.is_(None),
            MatchOfferModel.status == "accepted",
        )
        .scalar_subquery()
    )
    return (
        db.query(RideRequestModel)
        .join(RideRequestModel.user)
        .options(
            joinedload(RideRequestModel.pickup_location),
            joinedload(RideRequestModel.drop_location),
        )
        .filter(
            RideRequestModel.status == "active",
            RideRequestModel.id != exclude_request_id,
            RideRequestModel.user_id != exclude_user_id,
            RideRequestModel.departure_at >= window_start_utc,
            RideRequestModel.departure_at <= window_end_utc,
            UserModel.is_active == True,
            ~RideRequestModel.id.in_(already_paired_cand_ids),
        )
        .order_by(RideRequestModel.departure_at.asc(), RideRequestModel.id.asc())
        .all()
    )


def list_eligible_open_trips(
    db: Session,
    exclude_user_id: str,
    needed_seats: int,
    window_start_utc: datetime,
    window_end_utc: datetime,
    min_departure_cutoff_utc: Optional[datetime] = None,
    now_utc: Optional[datetime] = None,
) -> List[TripModel]:
    """
    Query open driver trips that have available capacity and verified active driver & vehicle
    with non-expired driver license, excluding trips operated/booked by requester or elapsed.
    """
    cutoff = now_utc or datetime.now(timezone.utc)
    already_booked_trip_ids = (
        db.query(TripBookingModel.trip_id)
        .filter(
            TripBookingModel.user_id == exclude_user_id,
            TripBookingModel.status.in_(("pending", "confirmed", "boarded")),
        )
        .scalar_subquery()
    )
    effective_win_start = (
        max(window_start_utc, min_departure_cutoff_utc)
        if min_departure_cutoff_utc is not None
        else window_start_utc
    )
    return (
        db.query(TripModel)
        .join(TripModel.driver)
        .join(DriverModel.user)
        .join(TripModel.vehicle)
        .options(
            joinedload(TripModel.driver).joinedload(DriverModel.user),
            joinedload(TripModel.vehicle),
            joinedload(TripModel.origin_location),
            joinedload(TripModel.destination_location),
            joinedload(TripModel.bookings).joinedload(TripBookingModel.ride_request),
            joinedload(TripModel.stops),
        )
        .filter(
            TripModel.status.in_(("scheduled", "upcoming")),
            TripModel.seats_booked + needed_seats <= TripModel.seat_capacity,
            TripModel.seats_booked + needed_seats <= VehicleModel.passenger_seat_capacity,
            TripModel.scheduled_departure_at >= effective_win_start,
            TripModel.scheduled_departure_at <= window_end_utc,
            DriverModel.status == "active",
            DriverModel.verification_status == "verified",
            or_(DriverModel.license_expiry.is_(None), DriverModel.license_expiry > cutoff),
            DriverModel.user_id != exclude_user_id,
            UserModel.is_active == True,
            VehicleModel.status == "active",
            VehicleModel.verification_status == "verified",
            ~TripModel.id.in_(already_booked_trip_ids),
        )
        .order_by(TripModel.scheduled_departure_at.asc(), TripModel.id.asc())
        .all()
    )


def list_active_verified_vehicles(
    db: Session, now_utc: Optional[datetime] = None
) -> List[VehicleModel]:
    """Return active verified vehicles belonging to active verified drivers with non-expired licenses."""
    cutoff = now_utc or datetime.now(timezone.utc)
    return (
        db.query(VehicleModel)
        .join(VehicleModel.driver)
        .join(DriverModel.user)
        .filter(
            VehicleModel.status == "active",
            VehicleModel.verification_status == "verified",
            DriverModel.status == "active",
            DriverModel.verification_status == "verified",
            or_(DriverModel.license_expiry.is_(None), DriverModel.license_expiry > cutoff),
            UserModel.is_active == True,
        )
        .order_by(VehicleModel.passenger_seat_capacity.asc(), VehicleModel.id.asc())
        .all()
    )
