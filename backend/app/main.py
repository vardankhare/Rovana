"""
FastAPI Backend Application Entrypoint for Rovana.
AI-assisted Shared Cab Pooling Platform.
"""

import asyncio
from typing import Any, Dict
from fastapi import Depends, FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from contextlib import asynccontextmanager
from datetime import datetime, timezone, timedelta
from pathlib import Path
import os
from dotenv import load_dotenv
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

load_dotenv(dotenv_path=Path(__file__).resolve().parent.parent.parent / ".env")
load_dotenv()

from .database import engine, Base, SessionLocal, get_db
from .mailer import (
    get_smtp_config_diagnostics,
    is_dev_console_otp_enabled,
    is_valid_smtp_config,
)
from .sms import (
    SUPPORTED_SMS_PROVIDERS,
    get_sms_config_diagnostics,
    is_sms_enabled,
)
from .models import ConfirmedTripModel, PassengerRequestModel
from .routers import trips, matches, analytics, locations, auth, ride_requests, match_offers, bookings, shared_trips, drivers, vehicles, admin_fleet, admin_ops, driver_trips, notifications, tracking, demo_journey
from .services.location_service import ensure_canonical_locations
from .services.tracking_ws import tracking_ws_manager


def seed_initial_demo_data():
    """Seed initial trips in database once in non-production environments for demo evaluation."""
    if is_production_environment():
        return
    db = SessionLocal()
    try:
        if db.query(ConfirmedTripModel).count() == 0:
            now = datetime.now()
            # 1. Upcoming Trip (Dadar to Airport T2)
            upcoming = ConfirmedTripModel(
                id="ROV-UP714",
                request_id="req_03",
                match_id="match_initial_01",
                status="upcoming",
                cab_category="Sedan",
                vehicle_model="Maruti Suzuki Dzire (White)",
                vehicle_plate="MH-02-DZ-4821 [DEMO]",
                driver_name="Rajesh V. Sharma",
                driver_avatar="https://images.unsplash.com/photo-1534528741775-53994a69daeb?auto=format&fit=crop&q=80&w=250",
                driver_rating=4.92,
                pickup_name="Dadar Central & Western Junction",
                drop_name="Chhatrapati Shivaji Maharaj Intl Airport (T2)",
                pickup_time="09:40",
                dropoff_time="10:25",
                duration_min=45,
                distance_km=14.2,
                user_solo_fare=340,
                user_pooled_fare=210,
                user_savings_amount=130,
                user_savings_pct=38.2,
                total_pooled_fare=390,
                passengers_count=2,
                stops_json=[
                    {
                        "sequence_order": 1,
                        "type": "pickup",
                        "passenger_id": "usr_me",
                        "passenger_name": "You",
                        "location_id": "dadar",
                        "location_name": "Dadar Central & Western Junction",
                        "lat": 19.0178,
                        "lng": 72.8478,
                        "estimated_time": "09:40",
                        "is_user": True
                    },
                    {
                        "sequence_order": 2,
                        "type": "pickup",
                        "passenger_id": "req_04",
                        "passenger_name": "Sneha Kulkarni",
                        "location_id": "bandra_stn",
                        "location_name": "Bandra Railway Station (Terminus)",
                        "lat": 19.0544,
                        "lng": 72.8402,
                        "estimated_time": "09:52",
                        "is_user": False
                    },
                    {
                        "sequence_order": 3,
                        "type": "dropoff",
                        "passenger_id": "usr_me",
                        "passenger_name": "You",
                        "location_id": "airport_t2",
                        "location_name": "Chhatrapati Shivaji Maharaj Intl Airport (T2)",
                        "lat": 19.0974,
                        "lng": 72.8744,
                        "estimated_time": "10:25",
                        "is_user": True
                    }
                ],
                co_passengers_json=[
                    {
                        "id": "req_04",
                        "name": "Sneha Kulkarni",
                        "pickup_name": "Bandra Railway Station",
                        "drop_name": "CSM Intl Airport T2",
                        "luggage": "1 Cabin + 1 Laptop bag",
                        "passengers": 1
                    }
                ],
                created_at=now - timedelta(hours=2)
            )

            # 2. Completed Trip (CSMT to Lower Parel)
            completed = ConfirmedTripModel(
                id="ROV-CP209",
                request_id="req_08",
                match_id="match_demo_prev",
                status="completed",
                cab_category="Sedan",
                vehicle_model="Tata Tigor EV (Electric Teal)",
                vehicle_plate="MH-47-EV-1988 [DEMO]",
                driver_name="Pooja N. Shinde",
                driver_avatar="https://images.unsplash.com/photo-1573496359142-b8d87734a5a2?auto=format&fit=crop&q=80&w=250",
                driver_rating=4.95,
                pickup_name="Chhatrapati Shivaji Maharaj Terminus (CSMT)",
                drop_name="Lower Parel (One World Center)",
                pickup_time="08:15",
                dropoff_time="08:50",
                duration_min=35,
                distance_km=9.8,
                user_solo_fare=260,
                user_pooled_fare=165,
                user_savings_amount=95,
                user_savings_pct=36.5,
                total_pooled_fare=310,
                passengers_count=2,
                stops_json=[
                    {
                        "sequence_order": 1,
                        "type": "pickup",
                        "passenger_name": "You",
                        "location_name": "CSMT",
                        "estimated_time": "08:15",
                        "is_user": True
                    },
                    {
                        "sequence_order": 2,
                        "type": "dropoff",
                        "passenger_name": "You",
                        "location_name": "Lower Parel",
                        "estimated_time": "08:50",
                        "is_user": True
                    }
                ],
                co_passengers_json=[
                    {
                        "name": "Aditya Kapoor",
                        "pickup_name": "CSMT",
                        "drop_name": "Lower Parel"
                    }
                ],
                created_at=now - timedelta(days=1)
            )

            db.add(upcoming)
            db.add(completed)
            db.commit()
    finally:
        db.close()

def is_production_environment() -> bool:
    return os.getenv("ENVIRONMENT", "development").strip().lower() == "production"


def get_validated_cors_origins() -> list[str]:
    """
    Parse explicit CORS_ORIGINS allowlist.
    Wildcards ('*') are strictly disallowed alongside allow_credentials=True.
    """
    raw_origins = os.getenv("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000")
    origins = [
        origin.strip().rstrip("/")
        for origin in raw_origins.split(",")
        if origin.strip()
    ]
    if any(origin == "*" for origin in origins):
        raise RuntimeError(
            "SECURITY ERROR: Wildcard '*' in CORS_ORIGINS is forbidden when credentials are enabled."
        )
    if is_production_environment() and not origins:
        raise RuntimeError(
            "SECURITY ERROR: CORS_ORIGINS must define at least one explicit origin in production."
        )
    return origins


def validate_production_configuration() -> None:
    """
    Fail closed on unsafe development/testing configuration toggles when ENVIRONMENT=production.
    Safe in local development so existing developer environments remain operational.
    """
    origins = get_validated_cors_origins()
    if not is_production_environment():
        return

    jwt_secret = os.getenv("JWT_SECRET_KEY", "").strip()
    if not jwt_secret or len(jwt_secret) < 32 or jwt_secret.lower().startswith("replace-with"):
        raise RuntimeError(
            "PRODUCTION SECURITY ERROR: A strong non-placeholder JWT_SECRET_KEY (>= 32 chars) is required."
        )
    if os.getenv("ALLOW_DEV_CONSOLE_OTP", "false").strip().lower() == "true":
        raise RuntimeError(
            "PRODUCTION SECURITY ERROR: ALLOW_DEV_CONSOLE_OTP=true is forbidden when ENVIRONMENT=production."
        )
    if os.getenv("ALLOW_DEV_BROWSER_OTP", "false").strip().lower() == "true":
        raise RuntimeError(
            "PRODUCTION SECURITY ERROR: ALLOW_DEV_BROWSER_OTP=true is forbidden when ENVIRONMENT=production."
        )
    if os.getenv("ALLOW_RUNTIME_SMTP_CONFIG", "false").strip().lower() == "true":
        raise RuntimeError(
            "PRODUCTION SECURITY ERROR: ALLOW_RUNTIME_SMTP_CONFIG=true is forbidden when ENVIRONMENT=production."
        )
    if not is_valid_smtp_config():
        missing_smtp = ", ".join(get_smtp_config_diagnostics()["missing_fields"])
        raise RuntimeError(
            f"PRODUCTION SECURITY ERROR: Valid non-placeholder SMTP configuration is required (missing: {missing_smtp})."
        )

    raw_sms_provider = os.getenv("SMS_PROVIDER", "").strip().lower()
    if raw_sms_provider and raw_sms_provider not in SUPPORTED_SMS_PROVIDERS:
        raise RuntimeError(
            f"PRODUCTION CONFIGURATION ERROR: Unsupported SMS_PROVIDER '{raw_sms_provider}'. Supported: {', '.join(SUPPORTED_SMS_PROVIDERS)}."
        )

    if is_sms_enabled():
        sms_explicitly_started = any(
            bool(os.getenv(k, "").strip())
            for k in (
                "MSG91_AUTH_KEY",
                "MSG91_TEMPLATE_ID",
                "MSG91_SENDER_ID",
                "TWILIO_ACCOUNT_SID",
                "TWILIO_AUTH_TOKEN",
                "TWILIO_FROM_NUMBER",
                "TWILIO_MESSAGING_SERVICE_SID",
            )
        )
        if sms_explicitly_started:
            sms_diag = get_sms_config_diagnostics()
            if not sms_diag["configured"]:
                missing_sms = ", ".join(sms_diag["missing_fields"])
                raise RuntimeError(
                    f"PRODUCTION CONFIGURATION ERROR: Incomplete/placeholder {sms_diag['provider'].upper()} SMS credentials (missing: {missing_sms})."
                )

    enable_https = os.getenv("ENABLE_HTTPS", "false").strip().lower() == "true"
    enable_hsts = os.getenv("ENABLE_HSTS", "false").strip().lower() == "true"
    if enable_hsts and not enable_https:
        raise RuntimeError(
            "PRODUCTION SECURITY ERROR: ENABLE_HSTS=true requires ENABLE_HTTPS=true with active TLS."
        )
    if enable_https:
        for origin in origins:
            if not origin.lower().startswith("https://"):
                raise RuntimeError(
                    "PRODUCTION SECURITY ERROR: CORS_ORIGINS must use https:// origins when ENABLE_HTTPS=true."
                )
        pub_api = os.getenv("NEXT_PUBLIC_API_URL", "").strip()
        if pub_api and not pub_api.lower().startswith("https://"):
            raise RuntimeError(
                "PRODUCTION SECURITY ERROR: NEXT_PUBLIC_API_URL must use https:// when ENABLE_HTTPS=true."
            )


def verify_production_schema_ready(bind_engine) -> None:
    """
    Ensure production starts only against an Alembic-migrated database without invoking
    `Base.metadata.create_all()`, preventing schema/migration conflicts on fresh PostgreSQL.
    """
    inspector = inspect(bind_engine)
    if not inspector.has_table("alembic_version"):
        raise RuntimeError(
            "PRODUCTION STARTUP ERROR: Database is uninitialized ('alembic_version' table missing). "
            "Run 'alembic -c backend/alembic.ini upgrade head' before starting production."
        )

    with bind_engine.connect() as conn:
        versions = [
            str(r[0]).strip()
            for r in conn.execute(text("SELECT version_num FROM alembic_version")).fetchall()
            if r and r[0]
        ]
    if not versions:
        raise RuntimeError(
            "PRODUCTION STARTUP ERROR: 'alembic_version' has no applied revision. "
            "Run 'alembic -c backend/alembic.ini upgrade head' before starting production."
        )

    alembic_ini = Path(__file__).resolve().parent.parent / "alembic.ini"
    if alembic_ini.exists():
        from alembic.config import Config
        from alembic.script import ScriptDirectory

        heads = set(ScriptDirectory.from_config(Config(str(alembic_ini))).get_heads())
        if heads and not (set(versions) & heads):
            raise RuntimeError(
                f"PRODUCTION STARTUP ERROR: Database revision {versions} does not match Alembic head {sorted(heads)}. "
                "Run 'alembic -c backend/alembic.ini upgrade head'."
            )


def log_configuration_readiness() -> Dict[str, Any]:
    """
    Emit concise, zero-secret startup configuration readiness logs for SMTP email
    and SMS OTP gateways, accurately identifying missing environment variables.
    """
    env_mode = "production" if is_production_environment() else "development"
    smtp_diag = get_smtp_config_diagnostics()
    sms_diag = get_sms_config_diagnostics()
    dev_otp = is_dev_console_otp_enabled()

    if smtp_diag["configured"]:
        print(
            f"[ROVANA CONFIG] env={env_mode} email_otp=CONFIGURED "
            f"(port={smtp_diag['port']}, tls={smtp_diag['use_tls']}, ssl={smtp_diag['use_ssl']})"
        )
    else:
        missing_smtp = ", ".join(smtp_diag["missing_fields"])
        print(
            f"[ROVANA CONFIG] env={env_mode} email_otp=UNCONFIGURED "
            f"(missing=[{missing_smtp}], dev_console_otp={dev_otp})"
        )

    provider = str(sms_diag["provider"]).upper()
    if not sms_diag["enabled"]:
        print(f"[ROVANA CONFIG] env={env_mode} sms_otp=DISABLED (provider={provider}, SMS_ENABLED=false)")
    elif sms_diag["configured"]:
        print(f"[ROVANA CONFIG] env={env_mode} sms_otp=CONFIGURED (provider={provider})")
    else:
        missing_sms = ", ".join(sms_diag["missing_fields"])
        print(
            f"[ROVANA CONFIG] env={env_mode} sms_otp=UNCONFIGURED "
            f"(provider={provider}, missing=[{missing_sms}])"
        )

    return {
        "environment": env_mode,
        "smtp": smtp_diag,
        "sms": sms_diag,
        "dev_console_otp": dev_otp,
    }


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    FastAPI application lifespan manager.
    Initializes database metadata safely in non-production, enforces Alembic migration
    readiness in production (never calling create_all), verifies environment safety,
    binds WS event loop, and closes open WS on shutdown.
    """
    validate_production_configuration()
    log_configuration_readiness()
    tracking_ws_manager.bind_loop(asyncio.get_running_loop())
    if is_production_environment():
        verify_production_schema_ready(engine)
    else:
        Base.metadata.create_all(bind=engine)
        seed_initial_demo_data()
    db = SessionLocal()
    try:
        ensure_canonical_locations(db)
    finally:
        db.close()
    try:
        yield
    finally:
        await tracking_ws_manager.close_all()


_expose_docs = (
    not is_production_environment()
    or os.getenv("EXPOSE_API_DOCS", "false").strip().lower() == "true"
)

app = FastAPI(
    title="Rovana Mobility API",
    description="Backend API for Rovana AI-assisted Shared Cab Pooling Platform (Demonstration Prototype)",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs" if _expose_docs else None,
    redoc_url="/redoc" if _expose_docs else None,
    openapi_url="/openapi.json" if _expose_docs else None,
)

# Enable explicit origin CORS for Next.js frontend (never use wildcard '*' with credentials)
allowed_origins = get_validated_cors_origins()

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.middleware("http")
async def add_backend_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault(
        "Permissions-Policy", "camera=(), microphone=(), geolocation=(self)"
    )
    if request.url.path.startswith("/api/v1/") and "cache-control" not in {
        k.lower() for k in response.headers.keys()
    }:
        response.headers["Cache-Control"] = "no-store"
    return response

# Legacy prototype routers are excluded in production to prevent shared-cache/demo-data exposure
if not is_production_environment():
    app.include_router(trips.router, prefix="/api/v1")
    app.include_router(matches.router, prefix="/api/v1")
    app.include_router(analytics.router, prefix="/api/v1")
    app.include_router(demo_journey.router, prefix="/api/v1")
app.include_router(locations.router, prefix="/api/v1")
app.include_router(auth.router, prefix="/api/v1")
app.include_router(ride_requests.router, prefix="/api/v1")
app.include_router(match_offers.router, prefix="/api/v1")
app.include_router(bookings.router, prefix="/api/v1")
app.include_router(shared_trips.router, prefix="/api/v1")
app.include_router(drivers.router, prefix="/api/v1")
app.include_router(vehicles.router, prefix="/api/v1")
app.include_router(admin_fleet.router, prefix="/api/v1")
app.include_router(admin_ops.router, prefix="/api/v1")
app.include_router(driver_trips.router, prefix="/api/v1")
app.include_router(notifications.router, prefix="/api/v1")
app.include_router(tracking.router, prefix="/api/v1")

@app.get("/")
def root():
    return {
        "app": "Rovana AI-Assisted Shared Cab Pooling API",
        "tagline": "Same Direction. Smarter Journeys.",
        "status": "online",
        "version": "1.0.0",
        "notice": "Demonstration Prototype for Student Competition. Fictional drivers & simulated fares.",
        "docs_url": "/docs" if _expose_docs else None
    }

@app.get("/api/v1/health")
def health_check():
    return {
        "status": "healthy",
        "service": "rovana-backend",
        "timestamp": datetime.now(timezone.utc).isoformat()
    }


@app.get("/api/v1/ready")
def readiness_check(db: Session = Depends(get_db)):
    """Verify database connectivity cleanly without exposing configuration or secrets."""
    try:
        db.execute(text("SELECT 1")).scalar()
        return {
            "status": "ready",
            "database": "connected",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
    except Exception:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "status": "unavailable",
                "database": "unreachable",
                "timestamp": datetime.now(timezone.utc).isoformat(),
            },
        )
