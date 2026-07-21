"""Native Postgres enum types for the schema.

Two provenances, kept separate on purpose:

* **Domain enums** (wall type, opening type, panel type, member type/role/section,
  sequence level, swing direction) are DERIVED at import time from the aec-schema
  JSON Schema contract files. The database never re-defines these value sets; if a
  contract enum changes, the model changes with it and Alembic autogenerate sees the
  drift. This is what keeps aec-schema the single source of truth for domain shapes.

* **Operational enums** (job status, input kind, artifact kind/format, validation
  source/level) are service concepts with no contract equivalent, so they are defined
  here.
"""
from __future__ import annotations

import json
from importlib.resources import files

from sqlalchemy import Enum

# --------------------------------------------------------------------------- #
# Domain value sets, derived from the aec-schema contracts (not re-invented).
# --------------------------------------------------------------------------- #
_SCHEMAS = files("aec_schema").joinpath("schemas")


def _load(name: str) -> dict:
    return json.loads(_SCHEMAS.joinpath(f"{name}.schema.json").read_text())


def _enum(schema: dict, *path: str) -> list[str]:
    """Pull a JSON Schema ``enum`` array from a dotted property path."""
    node = schema
    for key in path:
        node = node[key]
    values = node["enum"]
    if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
        raise TypeError(f"expected a list-of-str enum at {'.'.join(path)}, got {values!r}")
    return values


_wall = _load("wall")
_opening = _load("opening")
_panel = _load("panel")
_framing = _load("framing")
_sequence = _load("sequence")

WALL_TYPES = _enum(_wall, "properties", "type")
OPENING_TYPES = _enum(_opening, "properties", "type")
SWING_DIRECTIONS = _enum(_opening, "properties", "swing_direction")
PANEL_TYPES = _enum(_panel, "properties", "panel_type")
MEMBER_TYPES = _enum(_framing, "$defs", "member", "properties", "type")
MEMBER_ROLES = _enum(_framing, "$defs", "member", "properties", "role")
MEMBER_SECTIONS = _enum(_framing, "$defs", "member", "properties", "section")
SEQUENCE_LEVELS = _enum(_sequence, "properties", "level")

# --------------------------------------------------------------------------- #
# Operational value sets, defined by the service (no contract equivalent).
# --------------------------------------------------------------------------- #
JOB_STATUSES = ["pending", "running", "succeeded", "partial", "failed"]
INPUT_KINDS = ["resplan_id", "inline_rooms"]
ARTIFACT_KINDS = [
    "walls",
    "openings",
    "panels",
    "framing",
    "bom",
    "panel_sequence",
    "member_sequences",
    "ifc",
    "summary",
]
ARTIFACT_FORMATS = ["json", "ifc"]
VALIDATION_SOURCES = ["schema", "ifc"]
VALIDATION_LEVELS = ["error", "warning"]


def _pg_enum(values: list[str], name: str) -> Enum:
    """A native Postgres ENUM type. create_type is left to Alembic migrations."""
    return Enum(*values, name=name, native_enum=True, validate_strings=True)


# Domain enum types (derived value sets).
wall_type = _pg_enum(WALL_TYPES, "wall_type")
opening_type = _pg_enum(OPENING_TYPES, "opening_type")
swing_direction = _pg_enum(SWING_DIRECTIONS, "swing_direction")
panel_type = _pg_enum(PANEL_TYPES, "panel_type")
member_type = _pg_enum(MEMBER_TYPES, "member_type")
member_role = _pg_enum(MEMBER_ROLES, "member_role")
member_section = _pg_enum(MEMBER_SECTIONS, "member_section")
sequence_level = _pg_enum(SEQUENCE_LEVELS, "sequence_level")

# Operational enum types.
job_status = _pg_enum(JOB_STATUSES, "job_status")
input_kind = _pg_enum(INPUT_KINDS, "input_kind")
artifact_kind = _pg_enum(ARTIFACT_KINDS, "artifact_kind")
artifact_format = _pg_enum(ARTIFACT_FORMATS, "artifact_format")
validation_source = _pg_enum(VALIDATION_SOURCES, "validation_source")
validation_level = _pg_enum(VALIDATION_LEVELS, "validation_level")
