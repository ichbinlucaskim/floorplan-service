"""Ingest a completed pipeline run into the relational read-model.

The one rule that matters here: the projection is populated ONLY after every
artifact passes aec-schema validation. That gate is enforced in ``project_run``,
which calls ``validate_artifacts`` (raising on the first failure) BEFORE it
constructs a single ORM row. If validation raises, no projection row is created;
the whole thing runs in the caller's transaction, so a failure rolls back cleanly.

Validation uses aec-schema's ``validate_*`` functions directly -- the same contract
the pipeline enforces at each seam. There is no second definition of any domain
shape here: this module reads the validated artifacts and maps them to rows.

The validated artifacts on disk remain the source of truth. The ``artifacts`` rows
store a path plus a sha256 of the bytes, so drift between disk and DB is detectable.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from aec_schema import (
    validate_bom,
    validate_framing,
    validate_opening,
    validate_panel,
    validate_sequence,
    validate_wall,
)
from sqlalchemy.ext.asyncio import AsyncSession

from .db import models

# Artifact file name -> (artifact_kind, format). model.ifc and summary.json handled
# separately because they are not part of the validated JSON projection.
_JSON_ARTIFACTS = {
    "walls.json": ("walls", "json"),
    "openings.json": ("openings", "json"),
    "panels.json": ("panels", "json"),
    "framing.json": ("framing", "json"),
    "bom.json": ("bom", "json"),
    "panel_sequence.json": ("panel_sequence", "json"),
    "member_sequences.json": ("member_sequences", "json"),
}


@dataclass
class RunArtifacts:
    """The in-memory artifacts of a run, read back from its output directory."""

    walls: list[dict]
    openings: dict[str, dict]  # keyed by opening id
    panels: list[dict]
    framings: list[dict]  # framing.json is a list
    boms: list[dict]
    member_sequences: dict[str, dict]  # keyed by panel id
    panel_sequence: dict | None


def _load(path: Path):
    return json.loads(path.read_text()) if path.exists() else None


def read_artifacts(out_dir: Path) -> RunArtifacts:
    """Read a run's artifact JSON files. Missing optional artifacts become empty."""
    return RunArtifacts(
        walls=_load(out_dir / "walls.json") or [],
        openings=_load(out_dir / "openings.json") or {},
        panels=_load(out_dir / "panels.json") or [],
        framings=_load(out_dir / "framing.json") or [],
        boms=_load(out_dir / "bom.json") or [],
        member_sequences=_load(out_dir / "member_sequences.json") or {},
        panel_sequence=_load(out_dir / "panel_sequence.json"),
    )


def validate_artifacts(a: RunArtifacts) -> None:
    """The gate. Validate every artifact via aec-schema; raise on the first failure.

    Raising here is what prevents an invalid run from reaching the projection tables:
    ``project_run`` calls this before building any row.
    """
    for wall in a.walls:
        validate_wall(wall)
    for opening in a.openings.values():
        validate_opening(opening)
    for panel in a.panels:
        validate_panel(panel)
    for framing in a.framings:
        validate_framing(framing)
    for bom in a.boms:
        validate_bom(bom)
    for seq in a.member_sequences.values():
        validate_sequence(seq)
    if a.panel_sequence is not None:
        validate_sequence(a.panel_sequence)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _project_artifacts_table(session: AsyncSession, job: models.Job, out_dir: Path) -> None:
    """One ``artifacts`` row per file written (bytes authoritative on disk)."""
    for fname, (kind, fmt) in _JSON_ARTIFACTS.items():
        path = out_dir / fname
        if not path.exists():
            continue
        data = json.loads(path.read_text())
        item_count = len(data) if isinstance(data, (list, dict)) else None
        if fname == "panel_sequence.json" and isinstance(data, dict):
            item_count = len(data.get("steps", []))
        session.add(
            models.Artifact(
                job=job, kind=kind, path=str(path), format=fmt,
                sha256=_sha256(path), byte_size=path.stat().st_size, item_count=item_count,
            )
        )
    for fname, kind, fmt in [("model.ifc", "ifc", "ifc"), ("summary.json", "summary", "json")]:
        path = out_dir / fname
        if path.exists():
            session.add(
                models.Artifact(
                    job=job, kind=kind, path=str(path), format=fmt,
                    sha256=_sha256(path), byte_size=path.stat().st_size, item_count=None,
                )
            )


async def project_run(session: AsyncSession, job: models.Job, out_dir: Path, summary: dict) -> None:
    """Validate a run's artifacts, then project them into the read-model.

    THE GATE: ``validate_artifacts`` runs first and raises on any contract failure,
    so nothing below executes and no projection row is created for an invalid run.
    Everything runs in ``session``'s transaction; the caller commits on success or
    rolls back on failure.
    """
    artifacts = read_artifacts(out_dir)
    validate_artifacts(artifacts)  # <-- enforcement point. Unreachable code below if invalid.

    session.add(job)

    # Walls, keyed by natural id so children can attach via relationships (real FKs).
    walls_by_id: dict[str, models.Wall] = {}
    for w in artifacts.walls:
        wall = models.Wall(
            job=job, natural_id=w["id"],
            start_x=w["start"]["x"], start_y=w["start"]["y"],
            end_x=w["end"]["x"], end_y=w["end"]["y"],
            thickness=w["thickness"], type=w["type"], load_bearing=w["load_bearing"],
            adjacent_rooms=w.get("adjacent_rooms"), schema_version=w["schema_version"],
        )
        walls_by_id[w["id"]] = wall
        session.add(wall)

    # Openings -> host wall (FK opening.host_wall).
    openings_by_id: dict[str, models.Opening] = {}
    for o in artifacts.openings.values():
        opening = models.Opening(
            job=job, natural_id=o["id"], host_wall=walls_by_id[o["host_wall"]],
            type=o["type"], position=o["position"], width=o["width"], height=o["height"],
            swing_direction=o.get("swing_direction"), schema_version=o["schema_version"],
        )
        openings_by_id[o["id"]] = opening
        session.add(opening)

    # Panels -> parent wall; panel.openings[] -> M2M.
    panels_by_id: dict[str, models.Panel] = {}
    for p in artifacts.panels:
        panel = models.Panel(
            job=job, natural_id=p["id"], parent_wall=walls_by_id[p["parent_wall"]],
            start_x=p["start"]["x"], start_y=p["start"]["y"],
            end_x=p["end"]["x"], end_y=p["end"]["y"],
            length=p["length"], height=p["height"], panel_type=p["panel_type"],
            load_bearing=p["load_bearing"], schema_version=p["schema_version"],
        )
        for opening_id in p.get("openings", []):
            if opening_id in openings_by_id:
                panel.openings.append(openings_by_id[opening_id])
        panels_by_id[p["id"]] = panel
        session.add(panel)

    # Framing (1:1 panel) + members.
    for f in artifacts.framings:
        framing = models.Framing(
            panel=panels_by_id[f["panel_id"]], member_count=f["member_count"],
            schema_version=f["schema_version"],
        )
        session.add(framing)
        for m in f["members"]:
            session.add(
                models.Member(
                    framing=framing, natural_id=m["id"], type=m["type"], role=m["role"],
                    start_x=m["start"]["x"], start_y=m["start"]["y"], start_z=m["start"]["z"],
                    end_x=m["end"]["x"], end_y=m["end"]["y"], end_z=m["end"]["z"],
                    section=m["section"], length=m["length"],
                )
            )

    # BOM (1:1 panel) + items.
    for b in artifacts.boms:
        bom = models.Bom(
            panel=panels_by_id[b["panel_id"]], sheathing_area_m2=b.get("sheathing_area_m2"),
            schema_version=b["schema_version"],
        )
        session.add(bom)
        for item in b["items"]:
            session.add(
                models.BomItem(
                    bom=bom, section=item["section"], count=item["count"],
                    total_length_mm=item["total_length_mm"],
                )
            )

    # Sequences: one panel-level per job, one member-level per panel.
    if artifacts.panel_sequence is not None:
        await _project_sequence(session, job, artifacts.panel_sequence, panel=None)
    for pid, seq in artifacts.member_sequences.items():
        await _project_sequence(session, job, seq, panel=panels_by_id.get(pid))

    # Skip records + artifact file references.
    for skip in summary.get("skips", []):
        session.add(
            models.RunSkip(
                job=job, stage=skip["stage"], element_id=skip["id"], reason=skip["reason"]
            )
        )
    _project_artifacts_table(session, job, out_dir)

    # Denormalized counts for the job list endpoint.
    job.rooms_count = summary.get("rooms")
    job.walls_count = summary.get("walls")
    job.panels_count = summary.get("panels")
    job.openings_count = summary.get("openings")
    job.framing_members_count = summary.get("framing_members")


async def _project_sequence(
    session: AsyncSession, job: models.Job, seq: dict, *, panel: models.Panel | None
) -> None:
    sequence = models.Sequence(
        job=job, level=seq["level"], panel=panel, schema_version=seq["schema_version"]
    )
    session.add(sequence)
    steps_by_target: dict[str, models.SequenceStep] = {}
    for s in seq["steps"]:
        step = models.SequenceStep(
            sequence=sequence, step_order=s["order"], target_id=s["target_id"], action=s["action"]
        )
        steps_by_target[s["target_id"]] = step
        session.add(step)
    # Flush so the steps get their ids before we wire the self-referential edges.
    await session.flush()
    # DAG edges: resolve depends_on target ids to in-sequence step rows. aec-schema
    # does not enforce referential integrity of depends_on, so unresolved ids (none
    # here) are skipped rather than invented.
    for s in seq["steps"]:
        step = steps_by_target[s["target_id"]]
        for dep_target in s.get("depends_on", []):
            predecessor = steps_by_target.get(dep_target)
            if predecessor is not None:
                session.add(
                    models.SequenceStepDep(
                        step_id=step.id, predecessor_step_id=predecessor.id
                    )
                )
