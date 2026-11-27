import json
import logging
import os
import sqlite3
import sys
from tempfile import gettempdir
from contextlib import closing
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
RUNTIME = Path(os.environ["APP_DATA_DIR"]).resolve(strict=True)
DB = Path(os.environ.get("APP_DB_PATH", RUNTIME / "technical_test.sqlite3")).resolve()
if (
    RUNTIME.parent != Path(gettempdir()).resolve()
    or not RUNTIME.is_dir()
    or RUNTIME.is_relative_to(ROOT)
    or not RUNTIME.name.startswith(("ova-safety-e2e-", "clinical-workstation-e2e-"))
    or DB.parent != RUNTIME
    or DB.suffix not in {".db", ".sqlite3"}
    or os.environ.get("DATABASE_URL")
):
    raise RuntimeError("Browser E2E requires a disposable SQLite runtime in the system temp directory")

os.environ["APP_DATA_DIR"] = str(RUNTIME)
os.environ["APP_DB_PATH"] = str(DB)
os.environ["APP_BACKUP_DIR"] = str(RUNTIME / "backups")
os.environ.setdefault("APP_JWT_SECRET", "test-secret-at-least-32-characters-long-2026")
os.environ.setdefault("APP_PATIENT_PID_HMAC_SECRET", "test-only-patient-id-hmac-key-2026-10-21")
os.environ.setdefault("APP_DOCTOR_FACILITY_ID", "fac-vinmec-times-city")
# These values are forcibly synthetic so a developer's configured production identity is never loaded.
os.environ["APP_ADMIN_EMAIL"] = "admin@example.test"
os.environ["APP_ADMIN_FULL_NAME"] = "Synthetic Test Administrator"
os.environ["GOOGLE_CLIENT_ID"] = "isolated-e2e-google-client"

from backend.app import config

if not DB.exists():
    with closing(sqlite3.connect(":memory:")) as seed, closing(sqlite3.connect(DB)) as target:
        seed.executescript((ROOT / "backend/db/schema_tieng_viet.sql").read_text(encoding="utf-8"))
        seed.backup(target)

from backend.db import database

database.DB_PATH = str(Path(os.environ["APP_DB_PATH"]).resolve())
database.DATABASE_URL = f"sqlite:///{database.DB_PATH}"
database.engine = create_engine(database.DATABASE_URL, connect_args={"check_same_thread": False, "timeout": 30})
database.SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=database.engine)

config.DATA_DIR = str(RUNTIME)
config.UPLOAD_DIR = str(RUNTIME / "uploads")
config.REPORTS_DIR = str(RUNTIME / "reports")
Path(config.UPLOAD_DIR).mkdir(exist_ok=True)
Path(config.REPORTS_DIR).mkdir(exist_ok=True)

from backend.services.google_identity import DinhDanhGoogleDaXacMinh, GoogleIdentityError

_TEST_GOOGLE_IDENTITIES = {
    "e2e-fixture:doctor-b": DinhDanhGoogleDaXacMinh(
        subject="e2e-doctor-b-subject",
        email="doctor-b@example.test",
        email_verified=True,
        hosted_domain=None,
    ),
    "e2e-fixture:doctor": DinhDanhGoogleDaXacMinh(
        subject="e2e-doctor-subject",
        email="doctor@example.test",
        email_verified=True,
        hosted_domain=None,
    ),
    "e2e-fixture:admin": DinhDanhGoogleDaXacMinh(
        subject="e2e-admin-subject",
        email="admin@example.test",
        email_verified=True,
        hosted_domain=None,
    ),
}

# main.py initializes the database during import, so prepare the synthetic
# configured admin before importing it. Startup then performs its normal role
# migration and adds the DOCTOR grant to this same account.
database.Base.metadata.create_all(database.engine)
with database.SessionLocal() as db:
    if not db.query(database.UserModel).filter_by(email="admin@example.test").first():
        admin_user = database.UserModel(
            id="e2e-admin-user",
            email="admin@example.test",
            email_verified=True,
            google_subject="e2e-admin-subject",
            full_name="Synthetic Test Administrator",
            facility_id=None,
            is_active=True,
        )
        admin_user.role = "ADMIN"
        db.add(admin_user)
        db.commit()

from backend.db.clinical_hardening import apply as apply_clinical_hardening

with closing(sqlite3.connect(database.DB_PATH, isolation_level=None)) as connection:
    connection.execute("PRAGMA foreign_keys = ON")
    apply_clinical_hardening(connection)

def _verify_isolated_google_identity(credential, client_id):
    identity = _TEST_GOOGLE_IDENTITIES.get(credential)
    if client_id != config.GOOGLE_CLIENT_ID or identity is None:
        raise GoogleIdentityError("Invalid isolated Google fixture credential.")
    return identity


from backend.app.routers import auth as auth_router

auth_router.xac_minh_token_ma_google = _verify_isolated_google_identity

from backend.app.main import app

with database.SessionLocal() as db:
    doctor = db.query(database.UserModel).filter_by(email="doctor@example.test").first()
    if doctor is None:
        doctor = database.UserModel(
            id="e2e-doctor-user",
            email="doctor@example.test",
            email_verified=True,
            google_subject="e2e-doctor-subject",
            full_name="Synthetic Test Doctor",
            department="Khoa Chẩn đoán Hình ảnh",
            facility_id=os.environ["APP_DOCTOR_FACILITY_ID"],
            is_active=True,
        )
        doctor.role = "DOCTOR"
        db.add(doctor)
        db.flush()
        db.add(database.UserRoleGrantModel(user_id=doctor.id, role="DOCTOR"))
    db.commit()
if __name__ == "__main__":
    import uvicorn

    if os.environ.get("APP_FOLLICLE_SHADOW_MANIFEST"):
        shadow_logger = logging.getLogger("backend.services.follicle_shadow")
        shadow_logger.setLevel(logging.INFO)
        shadow_logger.addHandler(logging.StreamHandler())
        shadow_logger.propagate = False

    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8027"))
    ready_file = os.environ.get("APP_E2E_READY_FILE")

    class IsolatedTestServer(uvicorn.Server):
        async def startup(self, sockets=None):
            await super().startup(sockets=sockets)
            if not self.started or not ready_file:
                return

            ready_path = Path(ready_file).resolve()
            if ready_path.parent != RUNTIME:
                raise RuntimeError("E2E readiness marker must stay inside the isolated runtime.")
            temporary_path = ready_path.with_name(f"{ready_path.name}.{os.getpid()}.tmp")
            temporary_path.write_text(
                json.dumps(
                    {
                        "pid": os.getpid(),
                        "host": host,
                        "port": port,
                        "runtime": str(RUNTIME),
                        "instance_token": os.environ.get("APP_E2E_INSTANCE_TOKEN"),
                    }
                ),
                encoding="utf-8",
            )
            os.replace(temporary_path, ready_path)

    server = IsolatedTestServer(uvicorn.Config(app, host=host, port=port, log_level="warning", access_log=False))
    server.run()
