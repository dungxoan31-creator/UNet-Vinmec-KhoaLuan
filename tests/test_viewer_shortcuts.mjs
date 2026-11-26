import assert from "node:assert/strict";
import test from "node:test";
import { shortcuts } from "../frontend/app/personal.js";

import {
  getReportShortcutHash,
  isFastAdvanceShortcut,
  isHelpShortcut,
  isOverlayToggleShortcut,
  getOradsShortcutValue,
  isAutoZoomShortcut,
  isUndoShortcut,
} from "../frontend/app/viewer-shortcuts.js";

test("shortcut help names the caliper and both queue directions", () => {
  const help = new Map(shortcuts);
  assert.equal(help.get("C"), "Thước đo caliper");
  assert.equal(help.get("N / Shift + P"), "Ca kế tiếp / trước trong hàng chờ");
});

test("Ctrl+P and Meta+P open a revision-bound report hash for the active study", () => {
  assert.equal(
    getReportShortcutHash({ key: "p", ctrlKey: true }, "study 1/left", 7),
    "#report/study%201%2Fleft?print=1&revision=7",
  );
  assert.equal(
    getReportShortcutHash({ key: "P", metaKey: true }, "study-2", 0),
    "#report/study-2?print=1&revision=0",
  );
});

test("does not consume plain or extra-modifier P keys", () => {
  for (const event of [
    { key: "p" },
    { key: "p", ctrlKey: true, shiftKey: true },
    { key: "p", metaKey: true, altKey: true },
    { key: "x", ctrlKey: true },
  ])
    assert.equal(getReportShortcutHash(event, "study-1"), null);
});

test("does not intercept composition or editable targets", () => {
  const editable = { closest: () => ({}) };
  const contentEditable = { isContentEditable: true, closest: () => null };
  assert.equal(
    getReportShortcutHash({ key: "p", ctrlKey: true, isComposing: true }, "study-1"),
    null,
  );
  assert.equal(
    getReportShortcutHash({ key: "p", ctrlKey: true, target: editable }, "study-1"),
    null,
  );
  assert.equal(
    getReportShortcutHash({ key: "p", ctrlKey: true, target: contentEditable }, "study-1"),
    null,
  );
});

test("does not create an unversioned report route", () => {
  assert.equal(getReportShortcutHash({ key: "p", ctrlKey: true }, "study-1"), null);
  assert.equal(getReportShortcutHash({ key: "p", ctrlKey: true }, "study-1", "3"), null);
  assert.equal(getReportShortcutHash({ key: "p", ctrlKey: true }, "study-1", -1), null);
  assert.equal(getReportShortcutHash({ key: "p", ctrlKey: true }, "study-1", Number.NaN), null);
  assert.equal(getReportShortcutHash({ key: "p", ctrlKey: true }, "", 3), null);
  assert.equal(getReportShortcutHash({ key: "p", ctrlKey: true }, null, 3), null);
});

test("isOverlayToggleShortcut detects plain O and o, rejecting modifiers or editable targets", () => {
  assert.equal(isOverlayToggleShortcut({ key: "o" }), true);
  assert.equal(isOverlayToggleShortcut({ key: "O" }), true);

  assert.equal(isOverlayToggleShortcut({ key: "o", ctrlKey: true }), false);
  assert.equal(isOverlayToggleShortcut({ key: "o", metaKey: true }), false);
  assert.equal(isOverlayToggleShortcut({ key: "o", altKey: true }), false);
  assert.equal(isOverlayToggleShortcut({ key: "o", isComposing: true }), false);

  const editable = { closest: () => ({}) };
  assert.equal(isOverlayToggleShortcut({ key: "o", target: editable }), false);
});

test("isFastAdvanceShortcut detects Shift+Enter, rejecting plain Enter or other modifiers", () => {
  assert.equal(isFastAdvanceShortcut({ key: "Enter", shiftKey: true }), true);
  assert.equal(isFastAdvanceShortcut({ key: "enter", shiftKey: true }), true);

  assert.equal(isFastAdvanceShortcut({ key: "Enter" }), false);
  assert.equal(isFastAdvanceShortcut({ key: "Enter", shiftKey: true, ctrlKey: true }), false);
  assert.equal(isFastAdvanceShortcut({ key: "Enter", shiftKey: true, metaKey: true }), false);

  const editable = { closest: () => ({}) };
  assert.equal(isFastAdvanceShortcut({ key: "Enter", shiftKey: true, target: editable }), false);
});

test("isHelpShortcut detects ? key and rejects editable inputs", () => {
  assert.equal(isHelpShortcut({ key: "?" }), true);
  assert.equal(isHelpShortcut({ key: "?", ctrlKey: true }), false);
  assert.equal(isHelpShortcut({ key: "/", shiftKey: true }), false);

  const editable = { closest: () => ({}) };
  assert.equal(isHelpShortcut({ key: "?", target: editable }), false);
});

test("getOradsShortcutValue needs Alt so bare 1/2/3 stay layer keys, rejecting editable targets", () => {
  for (const key of ["1", "2", "3", "4", "5"]) {
    assert.equal(getOradsShortcutValue({ key }), null, `bare ${key} must not change O-RADS`);
    assert.equal(getOradsShortcutValue({ key, altKey: true }), `O-RADS ${key}`);
  }
  assert.equal(getOradsShortcutValue({ key: "2", altKey: true, ctrlKey: true }), null);
  assert.equal(getOradsShortcutValue({ key: "0", altKey: true }), "O-RADS 0");

  assert.equal(getOradsShortcutValue({ key: "9" }), null);
  assert.equal(getOradsShortcutValue({ key: "1", ctrlKey: true }), null);
  const editable = { closest: () => ({}) };
  assert.equal(getOradsShortcutValue({ key: "1", target: editable }), null);
});

test("isAutoZoomShortcut detects plain A and a", () => {
  assert.equal(isAutoZoomShortcut({ key: "a" }), true);
  assert.equal(isAutoZoomShortcut({ key: "A" }), true);
  assert.equal(isAutoZoomShortcut({ key: "a", ctrlKey: true }), false);
});

test("isUndoShortcut detects plain Z or Ctrl+Z", () => {
  assert.equal(isUndoShortcut({ key: "z" }), true);
  assert.equal(isUndoShortcut({ key: "Z" }), true);
  assert.equal(isUndoShortcut({ key: "z", ctrlKey: true }), true);
  assert.equal(isUndoShortcut({ key: "z", altKey: true }), false);
});
