"""
Genuine SMS OTP Delivery and International Phone Validation Service for Rovana.

Supports production HTTPS SMS gateway APIs without console simulation or fake fallbacks:
- Twilio Programmable Messaging REST API (global + India E.164 support)
- MSG91 Flow / OTP API v5 (India DLT & international support)
"""

from datetime import datetime, timezone
import os
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Tuple

import httpx
from dotenv import load_dotenv

ROOT_ENV_PATH = Path(__file__).resolve().parent.parent.parent / ".env"
load_dotenv(dotenv_path=ROOT_ENV_PATH)
load_dotenv()

SUPPORTED_SMS_PROVIDERS = ("twilio", "msg91")

PLACEHOLDER_SMS_VALUES = {
    "change_me",
    "change_me_twilio_account_sid",
    "change_me_twilio_auth_token",
    "change_me_twilio_from_number",
    "change_me_msg91_auth_key",
    "change_me_msg91_template_id",
    "change_me_msg91_sender_id",
    "acxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx",
    "your-twilio-sid",
    "your-twilio-token",
    "your-msg91-auth-key",
    "your-msg91-template-id",
    "your-msg91-sender-id",
    "+15550000000",
}

# (dial_code, min_national_digits, max_national_digits, optional_first_digit_regex)
COUNTRY_DIAL_RULES: Dict[str, Tuple[int, int, Optional[str]]] = {
    "+91": (10, 10, r"^[6-9]\d{9}$"),   # India mobile
    "+1": (10, 10, r"^[2-9]\d{9}$"),    # US / Canada
    "+44": (9, 10, r"^[1-9]\d{8,9}$"),  # United Kingdom
    "+971": (9, 9, r"^5\d{8}$"),        # UAE mobile
    "+65": (8, 8, r"^[89]\d{7}$"),      # Singapore mobile
    "+61": (9, 9, r"^4\d{8}$"),         # Australia mobile
    "+49": (10, 11, r"^1\d{9,10}$"),    # Germany mobile
    "+81": (9, 10, r"^[789]0\d{7,8}$"), # Japan mobile
    "+966": (9, 9, r"^5\d{8}$"),        # Saudi Arabia mobile
}


def _is_placeholder(val: str) -> bool:
    clean = (val or "").strip()
    if not clean:
        return True
    low = clean.lower()
    return (
        low.startswith("change_me")
        or low.startswith("replace-with")
        or low.startswith("your-")
        or low in PLACEHOLDER_SMS_VALUES
    )


def normalize_country_code(country_code: Optional[str]) -> Optional[str]:
    """Normalize country dial prefix to `+<digits>` (1-3 digits, non-zero start)."""
    if not country_code:
        return None
    digits = re.sub(r"\D", "", str(country_code))
    if not digits or digits.startswith("0") or len(digits) > 3:
        return None
    return f"+{digits}"


def normalize_and_validate_phone(
    phone_number: str,
    country_code: Optional[str] = None,
) -> Tuple[bool, Optional[str], Optional[str]]:
    """
    Validate and normalize a mobile phone number to canonical ITU-T E.164 format (`+...`).
    Handles separate `country_code` + national digits or full E.164 input.
    """
    raw = (phone_number or "").strip()
    if not raw:
        return False, None, "Mobile phone number is required."

    # Reject letters or unexpected control characters early
    if re.search(r"[a-zA-Z]", raw):
        return False, None, "Phone number must contain digits only."

    clean_cc = normalize_country_code(country_code) if country_code else None
    if country_code and not clean_cc:
        return False, None, "Invalid country dialing code."

    digits_only = re.sub(r"\D", "", raw)
    if not digits_only:
        return False, None, "Please enter a valid mobile phone number."

    e164: Optional[str] = None
    matched_cc: Optional[str] = None
    national: Optional[str] = None

    if raw.startswith("+"):
        if digits_only.startswith("0") or not (8 <= len(digits_only) <= 15):
            return False, None, "Enter a valid international phone number in E.164 format."
        e164 = f"+{digits_only}"
        # Match longest known country code prefix if applicable
        for cc in sorted(COUNTRY_DIAL_RULES.keys(), key=len, reverse=True):
            if e164.startswith(cc):
                matched_cc = cc
                national = e164[len(cc):]
                break
        if clean_cc and matched_cc and clean_cc != matched_cc:
            return False, None, "Phone number country prefix does not match selected country code."
    else:
        if not clean_cc:
            return False, None, "Country code is required (e.g. +91) or include '+' prefix."
        cc_digits = clean_cc[1:]
        # Handle if caller included country code digits in raw input (except unambiguous local trunk 0)
        if raw.startswith("0"):
            national_digits = digits_only.lstrip("0")
        elif len(digits_only) > 10 and digits_only.startswith(cc_digits):
            national_digits = digits_only[len(cc_digits):]
        else:
            national_digits = digits_only
        matched_cc = clean_cc
        national = national_digits
        e164 = f"{clean_cc}{national_digits}"

    assert e164 is not None
    total_digits = len(e164) - 1
    if not (8 <= total_digits <= 15) or e164[1] == "0":
        return False, None, "Phone number must contain between 8 and 15 E.164 digits."

    # Prevent trivially fake repeated sequences like +919999999999? Wait — only check length/prefix cleanly
    if matched_cc and matched_cc in COUNTRY_DIAL_RULES and national is not None:
        min_len, max_len, pattern = COUNTRY_DIAL_RULES[matched_cc]
        if not (min_len <= len(national) <= max_len):
            return (
                False,
                None,
                f"Enter a valid {min_len}-digit mobile number for {matched_cc}."
                if min_len == max_len
                else f"Enter a valid {min_len}-{max_len} digit mobile number for {matched_cc}.",
            )
        if pattern and not re.match(pattern, national):
            return False, None, f"Please enter a valid mobile number for {matched_cc}."
    elif national is not None and not (6 <= len(national) <= 13):
        return False, None, "Please enter a valid national mobile number."

    return True, e164, None


def mask_phone_number(phone_e164: Optional[str]) -> str:
    """Mask an E.164 phone number safely for UI and audit logs (e.g. `+91 ******3210`)."""
    clean = (phone_e164 or "").strip()
    if not clean:
        return "***"
    if len(clean) <= 6:
        return "*" * len(clean)
    prefix = clean[:3] if clean.startswith("+") else clean[:2]
    suffix = clean[-4:]
    stars = "*" * max(3, len(clean) - len(prefix) - len(suffix))
    return f"{prefix} {stars}{suffix}"


def is_sms_enabled() -> bool:
    """Return True unless SMS delivery is explicitly disabled via SMS_ENABLED=false."""
    raw = os.getenv("SMS_ENABLED", "true").strip().lower()
    return raw not in ("0", "false", "no", "off")


def is_dev_browser_sms_otp_enabled() -> bool:
    """Return True ONLY in non-production environments when ALLOW_DEV_BROWSER_OTP=true."""
    is_prod = os.getenv("ENVIRONMENT", "development").strip().lower() == "production"
    if is_prod:
        return False
    return os.getenv("ALLOW_DEV_BROWSER_OTP", "false").strip().lower() == "true"


def get_sms_provider() -> str:
    """Return active SMS gateway provider ('msg91' primary for India/global, or 'twilio')."""
    raw = os.getenv("SMS_PROVIDER", "msg91").strip().lower()
    return raw if raw in SUPPORTED_SMS_PROVIDERS else "msg91"


def get_effective_sms_config() -> Dict[str, Any]:
    """Read SMS provider credentials dynamically from environment variables."""
    provider = get_sms_provider()
    timeout_raw = os.getenv("SMS_HTTP_TIMEOUT_SECONDS", "10").strip() or "10"
    try:
        timeout_sec = max(3.0, min(30.0, float(timeout_raw)))
    except ValueError:
        timeout_sec = 10.0

    return {
        "enabled": is_sms_enabled(),
        "provider": provider,
        "timeout_seconds": timeout_sec,
        # MSG91 (primary for India + international)
        "msg91_auth_key": os.getenv("MSG91_AUTH_KEY", "").strip(),
        "msg91_template_id": os.getenv("MSG91_TEMPLATE_ID", "").strip(),
        "msg91_sender_id": os.getenv("MSG91_SENDER_ID", "").strip(),
        # Twilio (preserved secondary international provider)
        "twilio_account_sid": os.getenv("TWILIO_ACCOUNT_SID", "").strip(),
        "twilio_auth_token": os.getenv("TWILIO_AUTH_TOKEN", "").strip(),
        "twilio_from_number": os.getenv("TWILIO_FROM_NUMBER", "").strip(),
        "twilio_messaging_service_sid": os.getenv("TWILIO_MESSAGING_SERVICE_SID", "").strip(),
    }


def get_sms_config_diagnostics() -> Dict[str, Any]:
    """
    Inspect SMS provider configuration safely without revealing any secrets.
    Distinguishes disabled state from missing/placeholder credentials.
    """
    cfg = get_effective_sms_config()
    enabled = bool(cfg["enabled"])
    provider = str(cfg["provider"])
    missing: List[str] = []

    if provider == "msg91":
        if _is_placeholder(cfg["msg91_auth_key"]) or len(cfg["msg91_auth_key"]) < 12:
            missing.append("MSG91_AUTH_KEY")
        if _is_placeholder(cfg["msg91_template_id"]) or len(cfg["msg91_template_id"]) < 4:
            missing.append("MSG91_TEMPLATE_ID")
        if _is_placeholder(cfg["msg91_sender_id"]) or not (3 <= len(cfg["msg91_sender_id"]) <= 11):
            missing.append("MSG91_SENDER_ID")
    elif provider == "twilio":
        sid = cfg["twilio_account_sid"]
        token = cfg["twilio_auth_token"]
        from_num = cfg["twilio_from_number"]
        msg_svc = cfg["twilio_messaging_service_sid"]
        if _is_placeholder(sid) or not re.match(r"^AC[a-zA-Z0-9]{32}$", sid):
            missing.append("TWILIO_ACCOUNT_SID")
        if _is_placeholder(token):
            missing.append("TWILIO_AUTH_TOKEN")
        has_from = not _is_placeholder(from_num) and bool(re.match(r"^\+[1-9]\d{7,14}$", from_num))
        has_svc = not _is_placeholder(msg_svc) and bool(re.match(r"^MG[a-zA-Z0-9]{32}$", msg_svc))
        if not (has_from or has_svc):
            missing.append("TWILIO_FROM_NUMBER (or TWILIO_MESSAGING_SERVICE_SID)")

    configured = enabled and len(missing) == 0
    return {
        "enabled": enabled,
        "provider": provider,
        "configured": configured,
        "missing_fields": missing,
    }


def is_valid_sms_config() -> bool:
    """Return True iff SMS is enabled and genuine non-placeholder SMS credentials are configured."""
    return bool(get_sms_config_diagnostics()["configured"])


def get_sms_status() -> Dict[str, Any]:
    """Return public-safe SMS gateway readiness without exposing any credentials or identifiers."""
    diag = get_sms_config_diagnostics()
    dev_browser = is_dev_browser_sms_otp_enabled()
    delivery_mode = (
        "sms"
        if diag["configured"]
        else (
            "disabled"
            if not diag["enabled"]
            else ("dev_browser" if dev_browser else "unconfigured")
        )
    )
    return {
        "is_configured": diag["configured"],
        "enabled": diag["enabled"],
        "provider": diag["provider"],
        "delivery_mode": delivery_mode,
        "missing_fields": diag["missing_fields"],
    }


def send_verification_sms(
    to_phone_e164: str,
    code: str,
    verification_type: str = "signup",
) -> Dict[str, Any]:
    """
    Send a 6-digit OTP SMS through the configured real SMS provider API.
    Fails closed when credentials are missing or the provider HTTP API rejects/fails.
    Never logs plaintext OTPs and never simulates SMS delivery in logs/console.
    """
    cfg = get_effective_sms_config()
    diag = get_sms_config_diagnostics()
    provider = cfg["provider"]
    masked_phone = mask_phone_number(to_phone_e164)

    if not diag["enabled"]:
        print(f"[ROVANA SMS] Delivery blocked for {masked_phone}: SMS_ENABLED=false.")
        return {
            "success": False,
            "is_sms_sent": False,
            "sms_attempted": False,
            "provider": provider,
            "delivery_mode": "disabled",
            "provider_message_id": None,
            "error": "SMS OTP delivery is disabled (SMS_ENABLED=false).",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    if not diag["configured"]:
        missing_str = ", ".join(diag["missing_fields"])
        print(
            f"[ROVANA SMS] Delivery blocked for {masked_phone}: provider={provider} missing [{missing_str}]."
        )
        return {
            "success": False,
            "is_sms_sent": False,
            "sms_attempted": False,
            "provider": provider,
            "delivery_mode": "unconfigured",
            "provider_message_id": None,
            "error": f"SMS gateway credentials are not configured (missing: {missing_str}).",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    purpose = "signup" if verification_type == "signup" else "sign-in"
    sms_text = (
        f"Your Rovana {purpose} verification code is {code}. "
        f"Valid for 10 minutes. Do not share this code with anyone."
    )

    try:
        with httpx.Client(timeout=cfg["timeout_seconds"]) as client:
            if provider == "twilio":
                url = (
                    f"https://api.twilio.com/2010-04-01/Accounts/"
                    f"{cfg['twilio_account_sid']}/Messages.json"
                )
                form_data: Dict[str, str] = {
                    "To": to_phone_e164,
                    "Body": sms_text,
                }
                if cfg["twilio_messaging_service_sid"] and not _is_placeholder(
                    cfg["twilio_messaging_service_sid"]
                ):
                    form_data["MessagingServiceSid"] = cfg["twilio_messaging_service_sid"]
                else:
                    form_data["From"] = cfg["twilio_from_number"]

                resp = client.post(
                    url,
                    data=form_data,
                    auth=(cfg["twilio_account_sid"], cfg["twilio_auth_token"]),
                )
                if not (200 <= resp.status_code < 300):
                    err_kind = f"HTTP_{resp.status_code}"
                    print(
                        f"[ROVANA SMS] Twilio rejected SMS for {masked_phone} ({err_kind})"
                    )
                    return {
                        "success": False,
                        "is_sms_sent": False,
                        "sms_attempted": True,
                        "provider": provider,
                        "delivery_mode": "failed",
                        "provider_message_id": None,
                        "error": f"Twilio gateway rejected SMS request (HTTP {resp.status_code}).",
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                    }
                payload = resp.json() if resp.content else {}
                msg_sid = str(payload.get("sid") or "") or None
                print(
                    f"[ROVANA SMS] Verification SMS dispatched via Twilio to {masked_phone}"
                )
                return {
                    "success": True,
                    "is_sms_sent": True,
                    "sms_attempted": True,
                    "provider": provider,
                    "delivery_mode": "sms",
                    "provider_message_id": msg_sid,
                    "error": None,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                }

            # MSG91 Flow API v5 (India DLT & international)
            url = "https://control.msg91.com/api/v5/flow/"
            headers = {
                "authkey": cfg["msg91_auth_key"],
                "Content-Type": "application/json",
                "Accept": "application/json",
            }
            body = {
                "template_id": cfg["msg91_template_id"],
                "sender": cfg["msg91_sender_id"],
                "short_url": "0",
                "recipients": [
                    {
                        "mobiles": to_phone_e164.lstrip("+"),
                        "var1": code,
                        "otp": code,
                        "OTP": code,
                    }
                ],
            }
            resp = client.post(url, json=body, headers=headers)
            payload = {}
            try:
                payload = resp.json() if resp.content else {}
            except ValueError:
                payload = {}

            is_msg91_err = (
                not (200 <= resp.status_code < 300)
                or str(payload.get("type", "")).lower() == "error"
            )
            if is_msg91_err:
                print(
                    f"[ROVANA SMS] MSG91 rejected SMS for {masked_phone} (HTTP_{resp.status_code})"
                )
                return {
                    "success": False,
                    "is_sms_sent": False,
                    "sms_attempted": True,
                    "provider": provider,
                    "delivery_mode": "failed",
                    "provider_message_id": None,
                    "error": f"MSG91 gateway rejected SMS request (HTTP {resp.status_code}).",
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                }
            req_id = str(payload.get("message") or payload.get("request_id") or "") or None
            print(
                f"[ROVANA SMS] Verification SMS dispatched via MSG91 to {masked_phone}"
            )
            return {
                "success": True,
                "is_sms_sent": True,
                "sms_attempted": True,
                "provider": provider,
                "delivery_mode": "sms",
                "provider_message_id": req_id,
                "error": None,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }

    except Exception as exc:
        print(
            f"[ROVANA SMS] Transport error for {masked_phone} ({provider}: {type(exc).__name__})"
        )
        return {
            "success": False,
            "is_sms_sent": False,
            "sms_attempted": True,
            "provider": provider,
            "delivery_mode": "failed",
            "provider_message_id": None,
            "error": f"SMS gateway transport failure ({type(exc).__name__}).",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
