import assert from "node:assert/strict";
import test from "node:test";

import { nhanBanGhiBenhNhan } from "../frontend/app/patient-labels.js";

test("linked legacy case with a withheld display ID is not labeled unlinked", () => {
  assert.equal(
    nhanBanGhiBenhNhan({ patient_linked: true, patient_id: null }),
    "Hồ sơ bệnh nhân đã liên kết; mã định danh chưa thể hiển thị",
  );
});

test("a case without a patient link remains labeled unlinked", () => {
  assert.equal(
    nhanBanGhiBenhNhan({ patient_linked: false, patient_id: null }),
    "Không gắn hồ sơ bệnh nhân",
  );
});
