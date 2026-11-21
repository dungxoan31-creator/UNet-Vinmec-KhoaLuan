import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const rootDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");

test(".banner[hidden] is not displayed", () => {
  const css = fs.readFileSync(path.join(rootDir, "frontend/css/workspace.css"), "utf8");
  assert.match(css, /\.banner\[hidden\]\s*\{[^}]*display:\s*none/);
});
