"""
Tests for simulation data seeder.
Author: Nguyen Huu Dung (MIS 65A - NEU)
"""

import sqlite3
from pathlib import Path

from scripts.seed_simulation_data import seed_simulation_cohort


def test_seed_simulation_cohort_populates_all_entities(tmp_path: Path):
    db_file = tmp_path / "test_sim.db"
    uploads_dir = tmp_path / "uploads"
    uploads_dir.mkdir(parents=True, exist_ok=True)

    # Execute seeder
    result = seed_simulation_cohort(
        db_path=db_file,
        upload_dir=uploads_dir,
        case_count=20,
    )

    assert result["status"] == "SUCCESS"
    assert result["cases_seeded"] >= 20
    assert result["images_seeded"] >= 20
    assert result["predictions_seeded"] >= 10
    assert result["reviews_seeded"] >= 10
    assert result["patients_seeded"] >= 15
    assert result["notifications_seeded"] >= 5
    assert result["audit_logs_seeded"] >= 10

    # Verify idempotency by running again
    result_second = seed_simulation_cohort(
        db_path=db_file,
        upload_dir=uploads_dir,
        case_count=20,
    )
    assert result_second["status"] == "SUCCESS"
    # Idempotent run should not double the demo cases
    assert result_second["cases_seeded"] == result["cases_seeded"]


def test_seed_simulation_cohort_verifies_orads_and_demographics(tmp_path: Path):
    db_file = tmp_path / "test_sim_bi.db"
    uploads_dir = tmp_path / "uploads_bi"
    uploads_dir.mkdir(parents=True, exist_ok=True)

    seed_simulation_cohort(
        db_path=db_file,
        upload_dir=uploads_dir,
        case_count=25,
    )

    con = sqlite3.connect(db_file)
    cur = con.cursor()

    # Verify menopausal status is populated for Chart 6
    meno_counts = cur.execute("SELECT menopausal_status, count(*) FROM patients GROUP BY menopausal_status").fetchall()
    meno_dict = dict(meno_counts)
    assert "PRE" in meno_dict
    assert "POST" in meno_dict
    assert meno_dict["PRE"] > 0
    assert meno_dict["POST"] > 0

    # Verify review hitl_feedback contains orads
    reviews = cur.execute("SELECT hitl_feedback, lesion_type, doctor_action FROM reviews").fetchall()
    assert len(reviews) > 0
    orads_found = False
    for fb_text, lesion, action in reviews:
        assert action in ("ACCEPTED_RAW", "MODIFIED", "REJECTED_ALL")
        if fb_text and "O-RADS" in fb_text:
            orads_found = True
    assert orads_found

    con.close()
