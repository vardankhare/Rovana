"""
Repository operations for transactional normalized bookings, shared trips, and atomic seat locking.
"""

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Dict, Iterator, List, Optional

from fastapi import HTTPException, status
from sqlalchemy import or_, text, update
from sqlalchemy.orm import Session, joinedload

from ..models import (
    DriverModel,
    MatchOfferModel,
    RideRequestModel,
    TripBookingModel,
    TripModel,
    TripStopModel,
    VehicleModel,
)


def _ensure_utc_repo(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


@contextmanager
def atomic_write_transaction(db: Session) -> Iterator[Session]:
    """
    Begin an explicit atomic write transaction safe for concurrent SQLite writers.
    - Ends any read-only snapshot transaction started earlier by FastAPI auth dependencies.
    - On SQLite, executes `BEGIN IMMEDIATE` before reading/updating capacity so competing
      writers serialize via `busy_timeout` instead of failing deferred lock upgrades.
    - Rolls back automatically on any exception.
    """
    if db.in_transaction():
        db.commit()

    conn = db.connection()
    if conn.dialect.name == "sqlite":
        raw_conn = getattr(conn.connection, "dbapi_connection", conn.connection)
        if not getattr(raw_conn, "in_transaction", False):
            conn.exec_driver_sql("BEGIN IMMEDIATE")

    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise


def get_offer_for_booking(
    db: Session,
    offer_id: str,
    *,
    for_update: bool = False,
) -> Optional[MatchOfferModel]:
    """Load MatchOffer with request, candidate request, proposed vehicle, and target trip."""
    q = (
        db.query(MatchOfferModel)
        .options(
            joinedload(MatchOfferModel.requester_request).joinedload(RideRequestModel.user),
            joinedload(MatchOfferModel.requester_request).joinedload(RideRequestModel.pickup_location),
            joinedload(MatchOfferModel.requester_request).joinedload(RideRequestModel.drop_location),
            joinedload(MatchOfferModel.candidate_request).joinedload(RideRequestModel.user),
            joinedload(MatchOfferModel.candidate_request).joinedload(RideRequestModel.pickup_location),
            joinedload(MatchOfferModel.candidate_request).joinedload(RideRequestModel.drop_location),
            joinedload(MatchOfferModel.proposed_vehicle)
            .joinedload(VehicleModel.driver)
            .joinedload(DriverModel.user),
            joinedload(MatchOfferModel.target_trip),
        )
        .filter(MatchOfferModel.id == offer_id)
    )
    if for_update and db.bind is not None and db.bind.dialect.name == "postgresql":
        q = q.with_for_update(of=MatchOfferModel)
    return q.first()


def lock_ride_request_for_write(
    db: Session, request_id: str
) -> Optional[RideRequestModel]:
    """Acquire row-level write lock on RideRequestModel cleanly on PostgreSQL."""
    q = db.query(RideRequestModel).filter(RideRequestModel.id == request_id)
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        q = q.with_for_update(of=RideRequestModel)
    return q.first()


def lock_ride_requests_for_write(
    db: Session, request_ids: List[str]
) -> Dict[str, RideRequestModel]:
    """Acquire deterministic sorted row locks across multiple ride requests to avoid deadlocks."""
    locked: Dict[str, RideRequestModel] = {}
    for req_id in sorted({rid for rid in request_ids if rid}):
        row = lock_ride_request_for_write(db, req_id)
        if row is not None:
            locked[req_id] = row
    return locked


def lock_driver_for_write(db: Session, driver_id: str) -> Optional[DriverModel]:
    """Acquire row-level write lock on DriverModel cleanly on PostgreSQL."""
    q = (
        db.query(DriverModel)
        .options(joinedload(DriverModel.user))
        .filter(DriverModel.id == driver_id)
    )
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        q = q.with_for_update(of=DriverModel)
    return q.first()


def lock_vehicle_for_write(db: Session, vehicle_id: str) -> Optional[VehicleModel]:
    """Acquire row-level write lock on VehicleModel cleanly on PostgreSQL."""
    q = (
        db.query(VehicleModel)
        .options(joinedload(VehicleModel.driver).joinedload(DriverModel.user))
        .filter(VehicleModel.id == vehicle_id)
    )
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        q = q.with_for_update(of=VehicleModel)
    return q.first()


def has_active_accepted_peer_offer_for_candidate(
    db: Session,
    candidate_request_id: str,
    exclude_offer_id: Optional[str] = None,
) -> bool:
    """Return True if another accepted Branch B peer offer already paired this candidate request."""
    q = db.query(MatchOfferModel.id).filter(
        MatchOfferModel.candidate_request_id == candidate_request_id,
        MatchOfferModel.target_trip_id.is_(None),
        MatchOfferModel.status == "accepted",
    )
    if exclude_offer_id:
        q = q.filter(MatchOfferModel.id != exclude_offer_id)
    return q.first() is not None


def has_overlapping_trip_for_driver_or_vehicle(
    db: Session,
    driver_id: str,
    vehicle_id: str,
    dep_utc: datetime,
    dur_min: int,
    exclude_trip_id: Optional[str] = None,
) -> bool:
    """Return True if driver or vehicle already holds an active trip overlapping [dep_utc, dep_utc+dur_min]."""
    buffer = timedelta(minutes=10)
    dep_norm = _ensure_utc_repo(dep_utc)
    cand_start = dep_norm - buffer
    cand_end = dep_norm + timedelta(minutes=max(10, int(dur_min))) + buffer

    q = db.query(TripModel).filter(
        TripModel.status.in_(("scheduled", "upcoming", "in_progress")),
        or_(
            TripModel.driver_id == driver_id,
            TripModel.vehicle_id == vehicle_id,
        ),
    )
    if exclude_trip_id:
        q = q.filter(TripModel.id != exclude_trip_id)

    for existing in q.all():
        ex_dep = _ensure_utc_repo(existing.scheduled_departure_at)
        ex_start = ex_dep - buffer
        ex_end = (
            _ensure_utc_repo(existing.estimated_arrival_at)
            if existing.estimated_arrival_at is not None
            else ex_dep + timedelta(minutes=max(10, int(existing.total_duration_min or 30)))
        ) + buffer
        if cand_start < ex_end and ex_start < cand_end:
            return True
    return False


def assert_no_overlapping_trip(
    db: Session,
    driver_id: str,
    vehicle_id: str,
    dep_utc: datetime,
    dur_min: int,
    exclude_trip_id: Optional[str] = None,
) -> None:
    """Raise 409 Conflict if driver or vehicle already has an overlapping active trip."""
    if has_overlapping_trip_for_driver_or_vehicle(
        db=db,
        driver_id=driver_id,
        vehicle_id=vehicle_id,
        dep_utc=dep_utc,
        dur_min=dur_min,
        exclude_trip_id=exclude_trip_id,
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Schedule conflict: driver or vehicle already has an overlapping active trip.",
        )


def get_booking_by_id(db: Session, booking_id: str) -> Optional[TripBookingModel]:
    """Load booking with full trip, driver/user, vehicle, locations, and ordered stops."""
    return (
        db.query(TripBookingModel)
        .options(
            joinedload(TripBookingModel.trip).joinedload(TripModel.driver).joinedload(DriverModel.user),
            joinedload(TripBookingModel.trip).joinedload(TripModel.vehicle),
            joinedload(TripBookingModel.trip).joinedload(TripModel.origin_location),
            joinedload(TripBookingModel.trip).joinedload(TripModel.destination_location),
            joinedload(TripBookingModel.trip).joinedload(TripModel.stops),
            joinedload(TripBookingModel.ride_request).joinedload(RideRequestModel.pickup_location),
            joinedload(TripBookingModel.ride_request).joinedload(RideRequestModel.drop_location),
        )
        .filter(TripBookingModel.id == booking_id)
        .first()
    )


def get_booking_by_offer_id(db: Session, offer_id: str) -> Optional[TripBookingModel]:
    return (
        db.query(TripBookingModel)
        .filter(TripBookingModel.match_offer_id == offer_id)
        .first()
    )


def get_active_booking_for_request(db: Session, ride_request_id: str) -> Optional[TripBookingModel]:
    return (
        db.query(TripBookingModel)
        .filter(
            TripBookingModel.ride_request_id == ride_request_id,
            TripBookingModel.status.in_(("pending", "confirmed", "boarded")),
        )
        .first()
    )


def get_active_booking_for_trip_user(
    db: Session, trip_id: str, user_id: str
) -> Optional[TripBookingModel]:
    return (
        db.query(TripBookingModel)
        .filter(
            TripBookingModel.trip_id == trip_id,
            TripBookingModel.user_id == user_id,
            TripBookingModel.status.in_(("pending", "confirmed", "boarded")),
        )
        .first()
    )


def list_bookings_for_user(
    db: Session,
    user_id: Optional[str],
    status_filter: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
) -> List[TripBookingModel]:
    q = db.query(TripBookingModel).options(
        joinedload(TripBookingModel.trip).joinedload(TripModel.driver).joinedload(DriverModel.user),
        joinedload(TripBookingModel.trip).joinedload(TripModel.vehicle),
        joinedload(TripBookingModel.trip).joinedload(TripModel.origin_location),
        joinedload(TripBookingModel.trip).joinedload(TripModel.destination_location),
        joinedload(TripBookingModel.trip).joinedload(TripModel.stops),
    )
    if user_id is not None:
        q = q.filter(TripBookingModel.user_id == user_id)
    if status_filter:
        q = q.filter(TripBookingModel.status == status_filter)
    return (
        q.order_by(TripBookingModel.created_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )


def lock_trip_for_write(db: Session, trip_id: str) -> Optional[TripModel]:
    """Fetch TripModel inside active write lock (uses FOR UPDATE on PostgreSQL)."""
    q = (
        db.query(TripModel)
        .options(
            joinedload(TripModel.driver).joinedload(DriverModel.user),
            joinedload(TripModel.vehicle),
            joinedload(TripModel.origin_location),
            joinedload(TripModel.destination_location),
        )
        .filter(TripModel.id == trip_id)
    )
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        q = q.with_for_update(of=TripModel)
    return q.first()


def get_trip_with_details(db: Session, trip_id: str) -> Optional[TripModel]:
    return (
        db.query(TripModel)
        .options(
            joinedload(TripModel.driver).joinedload(DriverModel.user),
            joinedload(TripModel.vehicle),
            joinedload(TripModel.origin_location),
            joinedload(TripModel.destination_location),
            joinedload(TripModel.stops),
            joinedload(TripModel.bookings).joinedload(TripBookingModel.ride_request).joinedload(RideRequestModel.pickup_location),
            joinedload(TripModel.bookings).joinedload(TripBookingModel.ride_request).joinedload(RideRequestModel.drop_location),
        )
        .filter(TripModel.id == trip_id)
        .first()
    )


def list_active_bookings_for_trip(db: Session, trip_id: str) -> List[TripBookingModel]:
    return (
        db.query(TripBookingModel)
        .options(
            joinedload(TripBookingModel.ride_request).joinedload(RideRequestModel.pickup_location),
            joinedload(TripBookingModel.ride_request).joinedload(RideRequestModel.drop_location),
        )
        .filter(
            TripBookingModel.trip_id == trip_id,
            TripBookingModel.status.in_(("pending", "confirmed", "boarded")),
        )
        .order_by(TripBookingModel.created_at.asc())
        .all()
    )


def list_active_stops_for_trip(db: Session, trip_id: str) -> List[TripStopModel]:
    return (
        db.query(TripStopModel)
        .filter(
            TripStopModel.trip_id == trip_id,
            TripStopModel.status != "cancelled",
        )
        .order_by(TripStopModel.sequence_order.asc())
        .all()
    )


def atomically_reserve_trip_seats(
    db: Session,
    trip_id: str,
    seats_needed: int,
    max_vehicle_passenger_capacity: int,
    now_utc: datetime,
) -> bool:
    """
    Execute conditional UPDATE verifying capacity & joinable trip status atomically in SQL.
    Returns True iff exactly one trip row satisfied capacity bounds and was incremented.
    """
    stmt = (
        update(TripModel)
        .where(
            TripModel.id == trip_id,
            TripModel.status.in_(("scheduled", "upcoming")),
            TripModel.seats_booked + seats_needed <= TripModel.seat_capacity,
            TripModel.seats_booked + seats_needed <= max_vehicle_passenger_capacity,
        )
        .values(
            seats_booked=TripModel.seats_booked + seats_needed,
            updated_at=now_utc,
        )
    )
    res = db.execute(stmt)
    return res.rowcount == 1


def atomically_mark_booking_cancelled(
    db: Session,
    booking_id: str,
    reason: Optional[str],
    now_utc: datetime,
    *,
    allow_boarded: bool = False,
) -> bool:
    """Conditional UPDATE transitioning eligible active booking -> cancelled exactly once."""
    allowed_src = ("pending", "confirmed", "boarded") if allow_boarded else ("pending", "confirmed")
    stmt = (
        update(TripBookingModel)
        .where(
            TripBookingModel.id == booking_id,
            TripBookingModel.status.in_(allowed_src),
        )
        .values(
            status="cancelled",
            cancelled_at=now_utc,
            cancellation_reason=reason,
            updated_at=now_utc,
        )
    )
    res = db.execute(stmt)
    return res.rowcount == 1


def atomically_release_trip_seats(
    db: Session,
    trip_id: str,
    seats_to_release: int,
    now_utc: datetime,
) -> bool:
    """Conditional UPDATE releasing seats safely without underflowing below 0."""
    stmt = (
        update(TripModel)
        .where(
            TripModel.id == trip_id,
            TripModel.seats_booked >= seats_to_release,
        )
        .values(
            seats_booked=TripModel.seats_booked - seats_to_release,
            updated_at=now_utc,
        )
    )
    res = db.execute(stmt)
    return res.rowcount == 1


def cancel_sibling_pending_offers(
    db: Session,
    ride_request_id: str,
    accepted_offer_id: str,
    now_utc: datetime,
) -> int:
    """Mark all other pending offers belonging to this matched ride request as cancelled."""
    stmt = (
        update(MatchOfferModel)
        .where(
            MatchOfferModel.requester_request_id == ride_request_id,
            MatchOfferModel.id != accepted_offer_id,
            MatchOfferModel.status == "pending",
        )
        .values(status="cancelled", updated_at=now_utc)
    )
    return db.execute(stmt).rowcount
