// CI check, pass criterion 3 and the phone mark: load the built tool page in Chromium.
// Usage: node site/tool/check_browser.mjs <base url of the built site> <out.json>
//
// 1. Cold load, no throttling: bytes transferred and time from Calculate to a result
//    with an empty cache (criterion 3: at most 40 MB and 30 s).
// 2. Phone profile, warm cache: a mid-range phone emulated as Lighthouse does (4x CPU
//    slowdown, 390 x 844 touch screen). The page is reopened with the engine already in
//    the browser cache, a figure is changed and the time from Calculate to the result is
//    measured, including the engine start (owner's mark: at most 8 s).
import { writeFileSync } from "node:fs";
import { chromium } from "playwright";

const [base, outPath] = process.argv.slice(2);
const url = new URL("tool/", base).href;
const browser = await chromium.launch();

async function calculate(page, gold) {
  await page.waitForFunction(() => window.__tool && window.__tool.state !== "start");
  const before = await page.evaluate(() => window.__tool.done);
  await page.fill("input[name=gold_spot]", String(gold));
  const t0 = Date.now();
  await page.click("#t-run");
  await page.waitForFunction((n) => window.__tool.done > n, before, { timeout: 180000 });
  const state = await page.evaluate(() => window.__tool.state);
  return { state, ms: Date.now() - t0, status: await page.textContent("#t-status") };
}

// 1. Cold, unthrottled.
const coldContext = await browser.newContext();
const cold = await coldContext.newPage();
// Responses from the page and its worker; body sizes as transferred (encoded).
const responses = [];
coldContext.on("response", (r) => responses.push(r));
await cold.goto(url);
const coldRun = await calculate(cold, 2400);
let bytes = 0;
for (const r of responses) {
  const s = await r.request().sizes();
  bytes += s.responseBodySize + s.responseHeadersSize;
}
await coldContext.close();

// 2. Phone profile with a warm cache: a persistent context keeps the HTTP cache.
const phone = await chromium.launchPersistentContext("", {
  viewport: { width: 390, height: 844 }, deviceScaleFactor: 3, isMobile: true, hasTouch: true,
});
const page = phone.pages()[0] ?? (await phone.newPage());
const cdp = await phone.newCDPSession(page);
await page.goto(url);
const warmUp = await calculate(page, 2400);
await cdp.send("Emulation.setCPUThrottlingRate", { rate: 4 });
await page.reload();
const phoneRun = await calculate(page, 2300);
const second = await calculate(page, 2200);
await phone.close();
await browser.close();

const out = {
  transferred_mb: bytes / 1e6,
  cold: coldRun,
  phone_warm_first: phoneRun,
  phone_warm_next: second,
  warm_up: warmUp,
};
writeFileSync(outPath, JSON.stringify(out, null, 1));
console.log(JSON.stringify(out, null, 1));
