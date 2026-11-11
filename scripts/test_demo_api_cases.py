import os
import sys

# Point to demo db before loading database module
demo_db_path = os.path.abspath("data/demo_workspace/ovarian_ai.db")
os.environ["DATABASE_URL"] = f"sqlite:///{demo_db_path}"
os.environ.setdefault("APP_ADMIN_EMAIL", "admin@vinmec.com")
os.environ.setdefault("APP_JWT_SECRET", "production-ready-jwt-secret-key-32-chars-minimum")
os.environ.setdefault("APP_PATIENT_PID_HMAC_SECRET", "production-ready-hmac-secret-key-32-chars-min")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.security import create_access_token
from backend.db.database import SessionLocal, StudyModel, UserModel

db = SessionLocal()
doctor = db.query(UserModel).filter_by(role="DOCTOR", is_active=True).first()
if not doctor:
    # Look for any user with DOCTOR role
    doctor = db.query(UserModel).filter_by(role="DOCTOR").first()
    if doctor:
        doctor.is_active = True
        doctor.email_verified = True
        db.commit()

# Ensure facility matches studies
study_count = db.query(StudyModel).count()
print(f"Total studies in DB: {study_count}")

# Check doctor facility
print(f"Doctor: id={doctor.id}, username={doctor.username}, role={doctor.role}, facility_id={doctor.facility_id}")

# Create token
token = create_access_token(
    data={
        "sub": doctor.username,
        "role": "DOCTOR",
        "user_id": doctor.id,
        "uid": doctor.id,
        "facility_id": doctor.facility_id,
    }
)
db.close()

client = TestClient(app)
response = client.get("/api/cases", headers={"Authorization": f"Bearer {token}"})
print(f"GET /api/cases status: {response.status_code}")
if response.status_code == 200:
    cases = response.json()
    print(f"Cases returned count: {len(cases)}")
    print(f"First case sample: {cases[0] if cases else None}")
else:
    print(f"Error: {response.text}")
