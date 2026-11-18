"""Write minimal, server-attributed audit events for clinical record access."""

from datetime import UTC, datetime

from sqlalchemy.orm import Session

from backend.db.database import AuditLogModel, UserModel


def ghi_nhan_truy_cap_lam_sang(
    db: Session,
    user: UserModel,
    *,
    loai_hanh_dong: str,
    ten_thuc_the: str,
    ma_thuc_the: str,
    outcome: str = "ALLOWED",
    ma_ca_chup: str | None = None,
    route_template: str | None = None,
) -> None:
    """Persist a read decision without patient values, image bytes, or client claims."""
    details = {"outcome": outcome}
    if ma_ca_chup and ma_ca_chup != ma_thuc_the:
        details["study_id"] = ma_ca_chup
    if route_template:
        details["route_template"] = route_template
    db.add(
        AuditLogModel(
            entity_name=ten_thuc_the,
            entity_id=ma_thuc_the,
            action_type=loai_hanh_dong,
            actor_id=user.username,
            details=details,
            timestamp=datetime.now(UTC),
        )
    )
    db.commit()


# Backward compatibility alias
record_clinical_access = ghi_nhan_truy_cap_lam_sang
