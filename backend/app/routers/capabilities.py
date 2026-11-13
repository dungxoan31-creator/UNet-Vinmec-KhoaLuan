"""
System Capabilities & Extensible Multi-Task Architecture Router:
- GET /api/v1/system/capabilities: Exposes the full Task Router capability matrix,
  including Active, Research, and Roadmap modules with citations and disclaimers.
- GET /api/system/capabilities: Convenient alias.
"""

from typing import Any

from fastapi import APIRouter

from backend.services.task_router import task_router_service

router = APIRouter(tags=["System Capabilities & Extensibility"])


@router.get(
    "/api/v1/system/capabilities",
    summary="Get System Multi-Task Capabilities Matrix (v1)",
    description=(
        "Truy xuất ma trận năng lực hệ thống đa bài toán: phân định rõ nhiệm vụ đang hoạt động (Active), "
        "đang nghiên cứu (Research) và lộ trình phát triển (Roadmap) kèm giới hạn lâm sàng và trích dẫn khoa học."
    ),
)
@router.get(
    "/api/system/capabilities",
    summary="Get System Multi-Task Capabilities Matrix (Alias)",
    include_in_schema=True,
)
def get_system_capabilities() -> dict[str, Any]:
    return task_router_service.get_system_capabilities()
