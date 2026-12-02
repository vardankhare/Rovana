"""
Administrator Operations Router (Day 8 Phase 4A).
Strictly protected by `get_current_admin` (validated JWT + active verified admin role).
Exposes platform analytics, trip management, user oversight/suspension,
and read-only booking/offer operational monitoring.
"""

from datetime import date
from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..auth_jwt import get_current_admin
from ..database import get_db
from ..models import UserModel
from ..schemas_normalized import (
    AdminSafetyIncidentAckRequest,
    TripAbortRequest,
    TripSafetyIncidentResponse,
)
from ..schemas_phase4a import (
    AdminPlatformAnalyticsResponse,
    AdminTripCancelRequest,
    AdminTripDetailResponse,
    AdminUserItemResponse,
    AdminUserReactivateRequest,
    AdminUserSuspendRequest,
    PaginatedAdminBookingsResponse,
    PaginatedAdminMatchOffersResponse,
    PaginatedAdminTripsResponse,
    PaginatedAdminUsersResponse,
)
from ..schemas_phase5d import AdminTrackingHealthResponse
from ..services import admin_ops_service, safety_service, tracking_diagnostics
from ..services.tracking_ws import tracking_ws_manager

router = APIRouter(
    prefix="/admin",
    tags=["Admin Operations"],
    dependencies=[Depends(get_current_admin)],
)


@router.get("/analytics", response_model=AdminPlatformAnalyticsResponse)
def get_admin_platform_analytics(
    db: Session = Depends(get_db),
):
    """Retrieve live platform operational analytics aggregated from normalized SQL tables."""
    return admin_ops_service.get_platform_analytics(db)


@router.get("/trips", response_model=PaginatedAdminTripsResponse)
def list_admin_trips(
    status: Optional[str] = Query(None),
    departure_date: Optional[date] = Query(None),
    q: Optional[str] = Query(None),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0, le=10000),
    db: Session = Depends(get_db),
):
    """List normalized shared trips for administrative supervision with pagination and filtering."""
    return admin_ops_service.list_admin_trips(
        db=db,
        status_filter=status,
        departure_date=departure_date,
        q=q,
        limit=limit,
        offset=offset,
    )


@router.get("/trips/{trip_id}", response_model=AdminTripDetailResponse)
def get_admin_trip_detail(
    trip_id: str,
    db: Session = Depends(get_db),
):
    """Inspect detailed trip occupancy, driver/vehicle verification, stops, and anonymized booking ledger."""
    return admin_ops_service.get_admin_trip_detail(db, trip_id)


@router.post("/trips/{trip_id}/cancel", response_model=AdminTripDetailResponse)
def admin_cancel_trip(
    trip_id: str,
    payload: AdminTripCancelRequest,
    admin_user: UserModel = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    """Cancel an upcoming/scheduled trip safely and propagate seat-releasing cancellations."""
    return admin_ops_service.admin_cancel_trip(
        db=db,
        admin_user=admin_user,
        trip_id=trip_id,
        reason=payload.reason,
    )


@router.post("/trips/{trip_id}/abort", response_model=AdminTripDetailResponse)
def admin_abort_trip(
    trip_id: str,
    payload: TripAbortRequest,
    admin_user: UserModel = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    """Safely abort an `in_progress` trip during emergencies or breakdowns."""
    return admin_ops_service.admin_abort_trip(
        db=db,
        admin_user=admin_user,
        trip_id=trip_id,
        reason=payload.reason,
        mark_vehicle_maintenance=payload.mark_vehicle_maintenance,
    )


@router.get("/users", response_model=PaginatedAdminUsersResponse)
def list_admin_users(
    role: Optional[str] = Query(None),
    is_active: Optional[bool] = Query(None),
    q: Optional[str] = Query(None),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0, le=10000),
    db: Session = Depends(get_db),
):
    """List user accounts with masked emails, role, activity counts, and linked driver state."""
    return admin_ops_service.list_admin_users(
        db=db,
        role_filter=role,
        is_active_filter=is_active,
        q=q,
        limit=limit,
        offset=offset,
    )


@router.post("/users/{user_id}/suspend", response_model=AdminUserItemResponse)
def suspend_user_account(
    user_id: str,
    payload: AdminUserSuspendRequest,
    admin_user: UserModel = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    """Suspend a non-admin user account, blocking authentication and operational matching eligibility."""
    return admin_ops_service.suspend_user_account(
        db=db,
        admin_user=admin_user,
        target_user_id=user_id,
        reason=payload.reason,
    )


@router.post("/users/{user_id}/reactivate", response_model=AdminUserItemResponse)
def reactivate_user_account(
    user_id: str,
    payload: Optional[AdminUserReactivateRequest] = None,
    admin_user: UserModel = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    """Reactivate a previously suspended user account."""
    return admin_ops_service.reactivate_user_account(
        db=db,
        admin_user=admin_user,
        target_user_id=user_id,
        note=payload.note if payload else None,
    )


@router.get("/bookings", response_model=PaginatedAdminBookingsResponse)
def list_admin_bookings(
    status: Optional[str] = Query(None),
    trip_id: Optional[str] = Query(None),
    q: Optional[str] = Query(None),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0, le=10000),
    db: Session = Depends(get_db),
):
    """Read-only booking oversight with redacted passenger labels, fare breakdowns, and cancellations."""
    return admin_ops_service.list_admin_bookings(
        db=db,
        status_filter=status,
        trip_id_filter=trip_id,
        q=q,
        limit=limit,
        offset=offset,
    )


@router.get("/match-offers", response_model=PaginatedAdminMatchOffersResponse)
def list_admin_match_offers(
    status: Optional[str] = Query(None),
    include_expired: bool = Query(True),
    q: Optional[str] = Query(None),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0, le=10000),
    db: Session = Depends(get_db),
):
    """Read-only match offer oversight tracking pending, accepted, cancelled, and expired offers."""
    return admin_ops_service.list_admin_match_offers(
        db=db,
        status_filter=status,
        include_expired=include_expired,
        q=q,
        limit=limit,
        offset=offset,
    )


@router.get("/tracking/health", response_model=AdminTrackingHealthResponse)
def get_admin_tracking_health(
    db: Session = Depends(get_db),
):
    """
    Privacy-safe aggregated live GPS tracking & WebSocket operational health snapshot.
    Strictly restricted to authenticated administrators (zero GPS coordinates or user PII).
    """
    return tracking_diagnostics.get_admin_tracking_health(
        db=db, ws_manager=tracking_ws_manager
    )


@router.get("/safety-incidents", response_model=List[TripSafetyIncidentResponse])
def list_admin_safety_incidents(
    status: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0, le=10000),
    db: Session = Depends(get_db),
):
    """List reported trip safety/emergency incidents for admin review."""
    return safety_service.admin_list_safety_incidents(
        db=db, status_filter=status, limit=limit, offset=offset
    )


@router.post(
    "/safety-incidents/{incident_id}/acknowledge",
    response_model=TripSafetyIncidentResponse,
)
def acknowledge_admin_safety_incident(
    incident_id: str,
    payload: AdminSafetyIncidentAckRequest,
    admin_user: UserModel = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    """Acknowledge or resolve a trip safety incident with optional resolution notes."""
    return safety_service.admin_acknowledge_safety_incident(
        db=db,
        admin_user=admin_user,
        incident_id=incident_id,
        payload=payload,
    )
