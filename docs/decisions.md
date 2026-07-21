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
