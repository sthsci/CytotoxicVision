"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || "playwright");
const [url, artifacts] = process.argv.slice(2);

async function main() {
  const browser = await chromium.launch({
    channel: process.env.CV_BROWSER_CHANNEL === "chromium" ? undefined : "chrome",
    headless: true,
  });
  const page = await browser.newPage({viewport: {width: 1512, height: 982}});
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  const el = selector => page.locator(selector);
  const capture = name => page.screenshot({path: path.join(artifacts, "studio-" + name + ".png")});
  async function waitFor(selector) {
    await el(selector + ", #feedback.error").first().waitFor();
    if (await el("#feedback.error").count()) throw Error(await el("#message").textContent());
  }
  try {
    await page.goto(url);
    await waitFor("#catalog tbody tr:nth-child(3)");
    assert.equal(await el("#catalog tbody tr").count(), 3);
    assert.match(await el("#details").textContent(), /Nuclei/);
    await page.getByLabel("Filter by donor").selectOption("D02");
    assert.equal(await el("#catalog tbody tr").count(), 1);
    await page.getByLabel("Filter by donor").selectOption("");
    await el("#engines").click();
    await el("#modelList").getByRole("button", {name:"Test model"}).first().click();
    await el("#modelDialog").getByText("Verified ✓").waitFor();
    await el("#modelDialog").getByRole("button", {name:"Done"}).click();
    await el("#search").fill("D01");
    assert.equal(await el("#catalog tbody tr").count(), 1);
    await el("#search").fill("");
    await el("#selectVisible").click();
    assert.equal(await el("#catalog :checked").count(), 3);
    await capture("catalogue");

    await el("#toProcess").click();
    await el("#selectAvailableCandidates").click();
    const candidates=await el("#layers .row").count();
    assert(candidates>=2,"Installed watershed and thresholding should be available");
    const names=await el("#layers .row > button:first-child").allTextContents();
    assert.equal(new Set(names).size,names.length);
    await el("#selectAvailableCandidates").click();
    assert.equal(await el("#layers .row").count(),candidates,"Repeated selection must not duplicate recipes");
    assert.match(await el("#candidateSummary").textContent(),new RegExp(`${3*candidates} tasks across 3 selected fields`));
    while(await el("#layers .row").count()>1)await el("#layers .row").last().getByRole("button",{name:"×",exact:true}).click();
    await el("#even").click();
    await waitFor("#histograms canvas");
    assert.equal(await el("#steps .step").count(), 2);
    assert.equal(await el("#steps input[type=range]").first().inputValue(), "40");
    await capture("illumination");
    page.once("dialog", d=>d.accept());
    await el("#resetSteps").click();
    await waitFor("#histograms canvas");
    await el("#name").fill("Nuclei");
    await el("#operation").selectOption("normalize");
    await el("#add").click();
    assert.equal(await el("#operation option").count(), 95);
    await el("#findOp").fill("frangi");
    assert.equal(await el("#operation").inputValue(), "frangi");
    await el("#findOp").fill("");
    await el("#method").selectOption("threshold");
    const algorithm = el('#params [data-key="algorithm"]');
    assert.equal(await algorithm.locator("option").count(), 15);
    await algorithm.selectOption("manual");
    await el('#params [data-key="value"]').fill("0.35");
    await el("#predict").click();
    await waitFor("#stats details");
    assert.match(await el("#stats").textContent(), /^9 objects/);
    await el("#stats summary").click();
    await waitFor("#stats table");
    assert.match(await el("#stats").textContent(), /Intensity mean/);
    await el("#compareThresholds").click();
    await waitFor("#thresholdDialog[open]");
    assert.equal(await el("#thresholdGrid button").count(), 6);
    await el("#thresholdGrid button").first().click();
    await waitFor("#stats details");
    assert.equal(await algorithm.inputValue(), "otsu");
    await algorithm.selectOption("local_gaussian");
    await el('#params [data-key="block_size"]').fill("81");
    await el('#params [data-key="min_size"]').fill("100");
    await el('#params [data-key="offset"]').fill("-0.03");
    await el("#live").check();
    await waitFor("#stats details");
    assert.ok(Math.abs(Number(await el('[data-cutoff="offset"]').inputValue()) + 0.03) < 1e-6);
    await el('[data-cutoff="offset"]').press("ArrowLeft");
    await waitFor("#stats details");
    assert.ok(Number(await el('#params [data-key="offset"]').inputValue()) < -0.03);
    await el("#live").uncheck();
    await algorithm.selectOption("sauvola");
    assert.equal(await el('#params [data-key="block_size"]').count(), 1);
    assert.equal(await el('#params [data-key="value"]').count(), 0);
    await el("#helpToggle").click();
    assert.equal(await el("#params .guidance").first().isVisible(), false);
    await el("#helpToggle").click();
    await page.emulateMedia({reducedMotion:"reduce"});
    await page.setViewportSize({width:390,height:844});
    await el("#method").scrollIntoViewIfNeeded();
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    await page.setViewportSize({width:1512,height:982});
    await el("#method").selectOption("watershed");
    await el("#preview").click();
    await waitFor("#histograms canvas");
    assert.equal(await el("#images canvas").count(), 2);
    await el("#predict").click();
    await waitFor("#stats details");
    assert.match(await el("#stats").textContent(), /^9 objects/);
    await capture("preview");

    await el("#run").click();
    await waitFor("#review:not([hidden]) #runs tbody tr:nth-child(3)");
    const rows = el("#runs tbody tr");
    assert.equal(await rows.count(), 3);
    await rows.first().getByRole("button", {name: "Quality"}).click();
    await waitFor("#quality tbody tr:nth-child(2)");
    assert.equal(await el("#quality canvas").count(), 5);
    await capture("quality");

    for (const donor of ["D01", "D02", "D03"]) {
      const row = rows.filter({hasText: donor});
      await row.getByRole("button", {name: "Review masks"}).click();
      await page.waitForFunction(() => document.querySelector("#message")?.textContent.startsWith("Ready."));
      await el("#reviewer").fill("Synthetic review");
      await el("#status").selectOption("correct");
      await el("#save").click();
      await page.waitForFunction(() => document.querySelector("#message").textContent.startsWith("Saved.") &&
        !document.querySelector("#save").disabled);
      await el("#backStudio").click();
      await waitFor("#review:not([hidden]) #runs tbody tr:nth-child(3)");
      await row.getByText("1 / 2", {exact: true}).waitFor();
    }

    for (const row of await rows.all()) await row.getByRole("checkbox").check();
    await el("#toTrain").click();
    assert.match(await el("#approved").textContent(), /3 approved/);
    await el("#datasetName").fill("curated");
    await el("#curate").click();
    await waitFor("#counts tbody tr");
    await page.getByText("Dataset membership", {exact: true}).click();
    await waitFor("#members tbody tr:nth-child(3)");
    assert.equal(await el("#members tbody tr").count(), 3);
    for (const split of ["train", "validation", "test"])
      assert.equal(await el("#members").getByText(split, {exact: true}).count(), 1);
    await capture("dataset");
    await el('[data-page="fields"]').click();
    await el("#catalog .editLink").first().click();
    await el('#canvas').waitFor();
    assert.equal(await el('.tool-grid [data-tool="paint"]').count(), 1);
    assert.equal(await el('.tool-grid [data-tool="split"]').count(), 1);
    assert.equal(await el('.tool-grid [data-tool="merge"]').count(), 1);
    await page.waitForFunction(() => document.querySelector("#message")?.textContent.startsWith("Ready."));
    await capture("editor");
    await el("#backStudio").click();
    await waitFor("#review:not([hidden]) #runs tbody tr:nth-child(3)");
    await el('[data-page="fields"]').click();
    await el("#fieldActions").getByText("Annotate from scratch").click();
    assert.equal(await el("#method").inputValue(), "manual");
    await el("#live").uncheck();
    await page.waitForFunction(()=>!document.querySelector("main").inert);
    await el("#runEdit").click();
    await el("#backStudio").waitFor();
    await page.waitForFunction(() => document.querySelector("#message")?.textContent.startsWith("Ready."));
    await el("#backStudio").click();
    await waitFor("#review:not([hidden]) #runs tbody tr:nth-child(4)");
    assert.deepEqual(errors, []);
    fs.writeFileSync(path.join(artifacts, "studio-browser.json"), JSON.stringify({
      passed: true, fields: 3, frames: 6, approved: 3, browser_errors: errors
    }, null, 2) + "\n");
    console.log("Studio passed from acquisition through review and grouped dataset creation.");
  } catch (error) {
    console.error("Browser errors", errors, "Last message", await el("#message").textContent({timeout: 1000}).catch(() => ""));
    await capture("failure").catch(() => {});
    throw error;
  } finally {
    await browser.close();
  }
}

main().catch(error => {console.error(error.stack); process.exitCode = 1;});
