/** Local browser checks. Each scenario runs against a live backend using public sample PDFs. */
import { chromium } from "playwright";
import fs from "node:fs/promises";
import assert from "node:assert/strict";
import path from "node:path";

const root = process.env.SCHOLAR_TEST_URL || "http://127.0.0.1:5178";
const out = path.resolve("output", "national-qa", "ui");
await fs.mkdir(out, { recursive: true });
const browser = await chromium.launch({
  channel: process.env.PW_CHANNEL || "msedge",
  headless: true,
});
const page = await browser.newPage({
  viewport: { width: 1536, height: 960 },
  reducedMotion: "reduce",
  locale: "zh-CN",
});
const errors = [];
const result = { browser: browser.version(), cases: [], errors };
page.on("pageerror", (e) => errors.push(e.message));
page.on("requestfailed", (r) =>
  console.log(
    "request failed",
    r.method(),
    new URL(r.url()).pathname,
    r.failure()?.errorText,
  ),
);
page.on("console", (msg) => {
  if (msg.type() === "error" && !msg.text().includes("favicon"))
    errors.push(msg.text().slice(0, 240));
});
page.on("response", (res) => {
  if (res.status() >= 400)
    errors.push([res.status(), new URL(res.url()).pathname]);
});
page.setDefaultTimeout(22000);
const button = (text) =>
  page.getByRole("button", { name: text, exact: true }).first();
const nav = (text) =>
  page.locator(".sidebar nav button", { hasText: text }).click();
const wait = (ms) => page.waitForTimeout(ms);
async function shot(name, selector = "") {
  if (selector)
    await page.locator(selector).first().waitFor({ state: "visible" });
  await page.evaluate(() => document.fonts.ready);
  await page.evaluate(async () => {
    await Promise.all(
      [...document.images]
        .filter((el) => el.getBoundingClientRect().top < window.innerHeight)
        .map((el) => el.decode().catch(() => {})),
    );
  });
  await wait(340);
  const width = await page.evaluate(() => [
    document.documentElement.scrollWidth,
    window.innerWidth,
  ]);
  result.cases.push({ name, width });
  await page.screenshot({ path: path.join(out, name + ".png") });
  if (width[0] > width[1] + 2)
    errors.push([name, "horizontal overflow", width]);
  console.log("View", name, width.join("/"));
}
const scenarios = {
  async translationAudit() {
    await page
      .getByRole("searchbox", { name: "搜索文献" })
      .fill("1706.03762v1");
    await page.locator('.paper-title[title="1706.03762v1.pdf"]').click();
    await page.locator(".pdf-image").first().waitFor();
    await button("译文检查").click();
    const modal = page.getByRole("dialog", { name: "译文检查" });
    await modal.locator("dl dd").first().waitFor();
    const values = await modal.locator("dd").allTextContents();
    assert.ok(values.reduce((a, b) => a + Number(b), 0) > 100);
    await shot("translation-audit");
    await page.setViewportSize({ width: 390, height: 844 });
    await shot("translation-audit-mobile");
    await page.setViewportSize({ width: 1536, height: 960 });
    const target = modal.locator(".translation-jumps button").first();
    if (await target.count()) {
      const [p, n] = (await target.locator("b").innerText()).match(/\d+/g);
      await target.click();
      await page.getByAltText("PDF 第 " + p + " 页").waitFor();
      await page.locator(".read-chunk.selected").first().waitFor();
      await button("校订段落 " + n).click();
      result.auditJump = true;
    } else {
      await page.keyboard.press("Escape");
      await page
        .getByRole("button", { name: /校订段落/ })
        .first()
        .click();
    }
    await shot("translation-editor", ".translation-check textarea");
    assert.ok(await button("保存校订").isDisabled());
    await page.keyboard.press("Escape");
    await page
      .locator("dialog.translation-check")
      .waitFor({ state: "detached" });
    result.translation = values.map(Number);
  },
  async clips() {
    page.setDefaultTimeout(50000);
    const capture = async (target) => {
      const reply = page.waitForResponse(
        (r) =>
          r.url().endsWith("/api/clips") && r.request().method() === "POST",
      );
      await target.locator(".clip-action").first().click();
      const response = await reply;
      assert.equal(response.status(), 200);
      return response.json();
    };
    await page
      .getByRole("searchbox", { name: "搜索文献" })
      .fill("1810.04805v2");
    await page.locator('.paper-title[title="1810.04805v2.pdf"]').click();
    await page.locator(".pdf-image").first().waitFor();
    const pg = page.getByLabel("跳转页码");
    await pg.fill("1");
    await pg.press("Enter");
    await page.getByAltText("PDF 第 1 页").waitFor();
    const fromReading = await capture(
      page
        .locator(".read-chunk")
        .filter({ hasText: /We introduce a new/i })
        .first(),
    );
    await nav("文献问答");
    if (!(await page.locator(".desk-examples").isVisible()))
      await button("新问题").click();
    await page
      .locator(".desk-examples button", { hasText: "实验条件" })
      .click();
    await button("提问").click();
    await page
      .locator(".answer-lines .cite-id")
      .first()
      .click({ timeout: 100000 });
    const fromAnswer = await capture(page.locator(".evidence-rail"));
    assert.match(fromAnswer.source.text, /P100/);
    await button("证据夹").click();
    await page.locator(".clip-row").first().waitFor();
    const dialog = page.locator("dialog.clip-shelf");
    assert.equal(await dialog.locator(".clip-row").count(), 2);
    const accept = async (note) => {
      await dialog
        .locator(".clip-judgement button", { hasText: "可引用" })
        .click();
      await dialog.locator("textarea").fill(note);
      await button("保存核对").click();
      await button("选作写作依据").click();
    };
    const privateNote = "先核实训练条件。这里的 8427 只是我的批注。";
    await accept(privateNote);
    await dialog.locator(".clip-row").last().click();
    await accept("与原始 Transformer 的预训练目标区分。");
    await dialog.locator(".clip-row").first().click();
    await shot("clips-desktop", ".clip-image img");
    await page.setViewportSize({ width: 390, height: 844 });
    await shot("clips-mobile");
    const widths = await dialog.evaluate((el) => [
      el.scrollWidth,
      el.clientWidth,
    ]);
    assert.ok(widths[0] <= widths[1] + 2);
    await page.setViewportSize({ width: 1536, height: 960 });
    const dl = page.waitForEvent("download");
    await dialog.locator("footer .text-button").click();
    const text = await fs.readFile(await (await dl).path(), "utf8");
    assert.ok(
      text.includes(privateNote) &&
        text.includes(fromReading.text_sha256) &&
        text.includes(fromAnswer.text_sha256),
    );
    await dialog.locator("footer .primary").click();
    await page.locator(".writing-direction", { hasText: "2 段原文" }).waitFor();
    const topic = page.locator(".studio-layout textarea").first();
    await topic.fill("Transformer 的训练配置和 BERT 的预训练目标");
    const request = page.waitForRequest((r) =>
      r.url().endsWith("/api/write/stream"),
    );
    await button("生成综述").click();
    const body = (await request).postDataJSON();
    assert.deepEqual(body.doc_ids, []);
    assert.deepEqual(body.clip_ids, [fromAnswer.id, fromReading.id]);
    await page.locator(".manuscript").waitFor({ timeout: 100000 });
    assert.doesNotMatch(await page.locator(".manuscript").innerText(), /8427/);
    await shot("clips-draft", ".draft-proof");
    const draft = await page.evaluate(async () => {
      const headers = {
        "X-Research-Space": localStorage.getItem("scholar-research-space"),
      };
      const list = await (await fetch("/api/notes", { headers })).json();
      return (await fetch("/api/notes/" + list[0].id, { headers })).json();
    });
    assert.equal(draft.method, "clips");
    assert.deepEqual(
      draft.sources.map((s) => s.id),
      [fromAnswer.source.id, fromReading.source.id],
    );
    assert.ok(!JSON.stringify(draft).includes(privateNote));
    result.clips = {
      sources: draft.sources.length,
      reader: true,
      ask: true,
      originals: true,
      notesExcluded: true,
      mobile: widths,
    };
  },
  async measurements() {
    await nav("文献问答");
    await button("数值复算").click();
    await button("试算两篇论文中的哈勃常数").click();
    await page.locator(".measure-variables").waitFor();
    const cards = page.locator(".measure-card");
    assert.equal(await cards.count(), 2);
    assert.match(await cards.first().innerText(), /67\.4\s*±\s*0\.5/);
    assert.match(await cards.last().innerText(), /73\.04\s*±\s*1\.04/);
    assert.ok(await button("复算差值").isDisabled());
    await shot("ai4s-values");
    await page.getByLabel(/已核对对象/).check();
    await page.getByLabel(/按对称的标准/).check();
    await button("复算差值").click();
    await page.locator(".measure-result").waitFor();
    assert.match(await page.locator(".measure-metrics").innerText(), /4\.888/);
    await shot("ai4s-calculation");
    const download = page.waitForEvent("download");
    await button("导出原值与计算记录").click();
    const data = JSON.parse(
      await fs.readFile(await (await download).path(), "utf8"),
    );
    assert.equal(data.inputs.length, 2);
    assert.equal(data.rho, 0);
    assert.ok(data.inputs.every((x) => x.page === 1 && x.sha256.length === 64));
    await page.getByLabel(/相关系数/).fill("0.5");
    await page.locator(".measure-result").waitFor({ state: "hidden" });
    await button("复算差值").click();
    await page.locator(".measure-result").waitFor();
    assert.match(await page.locator(".measure-metrics").innerText(), /6\.26/);
    await page.setViewportSize({ width: 390, height: 844 });
    await shot("ai4s-mobile");
    await page.setViewportSize({ width: 1536, height: 960 });
    await cards.first().locator("header button").click();
    await page.locator('.pdf-image[alt="PDF 第 1 页"]').waitFor();
    await page.locator(".reader-return").click();
    await page.locator(".measure-variables").waitFor();
    assert.ok(await button("复算差值").isDisabled());
  },
  async authors() {
    await page.getByRole("searchbox", { name: "搜索文献" }).fill("1810.04805");
    await page.locator('.paper-title[title="1810.04805v2.pdf"]').click();
    const link = page
      .locator(".author-citation", { hasText: "Peters et al., 2018a" })
      .first();
    await link.waitFor();
    await link.scrollIntoViewIfNeeded();
    await shot("author-link");
    await link.click();
    const panel = page.locator(".ref-detail");
    await panel.locator(".mention").first().waitFor();
    await shot("author-reference");
    assert.match(
      await panel.innerText(),
      /Deep contextualized word representations/i,
    );
    const markers = await panel.locator(".mention").count();
    assert.ok(markers >= 2);
    result.authorLinks = markers;
    await button("返回引用处").click();
    await page.getByAltText("PDF 第 1 页").waitFor();
    await wait(530);
    const word = page
      .locator('.select-layer span[data-cite="37"]', { hasText: "2018a" })
      .first();
    await word.click();
    await panel.locator(".mention").first().waitFor();
    assert.match(await panel.innerText(), /作者与年份匹配/);
    await panel.locator(".mention").first().click();
    await page.getByAltText("PDF 第 1 页").waitFor();
    await page.setViewportSize({ width: 390, height: 844 });
    await shot("author-link-mobile");
  },
  async folder() {
    const folder = path.resolve(".cache", "ui-folder");
    await fs.mkdir(folder, { recursive: true });
    const files = ["1706.03762v7.pdf", "1706.03762v1.pdf"];
    const existing = await page.evaluate(() =>
      fetch("/api/documents?compact=true").then((r) => r.json()),
    );
    assert.ok(
      files.every((name) => existing.some((p) => p.filename === name)),
      "Load the public v1/v7 first",
    );
    for (const name of files)
      await fs.copyFile(
        path.join("data-national", "samples", name),
        path.join(folder, name),
      );
    await fs.writeFile(path.join(folder, "notes.txt"), "non PDF excluded");
    await button("导入文献").click();
    await shot("folder", ".dropzone");
    const selection = page.waitForEvent("filechooser");
    await button("选择 PDF 文件夹").click();
    await (await selection).setFiles(folder);
    await page.locator(".toast", { hasText: "2 份 PDF" }).waitFor();
    await shot("duplicate-toast");
    await button("导入文献").click();
    await page.locator('input[accept="application/pdf,.pdf"]').setInputFiles({
      name: "incomplete.pdf",
      mimeType: "application/pdf",
      buffer: Buffer.from("invalid"),
    });
    await page.locator(".upload-failures").waitFor();
    await shot("folder-invalid");
    const expected = errors.findIndex(
      (e) => Array.isArray(e) && e[0] === 400 && e[1] === "/api/documents",
    );
    assert.ok(expected >= 0);
    errors.splice(expected, 1);
    const browserError = errors.findIndex(
      (e) => typeof e === "string" && e.includes("400 (Bad Request)"),
    );
    if (browserError >= 0) errors.splice(browserError, 1);
    const after = await page.evaluate(() =>
      fetch("/api/documents?compact=true").then((r) => r.json()),
    );
    assert.equal(after.length, existing.length);
  },
  async research() {
    page.setDefaultTimeout(155000);
    await nav("文献问答");
    async function example(title, selector) {
      await page.locator(".desk-examples button", { hasText: title }).click();
      await button("提问").click();
      await page.locator(selector).first().waitFor();
    }
    await example("模型演进", ".study-comparison");
    const table = page.locator(".study-comparison");
    assert.equal(await table.locator("tbody tr").count(), 3);
    await table.scrollIntoViewIfNeeded();
    await table.locator(".cite-id").last().click();
    assert.equal(
      await table.locator(".cite-id").last().innerText(),
      await page.locator(".source-dots .chosen").innerText(),
    );
    await shot("research-matrix");
    const chain = page.locator(".proof-chain button");
    assert.ok((await chain.count()) >= 2);
    await chain.first().click();
    await button("标亮 OCR 位置").click();
    const img = page.locator(".open-plate img");
    await img.evaluate((el) => el.decode());
    assert.ok((await page.locator(".open-plate i").count()) >= 2);
    await page.locator(".visual-proof").scrollIntoViewIfNeeded();
    await shot("research-vision");
    await img.click();
    await page.locator('.pdf-image[alt="PDF 第 4 页"]').waitFor();
    await page.locator(".reader-return").click();
    await table.waitFor();
    await page.setViewportSize({ width: 390, height: 844 });
    await table.scrollIntoViewIfNeeded();
    await shot("research-mobile");
    await page.setViewportSize({ width: 1536, height: 960 });
    const download = page.waitForEvent("download");
    await button("导出记录").click();
    assert.ok((await download).suggestedFilename().endsWith(".md"));
    await button("新问题").click();
    await example("实验条件", ".answer-lines");
    assert.match(await page.locator(".answer-lines").innerText(), /P100/);
    await page.locator(".answer-lines .cite-id").first().click();
    await shot("research-hardware");
    await button("新问题").click();
    await example("核查假设", ".answer-lines");
    assert.match(
      await page.locator(".answer-lines").innerText(),
      /不足|未找到/,
    );
    await shot("research-abstain");
    await button("新问题").click();
    await example("跨文比较", ".study-comparison");
    assert.match(
      await page.locator(".study-comparison").innerText(),
      /MLM|掩码|mask|遮蔽/i,
    );
    const continuation = page.locator(".neighbor-link");
    const dots = page.locator(".source-dots button");
    for (const dot of await dots.all()) {
      if (!(await dot.getAttribute("title")).includes("BERT")) continue;
      await dot.click();
      if (await continuation.count()) break;
    }
    await continuation.waitFor({ timeout: 5000 });
    const anchor = await page.locator(".source-dots .chosen").innerText();
    const oldPosition = await page.locator(".s-meta").innerText();
    await continuation.click();
    assert.notEqual(await page.locator(".s-meta").innerText(), oldPosition);
    await continuation.click();
    assert.equal(
      await page.locator(".source-dots .chosen").innerText(),
      anchor,
    );
    await page.locator(".study-comparison").scrollIntoViewIfNeeded();
    await shot("research-continuation");
  },
  async figures() {
    page.setDefaultTimeout(55000);
    await nav("写作工坊");
    await button("数据绘图").click();
    await page.locator(".fig-kinds").waitFor();
    for (const [id, text] of Object.entries({
      line: "折线图",
      bar: "柱状图",
      table: "数据表",
      radar: "雷达图",
      radar3d: "三维雷达图",
      scatter: "散点图",
      scatter3d: "三维散点图",
    })) {
      await button(text).click();
      if (id === "table")
        await page.locator(".fig-table tbody tr").first().waitFor();
      else {
        await page
          .locator('[data-figure="' + id + '"] .js-plotly-plot')
          .waitFor();
        await page
          .locator(".plot-loading")
          .waitFor({ state: "detached", timeout: 18000 });
      }
      await page.evaluate(() => window.scrollTo(0, 0));
      await shot("chart-" + id);
      if (!(await page.locator(".script-exports[open]").count()))
        await page.locator(".script-exports summary").click();
      await page
        .locator(".script-exports .export-tools")
        .getByText("Mermaid", { exact: true })
        .click();
      await button("预览 Mermaid").click();
      await page
        .locator(".chart-preview img,.chart-preview [role=alert]")
        .first()
        .waitFor();
      const error = await page
        .locator(".chart-preview [role=alert]")
        .allTextContents();
      if (error.length) errors.push([id, error]);
      else {
        const img = page.locator(".chart-preview img");
        assert.ok(
          await img.evaluate(async (el) => {
            await el.decode();
            return el.naturalWidth > 50;
          }),
        );
        await img.screenshot({
          path: path.join(out, "mermaid-" + id + ".png"),
        });
      }
      await button("收起预览").click();
    }
    await page.setViewportSize({ width: 390, height: 844 });
    await button("折线图").click();
    await page.locator(".fig-caption").scrollIntoViewIfNeeded();
    await shot("chart-mobile");
  },
  async writing() {
    page.setDefaultTimeout(110000);
    await nav("写作工坊");
    async function sample(action, selector) {
      await button("填入示例").click();
      await button(action).click();
      await page
        .locator(selector + ",.writing-studio [role=alert]")
        .first()
        .waitFor();
      const error = await page
        .locator(".writing-studio [role=alert]")
        .allTextContents();
      assert.deepEqual(error, []);
    }
    await sample("生成框架", ".manuscript");
    await shot("writing", ".draft-proof");
    await button("编辑").click();
    const field = page.getByLabel("编辑草稿");
    await field.fill("手动核对原文。\n\n" + (await field.inputValue()));
    await button("保存").click();
    await button("恢复初稿").waitFor();
    await page.locator(".draft-anchor").first().click();
    await button("查看原页").click();
    await page.locator(".pdf-image").waitFor();
    await page.locator(".reader-return").click();
    await page.locator(".manuscript", { hasText: "手动核对原文" }).waitFor();
    page.once("dialog", (d) => d.accept());
    await button("恢复初稿").click();
    await page.locator(".draft-audit").waitFor();
    await button("图谱综述").click();
    await sample("生成综述", ".manuscript");
    await shot("writing-review", ".draft-proof");
    await button("方法图").click();
    await sample("生成方法图", ".diagram-zoom img");
    await shot("writing-method");
    const img = page.locator(".diagram-zoom img");
    const src = await img.getAttribute("src");
    await page
      .locator(".method-head")
      .getByText("Graphviz", { exact: true })
      .click();
    await page.waitForFunction(
      (s) =>
        document.querySelector(".diagram-zoom img")?.src !== s &&
        document.querySelector(".diagram-zoom img")?.naturalWidth > 0,
      src,
    );
    await shot("writing-graphviz");
    await page
      .getByLabel("修订结构图路径")
      .fill("样本 → 解析 → 复核\n样本 → OCR → 复核");
    await button("保存并重绘").click();
    await page
      .locator(".method-head h3", { hasText: "4 个节点 · 4 条连线" })
      .waitFor();
    await button("学术英译").click();
    await sample("翻译为英文", ".translation-copy");
    await shot("writing-en");
    assert.match(
      await page.locator(".translation-copy").innerText(),
      /0\.85[\s\S]*\[11\]/,
    );
    await page.setViewportSize({ width: 390, height: 844 });
    await shot("writing-mobile");
    await page
      .locator(".study-heading button", { hasText: "草稿记录" })
      .click();
    await shot("drafts-mobile", "dialog");
  },
  async discover() {
    await nav("发现论文");
    await shot("discover", ".paper-options>button");
    await button("有代码线索").click();
    const card = page
      .locator(".paper-options>button", { hasText: "LoRA:" })
      .first();
    await card.click();
    await page.locator(".repo-grid").waitFor();
    await shot("discover-source");
    const positive = page
      .getByRole("button", { name: "感兴趣", exact: true })
      .last();
    await positive.click();
    await page.locator(".preference-pair [aria-pressed=true]").waitFor();
    await positive.click();
    await page
      .locator(".preference-pair [aria-pressed=true]")
      .waitFor({ state: "detached" });
    await button("沿引文查找").click();
    const docs = await page.request
      .get(root + "/api/documents?compact=true")
      .then((r) => r.json());
    await page
      .getByLabel("当前文献")
      .selectOption(docs.find((d) => d.arxiv_id === "1706.03762v1").id);
    await page.locator(".hunt-refs article").first().waitFor();
    await button("选择当前前五条可查书目").click();
    assert.equal(await page.locator(".hunt-selected").count(), 5);
    await page.locator(".hunt-paper summary").first().click();
    await shot("discovery-refs", ".cite-context");
    await page.locator(".hunt-grid .discovery-filter button").last().click();
    await page.getByLabel("筛选参考文献").fill("[11]");
    await page.locator(".ref-raw", { hasText: "Gradient flow" }).waitFor();
    await page.setViewportSize({ width: 390, height: 844 });
    await shot("discover-refs-mobile");
    await button("检索与推荐").click();
    await shot("discover-mobile", ".paper-options");
    await button("主题追踪").click();
    await shot("tracking-mobile");
    await page.setViewportSize({ width: 1536, height: 960 });
  },
  async graph() {
    await nav("引用图谱");
    await shot("network", ".net-node");
    const n = await page.locator(".net-node").count();
    assert.ok(n >= 20);
    await button("排名敏感性").click();
    const modal = page.getByRole("dialog", { name: "排名敏感性" });
    await modal.locator(".impact-explained").waitFor();
    assert.equal(await modal.locator(".influence-list button").count(), n - 1);
    const changed = button("看变动最大的论文");
    await changed.click();
    await shot("influence");
    const event = page.waitForEvent("download");
    await button("导出复算记录").click();
    const simulated = JSON.parse(
      await fs.readFile(await (await event).path(), "utf8"),
    );
    assert.equal(simulated.results.length, n);
    assert.ok(simulated.results.every((x) => x.runs.length === n - 1));
    assert.ok(simulated.results.some((x) => x.changed > 0));
    result.influence = {
      nodes: n,
      edges: simulated.edges.length,
      comparisons: n * (n - 1),
    };
    await page.setViewportSize({ width: 390, height: 844 });
    const bounds = await modal.evaluate((d) => [d.scrollWidth, d.clientWidth]);
    assert.ok(bounds[0] <= bounds[1] + 1);
    await shot("influence-mobile");
    await page.setViewportSize({ width: 1536, height: 960 });
    await page.keyboard.press("Escape");
    await modal.waitFor({ state: "detached" });
    await button("排名敏感性").click();
    await modal
      .locator(".impact-explained .text-button")
      .click({ timeout: 5000 });
    await page.locator(".pdf-image").first().waitFor();
    await page.locator(".reader-return").click();
    await page.locator(".net-node").first().waitFor();
    await page.getByLabel("定位节点").fill("1810.04805");
    await page.getByLabel("定位节点").press("Enter");
    await page.locator(".node-intro h3", { hasText: "BERT" }).waitFor();
    await button("时间线").click();
    await shot("timeline");
    await button("一跳").click();
    assert.ok((await page.locator(".net-node").count()) <= n);
    await page.locator(".list-modes button").nth(1).click();
    await page.locator(".rank-list button").first().click();
    await shot("edge", ".edge-proof");
    await button("研究方向").click();
    await shot("frontier", ".frontier-inspection");
    await page.locator(".library-tabs button", { hasText: "有进展" }).click();
    await shot("frontier-check", ".comparison-check");
    await page.setViewportSize({ width: 390, height: 844 });
    await shot("frontier-mobile");
    await button("引用关系").click();
    await shot("graph-mobile", ".net-node");
  },

  async equationCompare() {
    await page
      .getByRole("searchbox", { name: "搜索文献" })
      .fill("1706.03762v1");
    await page.locator('.paper-title[title="1706.03762v1.pdf"]').click();
    await page.locator(".pdf-image").first().waitFor();
    const field = page.getByLabel("跳转页码");
    await field.fill("4");
    await field.press("Enter");
    await page.getByAltText("PDF 第 4 页").waitFor();
    await button("图表公式").click();
    const card = page.locator(".formula-editor").first();
    const compare = card.getByRole("button", { name: "补充模型对照" });
    const fresh = card.getByRole("button", { name: "原图转 LaTeX" });
    const specialist = card.getByRole("button", { name: "公式专用" });
    await specialist.or(fresh).or(compare).first().waitFor();
    if (await compare.isVisible()) await compare.click();
    else if (await fresh.isVisible()) await fresh.click();
    await specialist.waitFor({ timeout: 120000 });
    await specialist.click();
    const status = card.locator(".formula-difference");
    await status.waitFor();
    assert.match(await status.innerText(), /等号数量|下标/);
    const source = card.locator(".formula-source img");
    await source.evaluate((e) => e.decode());
    await card.getByRole("button", { name: "定位原始公式" }).click();
    await page.locator(".area-highlight").first().waitFor();
    await card.evaluate((e) => e.scrollIntoView({ block: "center" }));
    await shot("equation-compare", ".formula-render");
    const display = card.locator(".katex-display");
    assert(await display.evaluate((e) => e.scrollWidth <= e.clientWidth + 1));
    const zoom = card.getByRole("button", { name: "原尺寸" });
    if (await zoom.isVisible()) {
      await zoom.click();
      await card.getByRole("button", { name: "适应栏宽" }).click();
    }
    await card.getByRole("button", { name: "视觉大模型" }).click();
    assert.match(
      await card.locator(".formula-view .formula-heading small").innerText(),
      /qwen/i,
    );
    await shot("equation-vision", ".formula-render");
    await card.getByRole("button", { name: "查看与校对" }).click();
    const edit = card.getByLabel("公式 LaTeX");
    await edit.fill(String.raw`\frac{x}{y}`);
    await specialist.click();
    assert.match(await edit.inputValue(), /MultiHead/);
    await card.getByRole("button", { name: "未保存" }).click();
    assert.equal(await edit.inputValue(), String.raw`\frac{x}{y}`);
    await edit.fill("\\input{test}");
    assert.equal(await card.locator(".formula-render").count(), 0);
    assert(
      await card.getByRole("button", { name: "保存校对结果" }).isDisabled(),
    );
  },
  async tableProof() {
    await page
      .getByRole("searchbox", { name: "搜索文献" })
      .fill("attention-v1-scan-local");
    await page
      .locator('.paper-title[title="attention-v1-scan-local.pdf"]')
      .click();
    await page.locator(".pdf-image").first().waitFor();
    const field = page.getByLabel("跳转页码");
    await field.fill("8");
    await field.press("Enter");
    await page.getByAltText("PDF 第 8 页").waitFor();
    await button("图表公式").click();
    const n = page.getByRole("button", { name: "28.4", exact: true });
    await n.first().waitFor();
    await n.first().click();
    await page.locator(".area-highlight").first().waitFor();
    await shot("cell-check", ".cell-proof.doubt");
    await button("核对并绘图").click();
    const modal = page.getByRole("dialog", { name: "核对表格并绘图" });
    await modal.waitFor();
    const rows = modal.locator("tbody tr");
    const count = await rows.count();
    assert.ok(count >= 11);
    for (const [j, name] of ["Model", "EN-DE BLEU", "EN-FR BLEU"].entries()) {
      await modal.getByLabel("列名 " + (j + 1), { exact: true }).fill(name);
    }
    await button("清空选择").click();
    for (let j = count - 1; j <= count; j++)
      await modal.getByLabel("绘制第 " + j + " 行", { exact: true }).check();
    assert.equal(await button("带入绘图").isDisabled(), true);
    const checked = modal.getByLabel("已核对选中行、单位与列名");
    await checked.check();
    const val = modal.getByLabel("第 " + count + " 行第 2 列", { exact: true });
    assert.equal(await val.inputValue(), "28.4");
    await val.fill("—");
    assert.equal(await button("带入绘图").isDisabled(), true);
    await val.fill("28.4");
    assert.equal(await checked.isChecked(), false);
    await checked.check();
    await val.focus();
    await shot("table-proof", ".tp-photo rect");
    await button("带入绘图").click();
    await page.locator("[data-figure=bar] .js-plotly-plot").first().waitFor();
    await page.locator(".plot-loading").waitFor({ state: "detached" });
    await shot("table-plot", ".fig-origin");
    const file = page.waitForEvent("download");
    await button("下载校对记录").click();
    const info = JSON.parse(
      await fs.readFile(await (await file).path(), "utf8"),
    );
    assert.deepEqual(info.included, [count - 1, count]);
    assert.deepEqual(
      info.excluded,
      Array.from({ length: count - 2 }, (_, i) => i + 1),
    );
    assert.ok(/^[0-9a-f]{64}$/.test(info.source.sha256));
    assert.equal(info.source.page, 8);
    assert.deepEqual(
      info.cells.map((row) => row.slice(1).map((c) => c.value)),
      [
        ["27.3", "38.1"],
        ["28.4", "41.0"],
      ],
    );
    assert.ok(info.cells.flat().every((c) => c.bbox?.length === 4));
    await button("查看原表所在页").click();
    await page.getByAltText("PDF 第 8 页").waitFor();
  },
  async reader() {
    await page
      .getByRole("searchbox", { name: "搜索文献" })
      .fill("1706.03762v1");
    await page.locator('.paper-title[title="1706.03762v1.pdf"]').click();
    const goto = async (n) => {
      const input = page.getByLabel("跳转页码");
      await input.fill(String(n));
      await input.press("Enter");
      await page.getByAltText("PDF 第 " + n + " 页").waitFor();
      await wait(420);
    };
    await goto(2);
    await shot("reading", ".passage-zh");
    const ref = page
      .getByRole("button", { name: "查看文献 11", exact: true })
      .first();
    await ref.scrollIntoViewIfNeeded();
    await wait(160);
    const from = await page
      .locator(".notes-viewport")
      .evaluate((el) => el.scrollTop);
    await ref.click();
    await shot("reference", ".ref-detail .mention");
    assert.match(await page.locator(".ref-detail").innerText(), /Hochreiter/);
    assert.equal(await page.getByLabel("跳转页码").inputValue(), "10");
    await button("返回引用处").click();
    await page.getByAltText("PDF 第 2 页").waitFor();
    await wait(520);
    const back = await page
      .locator(".notes-viewport")
      .evaluate((el) => el.scrollTop);
    console.log("Restoration", from, back);
    result.scrollBackDiff = Math.abs(from - back);
    assert.ok(result.scrollBackDiff <= 8);
    await ref.click();
    await page.locator(".ref-detail .mention").last().click();
    await page.getByAltText("PDF 第 6 页").waitFor();
    await goto(3);
    await button("图表公式").click();
    await page.locator(".formula-render").first().waitFor();
    await page.locator(".formula-heading button").first().click();
    await page.locator(".area-highlight").first().waitFor();
    await page
      .locator(".formula-editor")
      .first()
      .evaluate((e) => e.scrollIntoView({ block: "center" }));
    await page
      .locator(".formula-source img")
      .first()
      .evaluate((e) => e.decode());
    await shot("math", ".formula-render");
    await goto(8);
    await button("图表公式").click();
    await shot("table", ".reading-table");
    await goto(2);
    await page.getByTitle("放大原文").click();
    await page.getByTitle("放大原文").click();
    const sync = () =>
      page.evaluate(() =>
        [
          ...document.querySelectorAll(".original-viewport,.notes-viewport"),
        ].map((el) => [el.scrollTop, el.scrollHeight - el.clientHeight]),
      );
    await wait(480);
    await page
      .locator(".original-viewport")
      .evaluate(
        (el) => (el.scrollTop = (el.scrollHeight - el.clientHeight) * 0.72),
      );
    await wait(380);
    const s1 = await sync();
    await page
      .locator(".notes-viewport")
      .evaluate(
        (el) => (el.scrollTop = (el.scrollHeight - el.clientHeight) * 0.07),
      );
    await wait(370);
    const s2 = await sync();
    result.scrolling = { s1, s2 };
    console.log("Scrolling", s1, s2);
    assert.ok(s1[1][0] > 0 && s2[0][0] < s1[0][0], "linked scrolling");
    await page
      .locator(".doc-selector select")
      .selectOption({ label: "Understanding Deep Learning" });
    await page.locator(".reader-outline").first().waitFor();
    await goto(541);
    await shot("last-page", ".pdf-image");
    await page.setViewportSize({ width: 390, height: 844 });
    await shot("reading-mobile");
  },

  async library() {
    await page.locator(".shelf-row").first().waitFor();
    await page.locator(".inbox").waitFor();
    await shot("library");
    await page.keyboard.press("Control+k");
    await page.keyboard.type("1706.03762");
    assert.ok((await page.locator(".shelf-row").count()) >= 2);
    await page.getByRole("searchbox", { name: "搜索文献" }).fill("");
    await page.locator(".inbox .button").first().click();
    await shot("version", ".version-excerpt");
    assert.match(await page.locator(".match-note").innerText(), /v7/);
    await page.keyboard.press("Escape");
    await page.setViewportSize({ width: 390, height: 844 });
    await shot("library-mobile");
    await page.setViewportSize({ width: 1366, height: 768 });
    await shot("library-laptop");
    await page.setViewportSize({ width: 1536, height: 960 });
    await nav("文献问答");
    await shot("research-desk", ".ask-box");
  },
};
try {
  const cases = process.argv.slice(2);
  for (const name of cases.length ? cases : Object.keys(scenarios)) {
    console.log("Start", name);
    page.setDefaultTimeout(30000);
    await page.setViewportSize({ width: 1536, height: 960 });
    // Each scenario starts from a fresh tab state in this disposable browser.
    // Returning from a paper within the same scenario must still restore it.
    if (page.url().startsWith(root))
      await page.evaluate(() => sessionStorage.clear());
    await page.goto(root, { waitUntil: "domcontentloaded" });
    await page.locator(".shelf-row").first().waitFor();
    await scenarios[name]();
  }
} catch (e) {
  console.error(String(e).slice(0, 650));
  errors.push(String(e).slice(0, 350));
  await page
    .screenshot({ path: path.join(out, "failure.png") })
    .catch(() => {});
} finally {
  await browser.close();
  await fs.writeFile(
    path.join(
      out,
      "checks-" + (process.argv.slice(2).join("-") || "all") + ".json",
    ),
    JSON.stringify(result, null, 2),
  );
  if (errors.length) {
    console.error(errors.slice(0, 12));
    process.exitCode = 1;
  }
}
