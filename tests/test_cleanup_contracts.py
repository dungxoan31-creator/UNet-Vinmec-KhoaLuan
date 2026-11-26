"""Public contracts retained when redundant implementations are consolidated."""

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.routers import cases, health, inference
from backend.db import database


def test_source_png_has_one_canonical_handler():
    routes = [
        route
        for router in (cases.router, inference.router)
        for route in router.routes
        if getattr(route, "path", None) == "/api/images/{image_id}/source.png"
        and "GET" in getattr(route, "methods", ())
    ]
    assert len(routes) == 1
    assert routes[0].endpoint.__name__ == "get_image_source_png"


def test_startup_does_not_duplicate_the_image_content_unique_constraint():
    with database.engine.connect() as connection:
        indexes = connection.exec_driver_sql("PRAGMA index_list(hinh_anh)").fetchall()
        matching = [
            index[1]
            for index in indexes
            if index[2]
            and not index[4]
            and connection.exec_driver_sql(
                "SELECT name, coll FROM pragma_index_xinfo(?) WHERE key = 1 ORDER BY seqno",
                (index[1],),
            ).fetchall()
            == [("ca_kham_id", "BINARY"), ("ma_bam_noi_dung_sha256", "BINARY")]
        ]
    assert len(matching) == 1


@pytest.mark.parametrize(
    "loaded,serving,ready",
    [
        (False, True, False),
        (True, False, False),
        (True, True, True),
    ],
)
def test_health_and_readiness_agree_without_claiming_clinical_readiness(monkeypatch, loaded, serving, ready):
    adapter = SimpleNamespace(
        name="synthetic",
        is_loaded=loaded,
        engine=SimpleNamespace(la_mo_hinh_san_sang=serving, model_checksum="synthetic"),
    )
    monkeypatch.setattr(health.model_registry, "lay_bo_chuyen_doi_chinh", lambda: adapter)
    monkeypatch.setattr(health, "model_unavailability_reason", lambda: None)
    with TestClient(app) as client:
        status = client.get("/api/health")
        readiness = client.get("/api/health/ready")
    assert status.status_code == 200
    assert status.json()["status"] == "healthy"
    assert status.json()["model_ready"] is ready
    assert readiness.status_code == (200 if ready else 503)
    assert readiness.json()["model_ready"] is ready
    assert readiness.json()["clinical_production_ready"] is False
    assert status.json()["checkpoint_sha256"] == ("synthetic" if ready else None)
