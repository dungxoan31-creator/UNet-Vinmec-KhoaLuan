"""Crash the isolated HTTP server at the database commit boundary."""

import json
import os
import sqlite3
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from pathlib import Path

import httpx
import pytest

from test_review_batch import _manual_payload, bilateral_case


SERVER = r"""
import os
import socket
import tempfile
import threading
from pathlib import Path

import uvicorn
from sqlalchemy import event

database = Path(os.environ["APP_DB_PATH"]).resolve(strict=True)
runtime = database.parent
assert runtime.parent == Path(tempfile.gettempdir()).resolve()
assert runtime.name.startswith("ova-pytest-")
assert database.name == "tests.sqlite3"
assert os.environ["DATABASE_URL"] == "sqlite:///" + database.as_posix()
assert all(Path(os.environ[name]).resolve().is_relative_to(runtime)
           for name in ("APP_DATA_DIR", "APP_BACKUP_DIR"))

from backend.app.main import app
from backend.db.database import SessionLocal, engine

phase = os.environ["QA_REVIEW_CRASH_PHASE"]
request_id = os.environ["QA_REVIEW_CRASH_REQUEST"]
gate = runtime / "review-crash-boundary.txt"
transaction = threading.local()

def wait_for_kill():
    gate.write_text(phase, encoding="ascii")
    threading.Event().wait(90)

if phase:
    @event.listens_for(engine, "after_cursor_execute")
    def after_batch_insert(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO dot_danh_gia ") and request_id in parameters:
            transaction.matches = True
            if phase == "before_commit":
                wait_for_kill()

    @event.listens_for(SessionLocal.class_, "after_commit")
    def after_commit(session):
        if phase == "after_commit" and getattr(transaction, "matches", False):
            wait_for_kill()

with socket.socket() as listener:
    listener.bind(("127.0.0.1", 0))
    listener.listen()

    class Server(uvicorn.Server):
        async def startup(self, sockets=None):
            await super().startup(sockets=sockets)
            if self.started:
                (runtime / "review-server-port.txt").write_text(str(listener.getsockname()[1]), encoding="ascii")

    Server(uvicorn.Config(app, log_level="warning", access_log=False)).run(sockets=[listener])
"""


def wait_for_file(file, process, log):
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline and process.poll() is None:
        if file.exists() and (data := file.read_text(encoding="ascii")):
            return data
        time.sleep(0.05)
    pytest.fail(f"{file.name} absent (exit={process.poll()}): {log.read_text(encoding='utf-8', errors='replace')[-2000:]}")


@contextmanager
def isolated_review_server(runtime, log, request_id, phase=""):
    port_file = runtime / "review-server-port.txt"
    port_file.unlink(missing_ok=True)
    env = {**os.environ, "QA_REVIEW_CRASH_PHASE": phase, "QA_REVIEW_CRASH_REQUEST": request_id,
           "OMP_NUM_THREADS": "2", "MKL_NUM_THREADS": "2"}
    with log.open("wb") as output:
        process = subprocess.Popen(
            [sys.executable, "-B", "-c", SERVER], env=env, stdout=output, stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    try:
        yield process, f"http://127.0.0.1:{int(wait_for_file(port_file, process, log))}"
    finally:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=10)


def snapshot(db_path, study_id, request_id):
    with closing(sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True)) as db:
        revision = db.execute("SELECT phien_ban_danh_gia FROM ca_kham WHERE ca_kham_id = ?", (study_id,)).fetchone()[0]
        batch = db.execute("SELECT du_lieu_phan_hoi_json FROM dot_danh_gia WHERE ma_yeu_cau = ?", (request_id,)).fetchone()
        reviews = db.execute(
            "SELECT danh_gia_id FROM danh_gia JOIN hinh_anh USING (hinh_anh_id) WHERE ca_kham_id = ? ORDER BY danh_gia_id",
            (study_id,),
        ).fetchall()
        audit = db.execute(
            "SELECT count(*) FROM nhat_ky_kiem_toan WHERE json_extract(chi_tiet_json, '$.batch_request_id') = ? "
            "AND ten_thuc_the = 'doctor_reviews'", (request_id,),
        ).fetchone()[0]
        assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
    return revision, json.loads(batch[0]) if batch else None, reviews, audit


@pytest.mark.parametrize("phase", ["before_commit", "after_commit"])
def test_review_request_survives_server_restart(phase, tmp_path, bilateral_case):
    from backend.app.security import create_access_token
    from backend.schemas.schemas import BatchReviewResponse

    db_path = Path(os.environ["APP_DB_PATH"]).resolve(strict=True)
    runtime = db_path.parent
    marker = runtime / "review-crash-boundary.txt"
    marker.unlink(missing_ok=True)
    log = tmp_path / "server-before-restart.txt"
    payload = _manual_payload(bilateral_case)
    study_id, request_id = payload["study_id"], payload["request_id"]

    token = create_access_token({"sub": "test-doctor", "uid": "test-doctor"})
    with httpx.Client(headers={"Authorization": f"Bearer {token}"}, timeout=50, trust_env=False) as client:
        with isolated_review_server(runtime, log, request_id, phase) as (process, base):
            lease = client.post(base + f"/api/workspace/cases/{study_id}/lease",
                                json={"tab_id": request_id, "page_instance_id": request_id})
            assert lease.status_code == 200 and lease.json()["granted"] is True, lease.text
            payload.update(lease_token=lease.json()["lease_token"], page_instance_id=request_id)
            with ThreadPoolExecutor(max_workers=1) as executor:
                sending = executor.submit(client.post, base + "/api/reviews/batch", json=payload)
                try:
                    assert wait_for_file(marker, process, log) == phase
                finally:
                    process.kill()
                    process.wait(timeout=10)
                with pytest.raises(httpx.TransportError):
                    sending.result(timeout=10)
        before = snapshot(db_path, study_id, request_id)
        if phase == "before_commit":
            assert before == (0, None, [], 0)
        else:
            assert before[0] == 1 and before[1] and len(before[2]) == before[3] == 2

        with isolated_review_server(runtime, tmp_path / "server-after-restart.txt", request_id) as (_, base):
            retry = client.post(base + "/api/reviews/batch", json=payload)
            assert retry.status_code == 200, retry.text
            ack = retry.json()
            assert ack["status"] == "SUCCESS" and ack["review_revision"] == 1
            assert {review["image_id"] for review in ack["reviews"]} == {bilateral_case["img_l_id"], bilateral_case["img_r_id"]}
            replay = client.post(base + "/api/reviews/batch", json=payload)
            assert replay.status_code == 200 and replay.json() == ack
    after = snapshot(db_path, study_id, request_id)
    assert after[0] == 1
    assert BatchReviewResponse.model_validate(after[1]).model_dump(mode="json") == ack
    assert after[2] == sorted((review["review_id"],) for review in ack["reviews"])
    assert after[3] == 2
    if phase == "after_commit":
        assert after == before
