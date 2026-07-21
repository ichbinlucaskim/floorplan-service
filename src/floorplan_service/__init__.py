"""
floorplan-service — persistence and REST service layer over the AEC pipeline.

The eighth repo in the AEC portfolio. It wraps ``floorplan-pipeline`` (which
orchestrates the six upstream packages over ``aec-schema`` contracts) and turns
it into an operable service: it runs the pipeline as jobs, persists the results
to PostgreSQL as a queryable read-model, and serves them over a REST API.

This module is intentionally an empty scaffold at this stage. Persistence
(SQLAlchemy models, Alembic migrations) and the FastAPI application are added in
later stages. What exists today installs, imports, lints, and tests -- the frame
the rest is built into.
"""
from __future__ import annotations

__all__: list[str] = []
__version__ = "0.1.0"
