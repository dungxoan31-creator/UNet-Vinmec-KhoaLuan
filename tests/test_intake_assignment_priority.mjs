import assert from "node:assert/strict";
import test from "node:test";
import { execFileSync } from "node:child_process";
import path from "node:path";
import { startIsolatedBrowser } from "./helpers/isolated_browser.cjs";
import { signInWithGoogle } from "./helpers/google_auth_e2e.cjs";

test("real intake API keeps my pending cases first and completed cases on the last page", { timeout: 120000 }, async () => {
  const server = await startIsolatedBrowser();
  try {
    const page = await server.browser.newPage();
    await signInWithGoogle(page, server.base, "doctor");
    const python = process.env.PYTHON || path.resolve(process.platform === "win32" ? ".venv/Scripts/python.exe" : ".venv/bin/python");
    execFileSync(python, ["-c", `
from datetime import datetime, timedelta
from backend.db.database import SessionLocal, UserModel, PatientDirectoryModel, StudyModel
with SessionLocal() as db:
    doctor = db.get(UserModel, 'e2e-doctor-user')
    db.add(UserModel(id='priority-colleague', username='priority-colleague',
        full_name=doctor.full_name, role='DOCTOR', facility_id=doctor.facility_id, is_active=True))
    db.flush()
    for i in range(24):
        mine = 11 <= i < 22 or i == 22
        owner = doctor.id if mine else 'priority-colleague'
        patient_id = f'priority-{i:02}'
        name = f'Priority {i:02}'
        admitted = datetime(2026, 11, 14) + timedelta(minutes=i)
        db.add(PatientDirectoryModel(id=patient_id, display_name=name,
            facility_id=doctor.facility_id, received_by_id=owner,
            birth_year=1990, birth_date='1990-01-01', phone='0900000000',
            gender='female', national_id_hmac='synthetic-hmac', created_at=admitted))
        db.flush()
        db.add(StudyModel(id=f'visit-{patient_id}', patient_directory_id=patient_id,
            facility_id=doctor.facility_id, assignee_id=owner, study_date='2026-11-14', created_at=admitted,
            status='REVIEWED' if i >= 22 else 'ANALYZED'))
    db.commit()
`], { env: { ...process.env, DATABASE_URL: "", APP_DATA_DIR: server.runtime,
      APP_DB_PATH: path.join(server.runtime, "safety.sqlite3") } });
    await page.evaluate(() => { location.hash = "#intake"; });
    const names = page.locator(".intake-patient-name");
    await names.first().waitFor();
    const label = i => `Priority ${String(i).padStart(2, "0")}`;
    assert.deepEqual(await names.allTextContents(), [
      ...Array.from({ length: 11 }, (_, i) => label(i + 11)),
      ...Array.from({ length: 9 }, (_, i) => label(i)),
    ]);
    await page.locator("#patientNext").click();
    await page.waitForFunction(() => document.querySelectorAll(".intake-patient-name").length === 4);
    assert.deepEqual(await names.allTextContents(), [9, 10, 23, 22].map(label));
    assert.deepEqual(await page.locator(".intake-status-pill").allTextContents(),
      ["Đang chờ khám", "Đang chờ khám", "Đã khám", "Đã khám"]);
    assert.equal(await page.locator("[data-select]").count(), 0);
    assert.equal(await page.locator("[data-view-case]").count(), 4);
    for (const width of [1440, 1024, 390]) {
      await page.setViewportSize({ width, height: 900 });
      assert.equal(await page.locator(".intake-patient-list").evaluate(
        el => el.scrollWidth <= el.clientWidth + 1), true, `table fits at ${width}px`);
    }
    await page.locator('[data-patient-filter="examination_status"]').selectOption("EXAMINED");
    await page.waitForFunction(() => document.querySelectorAll(".intake-patient-name").length === 2);
    assert.deepEqual(await names.allTextContents(), [23, 22].map(label));
    await page.locator("#patientSearch").fill("Priority 22");
    await page.waitForFunction(() => document.querySelectorAll(".intake-patient-name").length === 1);
    assert.deepEqual(await names.allTextContents(), [label(22)]);

    await page.getByRole("button", { name: "Khách hàng cũ" }).click({ timeout: 5000 });
    await page.getByRole("heading", { name: "Tiếp nhận khách hàng cũ" }).waitFor();
    await page.locator("#patientSearch").fill("Priority 11");
    await page.waitForFunction(() => document.querySelectorAll(".intake-patient-name").length === 1);
    const pendingPatient = page.locator("tr").filter({ hasText: label(11) });
    await pendingPatient.getByRole("button", { name: "Tiếp tục lượt khám" }).click();
    await page.waitForURL("**/#viewer/visit-priority-11");

    await page.evaluate(() => { location.hash = "#intake"; });
    await page.getByRole("button", { name: "Khách hàng cũ" }).click();
    await page.locator("#patientSearch").fill("Priority 23");
    const otherPatient = page.locator("tr").filter({ hasText: label(23) });
    await otherPatient.waitFor();
    assert.equal(await otherPatient.getByRole("button", { name: "Tạo lượt khám mới" }).count(), 0);

    await page.locator("#patientSearch").fill("Priority 22");
    const myPatient = page.locator("tr").filter({ hasText: label(22) });
    const newVisit = page.waitForResponse(response => response.request().method() === "POST" &&
      new URL(response.url()).pathname === "/api/cases");
    await myPatient.getByRole("button", { name: "Tạo lượt khám mới" }).click();
    const response = await newVisit;
    assert.equal(response.status(), 200, await response.text());
    const visit = await response.json();
    assert.equal(visit.patient_directory_id, "priority-22");
    assert.notEqual(visit.study_id, "visit-priority-22");
    assert.ok(visit.visit_no);
    const previousVisit = await page.request.get(`${server.base}/api/cases/visit-priority-22`);
    assert.equal(previousVisit.status(), 200);
    const previousCase = await previousVisit.json();
    assert.equal(previousCase.status, "REVIEWED");
    assert.notEqual(visit.visit_no, previousCase.visit_no);
  } finally {
    await server.close();
  }
});
