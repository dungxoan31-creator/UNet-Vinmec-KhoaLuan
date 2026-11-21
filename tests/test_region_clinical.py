"""Persisted per-region RUO measurements and CDSS provenance tests."""

import hashlib
import uuid
from datetime import datetime

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.app.main import app
from backend.db.database import (
    AuditLogModel,
    Base,
    ImageModel,
    PatientModel,
    PredictionModel,
    RegionAssignmentBatchModel,
    RegionCaliperEventModel,
    RegionCDSSAssessmentModel,
    ReviewModel,
    StudyModel,
    UserModel,
    lay_db,
)
from backend.services.inference_engine import InferenceEngine

pytestmark = pytest.mark.usefixtures("doctor_access")


@pytest.fixture
def region_clinical_case(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'region-clinical.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    ma_benh_nhan, study_id, ma_anh, ma_du_doan, ma_ban_xem_xet = [str(uuid.uuid4()) for _ in range(5)]
    mat_na = np.zeros((512, 512), dtype=np.uint8)
    cv2.rectangle(mat_na, (10, 20), (40, 50), 1, -1)
    cv2.rectangle(mat_na, (200, 300), (220, 320), 1, -1)
    rle = InferenceEngine.mask_to_rle(mat_na)
    with Session(engine) as db:
        db.add(UserModel(id="test-doctor", username="doctor", full_name="Test Doctor", role="DOCTOR"))
        db.add(PatientModel(id=ma_benh_nhan, anonymized_pid="SYNTHETIC-REGION-CLINICAL"))
        db.add(StudyModel(id=study_id, patient_id=ma_benh_nhan, study_date="2026-10-28", assignee_id="test-doctor"))
        db.add(
            ImageModel(
                id=ma_anh,
                study_id=study_id,
                filename="synthetic.png",
                raw_path="unused.png",
                laterality="L",
                width=512,
                height=512,
                pixel_spacing_mm=0.1,
                calibration_source="MANUAL",
            )
        )
        db.add(PredictionModel(id=ma_du_doan, image_id=ma_anh, raw_mask_rle=rle, measurements={}))
        db.add(
            ReviewModel(
                id=ma_ban_xem_xet,
                image_id=ma_anh,
                prediction_id=ma_du_doan,
                doctor_action="ACCEPTED_RAW",
                verified_mask_rle=rle,
            )
        )
        db.commit()

    def temporary_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[lay_db] = temporary_db
    try:
        with TestClient(app) as client:
            yield client, engine, study_id, ma_anh, ma_ban_xem_xet
    finally:
        app.dependency_overrides.pop(lay_db, None)
        engine.dispose()


def xac_nhan_danh_sach_vung(client, quyen_giu_ca_benh_dang_hoat_dong, ma_ca_chup, ma_anh, ma_ban_xem_xet):
    review_base = f"/api/cases/{ma_ca_chup}/images/{ma_anh}/reviews/{ma_ban_xem_xet}"
    candidates = client.get(review_base + "/region-candidates")
    assert candidates.status_code == 200, candidates.text
    data = candidates.json()
    lease = quyen_giu_ca_benh_dang_hoat_dong(client, ma_ca_chup)
    phan_hoi = client.post(
        review_base + "/region-assignments",
        json={
            "request_id": str(uuid.uuid4()),
            "expected_revision": 0,
            "mask_sha256": data["mask_sha256"],
            "confirmed": True,
            "assignments": [{"component_index": item["component_index"]} for item in data["components"]],
            **lease,
        },
    )
    assert phan_hoi.status_code == 200, phan_hoi.text
    assignments = client.get(f"/api/cases/{ma_ca_chup}/images/{ma_anh}/region-assignments")
    assert assignments.status_code == 200, assignments.text
    snapshot = assignments.json()["assignment"]
    assert snapshot["assignment_request_id"] == phan_hoi.json()["assignment_request_id"]
    first = snapshot["assignments"][0]
    return data, snapshot, first, lease


def duong_dan_phep_do(ma_ca_chup, ma_anh, ma_vung):
    return f"/api/cases/{ma_ca_chup}/images/{ma_anh}/regions/{ma_vung}/calipers"


def region_query(snapshot, ma_ban_xem_xet):
    return {
        "assignment_request_id": snapshot["assignment_request_id"],
        "review_id": ma_ban_xem_xet,
        "mask_sha256": snapshot["mask_sha256"],
    }


def tao_caliper(snapshot, ma_ban_xem_xet, ma_vung, lease, *, revision, points, label="D1", ma_yeu_cau=None):
    return {
        "request_id": ma_yeu_cau or str(uuid.uuid4()),
        "expected_revision": revision,
        "assignment_request_id": snapshot["assignment_request_id"],
        "review_id": ma_ban_xem_xet,
        "region_id": ma_vung,
        "mask_sha256": snapshot["mask_sha256"],
        "label": label,
        "points": points,
        "coordinate_space": "decoded-source-image",
        **lease,
    }


def test_region_write_rejects_assignment_changed_after_context_read(
    region_clinical_case,
    active_case_lease,
    monkeypatch,
):
    from backend.services import region_clinical_service

    client, engine, study_id, ma_anh, ma_ban_xem_xet = region_clinical_case
    _candidates, snapshot, vung, lease = xac_nhan_danh_sach_vung(
        client,
        active_case_lease,
        study_id,
        ma_anh,
        ma_ban_xem_xet,
    )
    original_require_lease = region_clinical_service.yeu_cau_quyen_giu_ca_benh_dang_hoat_dong
    changed = False

    def change_assignment_after_context(db, *args, **kwargs):
        nonlocal changed
        if not changed:
            changed = True
            with Session(engine) as competing_db:
                prior = competing_db.get(RegionAssignmentBatchModel, snapshot["assignment_request_id"])
                study = competing_db.get(StudyModel, study_id)
                next_request_id = str(uuid.uuid4())
                next_revision = study.review_revision + 1
                next_snapshot = dict(prior.response_json)
                next_assignments = [dict(item) for item in next_snapshot["assignments"]]
                next_assignments[0]["region_id"] = str(uuid.uuid4())
                next_snapshot.update(
                    assignment_request_id=next_request_id,
                    review_revision=next_revision,
                    assignments=next_assignments,
                )
                competing_db.add(
                    RegionAssignmentBatchModel(
                        request_id=next_request_id,
                        study_id=study_id,
                        image_id=ma_anh,
                        review_id=ma_ban_xem_xet,
                        actor_id="test-doctor",
                        request_hash="f" * 64,
                        review_revision=next_revision,
                        response_json=next_snapshot,
                    )
                )
                study.review_revision = next_revision
                competing_db.commit()
        return original_require_lease(db, *args, **kwargs)

    monkeypatch.setattr(
        region_clinical_service, "yeu_cau_quyen_giu_ca_benh_dang_hoat_dong", change_assignment_after_context
    )
    phan_hoi = client.post(
        duong_dan_phep_do(study_id, ma_anh, vung["region_id"]),
        json=tao_caliper(
            snapshot,
            ma_ban_xem_xet,
            vung["region_id"],
            lease,
            revision=0,
            points=[[12, 22], [38, 22]],
        ),
    )
    action_type = "SAVE"
    assert changed is True
    assert phan_hoi.status_code == 409, phan_hoi.text
    with Session(engine) as db:
        assert db.query(RegionCaliperEventModel).count() == 0
        assert db.query(RegionCDSSAssessmentModel).count() == 0
        assert db.query(AuditLogModel).filter_by(action_type=action_type).count() == 0


@pytest.mark.parametrize("advance_study_revision", [True, False])
def test_region_write_rechecks_context_after_waiting_for_sqlite_writer(
    region_clinical_case,
    active_case_lease,
    advance_study_revision,
):
    from concurrent.futures import ThreadPoolExecutor, TimeoutError
    from threading import Event

    from sqlalchemy import event

    client, engine, study_id, ma_anh, ma_ban_xem_xet = region_clinical_case
    _candidates, snapshot, vung, lease = xac_nhan_danh_sach_vung(
        client,
        active_case_lease,
        study_id,
        ma_anh,
        ma_ban_xem_xet,
    )
    # Readers see the old committed assignment while another connection owns
    # SQLite's writer lock. This is the production WAL interleaving.
    with engine.connect() as connection:
        assert connection.exec_driver_sql("PRAGMA journal_mode=WAL").scalar() == "wal"
    study_lock_started = Event()

    def observe_study_write(conn, cursor, statement, parameters, context, executemany):
        if statement.lower().startswith("update studies "):
            study_lock_started.set()

    duong_dan = duong_dan_phep_do(study_id, ma_anh, vung["region_id"])
    payload = tao_caliper(
        snapshot,
        ma_ban_xem_xet,
        vung["region_id"],
        lease,
        revision=0,
        points=[[12, 22], [38, 22]],
    )
    with Session(engine) as competing_db:
        study = competing_db.get(StudyModel, study_id)
        next_revision = study.review_revision + 1
        next_request_id = str(uuid.uuid4())
        next_snapshot = {
            **snapshot,
            "assignment_request_id": next_request_id,
            "review_revision": next_revision,
        }
        competing_db.add(
            RegionAssignmentBatchModel(
                request_id=next_request_id,
                study_id=study_id,
                image_id=ma_anh,
                review_id=ma_ban_xem_xet,
                actor_id="test-doctor",
                request_hash="e" * 64,
                review_revision=next_revision,
                response_json=next_snapshot,
            )
        )
        if advance_study_revision:
            study.review_revision = next_revision
        # Flush without committing: the request must read the old context and
        # block on the shared study lock before rechecking its current revision.
        competing_db.flush()
        event.listen(engine, "before_cursor_execute", observe_study_write)
        try:
            with ThreadPoolExecutor(max_workers=1) as pool:
                pending = pool.submit(client.post, duong_dan, json=payload)
                try:
                    assert study_lock_started.wait(5), "Request did not reach the shared study write lock"
                    with pytest.raises(TimeoutError):
                        pending.result(timeout=0.1)
                    competing_db.commit()
                    phan_hoi = pending.result(timeout=10)
                finally:
                    # Release the lock even if a synchronization assertion fails.
                    competing_db.rollback()
        finally:
            event.remove(engine, "before_cursor_execute", observe_study_write)

    assert phan_hoi.status_code == 409, phan_hoi.text
    with Session(engine) as db:
        assert db.get(RegionAssignmentBatchModel, next_request_id) is not None
        assert db.query(RegionCaliperEventModel).count() == 0
        assert db.query(RegionCDSSAssessmentModel).count() == 0
        assert (
            db.query(AuditLogModel)
            .filter(
                AuditLogModel.entity_name.in_(["region_caliper", "region_cdss_assessment"]),
            )
            .count()
            == 0
        )


def test_caliper_is_region_bound_source_coordinate_calibrated_and_reloadable(
    region_clinical_case,
    active_case_lease,
):
    client, _engine, study_id, ma_anh, ma_ban_xem_xet = region_clinical_case
    candidates, snapshot, vung, lease = xac_nhan_danh_sach_vung(
        client,
        active_case_lease,
        study_id,
        ma_anh,
        ma_ban_xem_xet,
    )
    base = duong_dan_phep_do(study_id, ma_anh, vung["region_id"])
    query = region_query(snapshot, ma_ban_xem_xet)
    payload = tao_caliper(
        snapshot,
        ma_ban_xem_xet,
        vung["region_id"],
        lease,
        revision=0,
        points=[[10, 20], [40, 20]],
    )

    saved = client.post(base, json=payload)
    assert saved.status_code == 200, saved.text
    event = saved.json()
    assert event["coordinate_space"] == "decoded-source-image"
    assert event["points"] == [[10.0, 20.0], [40.0, 20.0]]
    assert event["diameter_px"] == 30
    assert event["diameter_mm"] == 3
    assert event["calibration_source"] == "MANUAL"
    assert event["current"] is True
    assert event["usable_for_cdss"] is True

    replay = client.post(base, json=payload)
    assert replay.status_code == 200
    assert replay.json()["request_id"] == event["request_id"]
    assert replay.json()["diameter_mm"] == 3

    loaded = client.get(base, params=query)
    assert loaded.status_code == 200, loaded.text
    assert loaded.json()["measurements"]["D1"]["request_id"] == event["request_id"]
    assert len(loaded.json()["history"]) == 1

    tampered = tao_caliper(
        snapshot,
        ma_ban_xem_xet,
        vung["region_id"],
        lease,
        revision=1,
        points=[[200, 300], [220, 300]],
    )
    outside_region = client.post(base, json=tampered)
    assert outside_region.status_code == 422
    assert "đúng vùng" in outside_region.json()["detail"]


def test_region_caliper_maps_nonsquare_source_points_to_letterbox_region(
    region_clinical_case,
    active_case_lease,
):
    client, engine, study_id, ma_anh, ma_ban_xem_xet = region_clinical_case
    candidates, snapshot, _first_region, lease = xac_nhan_danh_sach_vung(
        client,
        active_case_lease,
        study_id,
        ma_anh,
        ma_ban_xem_xet,
    )
    with Session(engine) as db:
        anh = db.get(ImageModel, ma_anh)
        anh.width = 640
        anh.height = 480
        db.commit()

    target_component = next(
        component for component in candidates["components"] if component["bounding_box_xywh"][:2] == [200, 300]
    )
    vung = next(
        assignment
        for assignment in snapshot["assignments"]
        if assignment["component_index"] == target_component["component_index"]
    )

    # Source pixels [250, 307.5] → [275, 307.5] map to model pixels
    # [200, 310] → [220, 310] in the 512×512 letterboxed review mask.
    payload = tao_caliper(
        snapshot,
        ma_ban_xem_xet,
        vung["region_id"],
        lease,
        revision=0,
        points=[[250, 307.5], [275, 307.5]],
    )
    phan_hoi = client.post(
        duong_dan_phep_do(study_id, ma_anh, vung["region_id"]),
        json=payload,
    )

    assert phan_hoi.status_code == 200, phan_hoi.text
    event = phan_hoi.json()
    assert event["coordinate_space"] == "decoded-source-image"
    assert event["points"] == [[250.0, 307.5], [275.0, 307.5]]
    assert event["diameter_px"] == 25
    assert event["diameter_mm"] == 2.5
    assert event["region_id"] == vung["region_id"]
    assert event["current"] is True
    assert event["usable_for_cdss"] is True


def test_two_disjoint_components_keep_independent_region_calipers(
    region_clinical_case,
    active_case_lease,
):
    client, _engine, study_id, ma_anh, ma_ban_xem_xet = region_clinical_case
    candidates, snapshot, _first_region, lease = xac_nhan_danh_sach_vung(
        client,
        active_case_lease,
        study_id,
        ma_anh,
        ma_ban_xem_xet,
    )
    assert len(candidates["components"]) == 2
    assert len(snapshot["assignments"]) == 2
    assert len({row["region_id"] for row in snapshot["assignments"]}) == 2

    components_by_location = {
        tuple(component["bounding_box_xywh"][:2]): component for component in candidates["components"]
    }
    assignments_by_component = {row["component_index"]: row for row in snapshot["assignments"]}
    danh_sach_ca_benh = [
        ((10, 20), [[10, 25], [40, 25]], 30),
        ((200, 300), [[200, 310], [220, 310]], 20),
    ]
    saved_events = []
    for location, points, expected_diameter_px in danh_sach_ca_benh:
        component = components_by_location[location]
        vung = assignments_by_component[component["component_index"]]
        duong_dan = duong_dan_phep_do(study_id, ma_anh, vung["region_id"])
        phan_hoi = client.post(
            duong_dan,
            json=tao_caliper(
                snapshot,
                ma_ban_xem_xet,
                vung["region_id"],
                lease,
                revision=0,
                points=points,
            ),
        )
        assert phan_hoi.status_code == 200, phan_hoi.text
        event = phan_hoi.json()
        assert event["region_id"] == vung["region_id"]
        assert event["diameter_px"] == expected_diameter_px
        assert event["diameter_mm"] == expected_diameter_px * 0.1
        saved_events.append((duong_dan, vung, event))

    for duong_dan, vung, event in saved_events:
        loaded = client.get(duong_dan, params=region_query(snapshot, ma_ban_xem_xet))
        assert loaded.status_code == 200, loaded.text
        current_d1 = loaded.json()["measurements"]["D1"]
        assert current_d1["region_id"] == vung["region_id"]
        assert current_d1["request_id"] == event["request_id"]
        assert current_d1["diameter_mm"] == event["diameter_mm"]


def test_d1_d2_calipers_keep_independent_revisions_and_history(
    region_clinical_case,
    active_case_lease,
):
    client, _engine, study_id, ma_anh, ma_ban_xem_xet = region_clinical_case
    _candidates, snapshot, vung, lease = xac_nhan_danh_sach_vung(
        client,
        active_case_lease,
        study_id,
        ma_anh,
        ma_ban_xem_xet,
    )
    base = duong_dan_phep_do(study_id, ma_anh, vung["region_id"])
    query = region_query(snapshot, ma_ban_xem_xet)

    d1_payload = tao_caliper(
        snapshot,
        ma_ban_xem_xet,
        vung["region_id"],
        lease,
        revision=0,
        points=[[10, 20], [40, 20]],
        label="D1",
    )
    d2_payload = tao_caliper(
        snapshot,
        ma_ban_xem_xet,
        vung["region_id"],
        lease,
        revision=0,
        points=[[25, 20], [25, 50]],
        label="D2",
    )
    d1 = client.post(base, json=d1_payload)
    d2 = client.post(base, json=d2_payload)
    assert d1.status_code == d2.status_code == 200, (d1.text, d2.text)
    d1_event = d1.json()
    d2_event = d2.json()
    assert d1_event["measurement_revision"] == d2_event["measurement_revision"] == 1
    assert d1_event["diameter_px"] == d2_event["diameter_px"] == 30
    assert d1_event["diameter_mm"] == d2_event["diameter_mm"] == 3

    d1_updated = client.post(
        base,
        json=tao_caliper(
            snapshot,
            ma_ban_xem_xet,
            vung["region_id"],
            lease,
            revision=1,
            points=[[10, 21], [30, 21]],
            label="D1",
        ),
    )
    assert d1_updated.status_code == 200, d1_updated.text
    d1_updated_event = d1_updated.json()
    assert d1_updated_event["measurement_revision"] == 2
    assert d1_updated_event["diameter_px"] == 20

    reloaded = client.get(base, params=query)
    assert reloaded.status_code == 200, reloaded.text
    danh_sach_phep_do = reloaded.json()["measurements"]
    assert danh_sach_phep_do["D1"]["request_id"] == d1_updated_event["request_id"]
    assert danh_sach_phep_do["D1"]["measurement_revision"] == 2
    assert danh_sach_phep_do["D2"]["request_id"] == d2_event["request_id"]
    assert danh_sach_phep_do["D2"]["measurement_revision"] == 1
    lich_su = reloaded.json()["history"]
    assert len(lich_su) == 3
    assert {event["label"] for event in lich_su} == {"D1", "D2"}
    assert sum(event["current"] for event in lich_su if event["label"] == "D1") == 1
    assert sum(event["current"] for event in lich_su if event["label"] == "D2") == 1
    replayed_old_d1 = client.post(base, json=d1_payload)
    assert replayed_old_d1.status_code == 200, replayed_old_d1.text
    assert replayed_old_d1.json()["request_id"] == d1_event["request_id"]
    assert replayed_old_d1.json()["current"] is False
    assert replayed_old_d1.json()["usable_for_cdss"] is False


def test_latest_d2_is_not_hidden_by_a_capped_d1_history(
    region_clinical_case,
    active_case_lease,
):
    client, engine, study_id, ma_anh, ma_ban_xem_xet = region_clinical_case
    _candidates, snapshot, vung, lease = xac_nhan_danh_sach_vung(
        client,
        active_case_lease,
        study_id,
        ma_anh,
        ma_ban_xem_xet,
    )
    base = duong_dan_phep_do(study_id, ma_anh, vung["region_id"])
    query = region_query(snapshot, ma_ban_xem_xet)
    d1 = client.post(
        base,
        json=tao_caliper(
            snapshot,
            ma_ban_xem_xet,
            vung["region_id"],
            lease,
            revision=0,
            points=[[10, 20], [40, 20]],
            label="D1",
        ),
    )
    d2 = client.post(
        base,
        json=tao_caliper(
            snapshot,
            ma_ban_xem_xet,
            vung["region_id"],
            lease,
            revision=0,
            points=[[25, 20], [25, 50]],
            label="D2",
        ),
    )
    assert d1.status_code == d2.status_code == 200, (d1.text, d2.text)

    with Session(engine) as db:
        original = db.get(RegionCaliperEventModel, d1.json()["request_id"])
        for revision in range(2, 102):
            db.add(
                RegionCaliperEventModel(
                    request_id=str(uuid.uuid4()),
                    assignment_request_id=original.assignment_request_id,
                    study_id=original.study_id,
                    image_id=original.image_id,
                    review_id=original.review_id,
                    region_id=original.region_id,
                    review_revision=original.review_revision,
                    mask_sha256=original.mask_sha256,
                    label="D1",
                    measurement_revision=revision,
                    coordinate_space=original.coordinate_space,
                    points_json=original.points_json,
                    source_width=original.source_width,
                    source_height=original.source_height,
                    diameter_px=original.diameter_px,
                    diameter_mm=original.diameter_mm,
                    pixel_spacing_mm=original.pixel_spacing_mm,
                    calibration_source=original.calibration_source,
                    calibration_hash=original.calibration_hash,
                    actor_id=original.actor_id,
                    request_hash=hashlib.sha256(str(revision).encode()).hexdigest(),
                )
            )
        db.commit()

    reloaded = client.get(base, params=query)
    assert reloaded.status_code == 200, reloaded.text
    body = reloaded.json()
    assert body["measurements"]["D1"]["measurement_revision"] == 101
    assert body["measurements"]["D2"]["request_id"] == d2.json()["request_id"]
    assert body["measurements"]["D2"]["measurement_revision"] == 1
    assert body["history_truncated"] is True
    assert body["history_has_more"] is True
    assert len(body["history"]) == 100
    assert body["history_next_cursor"]

    next_page = client.get(base, params={**query, "cursor": body["history_next_cursor"]})
    assert next_page.status_code == 200, next_page.text
    next_body = next_page.json()
    assert next_body["history_has_more"] is False
    assert next_body["history_next_cursor"] is None
    assert {event["request_id"] for event in next_body["history"]} == {
        d1.json()["request_id"],
        d2.json()["request_id"],
    }
    assert len({event["request_id"] for event in body["history"] + next_body["history"]}) == 102
    assert client.get(base, params={**query, "limit": 101}).status_code == 422
    assert client.get(base, params={**query, "cursor": "not-a-cursor"}).status_code == 422


def test_retiring_region_keeps_caliper_history_but_blocks_current_use(
    region_clinical_case,
    active_case_lease,
):
    client, _engine, study_id, ma_anh, ma_ban_xem_xet = region_clinical_case
    candidates, snapshot, vung, lease = xac_nhan_danh_sach_vung(
        client,
        active_case_lease,
        study_id,
        ma_anh,
        ma_ban_xem_xet,
    )
    caliper_path = duong_dan_phep_do(study_id, ma_anh, vung["region_id"])
    saved = client.post(
        caliper_path,
        json=tao_caliper(snapshot, ma_ban_xem_xet, vung["region_id"], lease, revision=0, points=[[10, 20], [40, 20]]),
    )
    assert saved.status_code == 200, saved.text

    assignments = [
        {
            "component_index": row["component_index"],
            **({"previous_region_id": row["region_id"]} if row["region_id"] != vung["region_id"] else {}),
        }
        for row in snapshot["assignments"]
    ]
    rotated = client.post(
        f"/api/cases/{study_id}/images/{ma_anh}/reviews/{ma_ban_xem_xet}/region-assignments",
        json={
            "request_id": str(uuid.uuid4()),
            "expected_revision": snapshot["review_revision"],
            "mask_sha256": candidates["mask_sha256"],
            "confirmed": True,
            "assignments": assignments,
            "retired_region_ids": [vung["region_id"]],
            **lease,
        },
    )
    assert rotated.status_code == 200, rotated.text
    assert vung["region_id"] not in {row["region_id"] for row in rotated.json()["assignments"]}

    historical = client.get(caliper_path, params=region_query(snapshot, ma_ban_xem_xet))
    assert historical.status_code == 200, historical.text
    assert historical.json()["current"] is False
    assert historical.json()["measurements"]["D1"]["current"] is False
    assert historical.json()["measurements"]["D1"]["request_id"] == saved.json()["request_id"]

    current_query = {
        **region_query(snapshot, ma_ban_xem_xet),
        "assignment_request_id": rotated.json()["assignment_request_id"],
    }
    missing_region = client.get(caliper_path, params=current_query)
    assert missing_region.status_code == 404
    stale_write = tao_caliper(
        snapshot,
        ma_ban_xem_xet,
        vung["region_id"],
        lease,
        revision=1,
        points=[[11, 20], [39, 20]],
    )
    assert client.post(caliper_path, json=stale_write).status_code == 409


def test_unverified_calibration_never_produces_mm_and_new_review_stales_region(
    region_clinical_case,
    active_case_lease,
):
    client, engine, study_id, ma_anh, ma_ban_xem_xet = region_clinical_case
    _candidates, snapshot, vung, lease = xac_nhan_danh_sach_vung(
        client,
        active_case_lease,
        study_id,
        ma_anh,
        ma_ban_xem_xet,
    )
    with Session(engine) as db:
        anh = db.get(ImageModel, ma_anh)
        anh.calibration_source = "UNKNOWN"
        db.commit()
    base = duong_dan_phep_do(study_id, ma_anh, vung["region_id"])
    payload = tao_caliper(snapshot, ma_ban_xem_xet, vung["region_id"], lease, revision=0, points=[[10, 20], [40, 20]])
    saved = client.post(base, json=payload)
    assert saved.status_code == 200, saved.text
    assert saved.json()["diameter_px"] == 30
    assert saved.json()["diameter_mm"] is None
    assert saved.json()["usable_for_cdss"] is False

    with Session(engine) as db:
        db.add(
            ReviewModel(
                id=str(uuid.uuid4()),
                image_id=ma_anh,
                prediction_id=None,
                doctor_action="MODIFIED",
                verified_mask_rle=InferenceEngine.mask_to_rle(
                    InferenceEngine.rle_to_mask(db.get(ReviewModel, ma_ban_xem_xet).verified_mask_rle)
                ),
            )
        )
        db.commit()
    stale_get = client.get(base, params=region_query(snapshot, ma_ban_xem_xet))
    assert stale_get.status_code == 200, stale_get.text
    assert stale_get.json()["current"] is False
    assert stale_get.json()["measurements"]["D1"]["current"] is False
    changed = tao_caliper(snapshot, ma_ban_xem_xet, vung["region_id"], lease, revision=1, points=[[11, 20], [39, 20]])
    stale_write = client.post(base, json=changed)
    assert stale_write.status_code == 409


def test_caliper_commit_acknowledgement_loss_returns_complete_current_event(
    region_clinical_case,
    active_case_lease,
    monkeypatch,
):
    from sqlalchemy.exc import IntegrityError

    client, _engine, study_id, ma_anh, ma_ban_xem_xet = region_clinical_case
    _candidates, snapshot, vung, lease = xac_nhan_danh_sach_vung(
        client,
        active_case_lease,
        study_id,
        ma_anh,
        ma_ban_xem_xet,
    )
    duong_dan = duong_dan_phep_do(study_id, ma_anh, vung["region_id"])
    payload = tao_caliper(snapshot, ma_ban_xem_xet, vung["region_id"], lease, revision=0, points=[[10, 20], [40, 20]])
    original_commit = Session.commit
    injected = False

    def commit_then_lose_acknowledgement(db):
        nonlocal injected
        is_target_caliper = any(
            isinstance(row, RegionCaliperEventModel) and row.request_id == payload["request_id"] for row in db.new
        )
        original_commit(db)
        if is_target_caliper and not injected:
            injected = True
            raise IntegrityError("simulated commit acknowledgement loss", {}, RuntimeError("connection reset"))

    monkeypatch.setattr(Session, "commit", commit_then_lose_acknowledgement)
    phan_hoi = client.post(duong_dan, json=payload)

    assert injected is True
    assert phan_hoi.status_code == 200, phan_hoi.text
    event = phan_hoi.json()
    assert event["request_id"] == payload["request_id"]
    assert event["label"] == "D1"
    assert event["current"] is True
    assert event["calibration_current"] is True
    assert event["usable_for_cdss"] is True
    assert event["diameter_mm"] == 3


def test_caliper_save_response_is_stale_if_newer_revision_commits_before_response(
    region_clinical_case,
    active_case_lease,
    monkeypatch,
):
    client, engine, study_id, ma_anh, ma_ban_xem_xet = region_clinical_case
    _candidates, snapshot, vung, lease = xac_nhan_danh_sach_vung(
        client,
        active_case_lease,
        study_id,
        ma_anh,
        ma_ban_xem_xet,
    )
    duong_dan = duong_dan_phep_do(study_id, ma_anh, vung["region_id"])
    payload = tao_caliper(snapshot, ma_ban_xem_xet, vung["region_id"], lease, revision=0, points=[[10, 20], [40, 20]])
    original_commit = Session.commit
    injected = False

    def commit_then_supersede_response(db):
        nonlocal injected
        target = next(
            (
                row
                for row in db.new
                if isinstance(row, RegionCaliperEventModel) and row.request_id == payload["request_id"]
            ),
            None,
        )
        original_commit(db)
        if target is None or injected:
            return

        injected = True
        with Session(engine) as competing_db:
            competing_db.add(
                RegionCaliperEventModel(
                    request_id=str(uuid.uuid4()),
                    assignment_request_id=target.assignment_request_id,
                    study_id=target.study_id,
                    image_id=target.image_id,
                    review_id=target.review_id,
                    region_id=target.region_id,
                    review_revision=target.review_revision,
                    mask_sha256=target.mask_sha256,
                    label=target.label,
                    measurement_revision=target.measurement_revision + 1,
                    coordinate_space=target.coordinate_space,
                    points_json=[[10.0, 21.0], [40.0, 21.0]],
                    source_width=target.source_width,
                    source_height=target.source_height,
                    diameter_px=target.diameter_px,
                    diameter_mm=target.diameter_mm,
                    pixel_spacing_mm=target.pixel_spacing_mm,
                    calibration_source=target.calibration_source,
                    calibration_hash=target.calibration_hash,
                    actor_id=target.actor_id,
                    request_hash="f" * 64,
                )
            )
            original_commit(competing_db)

    monkeypatch.setattr(Session, "commit", commit_then_supersede_response)
    phan_hoi = client.post(duong_dan, json=payload)

    assert injected is True
    assert phan_hoi.status_code == 200, phan_hoi.text
    event = phan_hoi.json()
    assert event["measurement_revision"] == 1
    assert event["current"] is False
    assert event["usable_for_cdss"] is False
    latest = client.get(duong_dan, params=region_query(snapshot, ma_ban_xem_xet)).json()["measurements"]["D1"]
    assert latest["measurement_revision"] == 2


def test_caliper_ack_is_stale_when_review_changes_before_response(
    region_clinical_case,
    active_case_lease,
    monkeypatch,
):
    client, engine, study_id, ma_anh, ma_ban_xem_xet = region_clinical_case
    _candidates, snapshot, vung, lease = xac_nhan_danh_sach_vung(
        client,
        active_case_lease,
        study_id,
        ma_anh,
        ma_ban_xem_xet,
    )
    duong_dan = duong_dan_phep_do(study_id, ma_anh, vung["region_id"])
    payload = tao_caliper(snapshot, ma_ban_xem_xet, vung["region_id"], lease, revision=0, points=[[10, 20], [40, 20]])
    original_commit = Session.commit
    injected = False

    def commit_then_save_new_review(db):
        nonlocal injected
        target = any(
            isinstance(row, RegionCaliperEventModel) and row.request_id == payload["request_id"] for row in db.new
        )
        original_commit(db)
        if target and not injected:
            injected = True
            with Session(engine) as competing_db:
                previous = competing_db.get(ReviewModel, ma_ban_xem_xet)
                competing_db.add(
                    ReviewModel(
                        id=str(uuid.uuid4()),
                        image_id=ma_anh,
                        prediction_id=previous.prediction_id,
                        doctor_id="test-doctor",
                        doctor_action="MODIFIED",
                        verified_mask_rle=previous.verified_mask_rle,
                        created_at=datetime(2100, 1, 1),
                    )
                )
                original_commit(competing_db)

    monkeypatch.setattr(Session, "commit", commit_then_save_new_review)
    phan_hoi = client.post(duong_dan, json=payload)

    assert injected is True
    assert phan_hoi.status_code == 200, phan_hoi.text
    assert phan_hoi.json()["current"] is False
    assert phan_hoi.json()["usable_for_cdss"] is False
    assert phan_hoi.json()["stale_reason"]


def test_concurrent_identical_caliper_request_is_idempotent_and_revision_conflict_is_safe(
    region_clinical_case,
    active_case_lease,
):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    client, _engine, study_id, ma_anh, ma_ban_xem_xet = region_clinical_case
    _candidates, snapshot, vung, lease = xac_nhan_danh_sach_vung(
        client,
        active_case_lease,
        study_id,
        ma_anh,
        ma_ban_xem_xet,
    )
    duong_dan = duong_dan_phep_do(study_id, ma_anh, vung["region_id"])
    payload = tao_caliper(snapshot, ma_ban_xem_xet, vung["region_id"], lease, revision=0, points=[[10, 20], [40, 20]])
    barrier = Barrier(2)

    def send_identical(_):
        barrier.wait(timeout=10)
        return client.post(duong_dan, json=payload)

    with ThreadPoolExecutor(max_workers=2) as pool:
        first, second = list(pool.map(send_identical, range(2)))
    assert first.status_code == second.status_code == 200, (first.text, second.text)
    assert first.json()["request_id"] == second.json()["request_id"] == payload["request_id"]
    for response in (first, second):
        assert response.json()["current"] is True
        assert response.json()["calibration_current"] is True
        assert response.json()["usable_for_cdss"] is True

    race_barrier = Barrier(2)

    def send_competing(request_id, points):
        competing = tao_caliper(
            snapshot, ma_ban_xem_xet, vung["region_id"], lease, revision=1, points=points, ma_yeu_cau=request_id
        )
        race_barrier.wait(timeout=10)
        return client.post(duong_dan, json=competing)

    with ThreadPoolExecutor(max_workers=2) as pool:
        competing_responses = list(
            pool.map(
                lambda values: send_competing(*values),
                [(str(uuid.uuid4()), [[10, 21], [40, 21]]), (str(uuid.uuid4()), [[10, 22], [40, 22]])],
            )
        )
    assert sorted(response.status_code for response in competing_responses) == [200, 409]


def test_region_writes_fail_closed_without_lease_or_on_unconfirmed_descriptors(
    region_clinical_case,
    active_case_lease,
):
    from backend.app.routers.auth import get_current_user

    client, _engine, study_id, ma_anh, ma_ban_xem_xet = region_clinical_case
    _candidates, snapshot, vung, lease = xac_nhan_danh_sach_vung(
        client,
        active_case_lease,
        study_id,
        ma_anh,
        ma_ban_xem_xet,
    )
    caliper_payload = tao_caliper(
        snapshot,
        ma_ban_xem_xet,
        vung["region_id"],
        lease,
        revision=0,
        points=[[10, 20], [40, 20]],
    )
    no_lease = {key: value for key, value in caliper_payload.items() if key not in {"lease_token", "page_instance_id"}}
    assert client.post(duong_dan_phep_do(study_id, ma_anh, vung["region_id"]), json=no_lease).status_code == 422

    original = app.dependency_overrides[get_current_user]
    app.dependency_overrides[get_current_user] = lambda: UserModel(id="tech", username="tech", role="TECHNICIAN")
    try:
        assert (
            client.post(duong_dan_phep_do(study_id, ma_anh, vung["region_id"]), json=caliper_payload).status_code == 403
        )
    finally:
        app.dependency_overrides[get_current_user] = original


def test_region_caliper_huge_integer_coordinate_returns_validation_error_not_server_error(
    region_clinical_case,
    active_case_lease,
):
    client, _engine, study_id, ma_anh, ma_ban_xem_xet = region_clinical_case
    _candidates, snapshot, vung, lease = xac_nhan_danh_sach_vung(
        client,
        active_case_lease,
        study_id,
        ma_anh,
        ma_ban_xem_xet,
    )
    payload = tao_caliper(
        snapshot,
        ma_ban_xem_xet,
        vung["region_id"],
        lease,
        revision=0,
        points=[[10, 20], [10**400, 20]],
    )

    with TestClient(app, raise_server_exceptions=False) as safe_client:
        phan_hoi = safe_client.post(
            duong_dan_phep_do(study_id, ma_anh, vung["region_id"]),
            json=payload,
        )

    assert phan_hoi.status_code == 422, phan_hoi.text
