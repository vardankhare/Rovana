"""
Alembic Migration Environment for Rovana Mobility.
Dynamically resolves database URL via app.database / DATABASE_URL environment configuration
without hardcoding secrets or filesystem paths in alembic.ini.
"""

import os
import sys
from pathlib import Path
from logging.config import fileConfig

from sqlalchemy import create_engine, pool  # noqa: E402
from alembic import context  # noqa: E402

# Ensure backend/ root is on sys.path whether invoked from project root or backend/
BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database import SQLALCHEMY_DATABASE_URL, Base  # noqa: E402
from app import models  # noqa: F401, E402  -- ensure all ORM models register on Base.metadata

config = context.config

# Interpret the config file for Python logging.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Escape '%' characters for configparser interpolation
config.set_main_option("sqlalchemy.url", SQLALCHEMY_DATABASE_URL.replace("%", "%%"))

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode."""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        render_as_batch=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode using the configured application engine."""
    from app.database import engine

    with engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            render_as_batch=True,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
