/** End-to-end checks for the public v7 paper in a local personal library. */
import { chromium } from "playwright";
import fs from "node:fs/promises";
import path from "node:path";
import assert from "node:assert/strict";

const root = process.env.SCHOLAR_TEST_URL || "http://127.0.0.1:8775";
const out = path.resolve("artifacts", "national", "score-ui");
await fs.mkdir(out, { recursive: true });
const browser = await chromium.launch({
  channel: process.env.PW_CHANNEL || "msedge",
  headless: true,
});
const page = await browser.newPage({
  viewport: { width: 1536, height: 1070 },
  deviceScaleFactor: 1.5,
  reducedMotion: "reduce",
  locale: "zh-CN",
  acceptDownloads: true,
});
page.setDefaultTimeout(20000);
const errors = [];
const results = { browser: browser.version(), errors, widths: [] };
page.on("pageerror", (e) => errors.push(e.message));
page.on("response", (res) => {
  if (res.status() >= 400)
    errors.push([res.status(), new URL(res.url()).pathname]);
});
const btn = (name) => page.getByRole("button", { name, exact: true }).first();
const ask = async (q) => {
  if (q) await page.locator("textarea:visible").first().fill(q);
  const response = page.waitForResponse(
    (r) =>
      r.url().endsWith("/api/ask/stream") && r.request().method() === "POST",
    { timeout: 90000 },
  );
  await btn("提问").click();
  const raw = await (await response).text();
  const events = raw
    .trim()
    .split(/\n/)
    .filter((x) => x.trim())
    .map((s) => JSON.parse(s));
  const last = events.at(-1);
  assert.equal(last.type, "result", JSON.stringify(last).slice(0, 240));
  assert(!events.some((e) => e.type === "delta" && e.text.includes("28.4")));
  await page.locator(".answer-lines").waitFor();
  return last.result;
};
const card = page.locator(".score-comparison");
const lookup = (label) =>
  card.locator(".score-readings button").filter({ hasText: label });
const meta = page.locator(".evidence-rail .s-meta");
const view = async (width, height) => {
  await page.setViewportSize({ width, height });
  await page.evaluate(() => document.fonts.ready);
  await card.locator("img").evaluate((im) => im.decode());
  const layout = await card.evaluate((el) => {
    const table = el.querySelector("img").getBoundingClientRect();
    const value = el.querySelector(".score-focus").getBoundingClientRect();
    return {
      document: document.documentElement.scrollWidth,
      viewport: innerWidth,
      overflow: el.scrollWidth - el.clientWidth,
      left: (value.x - table.x) / table.width,
      top: (value.y - table.y) / table.height,
    };
  });
  results.widths.push(layout);
  assert.ok(
    layout.document <= layout.viewport + 1 && layout.overflow <= 1,
    JSON.stringify(layout),
  );
  assert.ok(
    layout.left > 0.55 &&
      layout.left < 0.6 &&
      layout.top > 0.85 &&
      layout.top < 0.91,
  );
  await card.screenshot({
    path: path.join(out, "comparison-" + width + ".png"),
    animations: "disabled",
  });
};
try {
  await page.goto(root);
  await page.locator(".sidebar nav button", { hasText: "文献问答" }).click();
  await page
    .locator(".desk-examples button", { hasText: "表格与正文核对" })
    .click();
  const result = await ask();
  assert(result.validated && result.table_evidence.cells[0].conflict);
  assert(
    result.sources.every(
      (s) => s.filename === "1706.03762v7.pdf" && s.page === 8,
    ),
  );
  assert.equal(result.table_evidence.cells[0].anchor_refs.length, 4);
  results.model = result.audit.model_review.state;
  await card.waitFor();
  assert.match(await card.innerText(), /数值不一致/);
  assert.match(await lookup("表 2").innerText(), /41\.8/);
  assert.match(await lookup("正文").innerText(), /41\.0/);
  assert.equal(await card.locator(".score-mark").count(), 3);
  await view(1536, 1070);
  await lookup("正文").click();
  await page.locator(".exact-quote").filter({ hasText: "41.0" }).waitFor();
  assert.match(await meta.innerText(), /132/);
  await page
    .locator(".research-result")
    .screenshot({ path: path.join(out, "answer.png") });
  for (const [name, anchor] of [
    ["BLEU", "117"],
    ["EN-FR", "118"],
    ["Transformer", "126"],
  ]) {
    await card
      .locator(".score-heading button")
      .filter({ hasText: name })
      .click();
    assert.ok((await meta.innerText()).includes(anchor));
  }
  const dl = page.waitForEvent("download");
  await btn("导出记录").click();
  const download = await dl;
  const md = await fs.readFile(await download.path(), "utf8");
  for (const term of [
    "EN-FR",
    "BLEU",
    "41.8",
    "41.0",
    "数值不一致",
    "PDF 坐标",
    "第 13 行第 3 列",
    result.sources[0].sha256,
  ]) {
    assert(md.includes(term), term);
  }
  await btn("新问题").click();
  await btn("研究记录").click();
  await page
    .locator(".run-history button", { hasText: "比较第 8 页表 2" })
    .first()
    .click();
  await card.waitFor();
  await card.locator(".score-original").click();
  await page.getByAltText("PDF 第 8 页", { exact: true }).waitFor();
  await page.locator(".sidebar nav button", { hasText: "文献问答" }).click();
  await card.waitFor();
  await view(390, 844);
  await view(320, 734);
  await view(768, 1024);
  await lookup("正文").click();
  await page.locator(".exact-quote").filter({ hasText: "41.0" }).waitFor();
  await page.setViewportSize({ width: 1366, height: 900 });
  const paragraph = await ask("那只看第 8 页正文呢？");
  assert.equal(paragraph.mode, "text_evidence");
  assert.match(paragraph.answer, /41\.0/);
  assert.doesNotMatch(paragraph.answer, /41\.8|28\.4/);
  assert.equal(await card.count(), 0);
  const limited = await ask(
    "只看第 8 页表 2，Transformer (big) 的英译法 BLEU 是多少？",
  );
  assert.equal(limited.table_evidence.cells[0].notes.length, 0);
  assert.equal(await card.locator(".score-readings button").count(), 1);
  assert.doesNotMatch(limited.answer, /41\.0|28\.4/);
  const miss = await ask(
    "只看第 9 页表 2，Transformer (big) 的英译法 BLEU 是多少？",
  );
  assert.equal(miss.mode, "insufficient");
  assert.equal(await card.count(), 0);
  assert.deepEqual(errors, []);
  results.ok = true;
  console.log(JSON.stringify(results));
} catch (e) {
  console.error((await page.locator("body").innerText()).slice(0, 790), errors);
  await page.screenshot({ path: path.join(out, "failure.png") });
  throw e;
} finally {
  await fs.writeFile(
    path.join(out, "result.json"),
    JSON.stringify(results, null, 2),
  );
  await browser.close();
}
