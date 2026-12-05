const assert = require("node:assert/strict");
const { chromium } = require("playwright");

async function main() {
  const browser = await chromium.launch({ headless: true });
  const base = "http://localhost:8000";
  const errors = [];
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
    page.on("pageerror", error => errors.push(error.message));
    await page.goto(`${base}/active-perception`);
    await page.waitForFunction(() => document.querySelector("#status").textContent.includes("Camera owner"));
    assert.equal(await page.title(), "Atlas × Peekabot — Active perception");
    await page.frameLocator("iframe").getByRole("heading", { name: "Live video" }).waitFor();
    assert.equal(await page.getByRole("button", { name: "Scan room", exact: true }).isEnabled(), true);
    await page.getByRole("button", { name: "Scan room", exact: true }).click();
    assert.match(await page.locator("#error").textContent(), /empty of moving people/);
    assert.equal((await page.request.get(`${base}/api/v1/atlas/status`).then(r => r.json())).run, null);
    assert.equal(await page.getByRole("button", { name: "Localize current frame" }).isEnabled(), false);
    assert.equal((await page.request.get(`${base}/api/v1/atlas/tag/7.png`)).status(), 200);

    await page.getByRole("button", { name: "New scene session" }).click();
    await page.waitForFunction(() => document.querySelector("#saved").options.length > 1);
    const run = await page.request.get(`${base}/api/v1/atlas/status`).then(r => r.json()).then(s => s.run);
    await page.locator("#saved").selectOption(run);
    await page.getByRole("button", { name: "Load scene" }).click();
    await page.waitForFunction(() => document.querySelector("#status").textContent.includes("loaded"));
    await page.screenshot({ path: "validation/workstation-desktop.png", fullPage: true });

    await page.setViewportSize({ width: 390, height: 844 });
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), true);
    await page.screenshot({ path: "validation/workstation-mobile.png", fullPage: true });
    assert.deepEqual(errors, []);
    console.log("PASS: workstation desktop/mobile browser, preview controls, scan guard, scene creation and reload, marker route and standalone iframe");
  } finally {
    await browser.close();
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
