"""
Location directory service managing canonical Mumbai transit hubs and validation.
Does NOT fabricate arbitrary coordinates for unknown location identifiers.
"""

from typing import Tuple
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from ..locations import LOCATIONS
from ..models import LocationModel
from ..repositories import location_repo


def ensure_canonical_locations(db: Session) -> int:
    """
    Idempotently ensure canonical transit hubs from `app.locations.LOCATIONS`
    exist in the normalized `locations` table (geographic hubs only; zero fake users/requests).
    """
    existing_ids = location_repo.get_existing_ids(db)
    inserted = 0
    for loc in LOCATIONS:
        if loc.id in existing_ids:
            continue
        db.add(
            LocationModel(
                id=loc.id,
                code=loc.id.upper().replace("_", "-")[:32],
                name=loc.name,
                category=loc.category,
                latitude=loc.lat,
                longitude=loc.lng,
                address=loc.address,
                city="Mumbai",
                is_popular=bool(loc.popular),
                is_active=True,
            )
        )
        inserted += 1
    if inserted > 0:
        db.commit()
    return inserted


def validate_distinct_active_locations(
    db: Session,
    pickup_location_id: str,
    drop_location_id: str,
) -> Tuple[LocationModel, LocationModel]:
    """
    Validate that pickup and destination exist as active database locations and are distinct.
    Rejects missing, inactive, or identical location IDs instead of inventing fallback coordinates.
    """
    p_id = (pickup_location_id or "").strip()
    d_id = (drop_location_id or "").strip()
    if not p_id or not d_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Both pickup_location_id and drop_location_id are required.",
        )
    if p_id.lower() == d_id.lower():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Pickup and drop-off locations must be distinct.",
        )

    pickup = location_repo.get_active_by_id(db, p_id)
    if not pickup:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid or inactive pickup_location_id: '{p_id}'.",
        )

    drop = location_repo.get_active_by_id(db, d_id)
    if not drop:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid or inactive drop_location_id: '{d_id}'.",
        )

    return pickup, drop
