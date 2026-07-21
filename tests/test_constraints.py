"""Foreign keys, CHECK constraints, uniqueness, and cascade deletes are real."""

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from floorplan_service.db import models


def _job(**kw) -> models.Job:
    defaults = dict(
        plan_id="plan-000001", input_kind="resplan_id", config={}, schema_version="0.1.0"
    )
    defaults.update(kw)
    return models.Job(**defaults)


def _wall(job, natural_id="w-0", **kw) -> models.Wall:
    defaults = dict(
        job=job, natural_id=natural_id, start_x=0, start_y=0, end_x=1000, end_y=0,
        thickness=140, type="interior", load_bearing=False, schema_version="0.1.0",
    )
    defaults.update(kw)
    return models.Wall(**defaults)


async def test_foreign_key_rejects_orphan_opening(session):
    job = _job()
    session.add(job)
    await session.flush()
    session.add(
        models.Opening(
            job=job, natural_id="win-0", host_wall_id=999999, type="window",
            position=100, width=800, height=1200, schema_version="0.1.0",
        )
    )
    with pytest.raises(IntegrityError):
        await session.flush()


async def test_check_rejects_panel_over_transport_length(session):
    job = _job()
    wall = _wall(job)
    session.add_all([job, wall])
    await session.flush()
    # panel.schema.json caps length at 3700mm; the DB CHECK mirrors it.
    session.add(
        models.Panel(
            job=job, natural_id="p-0", parent_wall=wall, start_x=0, start_y=0,
            end_x=4000, end_y=0, length=4000, height=2438, panel_type="interior",
            load_bearing=False, schema_version="0.1.0",
        )
    )
    with pytest.raises(IntegrityError):
        await session.flush()


async def test_check_rejects_thin_wall(session):
    job = _job()
    session.add(job)
    await session.flush()
    session.add(_wall(job, thickness=0.5))
    with pytest.raises(IntegrityError):
        await session.flush()


async def test_unique_wall_natural_id_per_job(session):
    job = _job()
    session.add(job)
    await session.flush()
    session.add_all([_wall(job, "dup"), _wall(job, "dup")])
    with pytest.raises(IntegrityError):
        await session.flush()


async def test_same_natural_id_allowed_across_jobs(session):
    # natural ids embed the plan and repeat across jobs (e.g. retries); uniqueness is
    # per job, so the same natural_id in two jobs is fine.
    job_a, job_b = _job(), _job()
    session.add_all([job_a, job_b])
    await session.flush()
    session.add_all([_wall(job_a, "w-0"), _wall(job_b, "w-0")])
    await session.flush()  # no error
    assert await session.scalar(select(func.count()).select_from(models.Wall)) == 2


async def test_delete_job_cascades_to_projection(session):
    job = _job()
    wall = _wall(job)
    session.add_all([job, wall])
    session.add(
        models.Opening(
            job=job, natural_id="win-0", host_wall=wall, type="window",
            position=100, width=800, height=1200, schema_version="0.1.0",
        )
    )
    await session.flush()
    job_id = job.id
    await session.delete(job)
    await session.flush()
    walls_left = await session.scalar(
        select(func.count()).select_from(models.Wall).where(models.Wall.job_id == job_id)
    )
    assert walls_left == 0
    assert await session.scalar(select(func.count()).select_from(models.Opening)) == 0


async def test_sequence_step_dep_rejects_self_edge(session):
    job = _job()
    wall = _wall(job)
    panel = models.Panel(
        job=job, natural_id="p-0", parent_wall=wall, start_x=0, start_y=0,
        end_x=1000, end_y=0, length=1000, height=2438, panel_type="interior",
        load_bearing=False, schema_version="0.1.0",
    )
    seq = models.Sequence(job=job, level="panel", panel=None, schema_version="0.1.0")
    step = models.SequenceStep(sequence=seq, step_order=0, target_id="p-0", action="erect_panel")
    session.add_all([job, wall, panel, seq, step])
    await session.flush()
    session.add(models.SequenceStepDep(step_id=step.id, predecessor_step_id=step.id))
    with pytest.raises(IntegrityError):
        await session.flush()
