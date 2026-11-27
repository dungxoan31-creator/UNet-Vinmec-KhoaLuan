import assert from "node:assert/strict";
import test from "node:test";
import { startIsolatedBrowser } from "./helpers/isolated_browser.cjs";

test("authentication rejects intake search without a session", { timeout: 120000 }, async () => {
  const server = await startIsolatedBrowser();
  try {
    const response = await fetch(server.base + "/api/patient-directory/search?intake=true&include_identity=true", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ search_text: "001234569999" }),
    });
    assert.equal(response.status, 401);
  } finally {
    await server.close();
  }
});
