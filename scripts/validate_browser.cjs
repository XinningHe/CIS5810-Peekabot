/** Real-browser smoke with simulation, guards, screenshot and external input.
 * Input BASE_URL. Requires npm ci and npx playwright install chromium. */
const assert = require("node:assert/strict");
const { chromium } = process.env.CODEX_PRIMARY_RUNTIME_NODE_MODULES
  ? require(process.env.CODEX_PRIMARY_RUNTIME_NODE_MODULES + "/playwright")
  : require("playwright");
(async () => {
  const browser = await chromium.launch({
    headless: true,
    args: ["--no-sandbox"],
  });
  try {
    const page = await browser.newPage({
      viewport: { width: 1400, height: 1100 },
    });
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await page.goto(process.env.BASE_URL || "http://127.0.0.1:8000");
    await page.locator("#reset").click();
    await page.locator("#select").click();
    await page.waitForFunction(
      () => document.querySelector("#state").textContent === "TRACK",
    );
    await page.locator("#occlude").click();
    await page.waitForFunction(
      () => document.querySelector("#state").textContent === "MOVE",
    );
    await page.screenshot({
      path: "validation/recovery-map.png",
      fullPage: true,
    });
    for (let i = 0; i < 30; i++) {
      if ((await page.locator("#state").textContent()) === "TRACK") break;
      if (await page.locator("#ack").isEnabled())
        await page.locator("#ack").click();
      await page.waitForTimeout(200);
    }
    await page.waitForFunction(
      () => document.querySelector("#state").textContent === "TRACK",
    );
    assert.deepEqual(errors, []);
    assert.equal(await page.locator("#error").textContent(), "");
    console.log(
      "PASS: real browser map, selection, generated route, acknowledgments and recovery",
    );
  } finally {
    await browser.close();
  }
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
