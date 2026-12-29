/* Real application recording. Uses synthetic images and actual installed models. */
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {chromium}=require('playwright');
const [url,output,device='cpu']=process.argv.slice(2);
(async()=>{
 const browser=await chromium.launch({channel:process.env.CV_BROWSER_CHANNEL==='chromium'?undefined:'chrome',headless:true,slowMo:120});
 const context=await browser.newContext({viewport:{width:1512,height:982},recordVideo:{dir:output,size:{width:1512,height:982}}});
 const page=await context.newPage(),el=s=>page.locator(s),errors=[],captions=[],start=Date.now();
 page.on('pageerror',e=>errors.push(e.message));
 async function caption(text){
  captions.push({seconds:(Date.now()-start)/1000,text});
  await page.evaluate(text=>{
   let box=document.querySelector('#tutorial-caption');
   if(!box){box=document.createElement('div');box.id='tutorial-caption';box.style.cssText='position:fixed;bottom:12px;left:8%;width:84%;padding:13px 24px;background:rgba(8,22,36,.96);color:white;border-left:5px solid #70b7ef;border-radius:8px;z-index:10000;font:20px/1.4 system-ui;text-align:center;pointer-events:none;box-sizing:border-box';document.body.append(box);}
   box.textContent=text;
  },text);
  await page.waitForTimeout(Math.max(4500,Math.min(9000,text.split(/\s+/).length*220)));
 }
 async function okay(){await page.waitForFunction(()=>!document.querySelector('main')?.inert);if(await el('#feedback.error').count())throw Error(await el('#message').textContent());}
 async function saved(selector){const before=await el('#analysisStatus').textContent();await el(selector).click();await page.waitForFunction(v=>document.querySelector('#analysisStatus').textContent!==v||document.querySelector('#feedback.error'),before);await okay();}
 try{
  await page.goto(url);await el('#catalog tbody tr').waitFor();
  await caption('CytotoxicVision 3.0 · Review masks before tracking. These images are synthetic; this recording does not measure biological accuracy.');
  await el('#selectVisible').click();await el('#toProcess').click();
  await el('#name').fill('Population A');await el('#method').selectOption('cellpose');
  await el('#params [data-key="model"]').fill('cpsam');await el('#params [data-key="device"]').selectOption(device);
  await el('#addLayer').click();await el('#name').fill('Population B');await el('#channel').selectOption('1');await el('#method').selectOption('cellpose');
  await el('#params [data-key="model"]').fill('cpsam');await el('#params [data-key="device"]').selectOption(device);
  await caption('Two populations use separate Cellpose-SAM predictions. Model: cpsam. Device: '+device.toUpperCase()+'. The inference wait is shown in full.');
  const inference=Date.now();await el('#run').click();
  await page.waitForFunction(()=>document.querySelector('#runs tbody tr')||document.querySelector('#feedback.error'),null,{timeout:300000});await okay();
  captions.push({seconds:(Date.now()-start)/1000,inference_seconds:(Date.now()-inference)/1000});
  await el('#runs tbody tr').first().getByRole('button',{name:'Review masks',exact:true}).click();
  await page.waitForFunction(()=>document.querySelector('#message')?.textContent.startsWith('Ready.'));
  await caption('Inspect the predicted boundary against the original signal. A saved correction keeps the source prediction and its audit history.');
  await el('#reviewer').fill('Tutorial reviewer');
  const object=await page.evaluate(()=>{const e=channels[0].editor,first=e.data.find(v=>v>0),pixels=[];for(let i=0;i<e.data.length;i++)if(e.data[i]===first)pixels.push(i);return {width:canvas.width,height:canvas.height,area:pixels.length,point:{x:pixels[0]%canvas.width+.5,y:Math.floor(pixels[0]/canvas.width)+.5}};});
  assert(object.area>10,'Cellpose must produce an actual mask to correct');
  const box=await el('#canvas').boundingBox(),at=p=>({x:box.x+p.x*box.width/object.width,y:box.y+p.y*box.height/object.height});
  await el('[data-tool="select"]').click();const a=at(object.point);await page.mouse.click(a.x,a.y);
  await el('[data-tool="erase"]').click();await el('#brush').fill('2');
  await page.mouse.move(a.x,a.y);await page.mouse.down();await page.mouse.move(a.x+3,a.y+3,{steps:5});await page.mouse.up();
  await caption('This small erase is an editing example. Undo restores the exact previous mask; redo reapplies the correction.');
  await el('#undo').click();await page.waitForTimeout(700);await el('#redo').click();
  for(const c of [0,1]){await el('#channel'+c).click();await el('#status').selectOption(c===0?'corrected':'correct');await el('#notes').fill('Synthetic tutorial: inspected the full frame.');}
  await el('#save').click();await page.waitForFunction(()=>document.querySelector('#message').textContent.startsWith('Saved.')&&!document.querySelector('#save').disabled);
  await el('#next').click();await page.waitForFunction(()=>document.querySelector('#time-label').textContent.startsWith('Frame 1'));
  for(const c of [0,1]){await el('#channel'+c).click();await el('#status').selectOption('correct');}
  await el('#save').click();await page.waitForFunction(()=>document.querySelector('#message').textContent.startsWith('Saved.')&&!document.querySelector('#save').disabled);
  await caption('Both populations and both frames are reviewed. Tracking will use these approved pixels without changing their boundaries.');
  await el('#backStudio').click();await el('#runs tbody tr').waitFor();
  await el('#runs tbody tr').first().getByRole('button',{name:'Review tracks',exact:true}).click();
  await el('#analysisPopulations .population').first().waitFor();await el('#analysisReviewer').fill('Tutorial reviewer');await saved('#analysisConfigure');
  await el('#analysisTracker').selectOption('btrack');await el('#analysisTrack').click();
  await page.waitForFunction(()=>document.querySelector('#analysisCell').options.length>1||document.querySelector('#feedback.error'),null,{timeout:120000});await okay();
  const cell=await el('#analysisCell option').nth(1).getAttribute('value'),revision=await el('#analysisHistory').inputValue();
  await el('#analysisCell').selectOption(cell);
  await caption('Bayesian tracking assigns identities. Select a cell to inspect its trajectory and the intensity measured from the original pixels.');
  await el('#trackFrame').fill('1');await saved('#analysisEditTrack');
  await caption('A split changes the trajectory identity from the chosen frame. Every correction is saved as a new revision.');
  await page.getByText('Revision history',{exact:true}).click();await el('#analysisHistory').selectOption(revision);await saved('#analysisRestore');
  await caption('Restore the earlier trajectory as a new revision, then approve the checked tracks. Previous revisions remain available.');
  await saved('#analysisApproveTracks');await el('#contactDistance').fill('3');await el('#contactPersistence').fill('1');await el('#analysisDetect').click();
  await page.waitForFunction(()=>document.querySelector('#analysisEpisode').options.length>0||document.querySelector('#feedback.error'),null,{timeout:120000});await okay();
  assert(await el('#analysisEpisode option').count()>0,'Synthetic tutorial must contain a contact proposal');
  await caption('Contacts are pair-specific proposals. The 3 µm threshold is chosen for this synthetic example and needs assay-specific calibration.');
  await el('#contactDecision').selectOption('confirmed');await saved('#contactSave');await saved('#contactCellReviewed');
  await el('#analysisExportName').fill('tutorial-reviewed-results');await el('#analysisExport').click();
  await page.waitForFunction(()=>document.querySelector('#analysisExportPath').textContent||document.querySelector('#feedback.error'));await okay();
  await caption('Export retains approved masks, tracks, reviewed contacts, physical units and correction history. Contact alone does not establish a lethal interaction.');
  await page.waitForTimeout(2000);assert.deepEqual(errors,[]);
 }catch(e){
  console.error('Recording state',await page.evaluate(()=>({message:document.querySelector('#message')?.textContent,distance:document.querySelector('#analysisDistance')?.value,memory:document.querySelector('#analysisMemory')?.value})));throw e;
 }finally{
  fs.writeFileSync(path.join(output,'captions-and-timings.json'),JSON.stringify({captions,browser_errors:errors,waits_shortened:false},null,2)+'\n');
  await context.close();await browser.close();
 }
})().catch(e=>{console.error(e);process.exit(1);});
