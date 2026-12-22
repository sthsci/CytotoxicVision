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
    const movieRequests = [];
    await page.route("https://journals.plos.org/**", route => {
      movieRequests.push(route.request().url());
      return route.abort();
    });
    page.on("pageerror", error => errors.push(error.message));
    await page.goto(pathToFileURL(process.argv[2]).href);
    assert.deepEqual(errors, []);
    const el = selector => page.locator(selector);
    assert.equal(await el("#cv-movies video").count(), 2);
    assert.equal(await el("#cv-movies video[src], video[autoplay]").count(), 0);
    assert.equal(await el('a[href="https://creativecommons.org/licenses/by/4.0/"]').count(), 1);
    for (const [i, name] of ["CHP134", "K562"].entries()) {
      const player = el("#cv-movies details").nth(i);
      const summary = player.locator("summary");
      assert.ok((await summary.textContent()).includes(name));
      await summary.click();
      const source = "https://journals.plos.org/plosone/article/file?type=supplementary&id=10.1371/journal.pone.0141074.s00" + (i + 1);
      await player.locator("video[src]").waitFor();
      assert.equal(await player.locator("video").getAttribute("src"), source);
      assert.equal(await player.locator("video").getAttribute("preload"), "none");
    }
    assert.deepEqual(movieRequests, []);
    assert.equal(await el(".cv-done").count(), 5);
    await el(".cv-done input").first().check();
    assert.equal(await el("#cv-guide output").textContent(), "1 of 5 steps");
    assert.equal(await el("#cv-selection").textContent(), "0:8");
    assert.equal(await el("#cv-elapsed").textContent(), "8 frames · Last frame 7");
    await el("#cv-stop").press("Home");
    assert.equal(await el("#cv-frames .included").count(), 1);
    assert.equal(await el("#cv-elapsed").textContent(), "1 frame · Last frame 0");
    await el("#cv-troubleshooting summary").nth(2).click();
    assert.ok(await el('a[href="#demo-local"]').isVisible());
    await page.setViewportSize({width: 390, height: 840});
    for (const selector of ["#cv-guide", "#cv-range", "#cv-movies", "#cv-troubleshooting"]) {
      assert.ok(await el(selector).evaluate(node => node.scrollWidth <= node.clientWidth));
    }
    assert.deepEqual(errors, []);
    console.log("Verified NK-cell movie links, on-demand loading, checklist, frame ranges, troubleshooting and mobile layout.");
  } finally {
    await browser.close();
  }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
