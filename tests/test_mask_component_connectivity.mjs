import test from "node:test";
import assert from "node:assert/strict";
import { components } from "../frontend/app/mask-tools.js";

test("diagonal foreground contact is one component, matching OpenCV contours", () => {
  const matNa = new Uint8Array(512 * 512);
  matNa[10 * 512 + 10] = 1;
  matNa[11 * 512 + 11] = 1;
  matNa[50 * 512 + 50] = 1;
  const groups = components(matNa);
  assert.equal(groups.length, 2);
  assert.deepEqual(groups.map(group => group.length).sort(), [1, 2]);
});

test("diagonal neighbours do not wrap across the image edge", () => {
  const matNa = new Uint8Array(512 * 512);
  matNa[10 * 512 + 511] = 1;
  matNa[11 * 512] = 1;
  assert.equal(components(matNa).length, 2);
});
