from fastapi.testclient import TestClient

from backend.app.main import app
from backend.db import database


def test_readiness_does_not_return_database_exception_details(monkeypatch, caplog):
    secret_detail = "sqlite:///private/runtime/patient-records.db"

    def failing_connect(*_args, **_kwargs):
        raise RuntimeError(secret_detail)

    monkeypatch.setattr(database.engine, "connect", failing_connect)

    phan_hoi = TestClient(app).get("/api/health/ready")

    assert phan_hoi.status_code == 503
    assert phan_hoi.json()["database"] == "disconnected"
    assert "database_error" not in phan_hoi.json()
    assert secret_detail not in phan_hoi.text
    assert secret_detail not in caplog.text


def test_technical_readiness_never_implies_clinical_readiness():
    payload = TestClient(app).get("/api/health/ready").json()
    assert payload["readiness_scope"] == "TECHNICAL_SERVICE_ONLY"
    assert payload["clinical_production_ready"] is False
    assert payload["research_use_only"] is True
    assert payload["clinical_validation_status"] == "BLOCKED"
    assert payload["postgresql_supported"] is False
