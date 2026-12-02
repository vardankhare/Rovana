"""Repository queries for normalized `drivers`, `vehicles`, `fleet_approval_logs`, and driver-published `trips`."""

from typing import List, Optional
from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from ..models import (
    DriverModel,
    FleetApprovalLogModel,
    RideRequestModel,
    TripBookingModel,
    TripModel,
    UserModel,
    VehicleModel,
)
from . import admin_ops_repo


def get_driver_by_user_id(db: Session, user_id: str) -> Optional[DriverModel]:
    return (
        db.query(DriverModel)
        .options(joinedload(DriverModel.user), joinedload(DriverModel.vehicles))
        .filter(DriverModel.user_id == user_id)
        .first()
    )


def get_driver_by_id(db: Session, driver_id: str) -> Optional[DriverModel]:
    return (
        db.query(DriverModel)
        .options(joinedload(DriverModel.user), joinedload(DriverModel.vehicles))
        .filter(DriverModel.id == driver_id)
        .first()
    )


def get_driver_by_license(
    db: Session, license_number: str, exclude_driver_id: Optional[str] = None
) -> Optional[DriverModel]:
    q = db.query(DriverModel).filter(DriverModel.license_number == license_number)
    if exclude_driver_id:
        q = q.filter(DriverModel.id != exclude_driver_id)
    return q.first()


def list_all_drivers_for_admin(
    db: Session,
    verification_status: Optional[str] = None,
    q: Optional[str] = None,
) -> List[DriverModel]:
    query = (
        db.query(DriverModel)
        .outerjoin(DriverModel.user)
        .options(
            joinedload(DriverModel.user),
            joinedload(DriverModel.vehicles),
        )
    )
    if verification_status:
        query = query.filter(DriverModel.verification_status == verification_status)
    if q:
        pat = admin_ops_repo.like_pattern(q)
        query = query.filter(
            or_(
                DriverModel.id.ilike(pat, escape="\\"),
                DriverModel.home_city.ilike(pat, escape="\\"),
                DriverModel.license_number.ilike(pat, escape="\\"),
                UserModel.full_name.ilike(pat, escape="\\"),
            )
        )
    return query.order_by(DriverModel.created_at.desc()).all()


def get_vehicle_by_id(db: Session, vehicle_id: str) -> Optional[VehicleModel]:
    return (
        db.query(VehicleModel)
        .options(joinedload(VehicleModel.driver).joinedload(DriverModel.user))
        .filter(VehicleModel.id == vehicle_id)
        .first()
    )


def get_vehicle_by_plate(
    db: Session, plate_number: str, exclude_vehicle_id: Optional[str] = None
) -> Optional[VehicleModel]:
    q = db.query(VehicleModel).filter(VehicleModel.plate_number == plate_number)
    if exclude_vehicle_id:
        q = q.filter(VehicleModel.id != exclude_vehicle_id)
    return q.first()


def list_vehicles_for_driver(db: Session, driver_id: str) -> List[VehicleModel]:
    return (
        db.query(VehicleModel)
        .filter(VehicleModel.driver_id == driver_id)
        .order_by(VehicleModel.created_at.desc())
        .all()
    )


def list_all_vehicles_for_admin(
    db: Session,
    verification_status: Optional[str] = None,
    vehicle_status: Optional[str] = None,
    q: Optional[str] = None,
) -> List[VehicleModel]:
    query = (
        db.query(VehicleModel)
        .outerjoin(VehicleModel.driver)
        .outerjoin(DriverModel.user)
        .options(
            joinedload(VehicleModel.driver).joinedload(DriverModel.user)
        )
    )
    if verification_status:
        query = query.filter(VehicleModel.verification_status == verification_status)
    if vehicle_status:
        query = query.filter(VehicleModel.status == vehicle_status)
    if q:
        pat = admin_ops_repo.like_pattern(q)
        query = query.filter(
            or_(
                VehicleModel.id.ilike(pat, escape="\\"),
                VehicleModel.make_model.ilike(pat, escape="\\"),
                VehicleModel.category.ilike(pat, escape="\\"),
                VehicleModel.plate_number.ilike(pat, escape="\\"),
                UserModel.full_name.ilike(pat, escape="\\"),
            )
        )
    return query.order_by(VehicleModel.created_at.desc()).all()


def count_active_trips_using_vehicle(db: Session, vehicle_id: str) -> int:
    return (
        db.query(TripModel)
        .filter(
            TripModel.vehicle_id == vehicle_id,
            TripModel.status.in_(("scheduled", "upcoming", "in_progress")),
        )
        .count()
    )


def list_active_trips_using_vehicle(db: Session, vehicle_id: str) -> List[TripModel]:
    return (
        db.query(TripModel)
        .options(
            joinedload(TripModel.bookings).joinedload(TripBookingModel.ride_request)
        )
        .filter(
            TripModel.vehicle_id == vehicle_id,
            TripModel.status.in_(("scheduled", "upcoming", "in_progress")),
        )
        .all()
    )


def list_approval_logs_for_entity(
    db: Session, entity_type: str, entity_id: str
) -> List[FleetApprovalLogModel]:
    return (
        db.query(FleetApprovalLogModel)
        .filter(
            FleetApprovalLogModel.entity_type == entity_type,
            FleetApprovalLogModel.entity_id == entity_id,
        )
        .order_by(FleetApprovalLogModel.created_at.desc())
        .all()
    )


def list_trips_for_driver(
    db: Session,
    driver_id: str,
    status_filter: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
) -> List[TripModel]:
    q = (
        db.query(TripModel)
        .options(
            joinedload(TripModel.driver).joinedload(DriverModel.user),
            joinedload(TripModel.vehicle),
            joinedload(TripModel.origin_location),
            joinedload(TripModel.destination_location),
            joinedload(TripModel.stops),
            joinedload(TripModel.bookings)
            .joinedload(TripBookingModel.ride_request)
            .joinedload(RideRequestModel.pickup_location),
            joinedload(TripModel.bookings)
            .joinedload(TripBookingModel.ride_request)
            .joinedload(RideRequestModel.drop_location),
        )
        .filter(TripModel.driver_id == driver_id)
    )
    if status_filter:
        q = q.filter(TripModel.status == status_filter)
    return (
        q.order_by(TripModel.scheduled_departure_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
