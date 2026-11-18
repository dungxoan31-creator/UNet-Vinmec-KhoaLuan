import assert from "node:assert/strict";
import test from "node:test";

import {
  acknowledgeUploadRevision,
  themHeadersBanSuaDoiTaiLen,
} from "../frontend/app/upload.js";

test("ordinary image uploads send the lease's current review revision", () => {
  const headers = { "X-Case-Lease-Token": "lease-token" };
  const lease = { expectedRevision: () => 7 };

  const result = themHeadersBanSuaDoiTaiLen(headers, lease, {});

  assert.equal(result["X-Case-Expected-Revision"], "7");
  assert.equal(result["X-Case-Lease-Token"], "lease-token");
});

test("replacement uploads keep their captured revision and image link", () => {
  const lease = { expectedRevision: () => 8 };
  const headers = themHeadersBanSuaDoiTaiLen({}, lease, {
    replacesImageId: "image-old",
    expectedRevision: 6,
  });

  assert.equal(headers["X-Replaces-Image-Id"], "image-old");
  assert.equal(headers["X-Case-Expected-Revision"], "6");
});

test("successful upload acknowledges its new revision before the next write", () => {
  let expectedRevision = 7;
  const lease = {
    acknowledgeRevision(revision) {
      if (!Number.isInteger(revision)) return false;
      expectedRevision = revision;
      return true;
    },
  };
  const pending = {};

  acknowledgeUploadRevision({ review_revision: 8 }, lease, pending);

  assert.equal(expectedRevision, 8);
  assert.equal(pending.review_revision, 8);
});

test("upload revision cannot advance without a server acknowledgment", () => {
  assert.throws(
    () => themHeadersBanSuaDoiTaiLen({}, { expectedRevision: () => null }, {}),
    /revision hiện tại/,
  );
  assert.throws(
    () => acknowledgeUploadRevision({}, { acknowledgeRevision: () => false }, {}),
    /revision mới/,
  );
});
