"""
Rovana Mobility — Cryptographic JWT Authentication & RBAC Engine.
Complies with RFC 7519 standard HMAC-SHA256 (HS256) using Python standard library.
Enforces token signature validation, expiration claims, and FastAPI dependencies.
"""

import base64
import json
import hmac
import hashlib
import os
import secrets
from pathlib import Path
from datetime import datetime, timezone, timedelta
from typing import Dict, Any, Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session
from dotenv import load_dotenv

from .database import get_db
from .models import UserModel

# Explicitly locate root .env regardless of working directory (e.g. running from /backend)
ROOT_ENV_PATH = Path(__file__).resolve().parent.parent.parent / ".env"
load_dotenv(dotenv_path=ROOT_ENV_PATH)
load_dotenv()  # Also support local backend/.env if present

# Fail-safe configuration check: NEVER invent a weak fallback secret
JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY", "").strip()
if not JWT_SECRET_KEY or len(JWT_SECRET_KEY) < 32:
    raise RuntimeError(
        "CRITICAL SECURITY ERROR: JWT_SECRET_KEY environment variable is missing or shorter than 32 characters. "
        "Configure a strong secret in .env (see .env.example) before starting the server."
    )

ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "10080"))  # 7 days
ALGORITHM = "HS256"

# FastAPI Bearer scheme
security_bearer = HTTPBearer(auto_error=False)


def _base64url_encode(data: bytes) -> str:
    """Encodes bytes to base64url string without trailing equals signs."""
    return base64.urlsafe_b64encode(data).decode("utf-8").rstrip("=")


def _base64url_decode(s: str) -> bytes:
    """Decodes base64url string with required padding."""
    padding = "=" * (-len(s) % 4)
    return base64.urlsafe_b64decode((s + padding).encode("utf-8"))


def hash_otp_code(code: str) -> str:
    """
    Cryptographically hashes an OTP PIN at rest using a unique per-record 128-bit salt
    and HMAC-SHA256 keyed with JWT_SECRET_KEY.
    Format: hmac_sha256$<hex_salt>$<hex_digest>
    """
    salt = secrets.token_hex(16)
    msg = f"{salt}:{code.strip()}".encode("utf-8")
    digest = hmac.new(JWT_SECRET_KEY.encode("utf-8"), msg, hashlib.sha256).hexdigest()
    return f"hmac_sha256${salt}${digest}"


def verify_otp_hash(stored_hash: str, candidate_code: str) -> bool:
    """
    Constant-time OTP hash verification against keyed salted HMAC-SHA256 digest.
    Safely rejects unhashed or malformed database values.
    """
    if not stored_hash or not candidate_code:
        return False
    parts = stored_hash.split("$")
    if len(parts) != 3 or parts[0] != "hmac_sha256":
        return False
    _, salt, expected_digest = parts
    msg = f"{salt}:{candidate_code.strip()}".encode("utf-8")
    actual_digest = hmac.new(JWT_SECRET_KEY.encode("utf-8"), msg, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected_digest, actual_digest)


def create_access_token(data: Dict[str, Any], expires_delta: Optional[timedelta] = None) -> str:
    """
    Creates an RFC 7519 compliant JSON Web Token (JWT) signed with HMAC-SHA256.
    """
    to_encode = data.copy()
    now = datetime.now(timezone.utc)
    expire = now + (expires_delta if expires_delta else timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES))

    to_encode.update({
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
        "tv": int(to_encode.get("tv", 1) or 1),
        "jti": str(to_encode.get("jti") or secrets.token_hex(12)),
    })

    header = {"alg": ALGORITHM, "typ": "JWT"}
    header_json = json.dumps(header, separators=(",", ":")).encode("utf-8")
    payload_json = json.dumps(to_encode, separators=(",", ":")).encode("utf-8")

    header_b64 = _base64url_encode(header_json)
    payload_b64 = _base64url_encode(payload_json)

    signing_input = f"{header_b64}.{payload_b64}".encode("utf-8")
    signature = hmac.new(JWT_SECRET_KEY.encode("utf-8"), signing_input, hashlib.sha256).digest()
    sig_b64 = _base64url_encode(signature)

    return f"{header_b64}.{payload_b64}.{sig_b64}"


def decode_access_token(token: str) -> Dict[str, Any]:
    """
    Decodes and cryptographically verifies an RFC 7519 JWT.
    Validates header algorithm, HMAC-SHA256 signature, and expiration claims.
    """
    parts = token.strip().split(".")
    if len(parts) != 3:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Malformed token: expected 3-segment JWT.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    header_b64, payload_b64, sig_b64 = parts

    # Enforce strict algorithm check against 'alg: none' attacks
    try:
        header = json.loads(_base64url_decode(header_b64).decode("utf-8"))
        if header.get("alg") != ALGORITHM or header.get("typ") != "JWT":
            raise ValueError("Unsupported JWT algorithm or type")
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid JWT header.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    signing_input = f"{header_b64}.{payload_b64}".encode("utf-8")
    expected_sig = hmac.new(JWT_SECRET_KEY.encode("utf-8"), signing_input, hashlib.sha256).digest()

    try:
        actual_sig = _base64url_decode(sig_b64)
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid base64 encoding in token signature.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Constant-time comparison to prevent timing attacks
    if not hmac.compare_digest(expected_sig, actual_sig):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token signature.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        payload_bytes = _base64url_decode(payload_b64)
        payload = json.loads(payload_bytes.decode("utf-8"))
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token payload JSON.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Require and validate expiration claim strictly
    exp = payload.get("exp")
    if exp is None or not isinstance(exp, (int, float)):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token missing expiration claim.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    now_ts = int(datetime.now(timezone.utc).timestamp())
    if now_ts >= exp:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has expired. Please authenticate again.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return payload


def resolve_authenticated_user_from_token(
    db: Session,
    token: str,
) -> tuple[UserModel, Dict[str, Any]]:
    """
    Decode a Bearer JWT, validate subject/verification/active status, and enforce
    server-side `token_version` revocation so logged-out or suspended sessions cannot continue.
    """
    payload = decode_access_token(token)
    user_id = payload.get("sub")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token claims: missing subject identifier ('sub').",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = db.query(UserModel).filter(UserModel.id == str(user_id)).first()
    if not user or not user.is_verified:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account is missing or unverified.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not bool(getattr(user, "is_active", True)):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account has been suspended by an administrator.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    expected_tv = int(getattr(user, "token_version", 1) or 1)
    token_tv = payload.get("tv")
    try:
        parsed_tv = int(token_tv) if token_tv is not None else None
    except (TypeError, ValueError):
        parsed_tv = None
    if parsed_tv is None or parsed_tv != expected_tv:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session has been revoked. Please sign in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user, payload


def get_current_user(
    auth: Optional[HTTPAuthorizationCredentials] = Depends(security_bearer),
    db: Session = Depends(get_db),
) -> UserModel:
    """
    Reusable FastAPI dependency to enforce authentication on protected endpoints.
    Reads Authorization: Bearer <token>, verifies signature, expiry, and revocation version.
    """
    if not auth or not auth.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials were not provided. Expected Bearer token.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user, _ = resolve_authenticated_user_from_token(db, auth.credentials.strip())
    return user


def get_optional_current_user(
    auth: Optional[HTTPAuthorizationCredentials] = Depends(security_bearer),
    db: Session = Depends(get_db),
) -> Optional[UserModel]:
    """
    Returns authenticated user if a valid Bearer token is present, otherwise returns None.
    """
    if not auth or not auth.credentials:
        return None
    try:
        return get_current_user(auth, db)
    except HTTPException:
        return None


def get_current_admin(
    current_user: UserModel = Depends(get_current_user),
) -> UserModel:
    """
    Reusable FastAPI dependency to enforce Administrator role authorization.
    """
    if getattr(current_user, "role", "commuter") != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrative privileges required to access this resource.",
        )
    return current_user
