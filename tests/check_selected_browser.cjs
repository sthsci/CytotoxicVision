"use strict";
const assert = require("node:assert/strict"), fs = require("node:fs"), path = require("node:path");
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || "playwright");
const [url, artifacts] = process.argv.slice(2);

(async () => {
  const browser = await chromium.launch({channel:process.env.CV_BROWSER_CHANNEL === "chromium" ? undefined : "chrome", headless:true});
  const page = await browser.newPage({viewport:{width:1512,height:982}}), errors = [];
  page.on("pageerror", error => errors.push(error.message));
  const el = selector => page.locator(selector), report = {checks:[]};
  const address = {name:"joint-field",folder:"projects"};
  const read = (action, extra={}) => page.evaluate(({action,data}) => post(action,data), {action,data:{...address,...extra}});
  const u32 = encoded => {const b=Buffer.from(encoded,"base64");return Array.from({length:b.length/4},(_,i)=>b.readUInt32LE(i*4));};
  const f64 = encoded => {const b=Buffer.from(encoded,"base64");return Array.from({length:b.length/8},(_,i)=>b.readDoubleLE(i*8));};
  async function okay() {
    await page.waitForFunction(() => !document.querySelector("main").inert);
    if (await el("#feedback.error").count()) throw Error(await el("#message").textContent());
  }
  async function save(selector) {
    const before = await el("#analysisStatus").textContent();
    await el(selector).click();
    await page.waitForFunction(old => document.querySelector("#analysisStatus").textContent !== old || document.querySelector("#feedback.error"),before);
    await okay();
  }
  async function editorReady() {
    await page.waitForFunction(() => document.querySelector("#message").textContent.startsWith("Ready."));
  }
  const plane = () => page.evaluate(() => ({frame:frameData.frame,width:canvas.width,height:canvas.height,labels:Array.from(channels[0].editor.data)}));
  async function clickImage(x,y,width,height) {
    const box=await el("#canvas").boundingBox();
    await page.mouse.click(box.x+x*box.width/width,box.y+y*box.height/height);
  }
  async function editorSave() {
    await el("#channel0").click();
    await el("#status").selectOption("corrected");
    await el("#notes").fill("Synthetic selected-boundary browser validation");
    await el("#save").click();
    await page.waitForFunction(() => document.querySelector("#message").textContent.startsWith("Saved."));
    await el("#channel0").click();
  }
  try {
    await page.goto(url);await el("#catalog tbody tr").first().waitFor();
    await el('nav [data-stage="tracking"]').click();await el("#analysisCell option").nth(1).waitFor({state:"attached"});
    await el("#analysisReviewer").fill("Selected-boundary reviewer");
    const initial=await read("analysis_state");
    assert.equal(initial.route,"combine");assert.equal(initial.tracks.A.method,"ultrack");
    const first=initial.tracks.A.nodes.find(n=>n.frame===0).track;
    await el("#analysisCell").selectOption("A:"+first);await el("#trackAction").selectOption("split");
    await el("#trackFrame").fill("2");await save("#analysisEditTrack");
    await save("#analysisApproveTracks");await el("#contactDistance").fill("5");
    await el("#analysisDetect").click();
    await page.waitForFunction(()=>!document.querySelector("main").inert && document.querySelector("#analysisEpisode").options.length>0);
    await okay();
    const accepted=await read("analysis_state");assert.equal(accepted.contacts.stale,false);
    assert.equal(new Set(accepted.tracks.A.nodes.map(n=>n.track)).size,2);
    report.accepted_nodes={A:accepted.tracks.A.nodes,B:accepted.tracks.B.nodes};
    report.checks.push("Accepted manual trajectory split before boundary correction");

    await el('nav [data-stage="tracking"]').click();
    await page.getByText("Selected boundaries and rerun comparison",{exact:true}).click();
    await el("#selectedMaskEditor").click();await editorReady();
    await el("#reviewer").fill("Selected-boundary reviewer");
    await el("#channel0").click();await el("#next").click();
    await page.waitForFunction(()=>frameData.frame===1);
    const original=await plane(), indices=original.labels.map((v,i)=>v?i:-1).filter(i=>i>=0);
    const xs=indices.map(i=>i%original.width),ys=indices.map(i=>Math.floor(i/original.width));
    const cx=xs.reduce((a,b)=>a+b)/xs.length,cy=ys.reduce((a,b)=>a+b)/ys.length;
    await el('[data-tool="select"]').click();await clickImage(cx+.5,cy+.5,original.width,original.height);
    await el('[data-tool="redraw"]').click();
    const left=Math.min(...xs)+3,right=Math.max(...xs)+3,top=Math.round(cy)-3,bottom=Math.round(cy)+3;
    for(const [x,y] of [[left,top],[right,top],[right,bottom],[left,bottom]]) await clickImage(x+.5,y+.5,original.width,original.height);
    await el("#finish").click();
    const corrected=(await plane()).labels;
    assert.ok(corrected.some((v,i)=>v && !original.labels[i]),"Redraw must add boundary pixels");
    assert.ok(corrected.some((v,i)=>!v && original.labels[i]),"Redraw must remove boundary pixels");
    report.corrected_frame_1=corrected;report.original_frame_1=original.labels;
    await editorSave();await page.screenshot({path:path.join(artifacts,"selected-redraw-saved.png")});
    await el("#next").click();await page.waitForFunction(()=>frameData.frame===2);
    const deleted=await plane(), index=deleted.labels.findIndex(v=>v>0);
    await el('[data-tool="select"]').click();await clickImage(index%deleted.width+.5,Math.floor(index/deleted.width)+.5,deleted.width,deleted.height);
    await el("#delete").click();assert.ok((await plane()).labels.every(v=>v===0));
    await editorSave();report.checks.push("Redrew and saved frame 1; deleted and saved frame 2 through the editor");
    await el("#backStudio").click();await el("#analysisStatus").waitFor();
    await page.waitForFunction(()=>document.querySelector("#analysisStatus").textContent.includes("Needs review"));
    const stale=await read("analysis_state");
    assert.equal(stale.tracks.A.stale,true);assert.equal(stale.tracks.B.stale,false);assert.equal(stale.contacts.stale,true);
    const displayed=await read("analysis_frame",{frame:1,channel:0});
    assert.deepEqual(u32(displayed.masks[0]),corrected);assert.equal(displayed.needs_review,true);assert.equal(displayed.mask_source,"selected_review");
    const raw=f64(displayed.raw), label=corrected.find(v=>v>0), selected=raw.filter((v,i)=>corrected[i]===label);
    const expectedMean=selected.reduce((a,b)=>a+b)/selected.length;
    const track=accepted.tracks.A.nodes.find(n=>n.frame===1).track;
    const trace=await read("analysis_trace",{population:"A",track,channel:0});
    assert.equal(trace.find(n=>n.frame===1).mean_intensity,expectedMean);
    const oldValues=raw.filter((v,i)=>original.labels[i]===label),oldMean=oldValues.reduce((a,b)=>a+b)/oldValues.length;
    assert.notEqual(expectedMean,oldMean);report.raw_means={before:oldMean,after:expectedMean,pixels:selected.length};
    await el("#analysisFrame").focus();await el("#analysisFrame").press("Home");await el("#analysisFrame").press("ArrowRight");
    await page.waitForFunction(()=>document.querySelector("#analysisFrameLabel").textContent.includes("index 1"));
    await el("#analysisCell").selectOption("A:"+track);await el("#analysisTrace canvas").waitFor();
    await page.screenshot({path:path.join(artifacts,"selected-needs-review.png")});
    report.checks.push("Studio displays saved geometry and measures raw intensity inside that geometry; contacts become stale");

    const details=el("#selectedMaskEditor").locator("..");
    if(await details.getAttribute("open")===null)await details.locator("summary").click();
    await el("#selectedTracker").selectOption("btrack");await el("#analysisMemory").fill("1");
    await el("#compareSelected").click();
    await page.waitForFunction(()=>!document.querySelector("#adoptSelected").disabled||document.querySelector("#feedback.error"),null,{timeout:120000});await okay();
    const comparison=await read("analysis_state");
    assert.deepEqual(comparison.tracks.A.masks,stale.tracks.A.masks,"Preview must leave active masks unchanged");
    const pending=comparison.selected_review.pending;
    assert.equal(pending.tracks.A.method,"btrack");assert.equal(pending.tracks.A.geometry_preserved,true);
    assert.equal(pending.comparison.A.new_detections,3);assert.equal(pending.comparison.A.removed_protected_detections,1);
    assert.ok(pending.comparison.A.changed_pixels>0);assert.ok(pending.comparison.A.overridden_links>0);
    assert.equal(pending.comparison.B.changed_pixels,0);report.comparison=pending.comparison;
    await page.screenshot({path:path.join(artifacts,"selected-btrack-comparison.png")});
    await save("#adoptSelected");
    const adopted=await read("analysis_state");assert.equal(adopted.selected_review.pending,null);assert.equal(adopted.contacts.stale,true);
    const key=n=>[n.frame,n.label,n.track,n.parent];
    assert.deepEqual(adopted.tracks.A.nodes.map(key),accepted.tracks.A.nodes.filter(n=>n.frame!==2).map(key));
    assert.deepEqual(adopted.tracks.B.nodes.map(key),accepted.tracks.B.nodes.map(key));
    await save("#analysisApproveTracks");
    report.checks.push("Compared real btrack before adoption; corrected pixels, deletion and accepted identities persisted");
    await page.reload();await el("#catalog tbody tr").first().waitFor();await el('nav [data-stage="tracking"]').click();
    await el("#analysisStatus").waitFor();const reopened=await read("analysis_state");
    assert.equal(reopened.tracks.A.status,"approved");assert.equal(reopened.tracks.A.stale,false);assert.equal(reopened.contacts.stale,true);
    const reopenedDetails=el("#selectedMaskEditor").locator("..");
    if(await reopenedDetails.getAttribute("open")===null)await reopenedDetails.locator("summary").click();
    await el("#selectedMaskEditor").click();await editorReady();await el("#next").click();await page.waitForFunction(()=>frameData.frame===1);
    assert.deepEqual((await plane()).labels,corrected);
    await el("#next").click();await page.waitForFunction(()=>frameData.frame===2);assert.ok((await plane()).labels.every(v=>v===0));
    report.checks.push("Reloaded adopted analysis and reopened saved boundary editor without losing corrections");
    assert.deepEqual(errors,[]);report.passed=true;report.browser_errors=errors;
    fs.writeFileSync(path.join(artifacts,"selected-browser.json"),JSON.stringify(report,null,2)+"\n");
    console.log(JSON.stringify({passed:true,checks:report.checks.length,browser_errors:errors}));
  } catch(error) {
    console.error("Browser errors",errors,"Message",await el("#message").textContent());
    await page.screenshot({path:path.join(artifacts,"selected-failure.png"),fullPage:true});throw error;
  } finally {await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
