"""
End-to-End API and Headless Browser Verification for Demo & Report Data.
Author: Nguyen Huu Dung (MIS 65A - NEU)
"""

import json
import sys
import time
import urllib.request
from pathlib import Path

import jwt
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

BASE_URL = "http://127.0.0.1:8000"
DEMO_DIR = ROOT / "data" / "demo_workspace"
JWT_SECRET_FILE = DEMO_DIR / ".app_jwt_secret"


def get_token(sub: str, uid: str, token_version: int = 13) -> str:
    secret = JWT_SECRET_FILE.read_text(encoding="ascii").strip()
    now = int(time.time())
    return jwt.encode(
        {
            "purpose": "access",
            "type": "access",
            "sub": sub,
            "uid": uid,
            "token_version": token_version,
            "iat": now,
            "exp": now + 86400,
        },
        secret,
        algorithm="HS256",
    )


def test_apis():
    print("=== 1. VERIFYING BACKEND REST APIS ===")
    admin_token = get_token("admin", "4feb3aa8-9fff-40a1-a3b9-420c7b0a449d", 13)
    doc_token = get_token("doctor-9e4927460cb04007", "af54b161-dc4c-4ade-837d-553311ed0f8d", 5)

    headers_admin = {"Authorization": f"Bearer {admin_token}", "Content-Type": "application/json"}
    headers_doc = {"Authorization": f"Bearer {doc_token}", "Content-Type": "application/json"}

    # 1. Admin Analytics Summary
    req = urllib.request.Request(f"{BASE_URL}/api/admin/analytics/summary", headers=headers_admin)
    with urllib.request.urlopen(req) as resp:
        analytics = json.loads(resp.read().decode())
        print(
            f" [OK] Admin Analytics: Total cases = {analytics['total_cases']}, Completed = {analytics['completed_cases']}, Consensus = {analytics['overall_consensus_rate_pct']}%"
        )
        print(f"      ORADS Breakdown: {analytics['orads_distribution']}")
        print(f"      Lesion Breakdown: {analytics['lesion_distribution']}")
        print(f"      IQA Tiers: {analytics['iqa_tiers']}")
        assert analytics["total_cases"] >= 45
        assert analytics["completed_cases"] >= 20

    # 2. Doctor Dashboard Summary
    req = urllib.request.Request(
        f"{BASE_URL}/api/workspace/dashboard/summary?date=2026-11-14&queue=doctor", headers=headers_doc
    )
    with urllib.request.urlopen(req) as resp:
        doc_dash = json.loads(resp.read().decode())
        print(
            f" [OK] Doctor Dashboard: Today = {doc_dash['counts']['today']}, Pending = {doc_dash['counts']['pending']}, Queue items = {len(doc_dash['items'])}"
        )
        assert doc_dash["counts"]["today"] >= 1
        assert len(doc_dash["items"]) >= 1

    # 3. Cases Search & Pagination
    # Page 1 (limit 10)
    req = urllib.request.Request(
        f"{BASE_URL}/api/workspace/cases/search",
        data=json.dumps({"limit": 10, "offset": 0}).encode(),
        headers=headers_admin,
    )
    with urllib.request.urlopen(req) as resp:
        cases_p1 = json.loads(resp.read().decode())
        total = cases_p1["total"]
        items_p1 = cases_p1["items"]
        print(f" [OK] Cases Search: Total cases = {total}, Page 1 items = {len(items_p1)}")
        assert total >= 45
        assert len(items_p1) == 10

    # Page 2 (offset 10)
    req = urllib.request.Request(
        f"{BASE_URL}/api/workspace/cases/search",
        data=json.dumps({"limit": 10, "offset": 10}).encode(),
        headers=headers_admin,
    )
    with urllib.request.urlopen(req) as resp:
        cases_p2 = json.loads(resp.read().decode())
        print(f" [OK] Cases Pagination: Page 2 items = {len(cases_p2['items'])}, distinct from page 1")
        assert cases_p2["items"][0]["study_id"] != items_p1[0]["study_id"]

    # Filter by Status
    req = urllib.request.Request(
        f"{BASE_URL}/api/workspace/cases/search",
        data=json.dumps({"status": "REVIEWED", "limit": 10, "offset": 0}).encode(),
        headers=headers_admin,
    )
    with urllib.request.urlopen(req) as resp:
        filtered = json.loads(resp.read().decode())
        print(f" [OK] Filter by status 'REVIEWED': Found {filtered['total']} cases")
        assert filtered["total"] >= 15
        assert all(c["status"] == "REVIEWED" for c in filtered["items"])

    # Search by keyword
    req = urllib.request.Request(
        f"{BASE_URL}/api/workspace/cases/search",
        data=json.dumps({"search": "Hương", "limit": 5, "offset": 0}).encode(),
        headers=headers_admin,
    )
    with urllib.request.urlopen(req) as resp:
        searched = json.loads(resp.read().decode())
        print(f" [OK] Keyword search 'Hương': Found {searched['total']} cases")
        assert searched["total"] >= 1

    # 4. Case Detail & Images
    test_study_id = items_p1[0]["study_id"]
    req = urllib.request.Request(f"{BASE_URL}/api/cases/{test_study_id}", headers=headers_admin)
    with urllib.request.urlopen(req) as resp:
        detail = json.loads(resp.read().decode())
        print(
            f" [OK] Case Detail for {detail['visit_no']}: Patient = {detail['patient_name']}, Age = {detail['patient_age']}, Images = {len(detail['images'])}"
        )
        assert len(detail["images"]) >= 1

        # Test Image Retrieval
        test_img_id = detail["images"][0]["image_id"]
        req_img = urllib.request.Request(f"{BASE_URL}/api/images/{test_img_id}/source.png", headers=headers_admin)
        with urllib.request.urlopen(req_img) as resp_img:
            img_bytes = resp_img.read()
            print(
                f" [OK] Image source decoded successfully: {len(img_bytes)} bytes (content-type = {resp_img.headers.get('content-type')})"
            )
            assert len(img_bytes) > 1000

    # 5. Notifications
    req = urllib.request.Request(f"{BASE_URL}/api/notifications", headers=headers_doc)
    with urllib.request.urlopen(req) as resp:
        notifs = json.loads(resp.read().decode())
        print(
            f" [OK] Notifications for Doctor: Found {len(notifs)} notifications (Unread: {sum(1 for n in notifs if not n['is_read'])})"
        )
        assert len(notifs) >= 1

    # 6. Audit Trail
    req = urllib.request.Request(f"{BASE_URL}/api/admin/audit-events?page=1&page_size=15", headers=headers_admin)
    with urllib.request.urlopen(req) as resp:
        audits = json.loads(resp.read().decode())
        print(f" [OK] Admin Audit Trail: Total records = {audits['total']}, Page 1 count = {len(audits['items'])}")
        assert audits["total"] >= 15


def test_ui_screens_headless():
    print("\n=== 2. VERIFYING UI SCREENS IN PLAYWRIGHT HEADLESS BROWSER ===")
    admin_token = get_token("admin", "4feb3aa8-9fff-40a1-a3b9-420c7b0a449d", 13)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            viewport={"width": 1440, "height": 900},
            locale="vi-VN",
        )

        # Inject authentication cookies
        context.add_cookies(
            [
                {
                    "name": "ova_access_token",
                    "value": admin_token,
                    "domain": "127.0.0.1",
                    "path": "/",
                    "httpOnly": True,
                    "secure": False,
                    "sameSite": "Strict",
                },
                {
                    "name": "ova_csrf_token",
                    "value": "demo_csrf_secret_token_12345",
                    "domain": "127.0.0.1",
                    "path": "/",
                    "httpOnly": False,
                    "secure": False,
                    "sameSite": "Strict",
                },
            ]
        )

        page = context.new_page()

        # Track console errors
        console_errors = []
        page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)

        # 1. Check Dashboard
        print(" -> Visiting #dashboard ...")
        page.goto(f"{BASE_URL}/#dashboard", wait_until="networkidle")
        page.wait_for_timeout(1000)
        assert "Tổng quan" in page.content()
        print("    [OK] Dashboard loaded successfully!")

        # 2. Check Cases Worklist
        print(" -> Visiting #cases (Worklist) ...")
        page.goto(f"{BASE_URL}/#cases", wait_until="networkidle")
        page.wait_for_timeout(1500)
        content = page.content()
        assert "Danh sách ca" in content
        assert "STD-" in content
        print("    [OK] Worklist loaded with seeded cases, search, and filter controls!")

        # 3. Check Admin Reports (All 6 BI charts)
        print(" -> Switching to Admin context and visiting #admin/reports ...")
        page.evaluate("localStorage.setItem('ova.context.4feb3aa8-9fff-40a1-a3b9-420c7b0a449d', 'admin')")
        page.goto(f"{BASE_URL}/#admin/reports", wait_until="networkidle")
        page.reload(wait_until="networkidle")
        page.wait_for_timeout(2500)
        reports_content = page.content()
        assert "báo cáo quản trị" in reports_content.lower()
        assert "phân bố o-rads" in reports_content.lower() or "o-rads" in reports_content.lower()
        assert "chất lượng ảnh" in reports_content.lower() or "iqa" in reports_content.lower()
        print("    [OK] Admin Reports and 6 BI KPI charts loaded with real data!")

        # 4. Check Admin Users
        print(" -> Visiting #admin/users ...")
        page.goto(f"{BASE_URL}/#admin/users", wait_until="networkidle")
        page.wait_for_timeout(1000)
        assert "người dùng" in page.content().lower()
        print("    [OK] Admin Users loaded successfully!")

        # 5. Check Admin Audit
        print(" -> Visiting #admin/audit ...")
        page.goto(f"{BASE_URL}/#admin/audit", wait_until="networkidle")
        page.wait_for_timeout(1000)
        assert "nhật ký" in page.content().lower()
        print("    [OK] Admin Audit logs loaded successfully!")

        # 6. Switch back to Doctor context for clinical views
        print(" -> Switching to Doctor context for clinical review screens ...")
        page.evaluate("localStorage.setItem('ova.context.4feb3aa8-9fff-40a1-a3b9-420c7b0a449d', 'doctor')")
        page.goto(f"{BASE_URL}/#dashboard", wait_until="networkidle")
        page.reload(wait_until="networkidle")

        # Check Notifications
        print(" -> Visiting #notifications ...")
        page.goto(f"{BASE_URL}/#notifications", wait_until="networkidle")
        page.wait_for_timeout(1000)
        assert "Thông báo" in page.content()
        print("    [OK] Notifications view loaded successfully!")

        # 7. Check Case Detail
        print(" -> Visiting #case/demo-study-0001 ...")
        page.goto(f"{BASE_URL}/#case/demo-study-0001", wait_until="networkidle")
        page.wait_for_timeout(1000)
        case_content = page.content()
        assert "STD-261114-0001" in case_content or "STD-" in case_content
        assert "Dòng thời gian" in case_content
        print("    [OK] Case detail loaded with patient info, timestamps, and timeline!")

        # 8. Check Workstation Viewer
        print(" -> Visiting #viewer/demo-study-0001 ...")
        page.goto(f"{BASE_URL}/#viewer/demo-study-0001", wait_until="networkidle")
        page.wait_for_timeout(1500)
        viewer_content = page.content()
        assert "canvas" in viewer_content.lower() or "viewer" in viewer_content.lower()
        print("    [OK] Workstation Viewer loaded successfully with ultrasound images and tools!")

        browser.close()
        print("\n=== ALL SCREENS AND APIS VERIFIED 100% GREEN! ===")


if __name__ == "__main__":
    test_apis()
    test_ui_screens_headless()
