import assert from "node:assert/strict";
import test from "node:test";
import {
  validatePid,
  validateFullName,
  validateBirthYear,
  validateBirthDate,
  validatePhone,
  validateGender,
  validateHometown,
  validateStudyDate,
  validateMeasurement,
  validateNationalId,
  ageOn,
} from "../frontend/app/form-validator.js";

test("validatePid enforces 9 digits and unicity", () => {
  assert.equal(validatePid("100000001", { existingPids: ["100000001"] }).valid, false);
  assert.equal(validatePid("100000001", { existingPids: ["100000001"], currentPid: "100000001" }).valid, true);
  assert.equal(validatePid("12345678", { existingPids: [] }).valid, false);
  assert.equal(validatePid("1234567890", { existingPids: [] }).valid, false);
  assert.equal(validatePid("100000005", { existingPids: ["100000001"] }).valid, true);
  assert.equal(validatePid("", { existingPids: [] }).valid, false);
  assert.equal(validatePid("PID-2610-8A12", { existingPids: [] }).valid, true);
  assert.equal(validatePid("PID-2611-0001", { existingPids: ["PID-2611-0001"] }).valid, false);
  assert.equal(validatePid("PID-2611-0001", { existingPids: ["PID-2611-0001"], currentPid: "PID-2611-0001" }).valid, true);
});

test("validateFullName checks length and presence", () => {
  assert.equal(validateFullName("").valid, false);
  assert.equal(validateFullName("   ").valid, false);
  assert.equal(validateFullName("A").valid, false);
  assert.equal(validateFullName("Nguyễn Văn A").valid, true);
});

test("validateBirthYear calculates correct age", () => {
  const res = validateBirthYear(1994, 2026);
  assert.equal(res.valid, true);
  assert.equal(res.age, 32);
  assert.equal(validateBirthYear(1890, 2026).valid, false);
  assert.equal(validateBirthYear(2030, 2026).valid, false);
  assert.equal(validateBirthYear("abc", 2026).valid, false);
});

test("ageOn calculates exact age from birth date and exam date", () => {
  assert.equal(ageOn("1990-12-15", "2026-11-21"), 35);
  assert.equal(ageOn("1990-01-01", "2026-11-21"), 36);
  assert.equal(ageOn("1990-11-21", "2026-11-21"), 36);
  assert.equal(ageOn("1990-11-22", "2026-11-21"), 35);
  assert.equal(ageOn(null, "2026-11-21"), null);
});

test("validatePhone cleans Vietnamese numbers", () => {
  const res = validatePhone("0912 345 678");
  assert.equal(res.valid, true);
  assert.equal(res.cleanPhone, "0912345678");
  assert.equal(validatePhone("123").valid, false);
  assert.equal(validatePhone("+84 987 654 321").valid, true);
});

test("validateGender requires valid category", () => {
  assert.equal(validateGender("female").valid, true);
  assert.equal(validateGender("male").valid, true);
  assert.equal(validateGender("other").valid, true);
  assert.equal(validateGender("unknown").valid, true);
  assert.equal(validateGender("invalid").valid, false);
  assert.equal(validateGender("").valid, false);
});

test("validateHometown validates string length", () => {
  assert.equal(validateHometown("Hà Nội").valid, true);
  assert.equal(validateHometown("").valid, false);
});

test("validateStudyDate ensures valid date string", () => {
  assert.equal(validateStudyDate("2026-11-02T10:00").valid, true);
  assert.equal(validateStudyDate("").valid, false);
  assert.equal(validateStudyDate("invalid-date").valid, false);
});

test("validateMeasurement checks boundaries", () => {
  assert.equal(validateMeasurement(45, { min: 0, max: 500 }).valid, true);
  assert.equal(validateMeasurement(-5, { min: 0, max: 500 }).valid, false);
  assert.equal(validateMeasurement(600, { min: 0, max: 500 }).valid, false);
});

test("validateNationalId validates CCCD and Passport format", () => {
  assert.equal(validateNationalId("001200001234").valid, true);
  assert.equal(validateNationalId("001 200 001 234").cleanId, "001200001234");
  assert.equal(validateNationalId("123456789").valid, true);
  assert.equal(validateNationalId("B1234567").valid, true);
  assert.equal(validateNationalId("C12345678").valid, true);
  assert.equal(validateNationalId("12345").valid, false);
  assert.equal(validateNationalId("invalid_id").valid, false);
  assert.equal(validateNationalId("", { required: false }).valid, true);
  assert.equal(validateNationalId("", { required: true }).valid, false);
});

test("validateBirthDate validates date range and formatting (H4)", () => {
  assert.equal(validateBirthDate("1990-05-15").valid, true);
  assert.equal(validateBirthDate("").valid, false);
  assert.equal(validateBirthDate("invalid-date").valid, false);
  assert.equal(validateBirthDate("1899-12-31").valid, false);
  assert.equal(validateBirthDate("2099-01-01").valid, false);
});

test("attachPatientValidation attaches birth_date and national_id rules (H4)", async () => {
  const fs = await import("node:fs");
  const path = await import("node:path");
  const file = fs.existsSync(path.resolve("frontend/app/intake-window.js"))
    ? path.resolve("frontend/app/intake-window.js")
    : path.resolve("frontend/app/intake.js");
  const intakeCode = fs.readFileSync(file, "utf8");
  assert.match(intakeCode, /attachInlineValidation\(form,\s*\{[\s\S]*?birth_date:\s*validateBirthDate/);
  assert.match(intakeCode, /national_id:\s*\(value,\s*input\)\s*=>/);
});
