# Architecture Decision Records - floorplan-service

## ADR-001 - A separate package, not code inside floorplan-pipeline

**Context.** The AEC pipeline needs a persistence and REST layer: run floor plans
as jobs, store results in PostgreSQL, serve them over HTTP, and expose health and
logs. The obvious host is `floorplan-pipeline`, since it is already the
orchestrator. The question is whether this layer belongs inside it or in a new
sibling repo.

**Decision.** A new sibling package, `floorplan-service`, that depends on
`floorplan-pipeline` and wraps it. The pipeline is not modified to host web or
database concerns.

**Why.**
1. **`floorplan-pipeline` is thin by charter.** Its own ADR-001 states that all
   domain logic lives in the components and the pipeline only wires stages and
   validates seams. Its runtime dependencies are six domain packages. A web plus
   database layer (FastAPI, SQLAlchemy, Alembic, a driver, and a Postgres service
   container for honest tests) is a different kind of dependency and would dilute
   that charter.
2. **Isolation of operational concerns.** Keeping them out of the pipeline means
   the pipeline stays importable and runnable with no database, its fast test
   suite is untouched, and its CI does not grow a service container. The 215
   existing tests across the seven repos are unaffected by construction.
3. **Honest dependency direction.** `floorplan-service` depends on
   `floorplan-pipeline`, never the reverse. Operational concerns sit downstream of
   the domain.
4. **A swappable execution seam.** The service calls the pipeline's public API and
   persists the results. Replacing in-process execution with a durable orchestrator
   (Prefect) later is then a change confined to this repo.

**Rejected alternatives.**
* *Add `service/` and `db/` subpackages inside `floorplan-pipeline`* - rejected:
  couples the pure library to web plus database dependencies and a Postgres CI
  service, and blurs "the pipeline" with "operating the pipeline". It also puts
  the 215-test suite at risk from churn in an unrelated layer.
* *A standalone service that reimplements orchestration* - rejected: duplicates the
  stage wiring the pipeline already owns and would drift from it. The service must
  wrap, not fork.
* *A monorepo merge of all eight packages* - rejected: the portfolio is a
  deliberate polyrepo (independent repos, pinned contract). Merging to avoid the
  checkout dance would discard that decision for a layer that does not need it.

**Consequences.** One more repo and the polyrepo sibling-checkout pattern in CI
(already paid across this portfolio). In return the pipeline stays pure, the
dependency direction is clean, and the persistence and API work is contained where
it can evolve independently.

**Cross-reference.** The companion change that makes this wrapping possible -
surfacing IFC validation statements from the pipeline so the service can persist
them without a second validation path - is recorded in `floorplan-pipeline`
ADR-006.

## ADR-002 - Relational read-model derived from the aec-schema contracts

**Context.** The pipeline emits validated JSON artifacts whose ids encode parentage
as soft strings (`plan-008557-wall-000-panel-000-m001`). Stage 4 needs to query runs
and results. The question is what the database is, relative to those artifacts and to
the aec-schema contract.

**Decision.**
1. **The database is a derived read-model.** The validated artifacts on disk remain
   the source of truth. The `artifacts` table stores a path plus a sha256 of the
   bytes, so drift between disk and DB is detectable. The normalized tables (walls,
   openings, panels, members, ...) are a queryable projection of those bytes.
2. **The soft-string parentage becomes real foreign keys.** `opening.host_wall`,
   `panel.parent_wall`, `framing.panel_id`, and `member` ownership are modelled as
   FK columns with `ON DELETE CASCADE`, and `panel.openings[]` as a real M2M table.
   Uniqueness of the natural ids is per job (they repeat across jobs, e.g. retries).
3. **Domain enum value sets are derived from the contracts, not re-declared.**
   `db/enums.py` loads the aec-schema JSON Schema files at import and extracts the
   `enum` arrays for wall type, opening type, panel type, member type/role/section,
   sequence level, and swing direction. The database never defines a second copy of
   these value sets; a contract change flows through and Alembic autogenerate sees
   the drift. Operational enums with no contract equivalent (job status, artifact
   kind, validation source/level) are defined by the service.
4. **The projection populates only after validation passes.** See ADR-005.

**Why.** The proposal's non-negotiable was that the DB not become a second source of
truth or a second definition of any domain shape. Deriving the enums from the
contract and projecting only validated bytes keeps aec-schema authoritative and the
DB a faithful, queryable view of it.

**Rejected alternatives.**
* *A jobs table with a JSON blob per run* - rejected by the brief; it demonstrates no
  relational modelling and cannot answer "every job with an invalid IFC" without
  scanning blobs.
* *Re-declare the enum value sets in Python* - rejected: a second definition of a
  domain shape that would silently drift from the contract.
* *Store only the normalized rows and discard the files* - rejected: the bytes are
  the validated artifact and the golden-lockable output; the rows are derived.

## ADR-003 - ORM for definition and ingestion; Core bulk insert not warranted yet

**Context.** The proposal favored SQLAlchemy ORM for the schema and reads, with
Core-style bulk insert for the write-after-run projection (hundreds of members per
run). This confirms that against how the pipeline actually writes.

**Decision.** Use the ORM throughout for now, including the projection insert. The
ingestion builds the ORM object graph and lets relationship assignment resolve the
foreign keys (attach an opening to its wall object, a member to its framing object),
with a single `flush` to number the sequence steps before wiring the DAG edges.

**Why, plainly, and where Core would fit.** The object graph is FK-dense
(opening->wall, panel->wall, member->framing, step->predecessor step). The ORM
resolves those from in-memory relationships; a Core bulk insert would force a manual
two-phase dance (insert walls, read back ids, map natural id to id, then insert
openings with the mapped ids, and so on for every level). The volume is modest: a
real run is a few hundred rows total (the hero plan is 397 members), inserted in one
transaction, so per-object ORM overhead is negligible. Core bulk insert buys nothing
here and forfeits the automatic FK resolution. It would fit if a single run ever
produced tens of thousands of members; at that point the projection would move to
`insert().values([...])` with an explicit id-mapping pass. That is a documented
future change, not today's shape.

## ADR-004 - Native Postgres enum types, and making the migration reversible

**Context.** The domain and operational enums are native Postgres `ENUM` types (not
`VARCHAR` + CHECK), so invalid values are rejected at the type level and the allowed
set is visible in the schema. Alembic autogenerate creates these types implicitly
when it creates the tables that use them, but `drop_table` on downgrade does not drop
the types. A downgrade therefore left all 14 types behind, and a re-upgrade failed
with "type already exists".

**Decision.** Keep native enum types, and add an explicit `DROP TYPE IF EXISTS` for
each of the 14 types at the end of the migration's `downgrade`. Verified: upgrade ->
downgrade leaves zero enum types and zero tables, and a re-upgrade succeeds. A
deterministic naming convention on the metadata gives every constraint and index a
stable name, so autogenerate diffs stay reviewable.

**Rejected alternatives.**
* *VARCHAR + CHECK instead of native enums* - rejected: loses the type-level guarantee
  and the self-documenting allowed set; the whole point was genuine relational rigor.
* *Leave downgrade as autogenerate wrote it* - rejected: a migration that cannot be
  cleanly re-applied is not really reversible.

## ADR-005 - The validation gate lives in ingest.project_run

**Context.** The brief requires, in code not by convention, that a run whose artifact
failed validation must not appear in the queryable tables.

**Decision.** `ingest.project_run` calls `validate_artifacts` (which runs aec-schema's
`validate_*` over every artifact and raises on the first failure) as its first
statement, before it constructs a single ORM row. If validation raises, no row is
created; everything runs in the caller's transaction, so a failure rolls back cleanly.
This reuses the exact contract the pipeline enforces at its seams; there is no second,
parallel validation path. A test (`test_validation_gate.py`) corrupts one wall in an
otherwise-valid run and asserts the tables stay empty, including the job row.

**Why here.** The gate must be one obvious, testable place. Putting it at the top of
the single projection entry point makes "validated before projected" a property of the
code path, not a discipline the caller must remember.

## ADR-006 - Constraint naming convention and async persistence (Stage 3.5)

**Context.** Before Stage 4 builds on the persistence layer, align it with primary-source
SQLAlchemy and Alembic documentation. Two of these changes alter schema names or session
semantics; PR #2 is unmerged with no production data, so the initial migration is regenerated
cleanly rather than amended with corrective migrations.

Sources (the only ones this ADR relies on):
- O1: https://docs.sqlalchemy.org/en/20/core/constraints.html
- O2: https://alembic.sqlalchemy.org/en/latest/naming.html
- O3: https://docs.sqlalchemy.org/en/20/orm/extensions/asyncio.html

### Naming convention (O1, O2)

`Base.metadata` now carries the convention both O1 and O2 give verbatim:

```python
{
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}
```

**Rationale, stated as O1 states it:** "neither Alembic nor SQLAlchemy currently create names
for constraint objects where the name is otherwise unspecified", so altering such a constraint
later means either reverse-engineering the name the database auto-assigned or ensuring all
constraints are named up front. (Not "downgrade breaks" - that overstates it.) The convention
reaches Alembic through `target_metadata` in `env.py` (O2).

Single-column indexes (`index=True`) and unique constraints are left unnamed so the convention
names them. CHECK constraints keep an explicit short `name=` because the `ck` template's
`%(constraint_name)s` needs it (O2); verified in `pg_constraint` that all 16 render as
`ck_<table>_<name>` with no empty segment. The two partial unique indexes and the one composite
index keep explicit names because they share a leading column with a single-column index and the
`ix` template (`%(column_0_label)s`) would otherwise collide.

**Why `%(referred_table_name)s` matters here specifically:** walls are referenced by two paths,
`openings.host_wall_id` and `panels.parent_wall_id`, and sequence steps by two paths in the DAG
edge (`step_id`, `predecessor_step_id`). With the target table in the FK name, these render as
`fk_openings_host_wall_id_walls`, `fk_panels_parent_wall_id_walls`,
`fk_sequence_step_deps_step_id_sequence_steps`, and
`fk_sequence_step_deps_predecessor_step_id_sequence_steps` - each name identifies its target.

**Naming side effect on composite unique constraints (partial names).** O2's `uq` template,
`uq_%(table_name)s_%(column_0_name)s`, renders only the first column. Our per-job natural-id
uniqueness constraints are composite (`(job_id, natural_id)`), so they render as `uq_walls_job_id`,
`uq_openings_job_id`, `uq_panels_job_id`, and so on - names that, read alone, look like "job_id is
unique" even though the enforced constraint is on the pair. The constraint semantics are correct
and unchanged; only the rendered name is partial, and this is the direct result of following O2's
standard template, not a defect. O1 documents multi-column tokens that render every column -
`%(column_0N_name)s` (no separator), `%(column_0_N_name)s` (underscore-separated), and
`%(referred_column_0_N_name)s` for referred columns (verified against O1) - which remain available
if these names later prove confusing.

### AsyncSession and expire_on_commit=False (O3)

The engine is `create_async_engine(...)` and the factory `async_sessionmaker(engine,
expire_on_commit=False)`. O3 sets `expire_on_commit` to False "so that we may access attributes
on an object subsequent to a call to AsyncSession.commit()"; otherwise commit expires all
attributes and the next attribute access triggers implicit IO, which asyncio does not allow
without an await. `ingest.project_run`, every test fixture, and the echo verification script use
`AsyncSession`; no sync session remains. O3 also states "a single instance of AsyncSession is not
safe for use in multiple, concurrent tasks" - confirmed we never do: `project_run` uses one
session sequentially and each test uses one session, with no `asyncio.gather` over a shared
session.

### Eager-loading strategy (Task 3, O3)

O3 warns that "special care must be taken to avoid lazy loading or other expired-attribute access
involving ORM relationships and column attributes." Enumerating every relationship access:

- **`project_run` builds an object graph** (assign `Opening(host_wall=wall)`, append to
  `panel.openings`, etc.). These are assignments and appends on newly constructed objects. Per
  O3, "collections are always assigned a default, empty collection" on construction, so appends
  emit no IO. No relationship is read back from the database.
- **`project_run` reads `step.id` after `await session.flush()`** - a column attribute populated
  by the flush, not an expired or lazy attribute.
- **The tests read only scalar columns and counts via `select()`** and the job's own column
  attributes after commit (kept readable by `expire_on_commit=False`). No test traverses a
  relationship collection.

Strategy chosen: no site needs `selectinload`, because no code path reads a relationship
collection from the database - queries use `select()` on scalar columns. As the guard O3
prescribes against implicit IO, every relationship is declared `lazy="raise_on_sql"`, so any
accidental lazy load raises instead of silently emitting IO; and every cascade-delete collection
is declared `passive_deletes=True`, so a parent delete relies on the database ON DELETE CASCADE
rather than loading children (which `raise_on_sql` would otherwise block). Verified with SQL echo:
after commit, the only statements emitted are the explicit selects; reading the job's column
attributes emits nothing; no lazy-load relationship select fires.

### Why the initial migration was regenerated

Renaming constraints changes their names throughout the schema. With PR #2 unmerged and no
production data, regenerating the single initial migration from the updated models yields a clean
schema with the new names, rather than stacking a rename-everything migration on top. The manual
`DROP TYPE` of the 14 native enum types on downgrade is kept, because autogenerate still does not
emit it (same defect as ADR-004). Verified: upgrade -> downgrade (0 tables, 0 enum types) ->
upgrade succeeds, and autogenerate against the migrated database is empty.

### Considered and rejected for lack of an official (O1-O3) basis

None of these appear in O1, O2, or O3, so they were not done; they may be revisited if a
primary source supports them:

- **Singular table names** (`job`, `wall`, ...). No official source prescribes singular or plural.
  Tables stay plural.
- **Alembic `file_template`** (dated migration filenames). Not in O1-O3. Left at the default.
- **Domain-based package layout** (one module/settings per domain). Not in O1-O3. Layout unchanged.
- **`pool_pre_ping`** on the engine. O3 does not recommend it; not added. (Worth considering later
  for a deployed database that idles connections, but that is a proposal, not an O3 requirement.)

### Proposals for later (no O1-O3 basis, so not done here)

- `read_artifacts` and the sha256 reads in `project_run` do synchronous file IO inside an async
  function. O1-O3 do not cover file IO in async, so this was left as a direct call. If it becomes
  a latency concern under load, offloading via a threadpool is the usual remedy - raised here as a
  proposal, not a change.
