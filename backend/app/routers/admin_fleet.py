"""
Administrator Fleet Verification & Approval API Router (Day 7 Phase 3C).
Strictly restricted to verified Administrator accounts via `get_current_admin`.
"""

from typing import List, Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..auth_jwt import get_current_admin
from ..database import get_db
from ..models import UserModel
from ..schemas_phase3c import (
    AdminDriverReviewItemResponse,
    AdminVehicleReviewItemResponse,
    DriverReviewActionRequest,
    VehicleReviewActionRequest,
)
from ..schemas_phase4a import AdminVehicleStatusRequest
from ..services import fleet_service

router = APIRouter(prefix="/admin/fleet", tags=["Admin Fleet Approval"])


@router.get("/drivers", response_model=List[AdminDriverReviewItemResponse])
def admin_list_driver_profiles(
    verification_status: Optional[str] = Query(None),
    approval_state: Optional[str] = Query(None),
    q: Optional[str] = Query(None),
    admin_user: UserModel = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    """List registered drivers for manual administrator verification review."""
    return fleet_service.admin_list_drivers(
        db,
        verification_status=verification_status,
        approval_state=approval_state,
        q=q,
    )


@router.get("/drivers/{driver_id}", response_model=AdminDriverReviewItemResponse)
def admin_get_driver_detail(
    driver_id: str,
    admin_user: UserModel = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    """Retrieve detailed driver profile, verification audit history, and linked vehicles."""
    return fleet_service.admin_get_driver_detail(db, driver_id)


@router.post(
    "/drivers/{driver_id}/review",
    response_model=AdminDriverReviewItemResponse,
)
def admin_review_driver(
    driver_id: str,
    payload: DriverReviewActionRequest,
    admin_user: UserModel = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    """Manually approve, reject, suspend, or reactivate a driver profile (blocks self-approval)."""
    return fleet_service.admin_review_driver(db, admin_user, driver_id, payload)


@router.get("/vehicles", response_model=List[AdminVehicleReviewItemResponse])
def admin_list_vehicles(
    verification_status: Optional[str] = Query(None),
    vehicle_status: Optional[str] = Query(None),
    q: Optional[str] = Query(None),
    admin_user: UserModel = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    """List registered vehicles for manual administrator verification review."""
    return fleet_service.admin_list_vehicles(
        db,
        verification_status=verification_status,
        vehicle_status=vehicle_status,
        q=q,
    )


@router.get("/vehicles/{vehicle_id}", response_model=AdminVehicleReviewItemResponse)
def admin_get_vehicle_detail(
    vehicle_id: str,
    admin_user: UserModel = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    """Retrieve detailed vehicle specification and verification history."""
    return fleet_service.admin_get_vehicle_detail(db, vehicle_id)


@router.post(
    "/vehicles/{vehicle_id}/review",
    response_model=AdminVehicleReviewItemResponse,
)
def admin_review_vehicle(
    vehicle_id: str,
    payload: VehicleReviewActionRequest,
    admin_user: UserModel = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    """Manually approve or reject a registered vehicle (blocks self-approval)."""
    return fleet_service.admin_review_vehicle(db, admin_user, vehicle_id, payload)


@router.post(
    "/vehicles/{vehicle_id}/status",
    response_model=AdminVehicleReviewItemResponse,
)
def admin_update_vehicle_status(
    vehicle_id: str,
    payload: AdminVehicleStatusRequest,
    admin_user: UserModel = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    """Update operational vehicle status (active/maintenance/inactive/retired) with conflict guards."""
    return fleet_service.admin_update_vehicle_status(
        db=db,
        admin_user=admin_user,
        vehicle_id=vehicle_id,
        target_status=payload.status,
        reason=payload.reason,
    )
