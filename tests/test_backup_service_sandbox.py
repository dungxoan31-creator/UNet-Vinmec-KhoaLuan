import hashlib
import shutil
import sqlite3
import tarfile
from pathlib import Path

import pytest

from backend.services.backup_service import BackupService


def test_backup_archive_can_be_restored_inside_isolated_temp_directory(tmp_path):
    source_db = tmp_path / "synthetic.sqlite3"
    with sqlite3.connect(source_db) as connection:
        connection.execute("CREATE TABLE synthetic_record (value TEXT NOT NULL)")
        connection.execute("INSERT INTO synthetic_record VALUES (?)", ("sandbox-only",))

    data_dir = tmp_path / "data"
    backup_dir = tmp_path / "backups"
    service = BackupService(
        db_path=str(source_db),
        data_dir=str(data_dir),
        backup_dir=str(backup_dir),
    )
    result = service.tao_sao_luu(include_images=False)
    archive_path = Path(result["backup_path"]).resolve()
    assert archive_path.is_relative_to(backup_dir.resolve())

    restore_root = tmp_path / "restore"
    restore_root.mkdir()
    with tarfile.open(archive_path, "r:gz") as archive:
        for member in archive.getmembers():
            destination = (restore_root / member.name).resolve()
            assert destination.is_relative_to(restore_root.resolve())
        archive.extractall(restore_root, filter="data")

    restored_db = next(restore_root.glob("*/synthetic.sqlite3"))
    with sqlite3.connect(restored_db) as connection:
        row = connection.execute("SELECT value FROM synthetic_record").fetchone()

    assert row == ("sandbox-only",)
    assert list(backup_dir.glob("*.tar.gz")) == [archive_path]


def test_default_backup_directory_uses_explicit_sandbox_environment(tmp_path, monkeypatch):
    source_db = tmp_path / "synthetic.sqlite3"
    source_db.touch()
    sandbox_backup_dir = tmp_path / "isolated-backups"
    monkeypatch.setenv("APP_BACKUP_DIR", str(sandbox_backup_dir))

    service = BackupService(db_path=str(source_db), data_dir=str(tmp_path / "data"))

    assert Path(service.backup_dir) == sandbox_backup_dir.resolve()


def test_backup_archive_excludes_backup_store_nested_in_media_directory(tmp_path, monkeypatch):
    source_db = tmp_path / "synthetic.sqlite3"
    with sqlite3.connect(source_db) as connection:
        connection.execute("CREATE TABLE synthetic_record (value TEXT NOT NULL)")
        connection.execute("INSERT INTO synthetic_record VALUES (?)", ("sandbox-only",))

    data_dir = tmp_path / "data"
    monkeypatch.setenv("APP_BACKUP_DIR", str(data_dir / "backups"))
    media = data_dir / "uploads" / "synthetic-image.png"
    media.parent.mkdir(parents=True)
    media.write_bytes(b"synthetic-image-bytes")
    service = BackupService(db_path=str(source_db), data_dir=str(data_dir))
    backup_dir = Path(service.backup_dir).resolve()
    real_copytree = shutil.copytree
    observed_excluded: list[str] = []

    def guarded_copytree(
        src,
        dst,
        symlinks=False,
        ignore=None,
        copy_function=shutil.copy2,
        ignore_dangling_symlinks=False,
        dirs_exist_ok=False,
    ):
        if Path(src).resolve() == data_dir.resolve():
            excluded = ignore(src, [item.name for item in Path(src).iterdir()]) if ignore else []
            observed_excluded.extend(excluded)
            assert backup_dir.name in excluded, (
                "the media copy must exclude the backup directory before it scans "
                "the archive's own temporary workspace"
            )
        return real_copytree(
            src,
            dst,
            symlinks=symlinks,
            ignore=ignore,
            copy_function=copy_function,
            ignore_dangling_symlinks=ignore_dangling_symlinks,
            dirs_exist_ok=dirs_exist_ok,
        )

    monkeypatch.setattr("backend.services.backup_service.shutil.copytree", guarded_copytree)
    result = service.tao_sao_luu(include_images=True)
    archive_path = Path(result["backup_path"]).resolve()

    assert observed_excluded == [backup_dir.name]
    assert list(backup_dir.iterdir()) == [archive_path]
    with tarfile.open(archive_path, "r:gz") as archive:
        names = archive.getnames()
        assert any(name.endswith("/synthetic.sqlite3") for name in names)
        assert any(name.endswith("/data/uploads/synthetic-image.png") for name in names)
        assert not any("/data/backups/" in name for name in names)
        restore_root = tmp_path / "media-restore"
        restore_root.mkdir()
        archive.extractall(restore_root, filter="data")

    restored_media = next(restore_root.glob("*/data/uploads/synthetic-image.png"))
    assert hashlib.sha256(restored_media.read_bytes()).digest() == hashlib.sha256(media.read_bytes()).digest()


def test_failed_archive_write_removes_partial_archive_and_staging_directory(tmp_path, monkeypatch):
    source_db = tmp_path / "synthetic.sqlite3"
    with sqlite3.connect(source_db) as connection:
        connection.execute("CREATE TABLE synthetic_record (value TEXT NOT NULL)")
    backup_dir = tmp_path / "backups"
    service = BackupService(
        db_path=str(source_db),
        data_dir=str(tmp_path / "data"),
        backup_dir=str(backup_dir),
    )

    def fail_archive_write(archive_path, mode):
        Path(archive_path).write_bytes(b"partial archive")
        raise OSError("simulated archive write failure")

    monkeypatch.setattr("backend.services.backup_service.tarfile.open", fail_archive_write)

    with pytest.raises(OSError, match="simulated archive write failure"):
        service.tao_sao_luu(include_images=False)

    assert list(backup_dir.iterdir()) == []


def test_operator_cli_backs_up_configured_database_and_never_prunes(tmp_path):
    import json
    import os
    import subprocess
    import sys

    source_db = tmp_path / "cli.sqlite3"
    with sqlite3.connect(source_db) as connection:
        connection.execute("CREATE TABLE synthetic_record (value TEXT NOT NULL)")
        connection.execute("INSERT INTO synthetic_record VALUES ('cli-sandbox')")
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    existing = backup_dir / "vinmec_ovarian_backup_20200101_000000_old.tar.gz"
    existing.write_bytes(b"older archive")
    env = {
        **os.environ,
        "APP_DB_PATH": str(source_db),
        "APP_DATA_DIR": str(tmp_path / "data"),
        "APP_BACKUP_DIR": str(backup_dir),
        "PYTHONPATH": str(Path(__file__).resolve().parents[1]),
    }
    proc = subprocess.run(
        [sys.executable, "-B", "-m", "backend.services.backup_service", "--no-images"],
        env=env, capture_output=True, text=True, encoding="utf-8",
    )
    assert proc.returncode == 0, proc.stderr
    archive_path = Path(json.loads(proc.stdout)["backup_path"])
    assert existing.exists()
    with tarfile.open(archive_path, "r:gz") as archive:
        archive.extractall(tmp_path / "restore", filter="data")
    restored = next((tmp_path / "restore").glob("*/cli.sqlite3"))
    with sqlite3.connect(restored) as connection:
        assert connection.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert connection.execute("SELECT value FROM synthetic_record").fetchone() == ("cli-sandbox",)
