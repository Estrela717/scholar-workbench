/** Exercise two unrelated browser profiles against the loopback review build. */
import { chromium } from "playwright";
import fs from "node:fs/promises";
import path from "node:path";
import assert from "node:assert/strict";

const output = path.resolve("output/national-qa/review");
const root = "http://127.0.0.1:" + (Number(process.env.REVIEW_PORT) || 8776);
await fs.mkdir(output, { recursive: true });
const credentials = JSON.parse(
  await fs.readFile("runtime/national-review.json", "utf8"),
);
const browser = await chromium.launch({
  channel: process.env.PW_CHANNEL || "msedge",
  headless: true,
});
const errors = [],
  checks = { browser: browser.version(), views: [], errors };
const button = (p, s) =>
  p.getByRole("button", { name: s, exact: true }).first();
const nav = (p, s) => p.locator(".sidebar nav button", { hasText: s }).click();
const settings = {
  viewport: { width: 1536, height: 960 },
  reducedMotion: "reduce",
  locale: "zh-CN",
};
async function shot(p, name) {
  await p.evaluate(() => document.fonts.ready);
  await p.waitForTimeout(480);
  checks.views.push(name);
  await p.screenshot({ path: path.join(output, name + ".png") });
  console.log("OK", name);
}
function watch(p) {
  p.on("pageerror", (e) => errors.push(e.message.slice(0, 160)));
  p.on("console", (m) => {
    if (m.type() === "error" && !m.text().includes("favicon"))
      errors.push(m.text().slice(0, 220));
  });
  p.setDefaultTimeout(120000);
}
async function open(show = false) {
  const page = await browser.newPage(settings);
  watch(page);
  await page.goto(root);
  await page.waitForURL(root + "/review");
  if (show) await shot(page, "login");
  await page.locator("input[name=password]").fill(credentials.password);
  await page.locator("form button").click();
  await page.locator(".shelf-row").first().waitFor({ timeout: 18000 });
  await page.locator(".samples-info").waitFor({ timeout: 18000 });
  return page;
}
const request = (p, u, method = "GET") =>
  p.evaluate(
    async ([u, method]) => {
      const r = await fetch("/api" + u, {
        method,
        headers: {
          "X-Research-Space": localStorage.getItem("scholar-research-space"),
        },
      });
      return { status: r.status, value: r.ok ? await r.json() : null };
    },
    [u, method],
  );
let page, second;
try {
  const res = await fetch(root + "/api/status");
  assert.equal(res.status, 401);
  checks.unauthenticated = res.status;
  page = await open(true);
  second = await open(false);
  const info = (await request(page, "/status")).value;
  assert.ok(
    info.review && info.documents >= 20 && info.chunks === info.embedded,
  );
  checks.library = [info.documents, info.pages, info.chunks];
  await page.locator(".inbox").waitFor({ timeout: 24000 });
  await shot(page, "library");
  assert.equal(await button(page, "导入文献").count(), 0);
  await button(page, "样本来源与许可").click();
  await page.locator(".review-credits li").nth(1).waitFor({ timeout: 6000 });
  assert.equal(
    await page.locator(".review-credits li").count(),
    info.documents,
  );
  await page.getByLabel("筛选论文来源").fill("N19-1423");
  await page
    .locator(".review-credits li")
    .nth(1)
    .waitFor({ state: "detached", timeout: 6000 });
  assert.equal(await page.locator(".review-credits li").count(), 1);
  await shot(page, "credits");
  await page
    .locator(".review-credits button", { hasText: "阅读" })
    .first()
    .click();
  await page.locator(".pdf-image").waitFor();
  await shot(page, "reader");
  await page.locator(".reader-return").click();
  await button(page, "对照版本").click();
  await page.locator(".version-excerpt").first().waitFor({ timeout: 18000 });
  await shot(page, "compare");
  await page.keyboard.press("Escape");
  await nav(page, "文献问答");
  await page
    .locator(".desk-examples button")
    .first()
    .waitFor({ timeout: 18000 });
  assert.equal(
    await page.locator(".desk-examples button", { hasText: "已匹配" }).count(),
    8,
  );
  await page
    .locator(".desk-examples button", { hasText: "预训练策略" })
    .first()
    .click();
  await button(page, "提问").click();
  await page.locator(".answer-lines").first().waitFor();
  await shot(page, "answer");
  const answer = await page.locator(".answer-lines").innerText();
  checks.reported15 = /15/.test(answer);
  if (!checks.reported15) errors.push("Masked tokens: check 15% coverage");
  const runs = (await request(page, "/runs")).value;
  const other = (await request(second, "/runs")).value;
  assert.ok(runs.length > 0 && other.length === 0);
  checks.historyIsolation = !other.length;
  const headers = await second.evaluate(() => ({
    "X-Research-Space": localStorage.getItem("scholar-research-space"),
  }));
  const forbidden = await second.request.get(root + "/api/runs/" + runs[0].id, {
    headers,
  });
  assert.equal(forbidden.status(), 404);
  await page.locator(".answer-lines .cite-id").first().click({ timeout: 5000 });
  await page.locator(".evidence-rail .clip-action").click();
  await button(page, "原文已加入证据夹").waitFor();
  await button(page, "证据夹").click();
  await page.locator(".clip-judgement button", { hasText: "可引用" }).click();
  await button(page, "保存核对").click();
  await page.locator(".clip-save small", { hasText: "已保存" }).waitFor();
  await shot(page, "clips");
  const mine = (await request(page, "/clips")).value;
  assert.equal(mine.length, 1);
  assert.equal(mine[0].status, "include");
  assert.deepEqual((await request(second, "/clips")).value, []);
  const url = "/clips/" + mine[0].id + "?revision=" + mine[0].revision;
  // As with runs and drafts, use the second profile's actual cookies and
  // headers for the deliberate denial without generating a UI console error.
  const denied = await second.request.delete(root + "/api" + url, { headers });
  assert.equal(denied.status(), 404);
  checks.crossProfileDeletionStatus = denied.status();
  assert.equal((await request(page, url, "DELETE")).status, 200);
  checks.clipIsolation = true;
  await page.keyboard.press("Escape");
  await page.locator(".crop-preview").click();
  await page.locator(".pdf-image").waitFor();
  await page.locator(".reader-return").click();
  await page.locator(".answer-lines").waitFor();
  await nav(page, "引用图谱");
  await page.locator(".net-node").first().waitFor();
  checks.graphNodes = await page.locator(".net-node").count();
  await shot(page, "graph");
  await nav(page, "发现论文");
  await button(page, "公开样本").click();
  await page.getByText("arXiv", { exact: false }).first().waitFor();
  await page.waitForTimeout(800);
  await shot(page, "samples");
  await nav(page, "写作工坊");
  await button(page, "填入示例").click();
  await button(page, "生成框架").click();
  await page
    .locator(".manuscript,.writing-studio [role=alert]")
    .first()
    .waitFor();
  assert.deepEqual(
    await page.locator(".writing-studio [role=alert]").allTextContents(),
    [],
  );
  await shot(page, "outline");
  await button(page, "编辑").click();
  const field = page.getByLabel("编辑草稿");
  await field.fill("核查样本的引用关系。\n\n" + (await field.inputValue()));
  await button(page, "保存").click();
  await button(page, "恢复初稿").waitFor();
  const drafts = (await request(page, "/notes")).value;
  const noAccess = await second.request.get(
    root + "/api/notes/" + drafts[0].id,
    { headers },
  );
  assert.equal(noAccess.status(), 404);
  checks.draftIsolation = true;
  await button(page, "数据绘图").click();
  await button(page, "三维雷达图").click();
  await page.locator(".js-plotly-plot").waitFor({ timeout: 30000 });
  await page
    .locator(".plot-loading")
    .waitFor({ state: "detached", timeout: 18000 });
  await shot(page, "chart");
  await page.locator(".sidebar-bottom button").first().click();
  await shot(page, "settings");
  assert.equal(
    (await request(page, "/notes/" + drafts[0].id, "DELETE")).status,
    200,
  );
  assert.equal(
    (await request(page, "/runs/" + runs[0].id, "DELETE")).status,
    200,
  );
  await button(page, "退出评审").click();
  await page.waitForURL(root + "/review");
  assert.equal((await page.request.get(root + "/api/status")).status(), 401);
  checks.logout = true;
} catch (e) {
  errors.push(String(e).slice(0, 520));
  await page
    ?.screenshot({ path: path.join(output, "failure.png") })
    .catch(() => {});
} finally {
  await browser.close();
  await fs.writeFile(
    path.join(output, "checks.json"),
    JSON.stringify(checks, null, 2),
  );
  if (errors.length) {
    console.error(errors.slice(0, 8));
    process.exitCode = 1;
  }
}
