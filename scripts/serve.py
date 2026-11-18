"""
Dedicated server runner for Ovarian Ultrasound AI System.
Sets up the workstation environment and runs Uvicorn on http://127.0.0.1:8000.
Automatically opens the workstation in the default web browser when ready.
"""

import os
import socket
import sqlite3
import sys
import threading
import time
import warnings
import webbrowser
from pathlib import Path
from urllib.request import urlopen

# Suppress known third-party upstream deprecation warning from timm / torch.jit
warnings.filterwarnings("ignore", category=FutureWarning, message=r".*torch\.jit\.interface.*")


def _xac_dinh_email_quan_tri_vien(duong_dan_co_so_du_lieu: str) -> str:
    """Use the configured administrator email; never invent an identity."""
    configured = os.environ.get("APP_ADMIN_EMAIL", "").strip()
    if configured:
        return configured

    database_uri = f"{Path(duong_dan_co_so_du_lieu).resolve().as_uri()}?mode=ro"
    try:
        connection = sqlite3.connect(database_uri, uri=True)
        try:
            columns = {row[1] for row in connection.execute("PRAGMA table_info(users)")}
            if not {"email", "role"}.issubset(columns):
                raise RuntimeError("The database has no administrator account schema.")

            filters = ["role = ?"]
            parameters = ["ADMIN"]
            if "is_active" in columns:
                filters.append("COALESCE(is_active, 1) = 1")
            if "is_global_admin" in columns:
                filters.append("is_global_admin = 1")
            rows = connection.execute(
                f"SELECT email FROM users WHERE {' AND '.join(filters)}",
                parameters,
            ).fetchall()
        finally:
            connection.close()
    except sqlite3.Error as exc:
        raise RuntimeError("Could not read administrator configuration from database.") from exc

    if len(rows) != 1:
        raise RuntimeError(
            "Could not identify exactly one active global ADMIN in the database; "
            "set APP_ADMIN_EMAIL explicitly. No account was created."
        )

    email = str(rows[0][0] or "").strip().casefold()
    if email.count("@") != 1 or not all(email.split("@", 1)):
        raise RuntimeError("The existing ADMIN has no valid email; set APP_ADMIN_EMAIL explicitly.")
    return email


def la_may_chu_san_sang(url: str = "http://127.0.0.1:8000/api/system/capabilities") -> bool:
    try:
        with urlopen(url, timeout=2.0) as response:
            return response.status == 200
    except (OSError, Exception):
        return False


def cho_may_chu_san_sang(max_wait: float | None = None) -> bool:
    if max_wait is None:
        try:
            max_wait = float(os.environ.get("APP_SERVER_STARTUP_TIMEOUT", "90.0"))
        except (ValueError, TypeError):
            max_wait = 90.0
    deadline = time.monotonic() + max_wait
    while time.monotonic() < deadline:
        if la_may_chu_san_sang():
            return True
        time.sleep(0.5)
    return False


wait_for_server = cho_may_chu_san_sang

# 1. Project directories
project_root = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
os.chdir(project_root)
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from backend.core.google_launcher_config import load_google_launcher_config

load_google_launcher_config(Path(project_root) / ".env.local")

# 2. Windows PyTorch DLL preload safeguard
if sys.platform == "win32":
    import ctypes

    torch_lib = os.path.normpath(
        os.path.join(os.path.dirname(sys.executable), "..", "Lib", "site-packages", "torch", "lib")
    )
    if os.path.isdir(torch_lib):
        try:
            os.add_dll_directory(torch_lib)
            for dll_name in ("vcruntime140.dll", "vcruntime140_1.dll", "msvcp140.dll", "c10.dll"):
                p = os.path.join(torch_lib, dll_name)
                if os.path.isfile(p):
                    ctypes.CDLL(p)
        except Exception:
            pass

# 3. Environment configuration for Workstation Workspace
workspace_data = os.environ.get("APP_DATA_DIR")
if workspace_data:
    workspace_data = os.path.abspath(workspace_data)
else:
    # Single operational DB; a missing file fails below instead of falling back to another DB.
    workspace_data = os.path.join(project_root, "data", "demo_workspace")

workspace_database = os.environ.get("APP_DB_PATH", os.path.join(workspace_data, "ovarian_ai.db"))
if not os.path.isfile(workspace_database):
    raise SystemExit(f"Database is missing at {workspace_database}; one-click startup will not seed or recreate it.")
os.environ["APP_DATA_DIR"] = workspace_data
os.environ["APP_DB_PATH"] = workspace_database
os.environ["DATABASE_URL"] = f"sqlite:///{Path(workspace_database).resolve().as_posix()}"
os.environ["APP_SYNTHETIC_DEMO_MODE"] = "0"
os.environ["HOST"] = "127.0.0.1"

duong_dan_bi_mat_pid = os.path.join(workspace_data, ".patient_pid_hmac_secret")
duong_dan_bi_mat_jwt = os.path.join(workspace_data, ".app_jwt_secret")

if not os.path.isfile(duong_dan_bi_mat_pid) or not os.path.isfile(duong_dan_bi_mat_jwt):
    raise SystemExit("Workspace secrets are missing; one-click startup will not generate replacements.")

with open(duong_dan_bi_mat_pid, encoding="utf-8") as f:
    os.environ["APP_PATIENT_PID_HMAC_SECRET"] = f.read().strip()

with open(duong_dan_bi_mat_jwt, encoding="utf-8") as f:
    os.environ["APP_JWT_SECRET"] = f.read().strip()

try:
    os.environ["APP_ADMIN_EMAIL"] = _xac_dinh_email_quan_tri_vien(workspace_database)
except RuntimeError as exc:
    raise SystemExit(str(exc)) from exc


def cong_dang_duoc_su_dung(port: int = 8000, host: str = "127.0.0.1") -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        return s.connect_ex((host, port)) == 0


is_port_in_use = cong_dang_duoc_su_dung


def mo_trinh_duyet_khi_san_sang(target_url: str = "http://localhost:8000"):
    if cho_may_chu_san_sang():
        print(f"\n[AI Workstation] May chu da san sang! Dang mo giao dien: {target_url}\n")
        webbrowser.open(target_url)
    else:
        print("[AI Workstation] Server chưa sẵn sàng; kiểm tra lỗi trong cửa sổ khởi động.", file=sys.stderr)


open_browser_when_ready = mo_trinh_duyet_khi_san_sang


if __name__ == "__main__":
    if cong_dang_duoc_su_dung(8000):
        if not cho_may_chu_san_sang(max_wait=8.0):
            raise SystemExit("Port 8000 is occupied, but the workstation API is not ready.")
        print("[AI Workstation] May chu dang chay. Dang mo trinh duyet...")
        webbrowser.open("http://localhost:8000")
        sys.exit(0)

    import uvicorn

    print("=" * 72)
    print(" HE THONG HO TRO CHAN DOAN SIEU AM BUONG TRUNG HUMAN-IN-THE-LOOP (AI)")
    print(" Khoa luan Tot nghiep MIS / ITBA - Truong CNTT & Kinh te so (NEU)")
    print(" Hop tac nghien cuu & Thu nghiem: Vinmec Healthcare System")
    print("=" * 72)
    print(" Khoi dong may chu tai: http://127.0.0.1:8000 ...")
    print(" (Trinh duyet web se tu dong bat len khi may chu khoi dong xong)")
    print("=" * 72)

    threading.Thread(target=mo_trinh_duyet_khi_san_sang, daemon=True).start()
    uvicorn.run("backend.app.main:app", host="127.0.0.1", port=8000, log_level="info")
