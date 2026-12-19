/** Capture real local UI interactions as well as three original editorial cards.
 * Each audio beat gets a small color timecode in a 18px overscan strip. The
 * encoder removes this strip, maps real waits to speech and keeps raw clips
 * locally. No app data or model responses are injected into the DOM.
 */
import { chromium } from "playwright";
import assert from "node:assert/strict";
import fs from "node:fs/promises";
import { pathToFileURL } from "node:url";
import path from "node:path";
import { randomUUID } from "node:crypto";
import { performance } from "node:perf_hooks";

const APP = process.env.SCHOLAR_TEST_URL || "http://127.0.0.1:8775";
if (!/^http:\/\/127\.0\.0\.1:\d+$/.test(APP))
  throw Error("Only a local private service is permitted");
const target = path.resolve("artifacts/national/film");
const raw = path.join(target, "raw");
const proof = path.join(target, "captures");
const narration = JSON.parse(await fs.readFile("media/narration.json", "utf8"));
const keys = process.argv.slice(2);
for (const dir of [raw, proof]) await fs.mkdir(dir, { recursive: true });
const browser = await chromium.launch({
  channel: process.env.PW_CHANNEL || "msedge",
  headless: true,
});
const W = 1920,
  H = 956;
let page, ctx, key, scene, log, start, idx, errors;
const button = (name) =>
  page.getByRole("button", { name, exact: true }).first();
const wait = (ms) => page.waitForTimeout(ms);
const nav = async (s) => {
  await page.locator(".sidebar nav button", { hasText: s }).click();
  await wait(300);
};

const expect = async (s, ms = 160000) => {
  await page.locator(s).first().waitFor({ timeout: ms });
  await wait(280);
};
const visible = async (locator) => {
  await locator.first().scrollIntoViewIfNeeded();
  await wait(380);
};
async function focus(locator) {
  await locator
    .first()
    .evaluate((el) =>
      el.scrollIntoView({ block: "center", behavior: "smooth" }),
    );
  await wait(800);
}
async function point(locator, press = false) {
  await visible(locator);
  const rect = await locator.first().boundingBox();
  assert.ok(rect);
  await page.mouse.move(rect.x + rect.width / 2, rect.y + rect.height / 2, {
    steps: 18,
  });
  await wait(250);
  if (press) await locator.first().click();
}
const click = (locator) => point(locator, true);
async function setup() {
  await page.goto(APP, { waitUntil: "domcontentloaded" });
  if (key === "versions") await button("导入文献").waitFor();
  else await expect(".shelf-row");
  const info = await page.evaluate(async () => ({
    docs: await fetch("/api/documents?compact=true").then((r) => r.json()),
  }));
  if (
    !info.docs.every((x) =>
      /^(?:\d{4}\.\d{5}v\d+|gpt-[12]|attention-v1-scan-local|UnderstandingDeepLearning_02_09_26_C|1607.06450v1)\.pdf$/i.test(
        x.filename,
      ),
    )
  )
    throw Error("This recording can only use the public sample library");
  // Set a session just for this clip. Existing user histories are never read.
  await page.evaluate(
    (space) => localStorage.setItem("scholar-research-space", space),
    randomUUID().replaceAll("-", ""),
  );
  await page.evaluate(() => {
    const style = document.createElement("style");
    style.textContent =
      ".capture-pointer{position:fixed;top:0;left:0;z-index:2147483639;background:#67f0c231;border:2px solid #0b7669;border-radius:50%;width:37px;height:37px;pointer-events:none;transform:translate(-50%,-50%);box-shadow:0 0 0 3px #ffffffbf;opacity:0}.capture-pointer:after{content:'';position:absolute;top:50%;left:50%;width:7px;height:7px;background:#095d56;border-radius:50%;transform:translate(-50%,-50%)}";
    document.head.append(style);
    const pointer = document.createElement("div");
    pointer.className = "capture-pointer";
    document.body.append(pointer);
    let timer;
    document.addEventListener(
      "pointermove",
      (e) => {
        pointer.style.left = e.clientX + "px";
        pointer.style.top = e.clientY + "px";
        pointer.style.opacity = 1;
        clearTimeout(timer);
        timer = setTimeout(() => {
          pointer.style.opacity = 0;
        }, 1550);
      },
      true,
    );
    document.addEventListener(
      "pointerdown",
      () =>
        pointer.animate(
          [
            { scale: "1" },
            { scale: ".75", background: "#1bbb91aa" },
            { scale: "1.4", opacity: 0.3 },
          ],
          { duration: 500 },
        ),
      true,
    );
  });
  return info.docs;
}

async function marker(n) {
  await page.evaluate(async (n) => {
    let bar = document.getElementById("__timecode");
    if (!bar) {
      bar = document.createElement("div");
      bar.id = "__timecode";
      bar.style.cssText =
        "position:fixed;bottom:0;left:0;width:56px;height:16px;z-index:2147483647;pointer-events:none;display:block";
      document.body.appendChild(bar);
    }
    bar.style.background =
      n < 0 ? "rgb(245,5,209)" : "rgb(" + (28 + n * 38) + ",252,12)";
    // Place new markers in the browser's top layer, even over modal backdrops.
    if ("showPopover" in bar) {
      if (bar.matches(":popover-open")) bar.hidePopover();
      bar.setAttribute("popover", "manual");
      Object.assign(bar.style, {
        border: "none",
        margin: "0",
        padding: "0",
        top: "auto",
        right: "auto",
      });
      bar.showPopover();
    }
    await new Promise((resolve) =>
      requestAnimationFrame(() => requestAnimationFrame(resolve)),
    );
  }, n);
}

async function beat(action, hold = 1320) {
  const t = performance.now();
  await marker(idx);
  log.push({ i: idx, wall: (t - start) / 1000 });
  if (action) await action();
  await wait(Math.max(hold, 2450 - (performance.now() - t)));
  await page.evaluate(() => document.fonts.ready);
  // Screenshots with a clipped viewport can inject rescaled frames into VP9.
  // Extract proof frames from the finalized capture in assemble_national.py.
  idx++;
}
async function card() {
  const url = pathToFileURL(path.resolve("media/film.html"));
  url.search = key;
  await page.goto(url.href);
  await wait(450);
  for (let i = 0; i < scene.lines.length; i++)
    await beat(
      () => page.evaluate((i) => window.step(i), i),
      key === "outro" ? 4200 : 2200,
    );
}
async function read(name) {
  const search = page.getByRole("searchbox", { name: "搜索文献" });
  await search.fill(name.replace(/\.pdf$/, ""));
  const row = page.locator('.paper-title[title="' + name + '"]');
  await row.waitFor();
  await row.click();
  await expect(".pdf-image");
}
async function toPage(n) {
  const f = page.getByLabel("跳转页码");
  await f.fill(String(n));
  await f.press("Enter");
  await page.getByAltText("PDF 第 " + n + " 页").waitFor();
  await wait(460);
}
async function example(type, run = true) {
  await click(page.locator(".desk-examples button", { hasText: type }));
  assert.ok((await page.locator(".pick-chips button").count()) >= 1);
  if (run) await click(button("提问"));
}
async function answer(type, selector = ".answer-lines") {
  await nav("文献问答");
  await example(type);
  await expect(selector);
}
async function measurement() {
  await nav("文献问答");
  await button("数值复算").click();
  await button("试算两篇论文中的哈勃常数").click();
  await expect(".measure-variables");
}
async function confirm() {
  await page.getByLabel(/已核对对象/).check();
  await wait(420);
  await page.getByLabel(/按对称的标准/).check();
}
const scripts = {
  intro: card,
  models: card,
  benchmark: card,
  outro: card,
  async science() {
    await setup();
    await nav("文献问答");
    await beat(async () => {
      await example("跨学科复算", false);
    });
    await beat(async () => {
      await point(page.getByLabel("研究问题"));
      await click(button("提问"));
      await expect(".run-trace", 35000);
    });
    await beat(async () => {
      await expect(".answer-lines");
      const result = await page.locator(".answer-lines").innerText();
      assert.match(result, /67\.4/);
      assert.match(result, /73\.04/);
      assert.doesNotMatch(result, /67\.36|73\.30/);
    });
    await beat(async () => {
      await click(page.locator(".answer-lines .cite-id").last());
      await visible(page.locator(".crop-preview"));
      await wait(3250);
      await click(button("核对原值并复算差值"));
      await expect(".measure-variables");
    }, 800);
  },
  async uncertainty() {
    await setup();
    await measurement();
    await beat(async () => point(page.locator(".measure-card mark").first()));
    await beat(async () => point(page.locator(".measure-card mark").last()));
    await beat(async () => {
      await point(page.getByLabel("共同单位"));
      await page.getByLabel(/已核对对象/).check();
    });
    await beat(async () => {
      await page.getByLabel(/按对称的标准/).check();
      await point(page.getByLabel(/相关系数/));
      await click(button("复算差值"));
      await expect(".measure-result");
    });
  },
  async sensitivity() {
    await setup();
    await measurement();
    await confirm();
    await button("复算差值").click();
    await expect(".measure-result");
    await wait(700);
    await beat(async () => {
      assert.match(
        await page.locator(".measure-metrics").innerText(),
        /4\.888/,
      );
      await point(page.locator(".measure-metrics b").last());
    });
    await beat(async () => {
      const r = page.getByLabel(/相关系数/);
      await click(r);
      await r.fill("0.5");
      await click(button("复算差值"));
      await expect(".measure-result");
      assert.match(await page.locator(".measure-metrics").innerText(), /6\.26/);
    });
    await beat(async () => {
      await point(page.locator(".measure-formula"));
      const file = page.waitForEvent("download");
      await click(button("导出原值与计算记录"));
      assert.match((await file).suggestedFilename(), /json$/);
    });
    await beat(async () => point(page.locator(".measure-alt").first()));
  },
  async versions() {
    assert.equal(
      APP,
      "http://127.0.0.1:8797",
      "Use a new, isolated empty filming directory",
    );
    const docs = await setup();
    assert.equal(
      docs.length,
      0,
      "Only import public samples into an empty filming directory",
    );
    async function importFile(version) {
      await click(button("导入文献"));
      await wait(420);
      const filename = "1706.03762v" + version + ".pdf";
      await page
        .locator('input[accept="application/pdf,.pdf"]')
        .setInputFiles(path.resolve("data-national", "samples", filename));
      await expect('.paper-title[title="' + filename + '"]:enabled');
    }
    await beat(async () => {
      await importFile(7);
      await wait(1200);
      await importFile(1);
    });
    await beat(async () => {
      await expect(".version-excerpt");
      assert.match(await page.locator(".match-note").innerText(), /v7/);
      await point(page.locator(".match-note"));
    });
    await beat(async () => {
      await click(button("下一处差异"));
      await focus(page.locator(".version-excerpt").first());
      await point(page.locator(".version-excerpt").last());
    });
    await beat(async () => {
      await button("两版都保留").waitFor({ timeout: 100000 });
      await page.waitForFunction(() =>
        Array.from(document.querySelectorAll("button")).some(
          (el) => el.textContent.includes("两版都保留") && !el.disabled,
        ),
      );
      await point(button("两版都保留"));
      await wait(650);
      await click(button("两版都保留"));
      await page
        .locator(".version-excerpt")
        .first()
        .waitFor({ state: "detached" });
      await wait(850);
    });
  },
  async parsing() {
    await setup();
    await read("attention-v1-scan-local.pdf");
    await beat(async () => {
      await toPage(8);
      await expect(".read-chunk");
    });
    await beat(async () => {
      await point(page.locator(".read-chunk").first());
      await page.locator(".read-chunk").first().click();
    });
    await beat(async () => {
      await click(button("图表公式"));
      await expect(".reading-table");
      await point(page.locator(".reading-table").first());
    });
    await beat(async () => {
      await nav("文献库");
      await read("UnderstandingDeepLearning_02_09_26_C.pdf");
      await point(page.locator(".reader-outline"));
    });
    await beat(async () => {
      await toPage(541);
      await page.getByAltText("PDF 第 541 页").evaluate((el) => el.decode());
      await point(page.getByLabel("跳转页码"));
    });
  },
  async reading() {
    await setup();
    await read("1706.03762v1.pdf");
    await toPage(2);
    await expect(".passage-zh");
    await beat(async () => {
      await click(page.getByTitle("放大原文"));
      await click(page.getByTitle("放大原文"));
    });
    await beat(async () => {
      await page
        .locator(".notes-viewport")
        .evaluate((el) => el.scrollTo({ top: 1050, behavior: "smooth" }));
      await wait(1500);
      await page
        .locator(".original-viewport")
        .evaluate((el) => el.scrollTo({ top: 5, behavior: "smooth" }));
    });
    await beat(async () => {
      const p = page
        .locator(".passage-en")
        .filter({ hasText: /attention/i })
        .first();
      await visible(p);
      await p.evaluate((el) => {
        const root = el.firstChild;
        if (!root || root.nodeType !== 3) return;
        const r = document.createRange();
        r.setStart(root, 0);
        r.setEnd(root, Math.min(101, root.textContent.length));
        window.getSelection().removeAllRanges();
        window.getSelection().addRange(r);
        el.dispatchEvent(new MouseEvent("mouseup", { bubbles: true }));
      });
      await wait(1050);
    });
    await beat(async () => {
      await page.evaluate(() => window.getSelection().removeAllRanges());
      await page.keyboard.press("Escape");
      await click(button("查看文献 11"));
      await expect(".ref-detail .mention");
      await wait(1350);
      await click(button("返回引用处"));
      await page.getByAltText("PDF 第 2 页").waitFor();
    });
  },
  async math() {
    await setup();
    await read("1706.03762v1.pdf");
    await toPage(4);
    const card = page.locator(".formula-editor").first();
    await beat(async () => {
      await click(button("图表公式"));
      await expect(".formula-render");
      await card.locator(".formula-source img").evaluate((im) => im.decode());
      await focus(card);
    });
    await beat(async () => {
      await click(card.getByRole("button", { name: "定位原始公式" }));
      await expect(".area-highlight");
      await wait(600);
      await point(card.locator(".formula-source img"));
    });
    await beat(async () => {
      await click(card.getByRole("button", { name: "视觉大模型" }));
      await expect(".formula-difference");
      assert.match(
        await card.locator(".formula-difference").innerText(),
        /下标/,
      );
      await point(card.locator(".formula-render"));
      await wait(700);
    });
    await beat(async () => {
      await click(card.getByRole("button", { name: "公式专用" }));
      await point(card.locator(".formula-render"));
      await wait(500);
      await point(card.locator(".formula-source img"));
    });
    await beat(async () => {
      await point(card.locator(".formula-difference"));
      const file = page.waitForEvent("download");
      await click(button("导出 LaTeX"));
      assert.match((await file).suggestedFilename(), /tex$/);
    });
  },
  async table() {
    await setup();
    await read("attention-v1-scan-local.pdf");
    await toPage(8);
    await button("图表公式").click();
    await expect(".reading-table");
    const modal = page.getByRole("dialog", { name: "核对表格并绘图" });
    await beat(async () => {
      await click(button("28.4"));
      await wait(500);
      await click(button("核对并绘图"));
      await modal.waitFor();
    });
    const count = await modal.locator("tbody tr").count();
    const cell = (n, j) =>
      modal.getByLabel("第 " + n + " 行第 " + j + " 列", { exact: true });
    await beat(async () => {
      await click(cell(count, 4));
      await wait(900);
      await click(cell(count - 1, 4));
    });
    await beat(async () => {
      await click(button("清空选择"));
      for (let j = count - 1; j <= count; j++)
        await modal.getByLabel("绘制第 " + j + " 行", { exact: true }).check();
      for (const [j, name] of ["Model", "EN-DE BLEU", "EN-FR BLEU"].entries())
        await modal.getByLabel("列名 " + (j + 1), { exact: true }).fill(name);
      await click(cell(count, 2));
      assert.equal(await cell(count, 2).inputValue(), "28.4");
      assert.equal(await cell(count, 3).inputValue(), "41.0");
      assert.equal(await cell(count - 1, 2).inputValue(), "27.3");
      assert.equal(await cell(count - 1, 3).inputValue(), "38.1");
    });
    await beat(async () => {
      await click(modal.getByLabel("已核对选中行、单位与列名"));
      await click(button("带入绘图"));
      await expect("[data-figure=bar] .js-plotly-plot");
      await page.locator(".plot-loading").waitFor({ state: "detached" });
    });
    await beat(async () => {
      await point(page.locator(".fig-origin"));
      const file = page.waitForEvent("download");
      await click(button("下载校对记录"));
      const info = JSON.parse(
        await fs.readFile(await (await file).path(), "utf8"),
      );
      assert.equal(info.source.printed_number, "2");
      assert.ok(info.cells.flat().every((c) => c.bbox?.length === 4));
    });
  },
  async agent() {
    await setup();
    await nav("文献问答");
    await beat(async () => {
      await point(
        page.locator(".desk-examples button", { hasText: "实验条件" }),
      );
    });
    await beat(async () => example("实验条件", false));
    await beat(async () => {
      await click(button("提问"));
      await expect(".run-trace", 25000);
    }, 880);
    await beat(async () => {
      await expect(".answer-lines");
      await click(page.locator(".desk-details summary"));
      await focus(page.locator(".run-trace"));
    });
    await beat(async () => {
      await focus(page.locator(".claim-panel"));
      await point(page.locator(".claim-row").first());
    });
  },
  async answer() {
    await setup();
    await answer("实验条件");
    await beat(async () => {
      assert.match(await page.locator(".answer-lines").innerText(), /P100/);
      await click(page.locator(".answer-lines .cite-id").first());
    });
    await beat(async () => {
      await point(page.locator(".crop-preview"));
      await wait(3000);
    });
    await beat(async () => {
      await click(button("新问题"));
      await example("核查假设");
      await expect(".answer-lines");
    });
    await beat(async () => {
      assert.match(
        await page.locator(".answer-lines").innerText(),
        /不足|未找到/,
      );
      await point(page.locator(".answer-lines"));
    });
  },
  async matrix() {
    await setup();
    await answer("模型演进", ".study-comparison");
    const table = page.locator(".study-comparison");
    await beat(async () => {
      await focus(table);
      await click(table.locator(".cite-id").last());
    });
    await beat(async () => {
      await click(table.locator(".cite-id").first());
    });
    await beat(async () => {
      await click(page.locator(".matrix-hint", { hasText: /117M/ }).first());
      await expect(".proof-chain");
    });
    await beat(async () => {
      await focus(page.locator(".proof-chain"));
      await click(page.locator(".proof-chain button").first());
    });
    await beat(async () => click(page.locator(".proof-chain button").nth(1)));
  },
  async vision() {
    await setup();
    await answer("模型演进", ".study-comparison");
    await beat(async () => {
      await click(page.locator(".matrix-hint", { hasText: /查看图/ }));
      await expect(".open-plate img");
      await focus(page.locator(".visual-proof"));
    });
    await beat(async () => {
      await click(button("标亮 OCR 位置"));
      assert.ok((await page.locator(".open-plate i").count()) >= 2);
      await point(page.locator(".open-plate img"));
    });
    await beat(async () => {
      await click(page.locator(".open-plate img"));
      await page.getByAltText("PDF 第 4 页").waitFor();
      await wait(700);
      await click(page.getByTitle("放大原文"));
    });
  },
  async discovery() {
    const docs = await setup();
    await nav("发现论文");
    await expect(".paper-options>button");
    await beat(async () => {
      await click(button("沿引文查找"));
      await page
        .getByLabel("当前文献")
        .selectOption(docs.find((d) => d.arxiv_id === "1706.03762v1").id);
      await expect(".hunt-refs article");
    });
    await beat(async () => {
      await click(page.locator(".hunt-paper summary"));
      await focus(page.locator(".cite-context"));
    });
    await beat(async () => {
      await click(button("主题追踪"));
      await wait(1000);
      await click(button("检索与推荐"));
      await click(button("有代码线索"));
      await click(page.locator(".paper-options>button", { hasText: "LoRA:" }));
      await expect(".repo-grid");
    });
    await beat(async () => {
      await click(
        page.getByRole("button", { name: "感兴趣", exact: true }).last(),
      );
      await expect(".preference-pair [aria-pressed=true]");
    });
  },
  async network() {
    await setup();
    await nav("引用图谱");
    await expect(".net-node");
    await beat(async () => {
      await focus(page.getByLabel("文献引用关系图"));
      await point(page.locator(".node-intro h3"));
      await wait(1000);
    });
    await beat(async () => {
      const box = page.getByLabel("定位节点");
      await box.fill("1810.04805");
      await box.press("Enter");
      await wait(850);
      await click(button("时间线"));
    });
    await beat(async () => {
      await click(button("一跳"));
      await click(page.locator(".list-modes button").nth(1));
      await click(page.locator(".rank-list button").first());
      await expect(".edge-proof");
    });
    await beat(async () => {
      await point(page.locator(".edge-proof"));
    });
  },
  async frontier() {
    await setup();
    await nav("引用图谱");
    await expect(".net-node");
    await click(button("研究方向"));
    await expect(".frontier-inspection");
    await page.locator(".library-tabs button", { hasText: "有进展" }).click();
    await expect(".comparison-check");
    await beat(async () =>
      point(
        page.locator(".frontier-inspection h2,.frontier-inspection h3").first(),
      ),
    );
    await beat(async () => {
      await point(page.locator(".comparison-check"));
      await focus(page.locator(".comparison-check"));
    });
    await beat(async () => point(page.locator(".frontier-inspection").first()));
    await beat(async () => {
      await click(page.locator(".library-tabs button", { hasText: "待复核" }));
      await wait(450);
    });
  },
  async writing() {
    await setup();
    await nav("写作工坊");
    await beat(async () => {
      await point(button("填入示例"));
      await button("填入示例").click();
    });
    await beat(async () => {
      await button("生成框架").click();
      await expect(".manuscript");
      await expect(".draft-proof");
    });
    await beat(async () => {
      await click(page.locator(".draft-anchor"));
      await button("查看原页").waitFor();
      await point(button("查看原页"));
    });
    await beat(async () => {
      await click(button("方法图"));
      await button("填入示例").click();
      await button("生成方法图").click();
      await expect(".diagram-zoom img");
      await focus(page.locator(".diagram-zoom img"));
      await wait(1000);
    });
    await beat(async () => {
      await click(button("学术英译"));
      await button("填入示例").click();
      await button("翻译为英文").click();
      await expect(".translation-copy");
    });
  },
  async clips() {
    await setup();
    await read("1810.04805v2.pdf");
    await toPage(1);
    const paragraph = page
      .locator(".read-chunk")
      .filter({ hasText: /We introduce a new/i })
      .first();
    await click(paragraph.locator(".clip-action"));
    await button("原文已加入证据夹").waitFor();
    await answer("实验条件");
    await page.locator(".answer-lines .cite-id").first().click();
    const image = page.locator(".crop-preview");
    await expect(".crop-preview img");
    await beat(async () => {
      await point(image);
      await wait(600);
    });
    await beat(async () => {
      await click(page.locator(".evidence-rail .clip-action"));
      await button("原文已加入证据夹").waitFor();
      await click(button("证据夹"));
      await expect(".clip-row");
      assert.equal(await page.locator(".clip-row").count(), 2);
    });
    const choose = async (note) => {
      await page
        .locator(".clip-judgement button", { hasText: "可引用" })
        .click();
      await page.locator(".clip-shelf textarea").fill(note);
      await button("保存核对").click();
      await wait(390);
      await button("选作写作依据").click();
      await wait(390);
    };
    await beat(async () => {
      await choose("核对训练卡型号，区分 base 与 big 的用时。");
      await page.locator(".clip-row").last().click();
      await wait(900);
      await choose("保留双向上下文与预训练任务的限定。");
    });
    await beat(async () => {
      await page.locator(".clip-shelf footer .primary").click();
      await expect(".writing-direction");
      await page
        .locator(".studio-layout textarea")
        .first()
        .fill("Transformer 的训练条件与 BERT 的预训练目标");
      await wait(700);
      await click(button("生成综述"));
      await expect(".manuscript");
      await wait(1600);
    });
    await beat(async () => {
      await click(page.locator(".draft-anchor"));
      await click(button("查看原页"));
      await expect(".pdf-image");
      await expect(".area-highlight");
      await wait(1200);
    });
  },
  async chart() {
    await setup();
    await nav("写作工坊");
    await button("数据绘图").click();
    await expect(".fig-kinds");
    await beat(async () => {
      await page
        .locator('input[accept*=".csv"]')
        .setInputFiles(path.resolve("src/ocr-observations.csv"));
      await expect(".js-plotly-plot");
      await page.locator(".plot-loading").waitFor({ state: "detached" });
    });
    await beat(async () => {
      await click(button("柱状图"));
      await expect('[data-figure="bar"] .js-plotly-plot');
      await wait(650);
      await click(button("三维雷达图"));
      await expect('[data-figure="radar3d"] .js-plotly-plot');
    });
    await beat(async () => {
      await click(button("折线图"));
      await expect('[data-figure="line"] .js-plotly-plot');
      await wait(600);
      await point(page.locator(".fig-caption"));
    });
    await beat(async () => {
      await click(page.locator(".script-exports summary"));
      await focus(page.locator(".export-tools"));
      await click(button("Matplotlib"));
      const download = page.waitForEvent("download");
      await click(button("下载 .py"));
      assert.match((await download).suggestedFilename(), /\.py$/);
    });
  },
};
let failures = 0;
try {
  for (const entry of narration.scenes) {
    key = entry.key;
    if (keys.length && !keys.includes(key)) continue;
    scene = entry;
    errors = [];
    log = [];
    idx = 0;
    ctx = await browser.newContext({
      viewport: { width: W, height: H },
      deviceScaleFactor: 1,
      locale: "zh-CN",
      recordVideo: { dir: raw, size: { width: W, height: H } },
    });
    page = await ctx.newPage();
    page.setDefaultTimeout(15000);
    page.setDefaultNavigationTimeout(55000);
    const video = page.video();
    page.on("pageerror", (err) => errors.push(err.message.slice(0, 240)));
    page.on("response", (r) => {
      if (r.status() >= 400)
        errors.push(r.status() + " " + new URL(r.url()).pathname);
    });
    start = performance.now();
    console.log("Capture", key);
    try {
      await scripts[key]();
      assert.equal(idx, scene.lines.length);
      assert.deepEqual(errors, []);
      await marker(-1);
      await wait(640);
      await ctx.close();
      const recording = await video.path();
      const data = {
        key,
        recording: path.basename(recording),
        seconds: (performance.now() - start) / 1000,
        log,
        errors,
      };
      await fs.writeFile(
        path.join(raw, key + ".json"),
        JSON.stringify(data, null, 2),
      );
      console.log("Saved", key, idx, Math.round(data.seconds));
    } catch (err) {
      failures++;
      console.log("Error", key, err.message.slice(0, 700), errors);
      await page
        .screenshot({ path: path.join(proof, "failed-" + key + ".png") })
        .catch(() => {});
      await ctx.close();
    }
  }
} finally {
  await browser.close();
}
if (failures) process.exitCode = 1;
