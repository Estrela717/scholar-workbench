/** Navigate from a real, freshly verified answer to a PDF and back. */
import { chromium } from "playwright";
import fs from "node:fs/promises";
import path from "node:path";
import { pathToFileURL } from "node:url";
import assert from "node:assert/strict";

const wide = { width: 1536, height: 960 };
const narrow = { width: 390, height: 844 };
const btn = (page, name) =>
  page.getByRole("button", { name, exact: true }).first();
const current = (page) => page.locator(".source-dots .chosen").innerText();
const draft = "请列出与上一问直接相关的两个约束。";

async function stable(page) {
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(450);
}

async function position(page, name, output, log) {
  await stable(page);
  const sizes = await page.evaluate(() => {
    const el = document.querySelector(".reading-guide");
    return {
      guideOverflow: Math.max(0, el.scrollWidth - el.clientWidth),
      pageOverflow: Math.max(
        0,
        document.documentElement.scrollWidth - innerWidth,
      ),
      width: innerWidth,
    };
  });
  log.views[name] = sizes;
  await page.screenshot({ path: path.join(output, name + ".png") });
  assert.ok(
    sizes.guideOverflow <= 1 && sizes.pageOverflow <= 1,
    name + " overflow",
  );
}

async function realAnswer(page, name) {
  const example = page
    .locator(".desk-examples button", { hasText: name })
    .first();
  await example.waitFor();
  assert.match(await example.innerText(), /已匹配/);
  await example.click();
  const response = page.waitForResponse(
    (r) => r.url().endsWith("/api/ask/stream"),
    { timeout: 180000 },
  );
  await btn(page, "提问").click();
  assert.equal((await response).status(), 200);
  await page.locator(".answer-lines").waitFor({ timeout: 180000 });
}

async function readerTrip(page, pageNumber, log, output) {
  const active = await current(page);
  const q = page.getByLabel("研究问题");
  await q.fill(draft);
  const source = page.locator(".evidence-rail .crop-preview");
  await source.locator("img").evaluate((el) => el.decode());
  await source.scrollIntoViewIfNeeded();
  await stable(page);
  const top = await page.evaluate(() => Math.round(scrollY));
  await source.click();
  await page
    .locator('.pdf-image[alt="PDF 第 ' + pageNumber + ' 页"]')
    .waitFor({ timeout: 30000 });
  await page.locator(".area-highlight").waitFor();
  if (page.viewportSize().width < 860) {
    await page.locator(".pdf-image").evaluate((x) => x.decode());
    await stable(page);
    await page.screenshot({
      path: path.join(output, "guide-phone-reader.png"),
    });
    const bounds = await page.locator(".area-highlight").evaluate((e) => {
      const rect = e.getBoundingClientRect();
      const pane = e.closest(".original-viewport").getBoundingClientRect();
      return {
        width: Math.round(rect.width),
        left: Math.round(rect.left - pane.left),
        right: Math.round(pane.right - rect.right),
      };
    });
    assert.ok(bounds.width >= 230 && bounds.left >= 0 && bounds.right >= 0);
    await btn(page, "查看整页").click();
    assert.equal(
      await page.locator(".zoom-control button").nth(1).innerText(),
      "100%",
    );
    await btn(page, "放大本段").click();
    await stable(page);
    assert.ok(
      Math.abs(
        (await page.locator(".area-highlight").boundingBox()).width -
          bounds.width,
      ) < 2,
    );
    log.phoneHighlight = bounds;
    await btn(page, "译文与工具").click();
    const marked = page
      .locator('[id^="read-block-"]')
      .filter({ hasText: /Daemo/ })
      .first();
    await marked.waitFor();
    await stable(page);
    assert.ok(
      await marked.evaluate(
        (e) =>
          e.getBoundingClientRect().top < innerHeight &&
          e.getBoundingClientRect().bottom > 0,
      ),
    );
    await btn(page, "原始页面").click();
    await page.locator(".area-highlight").waitFor();
    log.mobileSwitch = true;
  }
  await page.locator(".reader-return").click();
  await page.locator(".reading-guide").waitFor();
  await stable(page);
  const after = await page.evaluate(() => Math.round(scrollY));
  const delta = Math.abs(after - top);
  log.trips.push({ pageNumber, active, top, after, delta });
  assert.equal(await current(page), active);
  assert.equal(await q.inputValue(), draft);
  assert.ok(delta <= 8, "scroll position drift: " + delta);
  assert.ok(
    await page.evaluate(
      (t) =>
        ![JSON.stringify(localStorage), JSON.stringify(sessionStorage)].some(
          (x) => x.includes(t),
        ),
      draft,
    ),
  );
}

async function checkGuide(page, output, log) {
  const g = page.locator(".reading-guide");
  const links = g.locator("button");
  assert.ok((await links.count()) >= 5);
  for (let k = 0; k < (await links.count()); k++) {
    const l = links.nth(k);
    const ref = (await l.innerText()).match(/\[(\d+)\]/)[1];
    await l.click();
    assert.equal(await l.getAttribute("aria-pressed"), "true");
    assert.equal(await current(page), ref);
    const label = (await l.getAttribute("title")).match(/PDF 第 \d+ 页/)[0];
    assert.ok(
      (await page.locator(".evidence-rail .s-meta").innerText()).includes(
        label,
      ),
    );
    log.links += 1;
  }
  const named = g.getByRole("button", { name: /SQuAD 2\.0/ });
  await named.first().focus();
  await page.keyboard.press("Enter");
  const paragraph = page.locator(".evidence-rail .evidence-text");
  assert.match(await paragraph.textContent(), /SQuAD\s+2\.0/);
  await position(page, "guide-version", output, log);
  const source = g.locator(".guide-row", { hasText: "P18-2124" });
  const toggle = page.locator(".evidence-rail .neighbor-link");
  await source
    .getByRole("button", { name: /断词处/ })
    .first()
    .click();
  const first = await current(page);
  await toggle.click();
  assert.notEqual(await current(page), first);
  await toggle.click();
  assert.equal(await current(page), first);
  log.pairedPages = true;
  await source.getByRole("button", { name: /能力要求/ }).click();
  assert.match(await paragraph.textContent(), /abstain/i);
  await readerTrip(page, 1, log, output);
  const download = page.waitForEvent("download");
  await btn(page, "导出记录").click();
  const file = await download;
  const md = await fs.readFile(await file.path(), "utf8");
  for (const key of [
    "补查段落",
    "SQuAD 2.0",
    "能力要求",
    "构造方法",
    "跨页接续",
    "SHA-256",
  ]) {
    assert.ok(md.includes(key), key);
  }
  assert.ok(!md.includes(draft));
  log.markdown = true;
  await page.setViewportSize(narrow);
  await g.evaluate((el) => el.scrollIntoView({ block: "center" }));
  await position(page, "guide-phone", output, log);
  await source.getByRole("button", { name: /构造方法/ }).click();
  await stable(page);
  assert.match(await paragraph.textContent(), /crowdworkers/i);
  await readerTrip(page, 3, log, output);
  await page.setViewportSize(wide);
  await stable(page);
  await position(page, "guide-method", output, log);
}

export async function verifyDesk(browser, origin, credentials, output) {
  const url = new URL(origin);
  if (!(
    (url.protocol === "http:" && url.hostname === "127.0.0.1") ||
    url.origin === "https://zhiyan-review.test:9463"
  ))
    throw Error("Loopback test only");
  await fs.mkdir(output, { recursive: true });
  const context = await browser.newContext({
    viewport: wide,
    reducedMotion: "reduce",
    locale: "zh-CN",
  });
  const page = await context.newPage();
  page.setDefaultTimeout(20000);
  const log = {
    views: {},
    links: 0,
    trips: [],
    errors: [],
    blockedExternal: 0,
  };
  await context.route("**/*", async (route) => {
    const target = new URL(route.request().url());
    if (
      target.origin === origin ||
      ["blob:", "data:"].includes(target.protocol)
    )
      return route.continue();
    log.blockedExternal++;
    return route.abort();
  });
  page.on("pageerror", (e) => log.errors.push(e.message.slice(0, 155)));
  try {
    await page.goto(origin + "/review");
    await page.locator("input[name=password]").fill(credentials.password);
    await page.locator("form button").click();
    await page.locator(".shelf-row").first().waitFor();
    await page.locator(".sidebar nav button", { hasText: "文献问答" }).click();
    await realAnswer(page, "无答案问题");
    assert.match(await page.locator(".answer-lines").innerText(), /众包/);
    await checkGuide(page, output, log);
    for (const [name, token, selector, shot] of [
      ["归一化", /RMSNorm/i, "归一化位置", "guide-architecture"],
      ["引用评价", /流畅|fluency/i, "评价维度", "guide-metrics"],
    ]) {
      await btn(page, "新问题").click();
      assert.equal(await page.getByLabel("研究问题").inputValue(), "");
      await realAnswer(page, name);
      assert.match(await page.locator(".answer-lines").innerText(), token);
      await page
        .locator(".reading-guide button", { hasText: selector })
        .first()
        .click();
      await position(page, shot, output, log);
    }
    await page.locator(".sidebar-bottom button").first().click();
    await btn(page, "退出评审").click();
    await page.waitForURL(origin + "/review");
    assert.equal(
      await page.evaluate(async () => (await fetch("/api/status")).status),
      401,
    );
    log.logout = true;
    assert.equal(log.blockedExternal, 0);
    assert.deepEqual(log.errors, []);
    console.log(
      "Reader checks",
      log.links,
      log.trips,
      Object.keys(log.views),
      log.logout,
    );
  } catch (e) {
    log.errors.push(
      e.message.slice(0, 350).replaceAll(credentials.password, "[redacted]"),
    );
    if (!page.url().endsWith("/review"))
      await page
        .screenshot({ path: path.join(output, "guide-error.png") })
        .catch(() => {});
    e.message = log.errors.at(-1);
    if (e.stack)
      e.stack = e.stack.replaceAll(credentials.password, "[redacted]");
    throw e;
  } finally {
    await fs.writeFile(
      path.join(output, "guide-checks.json"),
      JSON.stringify(log, null, 2),
    );
    await context.close();
  }
}

if (
  process.argv[1] &&
  pathToFileURL(process.argv[1]).href === import.meta.url
) {
  const credentials = JSON.parse(
    await fs.readFile("runtime/national-review.json", "utf8"),
  );
  const port = Number(process.env.REVIEW_PORT) || 8776;
  const browser = await chromium.launch({
    channel: process.env.PW_CHANNEL || "msedge",
    headless: true,
  });
  try {
    await verifyDesk(
      browser,
      "http://127.0.0.1:" + port,
      credentials,
      "output/national-qa/reader-return",
    );
  } finally {
    await browser.close();
  }
}
