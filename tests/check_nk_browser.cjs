"use strict";
const assert = require("node:assert/strict");
const { chromium } = require("playwright");

async function main() {
  const channel = process.env.CV_BROWSER_CHANNEL === "chromium" ? undefined : "chrome";
  const browser = await chromium.launch({channel});
  try {
    const page = await browser.newPage();
    const el = selector => page.locator(selector);
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    async function ready(selector) {
      await el(selector + ", #feedback.error").first().waitFor({timeout:90000});
      if (await el("#feedback.error").count()) throw Error(await el("#message").textContent());
    }
    await page.goto(process.argv[2]);
    await el("#getNK").click();
    await ready("#catalog tbody tr:nth-child(2)");
    await page.getByText("Frame 0 / 29", {exact:true}).waitFor();
    await el("#playMovie").click();
    await page.waitForFunction(() => Number(document.querySelector("#movieFrame").value) > 0);
    await el("#catalog .link").filter({hasText:"K562"}).click();
    await page.getByText("Frame 0 / 30", {exact:true}).waitFor();
    await el("#tryNK").click();
    await ready("#stats details");
    assert.equal(await el("#frames").inputValue(), "0:8");
    assert.equal(await el("#name").inputValue(), "Targets");
    await el("#compareThresholds").click();
    await ready("#thresholdDialog[open]");
    assert.equal(await el("#thresholdGrid button").count(), 6);
    await el("#thresholdGrid button").first().click();
    await ready("#stats details");
    await el("#runEdit").click();
    await ready("#canvas");
    await page.waitForFunction(() => document.querySelector("#message")?.textContent.startsWith("Ready."));
    assert.deepEqual(errors, []);
    console.log("Verified the PLOS download, playback, target segmentation and mask editor.");
  } finally {
    await browser.close();
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
