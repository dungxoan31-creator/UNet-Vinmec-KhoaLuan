"""Ensure pytest startup ignores inherited database and storage targets."""

import os
import subprocess
import sys
from pathlib import Path


def test_conftest_overrides_inherited_database_and_storage_targets(tmp_path):
    inherited_db = tmp_path / "inherited.sqlite3"
    inherited_data = tmp_path / "inherited-data"
    inherited_backups = tmp_path / "inherited-backups"
    env = os.environ.copy()
    env.update(
        {
            "DATABASE_URL": f"sqlite:///{inherited_db.as_posix()}",
            "APP_DB_PATH": str(inherited_db),
            "APP_DATA_DIR": str(inherited_data),
            "APP_BACKUP_DIR": str(inherited_backups),
        }
    )
    script = (
        "import runpy; state=runpy.run_path('tests/conftest.py'); "
        "import os; from pathlib import Path; "
        "from sqlalchemy.engine import make_url; "
        "from backend.db import database; "
        "from backend.app.config import DATA_DIR, UPLOAD_DIR; "
        "root=Path(state['_runtime'].name).resolve(); "
        "url_path=Path(make_url(database.DATABASE_URL).database).resolve(); "
        "paths=[Path(os.environ['APP_DB_PATH']).resolve(), url_path, "
        "Path(DATA_DIR).resolve(), Path(UPLOAD_DIR).resolve(), "
        "Path(os.environ['APP_BACKUP_DIR']).resolve()]; "
        "assert database.engine.dialect.name == 'sqlite'; "
        "assert Path(os.environ['APP_DB_PATH']).resolve() == url_path; "
        "assert url_path == Path(database.DB_PATH).resolve(); "
        "assert all(path.is_relative_to(root) for path in paths); "
        "print('SAFE_TEST_DATABASE_TARGET_VERIFIED')"
    )

    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=Path(__file__).resolve().parents[1],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, f"stdout: {result.stdout}\nstderr: {result.stderr}"
    assert "SAFE_TEST_DATABASE_TARGET_VERIFIED" in result.stdout
    assert not inherited_db.exists()
    assert not inherited_data.exists()
    assert not inherited_backups.exists()
