import json
import os
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

GOC_DU_AN = Path(__file__).resolve().parents[1]


def test_env_is_read_before_app_import(tmp_path):
    """Assert APP_DATA_DIR and APP_DB_PATH redirect storage and do not touch root DB."""
    tmp_data_dir = tmp_path / "data"
    tmp_db_path = tmp_path / "custom_dir" / "custom_test.db"

    root_db = GOC_DU_AN / "ovarian_ai.db"
    root_db_mtime_before = root_db.stat().st_mtime if root_db.exists() else None

    script = f"""
import os, sys
from pathlib import Path

# Verify that env vars direct config and database
from backend.app import config
from backend.db import database

assert Path(config.DATA_DIR).resolve() == Path(r"{tmp_data_dir}").resolve(), f"DATA_DIR mismatch: {{config.DATA_DIR}}"
assert Path(config.UPLOAD_DIR).resolve() == Path(r"{tmp_data_dir / "uploads"}").resolve(), f"UPLOAD_DIR mismatch: {{config.UPLOAD_DIR}}"
assert Path(database.DB_PATH).resolve() == Path(r"{tmp_db_path}").resolve(), f"DB_PATH mismatch: {{database.DB_PATH}}"

database.init_db()
assert Path(r"{tmp_db_path}").exists(), "Isolated DB file was not created"
print("ENV_TEST_SUCCESS")
"""

    env = dict(os.environ)
    env.pop("DATABASE_URL", None)
    env["APP_DATA_DIR"] = str(tmp_data_dir)
    env["APP_DB_PATH"] = str(tmp_db_path)
    env["APP_ADMIN_EMAIL"] = "configured-admin@example.test"
    env.pop("APP_DOCTOR_PASSWORD", None)
    env.pop("APP_ADMIN_PASSWORD", None)
    env["PYTHONPATH"] = str(GOC_DU_AN)

    proc = subprocess.run(
        [sys.executable, "-c", script],
        env=env,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, f"Process failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    assert "ENV_TEST_SUCCESS" in proc.stdout

    # Verify root db was not touched
    if root_db.exists():
        assert root_db.stat().st_mtime == root_db_mtime_before, "Root DB was touched by isolated runtime process!"


def test_default_paths_point_to_single_web_database(tmp_path):
    """Without env overrides, backend paths resolve to the one operational web DB (no other fallback)."""
    web_dir = GOC_DU_AN / "data" / "demo_workspace"
    script = f"""
from pathlib import Path
from backend.db import database
from backend.app import config
from backend.services.backup_service import BackupService
assert Path(database.DB_PATH).resolve() == Path(r"{web_dir / "ovarian_ai.db"}").resolve(), database.DB_PATH
assert database.DATABASE_URL.startswith("sqlite:///"), database.DATABASE_URL
assert Path(config.DATA_DIR).resolve() == Path(r"{web_dir}").resolve(), config.DATA_DIR
svc = BackupService(backup_dir=r"{tmp_path / "backups"}")
assert Path(svc.db_path).resolve() == Path(database.DB_PATH).resolve(), svc.db_path
assert Path(svc.data_dir).resolve() == Path(r"{web_dir}").resolve(), svc.data_dir
print("DEFAULT_PATHS_OK")
"""
    env = {k: v for k, v in os.environ.items() if k not in {"APP_DB_PATH", "APP_DATA_DIR", "DATABASE_URL"}}
    env["PYTHONPATH"] = str(GOC_DU_AN)
    proc = subprocess.run([sys.executable, "-c", script], env=env, capture_output=True, text=True)
    assert proc.returncode == 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    assert "DEFAULT_PATHS_OK" in proc.stdout


def test_serve_launcher_has_no_secondary_database_fallback():
    source = (GOC_DU_AN / "scripts" / "serve.py").read_text(encoding="utf-8")
    assert "root_data" not in source
    assert '"data", "demo_workspace"' in source


def test_serve_launcher_startup_timeout_configuration():
    source = (GOC_DU_AN / "scripts" / "serve.py").read_text(encoding="utf-8")
    assert "APP_SERVER_STARTUP_TIMEOUT" in source
    assert '"90.0"' in source
    assert "timeout=2.0" in source

    launch_source = (GOC_DU_AN / "scripts" / "launch.py").read_text(encoding="utf-8")
    assert "APP_SERVER_STARTUP_TIMEOUT" in launch_source
    assert '"90.0"' in launch_source


def test_health_reports_model_ready_and_capabilities():
    """Assert /api/health reports model_ready, checkpoint_sha256, and system capabilities."""
    from backend.app.main import app

    client = TestClient(app)
    phan_hoi = client.get("/api/health")
    assert phan_hoi.status_code == 200
    data = phan_hoi.json()

    assert data["status"] == "healthy"
    assert "model_ready" in data, "health response missing model_ready"
    assert isinstance(data["model_ready"], bool)
    assert "checkpoint_sha256" in data, "health response missing checkpoint_sha256"
    assert "capabilities" in data, "health response missing capabilities"

    caps = data["capabilities"]
    assert caps["case_workflow"] is False
    assert caps["research_review"] is True
    assert caps["research_export"] is False
    assert isinstance(caps["hitl_events"], bool)
    assert caps["manual_review"] is True
    assert caps["remote_lease"] is True
    assert caps["case_leases"] is True


def test_health_does_not_claim_model_ready_when_unloaded(monkeypatch):
    """When primary adapter is not loaded, model_ready must be False and sha256 must be None."""
    from backend.app.config import model_registry
    from backend.app.main import app

    primary = model_registry.lay_bo_chuyen_doi_chinh()
    monkeypatch.setattr(primary, "is_loaded", False)
    if hasattr(primary, "engine"):
        monkeypatch.setattr(primary.engine, "la_mo_hinh_san_sang", False)

    client = TestClient(app)
    phan_hoi = client.get("/api/health")
    assert phan_hoi.status_code == 200
    data = phan_hoi.json()

    assert data["model_ready"] is False
    assert data["checkpoint_sha256"] is None


def test_candidate_model_is_not_blocked_by_validation_evidence(monkeypatch):
    """Validation evidence is no longer a serving gate; only load failure blocks AI."""
    from types import SimpleNamespace

    from backend.app import config
    from backend.app.routers.health import health_check

    # This test checks readiness policy; actual checkpoint loading has its own integration test.
    primary = SimpleNamespace(is_loaded=True, engine=SimpleNamespace(la_mo_hinh_san_sang=True))
    monkeypatch.setattr(config.model_registry, "lay_bo_chuyen_doi_chinh", lambda: primary)
    monkeypatch.setattr(config, "MODEL_SELECTION", {"candidate_only": True})
    assert config.model_unavailability_reason() is None
    primary.engine.la_mo_hinh_san_sang = False
    assert config.model_unavailability_reason() == "CHECKPOINT_UNAVAILABLE"
    primary.engine.la_mo_hinh_san_sang = True
    monkeypatch.setattr(primary, "is_loaded", False)
    assert config.model_unavailability_reason() == "CHECKPOINT_UNAVAILABLE"
    assert health_check()["model_unavailability_reason"] == "CHECKPOINT_UNAVAILABLE"


def test_missing_secret_fails_actionably(tmp_path):
    """run_prototype.ps1 -CheckOnly fails with code 2 if required secrets are missing or too short."""
    script_path = GOC_DU_AN / "scripts" / "run_prototype.ps1"
    env = dict(os.environ)
    env["APP_JWT_SECRET"] = "short-secret"
    env["APP_DOCTOR_PASSWORD"] = "doc-pass"
    env["APP_ADMIN_PASSWORD"] = "admin-pass"

    proc = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script_path),
            "-CheckOnly",
            "-RuntimeDir",
            str(tmp_path),
        ],
        env=env,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 2
    assert "APP_JWT_SECRET" in proc.stdout or "APP_JWT_SECRET" in proc.stderr


@pytest.mark.parametrize("patient_secret", [None, "too-short"])
def test_launcher_requires_patient_id_hmac_secret(tmp_path, patient_secret):
    script_path = GOC_DU_AN / "scripts" / "run_prototype.ps1"
    env = dict(os.environ)
    env["APP_JWT_SECRET"] = "test-secret-at-least-32-characters-long-2026"
    env["APP_DOCTOR_PASSWORD"] = "doctor-local-test-2026"
    env["APP_ADMIN_PASSWORD"] = "admin-local-test-2026"
    if patient_secret is None:
        env.pop("APP_PATIENT_PID_HMAC_SECRET", None)
    else:
        env["APP_PATIENT_PID_HMAC_SECRET"] = patient_secret

    proc = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script_path),
            "-CheckOnly",
            "-RuntimeDir",
            str(tmp_path),
        ],
        env=env,
        capture_output=True,
        text=True,
    )

    assert proc.returncode == 2
    assert "APP_PATIENT_PID_HMAC_SECRET" in (proc.stdout + proc.stderr)


def test_check_only_fails_on_missing_checkpoint(tmp_path):
    """run_prototype.ps1 -CheckOnly fails with code 2 if checkpoint path is missing."""
    script_path = GOC_DU_AN / "scripts" / "run_prototype.ps1"
    env = dict(os.environ)
    env["APP_JWT_SECRET"] = "a" * 32
    env["APP_PATIENT_PID_HMAC_SECRET"] = "patient-id-hmac-secret-at-least-32-bytes"
    env["APP_DOCTOR_PASSWORD"] = "doc-pass"
    env["APP_ADMIN_PASSWORD"] = "admin-pass"
    env["CHECKPOINT_PATH"] = str(tmp_path / "non_existent.pth")

    proc = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script_path),
            "-CheckOnly",
            "-RuntimeDir",
            str(tmp_path),
        ],
        env=env,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 2
    assert "checkpoint" in (proc.stdout + proc.stderr).lower()


def test_launch_uses_configured_runtime(tmp_path):
    """Technical pre-flight passes without implying synthetic isolation or clinical readiness."""
    script_path = GOC_DU_AN / "scripts" / "run_prototype.ps1"
    env = dict(os.environ)
    env["APP_JWT_SECRET"] = "test-secret-at-least-32-characters-long-2026"
    env["APP_PATIENT_PID_HMAC_SECRET"] = "patient-id-hmac-secret-at-least-32-bytes"
    env["APP_DOCTOR_PASSWORD"] = "doctor-local-test-2026"
    env["APP_ADMIN_PASSWORD"] = "admin-local-test-2026"
    env.pop("APP_SYNTHETIC_DEMO_MODE", None)

    proc = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script_path),
            "-CheckOnly",
            "-RuntimeDir",
            str(tmp_path),
        ],
        env=env,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, f"CheckOnly failed: {proc.stdout}\n{proc.stderr}"
    output = " ".join((proc.stdout + proc.stderr).lower().split())
    assert "technical pre-flight checks passed" in output
    assert "not a clinical readiness check" in output
    assert "synthetic-only upload restriction is off" in output
    assert "do not use patient data" in output
    assert "clinical readiness or authorization" in output


def test_launcher_distinguishes_synthetic_mode_requested_from_runtime_validation(tmp_path):
    script_path = GOC_DU_AN / "scripts" / "run_prototype.ps1"
    env = dict(os.environ)
    env["APP_JWT_SECRET"] = "test-secret-at-least-32-characters-long-2026"
    env["APP_PATIENT_PID_HMAC_SECRET"] = "patient-id-hmac-secret-at-least-32-bytes"
    env["APP_DOCTOR_PASSWORD"] = "doctor-local-test-2026"
    env["APP_ADMIN_PASSWORD"] = "admin-local-test-2026"
    env["APP_SYNTHETIC_DEMO_MODE"] = "true"

    proc = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script_path),
            "-CheckOnly",
            "-RuntimeDir",
            str(tmp_path),
        ],
        env=env,
        capture_output=True,
        text=True,
    )

    output = " ".join((proc.stdout + proc.stderr).lower().split())
    assert proc.returncode == 0, f"CheckOnly failed: {proc.stdout}\n{proc.stderr}"
    assert "synthetic-only demo mode was requested" in output
    assert "backend startup must still validate" in output
    assert "synthetic-only upload restriction is off" not in output
    assert "not a clinical readiness check" in output


def test_launcher_preflight_verifies_selected_manifest_checkpoint(tmp_path):
    """The launcher must verify the same checkpoint the application loads from its model manifest."""
    script_path = GOC_DU_AN / "scripts" / "run_prototype.ps1"
    selected_manifest = GOC_DU_AN / "evaluation" / "selected_model.json"
    selection = json.loads(selected_manifest.read_text(encoding="utf-8"))
    manifest_path = tmp_path / "selected-model.json"
    manifest_path.write_text(json.dumps(selection), encoding="utf-8")
    env = dict(os.environ)
    env["APP_JWT_SECRET"] = "test-secret-at-least-32-characters-long-2026"
    env["APP_PATIENT_PID_HMAC_SECRET"] = "patient-id-hmac-secret-at-least-32-bytes"
    env["APP_DOCTOR_PASSWORD"] = "doctor-local-test-2026"
    env["APP_ADMIN_PASSWORD"] = "admin-local-test-2026"
    env["MODEL_SELECTION_MANIFEST"] = str(manifest_path)

    proc = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script_path),
            "-CheckOnly",
            "-RuntimeDir",
            str(tmp_path / "runtime"),
        ],
        env=env,
        capture_output=True,
        text=True,
    )

    assert proc.returncode == 0, f"CheckOnly failed: {proc.stdout}\n{proc.stderr}"
    assert selection["checkpoint_sha256"] in proc.stdout


def test_launcher_preflight_rejects_manifest_checkpoint_hash_mismatch(tmp_path):
    """The launcher must fail before startup if the selected checkpoint differs from its manifest hash."""
    script_path = GOC_DU_AN / "scripts" / "run_prototype.ps1"
    selection = json.loads((GOC_DU_AN / "evaluation" / "selected_model.json").read_text(encoding="utf-8"))
    selection["checkpoint_sha256"] = "0" * 64
    manifest_path = tmp_path / "selected-model.json"
    manifest_path.write_text(json.dumps(selection), encoding="utf-8")
    env = dict(os.environ)
    env["APP_JWT_SECRET"] = "test-secret-at-least-32-characters-long-2026"
    env["APP_PATIENT_PID_HMAC_SECRET"] = "patient-id-hmac-secret-at-least-32-bytes"
    env["APP_DOCTOR_PASSWORD"] = "doctor-local-test-2026"
    env["APP_ADMIN_PASSWORD"] = "admin-local-test-2026"
    env["MODEL_SELECTION_MANIFEST"] = str(manifest_path)

    proc = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script_path),
            "-CheckOnly",
            "-RuntimeDir",
            str(tmp_path / "runtime"),
        ],
        env=env,
        capture_output=True,
        text=True,
    )

    assert proc.returncode == 2
    assert "SHA-256 hash mismatch" in (proc.stdout + proc.stderr)


def test_no_secrets_in_logs(tmp_path):
    """Launcher output must never print actual secret strings."""
    script_path = GOC_DU_AN / "scripts" / "run_prototype.ps1"
    secret_jwt = "super-secret-jwt-key-not-for-logs-12345"
    patient_hmac_secret = "super-secret-patient-hmac-key-not-for-logs-12345"
    doc_pass = "super-secret-doctor-password-xyz"
    admin_pass = "super-secret-admin-password-xyz"

    env = dict(os.environ)
    env["APP_JWT_SECRET"] = secret_jwt
    env["APP_PATIENT_PID_HMAC_SECRET"] = patient_hmac_secret
    env["APP_DOCTOR_PASSWORD"] = doc_pass
    env["APP_ADMIN_PASSWORD"] = admin_pass

    proc = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script_path),
            "-CheckOnly",
            "-RuntimeDir",
            str(tmp_path),
        ],
        env=env,
        capture_output=True,
        text=True,
    )
    output = proc.stdout + proc.stderr
    assert secret_jwt not in output, "JWT secret leaked in launcher output!"
    assert patient_hmac_secret not in output, "Patient HMAC secret leaked in launcher output!"
    assert doc_pass not in output, "Doctor password leaked in launcher output!"
    assert admin_pass not in output, "Admin password leaked in launcher output!"


def test_demo_seed_omits_retired_corrections_and_uses_supported_roles(tmp_path):
    """Synthetic seeding must follow the current two-role, non-correction workflow."""
    data_dir = tmp_path / "demo"
    env = dict(os.environ)
    env["PYTHONPATH"] = str(GOC_DU_AN)
    env["DATABASE_URL"] = "sqlite:///must-not-be-used.db"

    proc = subprocess.run(
        [
            sys.executable,
            str(GOC_DU_AN / "scripts" / "seed_demo_workspace.py"),
            "--data-dir",
            str(data_dir),
            "--case-count",
            "4",
        ],
        cwd=GOC_DU_AN,
        env=env,
        capture_output=True,
        text=True,
        timeout=90,
    )
    output = proc.stdout + proc.stderr
    assert proc.returncode == 0, f"Synthetic demo seed failed: {output}"

    import sqlite3

    with sqlite3.connect(data_dir / "ovarian_ai.db") as connection:
        roles = {row[0] for row in connection.execute("SELECT DISTINCT vai_tro FROM phan_quyen_nguoi_dung")}
        correction_tables = connection.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type = 'table' AND name = 'correction_requests'"
        ).fetchone()[0]
        correction_notifications = connection.execute(
            "SELECT COUNT(*) FROM thong_bao WHERE loai_su_kien = 'CORRECTION_REQUESTED'"
        ).fetchone()[0]

    assert roles <= {"DOCTOR", "ADMIN"}
    assert correction_tables == 0
    assert correction_notifications == 0


def test_demo_workspace_preflight_uses_isolated_synthetic_runtime(tmp_path):
    """The demo runner validates mode 1 against a disposable runtime, not its persistent workspace."""
    script_path = GOC_DU_AN / "scripts" / "run_demo_workspace.ps1"
    script_source = script_path.read_text(encoding="utf-8")
    assert '$env:APP_SYNTHETIC_DEMO_MODE = "1"' in script_source
    assert '$env:APP_SYNTHETIC_DEMO_MODE = "0"' not in script_source

    env = dict(os.environ)
    env["PYTHON"] = sys.executable
    env["PYTHONPATH"] = str(GOC_DU_AN)
    env["APP_SYNTHETIC_DEMO_MODE"] = "0"
    env["APP_SYNTHETIC_DEMO_FIXTURE_DIR"] = str(tmp_path / "wrong-fixtures")
    env["APP_CORS_ORIGINS"] = "https://must-be-cleared.invalid"
    env["DATABASE_URL"] = "postgresql://must-be-cleared.invalid/demo"

    proc = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script_path),
            "-TemporaryRoot",
            str(tmp_path),
            "-Port",
            "8765",
            "-PreflightOnly",
        ],
        cwd=GOC_DU_AN,
        env=env,
        capture_output=True,
        text=True,
        timeout=90,
    )

    output = proc.stdout + proc.stderr
    assert proc.returncode == 0, f"Synthetic demo preflight failed: {output}"
    marker = next((line for line in output.splitlines() if line.startswith("WR013_PREFLIGHT:")), None)
    assert marker is not None, f"Synthetic demo preflight did not report its safe status: {output}"
    status = json.loads(marker.removeprefix("WR013_PREFLIGHT:"))
    assert status["synthetic_demo_mode"] is True
    assert status["uploads_restricted"] is True
    assert status["database_exists"] is True
    assert status["sandbox_lock_exists"] is True
    runtime_path = Path(status["runtime_path"]).resolve()
    assert runtime_path.is_relative_to(tmp_path.resolve())
    assert not runtime_path.exists(), "Successful preflight left its temporary runtime behind."


def test_demo_seed_rejects_tampered_fixture_before_creating_data(tmp_path):
    """Reject untrusted fixture bytes before the seed target or database is created."""
    import importlib.util

    seed_script = GOC_DU_AN / "scripts" / "seed_demo_workspace.py"
    spec = importlib.util.spec_from_file_location("wr013_seed_demo_workspace", seed_script)
    assert spec is not None and spec.loader is not None
    seed_module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(seed_module)

    fixture_dir = tmp_path / "fixtures"
    fixture_dir.mkdir()
    trusted_fixtures = GOC_DU_AN / "artifacts" / "synthetic_fixtures"
    for name in seed_module.DANH_SACH_TEN_FIXTURE:
        shutil.copyfile(trusted_fixtures / name, fixture_dir / name)
    tampered_fixture = fixture_dir / seed_module.DANH_SACH_TEN_FIXTURE[0]
    tampered_fixture.write_bytes(tampered_fixture.read_bytes() + b"tampered")

    data_dir = tmp_path / "must-not-be-created"
    with pytest.raises(SystemExit, match="trusted fixture identity"):
        seed_module.seed(data_dir, case_count=4, fixture_dir=fixture_dir)

    assert not data_dir.exists()


def test_demo_seed_rejects_allowlisted_fixtures_swapped_between_names_before_writes(tmp_path):
    """A trusted digest under the wrong fixture identity must still fail closed."""
    import importlib.util

    seed_script = GOC_DU_AN / "scripts" / "seed_demo_workspace.py"
    spec = importlib.util.spec_from_file_location("wr013_seed_demo_workspace_swapped", seed_script)
    assert spec is not None and spec.loader is not None
    seed_module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(seed_module)

    fixture_dir = tmp_path / "fixtures"
    fixture_dir.mkdir()
    trusted_fixtures = GOC_DU_AN / "artifacts" / "synthetic_fixtures"
    for name in seed_module.DANH_SACH_TEN_FIXTURE:
        shutil.copyfile(trusted_fixtures / name, fixture_dir / name)

    first, second = seed_module.DANH_SACH_TEN_FIXTURE[:2]
    first_bytes = (fixture_dir / first).read_bytes()
    second_bytes = (fixture_dir / second).read_bytes()
    (fixture_dir / first).write_bytes(second_bytes)
    (fixture_dir / second).write_bytes(first_bytes)

    data_dir = tmp_path / "must-not-be-created-after-swap"
    with pytest.raises(SystemExit, match="fixture identity"):
        seed_module.seed(data_dir, case_count=4, fixture_dir=fixture_dir)

    assert not data_dir.exists()


def test_demo_launcher_rejects_outside_temporary_root_without_creating_it(tmp_path):
    """A rejected TemporaryRoot must stay absent even when its parent exists."""
    script_path = GOC_DU_AN / "scripts" / "run_demo_workspace.ps1"
    outside_root = GOC_DU_AN / f".wr013-outside-temp-{uuid.uuid4().hex}"
    assert not outside_root.exists()
    try:
        proc = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(script_path),
                "-TemporaryRoot",
                str(outside_root),
                "-PythonPath",
                sys.executable,
                "-PreflightOnly",
            ],
            cwd=GOC_DU_AN,
            capture_output=True,
            text=True,
            timeout=60,
        )
        output = proc.stdout + proc.stderr
        assert proc.returncode != 0
        assert "TemporaryRoot must be inside" in output
        assert not outside_root.exists(), "Rejected TemporaryRoot was created before validation."
    finally:
        # Clean only the exact, uniquely named empty directory this test could expose
        # on an older launcher. Never recurse into or remove populated paths.
        if outside_root.exists():
            resolved_root = outside_root.resolve()
            assert resolved_root.is_relative_to(GOC_DU_AN.resolve())
            assert outside_root.is_dir() and not any(outside_root.iterdir())
            outside_root.rmdir()


def test_demo_launcher_resolves_temporary_root_symlink_before_creation(tmp_path):
    """A symlinked parent that resolves outside OS temp must be rejected first."""
    script_path = GOC_DU_AN / "scripts" / "run_demo_workspace.ps1"
    outside_link = tmp_path / "outside-project-link"
    rejected_root = outside_link / f".wr013-resolved-outside-{uuid.uuid4().hex}"
    link_kind = None
    try:
        outside_link.symlink_to(GOC_DU_AN, target_is_directory=True)
        link_kind = "symlink"
    except (NotImplementedError, OSError):
        # Windows junctions do not require the symlink privilege on standard hosts.
        junction = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(outside_link), str(GOC_DU_AN)],
            capture_output=True,
            text=True,
        )
        if junction.returncode != 0:
            pytest.skip("Neither a directory symlink nor junction can be created on this host.")
        link_kind = "junction"

    try:
        proc = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(script_path),
                "-TemporaryRoot",
                str(rejected_root),
                "-PythonPath",
                sys.executable,
                "-PreflightOnly",
            ],
            cwd=GOC_DU_AN,
            capture_output=True,
            text=True,
            timeout=60,
        )
        output = proc.stdout + proc.stderr
        assert proc.returncode != 0
        assert "TemporaryRoot must be inside" in output
        assert not rejected_root.exists(), "Resolved outside TemporaryRoot was created."
    finally:
        if rejected_root.exists():
            resolved_root = rejected_root.resolve()
            assert resolved_root.is_relative_to(GOC_DU_AN.resolve())
            assert rejected_root.is_dir() and not any(rejected_root.iterdir())
            rejected_root.rmdir()
        if link_kind == "symlink" and outside_link.is_symlink():
            outside_link.unlink()
        elif link_kind == "junction" and outside_link.exists():
            assert outside_link.resolve() == GOC_DU_AN.resolve()
            outside_link.rmdir()


def test_demo_launcher_restores_environment_and_location_after_preflight(tmp_path):
    """Preflight must not leak launcher settings or secrets into its caller session."""
    script_path = GOC_DU_AN / "scripts" / "run_demo_workspace.ps1"
    names = (
        "PYTHONPATH",
        "APP_SYNTHETIC_DEMO_MODE",
        "APP_DATA_DIR",
        "APP_DB_PATH",
        "DATABASE_URL",
        "APP_SYNTHETIC_DEMO_FIXTURE_DIR",
        "APP_PATIENT_PID_HMAC_SECRET",
        "APP_JWT_SECRET",
        "APP_CORS_ORIGINS",
        "HOST",
        "APP_DEMO_PROJECT_ROOT",
        "APP_DEMO_SEED_DIR",
        "APP_DEMO_PORT",
        "APP_DEMO_PREFLIGHT_ONLY",
    )
    env = dict(os.environ)
    for name in names:
        env[name] = f"caller-original-{name.lower()}"
    env["DATABASE_URL"] = ""
    # Exercise restoration of an originally unset variable as well as set values.
    env.pop("APP_DEMO_PREFLIGHT_ONLY", None)

    def ps_quote(value: str | Path) -> str:
        return "'" + str(value).replace("'", "''") + "'"

    name_list = ", ".join(ps_quote(name) for name in names)
    harness = f"""
$ErrorActionPreference = 'Continue'
$names = @({name_list})
$before = @{{}}
foreach ($name in $names) {{
  $before[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
}}
$beforeLocation = (Get-Location).Path
$beforeErrorActionPreference = $ErrorActionPreference
function Assert-CallerState {{
  foreach ($name in $names) {{
    $actual = [Environment]::GetEnvironmentVariable($name, 'Process')
    if ($actual -cne $before[$name]) {{
      Write-Output ('WR013_ENV_RESTORE_FAILED:' + $name)
      exit 42
    }}
  }}
  if ((Get-Location).Path -cne $beforeLocation) {{
    Write-Output 'WR013_LOCATION_RESTORE_FAILED'
    exit 43
  }}
  if ($ErrorActionPreference -cne $beforeErrorActionPreference) {{
    Write-Output 'WR013_PREFERENCE_RESTORE_FAILED'
    exit 44
  }}
}}
try {{
  & {ps_quote(script_path)} -TemporaryRoot {ps_quote(tmp_path)} -PythonPath {ps_quote(sys.executable)} -Port 8766 -PreflightOnly
}} catch {{
  Write-Output 'WR013_LAUNCHER_ERROR'
  exit 41
}}
Assert-CallerState
if (Get-ChildItem -LiteralPath {ps_quote(tmp_path)} -Directory -Filter 'demo-workspace-*') {{
  Write-Output 'WR013_SUCCESSFUL_RUN_NOT_CLEANED'
  exit 45
}}

$global:wr013InjectPreflightFailure = $true
$global:wr013FailureWasInjected = $false
function global:Set-Content {{
  param(
    [string]$LiteralPath,
    [AllowEmptyString()]
    [string]$Value,
    [string]$Encoding
  )
  Microsoft.PowerShell.Management\\Set-Content -LiteralPath $LiteralPath -Value $Value -Encoding $Encoding
  if ($global:wr013InjectPreflightFailure) {{
    $global:wr013InjectPreflightFailure = $false
    $global:wr013FailureWasInjected = $true
    $bootstrap = [System.IO.File]::ReadAllText($LiteralPath)
    $needle = 'if os.environ.get("APP_DEMO_PREFLIGHT_ONLY") == "1":'
    if (-not $bootstrap.Contains($needle)) {{
      throw 'Could not inject the expected preflight failure.'
    }}
    $replacement = "raise RuntimeError('WR013 injected preflight failure')`n`n$needle"
    [System.IO.File]::WriteAllText($LiteralPath, $bootstrap.Replace($needle, $replacement))
    Write-Output 'WR013_PREFLIGHT_FAILURE_INJECTED'
  }}
}}
try {{
  & {ps_quote(script_path)} -TemporaryRoot {ps_quote(tmp_path)} -PythonPath {ps_quote(sys.executable)} -Port 8767 -PreflightOnly
}} catch {{
  Write-Output ('WR013_EXPECTED_PREFLIGHT_FAILURE:' + $_.Exception.Message)
}}
Assert-CallerState
if (Get-ChildItem -LiteralPath {ps_quote(tmp_path)} -Directory -Filter 'demo-workspace-*') {{
  Write-Output 'WR013_FAILED_RUN_NOT_CLEANED'
  exit 46
}}
if (-not $global:wr013FailureWasInjected) {{
  Write-Output 'WR013_PREFLIGHT_FAILURE_NOT_INJECTED'
  exit 47
}}
Write-Output 'WR013_RESTORATION_PASS'
"""
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", harness],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=90,
    )
    output = proc.stdout + proc.stderr
    assert proc.returncode == 0, f"Launcher restoration harness failed: {output}"
    assert "WR013_PREFLIGHT:" in output
    assert "WR013_PREFLIGHT_FAILURE_INJECTED" in output
    assert "WR013_EXPECTED_PREFLIGHT_FAILURE" in output
    assert "RuntimeError: WR013 injected preflight failure" in output
    assert "WR013_RESTORATION_PASS" in output
