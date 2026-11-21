"""Authorization tests for the configured dual-role administrator."""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.app.security import require_admin, require_case_reader, require_clinical
from backend.db.database import (
    AuditLogModel,
    Base,
    FacilityModel,
    UserModel,
    UserRoleGrantModel,
)
from backend.schemas.schemas import UserProfile
from backend.services.correction_access import require_case_edit_access, yeu_cau_truy_cap_doc_ca_benh
from backend.services.facility_service import is_global_admin, kiem_tra_truy_cap_co_so
from backend.services.user_roles import roles_for


@pytest.fixture
def role_engine():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    facility_a_id = "FAC-ROLE-A"
    facility_b_id = "FAC-ROLE-B"
    dual_admin_id = str(uuid.uuid4())
    scoped_doctor_id = str(uuid.uuid4())
    unknown_role_id = str(uuid.uuid4())

    with Session(engine) as db:
        db.add_all(
            [
                FacilityModel(id=facility_a_id, facility_code="ROLE-A", name="Facility A", is_active=True),
                FacilityModel(id=facility_b_id, facility_code="ROLE-B", name="Facility B", is_active=True),
                UserModel(
                    id=dual_admin_id,
                    username="dual-admin",
                    full_name="Dual Role Administrator",
                    role="ADMIN",
                    is_global_admin=True,
                    facility_id=None,
                    is_active=True,
                ),
                UserModel(
                    id=scoped_doctor_id,
                    username="scoped-doctor",
                    full_name="Scoped Doctor",
                    role="DOCTOR",
                    facility_id=facility_a_id,
                    is_active=True,
                ),
                UserModel(
                    id=unknown_role_id,
                    username="unknown-role",
                    full_name="Unmapped Role",
                    role="BS",
                    facility_id=facility_a_id,
                    is_active=True,
                ),
            ]
        )
        db.flush()
        db.add_all(
            [
                UserRoleGrantModel(user_id=dual_admin_id, role="ADMIN"),
                UserRoleGrantModel(user_id=dual_admin_id, role="DOCTOR"),
                UserRoleGrantModel(user_id=scoped_doctor_id, role="DOCTOR"),
            ]
        )
        db.commit()

    yield {
        "engine": engine,
        "facility_a_id": facility_a_id,
        "facility_b_id": facility_b_id,
        "dual_admin_id": dual_admin_id,
        "scoped_doctor_id": scoped_doctor_id,
        "unknown_role_id": unknown_role_id,
    }
    engine.dispose()


@pytest.mark.parametrize("workplace", [None, "FAC-ROLE-A"])
def test_dual_role_global_admin_and_scoped_doctor(role_engine, workplace):
    with Session(role_engine["engine"]) as db:
        admin = db.get(UserModel, role_engine["dual_admin_id"])
        admin.facility_id = workplace
        doctor = db.get(UserModel, role_engine["scoped_doctor_id"])
        unknown = db.get(UserModel, role_engine["unknown_role_id"])

        assert roles_for(admin) == ("ADMIN", "DOCTOR")
        assert require_admin(admin) is admin
        assert require_clinical(admin) is admin
        assert require_case_reader(admin) is admin
        assert is_global_admin(admin) is True
        kiem_tra_truy_cap_co_so(admin, role_engine["facility_a_id"])
        kiem_tra_truy_cap_co_so(admin, role_engine["facility_b_id"])

        assert require_clinical(doctor) is doctor
        kiem_tra_truy_cap_co_so(doctor, role_engine["facility_a_id"])
        with pytest.raises(HTTPException) as denied:
            kiem_tra_truy_cap_co_so(doctor, role_engine["facility_b_id"])
        assert denied.value.status_code == 403
        with pytest.raises(HTTPException) as not_admin:
            require_admin(doctor)
        assert not_admin.value.status_code == 403
        with pytest.raises(HTTPException) as not_clinical:
            require_clinical(unknown)
        assert not_clinical.value.status_code == 403

        profile = UserProfile.model_validate(admin, from_attributes=True)
        assert profile.roles == ["ADMIN", "DOCTOR"]


@pytest.mark.parametrize("workplace", [None, "FAC-ROLE-A"])
def test_audit_records_effective_role_and_global_scope(role_engine, workplace):
    with Session(role_engine["engine"]) as db:
        db.get(UserModel, role_engine["dual_admin_id"]).facility_id = workplace
        db.add_all(
            [
                AuditLogModel(
                    entity_name="settings",
                    entity_id="global",
                    action_type="ADMIN_UPDATE",
                    actor_id=role_engine["dual_admin_id"],
                    details={
                        "actor_role_grants": ["CLIENT_CONTROLLED"],
                        "actor_is_global_admin": False,
                        "actor_facility_context": "CLIENT_CONTROLLED",
                    },
                ),
                AuditLogModel(
                    entity_name="study",
                    entity_id="study-facility-a",
                    action_type="CLINICAL_REVIEW",
                    actor_id=role_engine["scoped_doctor_id"],
                    details={},
                ),
            ]
        )
        db.flush()
        logs = db.query(AuditLogModel).order_by(AuditLogModel.id).all()

        assert logs[0].details["actor_role_grants"] == ["ADMIN", "DOCTOR"]
        assert logs[0].details["actor_is_global_admin"] is True
        assert logs[0].details["actor_facility_context"] == "ALL"
        assert logs[1].details["actor_role_grants"] == ["DOCTOR"]
        assert logs[1].details["actor_is_global_admin"] is False
        assert logs[1].details["actor_facility_context"] == "FAC-ROLE-A"


def test_global_admin_dual_role_does_not_inherit_global_clinical_scope(role_engine):
    with Session(role_engine["engine"]) as db:
        admin = db.get(UserModel, role_engine["dual_admin_id"])
        study = SimpleNamespace(
            id="study-global-clinical-denied",
            facility_id=role_engine["facility_a_id"],
            assignee_id=None,
        )

        with pytest.raises(HTTPException) as denied:
            yeu_cau_truy_cap_doc_ca_benh(db, admin, study)
        assert denied.value.status_code == 404
        with pytest.raises(HTTPException) as denied:
            require_case_edit_access(db, admin, study)
        assert denied.value.status_code == 404


def test_doctor_cannot_read_or_edit_another_physicians_case(role_engine):
    with Session(role_engine["engine"]) as db:
        doctor = db.get(UserModel, role_engine["scoped_doctor_id"])
        study = SimpleNamespace(
            id="study-assigned-to-another-doctor",
            facility_id=role_engine["facility_a_id"],
            assignee_id="another-doctor-id",
        )

        with pytest.raises(HTTPException) as denied:
            yeu_cau_truy_cap_doc_ca_benh(db, doctor, study)
        assert denied.value.status_code == 404
        with pytest.raises(HTTPException) as denied:
            require_case_edit_access(db, doctor, study)
        assert denied.value.status_code == 404
