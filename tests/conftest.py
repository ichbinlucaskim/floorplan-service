"""Shared test fixtures (async).

The database tests require a real Postgres, reached via DATABASE_URL. When it is
unset the db fixtures skip, so the smoke tests still run. CI sets DATABASE_URL to
its Postgres service container.

The schema is created by running the Alembic migrations (not metadata.create_all),
so the tests exercise the same migration path a deployment uses. Migrations run in a
sync fixture via Alembic's command API (which drives the async env internally); the
session fixtures are async (SQLAlchemy 2.0 asyncio), one AsyncSession per test.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
import pytest_asyncio
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from alembic import command

SERVICE_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="session")
def database_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        pytest.skip("DATABASE_URL not set; skipping Postgres-backed tests")
    # Schema from migrations: reset to base, then upgrade to head. command.* is sync
    # and drives the async env.py internally, so this stays a plain sync fixture.
    cfg = Config(str(SERVICE_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(SERVICE_ROOT / "alembic"))
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    return url


@pytest_asyncio.fixture
async def engine(database_url):
    eng = create_async_engine(database_url)
    yield eng
    await eng.dispose()


@pytest_asyncio.fixture
async def session(engine) -> AsyncSession:
    """One AsyncSession per test (never shared across concurrent tasks), with all
    tables truncated afterwards for isolation."""
    factory = async_sessionmaker(engine, expire_on_commit=False)
    db = factory()
    try:
        yield db
    finally:
        await db.rollback()
        await db.close()
        # Everything cascades from jobs, so one TRUNCATE clears the projection.
        async with engine.begin() as conn:
            await conn.execute(text("TRUNCATE jobs RESTART IDENTITY CASCADE"))


def _find_input_rooms() -> Path | None:
    """Locate floorplan-pipeline's committed synthetic input in the sibling layout
    (local aec-project/ and the CI sibling checkout both put it here)."""
    candidate = SERVICE_ROOT.parent / "floorplan-pipeline" / "examples" / "input_rooms.json"
    return candidate if candidate.exists() else None


@pytest.fixture(scope="module")
def pristine_run(tmp_path_factory):
    """Run the real pipeline once for the committed synthetic plan (pipeline-000) and
    return (out_dir, summary). The pipeline is synchronous, so this stays a sync
    fixture. Skips if the sibling input is unavailable."""
    from floorplan_pipeline import PipelineConfig, run_pipeline

    rooms_path = _find_input_rooms()
    if rooms_path is None:
        pytest.skip("floorplan-pipeline/examples/input_rooms.json not found (sibling layout)")
    rooms = json.loads(rooms_path.read_text())["rooms"]
    out_dir = tmp_path_factory.mktemp("run") / "pipeline-000"
    summary = run_pipeline(rooms, PipelineConfig(out_dir=str(out_dir)), plan_id="pipeline-000")
    return out_dir, summary
