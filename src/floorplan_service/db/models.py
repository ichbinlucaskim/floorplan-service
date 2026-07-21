"""Relational model: a derived read-model of the pipeline's validated artifacts.

The validated JSON/IFC artifacts on disk remain the source of truth (aec-schema is
the contract). These tables are a queryable projection of them, populated only after
validation passes (see ``floorplan_service.ingest``). The hierarchical artifact ids
(``plan-008557-wall-000-panel-000-m001``) that encode parentage as soft strings are
turned into real foreign keys here.

Constraint and index names come from the naming convention on ``Base.metadata``
(see base.py). Single-column indexes and unique constraints are left unnamed so the
convention names them; CHECK constraints carry an explicit short ``name=`` (the ``ck``
template needs it); the two partial unique indexes and the one composite index carry
explicit names because they would otherwise collide with a same-leading-column index.

Relationships use ``lazy="raise_on_sql"`` so an accidental lazy load raises instead of
emitting implicit IO under asyncio, and cascade-delete collections use
``passive_deletes=True`` so a parent delete relies on the database ON DELETE CASCADE
rather than loading children (SQLAlchemy asyncio guidance,
https://docs.sqlalchemy.org/en/20/orm/extensions/asyncio.html).
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import Uuid

from . import enums
from .base import Base

# Reused relationship kwargs: never emit implicit lazy IO under asyncio.
_RAISE = {"lazy": "raise_on_sql"}
# Collections whose children are removed by the database ON DELETE CASCADE.
_CASCADE = {"lazy": "raise_on_sql", "cascade": "all, delete-orphan", "passive_deletes": True}


class Job(Base):
    __tablename__ = "jobs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    plan_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    status: Mapped[str] = mapped_column(
        enums.job_status, nullable=False, default="pending", index=True
    )
    input_kind: Mapped[str] = mapped_column(enums.input_kind, nullable=False)
    input_ref: Mapped[str | None] = mapped_column(String(256))
    config: Mapped[dict] = mapped_column(JSONB, nullable=False)
    schema_version: Mapped[str] = mapped_column(String(16), nullable=False)
    rooms_count: Mapped[int | None] = mapped_column(Integer)
    walls_count: Mapped[int | None] = mapped_column(Integer)
    panels_count: Mapped[int | None] = mapped_column(Integer)
    openings_count: Mapped[int | None] = mapped_column(Integer)
    framing_members_count: Mapped[int | None] = mapped_column(Integer)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), index=True
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    artifacts: Mapped[list[Artifact]] = relationship(back_populates="job", **_CASCADE)
    walls: Mapped[list[Wall]] = relationship(back_populates="job", **_CASCADE)
    panels: Mapped[list[Panel]] = relationship(back_populates="job", **_CASCADE)
    openings: Mapped[list[Opening]] = relationship(back_populates="job", **_CASCADE)
    sequences: Mapped[list[Sequence]] = relationship(back_populates="job", **_CASCADE)
    skips: Mapped[list[RunSkip]] = relationship(back_populates="job", **_CASCADE)
    validation_errors: Mapped[list[ValidationError]] = relationship(
        back_populates="job", **_CASCADE
    )

    __table_args__ = (
        CheckConstraint(
            "finished_at IS NULL OR finished_at >= created_at", name="finish_after_start"
        ),
    )


class Artifact(Base):
    """One file the run wrote. The bytes on disk are authoritative; this row is a
    reference plus a sha256 so drift between disk and DB is detectable."""

    __tablename__ = "artifacts"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    kind: Mapped[str] = mapped_column(enums.artifact_kind, nullable=False)
    path: Mapped[str] = mapped_column(Text, nullable=False)
    format: Mapped[str] = mapped_column(enums.artifact_format, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    byte_size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    item_count: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    job: Mapped[Job] = relationship(back_populates="artifacts", **_RAISE)

    __table_args__ = (
        CheckConstraint("byte_size >= 0", name="byte_size_nonneg"),
        UniqueConstraint("job_id", "kind"),
    )


class Wall(Base):
    __tablename__ = "walls"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    natural_id: Mapped[str] = mapped_column(String(128), nullable=False)
    start_x: Mapped[float] = mapped_column(Float, nullable=False)
    start_y: Mapped[float] = mapped_column(Float, nullable=False)
    end_x: Mapped[float] = mapped_column(Float, nullable=False)
    end_y: Mapped[float] = mapped_column(Float, nullable=False)
    thickness: Mapped[float] = mapped_column(Float, nullable=False)
    type: Mapped[str] = mapped_column(enums.wall_type, nullable=False)
    load_bearing: Mapped[bool] = mapped_column(Boolean, nullable=False)
    # Rooms are referenced by label but have no schema/identity in the contract set,
    # so they stay a text[]. hosted_openings is the reverse of openings.host_wall_id
    # and is queried, not stored.
    adjacent_rooms: Mapped[list[str] | None] = mapped_column(ARRAY(Text))
    schema_version: Mapped[str] = mapped_column(String(16), nullable=False)

    job: Mapped[Job] = relationship(back_populates="walls", **_RAISE)
    openings: Mapped[list[Opening]] = relationship(back_populates="host_wall", **_CASCADE)
    panels: Mapped[list[Panel]] = relationship(back_populates="parent_wall", **_CASCADE)

    __table_args__ = (
        CheckConstraint("thickness >= 1", name="thickness_min"),
        UniqueConstraint("job_id", "natural_id"),
    )


class Opening(Base):
    __tablename__ = "openings"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    natural_id: Mapped[str] = mapped_column(String(128), nullable=False)
    host_wall_id: Mapped[int] = mapped_column(
        ForeignKey("walls.id", ondelete="CASCADE"), nullable=False, index=True
    )
    type: Mapped[str] = mapped_column(enums.opening_type, nullable=False)
    position: Mapped[float] = mapped_column(Float, nullable=False)
    width: Mapped[float] = mapped_column(Float, nullable=False)
    height: Mapped[float] = mapped_column(Float, nullable=False)
    swing_direction: Mapped[str | None] = mapped_column(enums.swing_direction)
    schema_version: Mapped[str] = mapped_column(String(16), nullable=False)

    job: Mapped[Job] = relationship(back_populates="openings", **_RAISE)
    host_wall: Mapped[Wall] = relationship(back_populates="openings", **_RAISE)
    panels: Mapped[list[Panel]] = relationship(
        secondary="panel_openings", back_populates="openings", **_RAISE
    )

    __table_args__ = (
        CheckConstraint("position >= 0", name="position_nonneg"),
        CheckConstraint("width >= 1", name="width_min"),
        CheckConstraint("height >= 1", name="height_min"),
        UniqueConstraint("job_id", "natural_id"),
    )


class Panel(Base):
    __tablename__ = "panels"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    natural_id: Mapped[str] = mapped_column(String(128), nullable=False)
    parent_wall_id: Mapped[int] = mapped_column(
        ForeignKey("walls.id", ondelete="CASCADE"), nullable=False, index=True
    )
    start_x: Mapped[float] = mapped_column(Float, nullable=False)
    start_y: Mapped[float] = mapped_column(Float, nullable=False)
    end_x: Mapped[float] = mapped_column(Float, nullable=False)
    end_y: Mapped[float] = mapped_column(Float, nullable=False)
    length: Mapped[float] = mapped_column(Float, nullable=False)
    height: Mapped[float] = mapped_column(Float, nullable=False)
    panel_type: Mapped[str] = mapped_column(enums.panel_type, nullable=False)
    load_bearing: Mapped[bool] = mapped_column(Boolean, nullable=False)
    schema_version: Mapped[str] = mapped_column(String(16), nullable=False)

    job: Mapped[Job] = relationship(back_populates="panels", **_RAISE)
    parent_wall: Mapped[Wall] = relationship(back_populates="panels", **_RAISE)
    openings: Mapped[list[Opening]] = relationship(
        secondary="panel_openings", back_populates="panels", **_RAISE
    )
    framing: Mapped[Framing | None] = relationship(
        back_populates="panel", uselist=False, **_CASCADE
    )
    bom: Mapped[Bom | None] = relationship(back_populates="panel", uselist=False, **_CASCADE)

    __table_args__ = (
        # Mirrors panel.schema.json length max (transport limit ~3600mm / 12ft).
        CheckConstraint("length >= 1 AND length <= 3700", name="length_range"),
        CheckConstraint("height >= 1", name="height_min"),
        UniqueConstraint("job_id", "natural_id"),
    )


class PanelOpening(Base):
    """M2M: openings that fall within a panel's span (panel.openings[])."""

    __tablename__ = "panel_openings"

    panel_id: Mapped[int] = mapped_column(
        ForeignKey("panels.id", ondelete="CASCADE"), primary_key=True
    )
    opening_id: Mapped[int] = mapped_column(
        ForeignKey("openings.id", ondelete="CASCADE"), primary_key=True, index=True
    )


class Framing(Base):
    """1:1 with a panel; mirrors the Framing contract identity (panel_id + count)."""

    __tablename__ = "framings"

    panel_id: Mapped[int] = mapped_column(
        ForeignKey("panels.id", ondelete="CASCADE"), primary_key=True
    )
    member_count: Mapped[int] = mapped_column(Integer, nullable=False)
    schema_version: Mapped[str] = mapped_column(String(16), nullable=False)

    panel: Mapped[Panel] = relationship(back_populates="framing", **_RAISE)
    members: Mapped[list[Member]] = relationship(back_populates="framing", **_CASCADE)

    __table_args__ = (CheckConstraint("member_count >= 1", name="member_count_min"),)


class Member(Base):
    __tablename__ = "members"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    framing_panel_id: Mapped[int] = mapped_column(
        ForeignKey("framings.panel_id", ondelete="CASCADE"), nullable=False, index=True
    )
    natural_id: Mapped[str] = mapped_column(String(160), nullable=False)
    type: Mapped[str] = mapped_column(enums.member_type, nullable=False)
    role: Mapped[str] = mapped_column(enums.member_role, nullable=False)
    start_x: Mapped[float] = mapped_column(Float, nullable=False)
    start_y: Mapped[float] = mapped_column(Float, nullable=False)
    start_z: Mapped[float] = mapped_column(Float, nullable=False)
    end_x: Mapped[float] = mapped_column(Float, nullable=False)
    end_y: Mapped[float] = mapped_column(Float, nullable=False)
    end_z: Mapped[float] = mapped_column(Float, nullable=False)
    section: Mapped[str] = mapped_column(enums.member_section, nullable=False)
    length: Mapped[float] = mapped_column(Float, nullable=False)

    framing: Mapped[Framing] = relationship(back_populates="members", **_RAISE)

    __table_args__ = (
        CheckConstraint("length >= 1", name="length_min"),
        UniqueConstraint("framing_panel_id", "natural_id"),
    )


class Bom(Base):
    """1:1 with a panel. Derived from framing (recomputable), so it is a materialized
    convenience, not an independent source of truth."""

    __tablename__ = "boms"

    panel_id: Mapped[int] = mapped_column(
        ForeignKey("panels.id", ondelete="CASCADE"), primary_key=True
    )
    sheathing_area_m2: Mapped[float | None] = mapped_column(Float)
    schema_version: Mapped[str] = mapped_column(String(16), nullable=False)

    panel: Mapped[Panel] = relationship(back_populates="bom", **_RAISE)
    items: Mapped[list[BomItem]] = relationship(back_populates="bom", **_CASCADE)

    __table_args__ = (
        CheckConstraint("sheathing_area_m2 IS NULL OR sheathing_area_m2 >= 0", name="area_nonneg"),
    )


class BomItem(Base):
    __tablename__ = "bom_items"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    bom_panel_id: Mapped[int] = mapped_column(
        ForeignKey("boms.panel_id", ondelete="CASCADE"), nullable=False, index=True
    )
    section: Mapped[str] = mapped_column(enums.member_section, nullable=False)
    count: Mapped[int] = mapped_column(Integer, nullable=False)
    total_length_mm: Mapped[float] = mapped_column(Float, nullable=False)

    bom: Mapped[Bom] = relationship(back_populates="items", **_RAISE)

    __table_args__ = (
        CheckConstraint("count >= 1", name="count_min"),
        CheckConstraint("total_length_mm >= 1", name="total_length_min"),
    )


class Sequence(Base):
    """One panel-level sequence per job; one member-level sequence per panel."""

    __tablename__ = "sequences"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    level: Mapped[str] = mapped_column(enums.sequence_level, nullable=False)
    # Set for level='member', NULL for level='panel'.
    panel_id: Mapped[int | None] = mapped_column(
        ForeignKey("panels.id", ondelete="CASCADE"), index=True
    )
    schema_version: Mapped[str] = mapped_column(String(16), nullable=False)

    job: Mapped[Job] = relationship(back_populates="sequences", **_RAISE)
    panel: Mapped[Panel | None] = relationship(**_RAISE)
    steps: Mapped[list[SequenceStep]] = relationship(back_populates="sequence", **_CASCADE)

    __table_args__ = (
        CheckConstraint("(level = 'member') = (panel_id IS NOT NULL)", name="member_has_panel"),
        # Cardinality: exactly one panel sequence per job; one member sequence per panel.
        # Explicit names: partial unique indexes would otherwise collide with the
        # single-column indexes on the same leading column.
        Index(
            "uq_sequences_one_panel_per_job",
            "job_id",
            unique=True,
            postgresql_where=text("level = 'panel'"),
        ),
        Index(
            "uq_sequences_one_member_per_panel",
            "panel_id",
            unique=True,
            postgresql_where=text("level = 'member'"),
        ),
    )


class SequenceStep(Base):
    __tablename__ = "sequence_steps"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    sequence_id: Mapped[int] = mapped_column(
        ForeignKey("sequences.id", ondelete="CASCADE"), nullable=False, index=True
    )
    step_order: Mapped[int] = mapped_column(Integer, nullable=False)
    target_id: Mapped[str] = mapped_column(String(160), nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)

    sequence: Mapped[Sequence] = relationship(back_populates="steps", **_RAISE)

    __table_args__ = (
        CheckConstraint("step_order >= 0", name="step_order_nonneg"),
        UniqueConstraint("sequence_id", "step_order"),
    )


class SequenceStepDep(Base):
    """DAG edge: a step depends on a predecessor step (steps[].depends_on[]). Resolved
    to in-sequence step rows at ingest. Cycle-freedom is guaranteed upstream by
    aec-schema's validate_sequence DAG check."""

    __tablename__ = "sequence_step_deps"

    step_id: Mapped[int] = mapped_column(
        ForeignKey("sequence_steps.id", ondelete="CASCADE"), primary_key=True
    )
    predecessor_step_id: Mapped[int] = mapped_column(
        ForeignKey("sequence_steps.id", ondelete="CASCADE"), primary_key=True, index=True
    )

    __table_args__ = (
        CheckConstraint("step_id <> predecessor_step_id", name="no_self_dependency"),
    )


class RunSkip(Base):
    """The pipeline's {stage, id, reason} skip records (out-of-envelope panels /
    framing). Recoverable domain limits, distinct from validation failures."""

    __tablename__ = "run_skips"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    stage: Mapped[str] = mapped_column(String(32), nullable=False)
    element_id: Mapped[str] = mapped_column(String(160), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)

    job: Mapped[Job] = relationship(back_populates="skips", **_RAISE)


class ValidationError(Base):
    """Schema (aec-schema) and IFC (ifcopenshell, full EXPRESS profile) failures."""

    __tablename__ = "validation_errors"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source: Mapped[str] = mapped_column(enums.validation_source, nullable=False)
    stage: Mapped[str] = mapped_column(String(32), nullable=False)
    level: Mapped[str] = mapped_column(enums.validation_level, nullable=False)
    element_ref: Mapped[str | None] = mapped_column(String(200))
    message: Mapped[str] = mapped_column(Text, nullable=False)
    # For source='ifc': True when produced at express_rules=True (the strong profile).
    express_rules: Mapped[bool | None] = mapped_column(Boolean)
    raw: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    job: Mapped[Job] = relationship(back_populates="validation_errors", **_RAISE)

    __table_args__ = (
        # GET /jobs/{id}/validation-errors?level=error. Explicit name: this composite
        # shares its leading column with the single-column job_id index above.
        Index("ix_validation_errors_job_id_level", "job_id", "level"),
    )
