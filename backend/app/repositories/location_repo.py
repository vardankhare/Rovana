"""Repository queries for normalized `locations` records."""

from typing import List, Optional
from sqlalchemy.orm import Session

from ..models import LocationModel


def get_active_by_id(db: Session, location_id: str) -> Optional[LocationModel]:
    """Fetch an active location by primary key."""
    return (
        db.query(LocationModel)
        .filter(LocationModel.id == location_id, LocationModel.is_active == True)  # noqa: E712
        .first()
    )


def list_active(db: Session) -> List[LocationModel]:
    """Return all active canonical transit locations ordered by popularity and name."""
    return (
        db.query(LocationModel)
        .filter(LocationModel.is_active == True)  # noqa: E712
        .order_by(LocationModel.is_popular.desc(), LocationModel.name.asc())
        .all()
    )


def get_existing_ids(db: Session) -> set:
    """Return set of all location IDs currently persisted."""
    return {row[0] for row in db.query(LocationModel.id).all()}
