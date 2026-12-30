"use strict";
const assert=require("node:assert/strict");
const path=require("node:path");
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||"playwright");
const [url,artifacts]=process.argv.slice(2);
(async()=>{
 const browser=await chromium.launch({channel:process.env.CV_BROWSER_CHANNEL==="chromium"?undefined:"chrome",headless:true,
   args:["--enable-unsafe-swiftshader"]});
 const context=await browser.newContext({viewport:{width:1440,height:960}}),errors=[],external=[];
 context.on("page",p=>p.on("pageerror",e=>errors.push(e.message)));
 await context.route("**/*",route=>{
  const value=new URL(route.request().url());
  if(value.origin===new URL(url).origin||["data:","blob:"].includes(value.protocol))return route.continue();
  external.push(value.href);return route.abort();
 });
 const page=await context.newPage();
 try{
  await page.goto(url);await page.locator("#catalog tbody tr").first().waitFor();
  await page.locator('nav [data-stage="tracking"]').click();
  await page.locator("#analysisPopulations input").first().waitFor();
  await page.getByText("PyVista image and interactive scene",{exact:true}).click();
  await page.locator("#analysisFrame").fill("2");
  let releaseFrame;
  const inFlight=new Promise(resolve=>releaseFrame=resolve);
  await page.route("**/analysis_frame",async route=>{
    const response=await route.fetch();releaseFrame();
    await new Promise(resolve=>setTimeout(resolve,700));
    await route.fulfill({response});
  },{times:1});
  await page.locator("#analysisPlay").click();
  await inFlight;
  assert.equal(await page.locator("#analysisFrame").inputValue(),"3");
  await page.locator("#sceneExport").click();
  await page.waitForFunction(()=>document.querySelector("#sceneExportPath").textContent||document.querySelector("#feedback.error"),null,{timeout:300000});
  assert.equal(await page.locator("#feedback.error").count(),0,await page.locator("#message").textContent());
  await page.waitForFunction(()=>document.querySelector("#sceneExportPreview").naturalWidth===1600);
  assert.equal(await page.locator("#analysisFrame").inputValue(),"3","Export must stop playback including a frame request in flight");
  assert.equal(await page.locator("#analysisPlay").textContent(),"Play");
  await page.screenshot({path:path.join(artifacts,"studio-scene-export.png"),fullPage:true});
  const popupPromise=context.waitForEvent("page");
  await page.getByRole("link",{name:"Open interactive scene",exact:true}).click();
  const scene=await popupPromise;
  await scene.waitForLoadState("domcontentloaded");
  await scene.waitForFunction(()=>[...document.querySelectorAll("canvas")].some(c=>c.width>100&&c.height>100),null,{timeout:60000});
  await scene.waitForTimeout(1500);
  await scene.locator("#cv-scene-caption").waitFor({state:"visible"});
  assert.match(await scene.locator("body").innerText(),/Cell depth is not measured/);
  const canvas=scene.locator("canvas").last(),bounds=await canvas.boundingBox();
  assert.ok(bounds&&bounds.width>100&&bounds.height>100);
  const before=await scene.screenshot({path:path.join(artifacts,"interactive-before.png")});
  await scene.mouse.move(bounds.x+bounds.width*.45,bounds.y+bounds.height*.45);
  await scene.mouse.down();
  await scene.mouse.move(bounds.x+bounds.width*.65,bounds.y+bounds.height*.6,{steps:15});
  await scene.mouse.up();await scene.waitForTimeout(500);
  const after=await scene.screenshot({path:path.join(artifacts,"interactive-rotated.png")});
  assert.notDeepEqual(before,after,"Dragging must change the rendered camera view");
  assert.equal(await scene.evaluate(()=>window.opener),null);
  await page.setViewportSize({width:390,height:844});
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),"Scene controls must fit mobile width");
  assert.deepEqual(external,[],"The exported scene must not load external resources");
  assert.deepEqual(errors,[]);
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exit(1);});
