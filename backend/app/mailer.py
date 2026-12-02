"""
Email Delivery and Verification Code Service for Rovana.
Supports real SMTP email delivery (e.g. Gmail / Outlook / Custom SMTP)
with graceful fallback receipts for demonstration testing.
"""

import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from pathlib import Path
import secrets
import re
import os
from datetime import datetime, timezone, timedelta
from typing import Dict, Any, List, Optional
from dotenv import load_dotenv

ROOT_ENV_PATH = Path(__file__).resolve().parent.parent.parent / ".env"
load_dotenv(dotenv_path=ROOT_ENV_PATH)
load_dotenv()


# Optional runtime SMTP override (permitted only in dev when ALLOW_RUNTIME_SMTP_CONFIG=true)
_RUNTIME_SMTP_OVERRIDE: Optional[Dict[str, Any]] = None

PLACEHOLDER_SMTP_HOSTS = {"smtp.example.com", "your-smtp-host", "changeme"}
PLACEHOLDER_SMTP_VALUES = {
    "your-email@gmail.com",
    "your-16-char-app-password",
    "your-smtp-username",
    "your-smtp-password",
    "noreply@your-domain.example",
    "change_me_smtp_user",
    "change_me_smtp_username",
    "change_me_smtp_app_password",
}


def _parse_optional_bool_env(name: str) -> Optional[bool]:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return None
    norm = raw.strip().lower()
    if norm in ("1", "true", "yes", "on"):
        return True
    if norm in ("0", "false", "no", "off"):
        return False
    return None


def is_dev_console_otp_enabled() -> bool:
    """Return True ONLY in non-production environments when ALLOW_DEV_CONSOLE_OTP=true is explicitly set."""
    is_prod = os.getenv("ENVIRONMENT", "development").strip().lower() == "production"
    if is_prod:
        return False
    return os.getenv("ALLOW_DEV_CONSOLE_OTP", "false").strip().lower() == "true"


def is_dev_browser_otp_enabled() -> bool:
    """
    Return True ONLY in non-production environments when ALLOW_DEV_BROWSER_OTP=true is set.
    Used strictly for local evaluation without external SMTP/SMS credentials; prohibited in production.
    """
    is_prod = os.getenv("ENVIRONMENT", "development").strip().lower() == "production"
    if is_prod:
        return False
    return os.getenv("ALLOW_DEV_BROWSER_OTP", "false").strip().lower() == "true"


def mask_email_address(email: str) -> str:
    """Mask the local part of an email address for safe UI/log display (e.g. `va***a@gmail.com`)."""
    clean = (email or "").strip().lower()
    if "@" not in clean:
        return clean
    local, domain = clean.split("@", 1)
    if len(local) <= 1:
        masked_local = "*"
    elif len(local) == 2:
        masked_local = f"{local[0]}*"
    else:
        masked_local = f"{local[:2]}***{local[-1]}"
    return f"{masked_local}@{domain}"


def get_smtp_transport_flags(smtp_port: int) -> tuple[bool, bool]:
    """
    Resolve `(use_tls, use_ssl)` from explicit `SMTP_SSL` / `SMTP_TLS` env vars
    or safe standard port defaults (465 -> SSL, non-25 non-SSL -> STARTTLS).
    """
    explicit_ssl = _parse_optional_bool_env("SMTP_SSL")
    use_ssl = explicit_ssl if explicit_ssl is not None else (int(smtp_port) == 465)

    explicit_tls = _parse_optional_bool_env("SMTP_TLS")
    if use_ssl:
        use_tls = False
    elif explicit_tls is not None:
        use_tls = explicit_tls
    else:
        use_tls = int(smtp_port) != 25
    return use_tls, use_ssl


def get_effective_smtp_config() -> tuple[str, int, str, str, str]:
    """
    Resolve current SMTP configuration dynamically from runtime override or environment.
    Supports both canonical (`SMTP_USERNAME`, `SMTP_FROM_EMAIL`) and legacy (`SMTP_USER`, `SMTP_FROM`) variables.
    """
    if _RUNTIME_SMTP_OVERRIDE is not None:
        host = str(_RUNTIME_SMTP_OVERRIDE.get("host", "") or "").strip()
        port = int(_RUNTIME_SMTP_OVERRIDE.get("port", 587) or 587)
        user = str(_RUNTIME_SMTP_OVERRIDE.get("user", "") or "").strip()
        password = str(_RUNTIME_SMTP_OVERRIDE.get("password", "") or "").strip()
        from_email = str(_RUNTIME_SMTP_OVERRIDE.get("from_email", "") or "").strip() or (
            user or "verification@rovana-mobility.com"
        )
        return host, port, user, password, from_email

    host = os.getenv("SMTP_HOST", "").strip()
    try:
        port = int(os.getenv("SMTP_PORT", "587").strip() or "587")
    except ValueError:
        port = 587
    user = (os.getenv("SMTP_USERNAME", "").strip() or os.getenv("SMTP_USER", "").strip())
    password = os.getenv("SMTP_PASSWORD", "").strip()
    if host.lower() == "smtp.gmail.com" and len(password.replace(" ", "")) == 16:
        password = password.replace(" ", "")
    from_email = (
        os.getenv("SMTP_FROM_EMAIL", "").strip()
        or os.getenv("SMTP_FROM", "").strip()
        or user
        or "verification@rovana-mobility.com"
    )
    return host, port, user, password, from_email


def _is_placeholder_smtp_value(val: str) -> bool:
    clean = (val or "").strip()
    if not clean:
        return True
    low = clean.lower()
    return (
        low.startswith("change_me")
        or low.startswith("replace-with")
        or low.startswith("your-")
        or low in PLACEHOLDER_SMTP_VALUES
        or low in PLACEHOLDER_SMTP_HOSTS
    )


def get_smtp_config_diagnostics() -> Dict[str, Any]:
    """
    Inspect SMTP configuration without exposing any secret values.
    Accurately lists missing or placeholder variable names.
    """
    host, port, user, password, from_email = get_effective_smtp_config()
    use_tls, use_ssl = get_smtp_transport_flags(port)
    missing: List[str] = []

    if _is_placeholder_smtp_value(host):
        missing.append("SMTP_HOST")
    if _is_placeholder_smtp_value(user):
        missing.append("SMTP_USERNAME")
    if _is_placeholder_smtp_value(password):
        missing.append("SMTP_PASSWORD")

    raw_from = (
        _RUNTIME_SMTP_OVERRIDE.get("from_email", "")
        if _RUNTIME_SMTP_OVERRIDE is not None
        else (os.getenv("SMTP_FROM_EMAIL", "").strip() or os.getenv("SMTP_FROM", "").strip() or user)
    )
    if _is_placeholder_smtp_value(str(raw_from or "")) or not is_valid_email(from_email):
        missing.append("SMTP_FROM_EMAIL")

    return {
        "configured": len(missing) == 0,
        "missing_fields": missing,
        "port": port,
        "use_tls": use_tls,
        "use_ssl": use_ssl,
    }


def is_valid_smtp_config() -> bool:
    """Return True iff non-empty, non-placeholder SMTP host, username, password, and valid sender are configured."""
    return bool(get_smtp_config_diagnostics()["configured"])


def set_smtp_config(host: str, port: int, user: str, password: str, from_email: Optional[str] = None):
    """Dynamically set SMTP configuration at runtime."""
    global _RUNTIME_SMTP_OVERRIDE
    clean_user = user.strip()
    _RUNTIME_SMTP_OVERRIDE = {
        "host": host.strip(),
        "port": int(port),
        "user": clean_user,
        "password": password.strip(),
        "from_email": from_email.strip() if from_email else (clean_user or "verification@rovana-mobility.com"),
    }


def get_smtp_status(include_details: bool = False) -> Dict[str, Any]:
    """
    Return whether SMTP is configured.
    Publicly exposes only configuration presence and delivery mode without revealing
    SMTP hostnames, usernames, ports, or sender accounts unless requested by an admin.
    """
    host, port, user, _password, from_email = get_effective_smtp_config()
    diag = get_smtp_config_diagnostics()
    is_configured = bool(diag["configured"])
    dev_console_active = is_dev_console_otp_enabled()
    dev_browser_active = is_dev_browser_otp_enabled()
    status_data: Dict[str, Any] = {
        "is_configured": is_configured,
        "delivery_mode": (
            "smtp"
            if is_configured
            else (
                "dev_browser"
                if dev_browser_active
                else ("console_dev" if dev_console_active else "unconfigured")
            )
        ),
        "missing_fields": diag["missing_fields"],
    }
    if include_details:
        masked_user = (
            (user[:2] + "***@" + user.split("@")[-1])
            if ("@" in user and len(user) > 4)
            else ("***" if user else "Not Configured")
        )
        status_data.update({
            "host": host or "None",
            "port": port,
            "user_masked": masked_user if is_configured else "None",
            "sender": from_email,
        })
    return status_data


def is_valid_email(email: str) -> bool:
    """Validate RFC 5322 compliant email format."""
    pattern = r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$"
    return bool(re.match(pattern, email.strip()))

def generate_verification_code() -> str:
    """Generate a cryptographically secure 6-digit verification PIN."""
    return f"{secrets.randbelow(900000) + 100000}"

def send_verification_email(to_email: str, code: str, verification_type: str = "signup") -> Dict[str, Any]:
    """
    Sends actual verification code via SMTP if configured,
    or prepares a guaranteed delivery receipt for demo prototype testing.
    """
    to_email = to_email.strip().lower()
    if not is_valid_email(to_email):
        raise ValueError(f"Invalid email address: '{to_email}'")

    action_label = "Account Registration" if verification_type == "signup" else "Platform Sign-In"

    # HTML Email Template
    subject = f"Your Rovana Verification Code: {code}"
    html_content = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="utf-8">
        <style>
            body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; background-color: #F4F7FB; margin: 0; padding: 20px; }}
            .container {{ max-width: 520px; margin: 0 auto; background: #ffffff; border-radius: 16px; border: 1px solid #E2E8F0; overflow: hidden; box-shadow: 0 4px 12px rgba(16, 24, 40, 0.05); }}
            .header {{ background: #101828; padding: 24px 30px; text-align: left; }}
            .logo {{ color: #ffffff; font-size: 20px; font-weight: bold; letter-spacing: -0.5px; }}
            .tagline {{ color: #5EDCF4; font-size: 11px; margin-top: 4px; }}
            .content {{ padding: 32px 30px; color: #1E293B; }}
            .title {{ font-size: 18px; font-weight: 700; margin-bottom: 12px; }}
            .code-box {{ background: #EFF6FF; border: 2px dashed #3563E9; border-radius: 12px; padding: 18px; text-align: center; margin: 24px 0; }}
            .code-text {{ font-size: 32px; font-weight: 800; letter-spacing: 6px; color: #1E40AF; font-family: monospace; }}
            .footer {{ background: #F8FAFC; padding: 20px 30px; font-size: 11px; color: #64748B; border-top: 1px solid #E2E8F0; }}
        </style>
    </head>
    <body>
        <div class="container">
            <div class="header">
                <div class="logo">Rovana</div>
                <div class="tagline">Same Direction. Smarter Journeys. · Converge Mobility</div>
            </div>
            <div class="content">
                <div class="title">{action_label}</div>
                <p style="font-size: 13px; line-height: 1.5; color: #475569;">
                    Hello,<br>
                    Use the 6-digit verification code below to complete your {action_label.lower()} for Rovana Shared Cab Pooling.
                </p>
                <div class="code-box">
                    <div class="code-text">{code}</div>
                    <div style="font-size: 11px; color: #3B82F6; margin-top: 6px;">Valid for 10 minutes</div>
                </div>
                <p style="font-size: 12px; color: #64748B;">
                    If you did not request this verification code, you can safely ignore this email.
                </p>
            </div>
            <div class="footer">
                Rovana Shared Cab Pooling · Verification codes expire automatically in 10 minutes.
            </div>
        </div>
    </body>
    </html>
    """

    smtp_host, smtp_port, smtp_user, smtp_password, smtp_from = get_effective_smtp_config()
    smtp_configured = is_valid_smtp_config()
    is_prod = os.getenv("ENVIRONMENT", "development").strip().lower() == "production"
    dev_console_opt_in = is_dev_console_otp_enabled()
    use_tls, use_ssl = get_smtp_transport_flags(smtp_port)

    smtp_sent = False
    error_msg = None

    # Deliver via real SMTP whenever configured
    if smtp_configured:
        server = None
        try:
            msg = MIMEMultipart("alternative")
            msg["Subject"] = subject
            msg["From"] = f"Rovana Mobility <{smtp_from}>"
            msg["To"] = to_email
            msg.attach(MIMEText(f"Your Rovana verification code is: {code} (Valid for 10 minutes)", "plain"))
            msg.attach(MIMEText(html_content, "html"))

            if use_ssl:
                server = smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=10)
                server.ehlo()
            else:
                server = smtplib.SMTP(smtp_host, smtp_port, timeout=10)
                server.ehlo()
                if use_tls:
                    server.starttls()
                    server.ehlo()

            server.login(smtp_user, smtp_password)
            server.sendmail(smtp_from, [to_email], msg.as_string())
            smtp_sent = True
            print(f"[ROVANA SMTP] Real email dispatched to {mask_email_address(to_email)}")
        except Exception as e:
            error_msg = type(e).__name__
            print(f"[ROVANA SMTP] Error: SMTP delivery failed ({type(e).__name__})")
        finally:
            if server is not None:
                try:
                    server.quit()
                except Exception:
                    pass

    # Never expose plaintext OTP codes in production, or when SMTP is unconfigured without explicit local opt-in.
    allow_dev_otp_log = (
        dev_console_opt_in
        and not smtp_sent
        and not smtp_configured
    )
    if allow_dev_otp_log:
        print(f"[ROVANA AUTH DEV OPT-IN] Verification Code for {mask_email_address(to_email)}: {code} (Valid 10m)")
    else:
        channel = (
            "SMTP"
            if smtp_sent
            else ("FAILED" if smtp_configured else "UNCONFIGURED")
        )
        print(
            f"[ROVANA AUTH] Verification attempt for {mask_email_address(to_email)} "
            f"(channel={channel}, code=[REDACTED])"
        )

    delivery_mode = (
        "smtp"
        if smtp_sent
        else ("console_dev" if allow_dev_otp_log else "unconfigured")
    )
    delivered_or_dev_opt_in = smtp_sent or allow_dev_otp_log
    return {
        "success": delivered_or_dev_opt_in,
        "smtp_attempted": smtp_configured,
        "is_smtp_sent": smtp_sent,
        "delivery_mode": delivery_mode,
        "smtp_error": error_msg,
        "message": (
            f"Verification code dispatched to {mask_email_address(to_email)} via SMTP."
            if smtp_sent
            else (
                "Email delivery failed on the server."
                if smtp_configured
                else (
                    "Verification code generated in local dev console opt-in mode."
                    if allow_dev_otp_log
                    else "Email delivery is not configured on the server."
                )
            )
        ),
        "timestamp": datetime.now(timezone.utc).isoformat()
    }
