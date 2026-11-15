import assert from "node:assert/strict";
import fs from "node:fs";
import test from "node:test";

const read = (file) => fs.readFileSync(new URL(`../${file}`, import.meta.url), "utf8").replace(/\r\n/g, "\n");

test("report print fits the form to one page before opening the print dialog", () => {
  const code = read("frontend/app/report-preview.js");
  const fit = code.indexOf("fitPrintRootToOnePage(print);");
  const print = code.indexOf("window.print();", fit);
  assert.ok(fit > 0 && print > fit, "fitPrintRootToOnePage must run immediately before window.print()");
});

test("print-fit measures the same printable area as the CSS @page rule", () => {
  const css = read("frontend/css/report-preview.css");
  const page = css.match(/@page\s*\{[^}]*size:\s*A4 portrait;[^}]*margin:\s*(\d+)mm;/);
  assert.ok(page, "@page must declare A4 portrait with a mm margin");
  const margin = Number(page[1]);
  const fit = read("frontend/app/print-fit.js");
  assert.match(fit, new RegExp(`PRINTABLE_WIDTH_MM = ${210 - 2 * margin};`));
  assert.match(fit, new RegExp(`PRINTABLE_HEIGHT_MM = ${297 - 2 * margin};`));
});

test("print layout rules stay scoped to #printRoot so they can be measured on screen", () => {
  const css = read("frontend/css/report-preview.css");
  const printBlock = css.slice(css.indexOf("@media print {"), css.indexOf("}\n}", css.indexOf("@media print {")));
  assert.doesNotMatch(printBlock, /#printRoot \./, "#printRoot descendant rules must live outside @media print");
});
