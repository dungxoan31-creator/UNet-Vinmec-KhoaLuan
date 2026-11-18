"""Dashboard metrics without a valid measurement source must not report zero."""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.db.database import Base
from backend.schemas.schemas import DashboardStatsResponse


def test_unmeasured_dashboard_metrics_are_null(tmp_path, monkeypatch):
    config = ModuleType("backend.app.config")
    config.ENABLED_FEATURES = set()
    config.SYNTHETIC_DEMO_MODE = True
    config.MOI_TRUONG_HE_THONG = "research"
    config.is_feature_enabled = lambda *_args, **_kwargs: False
    config.model_registry = None
    config.model_unavailability_reason = lambda: None
    monkeypatch.setitem(sys.modules, "backend.app.config", config)

    router_path = Path(__file__).parents[1] / "backend" / "app" / "routers" / "health.py"
    spec = importlib.util.spec_from_file_location("audited_health_router", router_path)
    assert spec is not None and spec.loader is not None
    health = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(health)

    engine = create_engine(f"sqlite:///{tmp_path / 'dashboard.db'}")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        stats = health.get_dashboard_statistics(db)

    response = DashboardStatsResponse(**stats).model_dump()
    assert response["ai_consensus_rate_pct"] is None
    assert response["doctor_acceptance_rate_pct"] is None
    assert response["average_review_time_seconds"] is None
    assert response["empty_masks_normal"] is None
    assert response["realtime_active_users"] is None
    engine.dispose()
