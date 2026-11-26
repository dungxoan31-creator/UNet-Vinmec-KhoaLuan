import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";

const readApp = name => fs.readFileSync(new URL("../frontend/app/" + name, import.meta.url), "utf8");

test("intake renders patient names as text and redirects old history bookmarks to intake", () => {
  assert.match(readApp("intake.js"), /<strong class="intake-patient-name">/);
  assert.doesNotMatch(readApp("intake.js"), /href="#intake\//);
  assert.doesNotMatch(readApp("navigation.js"), /from "\.\/patients\.js"/);
  assert.match(readApp("navigation.js"), /if \(id\) history\.replaceState\(null, "", "#intake"\);/);
});
