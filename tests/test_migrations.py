"""The schema is created by the Alembic migrations, and it is what the models expect."""
from sqlalchemy import inspect, text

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


def test_migration_creates_all_tables(migrated_engine):
    tables = set(inspect(migrated_engine).get_table_names())
    assert tables >= EXPECTED_TABLES


def test_migration_creates_native_enum_types(migrated_engine):
    with migrated_engine.connect() as conn:
        found = {r[0] for r in conn.execute(text("SELECT typname FROM pg_type WHERE typtype='e'"))}
    assert found >= EXPECTED_ENUMS


def test_partial_unique_indexes_exist(migrated_engine):
    # The sequence-cardinality guarantees are partial unique indexes.
    with migrated_engine.connect() as conn:
        rows = conn.execute(
            text("SELECT indexname FROM pg_indexes WHERE tablename='sequences'")
        )
        idx = {r[0] for r in rows}
    assert {"uq_panel_sequence_per_job", "uq_member_sequence_per_panel"} <= idx
