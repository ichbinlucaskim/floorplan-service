"""
Smoke tests for the scaffold.

Empty-but-real: they prove the package installs and imports cleanly, and that the
upstream orchestrator it wraps is importable in the same environment (the
polyrepo wiring works). Behavioral tests arrive with the code in later stages.
"""
import floorplan_service


def test_package_imports_and_is_versioned():
    assert floorplan_service.__version__ == "0.1.0"


def test_wrapped_orchestrator_is_importable():
    # floorplan-service exists to wrap floorplan-pipeline; confirm the dependency
    # resolves in this environment so the sibling-checkout CI wiring is exercised.
    import floorplan_pipeline

    assert hasattr(floorplan_pipeline, "run_pipeline")
