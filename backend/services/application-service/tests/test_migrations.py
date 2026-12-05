"""The Alembic history on an empty database: upgrade, downgrade and the named
constraints and indexes the design relies on."""

import os

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from tests.conftest import alembic, requires_db

pytestmark = [pytest.mark.integration, requires_db]

CONSTRAINTS = {
    "uq_application_candidate_job",
    "ck_application_status",
    "ck_application_placement_status",
    "ck_application_timeline_entry_from_status",
    "ck_application_timeline_entry_to_status",
    "ck_application_timeline_entry_actor_kind",
    "uq_referral_request_candidate_job",
    "ck_referral_request_status",
    "ck_referral_request_history_from_status",
    "ck_referral_request_history_to_status",
    "ck_referral_request_history_actor_kind",
}
INDEXES = {
    "ix_application_candidate_changed",
    "ix_application_changed",
    "ix_application_job_submitted",
    "ix_application_submitted_due",
    "ix_application_placement_pending",
    "ix_application_timeline_entry_application",
    "ix_email_delivery_idempotency_key",
    "ix_referral_request_candidate_changed",
    "ix_referral_request_admin_changed",
    "ix_referral_request_referrer_forwarded",
    "ix_referral_request_admin_filters",
    "ix_referral_request_history_request",
}
APPLICATION_TABLES = {"application", "application_timeline_entry", "email_delivery"}
REFERRAL_TABLES = {"referral_request", "referral_request_history"}
TABLES = APPLICATION_TABLES | REFERRAL_TABLES


async def _names(sql: str) -> set[str]:
    engine = create_async_engine(os.environ["DATABASE_URL"])
    try:
        async with engine.connect() as connection:
            return {row[0] for row in await connection.execute(text(sql))}
    finally:
        await engine.dispose()


async def _tables() -> set[str]:
    return await _names("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")


async def test_upgrade_downgrade_upgrade() -> None:
    assert alembic("upgrade", "head").returncode == 0
    version = await _names("SELECT version_num FROM alembic_version")
    assert version == {"0003_referral_requests"}
    assert await _tables() >= TABLES

    # The referral revision downgrades on its own, leaving the applications schema.
    down = alembic("downgrade", "0002_applications")
    assert down.returncode == 0, down.stderr
    tables = await _tables()
    assert not (tables & REFERRAL_TABLES)
    assert tables >= APPLICATION_TABLES

    down = alembic("downgrade", "0001_foundation")
    assert down.returncode == 0, down.stderr
    assert not (await _tables() & TABLES)
    assert not await _names("SELECT typname FROM pg_type WHERE typname = 'email_delivery_status'")

    up = alembic("upgrade", "head")
    assert up.returncode == 0, up.stderr
    assert await _tables() >= TABLES


async def test_constraint_and_index_names() -> None:
    assert alembic("upgrade", "head").returncode == 0
    assert await _names("SELECT conname FROM pg_constraint") >= CONSTRAINTS
    indexes = await _names("SELECT indexname FROM pg_indexes WHERE schemaname = 'public'")
    assert indexes >= INDEXES


async def test_referral_unique_pair_and_partial_index() -> None:
    assert alembic("upgrade", "head").returncode == 0
    unique = await _names(
        "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
        "WHERE conname = 'uq_referral_request_candidate_job'"
    )
    assert unique == {"UNIQUE (candidate_account_id, job_id)"}
    partial = await _names(
        "SELECT indexdef FROM pg_indexes WHERE indexname = 'ix_referral_request_referrer_forwarded'"
    )
    (definition,) = partial
    assert "WHERE (owning_referrer_account_id IS NOT NULL)" in definition
    fk = await _names(
        "SELECT confrelid::regclass::text FROM pg_constraint "
        "WHERE conrelid = 'referral_request_history'::regclass AND contype = 'f'"
    )
    assert fk == {"referral_request"}


async def test_models_match_the_migration() -> None:
    assert alembic("upgrade", "head").returncode == 0
    check = alembic("check")
    assert check.returncode == 0, check.stdout + check.stderr
