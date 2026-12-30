const assert=require('node:assert/strict'),path=require('node:path');
const {chromium}=require('playwright');
const [url,artifacts]=process.argv.slice(2);
(async()=>{
 const browser=await chromium.launch({channel:process.env.CV_BROWSER_CHANNEL==='chromium'?undefined:'chrome',headless:true});
 const page=await browser.newPage({viewport:{width:1512,height:982}}),el=s=>page.locator(s),errors=[];page.on('pageerror',e=>errors.push(e.message));
 async function okay(){await page.waitForFunction(()=>!document.querySelector('main')?.inert);if(await el('#feedback.error').count())throw Error(await el('#message').textContent());}
 async function ready(stage){
  await page.waitForFunction(stage=>{
   const text=document.querySelector('#workflowContent > details pre')?.textContent;
   if(document.querySelector('#feedback.error'))return true;
   if(!text)return false;const run=JSON.parse(text);return run.fields[0].review_pending===stage;
  },stage,{timeout:120000});await okay();
 }
 function rows(){return el('#workflowContent > div table tbody tr');}
 try{
  await page.goto(url);await el('#catalog tbody tr').first().waitFor();await el('#selectVisible').click();await el('#toProcess').click();
  await el('#name').fill('Population A');await el('#method').selectOption('threshold');await el('#params [data-key="min_size"]').fill('2');
  await el('#addLayer').click();await el('#name').fill('Population B');await el('#channel').selectOption('1');await el('#method').selectOption('threshold');await el('#params [data-key="min_size"]').fill('2');
  await el('#workflowPanel > summary').click();await el('#workflow-reviewer').fill('Workflow browser reviewer');
  await el('#workflowContent').getByRole('button',{name:'Preview complete workflow',exact:true}).click();
  await page.waitForFunction(()=>document.querySelector('#workflow-status').dataset.state==='prepared'||document.querySelector('#feedback.error'));await okay();
  assert.match(await el('#workflow-status').textContent(),/2 movies · 4 segmentation, 4 tracking and 2 interaction tasks/);
  await el('#workflowContent').getByRole('button',{name:'Start complete analysis',exact:true}).click();await ready('masks');
  await rows().first().getByRole('button',{name:'Review masks',exact:true}).click();await page.waitForFunction(()=>document.querySelector('#message')?.textContent.startsWith('Ready.'));
  await el('#reviewer').fill('Workflow browser reviewer');
  for(let frame=0;frame<2;frame++){
   if(frame){await el('#next').click();await page.waitForFunction(()=>document.querySelector('#time-label').textContent.startsWith('Frame 1'));}
   for(const c of [0,1]){await el('#channel'+c).click();await el('#status').selectOption('correct');}
   await el('#save').click();await page.waitForFunction(()=>document.querySelector('#message').textContent.startsWith('Saved.')&&!document.querySelector('#save').disabled);
  }
  await el('#backStudio').click();await el('#workflowPanel[open]').waitFor();await ready('masks');
  await rows().first().getByRole('button',{name:'Approve masks and continue',exact:true}).click();await ready('tracks');
  await rows().first().getByRole('button',{name:'Review tracks',exact:true}).click();await el('#analysisCell option').nth(1).waitFor({state:'attached'});
  assert.equal(await el('#analysisDistance').inputValue(),'30','Returning from the editor must preserve tracking defaults');
  await el('nav [data-page="process"]').click();await rows().first().getByRole('button',{name:'Approve tracks and continue',exact:true}).click();await ready('interactions');
  assert.match(await rows().nth(1).textContent(),/Awaiting review/);
  await page.screenshot({path:path.join(artifacts,'workflow-independent-movies.png')});assert.deepEqual(errors,[]);
 }catch(e){console.error('Message',await el('#message').textContent(),'Workflow',await el('#workflow-status').textContent(),'Errors',errors);throw e;}
 finally{await browser.close();}
})().catch(e=>{console.error(e);process.exit(1);});
