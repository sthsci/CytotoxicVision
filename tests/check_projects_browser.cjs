/* Verify one/five-layer scratch projects, persistence and project isolation. */
const assert=require('node:assert/strict');
const fs=require('node:fs');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const [url,reportPath]=process.argv.slice(2);
(async()=>{
 const browser=await chromium.launch({channel:process.env.CV_BROWSER_CHANNEL==='chromium'?undefined:'chrome',headless:true});
 const checks=[],errors=[];
 try {
  const page=await browser.newPage({viewport:{width:1450,height:960}});
  page.on('pageerror',error=>errors.push(error.message));
  await page.goto(url);
  await page.waitForFunction(()=>document.querySelector('#message').textContent.startsWith('Ready.'));
  const runs=await page.evaluate(()=>Array.from(document.querySelector('#run').options).map(o=>({value:o.value,text:o.textContent})));
  for(const count of [1,5]) {
    const selected=runs.find(r=>r.text.includes('scratch-'+count));
    assert.ok(selected);
    await page.locator('#run').selectOption(selected.value);
    await page.waitForFunction(c=>channels.length===c && !busy && frameData, count);
    assert.equal(await page.locator('#channel-buttons button').count(),count);
    assert.equal(await page.locator('#layer-list button').count(),count);
    assert.equal(await page.locator('#time-label').textContent(),'Frame 0');
    await page.locator('#reviewer').fill('Synthetic scratch check');
    for(let c=0;c<count;c++) {
      await page.locator('#channel'+c).click();
      await page.locator('#new').click();
      const box=await page.locator('#canvas').boundingBox();
      await page.mouse.move(box.x+box.width*.4,box.y+box.height*.4);
      await page.mouse.down();
      await page.mouse.move(box.x+box.width*.5,box.y+box.height*.5,{steps:6});
      await page.mouse.up();
      assert.equal(await page.evaluate(()=>current().editor.objects().length),1);
    }
    await page.locator('#save').click();
    await page.waitForFunction(()=>!busy && !anyDirty());
    const saved=await page.evaluate(()=>channels.map(c=>Array.from(c.editor.data)));
    await page.reload();
    await page.waitForFunction(()=>document.querySelector('#message').textContent.startsWith('Ready.'));
    await page.locator('#run').selectOption(selected.value);
    await page.waitForFunction(c=>channels.length===c && !busy && frameData, count);
    assert.deepEqual(await page.evaluate(()=>channels.map(c=>Array.from(c.editor.data))),saved);
    assert.ok((await page.evaluate(()=>channels.map(c=>c.revision))).every(r=>r>0));
    await page.locator('#next').click();
    await page.waitForFunction(()=>frameData.frame===1 && !busy);
    assert.ok(await page.evaluate(()=>channels.every(c=>!c.editor.data.some(Boolean))));
    checks.push(`Created, saved and reopened all ${count} scratch layers without changing the next frame`);
  }
  assert.deepEqual(errors,[]);
  fs.writeFileSync(reportPath,JSON.stringify({passed:true,checks,browser_errors:errors},null,2)+'\n');
  console.log(JSON.stringify({passed:true,checks:checks.length,browser_errors:errors}));
 } finally {await browser.close();}
})().catch(error=>{console.error(error.stack);process.exitCode=1;});
