"use strict";
const assert=require("node:assert/strict"),path=require("node:path");
const {chromium}=require("playwright");
const [url,worker,artifacts]=process.argv.slice(2);
(async()=>{
 const browser=await chromium.launch({channel:process.env.CV_BROWSER_CHANNEL==="chromium"?undefined:"chrome",headless:true});
 const page=await browser.newPage({viewport:{width:1512,height:982}}),errors=[];page.on("pageerror",e=>errors.push(e.message));
 const el=s=>page.locator(s);
 async function changed(selector){const prior=await el("#analysisStatus").textContent();await el(selector).click();await page.waitForFunction(p=>document.querySelector("#analysisStatus").textContent!==p||document.querySelector("#feedback.error"),prior);await okay();}
 async function okay(){if(await el("#feedback.error").count())throw Error(await el("#message").textContent());}
 try{
  await page.goto(url);await el("#catalog tbody tr").first().waitFor();await el('nav [data-stage="tracking"]').click();
  await el("#analysisPopulations .population").first().waitFor();await el("#analysisReviewer").fill("Combined workflow reviewer");
  await el("#analysisRoute").selectOption("combine");
  for(const pop of await el("#analysisPopulations .population").all())for(const box of await pop.locator("[data-candidate]").all())await box.uncheck();
  const a=el('.population[data-population="A"]'),b=el('.population[data-population="B"]');
  await a.locator('[data-field="name"]').fill("Helpers");await b.locator('[data-field="name"]').fill("Responders");
  await a.locator('[data-candidate][value="0"]').check();await a.locator('[data-candidate][value="1"]').check();
  await b.locator('[data-field="mask_layer"]').selectOption("2");await b.locator('[data-candidate][value="2"]').check();await b.locator('[data-candidate][value="3"]').check();
  await changed("#analysisConfigure");await el("#executionPanel > summary").click();await el("#exec-python").fill(worker);
  await el("#executionContent").getByRole("button",{name:"Preview stage",exact:true}).click();
  await page.waitForFunction(()=>document.querySelector("#exec-jobs").options.length>0||document.querySelector("#feedback.error"));await okay();
  assert.match(await el("#exec-report").textContent(),/"task_count": 2/);
  await el("#executionContent").getByRole("button",{name:"Start analysis",exact:true}).click();
  await page.waitForFunction(()=>document.querySelector("#exec-report").dataset.state==="completed"||document.querySelector("#feedback.error"),null,{timeout:120000});await okay();
  await el("#executionContent").getByRole("button",{name:"Collect and compare",exact:true}).click();
  await page.waitForFunction(()=>document.querySelector("#exec-report").dataset.state==="ready_for_review"||document.querySelector("#feedback.error"));await okay();
  await el("#executionContent").getByRole("button",{name:"Adopt checked result",exact:true}).click();
  await page.waitForFunction(()=>document.querySelector("#analysisCell").options.length>1||document.querySelector("#feedback.error"));await okay();
  await el("#executionPanel > summary").click();await page.evaluate(()=>window.scrollTo(0,0));
  await page.screenshot({path:path.join(artifacts,"analysis-joint-ultrack.png")});
  await changed("#analysisApproveTracks");await el("#contactDistance").fill("5");await el("#analysisDetect").click();
  await page.waitForFunction(()=>document.querySelector("#analysisEpisode").options.length>0||document.querySelector("#feedback.error"));await okay();
  assert.deepEqual(errors,[]);
 }catch(e){console.error("Browser errors",errors,"Message",await el("#message").textContent(),"Job",await el("#exec-report").textContent());throw e;}
 finally{await browser.close();}
})().catch(e=>{console.error(e);process.exit(1);});
