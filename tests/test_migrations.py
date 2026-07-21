"""The schema is created by the Alembic migrations, and it is what the models expect."""
from sqlalchemy import text

EXPECTED_TABLES = {
    "jobs", "artifacts", "run_skips", "validation_errors", "walls", "openings",
    "panels", "panel_openings", "framings", "members", "boms", "bom_items",
    "sequences", "sequence_steps", "sequence_step_deps",
}
EXPECTED_ENUMS = {
    "job_status", "input_kind", "artifact_kind", "artifact_format", "validation_source",
    "validation_level", "wall_type", "opening_type", "swing_direction", "panel_type",
    "member_type", "member_role", "member_section", "sequence_level",
}


async def test_migration_creates_all_tables(engine):
    async with engine.connect() as conn:
        rows = await conn.execute(
            text("SELECT tablename FROM pg_tables WHERE schemaname='public'")
        )
        tables = {r[0] for r in rows}
    assert tables >= EXPECTED_TABLES


async def test_migration_creates_native_enum_types(engine):
    async with engine.connect() as conn:
        rows = await conn.execute(text("SELECT typname FROM pg_type WHERE typtype='e'"))
        found = {r[0] for r in rows}
    assert found >= EXPECTED_ENUMS


async def test_partial_unique_indexes_exist(engine):
    # The sequence-cardinality guarantees are partial unique indexes.
    async with engine.connect() as conn:
        rows = await conn.execute(
            text("SELECT indexname FROM pg_indexes WHERE tablename='sequences'")
        )
        idx = {r[0] for r in rows}
    assert {"uq_sequences_one_panel_per_job", "uq_sequences_one_member_per_panel"} <= idx
