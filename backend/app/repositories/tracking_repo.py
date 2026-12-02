"""
Repository data access for Phase 5A live trip tracking sessions & bounded location buffer.
"""

from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from ..models import (
    TripBookingModel,
    TripLocationPointModel,
    TripTrackingSessionModel,
)

MAX_RETAINED_POINTS_PER_TRIP = 20
MAX_LOCATION_RETENTION_MINUTES = 60


def get_session_by_trip_id(
    db: Session, trip_id: str
) -> Optional[TripTrackingSessionModel]:
    return (
        db.query(TripTrackingSessionModel)
        .filter(TripTrackingSessionModel.trip_id == trip_id)
        .first()
    )


def lock_session_for_write(
    db: Session, trip_id: str
) -> Optional[TripTrackingSessionModel]:
    q = db.query(TripTrackingSessionModel).filter(
        TripTrackingSessionModel.trip_id == trip_id
    )
    bind = db.get_bind()
    if bind is not None and bind.dialect.name != "sqlite":
        q = q.with_for_update()
    return q.first()


def count_points_for_trip(db: Session, trip_id: str) -> int:
    return int(
        db.query(func.count(TripLocationPointModel.id))
        .filter(TripLocationPointModel.trip_id == trip_id)
        .scalar()
        or 0
    )


def prune_points_for_trip(
    db: Session,
    trip_id: str,
    now_utc: datetime,
    max_points: int = MAX_RETAINED_POINTS_PER_TRIP,
    max_age_minutes: int = MAX_LOCATION_RETENTION_MINUTES,
) -> int:
    """
    Enforce bounded location retention per trip:
    1. Delete any buffered coordinate rows older than `max_age_minutes`.
    2. Keep at most the latest `max_points` buffered coordinates per trip.
    Returns number of pruned rows.
    """
    deleted = 0
    cutoff = now_utc - timedelta(minutes=max_age_minutes)

    deleted += (
        db.query(TripLocationPointModel)
        .filter(
            TripLocationPointModel.trip_id == trip_id,
            TripLocationPointModel.recorded_at < cutoff,
        )
        .delete(synchronize_session=False)
    )

    keep_ids = [
        row[0]
        for row in (
            db.query(TripLocationPointModel.id)
            .filter(TripLocationPointModel.trip_id == trip_id)
            .order_by(
                TripLocationPointModel.recorded_at.desc(),
                TripLocationPointModel.received_at.desc(),
                TripLocationPointModel.id.desc(),
            )
            .limit(max_points)
            .all()
        )
    ]

    if keep_ids:
        deleted += (
            db.query(TripLocationPointModel)
            .filter(
                TripLocationPointModel.trip_id == trip_id,
                TripLocationPointModel.id.notin_(keep_ids),
            )
            .delete(synchronize_session=False)
        )
    return int(deleted)


def purge_all_points_for_trip(db: Session, trip_id: str) -> int:
    """Remove all buffered GPS breadcrumbs for a terminated or cancelled trip."""
    return int(
        db.query(TripLocationPointModel)
        .filter(TripLocationPointModel.trip_id == trip_id)
        .delete(synchronize_session=False)
    )


def list_recent_points_for_trip(
    db: Session, trip_id: str, limit: int = 10
) -> List[TripLocationPointModel]:
    """Fetch recent GPS breadcrumbs for a trip ordered chronologically ascending."""
    safe_limit = max(1, min(MAX_RETAINED_POINTS_PER_TRIP, int(limit)))
    rows = (
        db.query(TripLocationPointModel)
        .filter(TripLocationPointModel.trip_id == trip_id)
        .order_by(TripLocationPointModel.recorded_at.desc())
        .limit(safe_limit)
        .all()
    )
    rows.reverse()
    return rows


def list_active_passenger_user_ids(db: Session, trip_id: str) -> List[str]:
    """Return distinct user IDs holding active ('confirmed' or 'boarded') bookings on trip."""
    rows = (
        db.query(TripBookingModel.user_id)
        .filter(
            TripBookingModel.trip_id == trip_id,
            TripBookingModel.status.in_(("confirmed", "boarded")),
        )
        .distinct()
        .all()
    )
    return [str(r[0]) for r in rows if r and r[0]]


def has_active_passenger_booking(db: Session, trip_id: str, user_id: str) -> bool:
    """
    True only when `user_id` holds an active (`confirmed` or `boarded`) booking on `trip_id`.
    Cancelled, pending, or unrelated users return False.
    """
    return (
        db.query(TripBookingModel.id)
        .filter(
            TripBookingModel.trip_id == trip_id,
            TripBookingModel.user_id == user_id,
            TripBookingModel.status.in_(("confirmed", "boarded")),
        )
        .first()
        is not None
    )
