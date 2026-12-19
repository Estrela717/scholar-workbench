/** Cold-cache library navigation, using a local service with an emulated link. */
import { chromium } from "playwright";
import assert from "node:assert/strict";
import fs from "node:fs/promises";
import path from "node:path";

const phase = process.argv[2] || "split";
assert.ok(["before", "split"].includes(phase));
const root = process.env.SCHOLAR_TEST_URL || "http://127.0.0.1:8775";
assert.match(root, /^http:\/\/127\.0\.0\.1:\d+$/);
const out = path.resolve("artifacts/national");
await fs.mkdir(out, { recursive: true });
const browser = await chromium.launch({
  channel: process.env.PW_CHANNEL || "msedge",
  headless: true,
});
const samples = [];
const profile = {
  latency: 80,
  downloadThroughput: 500000,
  uploadThroughput: 250000,
  offline: false,
};
const record = { phase, browser: browser.version(), profile, samples };
try {
  for (let i = 0; i < 5; i++) {
    const page = await browser.newPage({
      viewport: { width: 1366, height: 768 },
      locale: "zh-CN",
    });
    const client = await page.context().newCDPSession(page);
    await client.send("Network.enable");
    await client.send("Network.setCacheDisabled", { cacheDisabled: true });
    await client.send("Network.emulateNetworkConditions", profile);
    await page.addInitScript(() => {
      const observer = new MutationObserver(() => {
        if (document.querySelector(".shelf-row")) {
          window.firstLibraryRow = performance.now();
          observer.disconnect();
        }
      });
      observer.observe(document, { subtree: true, childList: true });
    });
    const names = [];
    page.on("request", (r) => {
      if (r.resourceType() === "script") names.push(new URL(r.url()).pathname);
    });
    await page.goto(root, { waitUntil: "domcontentloaded" });
    await page.locator(".shelf-row").first().waitFor();
    const sample = await page.evaluate(() => {
      const entries = performance.getEntriesByType("resource");
      const sum = (pattern) =>
        entries
          .filter((e) => pattern.test(e.name))
          .reduce((s, e) => s + e.encodedBodySize, 0);
      return {
        first_row_ms: Math.round(window.firstLibraryRow),
        js: sum(/\.js$/),
        css: sum(/\.css$/),
      };
    });
    assert.ok(
      sample.js > 0 && sample.css > 0 && Number.isFinite(sample.first_row_ms),
    );
    assert.ok(names.every((n) => n.startsWith("/assets/")));
    if (phase === "split")
      assert.ok(
        names.every(
          (n) =>
            !/(Reader|ResearchDesk|WritingStudio|NetworkLab|plotly|mermaid)-/.test(
              n,
            ),
        ),
      );
    samples.push(sample);
    console.log(i + 1, sample);
    await page.close();
  }
  record.median_ms = samples
    .map((x) => x.first_row_ms)
    .sort((a, b) => a - b)[2];
  if (phase === "split") {
    // Deliberately interrupt a route's static import in this disposable profile.
    const page = await browser.newPage();
    let interrupted = 0;
    await page.route("**/assets/NetworkLab-*.js", async (route) => {
      interrupted++;
      await route.abort("failed");
    });
    await page.goto(root, { waitUntil: "domcontentloaded" });
    const shelf = page.locator(".shelf-row").first();
    await shelf.waitFor();
    const graph = page.locator(".sidebar nav button", { hasText: "引用图谱" });
    await graph.click();
    await page.locator(".module-error").waitFor({ timeout: 12000 });
    assert.ok(interrupted > 0);
    await page.getByRole("button", { name: "返回文献库", exact: true }).click();
    await shelf.waitFor();
    await page.unroute("**/assets/NetworkLab-*.js");
    await page.reload({ waitUntil: "domcontentloaded" });
    await shelf.waitFor();
    await graph.click();
    await page.locator(".net-node").first().waitFor();
    record.recovery = { interrupted, returned: true, reloaded: true };
  }
  await fs.writeFile(
    path.join(out, "loading-" + phase + ".json"),
    JSON.stringify(record, null, 2),
  );
  console.log("Median first row (ms)", record.median_ms, record.recovery || "");
} finally {
  await browser.close();
}
