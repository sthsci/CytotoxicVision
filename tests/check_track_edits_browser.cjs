"use strict";
const assert=require("node:assert/strict"),fs=require("node:fs"),path=require("node:path");
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||"playwright");
const [url,artifacts]=process.argv.slice(2);
(async()=>{
 const browser=await chromium.launch({channel:process.env.CV_BROWSER_CHANNEL==="chromium"?undefined:"chrome",headless:true});
 const page=await browser.newPage({viewport:{width:1512,height:982}}),errors=[];
 page.on("pageerror",error=>errors.push(error.message));
 const el=s=>page.locator(s),report={operations:[],revisions:[],final_nodes:{},fixture_backend:"nearest-distance baseline",browser:await browser.version()};
 let project="trajectory-edits";
 const read=()=>page.evaluate(name=>post("analysis_state",{name,folder:"projects"}),project);
 const identity=n=>[n.frame,n.label,n.track,n.parent];
 const nodeAt=(state,frame,label)=>state.tracks.A.nodes.find(n=>n.frame===frame&&n.label===label);
 async function okay(){if(await el("#feedback.error").count())throw Error(await el("#message").textContent());}
 async function open(name){
  project=name;await el("#catalog tbody tr").first().waitFor({state:"attached"});await el('nav [data-stage="tracking"]').click();
  await el("#analysisProject").selectOption("projects/"+name);
  await page.waitForFunction(name=>document.querySelector("#analysisStatus").textContent.startsWith(name+" ·"),name);
  await el("#analysisReviewer").fill("Trajectory controls reviewer");await okay();
 }
 async function save(selector){
  const before=(await read()).revision;await el(selector).click();
  await page.waitForFunction(revision=>document.querySelector("#analysisHistory").value!==String(revision)||document.querySelector("#feedback.error"),before);
  await okay();return read();
 }
 async function reopen(operation,saved){
  assert.equal(saved.history[0].operation,"track:"+(operation==="reject_bayesian"?"reject":operation));
  await page.reload();await open(project);const reopened=await read();
  assert.equal(reopened.revision,saved.revision);assert.deepEqual(reopened.tracks.A.nodes,saved.tracks.A.nodes);
  report.operations.push(operation);report.revisions.push({project,operation,revision:saved.revision});return reopened;
 }
 async function edit(action,track,frame,other=""){
  await el("#analysisCell").selectOption("A:"+track);await el("#trackAction").selectOption(action);
  await el("#trackFrame").fill(String(frame));await el("#trackOther").fill(String(other));
  await el("#analysisNotes").fill("Browser save/reopen check: "+action);
  return reopen(action,await save("#analysisEditTrack"));
 }
 async function findJoins(){
  const details=el("#findJoins").locator("..");if(await details.getAttribute("open")===null)await details.locator("summary").click();
  const response=page.waitForResponse(r=>r.url().endsWith("/analysis_suggestions")&&r.request().method()==="POST");
  await el("#findJoins").click();const data=await (await response).json();await okay();return data;
 }
 try{
  await page.goto(url);await open(project);let state=await read();
  const initial=state.tracks.A.nodes.map(identity),first=nodeAt(state,0,1).track,second=nodeAt(state,0,2).track;
  state=await edit("split",first,3);let fragment=nodeAt(state,3,1).track;
  assert.notEqual(fragment,first);assert.equal(nodeAt(state,2,1).track,first);assert.equal(nodeAt(state,7,1).track,fragment);
  await el("#analysisCell").selectOption("A:"+first);const proposals=await findJoins();
  const choice=proposals.findIndex(p=>p.track===first&&p.other===fragment);assert.ok(choice>=0,"Actual btrack must propose the deliberately split trajectory");
  await page.waitForFunction(n=>document.querySelector("#joinSuggestions").options.length===n,proposals.length);
  await el("#joinSuggestions").selectOption(String(choice));await el("#joinPreview canvas").first().waitFor();
  state=await reopen("reject_bayesian",await save("#rejectJoin"));
  assert.equal(nodeAt(state,3,1).suggestion_status,"rejected");
  await el("#analysisCell").selectOption("A:"+first);
  assert.ok(!(await findJoins()).some(p=>p.track===first&&p.other===fragment));
  state=await edit("join",first,3,fragment);assert.deepEqual(state.tracks.A.nodes.map(identity),initial);
  state=await edit("break",first,4);fragment=nodeAt(state,4,1).track;
  assert.notEqual(fragment,first);assert.equal(nodeAt(state,3,1).track,first);
  state=await edit("reject",fragment,4);assert.equal(nodeAt(state,4,1).suggestion_status,"rejected");
  state=await edit("link",first,4,fragment);assert.deepEqual(state.tracks.A.nodes.map(identity),initial);
  state=await edit("swap",first,4,second);
  for(const node of state.tracks.A.nodes){
   const original=initial.find(n=>n[0]===node.frame&&n[1]===node.label)[2];
   assert.equal(node.track,node.frame<4?original:original===first?second:first);
  }
  report.final_nodes[project]=state.tracks.A.nodes;
  await page.screenshot({path:path.join(artifacts,"track-swap-reopened.png")});
  await open("division-edits");state=await read();
  const parent=nodeAt(state,0,1).track,starts=new Map();
  for(const n of state.tracks.A.nodes)starts.set(n.track,Math.min(starts.get(n.track)??Infinity,n.frame));
  const daughters=[...starts].filter(([,frame])=>frame===3).map(([track])=>track);assert.equal(daughters.length,2);
  assert.ok(state.tracks.A.nodes.every(n=>n.parent===null));
  state=await edit("division",parent,3,daughters.join(", "));
  assert.ok(state.tracks.A.nodes.filter(n=>daughters.includes(n.track)).every(n=>n.parent===parent));
  assert.equal(Math.max(...state.tracks.A.nodes.filter(n=>n.track===parent).map(n=>n.frame)),2);
  report.final_nodes[project]=state.tracks.A.nodes;
  await page.screenshot({path:path.join(artifacts,"track-division-reopened.png")});
  assert.deepEqual(errors,[]);report.passed=true;report.browser_errors=errors;
  fs.writeFileSync(path.join(artifacts,"track-edits-browser.json"),JSON.stringify(report,null,2)+"\n");
  console.log(JSON.stringify({passed:true,operations:report.operations,browser_errors:errors}));
 }catch(error){console.error("Browser errors",errors,"Message",await el("#message").textContent());await page.screenshot({path:path.join(artifacts,"track-edits-failure.png"),fullPage:true});throw error;}
 finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
