"""A full projection of a real run: counts match, and the soft-string parentage in
the artifact ids has become real, satisfiable foreign keys.

All reads use select() on scalar columns and counts, so no lazy relationship load
fires after commit (verified separately with SQL echo). expire_on_commit=False keeps
the job's own column attributes readable after commit without implicit IO.
"""
import hashlib
from pathlib import Path

from sqlalchemy import func, select

from floorplan_service import ingest
from floorplan_service.db import models


async def _project(session, pristine_run) -> tuple[models.Job, dict]:
    out_dir, summary = pristine_run
    job = models.Job(
        plan_id="pipeline-000", input_kind="inline_rooms", config={"include_framing": True},
        schema_version="0.1.0",
    )
    await ingest.project_run(session, job, out_dir, summary)
    await session.commit()
    return job, summary


async def test_counts_match_summary(session, pristine_run):
    job, summary = await _project(session, pristine_run)

    async def count(model, **where):
        return await session.scalar(select(func.count()).select_from(model).filter_by(**where))

    assert await count(models.Wall, job_id=job.id) == summary["walls"]
    assert await count(models.Panel, job_id=job.id) == summary["panels"]
    assert await count(models.Opening, job_id=job.id) == summary["openings"]
    assert await count(models.Member) == summary["framing_members"]
    # Denormalized job counts mirror the summary (readable after commit; no implicit IO).
    assert job.walls_count == summary["walls"]
    assert job.framing_members_count == summary["framing_members"]


async def test_hierarchical_ids_became_real_foreign_keys(session, pristine_run):
    job, _ = await _project(session, pristine_run)
    wall_ids = set(
        await session.scalars(select(models.Wall.id).where(models.Wall.job_id == job.id))
    )
    panel_ids = set(await session.scalars(select(models.Panel.id)))

    # Every opening.host_wall and panel.parent_wall resolves to a real wall row.
    for host in await session.scalars(select(models.Opening.host_wall_id)):
        assert host in wall_ids
    for parent in await session.scalars(select(models.Panel.parent_wall_id)):
        assert parent in wall_ids
    # Every member hangs off a framing whose panel_id is a real panel.
    for fpid in await session.scalars(select(models.Member.framing_panel_id)):
        assert fpid in panel_ids


async def test_sequences_and_dag_edges_projected(session, pristine_run):
    job, summary = await _project(session, pristine_run)
    # One panel-level sequence for the job.
    panel_seqs = (
        await session.scalars(
            select(models.Sequence).where(
                models.Sequence.job_id == job.id, models.Sequence.level == "panel"
            )
        )
    ).all()
    assert len(panel_seqs) == 1
    # One member-level sequence per framed panel.
    member_seq_count = await session.scalar(
        select(func.count()).select_from(models.Sequence).where(models.Sequence.level == "member")
    )
    assert member_seq_count == summary["member_sequences"]
    # The panel sequence encodes dependencies, so DAG edges exist.
    assert await session.scalar(select(func.count()).select_from(models.SequenceStepDep)) > 0


async def test_artifacts_row_per_file_with_matching_sha256(session, pristine_run):
    job, _ = await _project(session, pristine_run)
    artifacts = (
        await session.scalars(select(models.Artifact).where(models.Artifact.job_id == job.id))
    ).all()
    kinds = {a.kind for a in artifacts}
    assert {"walls", "panels", "framing", "ifc", "summary"} <= kinds
    for a in artifacts:
        disk = hashlib.sha256(Path(a.path).read_bytes()).hexdigest()
        assert a.sha256 == disk, f"{a.kind}: stored sha256 does not match the file on disk"
        assert a.byte_size == Path(a.path).stat().st_size
