"""
SQLAlchemy Database Models for Rovana Mobility.

Coexistence Architecture (Day 6 Phase 2B):
- Retains all legacy prototype ORM tables (`passenger_requests`, `confirmed_trips`,
  `simulation_snapshots`, `users`, `email_verifications`) untouched so legacy APIs and
  existing data continue functioning cleanly.
- Introduces normalized relational entities (`locations`, `drivers`, `vehicles`,
  `ride_requests`, `trips`, `match_offers`, `trip_bookings`, `trip_stops`) using
  SQLAlchemy 2.x typed mappings, explicit foreign keys, check constraints, partial
  unique indexes, and PostgreSQL-compatible data types.
"""

import uuid
from datetime import datetime, timezone
from typing import Any, List, Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    UniqueConstraint,
    false,
    text,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


def utc_now() -> datetime:
    """Return current timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


def new_uuid() -> str:
    """Generate collision-resistant RFC 4122 UUID v4 string identifier."""
    return str(uuid.uuid4())


# ==============================================================================
# LEGACY PROTOTYPE MODELS (PRESERVED UNALTERED FOR BACKWARD COEXISTENCE)
# ==============================================================================


class PassengerRequestModel(Base):
    __tablename__ = "passenger_requests"

    id = Column(String, primary_key=True, index=True)
    user_id = Column(String, default="usr_anonymous", index=True)
    passenger_name = Column(String, default="User")
    pickup_location_id = Column(String, nullable=False)
    pickup_name = Column(String, nullable=False)
    drop_location_id = Column(String, nullable=False)
    drop_name = Column(String, nullable=False)
    pickup_time = Column(String, nullable=False)
    time_window_mins = Column(Integer, default=20)
    passengers = Column(Integer, default=1)
    max_detour_km = Column(Float, default=4.0)
    luggage = Column(String, default="Cabin Bag")
    accessibility_needed = Column(Boolean, default=False)
    status = Column(String, default="active")  # active, matched, rejected, cancelled
    created_at = Column(DateTime, default=utc_now)


class ConfirmedTripModel(Base):
    __tablename__ = "confirmed_trips"

    id = Column(String, primary_key=True, index=True)
    user_id = Column(String, default="usr_anonymous", index=True)
    request_id = Column(String, nullable=False)
    match_id = Column(String, nullable=False)
    status = Column(String, default="upcoming")  # upcoming, completed, cancelled
    cab_category = Column(String, nullable=False)
    vehicle_model = Column(String, nullable=False)
    vehicle_plate = Column(String, nullable=False)
    driver_name = Column(String, nullable=False)
    driver_avatar = Column(String, nullable=True)
    driver_rating = Column(Float, default=4.9)
    pickup_name = Column(String, nullable=False)
    drop_name = Column(String, nullable=False)
    pickup_time = Column(String, nullable=False)
    dropoff_time = Column(String, nullable=False)
    duration_min = Column(Integer, default=30)
    distance_km = Column(Float, default=12.0)
    user_solo_fare = Column(Integer, nullable=False)
    user_pooled_fare = Column(Integer, nullable=False)
    user_savings_amount = Column(Integer, nullable=False)
    user_savings_pct = Column(Float, nullable=False)
    total_pooled_fare = Column(Integer, nullable=False)
    passengers_count = Column(Integer, default=2)
    stops_json = Column(JSON, nullable=True)
    co_passengers_json = Column(JSON, nullable=True)
    cancellation_reason = Column(String, nullable=True)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)


class SimulationSnapshotModel(Base):
    __tablename__ = "simulation_snapshots"

    id = Column(String, primary_key=True, index=True)
    seed = Column(Integer, default=42)
    total_requests = Column(Integer, default=14)
    matched_groups = Column(Integer, default=6)
    match_success_rate = Column(Float, default=85.7)
    total_savings_inr = Column(Integer, default=1420)
    avg_fare_reduction_pct = Column(Float, default=37.5)
    avg_detour_km = Column(Float, default=2.2)
    avg_waiting_time_mins = Column(Float, default=6.5)
    vehicle_distance_reduced_km = Column(Float, default=58.4)
    execution_time_ms = Column(Float, default=14.2)
    created_at = Column(DateTime, default=utc_now)


class UserModel(Base):
    __tablename__ = "users"
    __table_args__ = (
        Index(
            "uq_users_verified_phone",
            "phone",
            unique=True,
            sqlite_where=text("phone IS NOT NULL AND phone_verified = 1"),
            postgresql_where=text("phone IS NOT NULL AND phone_verified IS TRUE"),
        ),
    )

    id = Column(String, primary_key=True, index=True)
    email = Column(String, unique=True, index=True, nullable=True)
    full_name = Column(String, nullable=False, default="Traveler")
    phone = Column(String(24), index=True, nullable=True)
    phone_verified = Column(Boolean, nullable=False, default=False, server_default=false())
    phone_verified_at = Column(DateTime(timezone=True), nullable=True)
    role = Column(String, default="commuter")  # commuter, driver, admin
    is_verified = Column(Boolean, default=True)
    is_active = Column(Boolean, nullable=False, default=True, server_default=true(), index=True)
    token_version = Column(Integer, nullable=False, default=1, server_default=text("1"))
    suspended_at = Column(DateTime(timezone=True), nullable=True)
    suspension_reason = Column(String(255), nullable=True)
    suspended_by_user_id = Column(String(64), nullable=True)
    created_at = Column(DateTime, default=utc_now)

    # Python-only ORM relationships to normalized entities (no DDL change to `users`)
    driver_profile: Mapped[Optional["DriverModel"]] = relationship(
        foreign_keys="[DriverModel.user_id]",
        back_populates="user",
        uselist=False,
    )
    ride_requests: Mapped[List["RideRequestModel"]] = relationship(
        back_populates="user"
    )
    match_offers: Mapped[List["MatchOfferModel"]] = relationship(
        foreign_keys="[MatchOfferModel.requester_user_id]",
        back_populates="requester_user",
        overlaps="match_offers,requester_request",
    )
    trip_bookings: Mapped[List["TripBookingModel"]] = relationship(
        foreign_keys="[TripBookingModel.user_id]",
        back_populates="user",
        overlaps="bookings,ride_request",
    )


class EmailVerificationModel(Base):
    __tablename__ = "email_verifications"

    id = Column(String, primary_key=True, index=True)
    email = Column(String, index=True, nullable=False)
    code = Column(String, nullable=False)
    verification_type = Column(String, default="signup")  # signup, login
    expires_at = Column(DateTime, nullable=False)
    attempts = Column(Integer, default=0)
    max_attempts = Column(Integer, default=5)
    is_used = Column(Boolean, default=False)
    delivery_status = Column(String, default="sent")  # sent, simulated
    created_at = Column(DateTime, default=utc_now)


class PhoneVerificationModel(Base):
    """Real SMS OTP verification tokens stored with salted HMAC-SHA256 digests."""

    __tablename__ = "phone_verifications"
    __table_args__ = (
        Index("ix_phone_verifications_phone_created", "phone_e164", "created_at"),
    )

    id = Column(String(64), primary_key=True, index=True)
    phone_e164 = Column(String(24), index=True, nullable=False)
    code = Column(String(128), nullable=False)
    verification_type = Column(String(16), nullable=False, default="signup")  # signup, login
    expires_at = Column(DateTime(timezone=True), nullable=False)
    attempts = Column(Integer, nullable=False, default=0)
    max_attempts = Column(Integer, nullable=False, default=5)
    is_used = Column(Boolean, nullable=False, default=False)
    delivery_status = Column(String(32), nullable=False, default="sent")
    provider = Column(String(32), nullable=False, default="twilio")
    provider_message_id = Column(String(128), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now, index=True)


# ==============================================================================
# NORMALIZED SHARED-TRIP ARCHITECTURE (DAY 6 PHASE 2B)
# ==============================================================================


class LocationModel(Base):
    """Canonical transit hubs and coordinates stored independently of external geocoders."""

    __tablename__ = "locations"
    __table_args__ = (
        CheckConstraint(
            "category IN ('Station', 'Airport', 'Business', 'Residential', 'Hub', 'Custom')",
            name="ck_locations_category",
        ),
        CheckConstraint(
            "latitude >= -90.0 AND latitude <= 90.0",
            name="ck_locations_latitude_range",
        ),
        CheckConstraint(
            "longitude >= -180.0 AND longitude <= 180.0",
            name="ck_locations_longitude_range",
        ),
        Index("ix_locations_coords", "latitude", "longitude"),
        Index("ix_locations_active_popular", "is_active", "is_popular"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    code: Mapped[Optional[str]] = mapped_column(String(32), unique=True, nullable=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    category: Mapped[str] = mapped_column(String(32), nullable=False, default="Hub")
    latitude: Mapped[float] = mapped_column(Numeric(9, 6, asdecimal=False), nullable=False)
    longitude: Mapped[float] = mapped_column(Numeric(9, 6, asdecimal=False), nullable=False)
    address: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    city: Mapped[str] = mapped_column(String(80), nullable=False, default="Mumbai")
    is_popular: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )


class DriverModel(Base):
    """Registered driver profile linked 1:1 to a real user in `users`."""

    __tablename__ = "drivers"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending_verification', 'active', 'inactive', 'suspended', 'offline')",
            name="ck_drivers_status",
        ),
        CheckConstraint(
            "verification_status IN ('unverified', 'pending', 'verified', 'rejected')",
            name="ck_drivers_verification_status",
        ),
        CheckConstraint("rating >= 1.0 AND rating <= 5.0", name="ck_drivers_rating_range"),
        CheckConstraint("total_trips >= 0", name="ck_drivers_total_trips_nonneg"),
        CheckConstraint("experience_years >= 0 AND experience_years <= 80", name="ck_drivers_experience_years"),
        Index("ix_drivers_status", "status"),
        Index("ix_drivers_verification_status", "verification_status"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, unique=True
    )
    license_number: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    license_expiry: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    experience_years: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    home_city: Mapped[str] = mapped_column(
        String(80), nullable=False, default="Mumbai", server_default="Mumbai"
    )
    bio: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="pending_verification"
    )
    verification_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="unverified"
    )
    verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    review_notes: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewed_by_user_id: Mapped[Optional[str]] = mapped_column(
        String(64),
        ForeignKey("users.id", ondelete="SET NULL", name="fk_drivers_reviewed_by_user_id"),
        nullable=True,
    )
    rating: Mapped[float] = mapped_column(Float, nullable=False, default=5.0)
    total_trips: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    user: Mapped["UserModel"] = relationship(
        foreign_keys=[user_id],
        back_populates="driver_profile",
    )
    vehicles: Mapped[List["VehicleModel"]] = relationship(
        back_populates="driver", cascade="all, delete-orphan"
    )
    trips: Mapped[List["TripModel"]] = relationship(back_populates="driver")


class VehicleModel(Base):
    """Vehicle owned by a driver with separate physical vs bookable passenger seat capacities."""

    __tablename__ = "vehicles"
    __table_args__ = (
        CheckConstraint("category IN ('Mini', 'Sedan', 'SUV', 'EV')", name="ck_vehicles_category"),
        CheckConstraint(
            "total_seat_capacity >= 2 AND total_seat_capacity <= 9",
            name="ck_vehicles_total_seat_capacity",
        ),
        CheckConstraint(
            "passenger_seat_capacity >= 1 AND passenger_seat_capacity < total_seat_capacity",
            name="ck_vehicles_passenger_capacity_lt_total",
        ),
        CheckConstraint(
            "luggage_capacity >= 0 AND luggage_capacity <= 10",
            name="ck_vehicles_luggage_capacity",
        ),
        CheckConstraint(
            "status IN ('active', 'maintenance', 'inactive', 'retired')",
            name="ck_vehicles_status",
        ),
        CheckConstraint(
            "verification_status IN ('pending', 'verified', 'rejected')",
            name="ck_vehicles_verification_status",
        ),
        Index("ix_vehicles_driver_status", "driver_id", "status"),
        Index("ix_vehicles_verification_status", "verification_status"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    driver_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("drivers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    category: Mapped[str] = mapped_column(String(24), nullable=False)
    make_model: Mapped[str] = mapped_column(String(120), nullable=False)
    plate_number: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    color: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    fuel_type: Mapped[str] = mapped_column(String(64), nullable=False, default="Petrol")
    total_seat_capacity: Mapped[int] = mapped_column(Integer, nullable=False)
    passenger_seat_capacity: Mapped[int] = mapped_column(Integer, nullable=False)
    luggage_capacity: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    wheelchair_accessible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    image_url: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active")
    verification_status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="pending", server_default="pending"
    )
    verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    review_notes: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewed_by_user_id: Mapped[Optional[str]] = mapped_column(
        String(64),
        ForeignKey("users.id", ondelete="SET NULL", name="fk_vehicles_reviewed_by_user_id"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    driver: Mapped["DriverModel"] = relationship(back_populates="vehicles")
    trips: Mapped[List["TripModel"]] = relationship(back_populates="vehicle")


class RideRequestModel(Base):
    """
    Normalized commuter ride request bound strictly to `users` and `locations`.
    Introduced alongside legacy `passenger_requests` (without altering legacy rows containing
    synthetic `'usr_anonymous'`) with an optional `legacy_request_id` bridge.
    """

    __tablename__ = "ride_requests"
    __table_args__ = (
        UniqueConstraint("id", "user_id", name="uq_ride_requests_id_user"),
        CheckConstraint(
            "pickup_location_id != drop_location_id",
            name="ck_ride_requests_distinct_locations",
        ),
        CheckConstraint(
            "time_window_mins >= 5 AND time_window_mins <= 180",
            name="ck_ride_requests_time_window",
        ),
        CheckConstraint(
            "seat_count >= 1 AND seat_count <= 6",
            name="ck_ride_requests_seat_count",
        ),
        CheckConstraint(
            "max_detour_km >= 0.5 AND max_detour_km <= 25.0",
            name="ck_ride_requests_max_detour",
        ),
        CheckConstraint(
            "luggage_tier IN ('none', 'small', 'cabin', 'large')",
            name="ck_ride_requests_luggage_tier",
        ),
        CheckConstraint(
            "status IN ('active', 'matched', 'cancelled', 'expired')",
            name="ck_ride_requests_status",
        ),
        Index("ix_ride_requests_status_departure", "status", "departure_at"),
        Index("ix_ride_requests_user_status", "user_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    legacy_request_id: Mapped[Optional[str]] = mapped_column(
        String(64),
        ForeignKey("passenger_requests.id", ondelete="SET NULL"),
        nullable=True,
        unique=True,
    )
    pickup_location_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("locations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    drop_location_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("locations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    departure_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    time_window_mins: Mapped[int] = mapped_column(Integer, nullable=False, default=20)
    seat_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    max_detour_km: Mapped[float] = mapped_column(Float, nullable=False, default=4.0)
    luggage_tier: Mapped[str] = mapped_column(String(32), nullable=False, default="cabin")
    accessibility_needed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    user: Mapped["UserModel"] = relationship(back_populates="ride_requests")
    pickup_location: Mapped["LocationModel"] = relationship(foreign_keys=[pickup_location_id])
    drop_location: Mapped["LocationModel"] = relationship(foreign_keys=[drop_location_id])
    legacy_request: Mapped[Optional["PassengerRequestModel"]] = relationship(
        foreign_keys=[legacy_request_id]
    )
    match_offers: Mapped[List["MatchOfferModel"]] = relationship(
        foreign_keys="[MatchOfferModel.requester_request_id]",
        back_populates="requester_request",
        overlaps="match_offers,requester_user",
    )
    bookings: Mapped[List["TripBookingModel"]] = relationship(
        foreign_keys="[TripBookingModel.ride_request_id]",
        back_populates="ride_request",
        overlaps="trip_bookings,user",
    )


class TripModel(Base):
    """Shared cab journey entity representing one vehicle dispatch shared by N bookings."""

    __tablename__ = "trips"
    __table_args__ = (
        CheckConstraint(
            "status IN ('scheduled', 'upcoming', 'in_progress', 'completed', 'cancelled')",
            name="ck_trips_status",
        ),
        CheckConstraint(
            "seat_capacity >= 1 AND seat_capacity <= 8",
            name="ck_trips_seat_capacity",
        ),
        CheckConstraint(
            "seats_booked >= 0 AND seats_booked <= seat_capacity",
            name="ck_trips_seats_booked_bounds",
        ),
        CheckConstraint("total_distance_km >= 0.0", name="ck_trips_total_distance"),
        CheckConstraint("total_duration_min >= 0", name="ck_trips_total_duration"),
        CheckConstraint("total_pooled_fare_inr >= 0", name="ck_trips_total_pooled_fare"),
        CheckConstraint(
            "status != 'completed' OR completed_at IS NOT NULL",
            name="ck_trips_completed_timestamp",
        ),
        CheckConstraint(
            "status != 'cancelled' OR cancelled_at IS NOT NULL",
            name="ck_trips_cancelled_timestamp",
        ),
        CheckConstraint(
            "NOT (completed_at IS NOT NULL AND cancelled_at IS NOT NULL)",
            name="ck_trips_terminal_exclusion",
        ),
        CheckConstraint(
            "luggage_capacity_units IS NULL OR (luggage_capacity_units >= 0 AND luggage_capacity_units <= 10)",
            name="ck_trips_luggage_capacity_units",
        ),
        Index("ix_trips_status_departure", "status", "scheduled_departure_at"),
        Index("ix_trips_driver_status", "driver_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    driver_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("drivers.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    vehicle_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("vehicles.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    origin_location_id: Mapped[Optional[str]] = mapped_column(
        String(64), ForeignKey("locations.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    destination_location_id: Mapped[Optional[str]] = mapped_column(
        String(64), ForeignKey("locations.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="scheduled")
    scheduled_departure_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    estimated_arrival_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    cancellation_reason: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    seat_capacity: Mapped[int] = mapped_column(Integer, nullable=False)
    seats_booked: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    luggage_capacity_units: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    accessibility_available: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    driver_notes: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    total_distance_km: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    total_duration_min: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_pooled_fare_inr: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    driver: Mapped["DriverModel"] = relationship(back_populates="trips")
    vehicle: Mapped["VehicleModel"] = relationship(back_populates="trips")
    origin_location: Mapped[Optional["LocationModel"]] = relationship(
        foreign_keys=[origin_location_id]
    )
    destination_location: Mapped[Optional["LocationModel"]] = relationship(
        foreign_keys=[destination_location_id]
    )
    bookings: Mapped[List["TripBookingModel"]] = relationship(
        back_populates="trip", cascade="save-update, merge"
    )
    stops: Mapped[List["TripStopModel"]] = relationship(
        back_populates="trip",
        order_by="TripStopModel.sequence_order",
        cascade="all, delete-orphan",
    )


class MatchOfferModel(Base):
    """Persistent match candidate offer bound to its requester's own ride request."""

    __tablename__ = "match_offers"
    __table_args__ = (
        ForeignKeyConstraint(
            ["requester_request_id", "requester_user_id"],
            ["ride_requests.id", "ride_requests.user_id"],
            ondelete="CASCADE",
            name="fk_match_offers_requester_ownership",
        ),
        CheckConstraint(
            "candidate_request_id IS NULL OR requester_request_id != candidate_request_id",
            name="ck_match_offers_distinct_requests",
        ),
        CheckConstraint(
            "candidate_request_id IS NOT NULL OR target_trip_id IS NOT NULL OR proposed_vehicle_id IS NOT NULL",
            name="ck_match_offers_has_target",
        ),
        CheckConstraint(
            "status IN ('pending', 'accepted', 'rejected', 'expired', 'cancelled')",
            name="ck_match_offers_status",
        ),
        CheckConstraint(
            "match_score >= 0 AND match_score <= 100",
            name="ck_match_offers_score_range",
        ),
        CheckConstraint(
            "overlap_pct >= 0.0 AND overlap_pct <= 100.0",
            name="ck_match_offers_overlap_range",
        ),
        CheckConstraint(
            "detour_km >= 0.0 AND estimated_pooled_distance_km >= 0.0 AND estimated_pooled_duration_min >= 0",
            name="ck_match_offers_nonneg_metrics",
        ),
        CheckConstraint(
            "estimated_solo_fare_inr >= 0 AND estimated_pooled_fare_inr >= 0 AND estimated_total_fare_inr >= 0",
            name="ck_match_offers_nonneg_fares",
        ),
        CheckConstraint(
            "expires_at > created_at",
            name="ck_match_offers_valid_expiry",
        ),
        CheckConstraint(
            "status != 'accepted' OR accepted_at IS NOT NULL",
            name="ck_match_offers_accepted_timestamp",
        ),
        CheckConstraint(
            "status != 'rejected' OR rejected_at IS NOT NULL",
            name="ck_match_offers_rejected_timestamp",
        ),
        CheckConstraint(
            "NOT (accepted_at IS NOT NULL AND rejected_at IS NOT NULL)",
            name="ck_match_offers_mutually_exclusive_resolution",
        ),
        Index(
            "ix_match_offers_user_status_expiry",
            "requester_user_id",
            "status",
            "expires_at",
        ),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    requester_user_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    requester_request_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("ride_requests.id", ondelete="CASCADE"), nullable=False, index=True
    )
    candidate_request_id: Mapped[Optional[str]] = mapped_column(
        String(64), ForeignKey("ride_requests.id", ondelete="SET NULL"), nullable=True, index=True
    )
    target_trip_id: Mapped[Optional[str]] = mapped_column(
        String(64), ForeignKey("trips.id", ondelete="SET NULL"), nullable=True, index=True
    )
    proposed_vehicle_id: Mapped[Optional[str]] = mapped_column(
        String(64), ForeignKey("vehicles.id", ondelete="SET NULL"), nullable=True, index=True
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")
    match_score: Mapped[int] = mapped_column(Integer, nullable=False)
    overlap_pct: Mapped[float] = mapped_column(Float, nullable=False)
    detour_km: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    estimated_pooled_distance_km: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    estimated_pooled_duration_min: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    estimated_solo_fare_inr: Mapped[int] = mapped_column(Integer, nullable=False)
    estimated_pooled_fare_inr: Mapped[int] = mapped_column(Integer, nullable=False)
    estimated_total_fare_inr: Mapped[int] = mapped_column(Integer, nullable=False)
    stops_preview_json: Mapped[Optional[Any]] = mapped_column(JSON, nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    accepted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    rejected_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    requester_user: Mapped["UserModel"] = relationship(
        foreign_keys=[requester_user_id],
        back_populates="match_offers",
        overlaps="match_offers,requester_request",
    )
    requester_request: Mapped["RideRequestModel"] = relationship(
        foreign_keys=[requester_request_id],
        back_populates="match_offers",
        overlaps="match_offers,requester_user",
    )
    candidate_request: Mapped[Optional["RideRequestModel"]] = relationship(
        foreign_keys=[candidate_request_id]
    )
    target_trip: Mapped[Optional["TripModel"]] = relationship(foreign_keys=[target_trip_id])
    proposed_vehicle: Mapped[Optional["VehicleModel"]] = relationship(
        foreign_keys=[proposed_vehicle_id]
    )


class TripBookingModel(Base):
    """Per-passenger participation record linking a user, ride request, and shared trip."""

    __tablename__ = "trip_bookings"
    __table_args__ = (
        UniqueConstraint("id", "trip_id", name="uq_trip_bookings_id_trip"),
        ForeignKeyConstraint(
            ["ride_request_id", "user_id"],
            ["ride_requests.id", "ride_requests.user_id"],
            ondelete="RESTRICT",
            name="fk_trip_bookings_request_user_ownership",
        ),
        Index(
            "uq_trip_bookings_active_request",
            "ride_request_id",
            unique=True,
            sqlite_where=text("status IN ('pending', 'confirmed', 'boarded') AND ride_request_id IS NOT NULL"),
            postgresql_where=text("status IN ('pending', 'confirmed', 'boarded') AND ride_request_id IS NOT NULL"),
        ),
        Index(
            "uq_trip_bookings_active_trip_user",
            "trip_id",
            "user_id",
            unique=True,
            sqlite_where=text("status IN ('pending', 'confirmed', 'boarded')"),
            postgresql_where=text("status IN ('pending', 'confirmed', 'boarded')"),
        ),
        CheckConstraint(
            "status IN ('pending', 'confirmed', 'boarded', 'completed', 'cancelled')",
            name="ck_trip_bookings_status",
        ),
        CheckConstraint(
            "seats_allocated >= 1 AND seats_allocated <= 6",
            name="ck_trip_bookings_seats_allocated",
        ),
        CheckConstraint(
            "solo_fare_inr >= 0 AND pooled_fare_inr >= 0 AND savings_amount_inr >= 0",
            name="ck_trip_bookings_nonneg_fares",
        ),
        CheckConstraint(
            "savings_pct >= 0.0 AND savings_pct <= 100.0",
            name="ck_trip_bookings_savings_pct",
        ),
        CheckConstraint(
            "status != 'cancelled' OR cancelled_at IS NOT NULL",
            name="ck_trip_bookings_cancelled_timestamp",
        ),
        CheckConstraint(
            "status != 'completed' OR completed_at IS NOT NULL",
            name="ck_trip_bookings_completed_timestamp",
        ),
        CheckConstraint(
            "NOT (completed_at IS NOT NULL AND cancelled_at IS NOT NULL)",
            name="ck_trip_bookings_terminal_exclusion",
        ),
        Index("ix_trip_bookings_user_status", "user_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    trip_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("trips.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    user_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    ride_request_id: Mapped[Optional[str]] = mapped_column(
        String(64), ForeignKey("ride_requests.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    match_offer_id: Mapped[Optional[str]] = mapped_column(
        String(64), ForeignKey("match_offers.id", ondelete="SET NULL"), nullable=True, unique=True
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="confirmed")
    seats_allocated: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    solo_fare_inr: Mapped[int] = mapped_column(Integer, nullable=False)
    pooled_fare_inr: Mapped[int] = mapped_column(Integer, nullable=False)
    savings_amount_inr: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    savings_pct: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    cancellation_reason: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    cancelled_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    trip: Mapped["TripModel"] = relationship(back_populates="bookings")
    user: Mapped["UserModel"] = relationship(
        foreign_keys=[user_id],
        back_populates="trip_bookings",
        overlaps="bookings,ride_request",
    )
    ride_request: Mapped[Optional["RideRequestModel"]] = relationship(
        foreign_keys=[ride_request_id],
        back_populates="bookings",
        overlaps="trip_bookings,user",
    )
    match_offer: Mapped[Optional["MatchOfferModel"]] = relationship(
        foreign_keys=[match_offer_id]
    )
    stops: Mapped[List["TripStopModel"]] = relationship(
        foreign_keys="[TripStopModel.booking_id]",
        back_populates="booking",
        order_by="TripStopModel.sequence_order",
        overlaps="stops,trip",
    )


class TripStopModel(Base):
    """Ordered pickup/dropoff/waypoint stop belonging to a shared trip."""

    __tablename__ = "trip_stops"
    __table_args__ = (
        UniqueConstraint(
            "trip_id",
            "sequence_order",
            name="uq_trip_stops_trip_sequence",
        ),
        ForeignKeyConstraint(
            ["booking_id", "trip_id"],
            ["trip_bookings.id", "trip_bookings.trip_id"],
            ondelete="CASCADE",
            name="fk_trip_stops_booking_trip_consistency",
        ),
        CheckConstraint("sequence_order >= 1", name="ck_trip_stops_sequence_positive"),
        CheckConstraint(
            "stop_type IN ('pickup', 'dropoff', 'waypoint')",
            name="ck_trip_stops_stop_type",
        ),
        CheckConstraint(
            "stop_type = 'waypoint' OR booking_id IS NOT NULL",
            name="ck_trip_stops_booking_required_for_passenger_stop",
        ),
        CheckConstraint(
            "latitude >= -90.0 AND latitude <= 90.0",
            name="ck_trip_stops_latitude_range",
        ),
        CheckConstraint(
            "longitude >= -180.0 AND longitude <= 180.0",
            name="ck_trip_stops_longitude_range",
        ),
        CheckConstraint(
            "status IN ('pending', 'arrived', 'completed', 'skipped', 'cancelled')",
            name="ck_trip_stops_status",
        ),
        Index("ix_trip_stops_trip_seq", "trip_id", "sequence_order"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    trip_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("trips.id", ondelete="CASCADE"), nullable=False, index=True
    )
    booking_id: Mapped[Optional[str]] = mapped_column(
        String(64), ForeignKey("trip_bookings.id", ondelete="CASCADE"), nullable=True, index=True
    )
    location_id: Mapped[Optional[str]] = mapped_column(
        String(64), ForeignKey("locations.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    sequence_order: Mapped[int] = mapped_column(Integer, nullable=False)
    stop_type: Mapped[str] = mapped_column(String(24), nullable=False)
    location_name: Mapped[str] = mapped_column(String(160), nullable=False)
    latitude: Mapped[float] = mapped_column(Numeric(9, 6, asdecimal=False), nullable=False)
    longitude: Mapped[float] = mapped_column(Numeric(9, 6, asdecimal=False), nullable=False)
    estimated_arrival_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    actual_arrival_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    trip: Mapped["TripModel"] = relationship(
        foreign_keys=[trip_id],
        back_populates="stops",
        overlaps="booking,stops",
    )
    booking: Mapped[Optional["TripBookingModel"]] = relationship(
        foreign_keys=[booking_id],
        back_populates="stops",
        overlaps="stops,trip",
    )
    location: Mapped[Optional["LocationModel"]] = relationship(foreign_keys=[location_id])


class FleetApprovalLogModel(Base):
    """Immutable audit log of driver & vehicle onboarding, verification, and suspension reviews."""

    __tablename__ = "fleet_approval_logs"
    __table_args__ = (
        CheckConstraint(
            "entity_type IN ('driver', 'vehicle')",
            name="ck_fleet_approval_logs_entity_type",
        ),
        CheckConstraint(
            "action IN ('submitted', 'updated', 'approved', 'rejected', 'suspended', 'reactivated', 'status_changed')",
            name="ck_fleet_approval_logs_action",
        ),
        Index(
            "ix_fleet_approval_logs_entity_created",
            "entity_type",
            "entity_id",
            "created_at",
        ),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    entity_type: Mapped[str] = mapped_column(String(24), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    previous_status: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    new_status: Mapped[str] = mapped_column(String(64), nullable=False)
    reason: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    actor_user_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )

    actor_user: Mapped["UserModel"] = relationship(foreign_keys=[actor_user_id])


class NotificationModel(Base):
    """Persistent user-scoped notification record for passenger, driver, and admin events."""

    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint(
            "category IN ('match', 'booking', 'trip', 'driver_fleet', 'admin_ops', 'account')",
            name="ck_notifications_category",
        ),
        CheckConstraint(
            "related_entity_type IS NULL OR related_entity_type IN ('match_offer', 'booking', 'shared_trip', 'driver_trip', 'driver_profile', 'vehicle', 'ride_request', 'admin_fleet', 'account')",
            name="ck_notifications_entity_type",
        ),
        CheckConstraint(
            "NOT is_read OR read_at IS NOT NULL",
            name="ck_notifications_read_timestamp",
        ),
        Index(
            "uq_notifications_user_dedupe",
            "user_id",
            "dedupe_key",
            unique=True,
            sqlite_where=text("dedupe_key IS NOT NULL"),
            postgresql_where=text("dedupe_key IS NOT NULL"),
        ),
        Index(
            "ix_notifications_user_read_created",
            "user_id",
            "is_read",
            "created_at",
        ),
        Index(
            "ix_notifications_user_archived_created",
            "user_id",
            "archived_at",
            "created_at",
        ),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    event_key: Mapped[str] = mapped_column(String(64), nullable=False)
    dedupe_key: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    message: Mapped[str] = mapped_column(String(400), nullable=False)
    related_entity_type: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    related_entity_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    metadata_json: Mapped[Optional[Any]] = mapped_column(JSON, nullable=True)
    is_read: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    read_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    archived_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )

    user: Mapped["UserModel"] = relationship(foreign_keys=[user_id])


class TripTrackingSessionModel(Base):
    """
    Trip-scoped live GPS tracking lifecycle & latest bounded coordinate snapshot (Phase 5A).
    Bounded retention: at most one session per trip; coordinate snapshot & short-lived buffer
    are purged automatically when the trip completes or is cancelled.
    """

    __tablename__ = "trip_tracking_sessions"
    __table_args__ = (
        UniqueConstraint("trip_id", name="uq_tracking_session_trip"),
        CheckConstraint(
            "status IN ('not_started', 'active', 'paused', 'stopped')",
            name="ck_tracking_session_status",
        ),
        CheckConstraint(
            "last_latitude IS NULL OR (last_latitude >= -90.0 AND last_latitude <= 90.0)",
            name="ck_tracking_session_lat_range",
        ),
        CheckConstraint(
            "last_longitude IS NULL OR (last_longitude >= -180.0 AND last_longitude <= 180.0)",
            name="ck_tracking_session_lng_range",
        ),
        CheckConstraint(
            "last_accuracy_m IS NULL OR (last_accuracy_m >= 0.0 AND last_accuracy_m <= 5000.0)",
            name="ck_tracking_session_accuracy_range",
        ),
        CheckConstraint(
            "last_heading_deg IS NULL OR (last_heading_deg >= 0.0 AND last_heading_deg <= 360.0)",
            name="ck_tracking_session_heading_range",
        ),
        CheckConstraint(
            "last_speed_mps IS NULL OR (last_speed_mps >= 0.0 AND last_speed_mps <= 70.0)",
            name="ck_tracking_session_speed_range",
        ),
        CheckConstraint(
            "updates_count >= 0",
            name="ck_tracking_session_updates_nonneg",
        ),
        Index("ix_tracking_session_driver_status", "driver_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    trip_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("trips.id", ondelete="CASCADE"), nullable=False, index=True
    )
    driver_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("drivers.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="not_started")
    last_latitude: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    last_longitude: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    last_accuracy_m: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    last_heading_deg: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    last_speed_mps: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    last_recorded_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_received_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    updates_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    paused_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    stopped_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    stop_reason: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    trip: Mapped["TripModel"] = relationship(foreign_keys=[trip_id])
    driver: Mapped["DriverModel"] = relationship(foreign_keys=[driver_id])
    location_points: Mapped[List["TripLocationPointModel"]] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",
    )


class TripLocationPointModel(Base):
    """
    Short-lived bounded GPS breadcrumb buffer for an active tracking session (Phase 5A).
    Automatically trimmed per trip and purged on trip completion/cancellation.
    """

    __tablename__ = "trip_location_points"
    __table_args__ = (
        CheckConstraint(
            "latitude >= -90.0 AND latitude <= 90.0",
            name="ck_trip_loc_points_lat_range",
        ),
        CheckConstraint(
            "longitude >= -180.0 AND longitude <= 180.0",
            name="ck_trip_loc_points_lng_range",
        ),
        CheckConstraint(
            "accuracy_m IS NULL OR (accuracy_m >= 0.0 AND accuracy_m <= 5000.0)",
            name="ck_trip_loc_points_accuracy_range",
        ),
        CheckConstraint(
            "heading_deg IS NULL OR (heading_deg >= 0.0 AND heading_deg <= 360.0)",
            name="ck_trip_loc_points_heading_range",
        ),
        CheckConstraint(
            "speed_mps IS NULL OR (speed_mps >= 0.0 AND speed_mps <= 70.0)",
            name="ck_trip_loc_points_speed_range",
        ),
        Index("ix_trip_loc_points_trip_recorded", "trip_id", "recorded_at"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    session_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("trip_tracking_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    trip_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("trips.id", ondelete="CASCADE"), nullable=False, index=True
    )
    driver_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("drivers.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    accuracy_m: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    heading_deg: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    speed_mps: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )

    session: Mapped["TripTrackingSessionModel"] = relationship(
        back_populates="location_points",
        foreign_keys=[session_id],
    )


class TripSafetyIncidentModel(Base):
    """
    Persistent authenticated trip safety / emergency report (Phase 7C-12).
    Records participant/driver safety alerts cleanly and notifies platform administrators
    without fabricating external emergency service dispatch.
    """

    __tablename__ = "trip_safety_incidents"
    __table_args__ = (
        CheckConstraint(
            "reporter_role IN ('passenger', 'driver', 'admin')",
            name="ck_trip_safety_reporter_role",
        ),
        CheckConstraint(
            "incident_type IN ('sos_emergency', 'medical', 'vehicle_breakdown', 'safety_concern', 'route_deviation')",
            name="ck_trip_safety_incident_type",
        ),
        CheckConstraint(
            "severity IN ('high', 'critical')",
            name="ck_trip_safety_severity",
        ),
        CheckConstraint(
            "status IN ('open', 'acknowledged', 'resolved')",
            name="ck_trip_safety_status",
        ),
        CheckConstraint(
            "latitude IS NULL OR (latitude >= -90.0 AND latitude <= 90.0)",
            name="ck_trip_safety_lat_range",
        ),
        CheckConstraint(
            "longitude IS NULL OR (longitude >= -180.0 AND longitude <= 180.0)",
            name="ck_trip_safety_lng_range",
        ),
        Index("ix_trip_safety_trip_created", "trip_id", "created_at"),
        Index("ix_trip_safety_status_created", "status", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    trip_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("trips.id", ondelete="CASCADE"), nullable=False, index=True
    )
    booking_id: Mapped[Optional[str]] = mapped_column(
        String(64), ForeignKey("trip_bookings.id", ondelete="SET NULL"), nullable=True
    )
    reporter_user_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    reporter_role: Mapped[str] = mapped_column(String(24), nullable=False)
    incident_type: Mapped[str] = mapped_column(String(32), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False, default="high")
    description: Mapped[str] = mapped_column(String(500), nullable=False)
    latitude: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    longitude: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="open")
    acknowledged_by_user_id: Mapped[Optional[str]] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    acknowledged_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    resolution_notes: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    trip: Mapped["TripModel"] = relationship(foreign_keys=[trip_id])
    reporter_user: Mapped["UserModel"] = relationship(foreign_keys=[reporter_user_id])
