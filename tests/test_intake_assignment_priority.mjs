import assert from "node:assert/strict";
import fs from "node:fs";
import test from "node:test";
import { execFileSync } from "node:child_process";
import path from "node:path";
import { startIsolatedBrowser } from "./helpers/isolated_browser.cjs";
import { openBusinessSession } from "./helpers/business_session.cjs";

test("intake defaults to my newest-first queue, then sorts the full queue before pagination", { timeout: 120000 }, async () => {
  const server = await startIsolatedBrowser();
  try {
    const page = await server.browser.newPage();
    await openBusinessSession(page, server, "doctor");
    const python = process.env.PYTHON || path.resolve(process.platform === "win32" ? ".venv/Scripts/python.exe" : ".venv/bin/python");
    execFileSync(python, ["-c", `
from datetime import datetime, timedelta
from backend.db.database import ImageModel, PatientModel, ReviewModel, SessionLocal, StudyModel, UserModel
with SessionLocal() as db:
    doctor = db.get(UserModel, 'e2e-doctor-user')
    colleague = UserModel(id='priority-colleague', email='priority-colleague@example.test',
        full_name=doctor.full_name, facility_id=doctor.facility_id, is_active=True)
    colleague.role = 'DOCTOR'
    db.add(colleague)
    db.commit()
    for i in range(24):
        mine = 11 <= i < 22 or i == 22
        owner = doctor.id if mine else 'priority-colleague'
        patient_id = f'priority-{i:02}'
        name = f'Priority {i:02}'
        admitted = datetime(2026, 11, 14) + timedelta(minutes=i)
        db.add(PatientModel(id=patient_id, display_name=name,
            facility_id=doctor.facility_id, received_by_id=None if i >= 22 else owner,
            birth_date='1990-01-01', phone='0900000000',
            gender='female', national_id_hmac=f'synthetic-hmac-{i}', created_at=admitted, updated_at=admitted))
        db.flush()
        visit = StudyModel(id=f'visit-{patient_id}', patient_id=patient_id,
            facility_id=doctor.facility_id, assignee_id=owner, study_date='2026-11-14', created_at=admitted,
            report_status='REVIEWED' if i >= 22 else 'ANALYZED')
        db.add(visit)
        if i >= 22:
            db.flush()
            image_id = f'image-{patient_id}'
            db.add(ImageModel(id=image_id, visit_id=visit.id, filename='synthetic.png', raw_path='test-only',
                              laterality='L', quality_status='ACCEPTED'))
            db.flush()
            db.add(ReviewModel(id=f'review-{patient_id}', image_id=image_id, doctor_user_id=owner,
                               doctor_action='REJECTED_ALL', verified_mask_rle={'shape':[1,1], 'counts':[1], 'first_val':0}))
            db.flush()
            visit.exam_status = 'COMPLETED'
    db.commit()
`], { env: { ...process.env, DATABASE_URL: "", APP_DATA_DIR: server.runtime,
      APP_DB_PATH: path.join(server.runtime, "safety.sqlite3") } });
    await page.evaluate(() => { location.hash = "#intake"; });
    const names = page.locator(".intake-patient-name");
    await names.first().waitFor();
    const label = i => `Priority ${String(i).padStart(2, "0")}`;
    assert.equal(await page.locator("#intakeDoctorScope").inputValue(), "mine");
    assert.deepEqual(await names.allTextContents(), [...Array.from({ length: 11 }, (_, i) => label(21 - i)), label(22)]);
    await page.locator("#intakeDoctorScope").selectOption("all");
    await page.waitForFunction(() => document.querySelectorAll(".intake-patient-name").length === 20);
    assert.deepEqual(await names.allTextContents(), [
      ...Array.from({ length: 11 }, (_, i) => label(21 - i)),
      ...Array.from({ length: 9 }, (_, i) => label(10 - i)),
    ]);
    await page.locator("#patientNext").click();
    await page.waitForFunction(() => document.querySelectorAll(".intake-patient-name").length === 4);
    assert.deepEqual(await names.allTextContents(), [1, 0, 23, 22].map(label));
    assert.deepEqual(await page.locator(".intake-status-pill").allTextContents(),
      ["Chờ khám", "Chờ khám", "Khám xong", "Khám xong"]);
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

    const selectPatient = async term => {
      await page.locator('[data-action="start-exam"]').click();
      await page.locator('#modal [data-action="existing-patient"]').click();
      await page.getByRole("searchbox", { name: "Tìm theo họ tên, CCCD hoặc PID" }).fill(term);
      await page.locator("#modal [data-select-patient]").click();
      await page.locator("#modal [data-intake-step]").getByText("Chọn ca khám").waitFor();
    };
    await selectPatient("Priority 11");
    await page.locator('#modal [data-action="continue-exam"]').click();
    await page.locator("[data-visit-no]").waitFor();
    await page.locator(".dropzone").first().getByText(/20 MiB.*24 MiB/).waitFor();
    await page.locator(".dropzone input[type=file]").first().setInputFiles({
      name: "too-large.png", mimeType: "image/png", buffer: Buffer.alloc(20 * 1024 * 1024 + 1),
    });
    await page.getByText(/không vượt quá 20 MiB/i).waitFor();

    await page.locator('[data-action="change-patient"]').click();
    assert.equal(await page.locator("#patientSearch").inputValue(), "Priority 22");
    await selectPatient("Priority 23");
    await page.locator("#modal").getByText("Khách hàng chưa có ca khám đang thực hiện.").waitFor();
    assert.equal(await page.locator("#modal").getByText("Cần được phân công hồ sơ").count(), 0);
    assert.equal(await page.locator('#modal [data-action="create-exam"]').textContent(), "Tạo ca khám mới");
    await page.keyboard.press("Escape");

    await selectPatient("Priority 22");
    const newVisit = page.waitForResponse(response => response.request().method() === "POST" &&
      new URL(response.url()).pathname === "/api/cases");
    await page.locator('#modal [data-action="create-exam"]').click();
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

test("unified intake only starts a waiting case for the assigned physician", () => {
  const code = fs.readFileSync(path.resolve("frontend/app/intake-window.js"), "utf8");
  assert.match(code, /if \(study\.exam_status === "WAITING" && study\.assignee_id === state\.user\.id\) await changeExamStatus\(/);
});
