"""The projection populates ONLY after aec-schema validation passes.

A run whose artifact fails validate_* must leave the queryable tables empty. The
gate lives in ingest.project_run, which validates before constructing any row.
"""
import json
import shutil

import pytest
from jsonschema import ValidationError
from sqlalchemy import func, select

from floorplan_service import ingest
from floorplan_service.db import models


def _job() -> models.Job:
    return models.Job(
        plan_id="pipeline-000", input_kind="inline_rooms", config={}, schema_version="0.1.0"
    )


def test_valid_run_projects(session, pristine_run):
    out_dir, summary = pristine_run
    job = _job()
    ingest.project_run(session, job, out_dir, summary)
    session.commit()
    assert session.scalar(select(func.count()).select_from(models.Job)) == 1
    assert session.scalar(select(func.count()).select_from(models.Wall)) == summary["walls"]


def test_invalid_artifact_blocks_projection_entirely(session, pristine_run, tmp_path):
    src, summary = pristine_run
    # Copy the pristine run, then corrupt one wall so it fails wall.schema.json.
    corrupt = tmp_path / "pipeline-000"
    shutil.copytree(src, corrupt)
    walls = json.loads((corrupt / "walls.json").read_text())
    del walls[0]["thickness"]  # 'thickness' is required by the contract
    (corrupt / "walls.json").write_text(json.dumps(walls))

    job = _job()
    with pytest.raises(ValidationError):
        ingest.project_run(session, job, corrupt, summary)
    session.rollback()

    # The gate ran before any insert: nothing landed, not even the job row.
    assert session.scalar(select(func.count()).select_from(models.Job)) == 0
    assert session.scalar(select(func.count()).select_from(models.Wall)) == 0
