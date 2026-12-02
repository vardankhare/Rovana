"""
Isolated Test-Only Fixture Helper for Playwright Browser Tests (Phase 7A).
Operates strictly on the disposable temp SQLite DB created by start_isolated_backend.py.
Never accesses production data or live backend/app/rovana.db.
"""

from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sys
import tempfile
import uuid

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _resolve_isolated_db_path() -> Path:
    run_dir = Path(
        os.environ.get(
            "ROVANA_E2E_RUNTIME_DIR",
            str(Path(tempfile.gettempdir()) / "rovana_e2e_browser_runtime"),
        )
    ).resolve()
    tmp_root = Path(tempfile.gettempdir()).resolve()
    if tmp_root not in run_dir.parents and run_dir != tmp_root:
        raise RuntimeError(f"Refusing non-temp E2E dir: {run_dir}")
    db_file = run_dir / "rovana_e2e.db"
    os.environ["DATABASE_URL"] = f"sqlite:///{db_file.as_posix()}"
    os.environ["JWT_SECRET_KEY"] = "e2e-isolated-test-signing-key-not-for-prod-123456"
    os.environ["ADMIN_EMAILS"] = "e2e_admin@example.test"
    return db_file


def main() -> None:
    if len(sys.argv) < 2:
        raise SystemExit("Usage: e2e_db_helper.py <command> [args...]")

    db_file = _resolve_isolated_db_path()
    cmd = sys.argv[1]

    from backend.app.auth_jwt import create_access_token, hash_otp_code
    from backend.app.database import SessionLocal
    from backend.app.models import (
        EmailVerificationModel,
        NotificationModel,
        TripTrackingSessionModel,
        UserModel,
    )

    db = SessionLocal()
    try:
        if cmd == "set-otp":
            email = sys.argv[2].strip().lower()
            code = sys.argv[3].strip()
            rec = (
                db.query(EmailVerificationModel)
                .filter(
                    EmailVerificationModel.email == email,
                    EmailVerificationModel.is_used == False,
                )
                .order_by(EmailVerificationModel.created_at.desc())
                .first()
            )
            if rec is None:
                raise RuntimeError(f"No pending EmailVerificationModel row for {email} in {db_file}")
            rec.code = hash_otp_code(code)
            rec.attempts = 0
            rec.expires_at = datetime.now(timezone.utc) + timedelta(minutes=10)
            db.commit()
            print(json.dumps({"ok": True, "email": email}))

        elif cmd == "create-user-token":
            email = sys.argv[2].strip().lower()
            full_name = sys.argv[3].strip()
            role = sys.argv[4].strip() if len(sys.argv) > 4 else "commuter"
            user = db.query(UserModel).filter(UserModel.email == email).first()
            if user is None:
                uid = f"usr_{uuid.uuid4().hex[:10]}"
                user = UserModel(
                    id=uid,
                    email=email,
                    full_name=full_name,
                    phone="+919820011111",
                    role=role,
                    is_verified=True,
                    is_active=True,
                    created_at=datetime.now(timezone.utc),
                )
                db.add(user)
            else:
                user.role = role
                user.is_verified = True
                user.is_active = True
            db.commit()
            db.refresh(user)
            token = create_access_token(
                {
                    "sub": user.id,
                    "email": user.email,
                    "role": user.role,
                    "name": user.full_name,
                }
            )
            print(
                json.dumps(
                    {
                        "token": token,
                        "user": {
                            "id": user.id,
                            "email": user.email,
                            "full_name": user.full_name,
                            "role": user.role,
                            "is_verified": bool(user.is_verified),
                            "is_active": bool(user.is_active),
                        },
                    }
                )
            )

        elif cmd == "clear-rate-limit":
            trip_id = sys.argv[2].strip()
            sess = (
                db.query(TripTrackingSessionModel)
                .filter(TripTrackingSessionModel.trip_id == trip_id)
                .first()
            )
            if sess is not None:
                sess.last_received_at = datetime.now(timezone.utc) - timedelta(seconds=10)
                db.commit()
            print(json.dumps({"ok": True}))

        elif cmd == "age-signal":
            trip_id = sys.argv[2].strip()
            seconds = int(sys.argv[3])
            sess = (
                db.query(TripTrackingSessionModel)
                .filter(TripTrackingSessionModel.trip_id == trip_id)
                .first()
            )
            if sess is not None:
                sess.last_recorded_at = datetime.now(timezone.utc) - timedelta(seconds=seconds)
                db.commit()
            print(json.dumps({"ok": True}))

        elif cmd == "count-notifications":
            email = sys.argv[2].strip().lower()
            event_key = sys.argv[3].strip()
            user = db.query(UserModel).filter(UserModel.email == email).first()
            cnt = 0
            if user is not None:
                cnt = (
                    db.query(NotificationModel)
                    .filter(
                        NotificationModel.user_id == user.id,
                        NotificationModel.event_key == event_key,
                    )
                    .count()
                )
            print(json.dumps({"count": cnt}))

        else:
            raise SystemExit(f"Unknown helper command: {cmd}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
