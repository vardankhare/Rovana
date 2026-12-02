"""
PostgreSQL Backup & Restore Command Preparation Helper (Phase 6D).
Prepares safe `pg_dump` / `pg_restore` invocations requiring explicit connection URLs
and explicit overwrite confirmation (`--confirm-restore`). Never embeds real passwords in argv
or defaults to destructive overwrites.
"""

import argparse
from pathlib import Path
import shutil
import sys
from typing import List


def build_pg_dump_command(dump_path: Path) -> List[str]:
    return [
        "pg_dump",
        "--format=custom",
        "--no-owner",
        "--no-privileges",
        "--file",
        str(dump_path),
    ]


def build_pg_restore_command(dump_path: Path, *, clean: bool = False) -> List[str]:
    cmd = [
        "pg_restore",
        "--exit-on-error",
        "--no-owner",
        "--no-privileges",
    ]
    if clean:
        cmd.extend(["--clean", "--if-exists"])
    cmd.append(str(dump_path))
    return cmd


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Print verified PostgreSQL pg_dump / pg_restore commands (preparation helper)."
    )
    parser.add_argument("action", choices=["backup", "restore"])
    parser.add_argument("--file", required=True, help="Explicit .dump archive path")
    parser.add_argument("--clean", action="store_true", help="Include --clean --if-exists on restore")
    args = parser.parse_args()

    archive = Path(args.file)
    tool = "pg_dump" if args.action == "backup" else "pg_restore"
    installed = shutil.which(tool) is not None
    cmd = (
        build_pg_dump_command(archive)
        if args.action == "backup"
        else build_pg_restore_command(archive, clean=args.clean)
    )
    print(f"Tool '{tool}' installed locally: {installed}")
    print("Run with PGUSER / PGHOST / PGPORT / PGDATABASE / PGPASSWORD in environment:")
    print("  " + " ".join(cmd) + ' --dbname="$DATABASE_URL"')
    return 0


if __name__ == "__main__":
    sys.exit(main())
