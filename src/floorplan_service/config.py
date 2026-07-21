"""Service configuration.

Stage 3 needs only the database URL. It is read from the environment so the same
code runs against a local Postgres, a CI service container, and (later) a deployed
database with no code change. Kept deliberately dependency-light: no web settings
framework yet, Stage 4 owns that.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

# psycopg3 driver. Override entirely via DATABASE_URL in CI / deployment.
DEFAULT_DATABASE_URL = "postgresql+psycopg://postgres:postgres@localhost:5432/floorplan"


@dataclass(frozen=True)
class Settings:
    database_url: str = DEFAULT_DATABASE_URL


def get_settings() -> Settings:
    return Settings(database_url=os.environ.get("DATABASE_URL", DEFAULT_DATABASE_URL))
