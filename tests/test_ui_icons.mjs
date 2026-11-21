import assert from "node:assert/strict";
import test from "node:test";
import fs from "node:fs";
import path from "node:path";
import { icon } from "../frontend/app/ui.js";

test("ui.js contains edit, trash, stethoscope, zoom, expand, and redo SVG icons", () => {
  for (const name of ["edit", "trash", "stethoscope", "zoom", "expand", "redo"]) {
    const svg = icon(name);
    assert.match(svg, /<svg.*<path/);
    assert.notEqual(svg, icon("file"), `${name} icon must not fallback to file icon`);
  }
});

test("viewer primaryTools, historyTools, and advancedTools have distinct icons within each group", () => {
  const viewerCode = fs.readFileSync(path.resolve("frontend/app/viewer.js"), "utf8");
  const extractTools = (varName) => {
    const match = viewerCode.match(new RegExp(`const ${varName} = \\[(\\s*\\[[^\\]]+\\],?\\s*)+\\];`));
    assert.ok(match, `${varName} array must be present`);
    const entries = [...match[0].matchAll(/\["([^"]+)",\s*"([^"]+)",\s*"([^"]+)"\]/g)];
    return entries.map((m) => ({ tool: m[1], icon: m[2], label: m[3] }));
  };
  const primary = extractTools("primaryTools");
  const history = extractTools("historyTools");
  const advanced = extractTools("advancedTools");

  const primaryIcons = primary.map((t) => t.icon);
  assert.equal(
    new Set(primaryIcons).size,
    primaryIcons.length,
    `primaryTools icons must be unique: ${primaryIcons}`,
  );

  const historyIcons = history.map((t) => t.icon);
  assert.equal(
    new Set(historyIcons).size,
    historyIcons.length,
    `historyTools icons must be unique: ${historyIcons}`,
  );

  const advancedIcons = advanced.map((t) => t.icon);
  assert.equal(
    new Set(advancedIcons).size,
    advancedIcons.length,
    `advancedTools icons must be unique: ${advancedIcons}`,
  );
});
