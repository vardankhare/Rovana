"""
WAL-Safe Online SQLite Backup Utility for Rovana Mobility (Phase 6D).
Never modifies the source database, requires explicit --source and --dest paths,
refuses to overwrite existing backup files without --force, and verifies PRAGMA integrity.
"""

import argparse
from pathlib import Path
import sqlite3
import sys


def backup_sqlite_database(
    source_path: Path,
    dest_path: Path,
    *,
    force: bool = False,
) -> dict:
    src = source_path.resolve()
    dst = dest_path.resolve()

    if not src.exists() or not src.is_file():
        raise FileNotFoundError(f"Source SQLite file not found: {src}")
    if src == dst:
        raise ValueError("Refusing backup: source and destination paths are identical.")
    if dst.exists() and not force:
        raise FileExistsError(
            f"Destination backup already exists: {dst} (pass --force to overwrite)."
        )

    dst.parent.mkdir(parents=True, exist_ok=True)

    # Open source in read-only URI mode and use sqlite3 online backup API (WAL-safe)
    src_uri = f"file:{src.as_posix()}?mode=ro"
    src_conn = sqlite3.connect(src_uri, uri=True, timeout=15.0)
    dst_conn = sqlite3.connect(str(dst), timeout=15.0)
    try:
        src_conn.backup(dst_conn)
        dst_conn.commit()
    finally:
        dst_conn.close()
        src_conn.close()

    # Verify backup file independently in read-only mode
    verify_conn = sqlite3.connect(f"file:{dst.as_posix()}?mode=ro", uri=True)
    try:
        integrity = verify_conn.execute("PRAGMA integrity_check").fetchall()
        fk_violations = verify_conn.execute("PRAGMA foreign_key_check").fetchall()
        alembic_rows = []
        has_alembic = verify_conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='alembic_version'"
        ).fetchone()
        if has_alembic:
            alembic_rows = verify_conn.execute(
                "SELECT version_num FROM alembic_version"
            ).fetchall()
    finally:
        verify_conn.close()

    if integrity != [("ok",)]:
        raise RuntimeError(f"Backup integrity check failed: {integrity}")
    if fk_violations:
        raise RuntimeError(f"Backup foreign key check failed: {fk_violations}")

    return {
        "source": str(src),
        "destination": str(dst),
        "size_bytes": dst.stat().st_size,
        "integrity_check": integrity,
        "foreign_key_check": fk_violations,
        "alembic_version": alembic_rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Create a verified WAL-safe online SQLite backup for Rovana."
    )
    parser.add_argument("--source", required=True, help="Path to source SQLite .db file")
    parser.add_argument("--dest", required=True, help="Explicit output backup .db file path")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Allow overwriting an existing backup file at --dest",
    )
    args = parser.parse_args()

    result = backup_sqlite_database(
        Path(args.source), Path(args.dest), force=args.force
    )
    print(f"[OK] Verified SQLite backup written to {result['destination']} ({result['size_bytes']} bytes)")
    print(f"     integrity={result['integrity_check']} fk={result['foreign_key_check']} alembic={result['alembic_version']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
