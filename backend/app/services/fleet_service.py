"""
Driver Onboarding, Vehicle Management & Manual Admin Approval Service (Day 7 Phase 3C).
"""

from datetime import datetime, timezone
from typing import List, Optional
import uuid

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from ..models import (
    DriverModel,
    FleetApprovalLogModel,
    UserModel,
    VehicleModel,
)
from ..repositories import admin_ops_repo, booking_repo, fleet_repo, match_offer_repo, notification_repo
from . import notification_service, tracking_service
from ..schemas_phase3c import (
    AdminDriverReviewItemResponse,
    AdminFleetVehicleBrief,
    AdminVehicleReviewItemResponse,
    DriverPrivateProfileResponse,
    DriverProfileCreate,
    DriverProfileUpdate,
    DriverReviewActionRequest,
    FleetApprovalLogResponse,
    VehicleCreate,
    VehicleOwnerResponse,
    VehicleReviewActionRequest,
    VehicleUpdate,
    compute_driver_approval_state,
)
from .matching_config import LUGGAGE_UNITS
from .ride_request_service import ensure_utc


def _record_approval_log(
    db: Session,
    entity_type: str,
    entity_id: str,
    action: str,
    previous_status: Optional[str],
    new_status: str,
    actor_user_id: str,
    reason: Optional[str],
    now: datetime,
) -> FleetApprovalLogModel:
    entry = FleetApprovalLogModel(
        id=str(uuid.uuid4()),
        entity_type=entity_type,
        entity_id=entity_id,
        action=action,
        previous_status=previous_status,
        new_status=new_status,
        reason=reason,
        actor_user_id=actor_user_id,
        created_at=now,
    )
    db.add(entry)
    return entry


def serialize_driver_profile(
    db: Session, drv: DriverModel
) -> DriverPrivateProfileResponse:
    vehicles = list(drv.vehicles or [])
    verified_vehicles = [
        v
        for v in vehicles
        if v.status == "active" and v.verification_status == "verified"
    ]
    logs = fleet_repo.list_approval_logs_for_entity(db, "driver", drv.id)
    approval_state = compute_driver_approval_state(
        drv.status, drv.verification_status
    )
    return DriverPrivateProfileResponse(
        id=drv.id,
        license_number=drv.license_number,
        license_expiry=drv.license_expiry,
        experience_years=int(drv.experience_years or 0),
        home_city=drv.home_city or "Mumbai",
        bio=drv.bio,
        status=drv.status,
        verification_status=drv.verification_status,
        approval_state=approval_state,
        verified_at=drv.verified_at,
        review_notes=drv.review_notes,
        reviewed_at=drv.reviewed_at,
        rating=float(drv.rating),
        total_trips=int(drv.total_trips or 0),
        can_publish_rides=(
            drv.status == "active" and drv.verification_status == "verified"
        ),
        vehicles_count=len(vehicles),
        verified_vehicles_count=len(verified_vehicles),
        created_at=drv.created_at,
        updated_at=drv.updated_at,
        approval_logs=[FleetApprovalLogResponse.model_validate(l) for l in logs],
    )


def serialize_vehicle_owner(veh: VehicleModel) -> VehicleOwnerResponse:
    return VehicleOwnerResponse(
        id=veh.id,
        driver_id=veh.driver_id,
        category=veh.category,
        make_model=veh.make_model,
        plate_number=veh.plate_number,
        color=veh.color,
        fuel_type=veh.fuel_type,
        total_seat_capacity=int(veh.total_seat_capacity),
        passenger_seat_capacity=int(veh.passenger_seat_capacity),
        luggage_capacity=int(veh.luggage_capacity),
        wheelchair_accessible=bool(veh.wheelchair_accessible),
        status=veh.status,
        verification_status=veh.verification_status,
        is_eligible_for_trips=(
            veh.status == "active" and veh.verification_status == "verified"
        ),
        verified_at=veh.verified_at,
        review_notes=veh.review_notes,
        reviewed_at=veh.reviewed_at,
        created_at=veh.created_at,
        updated_at=veh.updated_at,
    )


def create_driver_profile(
    db: Session,
    current_user: UserModel,
    payload: DriverProfileCreate,
    now_utc: Optional[datetime] = None,
) -> DriverPrivateProfileResponse:
    now = now_utc or datetime.now(timezone.utc)
    caller_id = str(current_user.id)

    if payload.license_expiry is not None and ensure_utc(payload.license_expiry) <= now:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Driver license expiry date must be in the future.",
        )

    if fleet_repo.get_driver_by_user_id(db, caller_id):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A driver profile already exists for this user account.",
        )

    if fleet_repo.get_driver_by_license(db, payload.license_number):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This driver license number is already registered with another account.",
        )

    with booking_repo.atomic_write_transaction(db):
        drv = DriverModel(
            id=str(uuid.uuid4()),
            user_id=caller_id,
            license_number=payload.license_number,
            license_expiry=payload.license_expiry,
            experience_years=int(payload.experience_years),
            home_city=payload.home_city,
            bio=payload.bio,
            status="pending_verification",
            verification_status="pending",
            verified_at=None,
            rating=5.0,
            total_trips=0,
            created_at=now,
            updated_at=now,
        )
        db.add(drv)
        db.flush()
        log_entry = _record_approval_log(
            db=db,
            entity_type="driver",
            entity_id=drv.id,
            action="submitted",
            previous_status=None,
            new_status="pending_verification:pending",
            actor_user_id=caller_id,
            reason="Initial driver onboarding profile submitted",
            now=now,
        )
        created_drv_id = drv.id
        created_log_id = log_entry.id

    admin_uids = notification_repo.list_active_admin_user_ids(db, exclude_user_id=caller_id)
    if admin_uids:
        notification_service.dispatch_safe_batch(
            db,
            [
                notification_service.PendingNotificationSpec(
                    user_id=adm_uid,
                    category="admin_ops",
                    event_key="admin_driver_review_needed",
                    title="Driver Onboarding Review Needed",
                    message=f"A driver applicant in {payload.home_city} ({payload.experience_years}y exp) submitted a profile for verification.",
                    related_entity_type="admin_fleet",
                    related_entity_id=created_drv_id,
                    dedupe_key=f"admin_drv_review:{created_log_id}:{adm_uid}",
                    metadata={"entity": "driver", "city": payload.home_city},
                )
                for adm_uid in admin_uids
            ],
            now,
        )

    reloaded = fleet_repo.get_driver_by_user_id(db, caller_id)
    assert reloaded is not None
    return serialize_driver_profile(db, reloaded)


def get_my_driver_profile(
    db: Session, current_user: UserModel
) -> DriverPrivateProfileResponse:
    drv = fleet_repo.get_driver_by_user_id(db, str(current_user.id))
    if not drv:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Driver profile not found. Complete driver onboarding first.",
        )
    return serialize_driver_profile(db, drv)


def update_my_driver_profile(
    db: Session,
    current_user: UserModel,
    payload: DriverProfileUpdate,
    now_utc: Optional[datetime] = None,
) -> DriverPrivateProfileResponse:
    now = now_utc or datetime.now(timezone.utc)
    caller_id = str(current_user.id)

    drv = fleet_repo.get_driver_by_user_id(db, caller_id)
    if not drv:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Driver profile not found.",
        )

    if payload.license_expiry is not None and ensure_utc(payload.license_expiry) <= now:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Driver license expiry date must be in the future.",
        )

    if payload.license_number is not None and fleet_repo.get_driver_by_license(
        db, payload.license_number, exclude_driver_id=drv.id
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This driver license number is already assigned to another driver.",
        )

    prev_combined = f"{drv.status}:{drv.verification_status}"

    with booking_repo.atomic_write_transaction(db):
        locked = fleet_repo.get_driver_by_id(db, drv.id)
        assert locked is not None

        if locked.status == "suspended" and payload.status is not None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Suspended drivers cannot self-reactivate. Contact an administrator.",
            )
        if locked.status == "suspended" and payload.resubmit_for_review:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Suspended driver accounts require administrator reactivation.",
            )

        if payload.status is not None:
            if locked.verification_status != "verified":
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Drivers cannot activate or self-approve before administrator verification.",
                )
            locked.status = payload.status

        license_changed = (
            payload.license_number is not None
            and payload.license_number != locked.license_number
        )
        if payload.license_number is not None:
            locked.license_number = payload.license_number
        if "license_expiry" in payload.model_fields_set:
            locked.license_expiry = payload.license_expiry
        if payload.experience_years is not None:
            locked.experience_years = int(payload.experience_years)
        if payload.home_city is not None:
            locked.home_city = payload.home_city
        if "bio" in payload.model_fields_set:
            locked.bio = payload.bio

        action_name = "updated"
        resubmit_log_id: Optional[str] = None
        if license_changed or (
            payload.resubmit_for_review and locked.verification_status == "rejected"
        ):
            locked.verification_status = "pending"
            locked.status = "pending_verification"
            locked.verified_at = None
            action_name = "submitted"

        locked.updated_at = now
        new_combined = f"{locked.status}:{locked.verification_status}"
        if new_combined != prev_combined or action_name == "submitted":
            log_entry = _record_approval_log(
                db=db,
                entity_type="driver",
                entity_id=locked.id,
                action=action_name,
                previous_status=prev_combined,
                new_status=new_combined,
                actor_user_id=caller_id,
                reason="Driver profile updated or resubmitted for manual verification",
                now=now,
            )
            if action_name == "submitted":
                resubmit_log_id = log_entry.id

    if resubmit_log_id:
        admin_uids = notification_repo.list_active_admin_user_ids(db, exclude_user_id=caller_id)
        notification_service.dispatch_safe_batch(
            db,
            [
                notification_service.PendingNotificationSpec(
                    user_id=adm_uid,
                    category="admin_ops",
                    event_key="admin_driver_review_needed",
                    title="Driver Re-Verification Requested",
                    message="A driver updated license details or resubmitted their profile for approval.",
                    related_entity_type="admin_fleet",
                    related_entity_id=drv.id,
                    dedupe_key=f"admin_drv_review:{resubmit_log_id}:{adm_uid}",
                    metadata={"entity": "driver"},
                )
                for adm_uid in admin_uids
            ],
            now,
        )

    reloaded = fleet_repo.get_driver_by_id(db, drv.id)
    assert reloaded is not None
    return serialize_driver_profile(db, reloaded)


def register_vehicle(
    db: Session,
    current_user: UserModel,
    payload: VehicleCreate,
    now_utc: Optional[datetime] = None,
) -> VehicleOwnerResponse:
    now = now_utc or datetime.now(timezone.utc)
    caller_id = str(current_user.id)

    drv = fleet_repo.get_driver_by_user_id(db, caller_id)
    if not drv:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Driver profile required before registering a vehicle.",
        )
    if drv.status == "suspended":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Suspended driver profiles cannot register new vehicles.",
        )

    if fleet_repo.get_vehicle_by_plate(db, payload.plate_number):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A vehicle with this license plate number is already registered.",
        )

    with booking_repo.atomic_write_transaction(db):
        veh = VehicleModel(
            id=str(uuid.uuid4()),
            driver_id=drv.id,
            category=payload.category,
            make_model=payload.make_model,
            plate_number=payload.plate_number,
            color=payload.color,
            fuel_type=payload.fuel_type,
            total_seat_capacity=int(payload.total_seat_capacity),
            passenger_seat_capacity=int(payload.passenger_seat_capacity),
            luggage_capacity=int(payload.luggage_capacity),
            wheelchair_accessible=bool(payload.wheelchair_accessible),
            status="active",
            verification_status="pending",
            verified_at=None,
            created_at=now,
            updated_at=now,
        )
        db.add(veh)
        db.flush()
        log_entry = _record_approval_log(
            db=db,
            entity_type="vehicle",
            entity_id=veh.id,
            action="submitted",
            previous_status=None,
            new_status="active:pending",
            actor_user_id=caller_id,
            reason="Vehicle registered for manual verification",
            now=now,
        )
        created_veh_id = veh.id
        created_log_id = log_entry.id

    admin_uids = notification_repo.list_active_admin_user_ids(db, exclude_user_id=caller_id)
    if admin_uids:
        notification_service.dispatch_safe_batch(
            db,
            [
                notification_service.PendingNotificationSpec(
                    user_id=adm_uid,
                    category="admin_ops",
                    event_key="admin_vehicle_review_needed",
                    title="Vehicle Verification Requested",
                    message=f"New {payload.category} ({payload.make_model}) registered and awaiting verification.",
                    related_entity_type="admin_fleet",
                    related_entity_id=created_veh_id,
                    dedupe_key=f"admin_veh_review:{created_log_id}:{adm_uid}",
                    metadata={"entity": "vehicle", "category": payload.category},
                )
                for adm_uid in admin_uids
            ],
            now,
        )

    reloaded = fleet_repo.get_vehicle_by_id(db, veh.id)
    assert reloaded is not None
    return serialize_vehicle_owner(reloaded)


def list_my_vehicles(
    db: Session, current_user: UserModel
) -> List[VehicleOwnerResponse]:
    drv = fleet_repo.get_driver_by_user_id(db, str(current_user.id))
    if not drv:
        return []
    vehicles = fleet_repo.list_vehicles_for_driver(db, drv.id)
    return [serialize_vehicle_owner(v) for v in vehicles]


def get_authorized_vehicle(
    db: Session, current_user: UserModel, vehicle_id: str
) -> VehicleModel:
    veh = fleet_repo.get_vehicle_by_id(db, vehicle_id)
    if not veh:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Vehicle not found.",
        )
    is_admin = getattr(current_user, "role", "commuter") == "admin"
    owner_uid = veh.driver.user_id if veh.driver else None
    if not is_admin and owner_uid != str(current_user.id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access forbidden: you do not own this vehicle.",
        )
    return veh


def get_my_vehicle(
    db: Session, current_user: UserModel, vehicle_id: str
) -> VehicleOwnerResponse:
    veh = get_authorized_vehicle(db, current_user, vehicle_id)
    return serialize_vehicle_owner(veh)


def update_my_vehicle(
    db: Session,
    current_user: UserModel,
    vehicle_id: str,
    payload: VehicleUpdate,
    now_utc: Optional[datetime] = None,
) -> VehicleOwnerResponse:
    now = now_utc or datetime.now(timezone.utc)
    caller_id = str(current_user.id)
    veh = get_authorized_vehicle(db, current_user, vehicle_id)

    if payload.plate_number is not None and fleet_repo.get_vehicle_by_plate(
        db, payload.plate_number, exclude_vehicle_id=veh.id
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This license plate number is already registered with another vehicle.",
        )

    new_total = (
        payload.total_seat_capacity
        if payload.total_seat_capacity is not None
        else int(veh.total_seat_capacity)
    )
    new_pax = (
        payload.passenger_seat_capacity
        if payload.passenger_seat_capacity is not None
        else int(veh.passenger_seat_capacity)
    )
    if new_pax >= new_total:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Passenger seat capacity must be strictly less than total seat capacity.",
        )

    active_trips = fleet_repo.list_active_trips_using_vehicle(db, veh.id)
    if payload.status is not None and payload.status != "active" and active_trips:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot deactivate or maintain a vehicle assigned to active/upcoming trips. Cancel or complete those trips first.",
        )

    new_luggage = (
        payload.luggage_capacity
        if payload.luggage_capacity is not None
        else int(veh.luggage_capacity)
    )
    new_access = (
        payload.wheelchair_accessible
        if payload.wheelchair_accessible is not None
        else bool(veh.wheelchair_accessible)
    )

    for tr in active_trips:
        if new_pax < max(int(tr.seat_capacity), int(tr.seats_booked)):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot reduce vehicle passenger seat capacity below active trip commitments.",
            )
        if not new_access and (
            tr.accessibility_available
            or any(
                b.status in ("pending", "confirmed", "boarded")
                and b.ride_request is not None
                and b.ride_request.accessibility_needed
                for b in (tr.bookings or [])
            )
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot remove wheelchair accessibility while active trips/bookings require it.",
            )
        booked_luggage = sum(
            LUGGAGE_UNITS.get(b.ride_request.luggage_tier, 1)
            for b in (tr.bookings or [])
            if b.status in ("pending", "confirmed", "boarded") and b.ride_request is not None
        )
        if new_luggage < booked_luggage:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot reduce luggage capacity below booked passenger requirements.",
            )

    prev_combined = f"{veh.status}:{veh.verification_status}"
    structural_change = any(
        [
            payload.category is not None and payload.category != veh.category,
            payload.make_model is not None and payload.make_model != veh.make_model,
            payload.plate_number is not None and payload.plate_number != veh.plate_number,
            payload.total_seat_capacity is not None
            and payload.total_seat_capacity != veh.total_seat_capacity,
            payload.passenger_seat_capacity is not None
            and payload.passenger_seat_capacity != veh.passenger_seat_capacity,
            payload.luggage_capacity is not None
            and payload.luggage_capacity > int(veh.luggage_capacity),
            payload.wheelchair_accessible is True and not bool(veh.wheelchair_accessible),
        ]
    )

    with booking_repo.atomic_write_transaction(db):
        locked = fleet_repo.get_vehicle_by_id(db, veh.id)
        assert locked is not None
        if payload.category is not None:
            locked.category = payload.category
        if payload.make_model is not None:
            locked.make_model = payload.make_model
        if payload.plate_number is not None:
            locked.plate_number = payload.plate_number
        if "color" in payload.model_fields_set:
            locked.color = payload.color
        if payload.fuel_type is not None:
            locked.fuel_type = payload.fuel_type
        locked.total_seat_capacity = int(new_total)
        locked.passenger_seat_capacity = int(new_pax)
        locked.luggage_capacity = int(new_luggage)
        locked.wheelchair_accessible = bool(new_access)
        if payload.status is not None:
            locked.status = payload.status

        if structural_change and locked.verification_status in ("verified", "rejected"):
            locked.verification_status = "pending"
            locked.verified_at = None

        locked.updated_at = now
        new_combined = f"{locked.status}:{locked.verification_status}"
        reverify_log_id: Optional[str] = None
        if new_combined != prev_combined or structural_change:
            log_entry = _record_approval_log(
                db=db,
                entity_type="vehicle",
                entity_id=locked.id,
                action="updated",
                previous_status=prev_combined,
                new_status=new_combined,
                actor_user_id=caller_id,
                reason="Vehicle details updated",
                now=now,
            )
            if structural_change and locked.verification_status == "pending":
                reverify_log_id = log_entry.id

    if reverify_log_id:
        admin_uids = notification_repo.list_active_admin_user_ids(db, exclude_user_id=caller_id)
        notification_service.dispatch_safe_batch(
            db,
            [
                notification_service.PendingNotificationSpec(
                    user_id=adm_uid,
                    category="admin_ops",
                    event_key="admin_vehicle_review_needed",
                    title="Vehicle Re-Verification Requested",
                    message=f"{veh.make_model} ({veh.category}) details changed and require verification.",
                    related_entity_type="admin_fleet",
                    related_entity_id=veh.id,
                    dedupe_key=f"admin_veh_review:{reverify_log_id}:{adm_uid}",
                    metadata={"entity": "vehicle", "category": veh.category},
                )
                for adm_uid in admin_uids
            ],
            now,
        )

    reloaded = fleet_repo.get_vehicle_by_id(db, veh.id)
    assert reloaded is not None
    return serialize_vehicle_owner(reloaded)


def _serialize_admin_driver(
    db: Session, drv: DriverModel
) -> AdminDriverReviewItemResponse:
    logs = fleet_repo.list_approval_logs_for_entity(db, "driver", drv.id)
    vehs = sorted(list(drv.vehicles or []), key=lambda v: v.created_at, reverse=True)
    return AdminDriverReviewItemResponse(
        id=drv.id,
        driver_display_name=drv.user.full_name if drv.user else "Driver",
        home_city=drv.home_city or "Mumbai",
        experience_years=int(drv.experience_years or 0),
        license_number=drv.license_number,
        license_expiry=drv.license_expiry,
        status=drv.status,
        verification_status=drv.verification_status,
        approval_state=compute_driver_approval_state(
            drv.status, drv.verification_status
        ),
        verified_at=drv.verified_at,
        review_notes=drv.review_notes,
        reviewed_at=drv.reviewed_at,
        rating=float(drv.rating),
        total_trips=int(drv.total_trips or 0),
        vehicles_count=len(vehs),
        vehicles=[
            AdminFleetVehicleBrief(
                id=v.id,
                category=v.category,
                make_model=v.make_model,
                plate_number=v.plate_number,
                status=v.status,
                verification_status=v.verification_status,
                passenger_seat_capacity=int(v.passenger_seat_capacity),
            )
            for v in vehs
        ],
        created_at=drv.created_at,
        approval_logs=[
            FleetApprovalLogResponse.model_validate(l) for l in logs
        ],
    )


def _serialize_admin_vehicle(
    db: Session, veh: VehicleModel
) -> AdminVehicleReviewItemResponse:
    logs = fleet_repo.list_approval_logs_for_entity(db, "vehicle", veh.id)
    drv = veh.driver
    return AdminVehicleReviewItemResponse(
        id=veh.id,
        driver_id=veh.driver_id,
        driver_display_name=(
            drv.user.full_name if drv and drv.user else "Driver"
        ),
        driver_approval_state=(
            compute_driver_approval_state(drv.status, drv.verification_status)
            if drv
            else "pending"
        ),
        category=veh.category,
        make_model=veh.make_model,
        plate_number=veh.plate_number,
        color=veh.color,
        fuel_type=veh.fuel_type,
        total_seat_capacity=int(veh.total_seat_capacity),
        passenger_seat_capacity=int(veh.passenger_seat_capacity),
        luggage_capacity=int(veh.luggage_capacity),
        wheelchair_accessible=bool(veh.wheelchair_accessible),
        status=veh.status,
        verification_status=veh.verification_status,
        review_notes=veh.review_notes,
        reviewed_at=veh.reviewed_at,
        created_at=veh.created_at,
        approval_logs=[
            FleetApprovalLogResponse.model_validate(l) for l in logs
        ],
    )


def admin_list_drivers(
    db: Session,
    verification_status: Optional[str] = None,
    approval_state: Optional[str] = None,
    q: Optional[str] = None,
) -> List[AdminDriverReviewItemResponse]:
    if verification_status and verification_status not in ("unverified", "pending", "verified", "rejected"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid verification_status filter '{verification_status}'.",
        )
    if approval_state and approval_state not in ("pending", "approved", "rejected", "suspended", "inactive"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid approval_state filter '{approval_state}'.",
        )
    cleaned_q = admin_ops_repo.sanitize_search_query(q)
    drivers = fleet_repo.list_all_drivers_for_admin(
        db, verification_status=verification_status, q=cleaned_q
    )
    results = [_serialize_admin_driver(db, drv) for drv in drivers]
    if approval_state:
        results = [item for item in results if item.approval_state == approval_state]
    return results


def admin_get_driver_detail(
    db: Session, driver_id: str
) -> AdminDriverReviewItemResponse:
    drv = fleet_repo.get_driver_by_id(db, driver_id)
    if not drv:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Driver profile not found.",
        )
    return _serialize_admin_driver(db, drv)


def admin_list_vehicles(
    db: Session,
    verification_status: Optional[str] = None,
    vehicle_status: Optional[str] = None,
    q: Optional[str] = None,
) -> List[AdminVehicleReviewItemResponse]:
    if verification_status and verification_status not in ("pending", "verified", "rejected"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid verification_status filter '{verification_status}'.",
        )
    if vehicle_status and vehicle_status not in ("active", "maintenance", "inactive", "retired"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid vehicle_status filter '{vehicle_status}'.",
        )
    cleaned_q = admin_ops_repo.sanitize_search_query(q)
    vehicles = fleet_repo.list_all_vehicles_for_admin(
        db,
        verification_status=verification_status,
        vehicle_status=vehicle_status,
        q=cleaned_q,
    )
    return [_serialize_admin_vehicle(db, veh) for veh in vehicles]


def admin_get_vehicle_detail(
    db: Session, vehicle_id: str
) -> AdminVehicleReviewItemResponse:
    veh = fleet_repo.get_vehicle_by_id(db, vehicle_id)
    if not veh:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Vehicle not found.",
        )
    return _serialize_admin_vehicle(db, veh)


def admin_review_driver(
    db: Session,
    admin_user: UserModel,
    driver_id: str,
    payload: DriverReviewActionRequest,
    now_utc: Optional[datetime] = None,
) -> AdminDriverReviewItemResponse:
    now = now_utc or datetime.now(timezone.utc)
    admin_id = str(admin_user.id)

    drv = fleet_repo.get_driver_by_id(db, driver_id)
    if not drv:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Driver profile not found.",
        )

    if drv.user_id == admin_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Self-approval is not permitted: another administrator must review this driver profile.",
        )

    prev_combined = f"{drv.status}:{drv.verification_status}"
    with booking_repo.atomic_write_transaction(db):
        locked = fleet_repo.get_driver_by_id(db, drv.id)
        assert locked is not None

        if payload.decision == "approve":
            if locked.status == "suspended":
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Reactivate suspended driver before approving.",
                )
            if locked.license_expiry is not None and ensure_utc(locked.license_expiry) <= now:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Cannot approve driver profile with an expired driver license.",
                )
            locked.verification_status = "verified"
            locked.status = "active"
            locked.verified_at = now
            if locked.user and getattr(locked.user, "role", "commuter") == "commuter":
                locked.user.role = "driver"
            action_name = "approved"
        elif payload.decision == "reject":
            locked.verification_status = "rejected"
            locked.status = "inactive"
            locked.verified_at = None
            action_name = "rejected"
        elif payload.decision == "suspend":
            if locked.status == "suspended":
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Driver is already suspended.",
                )
            locked.status = "suspended"
            action_name = "suspended"
        elif payload.decision == "reactivate":
            if locked.status != "suspended":
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Only suspended drivers can be reactivated.",
                )
            locked.status = (
                "active"
                if locked.verification_status == "verified"
                else "pending_verification"
            )
            action_name = "reactivated"
        else:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid review decision.",
            )

        locked.review_notes = payload.reason
        locked.reviewed_at = now
        locked.reviewed_by_user_id = admin_id
        locked.updated_at = now

        log_entry = _record_approval_log(
            db=db,
            entity_type="driver",
            entity_id=locked.id,
            action=action_name,
            previous_status=prev_combined,
            new_status=f"{locked.status}:{locked.verification_status}",
            actor_user_id=admin_id,
            reason=payload.reason or f"Manual admin action: {action_name}",
            now=now,
        )
        drv_uid = str(locked.user_id)
        drv_log_id = log_entry.id

    if payload.decision == "reject":
        match_offer_repo.expire_stale_offers(db, now)
    if payload.decision in ("suspend", "reject"):
        tracking_service.safe_revoke_user_tracking(
            drv_uid,
            reason=f"Driver profile {action_name}.",
        )

    title_map = {
        "approved": "Driver Profile Approved",
        "rejected": "Driver Application Rejected",
        "suspended": "Driver Profile Suspended",
        "reactivated": "Driver Profile Reactivated",
    }
    notification_service.dispatch_safe_batch(
        db,
        [
            notification_service.PendingNotificationSpec(
                user_id=drv_uid,
                category="driver_fleet",
                event_key=f"driver_{action_name}",
                title=title_map.get(action_name, "Driver Profile Updated"),
                message=(
                    f"Your driver profile status changed to '{action_name}'"
                    + (f" ({payload.reason[:160]})." if payload.reason else ".")
                ),
                related_entity_type="driver_profile",
                related_entity_id=driver_id,
                dedupe_key=f"fleet_log:{drv_log_id}",
                metadata={"decision": action_name},
            )
        ],
        now,
    )

    all_items = admin_list_drivers(db)
    for item in all_items:
        if item.id == driver_id:
            return item
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Driver not found.")


def admin_review_vehicle(
    db: Session,
    admin_user: UserModel,
    vehicle_id: str,
    payload: VehicleReviewActionRequest,
    now_utc: Optional[datetime] = None,
) -> AdminVehicleReviewItemResponse:
    now = now_utc or datetime.now(timezone.utc)
    admin_id = str(admin_user.id)

    veh = fleet_repo.get_vehicle_by_id(db, vehicle_id)
    if not veh:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Vehicle not found.",
        )

    if veh.driver and veh.driver.user_id == admin_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Self-approval is not permitted: another administrator must verify your vehicle.",
        )

    if payload.decision == "reject":
        active_trips = fleet_repo.list_active_trips_using_vehicle(db, veh.id)
        if any(tr.status == "in_progress" for tr in active_trips):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot reject a vehicle currently serving an in-progress trip.",
            )

    prev_combined = f"{veh.status}:{veh.verification_status}"
    with booking_repo.atomic_write_transaction(db):
        locked = fleet_repo.get_vehicle_by_id(db, veh.id)
        assert locked is not None

        if payload.decision == "approve":
            locked.verification_status = "verified"
            locked.verified_at = now
            action_name = "approved"
        else:
            locked.verification_status = "rejected"
            locked.verified_at = None
            action_name = "rejected"

        locked.review_notes = payload.reason
        locked.reviewed_at = now
        locked.reviewed_by_user_id = admin_id
        locked.updated_at = now

        log_entry = _record_approval_log(
            db=db,
            entity_type="vehicle",
            entity_id=locked.id,
            action=action_name,
            previous_status=prev_combined,
            new_status=f"{locked.status}:{locked.verification_status}",
            actor_user_id=admin_id,
            reason=payload.reason or f"Manual admin vehicle review: {action_name}",
            now=now,
        )
        veh_owner_uid = str(locked.driver.user_id) if locked.driver else None
        veh_model_label = f"{locked.make_model} ({locked.category})"
        veh_log_id = log_entry.id

    if payload.decision == "reject":
        match_offer_repo.expire_stale_offers(db, now)

    if veh_owner_uid:
        notification_service.dispatch_safe_batch(
            db,
            [
                notification_service.PendingNotificationSpec(
                    user_id=veh_owner_uid,
                    category="driver_fleet",
                    event_key=f"vehicle_{action_name}",
                    title=(
                        "Vehicle Verified"
                        if action_name == "approved"
                        else "Vehicle Verification Rejected"
                    ),
                    message=(
                        f"Verification for your {veh_model_label} is '{action_name}'"
                        + (f" ({payload.reason[:160]})." if payload.reason else ".")
                    ),
                    related_entity_type="vehicle",
                    related_entity_id=vehicle_id,
                    dedupe_key=f"fleet_log:{veh_log_id}",
                    metadata={"decision": action_name},
                )
            ],
            now,
        )

    all_items = admin_list_vehicles(db)
    for item in all_items:
        if item.id == vehicle_id:
            return item
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vehicle not found.")


def admin_update_vehicle_status(
    db: Session,
    admin_user: UserModel,
    vehicle_id: str,
    target_status: str,
    reason: str,
    now_utc: Optional[datetime] = None,
) -> AdminVehicleReviewItemResponse:
    """Transition operational vehicle status ('active' | 'maintenance' | 'inactive' | 'retired') with audit logging."""
    now = now_utc or datetime.now(timezone.utc)
    admin_id = str(admin_user.id)

    veh = fleet_repo.get_vehicle_by_id(db, vehicle_id)
    if not veh:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Vehicle not found.",
        )

    if veh.driver and veh.driver.user_id == admin_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Self-management is not permitted: another administrator must update your vehicle status.",
        )

    if veh.status == target_status:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Vehicle is already in '{target_status}' status.",
        )

    if target_status != "active":
        active_trips = fleet_repo.list_active_trips_using_vehicle(db, veh.id)
        if active_trips:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot set vehicle to maintenance, inactive, or retired while assigned to active/upcoming trips.",
            )

    prev_combined = f"{veh.status}:{veh.verification_status}"
    with booking_repo.atomic_write_transaction(db):
        locked = fleet_repo.get_vehicle_by_id(db, veh.id)
        assert locked is not None
        locked.status = target_status
        locked.review_notes = reason
        locked.reviewed_at = now
        locked.reviewed_by_user_id = admin_id
        locked.updated_at = now

        log_entry = _record_approval_log(
            db=db,
            entity_type="vehicle",
            entity_id=locked.id,
            action="status_changed",
            previous_status=prev_combined,
            new_status=f"{locked.status}:{locked.verification_status}",
            actor_user_id=admin_id,
            reason=reason,
            now=now,
        )
        veh_owner_uid = str(locked.driver.user_id) if locked.driver else None
        veh_model_label = f"{locked.make_model} ({locked.category})"
        veh_log_id = log_entry.id

    if target_status == "retired":
        match_offer_repo.expire_stale_offers(db, now)

    if veh_owner_uid:
        notification_service.dispatch_safe_batch(
            db,
            [
                notification_service.PendingNotificationSpec(
                    user_id=veh_owner_uid,
                    category="driver_fleet",
                    event_key="vehicle_status_changed",
                    title="Vehicle Operational Status Updated",
                    message=f"Your {veh_model_label} status was updated to '{target_status}' ({reason[:160]}).",
                    related_entity_type="vehicle",
                    related_entity_id=vehicle_id,
                    dedupe_key=f"fleet_log:{veh_log_id}",
                    metadata={"status": target_status},
                )
            ],
            now,
        )

    return admin_get_vehicle_detail(db, vehicle_id)
