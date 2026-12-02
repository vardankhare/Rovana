"""
Safe SQLite Restore & Verification Utility for Rovana Mobility (Phase 6D).
Safeguards:
- Requires explicit --backup and --target paths (no implicit live DB target).
- Validates backup integrity, FK consistency, and Alembic metadata before any action.
- Defaults to read-only verification (--verify-only) unless --execute is passed.
- Refuses to overwrite an existing --target unless BOTH --execute and --confirm-overwrite are supplied,
  and automatically creates a timestamped pre-restore safety snapshot first.
"""

import argparse
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import sys

try:
    from scripts.db.backup_sqlite import backup_sqlite_database
except ImportError:
    from backup_sqlite import backup_sqlite_database


def verify_sqlite_backup(backup_path: Path) -> dict:
    bak = backup_path.resolve()
    if not bak.exists() or not bak.is_file():
        raise FileNotFoundError(f"Backup file not found: {bak}")

    conn = sqlite3.connect(f"file:{bak.as_posix()}?mode=ro", uri=True)
    try:
        integrity = conn.execute("PRAGMA integrity_check").fetchall()
        fk_violations = conn.execute("PRAGMA foreign_key_check").fetchall()
        has_alembic = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='alembic_version'"
        ).fetchone()
        alembic_rows = (
            conn.execute("SELECT version_num FROM alembic_version").fetchall()
            if has_alembic
            else []
        )
    finally:
        conn.close()

    if integrity != [("ok",)]:
        raise RuntimeError(f"Backup integrity check failed: {integrity}")
    if fk_violations:
        raise RuntimeError(f"Backup foreign_key_check failed: {fk_violations}")

    return {
        "backup": str(bak),
        "size_bytes": bak.stat().st_size,
        "integrity_check": integrity,
        "foreign_key_check": fk_violations,
        "alembic_version": alembic_rows,
    }


def restore_sqlite_database(
    backup_path: Path,
    target_path: Path,
    *,
    execute: bool = False,
    confirm_overwrite: bool = False,
) -> dict:
    bak = backup_path.resolve()
    tgt = target_path.resolve()

    if bak == tgt:
        raise ValueError("Refusing restore: backup and target paths are identical.")

    verification = verify_sqlite_backup(bak)

    if not execute:
        return {
            "mode": "verify_only",
            "restored": False,
            "target": str(tgt),
            **verification,
        }

    safety_snapshot = None
    if tgt.exists():
        if not confirm_overwrite:
            raise FileExistsError(
                f"Target database exists ({tgt}). Pass --confirm-overwrite explicitly to proceed."
            )
        ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        safety_path = tgt.with_name(f"{tgt.stem}_pre_restore_{ts}{tgt.suffix}")
        safety_snapshot = backup_sqlite_database(tgt, safety_path)

    # Remove stale target WAL/SHM sidecars strictly at explicit non-default --target before restore
    for suffix in ("-wal", "-shm"):
        sidecar = Path(f"{tgt}{suffix}")
        if sidecar.exists():
            sidecar.unlink()

    result = backup_sqlite_database(bak, tgt, force=True)
    return {
        "mode": "restored",
        "restored": True,
        "safety_snapshot": safety_snapshot["destination"] if safety_snapshot else None,
        **result,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Verify and safely restore a SQLite backup with explicit overwrite protection."
    )
    parser.add_argument("--backup", required=True, help="Path to verified backup .db file")
    parser.add_argument("--target", required=True, help="Explicit target SQLite .db path")
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Perform actual restore (default is read-only verification only)",
    )
    parser.add_argument(
        "--confirm-overwrite",
        action="store_true",
        help="Required if --target already exists (also writes a pre-restore safety snapshot)",
    )
    args = parser.parse_args()

    res = restore_sqlite_database(
        Path(args.backup),
        Path(args.target),
        execute=args.execute,
        confirm_overwrite=args.confirm_overwrite,
    )
    if not res["restored"]:
        print(f"[DRY-RUN VERIFIED] Backup {res['backup']} passed integrity checks. Target untouched: {res['target']}")
    else:
        print(f"[OK] Restored {res['destination']} safely. Pre-restore snapshot={res['safety_snapshot']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
