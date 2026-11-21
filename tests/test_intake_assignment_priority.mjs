import assert from "node:assert/strict";
import fs from "node:fs";
import test from "node:test";
import { execFileSync } from "node:child_process";
import path from "node:path";
import { startIsolatedBrowser } from "./helpers/isolated_browser.cjs";
import { signInWithGoogle } from "./helpers/google_auth_e2e.cjs";

test("intake defaults to my FIFO queue, then sorts the full queue before pagination", { timeout: 120000 }, async () => {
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
            facility_id=doctor.facility_id, received_by_id=None if i >= 22 else owner,
            birth_year=1990, birth_date='1990-01-01', phone='0900000000',
            gender='female', national_id_hmac='synthetic-hmac', created_at=admitted, updated_at=admitted))
        db.flush()
        db.add(StudyModel(id=f'visit-{patient_id}', patient_directory_id=patient_id,
            facility_id=doctor.facility_id, assignee_id=owner, study_date='2026-11-14', created_at=admitted,
            report_status='REVIEWED' if i >= 22 else 'ANALYZED',
            exam_status='COMPLETED' if i >= 22 else 'WAITING'))
    db.commit()
`], { env: { ...process.env, DATABASE_URL: "", APP_DATA_DIR: server.runtime,
      APP_DB_PATH: path.join(server.runtime, "safety.sqlite3") } });
    await page.evaluate(() => { location.hash = "#intake"; });
    const names = page.locator(".intake-patient-name");
    await names.first().waitFor();
    const label = i => `Priority ${String(i).padStart(2, "0")}`;
    assert.equal(await page.locator("#intakeDoctorScope").inputValue(), "mine");
    assert.deepEqual(await names.allTextContents(), Array.from({ length: 12 }, (_, i) => label(i + 11)));
    await page.locator("#intakeDoctorScope").selectOption("all");
    await page.waitForFunction(() => document.querySelectorAll(".intake-patient-name").length === 20);
    assert.deepEqual(await names.allTextContents(), [
      ...Array.from({ length: 11 }, (_, i) => label(i + 11)),
      ...Array.from({ length: 9 }, (_, i) => label(i)),
    ]);
    await page.locator("#patientNext").click();
    await page.waitForFunction(() => document.querySelectorAll(".intake-patient-name").length === 4);
    assert.deepEqual(await names.allTextContents(), [9, 10, 23, 22].map(label));
    assert.deepEqual(await page.locator(".intake-status-pill").allTextContents(),
      ["Chờ khám", "Chờ khám", "Đã khám", "Đã khám"]);
    assert.equal(await page.getByText("Chờ trên 24 giờ").count(), 2);
    assert.equal(await page.locator("[data-select]").count(), 0);
    assert.equal(await page.getByRole("button", { name: "Chỉ xem" }).count(), 3);
    await page.getByRole("button", { name: "Chỉ xem" }).first().click();
    await page.getByRole("heading", { name: "Xem thông tin tiếp nhận" }).waitFor();
    await page.locator("#modal").getByRole("button", { name: "Đóng", exact: true }).last().click();
    for (const width of [1440, 1024, 390]) {
      await page.setViewportSize({ width, height: 900 });
      assert.equal(await page.locator(".intake-patient-list").evaluate(
        el => el.scrollWidth <= el.clientWidth + 1), true, `table fits at ${width}px`);
    }
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.locator('[data-patient-filter="examination_status"]').selectOption("COMPLETED");
    await page.waitForFunction(() => document.querySelectorAll(".intake-patient-name").length === 2);
    assert.deepEqual(await names.allTextContents(), [23, 22].map(label));
    const nameSort = page.locator('[data-intake-sort="display_name"]');
    await nameSort.click();
    await page.waitForFunction(() => document.querySelector('[aria-sort="ascending"] [data-intake-sort="display_name"]'));
    assert.deepEqual(await names.allTextContents(), [22, 23].map(label));
    await page.locator("#patientSearch").fill("Priority 22");
    await page.waitForFunction(() => document.querySelectorAll(".intake-patient-name").length === 1);
    assert.deepEqual(await names.allTextContents(), [label(22)]);
    await page.evaluate(() => { location.hash = "#dashboard"; });
    await page.locator("#dashData").waitFor();
    await page.evaluate(() => { location.hash = "#intake"; });
    await names.first().waitFor();
    assert.equal(await page.locator("#patientSearch").inputValue(), "Priority 22");
    assert.equal(await page.locator("#intakeDoctorScope").inputValue(), "all");
    assert.equal(await page.locator('[data-patient-filter="examination_status"]').inputValue(), "COMPLETED");
    assert.equal(await nameSort.locator("..").getAttribute("aria-sort"), "ascending");

    await page.locator('[data-action="start-intake"]').click();
    await page.locator('#modal [data-action="existing-patient"]').click();
    await page.locator("#intakeWizardSearch").fill("Priority 11");
    await page.waitForFunction(() => document.querySelectorAll(".intake-wizard-list li").length === 1);
    await page.locator("#modal").getByRole("button", { name: "Chọn hồ sơ" }).click();
    await page.locator("#modal").getByRole("button", { name: "Tiếp tục ca khám" }).click();
    await page.locator("[data-visit-no]").waitFor();

    await page.locator('[data-action="change-patient"]').click();
    await page.locator('[data-patient-filter="examination_status"]').selectOption("");
    await page.locator("#intakeDoctorScope").selectOption("all");
    await page.locator("#patientSearch").fill("Priority 11");
    const pendingPatient = page.locator("tr").filter({ hasText: label(11) });
    await pendingPatient.getByText("Đang khám", { exact: true }).waitFor();

    await page.locator('[data-action="start-intake"]').click();
    await page.locator('#modal [data-action="existing-patient"]').click();
    await page.locator("#intakeWizardSearch").fill("Priority 23");
    await page.waitForFunction(() => document.querySelectorAll(".intake-wizard-list li").length === 1);
    await page.locator('#modal [data-pick="0"]').click();
    await page.getByText("Chỉ bác sĩ phụ trách hồ sơ được tạo ca khám mới.").waitFor();
    const denied = await page.evaluate(async () => {
      const { request } = await import("/static/app/api.js");
      try {
        await request("/api/cases", {
          method: "POST",
          headers: { "Idempotency-Key": crypto.randomUUID() },
          body: { patient_directory_id: "priority-23", study_date: "2026-11-21" },
        });
        return 200;
      } catch (error) { return error.status; }
    });
    assert.equal(denied, 403);

    await page.locator('#modal [data-action="intake-back"]').click();
    await page.locator("#intakeWizardSearch").fill("Priority 22");
    await page.waitForFunction(() => document.querySelectorAll(".intake-wizard-list li").length === 1);
    await page.locator('#modal [data-pick="0"]').click();
    const newVisit = page.waitForResponse(response => response.request().method() === "POST" &&
      new URL(response.url()).pathname === "/api/cases");
    await page.locator('#modal [data-wizard-action="create-case"]').click();
    const response = await newVisit;
    assert.equal(response.status(), 200, await response.text());
    const visit = await response.json();
    assert.equal(visit.patient_directory_id, "priority-22");
    assert.notEqual(visit.study_id, "visit-priority-22");
    assert.ok(visit.visit_no);
    const previousVisit = await page.request.get(`${server.base}/api/cases/visit-priority-22`);
    assert.equal(previousVisit.status(), 200);
    const previousCase = await previousVisit.json();
    assert.equal(previousCase.report_status, "REVIEWED");
    assert.equal(previousCase.exam_status, "COMPLETED");
    assert.notEqual(visit.visit_no, previousCase.visit_no);
  } finally {
    await server.close();
  }
});

test("startAndOpen only calls changeExamStatus when the current user is the assignee", () => {
  const code = fs.readFileSync(path.resolve("frontend/app/intake.js"), "utf8");
  assert.match(code, /assignee_id === state\.user\??\.id[\s\S]{0,200}changeExamStatus\(/);
});
