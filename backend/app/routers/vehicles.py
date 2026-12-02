"""
Driver Vehicle Registration & Management API Router (Day 7 Phase 3C).
Ownership strictly scoped to the authenticated driver's profile.
"""

from typing import List
from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from ..auth_jwt import get_current_user
from ..database import get_db
from ..models import UserModel
from ..schemas_phase3c import (
    VehicleCreate,
    VehicleOwnerResponse,
    VehicleUpdate,
)
from ..services import fleet_service

router = APIRouter(prefix="/vehicles", tags=["Driver Vehicle Management"])


@router.post(
    "",
    response_model=VehicleOwnerResponse,
    status_code=status.HTTP_201_CREATED,
)
def register_vehicle(
    payload: VehicleCreate,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Register a vehicle under the authenticated driver's profile (starts pending review)."""
    return fleet_service.register_vehicle(db, current_user, payload)


@router.get("", response_model=List[VehicleOwnerResponse])
def list_my_vehicles(
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List vehicles owned strictly by the authenticated driver."""
    return fleet_service.list_my_vehicles(db, current_user)


@router.get("/{vehicle_id}", response_model=VehicleOwnerResponse)
def get_vehicle_details(
    vehicle_id: str,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Retrieve a single vehicle after enforcing owner/admin authorization."""
    return fleet_service.get_my_vehicle(db, current_user, vehicle_id)


@router.patch("/{vehicle_id}", response_model=VehicleOwnerResponse)
def update_vehicle_details(
    vehicle_id: str,
    payload: VehicleUpdate,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Update permitted vehicle details/status with capacity & active-trip protection."""
    return fleet_service.update_my_vehicle(db, current_user, vehicle_id, payload)
