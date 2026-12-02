"""
Authentication Router for Rovana Mobility.
Implements secure OTP dispatch, attempt limits, rate limiting,
RFC 7519 JWT session issuance, and RBAC admin protection.
"""

import os
import uuid
from datetime import datetime, timezone, timedelta
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from pydantic import BaseModel, Field

from ..database import get_db
from ..models import UserModel, EmailVerificationModel, PhoneVerificationModel
from ..repositories.booking_repo import atomic_write_transaction
from ..services import tracking_service
from ..mailer import (
    get_smtp_config_diagnostics,
    is_valid_email,
    is_valid_smtp_config,
    is_dev_console_otp_enabled,
    is_dev_browser_otp_enabled,
    mask_email_address,
    generate_verification_code,
    send_verification_email,
    set_smtp_config,
    get_smtp_status,
)
from ..sms import (
    get_sms_config_diagnostics,
    get_sms_status,
    is_dev_browser_sms_otp_enabled,
    is_valid_sms_config,
    mask_phone_number,
    normalize_and_validate_phone,
    send_verification_sms,
)
from ..auth_jwt import (
    create_access_token,
    get_current_user,
    get_current_admin,
    hash_otp_code,
    verify_otp_hash,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _ensure_utc(dt: datetime) -> datetime:
    """Normalizes naive SQLite datetimes to UTC timezone-aware datetimes."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _get_configured_admin_emails() -> set:
    raw = os.getenv("ADMIN_EMAILS", "")
    return {e.strip().lower() for e in raw.split(",") if e.strip()}


class SendCodeRequest(BaseModel):
    email: str = Field(..., description="Valid passenger email address")
    verification_type: str = Field("signup", description="'signup' or 'login'")


class VerifyCodeRequest(BaseModel):
    email: str = Field(..., description="Passenger email address")
    code: str = Field(..., description="6-digit verification PIN received via email")
    full_name: Optional[str] = Field("Rovana Commuter", description="Passenger display name")


class SMTPConfigRequest(BaseModel):
    smtp_host: str
    smtp_port: int = 587
    smtp_user: str
    smtp_password: str
    smtp_from: Optional[str] = None


class PhoneSendCodeRequest(BaseModel):
    country_code: Optional[str] = Field("+91", description="International dialing prefix (e.g. +91, +1, +44)")
    phone_number: str = Field(..., description="Mobile number (national digits or E.164 format)")
    verification_type: str = Field("signup", description="'signup' or 'login'")


class PhoneVerifyCodeRequest(BaseModel):
    country_code: Optional[str] = Field("+91", description="International dialing prefix (e.g. +91, +1, +44)")
    phone_number: str = Field(..., description="Mobile number")
    code: str = Field(..., description="6-digit verification PIN received via SMS")
    full_name: Optional[str] = Field(None, description="Full display name required during registration")
    email: Optional[str] = Field(None, description="Optional email address")
    verification_type: str = Field("signup", description="'signup' or 'login'")


@router.get("/sms-status")
def sms_status():
    """
    Return public-safe SMS gateway readiness boolean and active provider key.
    Never exposes API keys, account SIDs, tokens, or sender phone numbers.
    """
    return get_sms_status()


@router.get("/smtp-status")
def smtp_status():
    """
    Returns public-safe SMTP configuration boolean status.
    Never reveals server hosts, usernames, passwords, or sender emails publicly.
    """
    return get_smtp_status(include_details=False)


@router.post("/smtp-config")
def update_smtp_config(
    payload: SMTPConfigRequest,
    admin_user: UserModel = Depends(get_current_admin),
):
    """
    Configure live SMTP credentials at runtime in memory.
    STRICTLY RESTRICTED:
    - Requires verified Administrator role authorization (401/403 otherwise).
    - Disabled in production unless ALLOW_RUNTIME_SMTP_CONFIG=true.
    Note: Runtime memory settings reset on restart; prefer .env variables.
    """
    allow_runtime = os.getenv("ALLOW_RUNTIME_SMTP_CONFIG", "false").lower() == "true"
    if not allow_runtime:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Runtime SMTP modification is disabled by security policy. Configure SMTP variables in .env instead.",
        )

    set_smtp_config(
        host=payload.smtp_host,
        port=payload.smtp_port,
        user=payload.smtp_user,
        password=payload.smtp_password,
        from_email=payload.smtp_from,
    )
    return {
        "success": True,
        "message": f"Runtime SMTP updated by admin {admin_user.email}. Note: changes are ephemeral in memory.",
        "status": get_smtp_status(include_details=True),
    }


def _handle_send_verification_code(payload: SendCodeRequest, db: Session):
    """
    Validate recipient email, enforce SMTP configuration or explicit local dev opt-in,
    enforce 60-second resend cooldown, deliver a unique per-request 6-digit OTP via SMTP,
    preserve previously valid OTPs if delivery fails, and never expose OTPs in responses.
    """
    email_clean = payload.email.strip().lower()

    if not is_valid_email(email_clean):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please provide a valid, well-formed email address.",
        )

    is_prod = os.getenv("ENVIRONMENT", "development").strip().lower() == "production"
    smtp_diag = get_smtp_config_diagnostics()
    smtp_ready = bool(smtp_diag["configured"])
    dev_console_opt_in = is_dev_console_otp_enabled()
    dev_browser_opt_in = is_dev_browser_otp_enabled()

    if is_prod and not smtp_ready:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Verification email service is not configured on the server.",
        )
    if not smtp_ready and not dev_console_opt_in and not dev_browser_opt_in:
        missing_smtp = ", ".join(smtp_diag["missing_fields"]) or (
            "SMTP_HOST, SMTP_PORT, SMTP_USERNAME, SMTP_PASSWORD, SMTP_FROM_EMAIL"
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                f"Email delivery is not configured on this server (missing: {missing_smtp}). "
                "See OTP_SETUP_GUIDE.md to configure Gmail/SMTP credentials."
            ),
        )

    masked = mask_email_address(email_clean)

    existing_user = db.query(UserModel).filter(UserModel.email == email_clean).first()
    if existing_user and not bool(getattr(existing_user, "is_active", True)):
        # Do not disclose suspension status or issue/dispatch OTP codes unauthenticated
        return {
            "success": True,
            "email": email_clean,
            "masked_email": masked,
            "verification_type": payload.verification_type,
            "is_smtp_sent": True if (is_prod or smtp_ready) else False,
            "delivery_mode": "smtp" if (is_prod or smtp_ready) else "console_dev",
            "message": f"If this account is eligible, a verification code has been dispatched to {masked}.",
            "expires_in_minutes": 10,
        }

    now = datetime.now(timezone.utc)

    # 1. Rate Limiting / Abuse Prevention: Check recent dispatch within 60s
    latest_record = (
        db.query(EmailVerificationModel)
        .filter(EmailVerificationModel.email == email_clean)
        .order_by(EmailVerificationModel.created_at.desc())
        .first()
    )
    if latest_record and latest_record.created_at:
        elapsed_secs = (now - _ensure_utc(latest_record.created_at)).total_seconds()
        if elapsed_secs < 60:
            wait_secs = max(1, int(60 - elapsed_secs))
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"A verification code was recently sent. Please wait {wait_secs} seconds before requesting a new code.",
            )

    # 2. Generate cryptographically secure 6-digit PIN and attempt delivery BEFORE
    # invalidating any still-valid existing verification code in the database.
    code = generate_verification_code()
    expires_at = now + timedelta(minutes=10)

    use_browser_preview = (not is_prod) and (not smtp_ready) and dev_browser_opt_in
    if use_browser_preview:
        dispatch_res = {
            "success": True,
            "smtp_attempted": False,
            "is_smtp_sent": False,
            "delivery_mode": "dev_browser",
            "smtp_error": None,
        }
    else:
        dispatch_res = send_verification_email(
            to_email=email_clean,
            code=code,
            verification_type=payload.verification_type,
        )
        if (
            (is_prod and not dispatch_res.get("is_smtp_sent"))
            or (smtp_ready and not dispatch_res.get("is_smtp_sent"))
            or (dispatch_res.get("smtp_attempted") and not dispatch_res.get("is_smtp_sent"))
            or not dispatch_res.get("success")
        ):
            err_kind = dispatch_res.get("smtp_error")
            if dispatch_res.get("smtp_attempted") and err_kind:
                detail_msg = (
                    f"SMTP delivery failed while sending verification email ({err_kind}). "
                    "Verify SMTP host/port/TLS settings and Gmail App Password."
                )
            else:
                detail_msg = (
                    "Unable to deliver verification email at this time. Please verify SMTP settings or try again shortly."
                )
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=detail_msg,
            )

    # 3. Hash OTP at rest and atomically swap active OTP record only after delivery succeeded
    hashed_code = hash_otp_code(code)
    with atomic_write_transaction(db):
        db.query(EmailVerificationModel).filter(
            EmailVerificationModel.email == email_clean,
            EmailVerificationModel.is_used == False,
        ).update({"is_used": True})

        record = EmailVerificationModel(
            id=f"ver_{uuid.uuid4().hex[:10]}",
            email=email_clean,
            code=hashed_code,
            verification_type=payload.verification_type,
            expires_at=expires_at,
            attempts=0,
            max_attempts=5,
            is_used=False,
            delivery_status="sent" if dispatch_res["is_smtp_sent"] else "simulated",
            created_at=now,
        )
        db.add(record)

    # 4. Strictly omit OTP PIN in production/SMTP/console modes; expose ONLY in explicit non-prod browser preview
    is_smtp_sent = bool(dispatch_res["is_smtp_sent"])
    delivery_mode = dispatch_res.get(
        "delivery_mode", "smtp" if is_smtp_sent else "console_dev"
    )
    resp_payload = {
        "success": True,
        "email": email_clean,
        "masked_email": masked,
        "verification_type": payload.verification_type,
        "is_smtp_sent": is_smtp_sent,
        "delivery_mode": delivery_mode,
        "message": (
            f"A 6-digit verification code has been sent to {masked}."
            if is_smtp_sent
            else (
                f"Local preview active: enter the verification code shown below for {masked}."
                if use_browser_preview
                else f"Local development opt-in active: verification PIN generated for {masked}."
            )
        ),
        "expires_in_minutes": 10,
    }
    if use_browser_preview and not is_prod and not is_smtp_sent:
        resp_payload["dev_otp_code"] = code
    return resp_payload


@router.post("/send-code")
def send_code(payload: SendCodeRequest, db: Session = Depends(get_db)):
    """Dispatch a unique 6-digit verification code for registration or sign-in."""
    return _handle_send_verification_code(payload, db)


@router.post("/resend-code")
def resend_code(payload: SendCodeRequest, db: Session = Depends(get_db)):
    """Resend a fresh 6-digit verification code subject to cooldown and SMTP delivery checks."""
    return _handle_send_verification_code(payload, db)


@router.post("/verify-code")
def verify_code(payload: VerifyCodeRequest, db: Session = Depends(get_db)):
    """
    Verifies the submitted 6-digit PIN using constant-time comparison inside a
    serialized database transaction so concurrent requests cannot race attempt limits.
    Enforces expiration (10 min), maximum attempt limits (5 tries), and single-use invalidation.
    Issues a cryptographically signed RFC 7519 JWT session token.
    """
    email_clean = payload.email.strip().lower()
    code_clean = payload.code.strip()
    now = datetime.now(timezone.utc)

    err_status: Optional[int] = None
    err_detail: Optional[str] = None
    token: Optional[str] = None
    user_payload: Optional[dict] = None
    welcome_name: str = "Rovana Traveler"

    with atomic_write_transaction(db):
        # 1. Lock latest unused verification record for this email
        q = (
            db.query(EmailVerificationModel)
            .filter(
                EmailVerificationModel.email == email_clean,
                EmailVerificationModel.is_used == False,
            )
            .order_by(EmailVerificationModel.created_at.desc())
        )
        if db.bind is not None and db.bind.dialect.name == "postgresql":
            q = q.with_for_update()
        verification = q.first()

        if not verification:
            err_status = status.HTTP_400_BAD_REQUEST
            err_detail = "No active verification code found. Please request a new code."
        elif _ensure_utc(verification.expires_at) < now:
            verification.is_used = True
            err_status = status.HTTP_400_BAD_REQUEST
            err_detail = "This verification code has expired. Please request a new code."
        else:
            attempts = verification.attempts or 0
            max_attempts = verification.max_attempts or 5
            if attempts >= max_attempts:
                verification.is_used = True
                err_status = status.HTTP_400_BAD_REQUEST
                err_detail = "Maximum verification attempts exceeded. For security, this code has been invalidated. Please request a new code."
            elif not code_clean or not verify_otp_hash(verification.code, code_clean):
                verification.attempts = attempts + 1
                remaining = max_attempts - verification.attempts
                if remaining <= 0:
                    verification.is_used = True
                    err_status = status.HTTP_400_BAD_REQUEST
                    err_detail = "Invalid verification code. Maximum attempts exceeded. Code has been invalidated."
                else:
                    err_status = status.HTTP_400_BAD_REQUEST
                    err_detail = f"Invalid verification code. {remaining} attempt{'s' if remaining != 1 else ''} remaining."
            else:
                # 5. Code verified! Mark as used immediately to prevent replay attacks
                verification.is_used = True

                # 6. Find or register user (Admin role strictly gated by ADMIN_EMAILS env configuration)
                admin_emails = _get_configured_admin_emails()
                is_configured_admin = email_clean in admin_emails

                user = db.query(UserModel).filter(UserModel.email == email_clean).first()
                if user and not bool(getattr(user, "is_active", True)):
                    err_status = status.HTTP_403_FORBIDDEN
                    err_detail = "This account has been suspended by an administrator. Contact support for assistance."
                else:
                    if not user:
                        user = UserModel(
                            id=f"usr_{uuid.uuid4().hex[:8]}",
                            email=email_clean,
                            full_name=payload.full_name or "Rovana Traveler",
                            role="admin" if is_configured_admin else "commuter",
                            is_verified=True,
                            is_active=True,
                            created_at=now,
                        )
                        db.add(user)
                    else:
                        if payload.full_name and payload.full_name != "Rovana Commuter":
                            user.full_name = payload.full_name
                        if is_configured_admin:
                            user.role = "admin"
                        user.is_verified = True

                    db.flush()
                    role = getattr(user, "role", "commuter") or "commuter"
                    token = create_access_token({
                        "sub": user.id,
                        "email": user.email,
                        "role": role,
                        "name": user.full_name,
                        "tv": int(getattr(user, "token_version", 1) or 1),
                    })
                    welcome_name = user.full_name
                    user_payload = {
                        "id": user.id,
                        "email": user.email,
                        "full_name": user.full_name,
                        "phone": user.phone,
                        "phone_verified": bool(getattr(user, "phone_verified", False)),
                        "role": role,
                        "is_verified": user.is_verified,
                        "is_active": bool(getattr(user, "is_active", True)),
                    }

    if err_status is not None:
        raise HTTPException(status_code=err_status, detail=err_detail)

    return {
        "success": True,
        "token": token,
        "user": user_payload,
        "message": f"Welcome to Rovana, {welcome_name}! Your session is verified.",
    }


def _handle_send_phone_verification_code(payload: PhoneSendCodeRequest, db: Session):
    """
    Validate international mobile phone number, fail closed if genuine SMS gateway is
    unconfigured, enforce per-phone cooldown and burst caps, send a real SMS containing
    a unique cryptographically secure 6-digit OTP, and hash the OTP at rest.
    """
    vtype = (payload.verification_type or "signup").strip().lower()
    if vtype not in ("signup", "login"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="verification_type must be 'signup' or 'login'.",
        )

    ok_phone, phone_e164, phone_err = normalize_and_validate_phone(
        payload.phone_number,
        payload.country_code,
    )
    if not ok_phone or not phone_e164:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=phone_err or "Please provide a valid mobile phone number with country code.",
        )

    is_prod = os.getenv("ENVIRONMENT", "development").strip().lower() == "production"
    sms_diag = get_sms_config_diagnostics()
    dev_browser_sms = (
        (not is_prod)
        and sms_diag["enabled"]
        and (not sms_diag["configured"])
        and is_dev_browser_sms_otp_enabled()
    )
    if not sms_diag["enabled"]:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="SMS delivery is disabled on this server (SMS_ENABLED=false).",
        )
    if (not sms_diag["configured"] or not is_valid_sms_config()) and not dev_browser_sms:
        provider_label = str(sms_diag["provider"]).upper()
        missing_sms = ", ".join(sms_diag["missing_fields"])
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                f"SMS delivery is not configured on this server for {provider_label} "
                f"(missing: {missing_sms}). See OTP_SETUP_GUIDE.md to configure provider credentials."
            ),
        )

    masked_phone = mask_phone_number(phone_e164)
    existing_user = (
        db.query(UserModel)
        .filter(UserModel.phone == phone_e164, UserModel.phone_verified == True)
        .first()
    )
    if existing_user and not bool(getattr(existing_user, "is_active", True)):
        # Do not disclose account suspension status or issue OTPs unauthenticated
        return {
            "success": True,
            "phone": phone_e164,
            "masked_phone": masked_phone,
            "verification_type": vtype,
            "is_sms_sent": True,
            "delivery_mode": "sms",
            "message": f"If this account is eligible, a 6-digit verification SMS has been sent to {masked_phone}.",
            "expires_in_minutes": 10,
        }

    now = datetime.now(timezone.utc)

    # 1. Per-phone 60-second resend cooldown
    latest_record = (
        db.query(PhoneVerificationModel)
        .filter(PhoneVerificationModel.phone_e164 == phone_e164)
        .order_by(PhoneVerificationModel.created_at.desc())
        .first()
    )
    if latest_record and latest_record.created_at:
        elapsed_secs = (now - _ensure_utc(latest_record.created_at)).total_seconds()
        if elapsed_secs < 60:
            wait_secs = max(1, int(60 - elapsed_secs))
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"A verification SMS was recently sent. Please wait {wait_secs} seconds before requesting a new code.",
            )

    # 2. Rolling 15-minute SMS request rate cap per mobile number (max 5 sends)
    window_start = now - timedelta(minutes=15)
    recent_sends = (
        db.query(PhoneVerificationModel)
        .filter(
            PhoneVerificationModel.phone_e164 == phone_e164,
            PhoneVerificationModel.created_at >= window_start,
        )
        .count()
    )
    if recent_sends >= 5:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many SMS verification requests for this number. Please wait 15 minutes before trying again.",
        )

    # 3. Generate secure 6-digit OTP and call the genuine SMS provider API BEFORE saving/invalidating DB state
    code = generate_verification_code()
    expires_at = now + timedelta(minutes=10)
    if dev_browser_sms:
        dispatch_res = {
            "success": True,
            "is_sms_sent": False,
            "provider": str(sms_diag["provider"]),
            "delivery_mode": "dev_browser",
            "provider_message_id": None,
        }
    else:
        dispatch_res = send_verification_sms(
            to_phone_e164=phone_e164,
            code=code,
            verification_type=vtype,
        )
        if not dispatch_res.get("is_sms_sent") or not dispatch_res.get("success"):
            provider_label = str(dispatch_res.get("provider") or sms_diag["provider"]).upper()
            err_reason = dispatch_res.get("error") or "Upstream SMS gateway failure"
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=(
                    f"{provider_label} SMS delivery failed: {err_reason} "
                    "Verify your phone number and gateway account status, then try again."
                ),
            )

    # 4. Persist salted HMAC-SHA256 hash and atomically invalidate prior unused codes for this number
    hashed_code = hash_otp_code(code)
    with atomic_write_transaction(db):
        db.query(PhoneVerificationModel).filter(
            PhoneVerificationModel.phone_e164 == phone_e164,
            PhoneVerificationModel.is_used == False,
        ).update({"is_used": True})

        record = PhoneVerificationModel(
            id=f"pver_{uuid.uuid4().hex[:10]}",
            phone_e164=phone_e164,
            code=hashed_code,
            verification_type=vtype,
            expires_at=expires_at,
            attempts=0,
            max_attempts=5,
            is_used=False,
            delivery_status="sent" if dispatch_res.get("is_sms_sent") else "simulated_browser",
            provider=str(dispatch_res.get("provider") or "msg91"),
            provider_message_id=dispatch_res.get("provider_message_id"),
            created_at=now,
        )
        db.add(record)

    sms_sent = bool(dispatch_res.get("is_sms_sent"))
    sms_resp = {
        "success": True,
        "phone": phone_e164,
        "masked_phone": masked_phone,
        "verification_type": vtype,
        "is_sms_sent": sms_sent,
        "delivery_mode": "sms" if sms_sent else "dev_browser",
        "provider": dispatch_res.get("provider"),
        "message": (
            f"A 6-digit verification code has been sent via SMS to {masked_phone}."
            if sms_sent
            else f"Local preview active: enter the verification code shown below for {masked_phone}."
        ),
        "expires_in_minutes": 10,
    }
    if dev_browser_sms and not is_prod and not sms_sent:
        sms_resp["dev_otp_code"] = code
    return sms_resp


@router.post("/phone/send-code")
def send_phone_code(payload: PhoneSendCodeRequest, db: Session = Depends(get_db)):
    """Dispatch a cryptographically secure 6-digit OTP via real SMS."""
    return _handle_send_phone_verification_code(payload, db)


@router.post("/phone/resend-code")
def resend_phone_code(payload: PhoneSendCodeRequest, db: Session = Depends(get_db)):
    """Resend a fresh SMS verification code subject to cooldown and rolling rate limits."""
    return _handle_send_phone_verification_code(payload, db)


@router.post("/phone/verify-code")
def verify_phone_code(payload: PhoneVerifyCodeRequest, db: Session = Depends(get_db)):
    """
    Verify an SMS 6-digit OTP inside a serialized transaction, mark `phone_verified=True`,
    prevent duplicate phone/email registrations, and issue a signed JWT session token.
    """
    vtype = (payload.verification_type or "signup").strip().lower()
    if vtype not in ("signup", "login"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="verification_type must be 'signup' or 'login'.",
        )

    ok_phone, phone_e164, phone_err = normalize_and_validate_phone(
        payload.phone_number,
        payload.country_code,
    )
    if not ok_phone or not phone_e164:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=phone_err or "Please provide a valid mobile phone number.",
        )

    code_clean = (payload.code or "").strip()
    now = datetime.now(timezone.utc)
    window_start = now - timedelta(minutes=15)

    err_status: Optional[int] = None
    err_detail: Optional[str] = None
    token: Optional[str] = None
    user_payload: Optional[dict] = None
    welcome_name: str = "Rovana Traveler"

    with atomic_write_transaction(db):
        # Rolling 15-minute failed-attempt brute-force lock across recent SMS OTPs
        recent_records = (
            db.query(PhoneVerificationModel)
            .filter(
                PhoneVerificationModel.phone_e164 == phone_e164,
                PhoneVerificationModel.created_at >= window_start,
            )
            .all()
        )
        total_recent_failures = sum(int(r.attempts or 0) for r in recent_records)
        if total_recent_failures >= 10:
            err_status = status.HTTP_429_TOO_MANY_REQUESTS
            err_detail = "Too many failed verification attempts. Please wait 15 minutes before trying again."
        else:
            q = (
                db.query(PhoneVerificationModel)
                .filter(
                    PhoneVerificationModel.phone_e164 == phone_e164,
                    PhoneVerificationModel.is_used == False,
                )
                .order_by(PhoneVerificationModel.created_at.desc())
            )
            if db.bind is not None and db.bind.dialect.name == "postgresql":
                q = q.with_for_update()
            verification = q.first()

            if not verification:
                err_status = status.HTTP_400_BAD_REQUEST
                err_detail = "No active verification code found. Please request a new SMS code."
            elif _ensure_utc(verification.expires_at) < now:
                verification.is_used = True
                err_status = status.HTTP_400_BAD_REQUEST
                err_detail = "This verification code has expired. Please request a new SMS code."
            else:
                attempts = int(verification.attempts or 0)
                max_attempts = int(verification.max_attempts or 5)
                if attempts >= max_attempts:
                    verification.is_used = True
                    err_status = status.HTTP_400_BAD_REQUEST
                    err_detail = "Maximum verification attempts exceeded. For security, this code has been invalidated."
                elif not code_clean or not verify_otp_hash(verification.code, code_clean):
                    verification.attempts = attempts + 1
                    remaining = max_attempts - verification.attempts
                    if remaining <= 0:
                        verification.is_used = True
                        err_status = status.HTTP_400_BAD_REQUEST
                        err_detail = "Invalid verification code. Maximum attempts exceeded. Code has been invalidated."
                    else:
                        err_status = status.HTTP_400_BAD_REQUEST
                        err_detail = f"Invalid verification code. {remaining} attempt{'s' if remaining != 1 else ''} remaining."
                else:
                    verification.is_used = True
                    user = (
                        db.query(UserModel)
                        .filter(
                            UserModel.phone == phone_e164,
                            UserModel.phone_verified == True,
                        )
                        .first()
                    )

                    if user and not bool(getattr(user, "is_active", True)):
                        err_status = status.HTTP_403_FORBIDDEN
                        err_detail = "This account has been suspended by an administrator. Contact support for assistance."
                    elif vtype == "signup" and user is not None:
                        err_status = status.HTTP_409_CONFLICT
                        err_detail = "An account is already registered with this mobile number. Please sign in instead."
                    elif vtype == "login" and user is None:
                        err_status = status.HTTP_404_NOT_FOUND
                        err_detail = "No Rovana account is registered with this mobile number. Please sign up first."
                    else:
                        if vtype == "signup":
                            clean_name = (payload.full_name or "").strip()
                            if len(clean_name) < 2:
                                err_status = status.HTTP_400_BAD_REQUEST
                                err_detail = "Full name (at least 2 characters) is required to complete registration."
                            else:
                                optional_email: Optional[str] = None
                                if payload.email and payload.email.strip():
                                    email_candidate = payload.email.strip().lower()
                                    if not is_valid_email(email_candidate):
                                        err_status = status.HTTP_400_BAD_REQUEST
                                        err_detail = "Please provide a valid optional email address."
                                    else:
                                        email_owner = (
                                            db.query(UserModel)
                                            .filter(UserModel.email == email_candidate)
                                            .first()
                                        )
                                        if email_owner is not None:
                                            err_status = status.HTTP_409_CONFLICT
                                            err_detail = "This email address is already registered to another account."
                                        else:
                                            optional_email = email_candidate

                                if err_status is None:
                                    admin_emails = _get_configured_admin_emails()
                                    is_configured_admin = bool(optional_email and optional_email in admin_emails)
                                    user = UserModel(
                                        id=f"usr_{uuid.uuid4().hex[:8]}",
                                        email=optional_email,
                                        full_name=clean_name,
                                        phone=phone_e164,
                                        phone_verified=True,
                                        phone_verified_at=now,
                                        role="admin" if is_configured_admin else "commuter",
                                        is_verified=True,
                                        is_active=True,
                                        created_at=now,
                                    )
                                    db.add(user)
                        else:
                            assert user is not None
                            user.phone_verified = True
                            if getattr(user, "phone_verified_at", None) is None:
                                user.phone_verified_at = now
                            user.is_verified = True

                        if err_status is None and user is not None:
                            db.flush()
                            role = getattr(user, "role", "commuter") or "commuter"
                            token = create_access_token({
                                "sub": user.id,
                                "email": user.email,
                                "phone": user.phone,
                                "role": role,
                                "name": user.full_name,
                                "tv": int(getattr(user, "token_version", 1) or 1),
                            })
                            welcome_name = user.full_name
                            user_payload = {
                                "id": user.id,
                                "email": user.email,
                                "full_name": user.full_name,
                                "phone": user.phone,
                                "phone_verified": bool(getattr(user, "phone_verified", False)),
                                "role": role,
                                "is_verified": user.is_verified,
                                "is_active": bool(getattr(user, "is_active", True)),
                            }

    if err_status is not None:
        raise HTTPException(status_code=err_status, detail=err_detail)

    return {
        "success": True,
        "token": token,
        "user": user_payload,
        "message": f"Welcome to Rovana, {welcome_name}! Your mobile number is verified.",
    }


@router.get("/me")
def get_current_user_profile(
    current_user: UserModel = Depends(get_current_user),
):
    """
    Retrieve authenticated user profile based on validated Bearer token.
    Strictly authenticated: Rejects anonymous or invalid requests with 401.
    """
    return {
        "authenticated": True,
        "user": {
            "id": current_user.id,
            "email": current_user.email,
            "full_name": current_user.full_name,
            "phone": getattr(current_user, "phone", None),
            "phone_verified": bool(getattr(current_user, "phone_verified", False)),
            "role": getattr(current_user, "role", "commuter") or "commuter",
            "is_verified": current_user.is_verified,
            "is_active": bool(getattr(current_user, "is_active", True)),
        },
    }


@router.post("/logout")
def logout_session(
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Revoke all currently issued JWT sessions for the authenticated user by incrementing
    `token_version` atomically and disconnecting active WebSocket tracking sessions.
    """
    uid = str(current_user.id)
    with atomic_write_transaction(db):
        q = db.query(UserModel).filter(UserModel.id == uid)
        if db.bind is not None and db.bind.dialect.name == "postgresql":
            q = q.with_for_update(of=UserModel)
        locked = q.first()
        if locked is not None:
            locked.token_version = int(getattr(locked, "token_version", 1) or 1) + 1

    tracking_service.safe_revoke_user_tracking(
        uid,
        reason="User signed out; tracking session revoked.",
    )
    return {
        "success": True,
        "message": "Session revoked successfully.",
    }
