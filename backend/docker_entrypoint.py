"""
Container startup entrypoint for Rovana backend.
Runs idempotent Alembic migrations before exec'ing uvicorn so fresh production
databases (e.g. PostgreSQL or SQLite volume) initialize cleanly via Alembic without
ever calling Base.metadata.create_all() at application startup.
"""

import os
import subprocess
import sys


def main() -> None:
    if len(sys.argv) < 2:
        raise SystemExit("Usage: python /app/backend/docker_entrypoint.py <command> [args...]")

    cmd = sys.argv[1:]
    run_migrations = os.getenv("RUN_DB_MIGRATIONS_ON_STARTUP", "true").strip().lower() == "true"
    if cmd[0] == "uvicorn" and run_migrations:
        subprocess.run(
            ["alembic", "-c", "/app/backend/alembic.ini", "upgrade", "head"],
            check=True,
        )

    os.execvp(cmd[0], cmd)


if __name__ == "__main__":
    main()
