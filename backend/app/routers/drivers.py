"""
Driver Onboarding & Profile API Router (Day 7 Phase 3C).
Authenticated endpoints bound strictly to JWT user identity.
"""

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from ..auth_jwt import get_current_user
from ..database import get_db
from ..models import UserModel
from ..schemas_phase3c import (
    DriverPrivateProfileResponse,
    DriverProfileCreate,
    DriverProfileUpdate,
)
from ..services import fleet_service

router = APIRouter(prefix="/drivers", tags=["Driver Onboarding & Profile"])


@router.post(
    "",
    response_model=DriverPrivateProfileResponse,
    status_code=status.HTTP_201_CREATED,
)
def onboard_driver_profile(
    payload: DriverProfileCreate,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Register the authenticated user's own driver profile (starts as pending verification)."""
    return fleet_service.create_driver_profile(db, current_user, payload)


@router.get("/me", response_model=DriverPrivateProfileResponse)
def get_my_driver_profile(
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Retrieve the authenticated user's own driver profile and approval history."""
    return fleet_service.get_my_driver_profile(db, current_user)


@router.patch("/me", response_model=DriverPrivateProfileResponse)
def update_my_driver_profile(
    payload: DriverProfileUpdate,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Update allowed driver profile details or availability (cannot self-approve)."""
    return fleet_service.update_my_driver_profile(db, current_user, payload)
