"""
Normalized Ride Requests API Router (Day 6 Phase 2C).
Strictly authenticated with JWT ownership and relational validation.
"""

from typing import List, Optional
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from ..auth_jwt import get_current_user
from ..database import get_db
from ..models import UserModel
from ..schemas_normalized import NormalizedRideRequestCreate, NormalizedRideRequestResponse
from ..services import ride_request_service

router = APIRouter(prefix="/ride-requests", tags=["Normalized Ride Requests"])


@router.post(
    "",
    response_model=NormalizedRideRequestResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_normalized_ride_request(
    payload: NormalizedRideRequestCreate,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Create a validated normalized ride request strictly bound to the authenticated user."""
    return ride_request_service.create_user_ride_request(db, current_user, payload)


@router.get("", response_model=List[NormalizedRideRequestResponse])
def list_normalized_ride_requests(
    status_filter: Optional[str] = Query(None, alias="status"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List normalized ride requests owned by the authenticated user (or all for admin)."""
    return ride_request_service.list_user_ride_requests(
        db=db,
        current_user=current_user,
        status_filter=status_filter,
        limit=limit,
        offset=offset,
    )


@router.get("/{request_id}", response_model=NormalizedRideRequestResponse)
def get_normalized_ride_request(
    request_id: str,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Retrieve single normalized ride request enforcing owner/admin authorization."""
    return ride_request_service.get_authorized_ride_request(
        db=db,
        current_user=current_user,
        request_id=request_id,
        require_eligible_for_matching=False,
    )
