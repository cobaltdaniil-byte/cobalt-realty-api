from __future__ import annotations

import os
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker


def test_postgres_head_migrations_and_persistent_crud():
    """Run the full Alembic chain and real CRUD checks in a disposable schema.

    The test is opt-in outside CI. TEST_DATABASE_URL must point to a dedicated
    disposable PostgreSQL database; the test creates and drops only its own schema.
    """
    raw_url = os.getenv("TEST_DATABASE_URL")
    if not raw_url:
        pytest.skip("TEST_DATABASE_URL is not configured")

    base_url = make_url(raw_url)
    if base_url.get_backend_name() != "postgresql":
        pytest.fail("TEST_DATABASE_URL must use PostgreSQL")

    schema = f"cobalt_ci_{uuid4().hex}"
    admin_engine = create_engine(base_url, pool_pre_ping=True)
    test_engine = None
    schema_created = False

    try:
        with admin_engine.begin() as connection:
            connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        schema_created = True

        # Keep every migration and test table inside this run's disposable schema.
        scoped_url = base_url.update_query_dict(
            {"options": f"-csearch_path={schema},public"}
        )

        # Import every mapped table before Alembic builds its target metadata.
        from app import integration_models  # noqa: F401
        from app import models  # noqa: F401
        from alembic import command
        from alembic.config import Config

        config = Config("alembic.ini")
        config.set_main_option(
            "sqlalchemy.url",
            scoped_url.render_as_string(hide_password=False).replace("%", "%%"),
        )
        command.upgrade(config, "head")

        test_engine = create_engine(scoped_url, pool_pre_ping=True)
        session_factory = sessionmaker(
            bind=test_engine,
            autoflush=False,
            expire_on_commit=False,
        )

        with test_engine.connect() as connection:
            revision = connection.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar_one()
        assert revision == "20261221_0010"

        from app.smoke_test import run_database_persistence_smoke_test

        result = run_database_persistence_smoke_test(
            session_factory,
            expected_dialect="postgresql",
        )
        assert result["database_dialect"] == "postgresql"
        assert result["listing_create"] is True
        assert result["price_history_entries"] == 2
        assert result["session_reopen_persistence"] is True
        assert result["strict_owner_filter"] is True
        assert result["manual_review_persists"] is True
        assert result["temporary_records_cleaned"] is True
    finally:
        if test_engine is not None:
            test_engine.dispose()
        if schema_created:
            with admin_engine.begin() as connection:
                connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin_engine.dispose()
