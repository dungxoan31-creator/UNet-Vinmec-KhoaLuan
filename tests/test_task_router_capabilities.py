"""
Unit and integration tests for TaskRouterService and /api/v1/system/capabilities:
- Verifies modular multi-task capability matrix (Active vs Research vs Roadmap).
- Verifies clinical disclaimers, RUO flags, and medical literature grounding.
- Verifies API endpoint accessibility and schema conformance.
"""

from fastapi.testclient import TestClient

from backend.app.main import app
from backend.services.task_router import (
    TaskRouterService,
    TaskStatus,
    TaskType,
    task_router_service,
)


def test_task_router_service_lists_all_six_capabilities():
    service = TaskRouterService()
    capabilities = service.list_capabilities()

    assert len(capabilities) == 6

    task_ids = {cap["task_id"] for cap in capabilities}
    expected_ids = {
        TaskType.LESION_SEGMENTATION.value,
        TaskType.CALIPER_CDSS.value,
        TaskType.LESION_MORPHOLOGY_8CLASS.value,
        TaskType.PCOS_PCOM_ANALYSIS.value,
        TaskType.FOLLICLE_DETECTION_COUNTING.value,
        TaskType.OVARIAN_TORSION_ALERT.value,
    }
    assert task_ids == expected_ids

    # Every module must be flagged Research Use Only
    for cap in capabilities:
        assert cap["research_use_only"] is True
        assert cap["is_production_ready"] is False
        assert len(cap["limitations_disclaimer"]) > 20


def test_task_router_summary_counts():
    payload = task_router_service.get_system_capabilities()
    assert payload["status"] == "success"
    assert payload["research_use_only"] is True

    summary = payload["summary"]
    assert summary["total_tasks"] == 6
    assert summary["active_tasks"] == 0
    assert summary["research_tasks"] == 3
    assert summary["roadmap_tasks"] == 3


def test_task_router_scientific_references_presence():
    payload = task_router_service.get_system_capabilities()
    references = payload["scientific_references"]
    assert len(references) >= 5

    authors_blob = " ".join(ref["authors"] for ref in references)
    assert "Teede" in authors_blob  # PCOS 2023 Guideline
    assert "Zhao" in authors_blob   # MMOTU 2023
    assert "American College of Radiology" in authors_blob  # ACR O-RADS
    assert "American College of Obstetricians and Gynecologists" in authors_blob  # ACOG Torsion
    assert "BMJ" in authors_blob    # BMJ Torsion Review


def test_task_capability_lookup_by_id():
    service = TaskRouterService()
    seg = service.get_capability_by_id(TaskType.LESION_SEGMENTATION.value)
    assert seg is not None
    assert seg["status"] == TaskStatus.RESEARCH.value
    assert "U-Net++" in seg["model_architecture"]

    pcos = service.get_capability_by_id(TaskType.PCOS_PCOM_ANALYSIS.value)
    assert pcos is not None
    assert pcos["status"] == TaskStatus.ROADMAP.value
    assert pcos["requires_multimodal_data"] is True

    none_cap = service.get_capability_by_id("NON_EXISTENT_TASK")
    assert none_cap is None


def test_api_v1_system_capabilities_endpoint():
    with TestClient(app) as client:
        response = client.get("/api/v1/system/capabilities")
        assert response.status_code == 200

        data = response.json()
        assert data["status"] == "success"
        assert "capabilities" in data
        assert len(data["capabilities"]) == 6
        assert data["summary"]["active_tasks"] == 0
        segmentation = next(
            cap for cap in data["capabilities"] if cap["task_id"] == TaskType.LESION_SEGMENTATION.value
        )
        assert segmentation["research_use_only"] is True
        assert segmentation["is_production_ready"] is False
        assert segmentation["status"] == TaskStatus.RESEARCH.value
        assert data["summary"]["roadmap_tasks"] == 3


def test_api_system_capabilities_alias():
    with TestClient(app) as client:
        response = client.get("/api/system/capabilities")
        assert response.status_code == 200

        data = response.json()
        assert data["status"] == "success"
        assert data["system_name"] == "Ovarian Ultrasound RUO Research Workstation"
