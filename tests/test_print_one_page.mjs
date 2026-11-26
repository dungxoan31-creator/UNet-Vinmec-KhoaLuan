import assert from "node:assert/strict";
import fs from "node:fs";
import test from "node:test";

const read = (file) => fs.readFileSync(new URL(`../${file}`, import.meta.url), "utf8").replace(/\r\n/g, "\n");

test("report print clones the saved preview and leaves pagination at normal scale", () => {
  const code = read("frontend/app/report-preview.js");
  const clone = code.indexOf("?.cloneNode(true)");
  const print = code.indexOf("window.print();", clone);
  assert.ok(clone > 0 && print > clone);
  assert.ok(!code.includes("fitPrintRootToOnePage"));
});

test("print uses A4 portrait and consistent margins", () => {
  const css = read("frontend/css/report-preview.css");
  assert.match(css, /@page\s*\{[^}]*size:\s*A4 portrait;[^}]*margin:\s*12mm;/);
});

test("print layout rules stay scoped to #printRoot so they can be measured on screen", () => {
  const css = read("frontend/css/report-preview.css");
  const printBlock = css.slice(css.indexOf("@media print {"), css.indexOf("}\n}", css.indexOf("@media print {")));
  assert.doesNotMatch(printBlock, /#printRoot \./, "#printRoot descendant rules must live outside @media print");
});
