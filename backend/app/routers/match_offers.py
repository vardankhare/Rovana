"""
Normalized Persistent Match Offers API Router (Day 6 Phase 2C).
Replaces in-memory match caches with database-backed discovery and offer lifecycle.
Booking acceptance and seat locking remain out of scope until Phase 2D.
"""

from typing import List, Optional
from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from ..auth_jwt import get_current_user
from ..database import get_db
from ..models import UserModel
from ..schemas_normalized import (
    BookingDetailResponse,
    MatchOfferInvalidateRequest,
    MatchOfferResponse,
    MatchOfferRunRequest,
    MatchOfferRunResponse,
)
from ..services import booking_service, matching_service

router = APIRouter(prefix="/match-offers", tags=["Persistent Match Offers"])


@router.post("/run", response_model=MatchOfferRunResponse)
def run_database_matching(
    payload: MatchOfferRunRequest,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Execute real database matching for an authorized, active normalized ride request
    and persist offers into `match_offers`.
    """
    return matching_service.run_matching_for_request(
        db=db,
        current_user=current_user,
        request_id=payload.request_id,
        max_results=payload.max_results,
    )


@router.get("", response_model=List[MatchOfferResponse])
def list_user_match_offers(
    request_id: Optional[str] = Query(None),
    status_filter: Optional[str] = Query(None, alias="status"),
    include_expired: bool = Query(False),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Retrieve persisted match offers belonging strictly to the authenticated user."""
    return matching_service.list_user_offers(
        db=db,
        current_user=current_user,
        request_id=request_id,
        status_filter=status_filter,
        include_expired=include_expired,
        limit=limit,
        offset=offset,
    )


@router.get("/{offer_id}", response_model=MatchOfferResponse)
def get_match_offer_details(
    offer_id: str,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Retrieve single persisted match offer details with strict ownership enforcement."""
    return matching_service.get_authorized_offer(
        db=db,
        current_user=current_user,
        offer_id=offer_id,
    )


@router.post("/{offer_id}/invalidate", response_model=MatchOfferResponse)
def invalidate_match_offer(
    offer_id: str,
    payload: Optional[MatchOfferInvalidateRequest] = None,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Safely cancel/expire an active pending match offer owned by the caller."""
    return matching_service.invalidate_user_offer(
        db=db,
        current_user=current_user,
        offer_id=offer_id,
    )


@router.post(
    "/{offer_id}/accept",
    response_model=BookingDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
def accept_match_offer(
    offer_id: str,
    response: Response,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Atomically accept an eligible persisted match offer, allocate seats safely under
    transaction locking, and return the confirmed booking (200 on idempotent retry).
    """
    booking, is_retry = booking_service.accept_match_offer(
        db=db,
        current_user=current_user,
        offer_id=offer_id,
    )
    if is_retry:
        response.status_code = status.HTTP_200_OK
    return booking
