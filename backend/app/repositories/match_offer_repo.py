"""Repository queries and persistence operations for `match_offers`."""

from datetime import datetime, timedelta
from typing import List, Optional
from sqlalchemy.orm import Session, joinedload

from ..models import DriverModel, MatchOfferModel, RideRequestModel, TripModel, VehicleModel


def _utc(dt: datetime, tz) -> datetime:
    return dt.replace(tzinfo=tz) if dt.tzinfo is None else dt


def expire_stale_offers(
    db: Session,
    now_utc: datetime,
    requester_user_id: Optional[str] = None,
) -> int:
    """Transition pending offers past expires_at (or tied to non-active/ineligible targets) to 'expired'."""
    q = (
        db.query(MatchOfferModel)
        .options(
            joinedload(MatchOfferModel.requester_request).joinedload(RideRequestModel.user),
            joinedload(MatchOfferModel.candidate_request).joinedload(RideRequestModel.user),
            joinedload(MatchOfferModel.proposed_vehicle)
            .joinedload(VehicleModel.driver)
            .joinedload(DriverModel.user),
            joinedload(MatchOfferModel.target_trip)
            .joinedload(TripModel.driver)
            .joinedload(DriverModel.user),
            joinedload(MatchOfferModel.target_trip).joinedload(TripModel.vehicle),
        )
        .filter(MatchOfferModel.status == "pending")
    )
    if requester_user_id is not None:
        q = q.filter(MatchOfferModel.requester_user_id == requester_user_id)

    pending_offers = q.all()
    expired_count = 0
    for offer in pending_offers:
        exp = _utc(offer.expires_at, now_utc.tzinfo)
        should_expire = exp <= now_utc

        if not should_expire and offer.requester_request and offer.requester_request.status != "active":
            should_expire = True
        if (
            not should_expire
            and offer.requester_request
            and offer.requester_request.user
            and not bool(getattr(offer.requester_request.user, "is_active", True))
        ):
            should_expire = True
        if not should_expire and offer.candidate_request and offer.candidate_request.status != "active":
            should_expire = True
        if (
            not should_expire
            and offer.candidate_request
            and offer.candidate_request.user
            and not bool(getattr(offer.candidate_request.user, "is_active", True))
        ):
            should_expire = True
        if not should_expire and offer.proposed_vehicle is not None:
            if offer.proposed_vehicle.verification_status == "rejected" or offer.proposed_vehicle.status == "retired":
                should_expire = True
            elif (
                offer.proposed_vehicle.driver
                and offer.proposed_vehicle.driver.user
                and not bool(getattr(offer.proposed_vehicle.driver.user, "is_active", True))
            ):
                should_expire = True

        if not should_expire and offer.target_trip is not None:
            tr = offer.target_trip
            dep = _utc(tr.scheduled_departure_at, now_utc.tzinfo)
            req_seats = int(offer.requester_request.seat_count) if offer.requester_request else 1
            veh_cap = int(tr.vehicle.passenger_seat_capacity) if tr.vehicle else int(tr.seat_capacity)
            effective_cap = min(int(tr.seat_capacity), veh_cap)
            if tr.status not in ("scheduled", "upcoming"):
                should_expire = True
            elif dep + timedelta(minutes=15) <= now_utc:
                should_expire = True
            elif int(tr.seats_booked) + req_seats > effective_cap:
                should_expire = True
            elif tr.driver and tr.driver.verification_status == "rejected":
                should_expire = True
            elif (
                tr.driver
                and tr.driver.user
                and not bool(getattr(tr.driver.user, "is_active", True))
            ):
                should_expire = True
            elif tr.vehicle and (
                tr.vehicle.verification_status == "rejected" or tr.vehicle.status == "retired"
            ):
                should_expire = True

        if should_expire:
            offer.status = "expired"
            expired_count += 1

    if expired_count > 0:
        db.commit()
    return expired_count


def find_existing_pending_for_target(
    db: Session,
    requester_request_id: str,
    candidate_request_id: Optional[str],
    target_trip_id: Optional[str],
    now_utc: datetime,
) -> Optional[MatchOfferModel]:
    """Locate an active unexpired pending offer matching the same request + target."""
    q = db.query(MatchOfferModel).filter(
        MatchOfferModel.requester_request_id == requester_request_id,
        MatchOfferModel.status == "pending",
    )
    if candidate_request_id is not None:
        q = q.filter(MatchOfferModel.candidate_request_id == candidate_request_id)
    elif target_trip_id is not None:
        q = q.filter(MatchOfferModel.target_trip_id == target_trip_id)
    else:
        return None

    for offer in q.all():
        exp = offer.expires_at
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=now_utc.tzinfo)
        if exp > now_utc:
            return offer
    return None


def find_rejected_targets_for_request(
    db: Session,
    requester_request_id: str,
) -> tuple[set, set]:
    """Return sets of candidate_request_ids and target_trip_ids explicitly invalidated/rejected."""
    rows = (
        db.query(MatchOfferModel.candidate_request_id, MatchOfferModel.target_trip_id)
        .filter(
            MatchOfferModel.requester_request_id == requester_request_id,
            MatchOfferModel.status.in_(("rejected", "cancelled")),
        )
        .all()
    )
    cand_ids = {r[0] for r in rows if r[0] is not None}
    trip_ids = {r[1] for r in rows if r[1] is not None}
    return cand_ids, trip_ids


def get_by_id(db: Session, offer_id: str) -> Optional[MatchOfferModel]:
    """Fetch a single match offer with related vehicle/locations metadata."""
    return (
        db.query(MatchOfferModel)
        .options(
            joinedload(MatchOfferModel.proposed_vehicle),
            joinedload(MatchOfferModel.requester_request).joinedload(RideRequestModel.pickup_location),
            joinedload(MatchOfferModel.requester_request).joinedload(RideRequestModel.drop_location),
            joinedload(MatchOfferModel.candidate_request).joinedload(RideRequestModel.pickup_location),
            joinedload(MatchOfferModel.candidate_request).joinedload(RideRequestModel.drop_location),
            joinedload(MatchOfferModel.target_trip).joinedload(TripModel.origin_location),
            joinedload(MatchOfferModel.target_trip).joinedload(TripModel.destination_location),
        )
        .filter(MatchOfferModel.id == offer_id)
        .first()
    )


def list_for_user(
    db: Session,
    user_id: Optional[str],
    request_id: Optional[str] = None,
    status_filter: Optional[str] = None,
    include_expired: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> List[MatchOfferModel]:
    """Retrieve persisted match offers scoped to a user (or all for admin)."""
    q = db.query(MatchOfferModel).options(
        joinedload(MatchOfferModel.proposed_vehicle),
        joinedload(MatchOfferModel.candidate_request).joinedload(RideRequestModel.pickup_location),
        joinedload(MatchOfferModel.candidate_request).joinedload(RideRequestModel.drop_location),
        joinedload(MatchOfferModel.target_trip).joinedload(TripModel.origin_location),
        joinedload(MatchOfferModel.target_trip).joinedload(TripModel.destination_location),
    )
    if user_id is not None:
        q = q.filter(MatchOfferModel.requester_user_id == user_id)
    if request_id:
        q = q.filter(MatchOfferModel.requester_request_id == request_id)
    if status_filter:
        q = q.filter(MatchOfferModel.status == status_filter)
    elif not include_expired:
        q = q.filter(MatchOfferModel.status != "expired")

    return (
        q.order_by(MatchOfferModel.match_score.desc(), MatchOfferModel.created_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
