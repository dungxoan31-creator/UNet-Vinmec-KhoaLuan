"""Write minimal, server-attributed audit events for clinical record access."""

from datetime import UTC, datetime

from sqlalchemy.orm import Session

from backend.db.database import AuditLogModel, UserModel


def record_clinical_access(
    db: Session,
    user: UserModel,
    *,
    action_type: str,
    entity_name: str,
    entity_id: str,
    outcome: str = "ALLOWED",
    study_id: str | None = None,
    route_template: str | None = None,
) -> None:
    """Persist a read decision without patient values, image bytes, or client claims."""
    details = {"outcome": outcome}
    if study_id and study_id != entity_id:
        details["study_id"] = study_id
    if route_template:
        details["route_template"] = route_template
    db.add(
        AuditLogModel(
            entity_name=entity_name,
            entity_id=entity_id,
            action_type=action_type,
            actor_id=user.username,
            details=details,
            timestamp=datetime.now(UTC),
        )
    )
    db.commit()
