import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.security import get_current_user
from backend.db.database import UserModel

client = TestClient(app)

@pytest.fixture(autouse=True)
def evaluation_reviewer_access(monkeypatch):
    from backend.app.routers import evaluation

    monkeypatch.setattr(evaluation, "SYNTHETIC_DEMO_MODE", False)
    previous = app.dependency_overrides.get(get_current_user)
    app.dependency_overrides[get_current_user] = lambda: UserModel(
        id="evaluation-admin",
        full_name="Synthetic Evaluation Admin",
        role="ADMIN",
        facility_id="FAC-DEFAULT-TEST",
    )
    try:
        yield
    finally:
        if previous is None:
            app.dependency_overrides.pop(get_current_user, None)
        else:
            app.dependency_overrides[get_current_user] = previous


def test_metrics_expose_current_run_and_release_evidence_only():
    response = client.get("/api/evaluation/metrics")
    assert response.status_code == 200
    assert set(response.json()) == {"schema_version", "current_run", "current_run_status", "evidence_status"}
    assert response.json()["schema_version"] == 3


@pytest.mark.parametrize("path", [
    "/api/evaluation/samples",
    "/api/evaluation/samples/43/workstation-bundle",
    "/api/evaluation/samples/43/download/image",
])
def test_historical_benchmark_routes_are_absent(path):
    assert client.get(path).status_code == 404


def test_synthetic_demo_blocks_current_evaluation_run(monkeypatch):
    from backend.app.routers import evaluation

    monkeypatch.setattr(evaluation, "SYNTHETIC_DEMO_MODE", True)
    metrics = client.get("/api/evaluation/metrics")
    assert metrics.status_code == 200
    data = metrics.json()
    assert data["current_run"] is None
    assert data["current_run_status"]["status"] == "SYNTHETIC_DEMO_BLOCKED"
