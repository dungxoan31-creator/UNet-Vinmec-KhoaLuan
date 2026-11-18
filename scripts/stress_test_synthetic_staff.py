"""
Stress test for synthetic staff: seeds 50,000 records, measures query latencies,
and restores the database to the 5,000 default dataset.
"""

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.app.routers.auth import get_system_users
from backend.db.database import SessionLocal, UserModel
from backend.services.synthetic_staff import SyntheticStaffSeeder


def run_stress_test():
    with SessionLocal() as db:
        seeder = SyntheticStaffSeeder(db, seed=42)

        print("[Stress Test] Seeding 50,000 synthetic staff records...")
        t0 = time.perf_counter()
        summary_50k = seeder.seed(count=50000, batch_size=5000)
        t_seed = time.perf_counter() - t0
        print(f"[Stress Test] Seeded {summary_50k.total_generated:,} records in {t_seed:.2f} seconds.")

        admin_user = db.query(UserModel).filter(UserModel.role == "ADMIN").first()
        if not admin_user:
            raise RuntimeError("Admin user not found.")

        # 1. Paginated query on 50,000 rows
        t_start = time.perf_counter()
        page1 = get_system_users(page=1, page_size=25, current_user=admin_user, db=db)
        t_page1 = (time.perf_counter() - t_start) * 1000
        print(f"[Query Latency] Page 1 (25 rows) from {page1['total']:,} total rows: {t_page1:.1f}ms")

        # 2. Deep pagination (Page 1000) on 50,000 rows
        t_start = time.perf_counter()
        page1000 = get_system_users(page=1000, page_size=25, current_user=admin_user, db=db)
        t_page1000 = (time.perf_counter() - t_start) * 1000
        print(f"[Query Latency] Deep Page 1000 (25 rows) from {page1000['total']:,} total rows: {t_page1000:.1f}ms")

        # 3. Search query
        t_start = time.perf_counter()
        search_res = get_system_users(page=1, page_size=25, q="Nguyễn", current_user=admin_user, db=db)
        t_search = (time.perf_counter() - t_start) * 1000
        print(f"[Query Latency] Search 'Nguyễn' (matched {search_res['total']:,}): {t_search:.1f}ms")

        # 4. Department filter
        t_start = time.perf_counter()
        dept_res = get_system_users(
            page=1, page_size=25, department="Khoa Chẩn đoán Hình ảnh", current_user=admin_user, db=db
        )
        t_dept = (time.perf_counter() - t_start) * 1000
        print(f"[Query Latency] Filter by Department (matched {dept_res['total']:,}): {t_dept:.1f}ms")

        # 5. Status filter
        t_start = time.perf_counter()
        status_res = get_system_users(page=1, page_size=25, status="LOCKED", current_user=admin_user, db=db)
        t_status = (time.perf_counter() - t_start) * 1000
        print(f"[Query Latency] Filter by Status LOCKED (matched {status_res['total']:,}): {t_status:.1f}ms")

        # 6. Return database to default 5,000 records
        print("\n[Stress Test] Returning database to default 5,000 records...")
        seeder.seed(count=5000, batch_size=2500)
        final_count = seeder.get_existing_synthetic_count()
        print(f"[Stress Test] Database restored to {final_count:,} records.")


if __name__ == "__main__":
    run_stress_test()
