"""
Isolated E2E Browser Test Backend Runner (Phase 7A).
Launches a temporary, disposable SQLite FastAPI/Uvicorn server on 127.0.0.1:8101
so Playwright tests NEVER touch live backend/app/rovana.db or production configs.
"""

import os
from pathlib import Path
import shutil
import sys
import tempfile

# Resolve repository root cleanly regardless of cwd
REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _ensure_safe_e2e_env() -> Path:
    run_dir = Path(
        os.environ.get(
            "ROVANA_E2E_RUNTIME_DIR",
            str(Path(tempfile.gettempdir()) / "rovana_e2e_browser_runtime"),
        )
    ).resolve()

    tmp_root = Path(tempfile.gettempdir()).resolve()
    if tmp_root not in run_dir.parents and run_dir != tmp_root:
        raise RuntimeError(f"Unsafe E2E runtime directory outside temp root: {run_dir}")

    if run_dir.exists():
        shutil.rmtree(run_dir, ignore_errors=True)
    run_dir.mkdir(parents=True, exist_ok=True)

    db_file = run_dir / "rovana_e2e.db"
    if "rovana.db" in str(db_file) and db_file.parent.name != run_dir.name:
        raise RuntimeError("Refusing to target non-isolated database file.")

    # Force isolated SQLite and safe development test config before importing backend
    os.environ["DATABASE_URL"] = f"sqlite:///{db_file.as_posix()}"
    os.environ["ENV"] = "development"
    os.environ["CORS_ORIGINS"] = "http://127.0.0.1:3101,http://localhost:3101"
    os.environ["ADMIN_EMAILS"] = "e2e_admin@example.test"
    os.environ["JWT_SECRET_KEY"] = "e2e-isolated-test-signing-key-not-for-prod-123456"
    os.environ["ALLOW_DEV_CONSOLE_OTP"] = "false"
    return db_file


def main() -> None:
    db_file = _ensure_safe_e2e_env()

    from backend.app.database import Base, engine
    from backend.app.main import app, seed_initial_demo_data
    from backend.app.services.location_service import ensure_canonical_locations
    import uvicorn

    Base.metadata.create_all(bind=engine)
    seed_initial_demo_data()
    from backend.app.database import SessionLocal

    db = SessionLocal()
    try:
        ensure_canonical_locations(db)
    finally:
        db.close()

    print(f"[E2E BACKEND] Isolated SQLite DB initialized at: {db_file}")
    uvicorn.run(app, host="127.0.0.1", port=8101, workers=1, log_level="warning")


if __name__ == "__main__":
    main()
