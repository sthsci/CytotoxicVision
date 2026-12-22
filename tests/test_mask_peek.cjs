/* Exercise the real app handlers and renderer with tiny, in-memory images only. */
const assert = require('node:assert/strict');
const {test} = require('node:test');
const {readFileSync} = require('node:fs');
const vm = require('node:vm');
const source = readFileSync(require.resolve('../src/cytotoxicvision/viewer/app.js'), 'utf8');

function fixture() {
  const elements = new Map(), windowEvents = {}, documentEvents = {}, paints = [], requests = [], raf = [];
  function element(id) {
    if (!elements.has(id)) elements.set(id, {
      id, tagName:'DIV', value:'', textContent:'', checked:false, style:{}, children:[], events:{},
      classList:{toggle(){},remove(){},add(){}},
      setAttribute(){}, append(...nodes){this.children.push(...nodes);},
      replaceChildren(...nodes){this.children=nodes;},
      addEventListener(type,handler){this.events[type]=handler;},
      getContext(){return {
        createImageData(w,h){return {data:new Uint8ClampedArray(w*h*4)};},
        putImageData(image){paints.push(Array.from(image.data));}
      };}
    });
    return elements.get(id);
  }
  const document = {
    hidden:false, getElementById:element, querySelectorAll:()=>[],
    createElementNS:()=>element('contour-'+elements.size),
    addEventListener:(type,handler)=>documentEvents[type]=handler
  };
  const window = {
    SegmentationEditor:require('../src/cytotoxicvision/viewer/editor.js'), ImagingDisplay:require('../src/cytotoxicvision/viewer/display.js'),
    ReviewCache:require('../src/cytotoxicvision/viewer/cache.js'), addEventListener:(type,handler)=>windowEvents[type]=handler
  };
  const context = vm.createContext({window,document,clearTimeout,setTimeout,performance,
    ResizeObserver:class {observe(){}},
    requestAnimationFrame:callback=>{raf.push(callback);return raf.length;},
    fetch:url=>{requests.push(url);return new Promise(()=>{});}
  });
  const run = code=>vm.runInContext(code,context);
  run(source);
  element('image-source').value='raw'; element('tool').value='contour';
  element('show-differences').checked=true;
  run(`
    catalog={channels:['A','B','C'],display_layers:[0,1,2,3].map(c=>({name:['A','B','C','Reference'][c],mask_channel:c===3?null:c,image_channel:c,color:['#2d69ff','#19ee53','#ff374c','#ffffff'][c]}))}; NAMES=['A','B','C','Reference'];DEFAULT_OUTLINES=['#2d69ff','#19ee53','#ff374c','#ffffff'];COLORS=DEFAULT_OUTLINES.map(Display.color); videoId='fixture'; runId='isolated-test';
    frameData={width:4,height:4,frame:59,raw:new Uint16Array(64).fill(20000)};
    channels=[0,1,2].map(c=>{
      const original=new Uint32Array(16);original[c+5]=1;
      return {editor:new MaskEditor(4,4,original),original,revision:c+1,dirty:false,pending:null,
        review:{status:'corrected',notes:'Keep my annotation',objects:{'1':'correct'}},actions:[]};
    });
    for(let c=0;c<3;c++) Object.assign(layerSettings(c),{mode:'both',style:['contours','filled','both'][c]});
    current().editor.selected=1;
    current().editor.begin('Paint','paint');current().editor.put(9,1);current().editor.commit();
    current().dirty=true;current().actions.push(current().editor.lastAction);
    polygon=[{x:1,y:1},{x:2,y:2}];
    drawFrame();
  `);
  const flush=()=>{while(raf.length)raf.shift()();};
  function key(type='keydown', extra={}) {
    const event={key:'Alt',altKey:true,target:element('canvas'),preventDefault(){this.prevented=true;},...extra};
    windowEvents[type](event);flush();return event;
  }
  const state=()=>run(`JSON.stringify({channels,polygon,merge:[...mergeIds],drawing,preferences,camera,active,videoId,runId,
    position,frame:frameData.frame,preferenceQueue:[...preferenceQueue],preferenceTask})`);
  return {run,element,key,state,flush,document,documentEvents,windowEvents,paints,requests,
    pixels:()=>paints.at(-1),hidden:()=>run('masksHidden'),preview:()=>run('contourPreview.children.length')};
}

test('Option hides every overlay, retains reference and signal images, then restores exact pixels and unsaved edits',()=>{
  const f=fixture(), before=f.state(), pixels=f.pixels(), preview=f.preview();
  assert.ok(preview>0);
  assert.equal(f.key().prevented,true);
  assert.equal(f.hidden(),true);
  assert.deepEqual(f.pixels(),Array.from(f.run('backgroundPixels')));
  assert.notDeepEqual(f.pixels(),pixels);
  assert.equal(f.preview(),0);
  assert.match(f.element('view-state').textContent,/Masks temporarily hidden/);
  assert.equal(f.state(),before);
  f.key('keydown',{key:'Enter'});f.key('keydown',{key:'Escape'});
  f.element('canvas').events.pointerdown({button:0});f.element('delete').onclick();f.flush();
  assert.equal(f.state(),before,'preview must not finish, cancel or edit masks');
  f.key('keyup',{target:{tagName:'INPUT'}});
  assert.equal(f.hidden(),false);
  assert.deepEqual(f.pixels(),pixels);
  assert.equal(f.preview(),preview);
  assert.equal(f.state(),before);
  assert.deepEqual(f.requests,['/api/runs'],'comparison must never save edits or preferences');
  const unload={preventDefault(){this.prevented=true;}};
  f.windowEvents.beforeunload(unload);assert.equal(unload.prevented,true,'unsaved protection survives');
});

test('original masks and mixed layer visibility also restore without changing their settings',()=>{
  const f=fixture();f.element('original').checked=true;
  f.run("layerSettings(0).mode='masks';layerSettings(1).mode='image';layerSettings(2).mode='hidden';drawFrame();");
  const pixels=f.pixels(), before=f.state();
  f.key();assert.deepEqual(f.pixels(),Array.from(f.run('backgroundPixels')));
  f.key('keyup');assert.deepEqual(f.pixels(),pixels);assert.equal(f.state(),before);
});

test('lost key releases restore overlays on blur, hidden tab or typing-field focus',()=>{
  const f=fixture(), before=f.state(), pixels=f.pixels();
  for(const restore of [()=>f.windowEvents.blur(),()=>{f.document.hidden=true;f.documentEvents.visibilitychange();},
    ()=>f.documentEvents.focusin({target:{tagName:'TEXTAREA'}})]) {
    f.document.hidden=false;f.key();assert.equal(f.hidden(),true);
    restore();f.flush();assert.equal(f.hidden(),false);assert.deepEqual(f.pixels(),pixels);assert.equal(f.state(),before);
  }
});

test('Option preserves typing and ongoing brush strokes, and repeated keydown does not toggle it',()=>{
  const f=fixture();
  for(const extra of [{target:{tagName:'INPUT'}},{target:{tagName:'SELECT'}},{target:{isContentEditable:true}},
    {isComposing:true},{ctrlKey:true},{metaKey:true}]) {
    assert.notEqual(f.key('keydown',extra).prevented,true);assert.equal(f.hidden(),false);
  }
  f.run('drawing=true');const before=f.state();
  f.key();assert.equal(f.hidden(),false);assert.equal(f.state(),before);
  f.run('drawing=false');f.key();f.key('keydown',{repeat:true});assert.equal(f.hidden(),true);
  f.key('keyup');assert.equal(f.hidden(),false);
});
