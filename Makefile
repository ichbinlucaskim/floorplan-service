.PHONY: setup test lint migrate clean

# floorplan-service wraps floorplan-pipeline, which imports the five component
# repos over the aec-schema contract. Install the contract first (it is not on
# PyPI), then the rest, then this package.
setup:
	pip install -e ../aec-schema
	pip install -e ../wall-extract
	pip install -e ../panel-decompose
	pip install -e ../framing-synth
	pip install -e ../assembly-sequence
	pip install -e ../aec-ifc-export
	pip install -e ../floorplan-pipeline
	pip install -e ".[dev]"

test:
	python -m pytest tests/ -v

lint:
	ruff check src/ tests/

# Apply migrations. Requires DATABASE_URL (see README).
migrate:
	python -m alembic upgrade head

clean:
	rm -rf __pycache__ src/floorplan_service/__pycache__ tests/__pycache__ \
	       .pytest_cache .ruff_cache *.egg-info src/*.egg-info
