"""Database configuration shared by local, Render and self-hosted deployments."""
from __future__ import annotations

import os
from pathlib import Path
from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


def _database_url() -> str:
    value = os.getenv("DATABASE_URL", "sqlite:///./cobalt-realty-test.db")
    # Render and some hosting providers expose PostgreSQL URLs without a driver.
    if value.startswith("postgres://"):
        value = value.replace("postgres://", "postgresql+psycopg://", 1)
    elif value.startswith("postgresql://"):
        value = value.replace("postgresql://", "postgresql+psycopg://", 1)
    return value


DATABASE_URL = _database_url()
_engine_options: dict[str, object] = {"pool_pre_ping": True}
if DATABASE_URL.startswith("sqlite"):
    _engine_options["connect_args"] = {"check_same_thread": False}

engine = create_engine(DATABASE_URL, **_engine_options)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db() -> Generator[Session, None, None]:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def init_db() -> None:
    """Apply versioned schema migrations before the application starts serving."""
    from alembic import command
    from alembic.config import Config

    # Prefer the repository root used by Render and normal self-hosted deployments.
    config_path = Path.cwd() / "alembic.ini"
    if not config_path.is_file():
        config_path = Path(__file__).resolve().parent.parent / "alembic.ini"
    if not config_path.is_file():
        raise RuntimeError(f"Alembic configuration not found: {config_path}")

    config = Config(str(config_path))
    # ConfigParser treats percent signs as interpolation markers; escape URL credentials.
    config.set_main_option("sqlalchemy.url", DATABASE_URL.replace("%", "%%"))
    command.upgrade(config, "head")
