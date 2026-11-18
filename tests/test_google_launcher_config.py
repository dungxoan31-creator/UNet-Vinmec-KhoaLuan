import os

from backend.core.google_launcher_config import load_google_launcher_config


def test_loads_only_google_keys_without_overwriting_environment(tmp_path, monkeypatch):
    path = tmp_path / "local.env"
    path.write_text(
        'export GOOGLE_CLIENT_ID="configured.apps.googleusercontent.com" # client\n'
        "GOOGLE_CALLBACK_URI='http://localhost:8000/api/auth/google/callback'\n"
        "APP_JWT_SECRET=must-not-load\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.setenv("GOOGLE_CALLBACK_URI", "http://existing.example/callback")
    monkeypatch.delenv("APP_JWT_SECRET", raising=False)
    load_google_launcher_config(path)

    assert os.environ["GOOGLE_CLIENT_ID"] == "configured.apps.googleusercontent.com"
    assert os.environ["GOOGLE_CALLBACK_URI"] == "http://existing.example/callback"
    assert "APP_JWT_SECRET" not in os.environ


def test_missing_file_and_empty_values_leave_environment_unchanged(tmp_path, monkeypatch):
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.delenv("GOOGLE_CALLBACK_URI", raising=False)
    load_google_launcher_config(tmp_path / "missing.env")
    path = tmp_path / "empty.env"
    path.write_text('GOOGLE_CLIENT_ID=""\nGOOGLE_CALLBACK_URI=\n', encoding="utf-8")
    load_google_launcher_config(path)

    assert "GOOGLE_CLIENT_ID" not in os.environ
    assert "GOOGLE_CALLBACK_URI" not in os.environ
