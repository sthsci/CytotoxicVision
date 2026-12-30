"use strict";
const $ = id => document.getElementById(id);
const elt = (tag, text, cls) => {
  const e = document.createElement(tag);
  if (text != null) e.textContent = text;
  if (cls) e.className = cls;
  return e;
};
const txt = (id, value) => $(id).textContent = value;
const label = key => key.replaceAll("_", " ").replace(/^./, x => x.toUpperCase());
const fmt = x => x == null ? "—" : typeof x === "number" ? Number(x.toPrecision(5)) : x;
const selected = new Set(), picked = new Set();
let state, focus, busy = false, activeLayer = 0, layers = [], lastPreview, comparison, report, thumbnails = true;
let sort = "path", direction = 1;
const methods={watershed:"Watershed",threshold:"Thresholding",cellpose:"Cellpose-SAM",stardist:"StarDist",manual:"Manual annotation",import:"Import label TIFF"};
const operationNames={normalize:"Percentile normalisation",illumination_correction:"Illumination correction",
  equalize_adapthist:"Adaptive contrast (CLAHE)",rolling_ball:"Rolling-ball background",equalize_hist:"Histogram equalisation"};
const groupFilters=new Map();
const trainOptions = {base_model:"cpsam", epochs:100, learning_rate:0.00001, batch_size:1, weight_decay:0.1, save_every:10, device:"auto", normalize:true};

async function post(action, data = {}) {
  const response = await fetch("/" + action, {method:"POST", headers:{"Content-Type":"application/json",
    "X-Studio-Token":document.querySelector("meta[name=token]").content}, body:JSON.stringify(data)});
  const result = await response.json();
  if (!response.ok) throw Error(result.error || "Reopen the local studio session.");
  return result;
}
function message(value, error=false) {
  txt("message", value);
  $("feedback").classList.toggle("error", error);
}
function safe(callback) {
  return async event => {
    try { await callback(event); }
    catch (e) { message(e.message, true); }
  };
}
function button(name, callback, cls) {
  const b = elt("button", name, cls);
  b.onclick = safe(callback);
  return b;
}
function options(element, entries, value=element.value) {
  element.replaceChildren(...entries.map(item => Array.isArray(item) ? new Option(item[1],item[0]) : new Option(item,item)));
  if ([...element.options].some(o=>o.value===String(value))) element.value = value;
}
function table(parent, headings, rows) {
  const t = elt("table");
  const cell = (tr, value, tag) => {
    const td = elt(tag);
    if (value instanceof Node) td.append(value);
    else { td.textContent = fmt(value); td.title = td.textContent; }
    tr.append(td);
  };
  const head = t.createTHead().insertRow();
  headings.forEach(x=>cell(head,x,"th"));
  const body = t.createTBody();
  rows.forEach(row=>{const tr=body.insertRow(); row.forEach(x=>cell(tr,x,"td"));});
  parent.replaceChildren(t);
  return body;
}
function grid(parent, rows, keys=Object.keys(rows[0] || {})) {
  return table(parent,keys.map(label),rows.map(r=>keys.map(k=>r[k])));
}
function check(set, value, change) {
  const input = elt("input");
  input.type="checkbox"; input.checked=set.has(value); input.setAttribute("aria-label","Select "+value);
  input.onchange=()=> { if(input.checked) set.add(value); else set.delete(value); change(); };
  return input;
}
const algorithms={
  manual:["Manual cutoff","Choose an intensity in the processed image. Bright objects must exceed it. Dark objects must fall below it.","value"],
  otsu:["Otsu","Minimises variation within two classes. Start here for bright objects on a dark background."],
  mean:["Mean","Uses the average intensity. A few very bright objects can raise the cutoff across the field."],
  yen:["Yen","Separates classes using histogram entropy. Compare faint objects against Otsu."],
  li:["Li","Iteratively minimises cross-entropy. Inspect faint foreground and uneven backgrounds."],
  isodata:["ISODATA","Sets the cutoff midway between the average intensities of two groups."],
  triangle:["Triangle","Uses the tail of a skewed histogram. Try this when the background occupies most pixels."],
  minimum:["Minimum","Looks for a valley between two smoothed histogram peaks. A single broad peak may give no solution."],
  multiotsu:["Multi-Otsu","Separates several brightness classes. Keep the brightest classes, or the darkest for dark foreground.","classes","foreground_classes"],
  local_gaussian:["Local · Gaussian","Nearby pixels contribute most to the cutoff. Use a window wider than one object.","block_size","offset"],
  local_mean:["Local · mean","Uses the mean in a moving window. Small windows can exclude the centres of large objects.","block_size","offset"],
  local_median:["Local · median","The neighbourhood median resists isolated bright spots. Large windows take longer.","block_size","offset"],
  niblack:["Niblack","Subtracts k times the local standard deviation from the local mean.","block_size","k"],
  sauvola:["Sauvola","Scales the local mean according to local contrast. Compare noisy and dim regions together.","block_size","k","r"],
  hysteresis:["Hysteresis","Keeps weak pixels connected to a strong seed. For dark objects the lower cutoff selects the seeds.","low","high"]
};
const controls={
  algorithm:["Threshold rule",""],
  value:["Intensity cutoff","Use processed units. Preview the range before choosing a value. Raising it excludes more bright foreground."],
  low:["Low cutoff","For bright objects, connected pixels above this value can join a seed. For dark objects, pixels below it are seeds."],
  high:["High cutoff","For bright objects, pixels above this value are seeds. For dark objects, connected pixels below it can join a seed."],
  block_size:["Window width (px)","Use an odd number ≥ 3. Larger windows respond more slowly to changes in illumination."],
  offset:["Local offset","A negative offset raises the cutoff and suppresses background specks. Increase the offset to include fainter foreground."],
  classes:["Intensity classes","Choose 2–5. More classes separate intermediate intensities and take longer to compute."],
  foreground_classes:["Classes to keep","Increasing this number includes intermediate intensities. Leave at least one background class."],
  k:["Contrast weight k","Increasing k lowers the Niblack cutoff in variable regions and typically lowers the Sauvola cutoff in uniform regions."],
  r:["Contrast range R","Zero uses half the plane’s intensity range. Larger R reduces the local contrast term in Sauvola’s cutoff."],
  invert:["Dark foreground","Select objects darker than their surroundings. Leave off for most fluorescent nuclei."],
  min_size:["Minimum area (px²)","Discard smaller objects. Increase to suppress specks, while checking that small cells remain."],
  max_hole_size:["Fill holes up to (px²)","Fill enclosed gaps up to this area before filtering objects. Zero keeps holes open."],
  clear_border:["Exclude edge objects","Remove entire objects touching the frame boundary. This changes the reported count."],
  connectivity:["Connected pixels","Four neighbours join along edges. Eight neighbours also connect diagonal pixels."],
  min_distance:["Peak distance (px)","Increase to reduce splitting within one cell. Too large a distance can merge neighbours."],
  threshold:["Foreground cutoff","Enter otsu to estimate the cutoff, or a number in processed units. Use 0.5 for a binary mask."],
  model:["Model name or path","Choose weights or enter a trusted path the app can read. First use can download weights."],
  device:["Compute device","Auto prefers an available accelerator. Docker uses CPU."],
  diameter:["Cell diameter (px)","Zero uses native image scale. Larger settings reduce the apparent size of cells seen by the model."],
  flow_threshold:["Flow error limit","Lower values reject more inconsistent shapes. Zero disables the flow error check."],
  cellprob_threshold:["Cell score cutoff","Lower scores include more pixels and can recover faint cells. Scores can be negative."],
  normalize:["Model normalisation","Rescale input before prediction. Disable this to retain a calibrated scale. Match the training setting."],
  max_size_fraction:["Maximum area fraction","Remove masks above this fraction of the entire field. Set to 1 to keep large masks."],
  batch_size:["Tiles per batch","Larger batches process more tiles together. Reduce this if prediction runs out of memory."],
  niter:["Flow iterations","Zero uses the model default. Longer flow integration can help pixels converge in elongated cells."],
  tile_overlap:["Tile overlap","More overlap supplies more context at tile boundaries and adds computation."],
  augment:["Predict flipped tiles","Combine overlapping, flipped tiles. This can reduce edge artefacts and takes longer."],
  resample:["Resample flows","Reconstruct masks at the original resolution after rescaling. This can improve outlines at a memory cost."],
  prob_thresh:["Centre probability","Higher cutoffs keep fewer nuclei. Check faint nuclei before accepting a stricter cutoff."],
  nms_thresh:["Overlap limit","Lower values suppress more overlapping candidates and can remove close neighbours."],
  scale:["Prediction scale","A scale above 1 enlarges objects before prediction. Labels return to the original pixel grid."],
  tiles_y:["Vertical tiles","Split the image into rows to reduce memory per tile. Small tiles can lose context."],
  tiles_x:["Horizontal tiles","Use more columns for wide fields. Set both directions to 1 for a single tile."],
  sparse:["Sparse candidates","Keep likely centres to save memory. Dense prediction stores complete response maps."],
  base_model:["Starting checkpoint","Choose the Cellpose model to fine-tune. Use the same checkpoint as the baseline."],
  epochs:["Training epochs","More passes can reduce training error. Watch for validation loss rising as training loss falls."],
  learning_rate:["Peak learning rate","Larger steps change weights faster and can destabilise training. Check loss after warm-up."],
  weight_decay:["Weight decay","Stronger regularisation shrinks weights more at each update and can limit overfitting."],
  save_every:["Checkpoint interval","Save weights every N epochs. Fewer snapshots save disk space. Final weights are always retained."]
};
const ranges={gamma:[.1,4,.05],clip_limit:[.001,1,.001],sigma:[.1,10,.1],radius:[1,100,1],
  max_gain:[1,10,.1],min_size:[1,500,1],min_distance:[1,50,1],max_hole_size:[0,500,1],
  block_size:[3,151,2],flow_threshold:[0,1,.01],cellprob_threshold:[-6,6,.1],
  prob_thresh:[0,1,.01],nms_thresh:[0,1,.01],diameter:[0,200,1],scale:[.25,3,.05],
  tile_overlap:[.05,.5,.01],max_size_fraction:[.01,1,.01],niter:[0,1000,1],
  classes:[2,5,1],kernel_size:[1,128,1],amount:[0,4,.1],frequency:[.01,.5,.01],
  theta:[0,180,1],low_threshold:[0,1,.01],high_threshold:[0,1,.01],max_size:[1,500,1]};
function parameterText(operation,key,params) {
  if(Object.hasOwn(state.operations,operation)){
    const title=key==="sigma" && operation==="illumination_correction"?"Field width σ (px)":label(key);
    return [title,parameterHelp[operation+"."+key]||parameterHelp[key]];
  }
  if(key==="algorithm")return [controls.algorithm[0],algorithms[params.algorithm]?.[1]];
  if(operation==="training" && key==="batch_size") return ["Images per batch","Larger batches average gradients across more examples and consume more memory."];
  if(operation==="training" && key==="normalize") return ["Training normalisation","Rescale intensities before training. Use the same setting for evaluation and prediction."];
  return controls[key] || [label(key),""];
}
let controlNumber=0;
function parameters(parent, params, operation) {
  parent.replaceChildren();
  const keys=operation==="threshold"?["algorithm",...algorithms[params.algorithm].slice(2),"invert","min_size","max_hole_size","clear_border","connectivity"]:Object.keys(params);
  for(const key of keys){
    const value=params[key], [title,hint]=parameterText(operation,key,params);
    const choices=key==="device"?["auto","cpu","cuda","mps"]:key==="algorithm"?
      state.backends.threshold.algorithms.map(a=>[a,algorithms[a][0]]):key==="connectivity"?[[1,"4 · share an edge"],[2,"8 · include corners"]]:null;
    const field=elt("div",null,"parameter"),input=elt(choices?"select":"input");
    const name=elt("label",title),help=elt("small",hint,"guidance");
    input.id=name.htmlFor="control-"+(++controlNumber);input.dataset.key=key;
    help.id=input.id+"-help";input.setAttribute("aria-describedby",help.id);
    if(choices)options(input,choices,value);
    else if(typeof value==="boolean"){
      input.type="checkbox"; input.checked=value;field.classList.add("switchRow");
    } else {
      input.type=typeof value==="number" && !(operation==="watershed" && key==="threshold")?"number":"text";
      input.step="any";input.value=value;
      if(key==="model"||key==="base_model"){
        const list=elt("datalist");list.id=input.id+"-choices";
        for(const model of state.backends[key==="model"?operation:"cellpose"].models)list.append(new Option(model,model));
        input.setAttribute("list",list.id);field.append(list);
      }
    }
    input.oninput=()=>{
      const v=input.value;
      params[key]=input.type==="checkbox"?input.checked:key==="connectivity"?Number(v):
        input.type==="number" || (key==="threshold" && v!=="otsu")? (v.trim()?Number(v):null):v;
      if(operation==="training")return;
      if(key==="algorithm"){
        methodEditor();
        $("params").querySelector('[data-key="algorithm"]').focus({preventScroll:true});
      }
      changePreview();
    };
    field.append(name,input);
    let range=ranges[key];
    if(operation==="illumination_correction" && key==="sigma")range=[1,250,1];
    if(operation==="threshold" && key==="k")range=[-1,1,.01];
    if(operation==="threshold" && key==="offset")range=[-.25,.25,.001];
    const dynamic=operation==="threshold" && ["value","low","high","offset"].includes(key);
    if(input.type==="number" && (range||dynamic)){
      const slider=elt("input");slider.type="range";slider.setAttribute("aria-label",title+" slider");
      if(dynamic)slider.dataset.cutoff=key;
      [slider.min,slider.max,slider.step]=range||[0,1,.001];slider.value=value;
      slider.oninput=()=>{input.value=slider.value;input.oninput();};
      input.addEventListener("input",()=>{slider.value=input.value;});
      field.append(slider);
    }
    field.append(help);parent.append(field);
  }
}
function cutoffRanges(image){
  for(const slider of document.querySelectorAll("[data-cutoff]")){
    const {low,high}=image;
    if(high===low)continue;
    const offset=slider.dataset.cutoff==="offset";
    slider.min=offset?-(high-low)/4:low;
    slider.max=offset?(high-low)/4:high;
    slider.step=(high-low)/1000;
    slider.value=layer().params[slider.dataset.cutoff];
  }
}
function filterOperations(){
  const query=$("findOp").value.toLowerCase().trim(), select=$("operation"), previous=select.value;
  select.replaceChildren();
  for(const [group,names] of Object.entries(state.operation_groups)){
    const menu=elt("optgroup");menu.label=group;
    for(const name of names){
      const title=operationNames[name]||label(name);
      if([group,name,title,operationHelp[name]].join(" ").toLowerCase().includes(query))menu.append(new Option(title,name));
    }
    if(menu.children.length)select.append(menu);
  }
  if([...select.options].some(o=>o.value===previous))select.value=previous;
  $("add").disabled=!select.value;select.disabled=!select.value;
  $("findOp").placeholder="Search "+Object.keys(state.operations).length+" operations";
  $("operation").onchange();
}
$("operation").onchange=()=>txt("operationInfo",operationHelp[$("operation").value]||"No operations found. Try another search.");
$("findOp").oninput=filterOperations;
$("findOp").onkeydown=e=>{if(e.key==="Enter" && $("operation").options.length===1)$("add").click();};
$("helpToggle").onclick=()=>{
  const hidden=document.body.classList.toggle("compact");
  $("helpToggle").setAttribute("aria-pressed",String(!hidden));
};
const reduced=matchMedia("(prefers-reduced-motion: reduce)");
document.addEventListener("pointerdown",event=>{
  const target=event.target.closest("button.primary:not(:disabled)");
  if(!target||reduced.matches)return;
  const rect=target.getBoundingClientRect(),circle=elt("span",null,"ink");
  circle.style.left=event.clientX-rect.left+"px";circle.style.top=event.clientY-rect.top+"px";
  target.append(circle);
  circle.animate([{transform:"scale(0)",opacity:.38},{transform:"scale(1)",opacity:0}],{duration:430,easing:"ease-out"}).onfinish=()=>circle.remove();
});
let movieTimer,playing=false, movieRequest=0;
function stopMovie(){
  clearTimeout(movieTimer);playing=false;txt("playMovie","Play");
}
async function movieFrame(){
  const n=Number($("movieFrame").value), request=++movieRequest;
  const image=await post("thumbnail",{id:focus,frame:n});
  if(request!==movieRequest)return;
  draw($("movie"),image);
  txt("movieIndex","Frame "+n+" / "+$("movieFrame").max);
  if(playing){
    if(n>=Number($("movieFrame").max))return stopMovie();
    movieTimer=setTimeout(safe(async()=>{$("movieFrame").value=n+1;await movieFrame();}),250);
  }
}
function demoPanel(record){
  stopMovie();
  $("tutorial").hidden=!state.nk_demo;
  const ready=state.nk_demo && record && !record.error;
  $("demoHint").hidden=!state.nk_demo;
  $("movieDemo").hidden=$("tryNK").hidden=!ready;
  $("getNK").hidden=!!ready;
  $("fieldPanels").hidden=state.nk_demo && !state.records.length;
  $("fieldHeading").hidden=$("fieldPanels").hidden;
  if(!ready)return;
  txt("movieTitle",record.path.split("/").at(-1)+" · "+record.shape[0]+" frames");
  $("movieFrame").max=record.shape[0]-1;$("movieFrame").value=0;
  safe(movieFrame)();
}
$("getNK").onclick=safe(async()=>{
  await job("nk");await refresh();
  if(!state.records.length||state.records.some(r=>r.error))throw Error("Check the imported movies in the catalogue.");
  message("Movies ready · Choose a sequence or try target segmentation.");
});
$("playMovie").onclick=safe(async()=>{
  if(playing)return stopMovie();
  if($("movieFrame").value===$("movieFrame").max)$("movieFrame").value=0;
  playing=true;txt("playMovie","Pause");await movieFrame();
});
$("movieFrame").oninput=safe(async()=>{stopMovie();await movieFrame();});
$("tryNK").onclick=safe(async()=>{
  if(layers.length && !confirm("Set up the tutorial layer? Saved runs and presets will stay unchanged."))return;
  layers=[];activeLayer=0;
  openField(state.records.find(r=>r.id===focus),"threshold");
  $("frames").value="0:"+Math.min(field().shape[0],8);$("frame").value=0;
  layer().name="Targets";
  layer().channel=0;
  layer().params.algorithm="otsu";
  layer().steps=[{name:"normalize",params:structuredClone(state.operations.normalize)}];
  fieldChanged();
  await preview(true);
});
let liveTimer;
function changePreview(){
  invalidate();
  if($("live").checked){
    liveTimer=setTimeout(safe(async()=>{
      if(!busy && !$("process").hidden)await preview(!$("predict").disabled);
    }),500);
  }
}
$("live").onchange=safe(async()=>{
  clearTimeout(liveTimer);
  if($("live").checked)await preview(!$("predict").disabled);
});
$("compareThresholds").onclick=safe(async()=>{
  const response=await job("thresholds",{id:field().id,layer:layer(),frame:Number($("frame").value),...selection()});
  const grid=$("thresholdGrid");grid.replaceChildren();
  for(const result of response.results){
    const title=algorithms[result.algorithm][0];
    const option=button(title,async()=>{
      $("thresholdDialog").close();
      layer().params.algorithm=result.algorithm;methodEditor();await preview(true);
    });
    if(result.error){option.disabled=true;option.append(elt("small",result.error));}
    else {
      const canvas=elt("canvas");draw(canvas,response.image,result.masks);
      option.append(canvas,elt("small",result.count+" objects · "+(result.coverage*100).toFixed(1)+"% area"));
    }
    grid.append(option);
  }
  $("thresholdDialog").showModal();
});

async function job(action, payload) {
  if (busy) throw Error("A job is running.");
  clearTimeout(liveTimer); stopMovie();
  busy=true;
  document.querySelector("main").inert=true;
  const bar=document.querySelector("progress");
  bar.hidden=$("cancel").hidden=false; bar.removeAttribute("value");
  message(({check_model:"Testing the model on a synthetic image. First use can download weights…",
    nk:"Preparing NK cell movies…", thresholds:"Testing six thresholds on this frame…",
    analysis_export_scene:"Rendering PNG and interactive scene…",adopt:"Checking the model and training dataset…",run:"Preparing segmentation…", preview:"Preparing preview…"})[action] || "Starting "+action+"…");
  try {
    await post(action,payload);
    for (;;) {
      const s=await post("status");
      if (s.error) throw Error(s.error);
      if (!s.busy) {
        const messages={analysis_export_scene:"PNG and interactive scene saved.",analysis_track:"Tracking saved.",analysis_detect:"Contact proposals saved.",analysis_selected_prepare:"Corrected-mask comparison saved.",candidate_prepare:"Candidate tasks prepared.",workflow_prepare:"Workflow prepared.",workflow_operate:"Workflow status updated.",workflow_approve:"Approval saved.",run:"Segmentation saved.",check_model:"Model check completed."};
        message(messages[action]||label(action)+" completed.");return s.result;
      }
      const p=s.progress || {};
      if (p.epoch) {
        message("Epoch "+p.epoch+" · Training loss "+fmt(p.train_loss)+" · Validation loss "+fmt(p.validation_loss));
        historyPlots(s.history); bar.max=payload.options.epochs; bar.value=p.epoch;
      } else if(p.stage==="download"){
        if(p.total){bar.max=p.total;bar.value=p.completed;}
        message("Downloading NK cell movies · "+(p.completed/1e6).toFixed(1)+" MB received");
      } else if(p.total) {
        bar.max=p.total; bar.value=p.completed;
        const stage=p.stage==="convert"?"Converting movie frames":p.stage || p.model || action;
        message(stage+" · "+p.completed+" / "+p.total);
      }
      await new Promise(done=>setTimeout(done,350));
    }
  } finally {
    busy=false; document.querySelector("main").inert=false; bar.hidden=$("cancel").hidden=true;
  }
}
$("cancel").onclick=safe(async()=>{await post("cancel");message("Stopping at the next safe boundary…");});
window.addEventListener("beforeunload",e=>{if(busy){e.preventDefault();e.returnValue="";}});
function show(page) {
  if(busy) throw Error("Wait for the current operation or cancel it.");
  if(!state) throw Error("The experiment is still loading.");
  stopMovie(); clearTimeout(liveTimer);
  if(page==="process"){
    if(!selected.size && focus && !state.records.find(r=>r.id===focus)?.error){selected.add(focus);catalogue();}
    if(!selected.size) throw Error("Select one or more readable fields first.");
    const rows=state.records.filter(r=>selected.has(r.id));
    options($("field"),rows.map(r=>[r.id,fieldName(r)]));
    txt("selection",rows.length+" selected · Use the same layers on every selected field.");
    fieldChanged();
  }
  if(page==="train") assignments();
  document.querySelectorAll("section").forEach(s=>s.hidden=s.id!==page);
  const previous=document.querySelector("nav button.active")?.getBoundingClientRect();
  document.querySelectorAll("nav button").forEach(b=>{
    b.classList.toggle("active",b.dataset.page===page);
    if(b.dataset.page===page)b.setAttribute("aria-current","step");else b.removeAttribute("aria-current");
  });
  const tab=document.querySelector("nav button.active");
  if(previous && tab && !reduced.matches){
    const rect=tab.getBoundingClientRect();
    if(previous.top===rect.top && rect.width>0){
      const marker=elt("span",null,"tabMarker");
      tab.prepend(marker);
      const from="translateX("+(previous.left-rect.left)+"px) scaleX("+(previous.width/rect.width)+")";
      marker.animate([{transform:from},{transform:"none"}],{duration:220,easing:"ease-out"}).onfinish=()=>marker.remove();
    }
  }
  window.scrollTo(0,0);
}
document.querySelectorAll("nav button").forEach(b=>b.onclick=safe(()=>show(b.dataset.page)));
for (const [id,page] of Object.entries({toProcess:"process",toTrain:"train",toCompare:"evaluate"}))
  $(id).onclick=safe(()=>show(page));

function fieldName(r){return r.path+(r.series?" · Series "+(Number(r.series)+1):"");}
function variableFilters(){
  const list=$("variables");list.replaceChildren();
  const keys=new Set(state.records.flatMap(r=>Object.keys(r.groups)));
  for(const k of groupFilters.keys())if(!keys.has(k))groupFilters.delete(k);
  for(const key of keys){
    const values=[...new Set(state.records.map(r=>r.groups[key]).filter(Boolean))].sort();
    const select=elt("select");select.setAttribute("aria-label","Filter by "+key);
    options(select,[["","All · "+label(key)],...values],groupFilters.get(key)||"");
    if(!select.value)groupFilters.delete(key);
    select.onchange=()=>{if(select.value)groupFilters.set(key,select.value);else groupFilters.delete(key);catalogue();};
    list.append(select);
  }
}
function openField(r,method){
  selected.clear();selected.add(r.id);
  $("field").replaceChildren(new Option(fieldName(r),r.id));catalogue();
  show("process");
  if(method){$("method").value=method;$("method").onchange();}
}
function status(r){
  const run=state.runs.find(x=>x.source_id===r.id);
  return r.error?"Errors":!run?"Unprocessed":run.approved===run.total?"Reviewed":"Segmented";
}
function visible() {
  const query=$("search").value.toLowerCase(), filter=$("filter").value;
  const key=r=>String(r.groups[sort]??r[sort]??"");
  return state.records.filter(r=>(filter==="All fields" || status(r)===filter) &&
    [...groupFilters].every(([k,v])=>r.groups[k]===v) &&
    [r.path,...Object.values(r.groups)].join(" ").toLowerCase().includes(query))
    .sort((a,b)=>direction*key(a).localeCompare(key(b),undefined,{numeric:true}));
}
function count(){
  txt("total",selected.size+" selected / "+state.records.length);
  txt("toProcess",selected.size?"Process selection ("+selected.size+") →":"Process current field →");
}
function catalogue() {
  count();
  const groups=[...new Set(state.records.flatMap(r=>Object.keys(r.groups)))];
  const rows=visible();
  observe.disconnect();
  const heading=key=>button(label(key)+(sort===key?(direction===1?" ↑":" ↓"):""),()=>{
    direction=sort===key?-direction:1;sort=key;catalogue();
  });
  const body=table($("catalog"),["",heading("path"),...groups.map(heading),"T × C × Z","Status",""],
    rows.map(r=>{
      const box=check(selected,r.id,count);box.disabled=!!r.error;
      const name=button(fieldName(r),()=>details(r),"link");name.title=r.path;
      if(thumbnails&&!r.error){
        const c=elt("canvas");name.prepend(c,elt("br"));observe.observe(c);c.dataset.id=r.id;
      }
      const latest=state.runs.find(run=>run.source_id===r.id);
      const action=latest?button("Edit masks",()=>openEditor(latest.name),"editLink"):r.error?button("Details",()=>details(r)):button("Process",()=>openField(r));
      return [box,name,...groups.map(k=>r.groups[k]),r.shape.slice(0,3).join(" × "),elt("span",status(r),"badge "+status(r)),action];
    }));
  [...body.rows].forEach((tr,i)=>tr.classList.toggle("selected",focus===rows[i].id));
  if(!rows.length) $("catalog").append(elt("p","No matching files. Check the filter, folder and import settings."));
}
const observe=new IntersectionObserver(entries=>entries.filter(e=>e.isIntersecting).forEach(e=>{
  observe.unobserve(e.target);thumb(e.target,e.target.dataset.id);
}));
async function thumb(canvas,id) {
  try { draw(canvas,await post("thumbnail",{id})); }
  catch(e){canvas.title=e.message;}
}
function groupRow(name="",value="") {
  const row=elt("div",null,"row"), k=elt("input"),v=elt("input");
  k.placeholder="Variable"; k.value=name;v.placeholder="Value";v.value=value;
  row.append(k,v,button("×",()=>row.remove()));$("groupEditor").append(row);
}
function details(r){
  focus=r?.id; demoPanel(r); $("details").replaceChildren(); $("fieldActions").replaceChildren(); $("groupEditor").replaceChildren();
  txt("meta",r?JSON.stringify(r,null,2):"");
  if(!r){$("details").append(elt("p","No acquisitions found. Check the folder and rescan in Import settings."));return;}
  $("details").append(elt("strong",fieldName(r)),elt("p",r.error || r.channels.join(" · ")));
  if(!r.error) {
    const c=elt("canvas");$("details").append(c,elt("p",r.shape[4]+" × "+r.shape[3]+" px · "+r.shape[0]+" frames · "+r.dtype));thumb(c,r.id);
    const latest=state.runs.find(run=>run.source_id===r.id);
    if(latest)$("fieldActions").append(button("Open mask editor",()=>openEditor(latest.name),"primary"));
    $("fieldActions").append(button("Process this field",()=>openField(r),latest?"":"primary"),
      button("Annotate from scratch",()=>openField(r,"manual")),button("Import existing masks",()=>openField(r,"import")));
  }
  Object.entries(r.groups).forEach(([k,v])=>groupRow(k,v));
  catalogue();
}
$("search").oninput=$("filter").onchange=catalogue;
$("thumbs").onclick=()=>{thumbnails=!thumbnails;$("thumbs").classList.toggle("active",thumbnails);catalogue();};
$("selectVisible").onclick=()=>{visible().filter(r=>!r.error).forEach(r=>selected.add(r.id));catalogue();};
$("clear").onclick=()=>{selected.clear();catalogue();};
$("addGroup").onclick=()=>groupRow();
$("saveGroups").onclick=safe(async()=>{
  const pairs=[...$("groupEditor").children].map(row=>[row.children[0].value.trim(),row.children[1].value]);
  if(new Set(pairs.map(p=>p[0])).size!==pairs.length) throw Error("Use distinct variable names.");
  await post("groups",{id:focus,groups:Object.fromEntries(pairs)});await refresh();
});
$("duplicates").onclick=safe(async()=>{
  message("Checking file contents…");
  const sets=await post("duplicates");
  message(sets.length?sets.map(group=>group.map(id=>fieldName(state.records.find(r=>r.id===id))).join(" = ")).join(" · "):"No byte-identical acquisitions found.");
});
$("settings").onclick=()=>$("config").showModal();
$("rescan").onclick=safe(async()=>{
  message("Reading acquisition headers…");
  await post("rescan",{folder_levels:$("levels").value.split(",").map(x=>x.trim()).filter(Boolean),
    axes:$("axes").value.trim() || {}, sequences:$("sequence").checked});await refresh();
});
for(const action of ["export","import"]) $(action+"Csv").onclick=safe(async()=>{
  await post(action+"_csv",{name:$("csv").value});await refresh();message("CSV "+action+" complete · "+state.workspace);
});

const layer=()=>layers[activeLayer], field=()=>state.records.find(r=>r.id===$("field").value);
function invalidate(){ clearTimeout(liveTimer); lastPreview=null; $("images").replaceChildren(elt("p","Preview to see this configuration."));$("histograms").replaceChildren();txt("stats",""); }
function newLayer(){
  const channel=Math.min(layers.length,field().shape[1]-1);
  layers.push({name:"Layer "+(layers.length+1),channel,method:"watershed",scope:"frame",steps:[],params:structuredClone(state.methods.watershed)});
  activeLayer=layers.length-1;layerEditor();
}
function selectAvailableCandidates(){
  const template=structuredClone(layer());
  const paramsKey=p=>JSON.stringify(Object.keys(p).sort().map(k=>[k,p[k]]));
  let added=0;
  for(const [method,info] of Object.entries(state.backends)){
    if(!info.available || !state.methods[method])continue;
    for(const model of info.models.length?info.models:[null]){
      if(model && info.model_status?.[model]?.available===false)continue;
      const params={...structuredClone(state.methods[method]),...(model?{model}:{})};
      const duplicate=layers.some(l=>l.method===method && l.channel===template.channel && l.scope===template.scope &&
        JSON.stringify(l.steps)===JSON.stringify(template.steps) && paramsKey({...state.methods[method],...l.params})===paramsKey(params));
      if(duplicate)continue;
      const base=template.name.slice(0,60)+" · "+(model||methods[method]);let name=base,n=2;
      while(layers.some(l=>l.name===name))name=base+" "+n++;
      layers.push({name,channel:template.channel,scope:template.scope,steps:structuredClone(template.steps),method,params});added++;
    }
  }
  layerEditor();
  message(added?`${added} candidate layers added. Preview each before running.`:"All available default candidates are already included for this recipe.");
}
function fieldChanged(){
  $("images").viewCentre=null;
  const [n,c,z]=field().shape;
  $("frame").max=n-1;txt("frameValue",$("frame").value+" / "+(n-1));
  const planes=Array.from({length:z},(_,i)=>[i,"Plane "+i]);
  if(z>1) planes.push(["max","Maximum"],["mean","Mean"]);
  options($("z"),planes);
  if(!layers.length) newLayer();else layerEditor();
}
function modelStatus(){
  const list=$("modelList");list.replaceChildren();
  const missing=[];
  for(const [key,b] of Object.entries(state.backends)){
    const row=elt("div",null,"modelRow");
    const detail=elt("div");
    detail.append(elt("strong",methods[key]),elt("p",b.available?"Installed · "+b.version+" "+b.models.join(", "):"Unavailable in this installation"));
    row.append(detail);
    if(b.available){
      const model=elt("select"),device=elt("select");
      model.setAttribute("aria-label",methods[key]+" checkpoint");device.setAttribute("aria-label",methods[key]+" test device");
      options(model,b.models.length?b.models:[["","Default method"]]);options(device,["auto","cpu","cuda","mps"]);
      const test=button("Test model",async()=>{
        $("modelDialog").close();
        const record=await job("check_model",{method:key,model:model.value||null,device:device.value});
        await refresh();
        message(`${methods[key]} · ${record.model||"default"} · ${record.device} · ${record.runtime_s.toFixed(2)} s on the synthetic image.`);
        $("modelDialog").showModal();
      });
      const update=()=>{const checked=(state.verified||[]).some(v=>v.method===key&&v.model===(model.value||null)&&v.requested_device===device.value);test.textContent=checked?"Verified ✓":"Test model";};
      model.onchange=device.onchange=update;update();test.type="button";row.append(model,device,test);
    } else missing.push(methods[key]);
    list.append(row);
  }
  txt("setup",missing.length?"For "+missing.join(" and ")+", open the Docker edition. Your data and corrections stay local.":"");
  txt("engines",missing.length?"Models · "+(Object.keys(state.backends).length-missing.length)+"/"+Object.keys(state.backends).length:"Models");
  for(const id of ["trainButton","evaluateButton"])$(id).disabled=!state.backends.cellpose.available;
  txt("trainingAdvice",state.backends.cellpose.available?"":"Use the Docker edition for Cellpose-SAM. You can still curate training examples here.");
}
$("engines").onclick=()=>$("modelDialog").showModal();
function maskOptions(){
  const source=state.records.find(r=>r.id===$("maskFile").value);
  options($("maskChannel"),source?.channels.map((name,i)=>[i,name])||[],layer().params.channel??0);
  layer().params={source:source?.id,channel:Number($("maskChannel").value)};
  invalidate();
}
$("maskFile").onchange=maskOptions;
$("maskChannel").onchange=()=>{layer().params.channel=Number($("maskChannel").value);invalidate();};
function methodEditor(){
  const m=layer().method, info=state.backends[m];
  $("method").value=m;
  if(state.methods[m])layer().params={...state.methods[m],...layer().params};
  parameters($("params"),m==="import"?{}:layer().params,m);
  $("compareThresholds").hidden=m!=="threshold" || !info?.available;
  if(lastPreview)cutoffRanges(lastPreview.processed);
  $("maskInput").hidden=m!=="import";
  if(m==="import"){
    const candidates=state.records.filter(r=>r.id!==field().id&&!r.error&&/\.tiff?$/i.test(r.path));
    options($("maskFile"),[["","Choose a label TIFF"],...candidates.map(r=>[r.id,fieldName(r)])],layer().params.source||"");
    maskOptions();
  }
  const missing=layers.find(l=>state.backends[l.method]?.available===false);
  $("runEdit").disabled=$("run").disabled=!!missing;
  $("predict").disabled=info?.available===false;
  txt("predict",m==="import"?"Preview masks":m==="manual"?"Preview layer":"Test segmentation");
  txt("runEdit",m==="manual"?"Create & edit masks →":m==="import"?"Import & edit masks →":"Segment & edit masks →");
  txt("advice",missing?methods[missing.method]+" unavailable. Open Models for details.":m==="import"?"Select one acquisition at a time.":!info?"Creates empty masks for manual annotation.":!info.available?
    "Install cytotoxicvision["+info.extra+"] in this Python environment.":m==="watershed"?"Enter otsu or an intensity value. Nearby peaks can split touching cells.":m==="threshold"?"Each connected region becomes one object. Use Watershed when adjacent cells merge.":"Use a built-in model or a trusted weights path.");
}
function layerEditor(){
  invalidate();
  txt("candidateSummary",`${layers.length} candidate layers · ${selected.size * layers.length} tasks across ${selected.size} selected fields. Model weights and devices require a separate test.`);
  $("layers").replaceChildren();
  layers.forEach((l,i)=>{
    const row=elt("div",null,"row");
    row.append(button(l.name,()=>{activeLayer=i;layerEditor();},"flex"+(i===activeLayer?" active":"")));
    if(layers.length>1)row.append(button("×",()=>{layers.splice(i,1);activeLayer=0;layerEditor();}));
    $("layers").append(row);
  });
  const current=layer();
  txt("stepAdvice",current.steps.some(s=>s.name==="illumination_correction")?"Use a field width larger than a cell. Clipped highlights cannot be recovered.":current.steps.length?"Steps run from top to bottom. Raw data is preserved.":"Choose a recipe or add an operation below.");
  $("name").value=current.name; $("scope").value=current.scope;
  options($("channel"),field().channels.map((c,i)=>[i,c]),current.channel);
  if(!field().channels[current.channel]) $("channel").selectedIndex=-1;
  $("steps").replaceChildren();
  current.steps.forEach((step,i)=>{
    const panel=elt("div",null,"step"),row=elt("div",null,"row"),args=elt("div");
    const move=offset=>{const target=i+offset;if(target>=0&&target<current.steps.length){
      current.steps.splice(i,1);current.steps.splice(target,0,step);layerEditor();changePreview();
    }};
    row.append(elt("span",operationNames[step.name]||label(step.name)),button("↑",()=>move(-1)),button("↓",()=>move(1)),button("×",()=>{current.steps.splice(i,1);layerEditor();changePreview();}));
    parameters(args,step.params,step.name);panel.append(row,elt("small",operationHelp[step.name],"guidance"),args);$("steps").append(panel);
  });
  methodEditor();
}
$("field").onchange=fieldChanged;
for(const [id,names] of Object.entries({
  even:["illumination_correction","normalize"],adaptive:["normalize","equalize_adapthist"],
  smooth:["normalize","gaussian"],resetSteps:[]
})){
  $(id).onclick=safe(async()=>{
    if(layer().steps.length && !confirm("Replace the current layer’s preprocessing steps? Saved presets and runs will remain unchanged."))return;
    layer().steps=names.map(name=>({name,params:structuredClone(state.operations[name])}));
    layerEditor();await preview($("live").checked && !$("predict").disabled);
  });
}
$("addLayer").onclick=newLayer;
$("selectAvailableCandidates").onclick=safe(selectAvailableCandidates);
$("add").onclick=()=>{const name=$("operation").value;layer().steps.push({name,params:structuredClone(state.operations[name])});layerEditor();changePreview();};
$("channel").onchange=()=>{layer().channel=Number($("channel").value);changePreview();};
$("scope").onchange=()=>{layer().scope=$("scope").value;changePreview();};
$("name").oninput=()=>{layer().name=$("name").value;$("layers").children[activeLayer].firstChild.textContent=layer().name;};
$("method").onchange=()=>{
  layer().method=$("method").value; layer().params=structuredClone(state.methods[layer().method]||{});methodEditor();changePreview();
};
$("frame").oninput=()=>{txt("frameValue",$("frame").value+" / "+$("frame").max);changePreview();};
$("z").onchange=$("frames").oninput=changePreview;
$("load").onclick=safe(async()=>{if(!$("preset").value)return;layers=await post("load_recipe",{name:$("preset").value});activeLayer=0;layerEditor();changePreview();});
$("save").onclick=()=>$("saveDialog").showModal();
$("saveDialog").onclose=safe(async()=>{
  if($("saveDialog").returnValue!=="save")return;
  const name=$("recipeName").value;await post("save_recipe",{name,layers});await refresh();$("preset").value=name;
});
function selection(){
  const s=$("frames").value.trim(),z=$("z").value;
  let frames=null;
  if(s){
    if(!/^\d+(?::\d+(?::\d+)?)?$/.test(s))throw Error("Use a frame number or start:stop:step.");
    const [start,end=start+1,step=1]=s.split(":").map(Number);
    if(!step||start>=end||end>field().shape[0])throw Error("Check the frame range and positive step.");
    frames=Array.from({length:Math.ceil((end-start)/step)},(_,i)=>start+i*step);
  }
  return {frames,z:isNaN(Number(z))?z:Number(z)};
}
async function preview(predict){
  invalidate();
  const data=await job("preview",{id:field().id,layer:layer(),frame:Number($("frame").value),predict,...selection()});
  lastPreview=data;cutoffRanges(data.processed);previewImages();
}
$("preview").onclick=safe(()=>preview(false));
$("predict").onclick=safe(()=>preview(true));
async function runSelected(edit){
  if(layers.some(l=>l.method==="import")&&selected.size!==1)throw Error("Select one image acquisition to pair with the label TIFF.");
  const configured=layers.map(l=>({...l,channel_name:field().channels[l.channel]}));
  const runPayload={ids:[...selected],layers:configured,...selection(),profile:window.cvAnalysis.segmentationProfile()};
  const prepared=window.cvAnalysis.preparedCandidates(runPayload);
  const names=await job("run",{...runPayload,prepared});
  await refresh();picked.clear();names.forEach(name=>picked.add(name));runs();show("review");
  if(edit && names.length)await openEditor(names[0]);
}
$("run").onclick=safe(()=>runSelected(false));
$("runEdit").onclick=safe(()=>runSelected(true));
$("fill").onchange=$("contours").onchange=previewImages;

const colors=["#0e7490","#df6736","#7462c8","#0e9679"];
const errorColors=[[0,0,0],[77,213,173],[248,177,68],[242,98,124],[110,155,255],[200,121,233],[234,234,245]];
const decode=s=>Uint8Array.from(atob(s),c=>c.charCodeAt(0));
function draw(canvas,image,mask,errors=false,fill=false,outline=true) {
  const {width:w,height:h}=image;
  canvas.width=w;canvas.height=h;
  const ctx=canvas.getContext("2d"),data=ctx.createImageData(w,h),pixels=decode(image.data);
  if(image.rgba){
    data.data.set(pixels);
    ctx.putImageData(data,0,0);
    return;
  }
  const marks=mask&&new Uint32Array(decode(mask).buffer);
  for(let i=0;i<pixels.length;i++){
    const v=pixels[i],id=marks?.[i],j=i*4;
    if(errors&&id)data.data.set(errorColors[id],j);
    else if(id&&outline&&(i%w===0||i%w===w-1||[i-1,i+1,i-w,i+w].some(k=>marks[k]!==id)))data.data.set([255,151,88],j);
    else if(id&&fill)data.data.set([.6*v+102,.6*v+60,.6*v+35],j);
    else data.data.fill(v,j,j+3);
    data.data[j+3]=255;
  }
  ctx.putImageData(data,0,0);
}
function views(parent,series) {
  parent.replaceChildren();
  const slider=parent.closest("section").querySelector(".zoom");
  const canvases=series.map(([title,image,mask,errors,fill,outline])=>{
    const fig=elt("figure"),base=elt("canvas"),out=elt("canvas");
    draw(base,image,mask,errors,fill,outline);out.width=base.width;out.height=base.height;
    fig.append(elt("figcaption",title),out);parent.append(fig);return [base,out];
  });
  let [x,y]=parent.viewCentre||[.5,.5];
  function paint(){
    const z=Number(slider.value);
    x=Math.max(.5/z,Math.min(1-.5/z,x));y=Math.max(.5/z,Math.min(1-.5/z,y));
    parent.viewCentre=[x,y];
    for(const [base,out] of canvases){
      const w=base.width,h=base.height,ctx=out.getContext("2d");ctx.imageSmoothingEnabled=false;
      ctx.drawImage(base,(x-.5/z)*w,(y-.5/z)*h,w/z,h/z,0,0,w,h);
    }
  }
  for(const [,out] of canvases){
    out.onpointerdown=e=>out.setPointerCapture(e.pointerId);
    out.onpointermove=e=>{
      if(!out.hasPointerCapture(e.pointerId))return;
      x-=e.movementX/out.clientWidth/slider.value;y-=e.movementY/out.clientHeight/slider.value;paint();
    };
  }
  slider.oninput=paint;paint();
}
function chart(parent,title,rows,keys,xkey) {
  const c=elt("canvas",null,"plot"); c.width=800;c.height=300;
  const ctx=c.getContext("2d");
  const series=keys.map(k=>rows.filter(r=>Number.isFinite(r[k])));
  const max=series.reduce((m,s,i)=>s.reduce((b,r)=>Math.max(b,r[keys[i]]),m),0);
  const min=series.reduce((m,s,i)=>s.reduce((b,r)=>Math.min(b,r[keys[i]]),m),0);
  parent.replaceChildren(elt("strong",title));
  if(!rows.length||!series.some(a=>a.length)){parent.append(elt("p","No measurements yet."));return;}
  ctx.font="18px sans-serif";
  const low=rows[0][xkey],high=rows.at(-1)[xkey];
  for(let i=0;i<=4;i++){
    ctx.fillStyle="#62758a";ctx.fillText((min+(max-min)*(4-i)/4).toPrecision(3),5,52+48*i);
    ctx.fillStyle="#e6edf4";ctx.fillRect(100,45+48*i,675,1);
  }
  ctx.fillStyle="#516579";ctx.fillText(low,100,270);ctx.fillText(high,731,270);ctx.fillText(label(xkey),380,270);
  series.forEach((points,i)=>{
    if(!points.length)return;
    ctx.strokeStyle=ctx.fillStyle=colors[i];ctx.lineWidth=3;ctx.beginPath();
    ctx.fillText(label(keys[i]),100+190*i,25);
    let previous;
    for(const r of rows){
      if(!Number.isFinite(r[keys[i]])){previous=undefined;continue;}
      const x=100+675*(r[xkey]-low)/Math.max(1,high-low),y=237-192*(r[keys[i]]-min)/(max-min||1);
      if(previous===undefined||(xkey==="source_frame"&&r[xkey]-previous>1))ctx.moveTo(x,y);else ctx.lineTo(x,y);
      ctx.fillRect(x-3,y-3,6,6);previous=r[xkey];
    }
    ctx.stroke();
  });
  c.setAttribute("aria-label",title);parent.append(c);
}
function previewImages(){
  if(!lastPreview)return;
  const {raw,processed,masks,stats,objects}=lastPreview;
  views($("images"),[["Original",raw],["Processed",processed,masks,false,$("fill").checked,$("contours").checked]]);
  $("histograms").replaceChildren();
  for(const image of [raw,processed]){
    const box=elt("div");$("histograms").append(box);
    chart(box,"Range "+fmt(image.low)+" – "+fmt(image.high),image.histogram.map((pixels,bin)=>({pixels,bin})),["pixels"],"bin");
  }
  if(stats){
    txt("stats",stats.count+" objects · "+(stats.coverage*100).toFixed(1)+"% coverage · "+stats.border_count+" at edge");
    const d=elt("details"),box=elt("div",null,"scroll");
    d.append(elt("summary","Object measurements"),elt("p","Intensities use the original channel. Areas are in px². Lengths and zero-based centroid coordinates are in pixels."),box);
    if(objects.length) {
      d.ontoggle=()=>{if(d.open && !box.childElementCount)grid(box,objects);};
    } else box.append(elt("p","No objects detected. Check the channel, polarity and minimum area."));
    $("stats").append(d);
  }
}
function historyPlots(rows){
  chart($("loss"),"Loss at measured epochs",rows,["train_loss","validation_loss"],"epoch");
  chart($("rate"),"Schedule",rows,["learning_rate"],"epoch");
}
async function qc(name){
  const rows=await post("qc",{name}),panel=$("quality");
  panel.hidden=false;panel.replaceChildren(elt("h2","Starting masks · "+name));
  for(const l of new Set(rows.map(r=>r.layer))){
    const box=elt("div",null,"pair");panel.append(box);
    for(const key of ["count","mean_area","mean_diameter","coverage","border_count"]){
      const plot=elt("div");box.append(plot);chart(plot,l+" · "+label(key),rows.filter(r=>r.layer===l),[key],"frame");
    }
  }
  const box=elt("div",null,"scroll");panel.append(box);grid(box,rows);
  panel.scrollIntoView({behavior:reduced.matches?"instant":"smooth"});
}
async function openEditor(name,action="edit"){
  if(busy)throw Error("Wait until processing is complete.");
  const destination=await post(action,{name});
  const controls=Object.fromEntries(["field","frame","frames","z","search","filter","groupBy","seed"].map(id=>[id,$(id).value]));
  sessionStorage.setItem("reviewState",JSON.stringify({
    workstation:document.querySelector("nav button.active")?.dataset.stage,workspace:state.workspace,selected:[...selected],picked:[...picked],layers,activeLayer,
    focus,controls,filters:[...groupFilters]
  }));
  location.href=destination.url+"#studio";
}
$("approvedRuns").onclick=()=>{
  picked.clear();
  const seen=new Set();
  for(const r of state.runs){
    if(r.approved && !seen.has(r.source_id)){
      picked.add(r.name);seen.add(r.source_id);
    }
  }
  runs();message(picked.size+" fields selected. Check the chosen runs and mask layer before training.");
};
function runs() {
  txt("reviewCount",state.runs.length||"");
  const older=state.projects||[];
  $("oldProjects").hidden=!older.length;
  $("oldProjects").replaceChildren(elt("h2","Existing editor projects"),...older.map(name=>button(name,()=>openEditor(name,"open_project"))));
  table($("runs"),["","Field","Method","Layers","Approved","Created",""],state.runs.map(r=>{
    const controls=elt("div",null,"row");
    controls.append(button("Quality",()=>qc(r.name)),button("Review masks",()=>openEditor(r.name),"primary"),button("Review tracks",()=>window.cvAnalysis.open(r.name)));
    return [check(picked,r.name,assignments),r.source_path||r.name,methods[r.model]||r.model,r.layers.join(", "),r.approved+" / "+r.total,new Date(r.created).toLocaleString(),controls];
  }));
  if(!state.runs.length){
    $("runs").replaceChildren(elt("h2","Start a mask project"),
      elt("p","Select a field in Experiment. You can segment it, annotate it from scratch or pair it with a TIFF of existing labels."),
      button("Choose a field",()=>show("fields"),"primary"));
  }
  assignments();
}
function assignments(){
  const rows=state.runs.filter(r=>picked.has(r.name)),key=$("groupBy").value;
  const common=(rows[0]?.layers || []).flatMap((name,i)=>rows.every(r=>r.layers[i]===name)?[[i,name]]:[]);
  options($("layerIndex"),common);
  txt("approved",rows.length+" selected runs · "+rows.reduce((n,r)=>n+r.approved,0)+" approved across all layers.");
  $("toTrain").disabled=!rows.length;
  $("curate").disabled=!common.length || !rows.some(r=>r.approved);
  $("assignments").replaceChildren();
  if(key==="frame")$("assignments").append(elt("p","Adjacent frames may leak across splits. Use donor or fov instead."));
  const groups=new Set(rows.map(r=>key==="fov"?r.source_id:key==="file"?r.source_path:r.groups?.[key]).filter(Boolean));
  for(const g of groups){
    const field=elt("label",g),select=elt("select");select.dataset.group=g;
    options(select,["auto","train","validation","test"]);field.append(select);$("assignments").append(field);
  }
}
$("groupBy").oninput=assignments;
$("curate").onclick=safe(async()=>{
  if (!$("layerIndex").value) throw Error("Select runs with the same mask layer name and order.");
  if($("groupBy").value==="frame"&&!confirm("Adjacent frames may leak across splits. Proceed with frame splitting?"))return;
  const pairs=[...$("assignments").querySelectorAll("select")].filter(e=>e.value!=="auto").map(e=>[e.dataset.group,e.value]);
  const dataset=$("datasetName").value;
  await job("curate",{dataset,group:$("groupBy").value,projects:[...picked],layer:Number($("layerIndex").value),
    seed:Number($("seed").value),assignments:pairs.length?Object.fromEntries(pairs):null});
  await refresh();$("dataset").value=$("evalData").value=dataset;await membership();modelLists();
});
async function membership(){
  const dataset=$("dataset").value;
  const row=state.datasets.find(d=>d.name===dataset);
  options($("past"),row?.models||[]);
  $("trainApply").disabled=$("showHistory").disabled=!row?.models.length;
  txt("counts","");txt("members","");txt("saved","");historyPlots([]);
  if(row){
    grid($("counts"),[row.counts]);
    const data=await post("manifest",{dataset});
    if(dataset===$("dataset").value)grid($("members"),data.records,["group","source_id","frame","mask_name","status","split"]);
  }
}
function modelLists(){
  const d=state.datasets.find(d=>d.name===$("evalData").value);
  $("remaining").disabled=$("adopt").disabled=!d?.models.length;
  $("showReport").disabled=!d?.reports.length;
  options($("evalModel"),d?.models||[]);options($("reports"),d?.reports||[]);
  for(const key of ["metrics","comparison","byGroup","example"])$(key).replaceChildren();
  report=comparison=null;
}
$("dataset").onchange=safe(membership);
$("evalData").onchange=modelLists;
$("reports").onchange=()=>{report=comparison=null;for(const key of ["metrics","comparison","byGroup","example"])$(key).replaceChildren();};
function historyResult(result) {
  historyPlots(result.history);txt("saved","Weights · "+result.weights+" · History and plots in the model folder.");
}
$("showHistory").onclick=safe(async()=>historyResult(await post("history",{dataset:$("dataset").value,model:$("past").value})));
$("trainButton").onclick=safe(async()=>{
  const dataset=$("dataset").value,model=$("modelName").value;
  if(!dataset)throw Error("Create a reviewed dataset first.");
  historyPlots([]);
  const result=await job("train",{dataset,model,options:trainOptions});
  await refresh();$("past").value=model;$("evalData").value=dataset;modelLists();$("evalModel").value=model;
  $("base").value=result.base_model;historyResult(result);
});
const reportId=()=>({dataset:$("evalData").value,report:$("reports").value});
async function getReport(){
  report=await post("report",reportId());
  grid($("metrics"),report.summary);
  $("metrics").append(elt("p","Reference · "+report.models.original+"  /  Tuned · "+report.models.tuned));
  grid($("byGroup"),report.factors);
  options($("example"),report.frames.flatMap((r,i)=>r.model==="original"?[[i,r.group+" · "+r.source_id+" · T"+r.frame]]:[]));
  await example();
}
async function example(){
  if(!report)return;
  comparison=await post("compare",{...reportId(),index:Number($("example").value)});showComparison();
}
function showComparison(){
  if(!comparison)return;
  const c=comparison,errors=$("errors").checked;
  views($("comparison"),[["Original image",c.raw],["Approved reference",c.raw,c.reference],
    ["Original model",c.raw,errors?c.errors.original:c.predictions.original,errors],
    ["Fine-tuned model",c.raw,errors?c.errors.tuned:c.predictions.tuned,errors]]);
  $("legend").replaceChildren();
  if(errors){
    $("legend").append(elt("p","IoU threshold "+report.iou_thresholds[0]));
    ["Matched","Missed","False positive","Merge","Split","Boundary"].forEach((v,i)=>{
      const b=elt("b",v);b.style.color="rgb("+errorColors[i+1]+")";$("legend").append(b);
    });
  }
}
$("errors").onchange=showComparison;
$("example").onchange=safe(example);
$("showReport").onclick=safe(getReport);
$("evaluateButton").onclick=safe(async()=>{
  const dataset=$("evalData").value,model=$("evalModel").value,name=$("reportName").value;
  if(!model)throw Error("Choose a trained model first.");
  await job("evaluate",{dataset,model,base:$("base").value,device:$("device").value,report:name});
  await refresh();$("reports").value=name;await getReport();
});
async function applyModel(remaining,fromTrain=false){
  const dataset=$(fromTrain?"dataset":"evalData").value,model=$(fromTrain?"past":"evalModel").value;
  if(!model)throw Error("Choose a completed model first.");
  const data=await job("adopt",{dataset,model});
  if(!fromTrain && report && report.models.tuned!==data.weights)throw Error("Choose the model shown in this comparison or clear the report.");
  const recipe=data.inference;
  if(!recipe && remaining)throw Error("No shared training recipe. Select fields and set the input channel and preprocessing in Process before applying this model.");
  const maskInputs=new Set(state.runs.flatMap(r=>r.mask_inputs||[]));
  const candidates=state.records.filter(r=>remaining?status(r)==="Unprocessed"&&!maskInputs.has(r.id):selected.has(r.id)&&!r.error);
  if(!candidates.length)throw Error(remaining?"No unprocessed fields remain. Select fields explicitly to create another run.":"Select fields in Experiment first.");
  if(recipe){
    const channel=candidates[0].channels.indexOf(recipe.channel_name);
    if(channel<0||candidates.some(r=>r.channels[channel]!==recipe.channel_name ||
         (typeof recipe.z==="number"?r.shape[2]<=recipe.z:r.shape[2]===1))){
      throw Error("The fields do not share the training channel and Z layout. Select compatible fields and choose Use tuned model on selection.");
    }
    if(layers.length&&!confirm("Restore the training channel and recipe for "+candidates.length+" fields? This replaces the unsaved Process settings. Saved runs are preserved."))return;
    layers=[{name:recipe.name,channel,scope:recipe.scope,steps:recipe.steps,method:"cellpose",params:{}}];
    activeLayer=0;$("frames").value="";$("frame").value=0;
  }else if(!confirm("No shared recipe is stored. Use the current Process settings and check them before running?"))return;
  selected.clear();candidates.forEach(r=>selected.add(r.id));catalogue();
  show("process");
  if(recipe)$("z").value=String(recipe.z);
  layer().method="cellpose";
  layer().params={...state.methods.cellpose,model:data.weights,normalize:data.normalize};
  layerEditor();
  message(model+" selected for "+selected.size+" fields. Check the preview, then run to create new masks.");
}
$("adopt").onclick=safe(()=>applyModel(false));
$("remaining").onclick=safe(()=>applyModel(true));
$("trainApply").onclick=safe(()=>applyModel(true,true));

async function refresh(){
  state=await post("catalogue");
  for(const id of selected)if(!state.records.some(r=>r.id===id&&!r.error))selected.delete(id);
  txt("source",state.root.split(/[\\/]/).at(-1));txt("folder",state.root+"   ·   Output in "+state.workspace);
  $("levels").value=state.levels.join(", ");$("sequence").checked=state.sequences;
  $("axes").value=typeof state.axes==="string"?state.axes:"";
  filterOperations();
  options($("method"),Object.entries(methods).map(([key,name])=>[key,name+(state.backends[key]?.available===false?" · unavailable":"")]));
  modelStatus();variableFilters();
  if(state.nk_demo && $("groupBy").value==="donor")$("groupBy").value="file";
  $("thumbs").classList.toggle("active",thumbnails);
  options($("preset"),state.recipes.length?state.recipes:[["","No saved presets"]]);
  options($("dataset"),state.datasets.map(d=>d.name));options($("evalData"),state.datasets.map(d=>d.name));
  $("groups").replaceChildren(...[...new Set(["fov","file",...state.records.flatMap(r=>Object.keys(r.groups))])].map(k=>new Option(k,k)));
  $("backends").replaceChildren(...Object.entries(state.backends).map(([name,b])=>elt("p",label(name)+" · "+(b.available?b.version:"Install ["+b.extra+"]")+" "+b.models.join(", "))));
  parameters($("trainParams"),trainOptions,"training");
  for(const name of picked)if(!state.runs.some(r=>r.name===name))picked.delete(name);
  details(state.records.find(r=>r.id===focus)||state.records[0]);if(!state.records.length)catalogue();
  runs();modelLists();await membership();
  window.dispatchEvent(new CustomEvent("cv-catalogue"));
  message("Ready · "+state.records.length+" fields · "+state.runs.length+" saved runs");
}
$("refresh").onclick=safe(refresh);
window.addEventListener("pageshow",safe(async()=>{
  const saved=JSON.parse(sessionStorage.getItem("reviewState")||"null");
  if(saved){
    selected.clear();picked.clear();
    saved.selected.forEach(x=>selected.add(x));saved.picked.forEach(x=>picked.add(x));
    layers=saved.layers;activeLayer=saved.activeLayer;
    sessionStorage.removeItem("reviewState");
    focus=saved.focus;
    for(const [key,value] of saved.filters||[])groupFilters.set(key,value);
    for(const [key,value] of Object.entries(saved.controls||{}))if($(key))$(key).value=value;
  }
  await refresh();
  if(saved?.workspace===state.workspace){
    options($("field"),state.records.filter(r=>selected.has(r.id)).map(r=>[r.id,fieldName(r)]),saved.controls?.field);
    if(field() && layers.length){
      fieldChanged();
      for(const id of ["frame","z"])if(saved.controls?.[id]!=null)$(id).value=saved.controls[id];
    }
    show("review");
    if(saved.workstation)await window.cvAnalysis.resume();
  } else show("fields");
}));
