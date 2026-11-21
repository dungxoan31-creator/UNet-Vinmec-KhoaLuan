import assert from "node:assert/strict";
import test from "node:test";
import { icon } from "../frontend/app/ui.js";

test("ui.js contains edit, trash, and stethoscope SVG icons", () => {
  const editSvg = icon("edit");
  const trashSvg = icon("trash");
  const stethoscopeSvg = icon("stethoscope");
  assert.match(editSvg, /<svg.*<path/);
  assert.notEqual(editSvg, icon("file"), "edit icon must not fallback to file icon");
  assert.match(trashSvg, /<svg.*<path/);
  assert.notEqual(trashSvg, icon("file"), "trash icon must not fallback to file icon");
  assert.match(stethoscopeSvg, /<svg.*<path/);
  assert.notEqual(stethoscopeSvg, icon("file"), "stethoscope icon must not fallback to file icon");
});
