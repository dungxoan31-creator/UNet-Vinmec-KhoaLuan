"""Isolated runtime and test-only identities for endpoint behavior tests."""

import os
import tempfile
import uuid
from pathlib import Path

# Test fixtures must never be written into the application's default database.
_runtime = tempfile.TemporaryDirectory(prefix="ova-pytest-", ignore_cleanup_errors=True)
_goc_luc_chay = Path(_runtime.name).resolve()
_test_db_path = _goc_luc_chay / "tests.sqlite3"

# These values must override the caller's shell. DATABASE_URL takes precedence
# over APP_DB_PATH in backend.db.database, so setting only the latter does not
# isolate a run when the developer environment contains a persistent URL.
os.environ["APP_DB_PATH"] = str(_test_db_path)
os.environ["DATABASE_URL"] = f"sqlite:///{_test_db_path.as_posix()}"
os.environ["APP_DATA_DIR"] = str(_goc_luc_chay / "data")
os.environ["APP_BACKUP_DIR"] = str(_goc_luc_chay / "backups")
os.environ.setdefault("APP_PATIENT_PID_HMAC_SECRET", "test-only-patient-id-hmac-key-2026-10-21")
os.environ["APP_ADMIN_EMAIL"] = "test-admin@example.test"
# Legacy-schema fixtures are disposable, so startup may normalize them in place.

from sqlalchemy.engine import make_url

_test_url = make_url(os.environ["DATABASE_URL"])
_test_url_path = Path(_test_url.database or "").resolve()
_test_paths = (
    Path(os.environ["APP_DB_PATH"]).resolve(),
    _test_url_path,
    Path(os.environ["APP_DATA_DIR"]).resolve(),
    Path(os.environ["APP_DATA_DIR"]).resolve() / "uploads",
    Path(os.environ["APP_BACKUP_DIR"]).resolve(),
)
if _test_url.get_backend_name() != "sqlite" or _test_url_path != _test_db_path:
    raise RuntimeError("pytest requires an isolated SQLite database inside its disposable runtime")
if any(not path.is_relative_to(_goc_luc_chay) for path in _test_paths):
    raise RuntimeError("pytest database and storage targets must remain inside its disposable runtime")

import pytest
from sqlalchemy import event, text

from backend.db import database

_effective_test_url = make_url(database.DATABASE_URL)
if (
    database.engine.dialect.name != "sqlite"
    or Path(database.DB_PATH).resolve() != _test_db_path
    or Path(_effective_test_url.database or "").resolve() != _test_db_path
):
    raise RuntimeError("effective pytest database configuration escaped its disposable runtime")

from backend.app.main import app
from backend.app.routers.auth import get_current_user
from backend.db.database import (
    FacilityModel,
    PatientModel,
    SessionLocal,
    StudyModel,
    UserModel,
    UserRoleGrantModel,
)

_test_engine = database.engine


from sqlalchemy.engine import Engine


@event.listens_for(Engine, "before_cursor_execute", retval=True)
def intercept_facilities_insert(conn, cursor, statement, parameters, context, executemany):
    if statement.startswith("INSERT INTO co_so_y_te "):
        if conn.dialect.name == "sqlite":
            statement = statement.replace("INSERT INTO co_so_y_te ", "INSERT OR REPLACE INTO co_so_y_te ", 1)
    return statement, parameters


@event.listens_for(FacilityModel.__table__, "after_create")
def auto_seed_default_test_facility(target, connection, **kw):
    try:
        connection.execute(
            text(
                "INSERT INTO co_so_y_te (co_so_y_te_id, ma_co_so_viet_tat, ten, kich_hoat) "
                "VALUES ('FAC-DEFAULT-TEST', 'FAC-DEF-TEST', 'Default Test Facility', 1) "
                "ON CONFLICT(co_so_y_te_id) DO NOTHING"
            )
        )
    except Exception:
        pass


@event.listens_for(SessionLocal.class_, "before_commit", insert=True)
def hand_single_admin_grant_to_requesting_test_user(session):
    """Production allows exactly one ADMIN grant. A test that builds its own administrator
    (``UserModel(role="ADMIN")``) makes that user the administrator for the rest of the test."""
    from backend.db.database import _collect_requested_role_grants

    requesting = [user_id for user_id, roles in _collect_requested_role_grants(session).items() if "ADMIN" in roles]
    if not requesting:
        return
    keeper = requesting[-1]
    with session.no_autoflush:
        stale = session.execute(
            UserRoleGrantModel.__table__.select().where(
                UserRoleGrantModel.role == "ADMIN", UserRoleGrantModel.user_id != keeper
            )
        ).all()
        if stale:
            session.execute(
                UserRoleGrantModel.__table__.delete().where(
                    UserRoleGrantModel.role == "ADMIN", UserRoleGrantModel.user_id != keeper
                )
            )
            for obj in list(session.identity_map.values()):
                if isinstance(obj, UserModel):
                    session.expire(obj, ["role_grants"])
    for user_id in requesting[:-1]:
        session.info["pending_role_grants"][user_id].discard("ADMIN")


@event.listens_for(StudyModel, "init")
def auto_default_test_study_facility(target, args, kwargs):
    if "facility_id" not in kwargs:
        kwargs["facility_id"] = "FAC-DEFAULT-TEST"


@event.listens_for(PatientModel, "init")
def auto_default_test_patient_facility(target, args, kwargs):
    # Pseudonymized patients are facility-scoped (patients.facility_id NOT NULL). A fixture that
    # omits it gets the facility of the first study it is linked to (see the flush hook below).
    if "facility_id" not in kwargs:
        kwargs["facility_id"] = "FAC-DEFAULT-TEST"
        target.__dict__["_test_default_facility"] = True


@event.listens_for(SessionLocal.class_, "before_flush")
def align_defaulted_test_patient_facility(session, flush_context, instances):
    for study in list(session.new) + list(session.dirty):
        if not isinstance(study, StudyModel) or not study.facility_id:
            continue
        with session.no_autoflush:
            patient = study.patient or (session.get(PatientModel, study.patient_id) if study.patient_id else None)
        if patient is not None and patient.__dict__.pop("_test_default_facility", False):
            patient.facility_id = study.facility_id


@event.listens_for(UserModel, "init")
def auto_default_test_user_facility(target, args, kwargs):
    # If caller explicitly passed facility_id (even if None), do not override.
    # The global administrator is the ADMIN grant holder and keeps no workplace facility.
    if "facility_id" in kwargs or kwargs.get("role") == "ADMIN" or kwargs.get("is_global_admin"):
        return
    kwargs["facility_id"] = "FAC-DEFAULT-TEST"


def pytest_sessionfinish(session, exitstatus):
    """Release pooled SQLite handles before Windows removes the test runtime."""
    from sqlalchemy.orm import close_all_sessions

    close_all_sessions()
    _test_engine.dispose()
    database.engine.dispose()
    assert Path(_runtime.name).resolve().parent == Path(tempfile.gettempdir()).resolve()
    _runtime.cleanup()


@pytest.fixture(autouse=True, scope="function")
def ensure_default_test_tenants():
    with SessionLocal() as db:
        if not db.query(FacilityModel).filter_by(id="FAC-DEFAULT-TEST").first():
            db.add(
                FacilityModel(
                    id="FAC-DEFAULT-TEST",
                    facility_code="FAC-DEF-TEST",
                    name="Default Test Facility",
                    is_active=True,
                )
            )
            db.commit()

        bac_si = db.get(UserModel, "test-doctor")
        if not bac_si:
            bac_si = UserModel(
                id="test-doctor",
                email="doctor@test.local",
                email_verified=True,
                full_name="Bác sĩ Mặc định",
                role="DOCTOR",
                facility_id="FAC-DEFAULT-TEST",
                is_active=True,
                token_version=1,
            )
            db.add(bac_si)
            db.flush()
            if not db.query(UserRoleGrantModel).filter_by(user_id=bac_si.id, role="DOCTOR").first():
                db.add(UserRoleGrantModel(user_id=bac_si.id, role="DOCTOR"))
            db.commit()
        elif bac_si.facility_id != "FAC-DEFAULT-TEST":
            bac_si.facility_id = "FAC-DEFAULT-TEST"
            db.commit()

        bacsi = db.get(UserModel, "test-bacsi")
        if not bacsi:
            bacsi = UserModel(
                id="test-bacsi",
                email="bacsi@test.local",
                email_verified=True,
                full_name="Bác sĩ Phụ",
                role="DOCTOR",
                facility_id="FAC-DEFAULT-TEST",
                is_active=True,
                token_version=1,
            )
            db.add(bacsi)
            db.flush()
            if not db.query(UserRoleGrantModel).filter_by(user_id=bacsi.id, role="DOCTOR").first():
                db.add(UserRoleGrantModel(user_id=bacsi.id, role="DOCTOR"))
            db.commit()
        elif bacsi.facility_id != "FAC-DEFAULT-TEST":
            bacsi.facility_id = "FAC-DEFAULT-TEST"
            db.commit()

        quan_tri_vien = db.get(UserModel, "test-admin")
        if not quan_tri_vien:
            # The system has exactly one ADMIN grant. The startup bootstrap created it for
            # APP_ADMIN_EMAIL; the "admin" fixture user takes over that single identity.
            for bootstrap in db.query(UserModel).filter(UserModel.is_global_admin).all():
                db.delete(bootstrap)
            db.flush()
            quan_tri_vien = UserModel(
                id="test-admin",
                email=os.environ["APP_ADMIN_EMAIL"],
                email_verified=True,
                full_name="Quản trị viên",
                facility_id=None,
                is_active=True,
                token_version=1,
            )
            quan_tri_vien.role = "ADMIN"
            quan_tri_vien.role = "DOCTOR"
            db.add(quan_tri_vien)
            db.commit()
        elif not quan_tri_vien.is_global_admin:
            for other in db.query(UserRoleGrantModel).filter_by(role="ADMIN").all():
                db.delete(other)
            db.flush()
            quan_tri_vien.role = "ADMIN"
            db.commit()
    yield


@pytest.fixture
def doctor_access():
    """Exercise route logic under a doctor identity; auth itself has separate JWT tests."""
    with SessionLocal() as db:
        if not db.query(FacilityModel).filter_by(id="FAC-DEFAULT-TEST").first():
            db.add(
                FacilityModel(
                    id="FAC-DEFAULT-TEST", facility_code="FAC-DEF-TEST", name="Default Test Facility", is_active=True
                )
            )
            db.commit()
        doctor = db.get(UserModel, "test-doctor")
        assert doctor is not None and doctor.id == "test-doctor" and doctor.facility_id == "FAC-DEFAULT-TEST"
        if not db.query(UserRoleGrantModel).filter_by(user_id="test-doctor", role="DOCTOR").first():
            db.add(UserRoleGrantModel(user_id="test-doctor", role="DOCTOR"))
        db.commit()

    app.dependency_overrides[get_current_user] = lambda: UserModel(
        id="test-doctor",
        email="doctor@test.local",
        email_verified=True,
        full_name="Test Doctor",
        role="DOCTOR",
        role_grants=[UserRoleGrantModel(role="DOCTOR")],
        facility_id="FAC-DEFAULT-TEST",
    )
    try:
        yield
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.fixture
def evaluation_admin_access():
    """Use the administrator role required by the evaluation routes."""
    original = app.dependency_overrides.get(get_current_user)
    app.dependency_overrides[get_current_user] = lambda: UserModel(
        id="test-evaluation-admin",
        email="eval-admin@test.local",
        email_verified=True,
        full_name="Synthetic Evaluation Admin",
        role="ADMIN",
        role_grants=[UserRoleGrantModel(role="ADMIN")],
        facility_id="FAC-DEFAULT-TEST",
    )
    try:
        yield
    finally:
        if original is None:
            app.dependency_overrides.pop(get_current_user, None)
        else:
            app.dependency_overrides[get_current_user] = original


@pytest.fixture
def active_case_lease():
    """Acquire a real server lease for tests that exercise clinical writes."""

    def acquire(client, study_id, headers=None):
        # Seed ownership without changing the revision under test. This is fixture
        # preparation, never an authorization override in application code.
        source = app.dependency_overrides.get(database.lay_db, database.lay_db)()
        try:
            db = next(source)
            study = db.get(StudyModel, study_id)
            if study is not None and study.assignee_id is None:
                override = app.dependency_overrides.get(get_current_user)
                if override:
                    physician_id = override().id
                else:
                    identity = client.get("/api/auth/current-user", headers=headers)
                    assert identity.status_code == 200, identity.text
                    physician_id = identity.json()["id"]
                study.assignee_id = physician_id
                db.commit()
        finally:
            source.close()
        tab_id = f"test-tab-{uuid.uuid4().hex}"
        page_instance_id = f"test-page-{uuid.uuid4().hex}"
        phan_hoi = client.post(
            f"/api/workspace/cases/{study_id}/lease",
            json={"tab_id": tab_id, "page_instance_id": page_instance_id},
            headers=headers,
        )
        assert phan_hoi.status_code == 200, phan_hoi.text
        lease = phan_hoi.json()
        assert lease["granted"] is True, phan_hoi.text
        return {
            "lease_token": lease["lease_token"],
            "page_instance_id": page_instance_id,
        }

    return acquire


@pytest.fixture
def seed_historical_prelim():
    """Recreate a persisted preliminary signature without creating one through the API."""
    from datetime import UTC, datetime

    from backend.app.routers.cases import _extract_report_data_for_study, _signoff_digest
    from backend.db.database import AuditLogModel

    def seed(db, study):
        doctor = db.get(UserModel, study.assignee_id)
        timestamp = datetime.now(UTC)
        details = {
            "doctor_id": doctor.id, "doctor_name": doctor.full_name, "doctor_title": doctor.title or "BS",
            "status": "SIGNED_PRELIM", "facility_id": study.facility_id, "patient_id": study.patient_id,
            "conclusion": "Kết luận sơ bộ kiểm thử", "signed_at": timestamp.strftime("%d/%m/%Y %H:%M"),
            "digest_version": 2, "review_revision": study.review_revision + 1,
            "image_measurements": _extract_report_data_for_study(study, db)["imageMeasurements"],
        }
        db.add(AuditLogModel(
            entity_name="study", entity_id=study.id, action_type="CLINICAL_CASE_SIGNOFF",
            actor_id=doctor.id, timestamp=timestamp,
            details={**details, "signoff_digest": _signoff_digest(study.id, timestamp, details)},
        ))
        db.flush()
        study.report_status = "SIGNED_PRELIM"
        study.review_revision = details["review_revision"]
        db.commit()

    return seed
