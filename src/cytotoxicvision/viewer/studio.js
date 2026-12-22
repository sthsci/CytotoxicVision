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
let state, focus, busy = false, activeLayer = 0, layers = [], lastPreview, comparison, report, thumbnails = false;
let sort = "path", direction = 1;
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
const ranges={gamma:[.1,4,.05],clip_limit:[.001,1,.001],sigma:[0,10,.05],radius:[1,100,1],
  flow_threshold:[0,1,.01],cellprob_threshold:[-6,6,.1],prob_thresh:[0,1,.01],nms_thresh:[0,1,.01],
  min_size:[1,500,1],min_distance:[1,50,1]};
function parameters(parent, params) {
  parent.replaceChildren();
  for (const [key,value] of Object.entries(params)) {
    const field=elt("label",label(key));
    const input=elt(key==="device"?"select":"input");
    if (key==="device") options(input,["auto","cpu","cuda","mps"],value);
    else if(typeof value==="boolean"){
      input.type="checkbox"; input.checked=value; field.className="inline";
    } else {
      input.type=typeof value==="number" && key!=="threshold" ? "number":"text";
      input.step="any"; input.value=value;
      if (key==="model" || key==="base_model") {
        const list=elt("datalist"); list.id=key+"Choices";
        const backend=key==="model"?$("method").value:"cellpose";
        for (const model of state.backends[backend]?.models || []) list.append(new Option(model,model));
        input.setAttribute("list",list.id); field.append(list);
      }
    }
    input.oninput=()=>{
      const val=input.value;
      params[key]=input.type==="checkbox"?input.checked:input.type==="number" || (key==="threshold" && val!=="otsu")?input.valueAsNumber || Number(val):val;
      if (parent.id!=="trainParams") invalidate();
    };
    field.append(input);
    if (key in ranges && input.type==="number") {
      const slider=elt("input");
      slider.type="range";slider.setAttribute("aria-label",label(key)+" slider");
      [slider.min,slider.max,slider.step]=ranges[key];slider.value=value;
      slider.oninput=()=>{input.value=slider.value;input.oninput();};
      input.addEventListener("input",()=>{slider.value=input.value;});
      field.append(slider);
    }
    parent.append(field);
  }
}

async function job(action, payload) {
  if (busy) throw Error("A job is running.");
  busy=true;
  const bar=document.querySelector("progress");
  bar.hidden=$("cancel").hidden=false; bar.removeAttribute("value");
  message("Starting "+action+"…");
  try {
    await post(action,payload);
    for (;;) {
      const s=await post("status");
      if (s.error) throw Error(s.error);
      if (!s.busy) { message("Completed "+action+"."); return s.result; }
      const p=s.progress || {};
      if (p.epoch) {
        message("Epoch "+p.epoch+" · Training loss "+fmt(p.train_loss)+" · Validation loss "+fmt(p.validation_loss));
        historyPlots(s.history); bar.max=payload.options.epochs; bar.value=p.epoch;
      } else if(p.total) {
        bar.max=p.total; bar.value=p.completed;
        message((p.stage || p.model || action)+" · "+p.completed+" / "+p.total);
      }
      await new Promise(done=>setTimeout(done,350));
    }
  } finally {
    busy=false; bar.hidden=$("cancel").hidden=true;
  }
}
$("cancel").onclick=safe(async()=>{await post("cancel");message("Stopping at the next safe boundary…");});
window.addEventListener("beforeunload",e=>{if(busy){e.preventDefault();e.returnValue="";}});
function show(page) {
  if(page==="process"){
    if(!selected.size) throw Error("Select one or more readable fields first.");
    const rows=state.records.filter(r=>selected.has(r.id));
    options($("field"),rows.map(r=>[r.id,fieldName(r)]));
    txt("selection",rows.length+" selected · Use the same layers on every selected field.");
    fieldChanged();
  }
  if(page==="train") assignments();
  document.querySelectorAll("section").forEach(s=>s.hidden=s.id!==page);
  document.querySelectorAll("nav button").forEach(b=>b.classList.toggle("active",b.dataset.page===page));
}
document.querySelectorAll("nav button").forEach(b=>b.onclick=safe(()=>show(b.dataset.page)));
for (const [id,page] of Object.entries({toProcess:"process",toTrain:"train",toCompare:"evaluate"}))
  $(id).onclick=safe(()=>show(page));

function fieldName(r){return r.path+" · "+(Number(r.series||0)+1);}
function status(r){
  const run=state.runs.find(x=>x.source_id===r.id);
  return r.error?"Errors":!run?"Unprocessed":run.approved===run.total?"Reviewed":"Segmented";
}
function visible() {
  const query=$("search").value.toLowerCase(), filter=$("filter").value;
  const key=r=>String(r.groups[sort]??r[sort]??"");
  return state.records.filter(r=>(filter==="All fields" || status(r)===filter) &&
    [r.path,...Object.values(r.groups)].join(" ").toLowerCase().includes(query))
    .sort((a,b)=>direction*key(a).localeCompare(key(b),undefined,{numeric:true}));
}
const count=()=>txt("total",selected.size+" selected / "+state.records.length);
function catalogue() {
  count();
  const groups=[...new Set(state.records.flatMap(r=>Object.keys(r.groups)))];
  const rows=visible();
  observe.disconnect();
  const heading=key=>button(label(key)+(sort===key?(direction===1?" ↑":" ↓"):""),()=>{
    direction=sort===key?-direction:1;sort=key;catalogue();
  });
  const body=table($("catalog"),["",heading("path"),...groups.map(heading),"T × C × Z","Y × X","Status"],
    rows.map(r=>{
      const box=check(selected,r.id,count);box.disabled=!!r.error;
      const name=button(fieldName(r),()=>details(r),"link");name.title=r.path;
      if(thumbnails&&!r.error){
        const c=elt("canvas");name.prepend(c,elt("br"));observe.observe(c);c.dataset.id=r.id;
      }
      return [box,name,...groups.map(k=>r.groups[k]),r.shape.slice(0,3).join(" × "),r.shape.slice(3).join(" × "),elt("span",status(r),"badge "+status(r))];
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
  focus=r?.id; $("details").replaceChildren(); $("groupEditor").replaceChildren();
  txt("meta",r?JSON.stringify(r,null,2):"");
  if(!r) return;
  $("details").append(elt("strong",fieldName(r)),elt("p",r.error || r.channels.join(" · ")));
  if(!r.error) {const c=elt("canvas");$("details").append(c);thumb(c,r.id);}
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
function invalidate(){ lastPreview=null; $("images").replaceChildren(elt("p","Preview to see this configuration."));$("histograms").replaceChildren();txt("stats",""); }
function newLayer(){
  const channel=Math.min(layers.length,field().shape[1]-1);
  layers.push({name:"Layer "+(layers.length+1),channel,method:"watershed",scope:"frame",steps:[],params:structuredClone(state.methods.watershed)});
  activeLayer=layers.length-1;layerEditor();
}
function fieldChanged(){
  const [n,c,z]=field().shape;
  $("frame").max=n-1;txt("frameValue",$("frame").value+" / "+(n-1));
  const planes=Array.from({length:z},(_,i)=>[i,"Plane "+i]);
  if(z>1) planes.push(["max","Maximum"],["mean","Mean"]);
  options($("z"),planes);
  if(!layers.length) newLayer();else layerEditor();
}
function methodEditor(){
  const m=layer().method, info=state.backends[m];
  $("method").value=m;
  parameters($("params"),layer().params);
  txt("advice",!info?"Creates empty masks for manual annotation.":!info.available?
    "Install cytotoxicvision["+info.extra+"] in this Python environment.":m==="watershed"?"Threshold accepts otsu or an intensity value.":"Use a built-in model or a trusted weights path.");
}
function layerEditor(){
  invalidate();
  $("layers").replaceChildren();
  layers.forEach((l,i)=>{
    const row=elt("div",null,"row");
    row.append(button(l.name,()=>{activeLayer=i;layerEditor();},"flex"+(i===activeLayer?" active":"")));
    if(layers.length>1)row.append(button("×",()=>{layers.splice(i,1);activeLayer=0;layerEditor();}));
    $("layers").append(row);
  });
  const current=layer();
  $("name").value=current.name; $("scope").value=current.scope;
  options($("channel"),field().channels.map((c,i)=>[i,c]),current.channel);
  if(!field().channels[current.channel]) $("channel").selectedIndex=-1;
  $("steps").replaceChildren();
  current.steps.forEach((step,i)=>{
    const panel=elt("div",null,"step"),row=elt("div",null,"row"),args=elt("div");
    const move=offset=>{const target=i+offset;if(target>=0&&target<current.steps.length){
      current.steps.splice(i,1);current.steps.splice(target,0,step);layerEditor();
    }};
    row.append(elt("span",label(step.name)),button("↑",()=>move(-1)),button("↓",()=>move(1)),button("×",()=>{current.steps.splice(i,1);layerEditor();}));
    parameters(args,step.params);panel.append(row,args);$("steps").append(panel);
  });
  methodEditor();
}
$("field").onchange=fieldChanged;
$("addLayer").onclick=newLayer;
$("add").onclick=()=>{const name=$("operation").value;layer().steps.push({name,params:structuredClone(state.operations[name])});layerEditor();};
$("channel").onchange=()=>{layer().channel=Number($("channel").value);invalidate();};
$("scope").onchange=()=>{layer().scope=$("scope").value;invalidate();};
$("name").oninput=()=>{layer().name=$("name").value;$("layers").children[activeLayer].firstChild.textContent=layer().name;};
$("method").onchange=()=>{
  layer().method=$("method").value; layer().params=structuredClone(state.methods[layer().method]||{});methodEditor();invalidate();
};
$("frame").oninput=()=>{txt("frameValue",$("frame").value+" / "+$("frame").max);invalidate();};
$("z").onchange=$("frames").oninput=invalidate;
$("load").onclick=safe(async()=>{if(!$("preset").value)return;layers=await post("load_recipe",{name:$("preset").value});activeLayer=0;layerEditor();});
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
for(const id of ["preview","predict"]) $(id).onclick=safe(async()=>{
  invalidate();
  const data=await job("preview",{id:field().id,layer:layer(),frame:Number($("frame").value),predict:id==="predict",...selection()});
  lastPreview=data;previewImages();
});
$("run").onclick=safe(async()=>{
  const configured=layers.map(l=>({...l,channel_name:field().channels[l.channel]}));
  const names=await job("run",{ids:[...selected],layers:configured,...selection()});
  await refresh();picked.clear();names.forEach(name=>picked.add(name));runs();show("review");
});
$("contours").onchange=previewImages;

const colors=["#0e7490","#df6736","#7462c8","#0e9679"];
const errorColors=[[0,0,0],[77,213,173],[248,177,68],[242,98,124],[110,155,255],[200,121,233],[234,234,245]];
const decode=s=>Uint8Array.from(atob(s),c=>c.charCodeAt(0));
function draw(canvas,image,mask,errors=false) {
  const {width:w,height:h}=image;
  canvas.width=w;canvas.height=h;
  const ctx=canvas.getContext("2d"),data=ctx.createImageData(w,h),pixels=decode(image.data);
  const marks=mask&&new Uint32Array(decode(mask).buffer);
  for(let i=0;i<pixels.length;i++){
    const v=pixels[i],id=marks?.[i],j=i*4;
    if(errors&&id)data.data.set(errorColors[id],j);
    else if(id&&(i%w===0||i%w===w-1||[i-1,i+1,i-w,i+w].some(k=>marks[k]!==id)))data.data.set([255,151,88],j);
    else data.data.fill(v,j,j+3);
    data.data[j+3]=255;
  }
  ctx.putImageData(data,0,0);
}
function views(parent,series) {
  parent.replaceChildren();
  const slider=parent.closest("section").querySelector(".zoom");
  const canvases=series.map(([title,image,mask,errors])=>{
    const fig=elt("figure"),base=elt("canvas"),out=elt("canvas");
    draw(base,image,mask,errors);out.width=base.width;out.height=base.height;
    fig.append(elt("figcaption",title),out);parent.append(fig);return [base,out];
  });
  let x=.5,y=.5;
  function paint(){
    const z=Number(slider.value);
    x=Math.max(.5/z,Math.min(1-.5/z,x));y=Math.max(.5/z,Math.min(1-.5/z,y));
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
  parent.replaceChildren(elt("strong",title));
  if(!rows.length||!series.some(a=>a.length)){parent.append(elt("p","No measurements yet."));return;}
  ctx.font="18px sans-serif";
  const low=rows[0][xkey],high=rows.at(-1)[xkey];
  for(let i=0;i<=4;i++){
    ctx.fillStyle="#62758a";ctx.fillText((max*(4-i)/4).toPrecision(3),5,52+48*i);
    ctx.fillStyle="#e6edf4";ctx.fillRect(100,45+48*i,675,1);
  }
  ctx.fillStyle="#516579";ctx.fillText(low,100,270);ctx.fillText(high,731,270);ctx.fillText(label(xkey),380,270);
  series.forEach((points,i)=>{
    if(!points.length)return;
    ctx.strokeStyle=ctx.fillStyle=colors[i];ctx.lineWidth=3;ctx.beginPath();
    ctx.fillText(label(keys[i]),100+190*i,25);
    for(const r of points){
      const x=100+675*(r[xkey]-low)/Math.max(1,high-low),y=237-192*r[keys[i]]/(max||1);
      ctx.lineTo(x,y);ctx.fillRect(x-3,y-3,6,6);
    }
    ctx.stroke();
  });
  c.setAttribute("aria-label",title);parent.append(c);
}
function previewImages(){
  if(!lastPreview)return;
  const {raw,processed,masks,stats,objects}=lastPreview;
  views($("images"),[["Original",raw],["Processed",processed,$("contours").checked?masks:null]]);
  $("histograms").replaceChildren();
  for(const image of [raw,processed]){
    const box=elt("div");$("histograms").append(box);
    chart(box,"Range "+fmt(image.low)+" – "+fmt(image.high),image.histogram.map((pixels,bin)=>({pixels,bin})),["pixels"],"bin");
  }
  if(stats){
    txt("stats",stats.count+" objects · "+(stats.coverage*100).toFixed(1)+"% coverage · "+stats.border_count+" at edge");
    const d=elt("details"),box=elt("div",null,"scroll");d.append(elt("summary","Object measurements"),box);grid(box,objects);$("stats").append(d);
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
  panel.scrollIntoView({behavior:"smooth"});
}
function runs() {
  table($("runs"),["","Field","Model","Layers","Approved","Created",""],state.runs.map(r=>{
    const controls=elt("div",null,"row");
    controls.append(button("Quality",()=>qc(r.name)),button("Edit masks",async()=>{
      if(busy)throw Error("Wait until processing is complete.");
      sessionStorage.setItem("reviewState",JSON.stringify({selected:[...selected],picked:[...picked],layers,activeLayer}));
      location.href=(await post("edit",{name:r.name})).url+"#studio";
    },"primary"));
    return [check(picked,r.name,assignments),r.source_path,r.model,r.layers.join(", "),r.approved+" / "+r.total,new Date(r.created).toLocaleString(),controls];
  }));
  if(!state.runs.length)$("runs").append(elt("p","Run a segmentation or choose manual masks under Process to begin."));
  assignments();
}
function assignments(){
  const rows=state.runs.filter(r=>picked.has(r.name)),key=$("groupBy").value;
  const common=(rows[0]?.layers || []).flatMap((name,i)=>rows.every(r=>r.layers[i]===name)?[[i,name]]:[]);
  options($("layerIndex"),common);
  txt("approved",rows.length+" selected runs · "+rows.reduce((n,r)=>n+r.approved,0)+" approved across all layers.");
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
  txt("counts","");txt("members","");txt("saved","");historyPlots([]);
  if(row){
    grid($("counts"),[row.counts]);
    const data=await post("manifest",{dataset});
    if(dataset===$("dataset").value)grid($("members"),data.records,["group","source_id","frame","mask_name","status","split"]);
  }
}
function modelLists(){
  const d=state.datasets.find(d=>d.name===$("evalData").value);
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
$("adopt").onclick=safe(async()=>{
  const data=await post("history",{dataset:$("evalData").value,model:$("evalModel").value});
  if(report && report.models.tuned!==data.weights)throw Error("Choose the model shown in this comparison or clear the report.");
  show("process");$("method").value="cellpose";$("method").onchange();layer().params.model=data.weights;
  layer().params.normalize=data.normalize;methodEditor();message("Tuned weights selected. Check the input channel and recipe before running.");
});

async function refresh(){
  state=await post("catalogue");
  for(const id of selected)if(!state.records.some(r=>r.id===id&&!r.error))selected.delete(id);
  txt("source",state.root.split(/[\\/]/).at(-1));txt("folder",state.root+"   ·   Output in "+state.workspace);
  $("levels").value=state.levels.join(", ");$("sequence").checked=state.sequences;
  $("axes").value=typeof state.axes==="string"?state.axes:"";
  options($("operation"),Object.keys(state.operations).map(s=>[s,label(s)]));
  options($("method"),[["watershed","Watershed"],["cellpose","Cellpose"],["stardist","StarDist"],["manual","Manual / empty"]]);
  options($("preset"),state.recipes.length?state.recipes:[["","No saved presets"]]);
  options($("dataset"),state.datasets.map(d=>d.name));options($("evalData"),state.datasets.map(d=>d.name));
  $("groups").replaceChildren(...[...new Set(["fov","file",...state.records.flatMap(r=>Object.keys(r.groups))])].map(k=>new Option(k,k)));
  $("backends").replaceChildren(...Object.entries(state.backends).map(([name,b])=>elt("p",label(name)+" · "+(b.available?b.version:"Install ["+b.extra+"]")+" "+b.models.join(", "))));
  parameters($("trainParams"),trainOptions);
  catalogue();details(state.records.find(r=>r.id===focus)||state.records[0]);runs();modelLists();await membership();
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
    $("seed").value="42";$("groupBy").value="donor";
  }
  await refresh();show(saved?"review":"fields");
}));
