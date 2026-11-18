import assert from "node:assert/strict";
import test from "node:test";
import { modelStatusLabel } from "../frontend/app/admin-models.js";

test("model labels separate native implementation, research and serving", () => {
  assert.equal(modelStatusLabel({ integration_status: "NATIVE_NOT_IMPLEMENTED" }), "Chưa tích hợp suy luận độc lập");
  assert.equal(modelStatusLabel({ integration_status: "NOT_LOADED", research_only: true }), "Chưa nạp · chỉ kiểm chứng kỹ thuật");
  assert.equal(modelStatusLabel({ integration_status: "LOADED_RESEARCH", is_loaded: true }), "Đã nạp cho kiểm chứng kỹ thuật");
  assert.equal(modelStatusLabel({ integration_status: "LOADED_SERVING", is_loaded: true }), "Mô hình phục vụ đã nạp");
  assert.equal(modelStatusLabel({ is_candidate: true }), "Candidate metadata — không dùng suy luận");
  assert.equal(modelStatusLabel({ is_loaded: false }), "Chưa nạp");
});
