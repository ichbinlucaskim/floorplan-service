"""Shared test fixtures.

The database tests require a real Postgres, reached via DATABASE_URL. When it is
unset (e.g. a bare `pytest` with no database), the db fixtures skip, so the smoke
tests still run. CI sets DATABASE_URL to its Postgres service container.

The schema is created by running the Alembic migrations (not metadata.create_all),
so the tests exercise the same migration path a deployment uses.
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from alembic import command

SERVICE_ROOT = Path(__file__).resolve().parent.parent


def _database_url() -> str | None:
    return os.environ.get("DATABASE_URL")


@pytest.fixture(scope="session")
def migrated_engine():
    url = _database_url()
    if not url:
        pytest.skip("DATABASE_URL not set; skipping Postgres-backed tests")
    engine = create_engine(url, future=True)

    # Schema from migrations: reset to base, then upgrade to head.
    cfg = Config(str(SERVICE_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(SERVICE_ROOT / "alembic"))
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")

    yield engine
    engine.dispose()


@pytest.fixture
def session(migrated_engine) -> Session:
    """A session per test, with all tables truncated afterwards for isolation."""
    factory = sessionmaker(bind=migrated_engine, expire_on_commit=False, future=True)
    db = factory()
    try:
        yield db
    finally:
        db.rollback()
        db.close()
        # Everything cascades from jobs, so one TRUNCATE clears the projection.
        with migrated_engine.begin() as conn:
            conn.execute(text("TRUNCATE jobs RESTART IDENTITY CASCADE"))


def _find_input_rooms() -> Path | None:
    """Locate floorplan-pipeline's committed synthetic input in the sibling layout
    (local aec-project/ and the CI sibling checkout both put it here)."""
    candidate = SERVICE_ROOT.parent / "floorplan-pipeline" / "examples" / "input_rooms.json"
    return candidate if candidate.exists() else None


@pytest.fixture(scope="module")
def pristine_run(tmp_path_factory):
    """Run the real pipeline once for the committed synthetic plan (pipeline-000) and
    return (out_dir, summary). Skips if the sibling input is unavailable."""
    import json

    from floorplan_pipeline import PipelineConfig, run_pipeline

    rooms_path = _find_input_rooms()
    if rooms_path is None:
        pytest.skip("floorplan-pipeline/examples/input_rooms.json not found (sibling layout)")
    rooms = json.loads(rooms_path.read_text())["rooms"]
    out_dir = tmp_path_factory.mktemp("run") / "pipeline-000"
    summary = run_pipeline(rooms, PipelineConfig(out_dir=str(out_dir)), plan_id="pipeline-000")
    return out_dir, summary
