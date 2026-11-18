from fastapi.testclient import TestClient

from backend.app.main import app


def test_ui_discards_stale_resources_without_clearing_session():
    client = TestClient(app)
    for path in ("/", "/admin"):
        response = client.get(path)
        assert response.status_code == 200
        assert response.headers.get("clear-site-data") == '"cache"'
    response = client.get("/static/app/ui.js")
    assert response.status_code == 200
    assert response.headers.get("cache-control") == "no-store"
