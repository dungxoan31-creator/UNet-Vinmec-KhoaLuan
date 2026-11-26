import re
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend.app.main import app
from backend.db.database import AuditLogModel, ImageModel, StudyModel
from scripts.observe_acceptance_routes import _declared_routes
from tests.test_case_assignment import assignment_env


def _headers(environment, actor):
    return {"Authorization": f"Bearer {environment[f'token_{actor}']}"} if actor else {}


PUBLIC_RESPONSES = {
    ("GET", "/api/auth/google/config"): {200},
    ("POST", "/api/auth/google/callback"): {303},
    ("GET", "/api/capabilities"): {200},
    ("GET", "/api/health"): {200},
    ("GET", "/api/health/live"): {200},
    ("GET", "/api/health/ready"): {200, 503},
}


@pytest.mark.parametrize("router,method,template", sorted(_declared_routes()))
def test_anonymous_access_matrix(router, method, template):
    path = re.sub(r"\{[^}]+\}", "acceptance-synthetic-resource", template)
    with TestClient(app, follow_redirects=False) as client:
        response = client.request(method, path)
    expected = PUBLIC_RESPONSES.get((method, template), {401})
    assert response.status_code in expected, (router, method, template, response.status_code, response.text)
    if (method, template) == ("POST", "/api/auth/google/callback"):
        assert response.headers["location"] == "/#login?auth_error=signin"
        assert "set-cookie" not in response.headers


def test_both_facility_doctors_are_denied_administration_routes(assignment_env):
    client = assignment_env["client"]
    routes = [(method, template) for _, method, template in _declared_routes()
              if template.startswith(("/api/admin/", "/api/evaluation/"))]
    assert routes
    for method, template in sorted(routes):
        path = re.sub(r"\{[^}]+\}", "acceptance-synthetic-resource", template)
        for actor in ("doc_a1", "doc_b"):
            response = client.request(method, path, headers=_headers(assignment_env, actor), follow_redirects=False)
            assert response.status_code == 403, (method, template, actor, response.status_code, response.text)


@pytest.mark.parametrize("suffix,content_type", [
    ("/api/cases/{case}", "application/json"),
    ("/api/cases/{case}/images/{image}", "image/png"),
    ("/api/images/{image}/source.png", "image/png"),
    ("/api/cases/{case}/assessment-suggestions?image_id={image}", "application/json"),
    ("/api/cases/{case}/images/{image}/region-assignments", "application/json"),
    ("/api/cases/{case}/report-preview", "application/pdf"),
])
def test_clinical_read_matrix_on_existing_records(assignment_env, tmp_path, suffix, content_type):
    env = assignment_env
    fixture_image = tmp_path / "test.png"
    Image.new("L", (64, 64), color=96).save(fixture_image)
    for facility, owner, foreign_actor in [
        ("fac_a", "doc_a1", "doc_b"),
        ("fac_b", "doc_b", "doc_a1"),
    ]:
        case_id = f"read-{facility}-{env['prefix']}"
        image_id = f"image-{facility}-{env['prefix']}"
        env["db"].add(StudyModel(
            id=case_id, study_date="2026-11-14", facility_id=env[facility].id,
            assignee_id=env[owner].id, status="PENDING",
            images=[ImageModel(id=image_id, filename="test.png", raw_path=str(fixture_image), laterality="L")],
        ))
        env["db"].commit()
        path = suffix.format(case=case_id, image=image_id)
        expected = {None: 401, owner: 200, foreign_actor: 404, "admin_global": 403, "doc_a2": 404}
        for actor, status in expected.items():
            response = env["client"].get(path, headers=_headers(env, actor))
            assert response.status_code == status, (suffix, facility, actor, response.status_code, response.text)
            if status == 200:
                assert response.headers["content-type"].startswith(content_type)
            else:
                assert case_id not in response.text and image_id not in response.text


@pytest.mark.parametrize("owner,foreign_actor", [("doc_a1", "doc_b"), ("doc_b", "doc_a1")])
def test_laterality_write_requires_assignee_lease_and_current_revision(assignment_env, owner, foreign_actor):
    env = assignment_env
    client = env["client"]
    auth = _headers(env, owner)
    reserved = client.post("/api/cases", json={"study_date": "2026-11-14T10:00"},
                           headers={**auth, "Idempotency-Key": str(uuid4())})
    assert reserved.status_code == 200, reserved.text
    case_id = reserved.json()["study_id"]
    revision = reserved.json()["review_revision"]
    lease_path = f"/api/workspace/cases/{case_id}/lease"
    sides_path = f"/api/cases/{case_id}/intake-sides"
    lease_payload = {"tab_id": uuid4().hex, "page_instance_id": uuid4().hex}
    lease = client.post(lease_path, json=lease_payload, headers=auth)
    assert lease.status_code == 200 and lease.json()["granted"], lease.text
    credentials = {
        "X-Case-Lease-Token": lease.json()["lease_token"],
        "X-Case-Page-Instance-Id": lease_payload["page_instance_id"],
    }
    payload = {
        "active_ovary_side": "LEFT", "contralateral_status": "NOT_VISUALIZED", "expected_revision": revision,
    }
    for actor, status in [(None, 401), ("admin_global", 403), ("doc_a2", 404), (foreign_actor, 404)]:
        denied = client.put(sides_path, json=payload, headers={**_headers(env, actor), **credentials})
        assert denied.status_code == status, (actor, denied.text)

    without_lease = client.put(sides_path, json=payload, headers=auth)
    assert without_lease.status_code == 423, without_lease.text
    stale = client.put(sides_path, json={**payload, "expected_revision": revision + 1}, headers={**auth, **credentials})
    assert stale.status_code == 409, stale.text
    saved = client.put(sides_path, json=payload, headers={**auth, **credentials})
    assert saved.status_code == 200, saved.text
    assert saved.json()["ovary_side"] == "LEFT"
    assert saved.json()["review_revision"] == revision + 1
    assert env["db"].query(AuditLogModel).filter_by(
        entity_id=case_id, action_type="INTAKE_SIDES_UPDATED", actor_id=env[owner].id,
    ).count() == 1


def test_public_health_and_google_configuration(assignment_env):
    client = assignment_env["client"]
    health = client.get("/api/health/live")
    assert health.status_code == 200
    assert health.json()["status"] == "alive"
    google = client.get("/api/auth/google/config")
    assert google.status_code == 200
    assert isinstance(google.json()["enabled"], bool)
    assert google.json()["callback_uri"].endswith("/api/auth/google/callback")


def test_google_link_listing_requires_administrator(assignment_env):
    client = assignment_env["client"]
    for actor, expected in [(None, 401), ("doc_a1", 403), ("doc_b", 403), ("admin_global", 200)]:
        response = client.get("/api/admin/google/links", headers=_headers(assignment_env, actor))
        assert response.status_code == expected, (actor, response.text)
        if expected == 200:
            assert isinstance(response.json(), list)


def test_case_claim_alias_checks_facility_and_does_not_reassign(assignment_env):
    env = assignment_env
    study = StudyModel(
        id=f"claim-alias-{env['prefix']}", facility_id=env["fac_a"].id,
        study_date="2026-11-01", assignee_id=None, status="PENDING",
    )
    env["db"].add(study)
    env["db"].commit()
    path = f"/api/cases/{study.id}/claim"
    for actor, expected in [(None, 401), ("admin_global", 403), ("doc_b", 403), ("doc_a1", 200), ("doc_a2", 409)]:
        response = env["client"].post(path, headers=_headers(env, actor))
        assert response.status_code == expected, (actor, response.text)
    env["db"].refresh(study)
    assert study.assignee_id == env["doc_a1"].id


def test_visit_aliases_scope_list_detail_and_lock(assignment_env):
    env = assignment_env
    client = env["client"]
    own = _headers(env, "doc_a1")
    other_facility = _headers(env, "doc_b")
    admin = _headers(env, "admin_global")
    assert client.post("/visits", json={}, headers=admin).status_code == 403
    assert client.post("/visits", json={"facility_id": env["fac_a"].id}, headers=other_facility).status_code == 403
    created = client.post("/visits", json={"facility_id": env["fac_a"].id}, headers=own)
    assert created.status_code == 201, created.text
    code = created.json()["visit_code"]
    detail = f"/visits/{code}"
    assert client.get("/visits").status_code == 401
    assert client.get("/visits", headers=own).status_code == 200
    other_list = client.get("/visits", headers=other_facility)
    assert other_list.status_code == 200
    assert all(row["visit_code"] != code for row in other_list.json()["items"])
    assert client.get(detail, headers=own).status_code == 200
    assert client.get(detail, headers=other_facility).status_code == 404
    assert client.post(f"{detail}/lock", headers=other_facility).status_code == 403
    missing_images = client.post(f"{detail}/lock", headers=own)
    assert missing_images.status_code == 422, missing_images.text
    assert client.get(detail, headers=own).json()["exam_status"] == "WAITING"
