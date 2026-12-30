"use strict";
const assert=require("node:assert/strict");
const path=require("node:path");
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||"playwright");
const [url,artifacts]=process.argv.slice(2);
(async()=>{
 const browser=await chromium.launch({channel:process.env.CV_BROWSER_CHANNEL==="chromium"?undefined:"chrome",headless:true});
 const page=await browser.newPage({viewport:{width:1512,height:982}}),errors=[];
 page.on("pageerror",e=>errors.push(e.message));
 const el=s=>page.locator(s);
 async function settled(){
  await page.waitForFunction(()=>!document.querySelector("main").inert);
  if(await el("#feedback.error").count())throw Error(await el("#message").textContent());
 }
 async function save(selector){
  const old=await el("#analysisStatus").textContent();
  await el(selector).click();
  await page.waitForFunction(old=>document.querySelector("#analysisStatus").textContent!==old||document.querySelector("#feedback.error"),old);
  await settled();
 }
 try{
  await page.goto(url);await el("#catalog tbody tr").first().waitFor();
  await el('nav [data-stage="tracking"]').click();
  await el('#analysisPopulations [data-field="name"]').first().waitFor();
  await el("#analysisReviewer").fill("Browser reviewer");
  await el("#analysisMode").selectOption("outcomes");
  await el('#analysisPopulations [data-field="reporter_channel"]').selectOption("2");
  await save("#analysisConfigure");
  await el("#analysisTracker").selectOption("btrack");
  await el("#analysisTrack").click();
  await page.waitForFunction(()=>document.querySelector("#analysisCell").options.length>1||document.querySelector("#feedback.error"));
  await settled();
  const trackedCount=await el("#analysisCell option").count();
  const trackedRevision=await el("#analysisHistory").inputValue();
  const cell=await el("#analysisCell option").nth(1).getAttribute("value");
  await el("#analysisCell").selectOption(cell);
  await el("#analysisTrace canvas").waitFor();
  await el("#trackFrame").fill("3");await save("#analysisEditTrack");
  assert.equal(await el("#analysisCell option").count(),trackedCount+1);
  await page.getByText("Revision history",{exact:true}).click();
  await el("#analysisHistory").selectOption(trackedRevision);await save("#analysisRestore");
  assert.equal(await el("#analysisCell option").count(),trackedCount);
  await page.screenshot({path:path.join(artifacts,"analysis-tracking.png")});
  await save("#analysisApproveTracks");
  await el("#contactDistance").fill("0.5");await el("#reporterThreshold").fill("10000");
  await el("#analysisDetect").click();
  await page.waitForFunction(()=>document.querySelector("#analysisEpisode").options.length>0||document.querySelector("#feedback.error"));await settled();
  assert.equal(await el("#analysisEpisode option").count(),1);
  assert.equal(await el("#contactOutcome").inputValue(),"unreviewed");
  assert.equal(await el("#reporterTrace canvas").count(),1);
  const proposal=await el("#deathProposal option").nth(1).getAttribute("value");await el("#deathProposal").selectOption(proposal);await el("#inspectDeathProposal").click();
  assert.equal(await el("#deathFrame").inputValue(),"5");assert.equal(await el("#deathDecision").inputValue(),"uncertain");
  await el("#deathDecision").selectOption("observed");await el("#deathConfidence").selectOption("moderate");
  await el("#contactDecision").selectOption("confirmed");await save("#contactSave");
  await el("#deathFrame").fill("5");await el("#deathEvidence").fill("Synthetic known-state example; no biological accuracy claim.");
  await save("#deathSave");
  await el("#contactOutcome").selectOption("lethal");
  const death=await el("#outcomeDeath option").nth(1).getAttribute("value");await el("#outcomeDeath").selectOption(death);
  await save("#outcomeSave");
  await el("#analysisCell").selectOption(cell);await save("#contactCellReviewed");
  await el("#analysisExport").click();await page.waitForFunction(()=>document.querySelector("#analysisExportPath").textContent||document.querySelector("#feedback.error"));await settled();
  await page.screenshot({path:path.join(artifacts,"analysis-interactions.png")});
  await page.setViewportSize({width:390,height:844});
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),"Mobile page must not overflow");
  await page.screenshot({path:path.join(artifacts,"analysis-mobile.png"),fullPage:true});
  await page.reload();await el("#catalog tbody tr").first().waitFor();await el('nav [data-stage="interactions"]').click();
  await el("#analysisEpisode option").waitFor({state:"attached"});
  assert.equal(await el("#contactOutcome").inputValue(),"lethal");
  assert.deepEqual(errors,[]);
 }catch(e){console.error("Browser errors",errors,"Message",await el("#message").textContent());throw e;}
 finally{await browser.close();}
})().catch(e=>{console.error(e);process.exit(1);});
