from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.app.routers.admin import get_admin_analytics_summary, get_doctor_productivity_stats
from backend.db.database import Base, FacilityModel, StudyModel, UserModel, UserRoleGrantModel


def test_reports_filter_facility_without_expanding_admin_scope():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add_all([FacilityModel(id=f, facility_code=f, name=f) for f in ("a", "b")])
        db.flush()
        admin = UserModel(id="admin", full_name="Admin", role="ADMIN", is_global_admin=True)
        # No ADMIN grant: the routes receive current_user directly to test the facility-scoped branch.
        local_admin = UserModel(id="local", full_name="Local", facility_id="a")
        db.add_all([admin, local_admin])
        for facility in ("a", "b"):
            doctor = UserModel(
                id=f"doc-{facility}",
                full_name=f"Doctor {facility}",
                role="DOCTOR",
                facility_id=facility,
            )
            db.add_all(
                [
                    doctor,
                    UserRoleGrantModel(user_id=doctor.id, role="DOCTOR"),
                    StudyModel(id=f"study-{facility}", study_date="2026-11-14", facility_id=facility),
                ]
            )
        db.commit()
        for user in (admin, local_admin):
            for facility, expected in (("a", 1), ("b", 1 if user is admin else 0), ("missing", 0)):
                summary = get_admin_analytics_summary(days=None, db=db, current_user=user, facility_id=facility)
                assert summary.total_cases == expected
                doctors = get_doctor_productivity_stats(db=db, current_user=user, facility_id=facility)
                assert [d.doctor_id for d in doctors] == ([f"doc-{facility}"] if expected else [])
                assert all(d.facility_id == facility for d in doctors)
