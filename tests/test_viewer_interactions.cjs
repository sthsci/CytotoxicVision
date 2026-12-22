/* Real UI handlers with synthetic masks, fake time, and no writable data store. */
const assert = require('node:assert/strict');
const {test} = require('node:test');
const {readFileSync} = require('node:fs');
const vm = require('node:vm');

function fixture({width=8,height=2,labels=[1,1,2,2,0,0,0,0,3,3,4,4,0,0,0,0]}={}) {
  const elements=new Map(), windowEvents={}, documentEvents={}, timers=new Map(), requests=[];
  let clock=0, timerId=0;
  function element(id) {
    if(!elements.has(id)) elements.set(id,{
      id,tagName:'DIV',value:'',checked:false,textContent:'',disabled:false,style:{},dataset:{},attributes:{},events:{},
      classList:{toggle(){},add(){},remove(){}},
      setAttribute(k,v){this.attributes[k]=v;},
      getAttribute(k){return this.attributes[k];},
      addEventListener(k,v){this.events[k]=v;},
      click(){this.onclick?.();},focus(){document.activeElement=this;},append(){},replaceChildren(){},
      querySelector(){return element('raw-option');},
      getBoundingClientRect(){return {left:0,top:0,width,height};},
      getContext(){return {};},pointers:new Set(),
      hasPointerCapture(id){return this.pointers.has(id);},
      setPointerCapture(id){this.pointers.add(id);},releasePointerCapture(id){this.pointers.delete(id);}
    });
    return elements.get(id);
  }
  const toolButtons=['select','pan','paint','erase','contour','redraw','split','merge'].map(name=>{
    const b=element('tool-'+name);b.dataset.tool=name;b.setAttribute('aria-pressed',String(name==='select'));return b;
  });
  const document={hidden:false,getElementById:element,
    querySelectorAll:selector=>selector==='[data-tool]'?toolButtons:[],
    querySelector:()=>toolButtons.find(b=>b.attributes['aria-pressed']==='true'),
    createElementNS:()=>element('svg'),createElement:()=>element('new-element'),
    addEventListener:(type,handler)=>documentEvents[type]=handler};
  const window={SegmentationEditor:require('../src/cytotoxicvision/viewer/editor.js'),ImagingDisplay:require('../src/cytotoxicvision/viewer/display.js'),
    ReviewCache:require('../src/cytotoxicvision/viewer/cache.js'),addEventListener:(type,handler)=>windowEvents[type]=handler};
  const context=vm.createContext({window,document,
    ResizeObserver:class {observe(){}},requestAnimationFrame:()=>0,
    performance:{now:()=>clock},setTimeout:(fn,delay=0)=>{const id=++timerId;timers.set(id,{fn,at:clock+delay});return id;},
    clearTimeout:id=>timers.delete(id),fetch:url=>{requests.push(url);return new Promise(()=>{});}});
  const run=code=>vm.runInContext(code,context);
  run(readFileSync(require.resolve('../src/cytotoxicvision/viewer/app.js'),'utf8'));
  element('tool').value='select';element('playback-speed').value='2';
  element('brush').value='5';element('brush').tagName='INPUT';
  run(`
    render=()=>{};syncDisplay=()=>{};fitImage=()=>{};applyCamera=()=>{};prefetch=()=>{};
    runId='isolated';videoId='test';position=0;
    catalog={channels:['A','B','C'],display_layers:[0,1,2].map(c=>({name:['A','B','C'][c],mask_channel:c,image_channel:c,color:['#2d69ff','#19ee53','#ff374c'][c]})),videos:[{id:'test',frames:[0,1,2,3],total_frames:4,elapsed_s:[0,1,2,3]}]};
    buildLayers();
    const testLabels=new Uint32Array(${JSON.stringify(Array.from(labels))});
    const testData=frame=>({width:${width},height:${height},frame,raw_available:true,
      channels:[0,1,2].map(()=>({labels:testLabels.slice(),original:testLabels.slice(),revision:5,
        original_hash:'test-original',review:{status:'corrected',objects:{'1':'correct'},notes:'Keep saved notes'}}))});
    fetchFrame=async(video,frame)=>testData(frame);
    showFrame(testData(0),'test',0,catalog.videos[0]);
  `);
  function key(key,extra={}) {
    const event={key,target:document.activeElement||element('canvas'),preventDefault(){this.prevented=true;},...extra};
    windowEvents.keydown(event);return event;
  }
  function pointer(type,x,y,extra={}) {element('canvas').events[type]({button:0,pointerId:1,clientX:x,clientY:y,...extra});}
  function click(x,y=.5,shiftKey=false) {pointer('pointerdown',x,y,{shiftKey});pointer('pointerup',x,y);}
  function drag(points) {
    pointer('pointerdown',...points[0]);
    points.slice(1).forEach(p=>pointer('pointermove',...p));
    pointer('pointerup',...points.at(-1));
  }
  function tool(name) {element('tool-'+name).click();}
  function tick() {
    const next=[...timers].sort((a,b)=>a[1].at-b[1].at)[0];
    if(!next) return Promise.resolve();
    timers.delete(next[0]);clock=next[1].at;return Promise.resolve(next[1].fn());
  }
  return {run,element,key,click,pointer,drag,tool,tick,timers,requests,windowEvents,documentEvents,document,
    pixels:()=>Array.from(run('current().editor.data')),state:()=>JSON.parse(run('JSON.stringify({position,playDirection,selected:current().editor.selected,ids:[...mergeIds],dirty:anyDirty(),notes:current().review.notes,actions:current().actions})'))};
}

test('Mac laptop delete uses Command+Backspace, is undoable, and ignores typing, repeats and plain Backspace',()=>{
  const f=fixture(),before=f.pixels();f.click(.5);
  for(const extra of [{},{metaKey:true,repeat:true},{ctrlKey:true},{metaKey:true,target:{tagName:'INPUT'}},{metaKey:true,target:{tagName:'DIV',isContentEditable:true}}]) {
    f.key('Backspace',extra);assert.deepEqual(f.pixels(),before);
  }
  assert.equal(f.key('Backspace',{metaKey:true}).prevented,true);
  assert.equal(f.pixels()[0],0);assert.equal(f.state().actions.at(-1).action,'delete_cell');
  f.key('z',{metaKey:true});assert.deepEqual(f.pixels(),before);
  f.key('Delete');assert.equal(f.pixels()[0],0);
  f.key('z',{metaKey:true});f.key('Delete',{metaKey:true});assert.equal(f.pixels()[0],0);
  assert.equal(f.state().notes,'Keep saved notes');assert.deepEqual(f.requests,['/api/runs']);
});

function drawingFixture() {
  const labels=new Uint32Array(20*16);
  for(let y=2;y<12;y++) for(let x=2;x<9;x++) labels[y*20+x]=7;
  for(let y=4;y<14;y++) for(let x=11;x<18;x++) labels[y*20+x]=80000;
  return fixture({width:20,height:16,labels});
}

test('Enter commits brush size, moves focus to the canvas, and restores numeric tool shortcuts',()=>{
  const f=fixture();f.tool('paint');const brush=f.element('brush');brush.value='2';brush.focus();
  assert.equal(f.key('1').prevented,undefined);assert.equal(f.element('tool').value,'paint');
  assert.equal(f.key('Enter').prevented,true);assert.equal(f.document.activeElement,f.element('canvas'));
  f.key('1');assert.equal(f.element('tool').value,'select');assert.equal(brush.value,'2');
  assert.equal(f.state().dirty,false);
  f.tool('paint');
  for(const invalid of ['0','81','','2.5','abc']) {
    brush.value=invalid;brush.focus();f.key('Enter');
    assert.equal(f.document.activeElement,brush);assert.match(f.element('message').textContent,/whole number/);
  }
});

test('brush size stays editable in every tool and after loading or saving',()=>{
  const f=fixture(),brush=f.element('brush');
  for(const tool of ['select','pan','paint','erase','contour','redraw','split','merge']) {
    f.tool(tool);assert.equal(brush.disabled,false,tool);
    brush.value='2';brush.focus();f.key('Enter');assert.equal(brush.value,'2');
    f.run('setBusy(true)');assert.equal(brush.disabled,true);
    f.run('setBusy(false)');assert.equal(brush.disabled,false,tool+' after loading');
  }
  assert.equal(f.state().dirty,false);assert.deepEqual(f.requests,['/api/runs']);
});

test('wheel adjusts brush size in single-pixel steps, clamps the range and restores shortcuts without editing masks',()=>{
  const f=fixture(),brush=f.element('brush'),before=f.pixels();
  function wheel(deltaY,extra={}) {
    const event={deltaY,deltaMode:0,preventDefault(){this.prevented=true;},...extra};
    brush.events.wheel(event);return event;
  }
  brush.value='2';brush.focus();assert.equal(wheel(-120).prevented,true);
  assert.equal(brush.value,'3');assert.equal(f.document.activeElement,f.element('canvas'));
  f.key('3');assert.equal(f.element('tool').value,'paint');assert.equal(brush.value,'3');
  wheel(120);assert.equal(brush.value,'2');wheel(120);wheel(120);assert.equal(brush.value,'1');
  brush.value='80';wheel(-120);assert.equal(brush.value,'80');
  assert.deepEqual(f.pixels(),before);assert.equal(f.state().dirty,false);assert.equal(f.run('camera.scale'),1);
  for(const extra of [{ctrlKey:true},{metaKey:true},{altKey:true},{shiftKey:true}]) {
    assert.equal(wheel(120,extra).prevented,undefined);assert.equal(brush.value,'80');
  }
  for(const state of ['busy=true','drawing=true','$("brush").disabled=true']) {
    f.run(state);wheel(120);assert.equal(brush.value,'80');
    f.run('busy=false;drawing=false;$("brush").disabled=false');
  }
});

test('small trackpad deltas accumulate; reversing or pausing starts a fresh gesture',()=>{
  const f=fixture(),brush=f.element('brush');brush.value='5';
  const wheel=(deltaY,deltaMode=0)=>brush.events.wheel({deltaY,deltaMode,preventDefault(){}});
  for(let i=0;i<7;i++)wheel(-5);assert.equal(brush.value,'5');
  wheel(-5);assert.equal(brush.value,'6');
  wheel(-30);wheel(20);assert.equal(brush.value,'6');wheel(20);assert.equal(brush.value,'5');
  wheel(-30);f.run('performance.now=()=>1000');wheel(-10);assert.equal(brush.value,'5');
  wheel(-30);assert.equal(brush.value,'6');
  wheel(1,1);assert.equal(brush.value,'5');wheel(-1,2);assert.equal(brush.value,'6');
  wheel(0);assert.equal(brush.value,'6');
});

test('contour clicks tolerate pointer jitter and still finish with Enter',()=>{
  const f=drawingFixture(),before=f.pixels();f.tool('contour');
  f.pointer('pointerdown',0,0);f.pointer('pointermove',.2,.2);f.pointer('pointerup',.2,.2);
  assert.equal(f.run('polygon.length'),1);assert.equal(f.state().dirty,false);
  f.click(10,0);f.click(10,10);f.click(0,10);f.key('Enter');
  assert.equal(f.pixels()[21],80001);assert.equal(f.pixels()[3*20+3],7);
  assert.equal(f.run('polygon.length'),0);assert.equal(f.run('drawing'),false);
  f.key('z',{metaKey:true});assert.deepEqual(f.pixels(),before);
});

test('freehand contours consume coalesced samples, close on release, preserve neighbours and undo exactly',()=>{
  const f=drawingFixture(),before=f.pixels();f.tool('contour');
  f.pointer('pointerdown',0,0);
  f.pointer('pointermove',10,0,{getCoalescedEvents:()=>[{clientX:0,clientY:10},{clientX:10,clientY:10}]});
  assert.deepEqual(f.pixels(),before,'tracing is a preview until release');
  f.pointer('pointerup',0,0);
  const after=f.pixels();assert.equal(after[21],80001);assert.equal(after[3*20+3],7);
  assert.equal(after[7*20+13],80000);assert.equal(f.state().actions.at(-1).action,'draw_contour');
  assert.deepEqual(f.state().actions.at(-1).details.points_xy,[[0,0],[0,10],[10,10],[10,0],[0,0]]);
  assert.equal(f.run('polygon.length'),0);assert.equal(f.element('canvas').pointers.size,0);
  f.key('z',{metaKey:true});assert.deepEqual(f.pixels(),before);
  f.key('z',{metaKey:true,shiftKey:true});assert.deepEqual(f.pixels(),after);
});

test('freehand replacement retains the cell ID, removes old tails and leaves neighbouring masks untouched',()=>{
  const f=drawingFixture(),before=f.pixels();f.click(3,3);f.tool('redraw');
  f.drag([[6,6],[14,6],[14,10],[6,10],[6,6]]);
  assert.equal(f.pixels()[3*20+3],0);assert.equal(f.pixels()[7*20+7],7);
  assert.equal(f.pixels()[7*20+13],80000);assert.equal(f.state().selected,7);
  assert.equal(f.state().actions.at(-1).action,'replace_contour');
  f.key('z',{metaKey:true});assert.deepEqual(f.pixels(),before);
});

test('pencil split previews a thin path, ignores brush size, includes the release endpoint and can be undone',()=>{
  const f=drawingFixture(),before=f.pixels();f.click(3,3);f.tool('split');
  f.element('brush').value='80';assert.equal(f.element('brush').disabled,false);
  f.pointer('pointerdown',1,7);f.pointer('pointermove',5,7);assert.deepEqual(f.pixels(),before);
  f.pointer('pointerup',10,7);
  assert.notEqual(f.pixels()[4*20+4],f.pixels()[9*20+4]);
  assert.equal(f.pixels().filter(Boolean).length,before.filter(Boolean).length-7);
  assert.equal(f.pixels()[7*20+13],80000);assert.equal(f.state().actions.at(-1).details.cut_width_px,1);
  assert.equal(f.run('polygon.length'),0);assert.equal(f.run('drawing'),false);
  f.key('z',{metaKey:true});assert.deepEqual(f.pixels(),before);
});

test('incomplete split and degenerate replacement preserve the saved mask and allow recovery',()=>{
  const f=drawingFixture(),before=f.pixels();f.click(3,3);f.tool('split');f.drag([[3,7],[5,7]]);
  assert.match(f.element('message').textContent,/all the way/);assert.deepEqual(f.pixels(),before);
  assert.equal(f.state().dirty,false);assert.equal(f.run('polygon.length'),0);
  f.tool('redraw');f.drag([[3,3],[9,3],[3,3]]);assert.deepEqual(f.pixels(),before);
  assert.equal(f.state().dirty,false);assert.equal(f.run('drawing'),false);
  f.key('Escape');f.tool('select');assert.equal(f.element('tool').value,'select');
});

test('cancelled or interrupted drags release capture, leave no transaction and preserve all masks',()=>{
  for(const tool of ['paint','contour','redraw','split']) for(const cancel of ['Escape','pointercancel','lostpointercapture','blur','hidden']) {
    const f=drawingFixture(),before=f.pixels();f.click(3,3);f.tool(tool);
    f.pointer('pointerdown',1,7);f.pointer('pointermove',5,7);
    f.pointer('pointerup',10,7,{pointerId:2});assert.equal(f.run('drawing'),true,'another pointer cannot finish a stroke');
    if(cancel==='Escape') f.key('Escape');
    else if(cancel==='blur') f.windowEvents.blur();
    else if(cancel==='hidden') {f.document.hidden=true;f.documentEvents.visibilitychange();}
    else f.pointer(cancel,5,7);
    assert.deepEqual(f.pixels(),before,`${tool}: ${cancel}`);
    assert.equal(f.state().dirty,false);assert.equal(f.run('drawing'),false);
    assert.equal(f.run('polygon.length'),0);assert.equal(f.run('current().editor.active'),null);
    assert.equal(f.element('canvas').pointers.size,0);
    f.pointer('pointerup',10,7);assert.deepEqual(f.pixels(),before,'late release must not commit');
  }
});

test('Merge stays active across pairs, background clears the merged selection, and undo is exact',()=>{
  const f=fixture(),before=f.pixels();f.tool('merge');f.click(.5);f.click(2.5);f.key('Enter');
  assert.deepEqual(f.pixels().slice(0,4),[1,1,1,1]);assert.deepEqual(f.state().ids,[]);
  f.click(7.5);assert.equal(f.state().selected,0);assert.equal(f.element('tool').value,'merge');
  f.click(.5,1.5);f.click(2.5,1.5);f.key('Enter');
  assert.deepEqual(f.pixels().slice(8,12),[3,3,3,3]);
  f.key('z',{metaKey:true});f.key('z',{metaKey:true});assert.deepEqual(f.pixels(),before);
  f.key('z',{metaKey:true,shiftKey:true});assert.deepEqual(f.pixels().slice(0,4),[1,1,1,1]);
});

test('Shift selection merges on the Merge button and toggles primary selection without ghost highlights',()=>{
  const f=fixture(),before=f.pixels();f.click(.5);f.click(2.5,.5,true);
  assert.deepEqual(f.state().ids,[1,2]);assert.match(f.element('selected').textContent,/2 cells selected/);
  f.key('Backspace',{metaKey:true});assert.deepEqual(f.pixels(),before);assert.match(f.element('message').textContent,/Select one cell/);
  f.click(.5,.5,true);assert.deepEqual(f.state().ids,[2]);assert.equal(f.state().selected,2);
  f.click(.5,.5,true);f.tool('merge');
  assert.deepEqual(f.pixels().slice(0,4),[2,2,2,2]);assert.deepEqual(f.state().ids,[]);
  f.key('Escape');assert.equal(f.state().selected,0);assert.equal(f.element('tool').value,'merge');
});

test('selection does not trap tool switching, save/navigation guards, or window closing',async()=>{
  const f=fixture();f.tool('merge');f.click(.5);f.click(2.5);f.tool('select');
  assert.equal(f.element('tool').value,'select');assert.deepEqual(f.state().ids,[1,2]);
  const unload={preventDefault(){this.prevented=true;}};f.windowEvents.beforeunload(unload);assert.equal(unload.prevented,undefined);
  await f.run('loadFrame(videoId,1)');assert.equal(f.state().position,1);assert.deepEqual(f.state().ids,[]);
  f.tool('contour');f.click(5.5);f.tool('select');assert.equal(f.element('tool').value,'contour');
  f.key('l');assert.equal(f.state().playDirection,0);assert.match(f.element('message').textContent,/finish or cancel/);
  f.key('Escape');f.tool('select');assert.equal(f.element('tool').value,'select');
});

test('forward and backward playback show every frame at the selected interval and stop at boundaries',async()=>{
  const f=fixture();f.key('l');const seen=[];
  for(let i=0;i<3;i++){await f.tick();seen.push(f.state().position);}
  assert.deepEqual(seen,[1,2,3]);assert.equal(f.state().playDirection,0);assert.equal(f.timers.size,0);
  f.element('playback-speed').value='10';f.key('j');const reverse=[];
  for(let i=0;i<3;i++){await f.tick();reverse.push(f.state().position);}
  assert.deepEqual(reverse,[2,1,0]);assert.equal(f.state().playDirection,0);
  assert.equal(f.state().dirty,false);assert.equal(f.state().notes,'Keep saved notes');
  assert.deepEqual(f.requests,['/api/runs']);
});

test('pause during a slow load suppresses late frames; changing direction does not create a second loop',async()=>{
  const f=fixture();f.run('let releaseFrame;fetchFrame=(video,frame)=>new Promise(resolve=>releaseFrame=()=>resolve(testData(frame)));');
  f.key('l');const loading=f.tick();assert.equal(f.run('busy'),true);
  f.key('k');f.run('releaseFrame()');await loading;
  assert.equal(f.state().position,0);assert.equal(f.state().playDirection,0);assert.equal(f.timers.size,0);
  assert.match(f.element('message').textContent,/Playback paused at frame 0/);
  f.run('fetchFrame=async(video,frame)=>testData(frame)');f.key('l');await f.tick();assert.equal(f.state().position,1);
  f.key('j');assert.equal(f.timers.size,1);await f.tick();assert.equal(f.state().position,0);assert.equal(f.timers.size,0);
});

test('speed changes take effect; manual navigation cancels an in-flight playback frame',async()=>{
  const f=fixture();f.key('l');await f.tick();assert.equal([...f.timers.values()][0].at,500);
  f.element('playback-speed').value='10';f.element('playback-speed').onchange();await f.tick();
  assert.equal([...f.timers.values()][0].at,100);
  f.key('k');await f.run('loadFrame(videoId,0)');
  f.run('let releaseFrame;fetchFrame=(video,frame)=>frame===1?new Promise(resolve=>releaseFrame=()=>resolve(testData(frame))):Promise.resolve(testData(frame));');
  f.key('l');const loading=f.tick();const manual=f.run('loadFrame(videoId,3)');f.run('releaseFrame()');
  await Promise.all([loading,manual]);assert.equal(f.state().position,3);assert.equal(f.state().playDirection,0);
});

test('playback blocks dirty edits and pending saves, pauses for editing or leaving, and ignores typing',async()=>{
  const f=fixture();
  for(const state of ['current().dirty=true','current().pending={}','polygon=[{x:1,y:1}]','drawing=true']) {
    f.run(state);f.key('l');assert.equal(f.state().playDirection,0);
    f.run('current().dirty=false;current().pending=null;polygon=[];drawing=false;');
  }
  f.key('l',{target:{tagName:'TEXTAREA'}});assert.equal(f.state().playDirection,0);
  f.key('l');f.click(.5);assert.equal(f.state().playDirection,0);
  f.key('l');f.tool('merge');assert.equal(f.state().playDirection,0);
  f.key('l');f.windowEvents.blur();assert.equal(f.state().playDirection,0);
  f.key('l');f.document.hidden=true;f.documentEvents.visibilitychange();assert.equal(f.state().playDirection,0);
  assert.equal(f.timers.size,0);assert.equal(f.state().dirty,false);
});

test('a frame-load error pauses playback and preserves the current frame and notes',async()=>{
  const f=fixture();f.run('fetchFrame=async()=>{throw Error("test frame unavailable")}');
  f.key('l');await f.tick();assert.equal(f.state().position,0);assert.equal(f.state().playDirection,0);
  assert.match(f.element('message').textContent,/test frame unavailable/);assert.equal(f.state().notes,'Keep saved notes');
});
