"use strict";
const assert = require("node:assert/strict");
const { pathToFileURL } = require("node:url");
const { chromium } = require("playwright");

async function main() {
  const channel = process.env.CV_BROWSER_CHANNEL === "chromium" ? undefined : "chrome";
  const browser = await chromium.launch({channel});
  try {
    const page = await browser.newPage();
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    await page.goto(pathToFileURL(process.argv[2]).href);
    assert.deepEqual(errors, []);
    const el = selector => page.locator(selector);
    assert.equal(await el(".cv-done").count(), 5);
    await el(".cv-done input").first().check();
    assert.equal(await el("#cv-guide output").textContent(), "1 of 5 steps");
    assert.equal(await el("#cv-selection").textContent(), "0:8");
    assert.match(await el("#cv-elapsed").textContent(), /3 h 30 min/);
    await el("#cv-stop").press("Home");
    assert.equal(await el("#cv-frames .included").count(), 1);
    assert.match(await el("#cv-elapsed").textContent(), /Last frame 0 · Elapsed 0 h 0 min/);
    await el(".cv-trouble summary").nth(2).click();
    assert.ok(await el('a[href="#demo-local"]').isVisible());
    await page.setViewportSize({width: 390, height: 840});
    for (const selector of ["#cv-guide", "#cv-range", ".cv-trouble"]) {
      assert.ok(await el(selector).evaluate(node => node.scrollWidth <= node.clientWidth));
    }
    assert.deepEqual(errors, []);
    console.log("Verified the HeLa tutorial checklist, timeline, troubleshooting and mobile layout.");
  } finally {
    await browser.close();
  }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
