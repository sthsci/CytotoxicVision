"use strict";
const $ = id => document.getElementById(id);
const {MaskEditor, encode, decode} = window.SegmentationEditor;
const Display = window.ImagingDisplay;
let COLORS = [];
let DEFAULT_OUTLINES = [];
let NAMES = [];
const maskIndices = () => catalog.channels.map((_, c) => c);
const displayIndices = () => catalog.display_layers.map((_, c) => c);
const isReference = c => catalog.display_layers[c].mask_channel === null;
const defaultLayer = c => Display.defaultLayer(c, isReference(c), DEFAULT_OUTLINES[c]);
let preferences = {videos:{}}, runId, displayActive = 0, preferenceTask = null;
const preferenceQueue = new Map();
let camera = {scale:1,x:0,y:0}, fitMode = true, pan = null, spaceHeld = false, drawRequest = null;
let backgroundPixels = null, backgroundFrame = null, backgroundKey = "";
let masksHidden = false;
let catalog, frameData, channels = [], videoId, position = 0, active = 0, busy = false;
let polygon = [], mergeIds = new Set(), drawing = false, lastPoint;
let drawingPointer = null, freehand = false;
let pendingFrame = null, activeFrame = null, navigationTask = null, prefetchTimer, logRequest = 0;
let playDirection = 0, playbackTimer, playbackGeneration = 0;
const frameCache = new window.ReviewCache(64 * 1024 * 1024, 8), frameRequests = new Map();
const canvas = $("canvas"), ctx = canvas.getContext("2d");
const stage = $("canvas-wrap");
const contourPreview = document.createElementNS("http://www.w3.org/2000/svg", "svg");
contourPreview.id="contour-preview";
contourPreview.setAttribute("aria-hidden", "true");
stage.append(contourPreview);
const video = () => catalog.videos.find(v => v.id === videoId);
const current = () => channels[active];
const anyDirty = () => channels.some(c => c.dirty || c.pending);

for(const help of document.querySelectorAll("[data-controls]")) {
  for(const id of help.dataset.controls.split(" ")) {
    const control=$(id);
    control.setAttribute("aria-describedby",help.id);
    control.title=help.textContent.trim();
  }
}

function message(text, error=false) { $("message").textContent=text; $("message").classList.toggle("error",error); }
function runURL(path, chosen=runId) {
  const prefix=window.location?.pathname;
  if(prefix?.startsWith("/editor/")) path=prefix.slice(0,-1)+path;
  return chosen ? path+(path.includes("?")?"&":"?")+"run="+encodeURIComponent(chosen) : path;
}
async function api(path, body, chosen=runId) {
  const response = await fetch(body===undefined?runURL(path,chosen):runURL(path,null), body === undefined ? {} : {method:"POST",headers:{"Content-Type":"application/json","X-Review-Token":catalog.token},body:JSON.stringify({...body,run:chosen}),keepalive:path==="/api/preferences"});
  const data = await response.json();
  if (!response.ok) { const error=new Error(data.error || "Request failed"); error.status=response.status; throw error; }
  return data;
}
function setBusy(value, navigating=false) {
  busy=value; $("save").disabled=value; $("export").disabled=value;
  document.querySelectorAll("input,select,textarea").forEach(el=>el.disabled=value && !(navigating && ["time","frame-number","video","playback-speed"].includes(el.id)));
  $("brush").disabled=value;
  if(!value&&frameData) syncDisplay();
}
function ready() {
  stopPlayback();
  if (!frameData || busy || masksHidden) return false;
  if (current().pending) throw Error("Retry the pending save before making more changes.");
  if ($("original").checked) throw Error("Switch off ‘Show starting masks’ to edit the current masks.");
  if(!Display.maskAlpha(layerSettings(active),true)&&!Display.maskAlpha(layerSettings(active),false)) throw Error(`${NAMES[active]} masks are hidden. Show its masks and increase mask opacity before editing.`);
  return true;
}
function guarded(action) { try { action(); } catch(error) { message(error.message,true); } }

async function fetchFrame(targetVideo, targetFrame, targetRun=runId) {
  const key=JSON.stringify([targetRun,targetVideo,targetFrame]);
  if(frameRequests.has(key)) return frameRequests.get(key);
  const task=(async()=>{
    const cached=frameCache.get(key);
    const response=await fetch(runURL(`/api/frame?video=${encodeURIComponent(targetVideo)}&frame=${targetFrame}&native=1&bf=1`,targetRun),{
      headers:cached?.etag ? {"If-None-Match":cached.etag} : {}});
    if(response.status===304 && cached) return cached.data;
    const data=await response.json();
    if(!response.ok) throw Error(data.error || "Frame could not be loaded");
    data.raw=Display.decodeImage(data.raw,data.image_encoding?.raw || "u1");
    data.normalized=data.normalized?Display.decodeImage(data.normalized,data.image_encoding?.normalized || "u1"):data.raw;
    if(data.raw.length!==data.width*data.height*data.display_count||data.normalized.length!==data.raw.length) throw Error("Image dimensions do not match the masks.");
    data.channels=data.channels.map(c=>{const original=decode(c.original,4);return {...c,labels:c.labels===null?original:decode(c.labels,4),original};});
    const size=data.raw.byteLength+(data.normalized===data.raw?0:data.normalized.byteLength)+data.channels.reduce((n,c)=>n+c.labels.byteLength+c.original.byteLength,0);
    frameCache.set(key,{data,etag:response.headers.get("ETag")},size);
    return data;
  })();
  frameRequests.set(key,task);
  try{return await task;}finally{frameRequests.delete(key);}
}
function prefetch() {
  clearTimeout(prefetchTimer);
  prefetchTimer=setTimeout(async()=>{
    if(busy||anyDirty()||document.hidden) return;
    const target=video(), frame=target.frames[position+(playDirection||1)];
    if(frame===undefined||frameCache.get(JSON.stringify([runId,target.id,frame]))) return;
    try{await fetchFrame(target.id,frame);}catch{/* A foreground request reports errors. */}
  },100);
}
function showFrame(data, nextVideo, nextPosition, target) {
    const newVideo=!frameData || videoId!==nextVideo;
    videoId=nextVideo; position=nextPosition; frameData=data;
    channels=data.channels.map(c => ({editor:new MaskEditor(data.width,data.height,c.labels),
      original:c.original, originalHash:c.original_hash,revision:c.revision,
      review:{status:c.review.status,objects:{...c.review.objects},notes:c.review.notes || ""},actions:[],dirty:false,pending:null}));
    canvas.width=data.width; canvas.height=data.height; polygon=[]; mergeIds.clear(); drawing=false;
    $("video").value=videoId; $("time").max=target.frames.length-1; $("time").value=position;
    $("time-label").textContent=`Frame ${data.frame}${target.elapsed_s[data.frame] == null ? "" : " · "+(target.elapsed_s[data.frame]/60).toFixed(1)+" min"}`;
    $("time").setAttribute("aria-valuetext",$("time-label").textContent);
    $("frame-number").value=data.frame; $("frame-number").max=target.total_frames-1;
    $("coverage").textContent=`${target.frames.length} of ${target.total_frames} frames available${catalog.sampled_pilot ? " · sampled local pilot" : ""}`;
    $("previous").disabled=position===0; $("next").disabled=position===target.frames.length-1;
    $("original").checked=false; $("history-list").textContent=""; $("export-result").textContent=""; logRequest++;
    if(!data.processed_available) $("image-source").value="raw";
    $("image-source").querySelector('[value="normalized"]').disabled=!data.processed_available;
    selectChannel(active,false); if(newVideo || fitMode) fitImage(); else applyCamera();
    message("Ready. Originals are preserved; save your corrections when finished.");
}
async function loadFrame(nextVideo=videoId, nextPosition=position, force=false, playbackToken=null) {
  if(playbackToken===null) stopPlayback();
  if(busy && !navigationTask) return;
  if(!force && (anyDirty() || drawing || polygon.length)) {
    message("Save or discard your changes, and finish or cancel the drawing, before changing frames.",true);
    $("video").value=videoId; $("time").value=position; $("frame-number").value=frameData.frame; return;
  }
  const target=catalog.videos.find(v=>v.id===nextVideo);
  if(!target || !Number.isInteger(nextPosition)) return;
  nextPosition=Math.max(0,Math.min(nextPosition,target.frames.length-1));
  pendingFrame={video:nextVideo,position:nextPosition,playbackToken};
  $("time").value=nextPosition; $("frame-number").value=target.frames[nextPosition];
  $("previous").disabled=nextPosition===0; $("next").disabled=nextPosition===target.frames.length-1;
  if(navigationTask) return navigationTask;
  navigationTask=(async()=>{
    setBusy(true,true);
    try {
      while(pendingFrame) {
        const wanted=pendingFrame; pendingFrame=null; activeFrame=wanted;
        const meta=catalog.videos.find(v=>v.id===wanted.video), frame=meta.frames[wanted.position];
        message(`Loading frame ${frame}… You can keep moving the slider.`);
        try {
          const data=await fetchFrame(wanted.video,frame);
          if(pendingFrame && (pendingFrame.video!==wanted.video || pendingFrame.position!==wanted.position)) continue;
          if(wanted.playbackToken!==null && wanted.playbackToken!==playbackGeneration) {
            if(pendingFrame) continue;
            message(`Playback paused at frame ${frameData.frame}.`);
            break;
          }
          pendingFrame=null; showFrame(data,wanted.video,wanted.position,meta);
        } catch(error) {if(!pendingFrame) throw error;}
      }
    } catch(error) {message(error.message,true);}
    finally {
      setBusy(false); $("video").value=videoId; $("time").value=position;
      if(frameData) $("frame-number").value=frameData.frame;
      $("previous").disabled=position===0; $("next").disabled=position===video().frames.length-1;
    }
  })();
  try{await navigationTask;}finally{navigationTask=null;pendingFrame=null;activeFrame=null;prefetch();}
}

function stopPlayback() {
  playDirection=0; playbackGeneration++; clearTimeout(playbackTimer);
  $("play-backward").setAttribute("aria-pressed","false");
  $("play-forward").setAttribute("aria-pressed","false");
  $("playback-status").textContent="Paused";
}
function startPlayback(direction) {
  stopPlayback();
  if(!frameData || document.hidden || busy&&!navigationTask) return;
  if(anyDirty() || drawing || polygon.length) {
    message("Save or discard your changes, and finish or cancel the drawing, before playback.",true);return;
  }
  playDirection=direction;
  const generation=playbackGeneration;
  $(direction<0?"play-backward":"play-forward").setAttribute("aria-pressed","true");
  $("playback-status").textContent=direction<0?"Playing backward":"Playing forward";
  async function advance() {
    if(navigationTask) await navigationTask;
    if(generation!==playbackGeneration) return;
    if(document.hidden || anyDirty() || drawing || polygon.length) {stopPlayback();return;}
    const next=position+direction;
    if(next<0 || next>=video().frames.length) {stopPlayback();return;}
    const started=performance.now();
    await loadFrame(videoId,next,false,generation);
    if(generation!==playbackGeneration) return;
    if(position!==next || next===0 || next===video().frames.length-1) {stopPlayback();return;}
    const fps=Number($("playback-speed").value);
    playbackTimer=setTimeout(advance,Math.max(0,1000/fps-(performance.now()-started)));
  }
  playbackTimer=setTimeout(advance,0);
}

function selectChannel(c, chooseDisplay=true) {
  if (!channels.length || busy && !frameData) return;
  active=c; polygon=[]; mergeIds.clear(); drawing=false;
  if(chooseDisplay) displayActive=c;
  for(const i of maskIndices()) $("channel"+i).setAttribute("aria-pressed",String(c===i));
  $("channel-title").textContent=NAMES[c]+" masks";
  $("editing-channel-label").textContent="Editing "+NAMES[c];
  $("status").value=current().review.status; $("notes").value=current().review.notes;
  $("history-list").textContent=""; updateSelected(); syncDisplay(); render();
}

function displayRecord(c=displayActive) {
  const video=preferences.videos[videoId] ||= {};
  return video[String(c)] ||= {};
}
function layerSettings(c=displayActive) {return displayRecord(c).layer ||= defaultLayer(c);}
const displaySource=()=>$("image-source").value;
function channelWindow(c,source) {
  const record=displayRecord(c);
  if(!record[source]) {
    const domain=frameData.intensity_domain?.[source] || [0,65535];
    const bounds=frameData.display_bounds?.[source]?.[c];
    record[source]={...Display.limits(bounds||domain,domain),brightness:0,contrast:1};
  }
  return record[source];
}
function preferenceStatus(text,error=false) {$("preference-status").textContent=text;$("preference-status").classList.toggle("error-text",error);$("retry-preferences").hidden=!error;}
function remember(source,value) {
  displayRecord()[source]={...value};
  const body={run:runId,video:videoId,channel:displayActive,source,value:{...value}};
  preferenceQueue.set(JSON.stringify([runId,videoId,displayActive,source]),body);
  preferenceStatus("Saving display preferences…");flushPreferences();
}
async function flushPreferences() {
  if(preferenceTask) return preferenceTask;
  preferenceTask=(async()=>{
    while(preferenceQueue.size) {
      const [key,body]=preferenceQueue.entries().next().value;preferenceQueue.delete(key);
      try{await api("/api/preferences",body,body.run);}
      catch(error){if(!preferenceQueue.has(key))preferenceQueue.set(key,body);preferenceStatus("Preferences not saved: "+error.message,true);return false;}
    }
    preferenceStatus("Display preferences saved automatically.");return true;
  })();
  try{return await preferenceTask;}finally{preferenceTask=null;}
}
function syncLayers() {
  const summary=[];
  for(const c of displayIndices()) {
    const layer=layerSettings(c),available=true;
    const mode=masksHidden?(Display.visible(layer,"image")?"image":"hidden"):layer.mode;
    $("display"+c).setAttribute("aria-pressed",String(displayActive===c));
    $("display"+c).disabled=busy||!available;$("layer-mode"+c).value=layer.mode;$("layer-mode"+c).disabled=busy||!available;
    const masks=layer.style==="contours"?"contours":layer.style==="filled"?"fill":"contours + fill";
    summary.push(`${NAMES[c]}: ${!available?"unavailable":mode==="both"?"image + "+masks:mode==="masks"?masks:mode}`);
  }
  $("bf-status").textContent="Channels without a mask layer are image-only references.";
  $("view-state").textContent=`Editing ${NAMES[active]} masks · ${masksHidden?"Masks temporarily hidden · release Option / Alt to restore":$("original").checked?"Viewing starting masks (editing off)":"Viewing current masks"}\n${summary.join(" · ")}`;
  if($("message").textContent.includes(" masks are hidden.")&&(Display.maskAlpha(layerSettings(active),true)||Display.maskAlpha(layerSettings(active),false))) message(anyDirty()?"Unsaved changes — this frame and channel only.":"Ready. Originals are preserved; save your corrections when finished.");
}
function displayError(text="") {$("display-error").textContent=text;$("display-error").hidden=!text;}
function syncDisplay() {
  if(!frameData) return;
  const source=displaySource(), settings=channelWindow(displayActive,source),layer=layerSettings();
  const domain=frameData.intensity_domain?.[source] || [0,65535], step=Math.max(Number.EPSILON,(domain[1]-domain[0])/1000);
  $("display-channel-title").textContent=NAMES[displayActive]+" display";
  $("intensity-units").textContent=(frameData.intensity_units?.[source] || "Display intensity")+` · ${domain[0]}–${domain[1]}`;
  for(const name of ["low","high"]) {
    const range=$(name+"-range"), value=$(name+"-value");
    range.min=value.min=domain[0];range.max=value.max=domain[1];range.step=step;
    range.value=settings[name];value.value=Number(settings[name].toPrecision(7));
  }
  $("channel-brightness").value=settings.brightness;$("brightness-value").textContent=settings.brightness.toFixed(2);
  $("channel-contrast").value=settings.contrast;$("contrast-value").textContent=settings.contrast.toFixed(2)+"×";
  $("channel-contrast").setAttribute("aria-valuetext",$("contrast-value").textContent);
  $("mask-display-controls").hidden=isReference(displayActive);$("bf-display-controls").hidden=!isReference(displayActive);
  const opacities=isReference(displayActive)?["image"]:["contour","fill"];
  for(const name of opacities) {
    const slider=$(name+"-opacity"), opacity=layer[name+"Opacity"];
    slider.value=opacity;
    $(name+"-opacity-value").textContent=Math.round(opacity*100)+"%";
    slider.setAttribute("aria-valuetext",$(name+"-opacity-value").textContent);
  }
  if(!isReference(displayActive)) {
  $("mask-style").value=layer.style;
  $("contour-opacity").disabled=busy||layer.style==="filled";$("fill-opacity").disabled=busy||layer.style==="contours";
  const presets=[["Channel colour",DEFAULT_OUTLINES[displayActive]],["White","#ffffff"],["Cyan","#00ffff"],["Magenta","#ff00ff"],["Yellow","#ffff00"],["Orange","#ff8c00"],["Custom","custom"]];
  $("outline-preset").replaceChildren(...presets.map(([label,value])=>{const option=document.createElement("option");option.textContent=label;option.value=value;return option;}));
  $("outline-preset").value=presets.some(p=>p[1]===layer.color)?layer.color:"custom";
  $("outline-color").value=layer.color;
  }
  syncLayers();displayError();
}
function updateDisplay(changes) {
  if(!frameData||busy) return;
  try {
    const source=displaySource(), next=Display.validate({...channelWindow(displayActive,source),...changes});
    const domain=frameData.intensity_domain?.[source] || [0,65535];
    if(next.low<domain[0] || next.high>domain[1]) throw Error(`Intensity limits must stay between ${domain[0]} and ${domain[1]}.`);
    remember(source,next);syncDisplay();render();
  } catch(error) {displayError(error.message);}
}
function setOutline(color) {
  try{Display.color(color);updateLayer({color:color.toLowerCase()});}
  catch(error){displayError(error.message);}
}
function updateLayer(changes) {if(!frameData||busy)return;remember("layer",{...layerSettings(),...changes});syncDisplay();render();}
function changed() {
  const c=current(); c.dirty=true; if(c.editor.lastAction) c.actions.push(c.editor.lastAction);
  for(const id of [...(c.editor.lastAction?.labels_before || []),...(c.editor.lastAction?.labels_after || [])]) delete c.review.objects[String(id)];
  const ids=new Set(c.editor.objects().map(o=>String(o.id)));
  for(const id of Object.keys(c.review.objects)) if(!ids.has(id)) delete c.review.objects[id];
  c.review.status="corrected"; $("status").value="corrected";
  updateSelected(); render(); message("Unsaved changes — this frame and channel only.");
}
function updateSelected() {
  if(!channels.length) return;
  const e=current().editor, objects=e.objects(), cell=objects.find(o=>o.id===e.selected);
  $("selected").textContent=mergeIds.size>1 ? `${mergeIds.size} cells selected · ${[...mergeIds].join(", ")}` : cell ? `Cell ${cell.id} · ${cell.area} pixels · ${current().review.objects[String(cell.id)] || "not reviewed"}` : `${objects.length} masks · ${e.selected ? "new label "+e.selected : "no cell selected"}`;
  let differences=0;
  for(let i=0;i<e.data.length;i++) differences+=e.data[i]!==current().original[i];
  $("difference-count").textContent=`${differences.toLocaleString()} pixels different from starting masks · ${current().actions.length} unsaved editing actions`;
  $("undo").disabled=!e.undoStack.length; $("redo").disabled=!e.redoStack.length;
  $("save").textContent=channels.some(c=>c.pending) ? "Retry save" : anyDirty() ? "Save changes ●" : "Save changes";
}
function applyCamera() {
  if(!frameData) return;
  canvas.style.width=(frameData.width*camera.scale)+"px";canvas.style.height=(frameData.height*camera.scale)+"px";
  canvas.style.left=camera.x+"px";canvas.style.top=camera.y+"px";
  $("zoom").value=Math.round(camera.scale*100);
  drawContourPreview();
}
function zoomTo(scale,x=stage.clientWidth/2,y=stage.clientHeight/2) {
  if(!frameData || !Number.isFinite(scale) || drawing) return;
  camera=Display.zoomAt(camera,scale,x,y);fitMode=false;applyCamera();
}
function fitImage() {
  if(!frameData) return;
  const scale=Math.max(.1,Math.min(16,(stage.clientWidth-24)/frameData.width,(stage.clientHeight-24)/frameData.height));
  camera={scale,x:(stage.clientWidth-frameData.width*scale)/2,y:(stage.clientHeight-frameData.height*scale)/2};
  fitMode=true;applyCamera();
}
function render() {
  if(drawRequest!==null) return;
  drawRequest=requestAnimationFrame(()=>{drawRequest=null;drawFrame();});
}
function peekMasks(hidden) {
  if(masksHidden===hidden) return;
  masksHidden=hidden;render();
}
function drawFrame() {
  if(!frameData) return;
  const {width:w,height:h}=frameData, n=w*h, image=ctx.createImageData(w,h), out=image.data;
  const source=$("image-source").value, raw=frameData[source], settings=displayIndices().map(c=>channelWindow(c,source));
  const layers=displayIndices().map(layerSettings), visible=displayIndices().filter(c=>Display.visible(layers[c],"image"));
  const key=JSON.stringify([source,settings,visible,layers.map(l=>l.imageOpacity)]);
  if(backgroundFrame!==frameData || backgroundKey!==key) {
    backgroundPixels=new Uint8ClampedArray(n*4);
    for(let i=0;i<n;i++) {
      backgroundPixels[i*4+3]=255;
      for(const c of visible) {
        const level=Display.intensity(raw[c*n+i],settings[c])*(isReference(c)?layers[c].imageOpacity:1);
        for(let k=0;k<3;k++) backgroundPixels[i*4+k]=Math.min(255,backgroundPixels[i*4+k]+COLORS[c][k]*level);
      }
    }
    backgroundFrame=frameData;backgroundKey=key;
  }
  out.set(backgroundPixels);
  const maskColours=layers.slice(0,channels.length).map(layer=>Display.color(layer.color));
  if(!masksHidden) {
    const visibleMasks=maskIndices().filter(c=>Display.visible(layers[c],"masks"));
    const order=[...visibleMasks.filter(c=>c!==active),...visibleMasks.filter(c=>c===active)];
    for(const c of order) {
      const labels=$("original").checked ? channels[c].original : channels[c].editor.data;
      for(let i=0;i<n;i++) {
        const id=labels[i]; if(!id) continue;
        const x=i%w, y=Math.floor(i/w);
        const boundary=x===0||x===w-1||y===0||y===h-1||labels[i-1]!==id||labels[i+1]!==id||labels[i-w]!==id||labels[i+w]!==id;
        const opacity=Display.maskAlpha(layers[c],boundary);if(!opacity) continue;
        const selected=c===active&&(id===current().editor.selected||mergeIds.has(id));
        const color=selected?[255,255,255]:maskColours[c];
        for(let k=0;k<3;k++) out[i*4+k]=out[i*4+k]*(1-opacity)+color[k]*opacity;
      }
    }
  }
  if(!masksHidden&&$("show-differences").checked&&Display.visible(layers[active],"masks")) for(let i=0;i<n;i++) {
    if(current().editor.data[i]!==current().original[i]) {out[i*4]=255;out[i*4+1]=203;out[i*4+2]=40;}
  }
  ctx.putImageData(image,0,0);
  syncLayers();
  drawContourPreview();
}
function drawContourPreview() {
  contourPreview.replaceChildren();
  if(!frameData || !polygon.length || masksHidden) return;
  contourPreview.setAttribute("viewBox",`0 0 ${frameData.width} ${frameData.height}`);
  Object.assign(contourPreview.style,{width:canvas.style.width,height:canvas.style.height,left:canvas.style.left,top:canvas.style.top});
  const line=document.createElementNS(contourPreview.namespaceURI,"polyline");
  line.setAttribute("points",polygon.map(p=>`${p.x},${p.y}`).join(" "));
  line.setAttribute("fill","none"); line.setAttribute("stroke","#ffe082");
  line.setAttribute("stroke-width","1");
  if(!freehand) line.setAttribute("stroke-dasharray","3 3");
  if($("tool").value!=="split") line.setAttribute("vector-effect","non-scaling-stroke");
  contourPreview.append(line);
  if(!freehand) for(const p of polygon) {
    const dot=document.createElementNS(contourPreview.namespaceURI,"circle");
    dot.setAttribute("cx",p.x); dot.setAttribute("cy",p.y);
    dot.setAttribute("r",1.25/camera.scale); dot.setAttribute("fill","#ffe082");
    contourPreview.append(dot);
  }
}
function point(event) {
  const r=canvas.getBoundingClientRect();
  return {x:(event.clientX-r.left)*canvas.width/r.width,y:(event.clientY-r.top)*canvas.height/r.height};
}
function clearSelection() {
  mergeIds.clear();if(channels.length) current().editor.selected=0;
  updateSelected();render();
}
function selectCell(id, additive, seedSelection=false) {
  const e=current().editor;
  if(!id) {clearSelection();return;}
  if(!additive) {mergeIds.clear();e.selected=id;}
  else {
    if(seedSelection&&!mergeIds.size&&e.selected&&e.data.includes(e.selected)) mergeIds.add(e.selected);
    if(mergeIds.has(id)) mergeIds.delete(id);else mergeIds.add(id);
    e.selected=mergeIds.values().next().value||0;
  }
  updateSelected();render();
}
canvas.addEventListener("pointerdown",event=>guarded(()=>{
  if(event.button!==0 || drawing || !ready()) return;
  canvas.focus({preventScroll:true});
  const p=point(event), e=current().editor, tool=$("tool").value;
  if(tool==="pan") return;
  if(tool==="select") {selectCell(e.at(p.x,p.y),event.shiftKey,true);return;}
  if(tool==="merge") {selectCell(e.at(p.x,p.y),true);message(mergeIds.size?`${mergeIds.size} cells chosen. Enter / Finish merges; click background to clear.`:"Selection cleared. Choose cells for the next merge.");return;}
  if(tool==="contour"||tool==="redraw") {
    if(tool==="redraw"&&!e.selected) throw Error("Select a cell before replacing its contour.");
    polygon.push(p); freehand=false;
  } else if(tool==="split") {
    if(!e.selected||!e.data.includes(e.selected)) throw Error("Select an existing cell to split.");
    polygon=[p]; freehand=true;
  } else {
    if(tool!=="paint"&&!e.selected) throw Error("Select a cell first.");
    const radius=Number($("brush").value)/2;
    if(!Number.isFinite(radius)||radius<.5||radius>40) throw Error("Brush diameter must be between 1 and 80 pixels.");
    if(tool==="paint") e.beginPaint({brush_diameter_px:radius*2});
    else e.begin(tool,tool,{brush_diameter_px:radius*2});
    e.dab(p.x,p.y,radius,tool!=="paint");
  }
  drawing=true; drawingPointer=event.pointerId; lastPoint=p;
  canvas.setPointerCapture(event.pointerId); render();
}));
function extendStroke(event) {
  const p=point(event), tool=$("tool").value;
  if(["contour","redraw","split"].includes(tool)) {
    // A small screen-space threshold keeps a slightly shaky click a contour vertex.
    if(!freehand && Math.hypot(p.x-lastPoint.x,p.y-lastPoint.y)*camera.scale<3) return;
    freehand=true;
    for(const sample of [...(event.getCoalescedEvents?.()||[]),event]) {
      const next=point(sample), previous=polygon[polygon.length-1];
      if(Math.hypot(next.x-previous.x,next.y-previous.y)>=.25) polygon.push(next);
    }
  } else current().editor.stroke(lastPoint,p,Number($("brush").value)/2,tool!=="paint");
  lastPoint=p;
}
function releaseStroke() {
  const id=drawingPointer;
  drawing=false; drawingPointer=null;
  if(id!==null&&canvas.hasPointerCapture(id)) canvas.releasePointerCapture(id);
}
function cancelStroke() {
  if(!drawing) return;
  current().editor.cancel(); polygon=[]; freehand=false;
  releaseStroke(); render();
}
canvas.addEventListener("pointermove",event=>guarded(()=>{
  if(!drawing||event.pointerId!==drawingPointer) return;
  extendStroke(event);render();
}));
canvas.addEventListener("pointerup",event=>guarded(()=>{
  if(!drawing||event.pointerId!==drawingPointer) return;
  extendStroke(event);releaseStroke();
  const e=current().editor, tool=$("tool").value;
  if(tool==="contour"||tool==="redraw") {if(freehand) finish();else render();return;}
  try {if(tool==="split"?e.splitLine(polygon):e.commit()) changed();} finally {polygon=[];render();}
}));
for(const type of ["pointercancel","lostpointercapture"]) canvas.addEventListener(type,event=>{if(event.pointerId===drawingPointer)cancelStroke();});
function cursor() {canvas.style.cursor=spaceHeld||$("tool").value==="pan"?"grab":$("tool").value==="select"?"pointer":"crosshair";}
function stopPan() {
  if(pan && stage.hasPointerCapture(pan.id)) stage.releasePointerCapture(pan.id);
  pan=null;stage.classList.remove("panning");cursor();
}
stage.addEventListener("pointerdown",event=>{
  stopPlayback();
  if(!frameData||busy||drawing||!(spaceHeld||$("tool").value==="pan"||event.button===1)) return;
  event.preventDefault();event.stopPropagation();fitMode=false;
  pan={id:event.pointerId,x:event.clientX,y:event.clientY,cameraX:camera.x,cameraY:camera.y};
  stage.setPointerCapture(event.pointerId);stage.classList.add("panning");
},true);
stage.addEventListener("click",event=>{
  if(event.target===stage && !busy && !masksHidden && !spaceHeld && ["select","merge"].includes($("tool").value)) clearSelection();
});
stage.addEventListener("pointermove",event=>{
  if(!pan||pan.id!==event.pointerId) return;
  camera.x=pan.cameraX+event.clientX-pan.x;camera.y=pan.cameraY+event.clientY-pan.y;applyCamera();
});
stage.addEventListener("pointerup",stopPan);stage.addEventListener("pointercancel",stopPan);
stage.addEventListener("wheel",event=>{
  if(!frameData) return;event.preventDefault();if(drawing||pan)return;
  const r=stage.getBoundingClientRect(), units=event.deltaMode===1?16:event.deltaMode===2?stage.clientHeight:1;
  const exponent=Math.max(-1,Math.min(1,-event.deltaY*units*(event.ctrlKey ? .01 : .002)));
  zoomTo(camera.scale*Math.exp(exponent),event.clientX-r.left-stage.clientLeft,event.clientY-r.top-stage.clientTop);
},{passive:false});
new ResizeObserver(()=>{if(fitMode)fitImage();}).observe(stage);
function finish() {
  if(drawing||!ready()) return;
  const e=current().editor,tool=$("tool").value;
  if(tool==="merge") mergeSelection();
  else if(tool==="contour"||tool==="redraw") {
    if(tool==="contour") e.selected=e.nextLabel();
    try {if(e.polygon(polygon,tool==="redraw")) changed();polygon=[];} finally {render();}
  }
}
function mergeSelection() {
  const edited=current().editor.merge(mergeIds);
  mergeIds.clear();
  if(edited) changed();else {updateSelected();render();}
}
async function save() {
  stopPlayback();
  if(busy||!anyDirty()) return;
  if(!requireCompletedDrawing()) return;
  const name=$("reviewer").value.trim(); if(!name){message("Enter your name before saving.",true);$("reviewer").focus();return;}
  setBusy(true); let warning="";
  try {
    for(const channel of maskIndices()) {
      const c=channels[channel]; if(!c.dirty&&!c.pending) continue;
      c.pending ||= {request_id:crypto.randomUUID(),video:videoId,frame:frameData.frame,channel,
        base_revision:c.revision,original_hash:c.originalHash,reviewer:name,labels:encode(c.editor.data),
        status:c.review.status,objects:{...c.review.objects},notes:c.review.notes,actions:c.actions.slice()};
      try {const result=await api("/api/save",c.pending);c.revision=result.revision;c.pending=null;c.dirty=false;c.actions=[];warning=result.log_warning||warning;}
      catch(error) {if(error.status && error.status!==409) c.pending=null;throw error;}
    }
    frameCache.clear(); localStorage.setItem("imaging-reviewer",name);
    message(warning || "Saved. CSV and JSON change logs updated; starting masks are preserved.",!!warning);
    await refreshLog().catch(error=>message("Masks saved. The log view could not refresh: "+error.message,true));
  } catch(error) {message(error.message+" Your unsaved changes are still in this tab.",true);}
  finally {setBusy(false);updateSelected();}
}
function reviewCell(status) {if(!ready()||!requireSingleSelection())return; const c=current(),id=c.editor.selected;if(!id||!c.editor.data.includes(id)) throw Error("Select an existing cell first.");c.review.objects[String(id)]=status;c.dirty=true;updateSelected();}
$("video").addEventListener("change",()=>loadFrame($("video").value,0));
$("time").addEventListener("input",()=>loadFrame($("video").value,Number($("time").value)));
$("time").addEventListener("change",()=>{if(Number($("time").value)!==position)loadFrame($("video").value,Number($("time").value));});
$("frame-number").onchange=()=>{const index=video().frames.indexOf(Number($("frame-number").value));if(index<0){message("That frame is not available in this run.",true);$("frame-number").value=frameData.frame;}else loadFrame(videoId,index);};
function stepFrame(delta) {const target=pendingFrame||activeFrame||{video:videoId,position};return loadFrame(target.video,target.position+delta);}
$("previous").onclick=()=>stepFrame(-1);$("next").onclick=()=>stepFrame(1);
$("play-backward").onclick=()=>startPlayback(-1);$("play-forward").onclick=()=>startPlayback(1);$("pause").onclick=stopPlayback;
$("playback-speed").onchange=()=>{if(playDirection) startPlayback(playDirection);};
for(const id of ["original","show-differences"]) $(id).addEventListener("input",render);
$("image-source").onchange=()=>{syncDisplay();render();};
for(const key of ["low","high"]) {
  $(key+"-range").oninput=()=>updateDisplay({[key]:Number($(key+"-range").value)});
  $(key+"-value").onchange=()=>updateDisplay({[key]:$(key+"-value").valueAsNumber});
}
$("channel-brightness").oninput=()=>updateDisplay({brightness:Number($("channel-brightness").value)});
$("channel-contrast").oninput=()=>updateDisplay({contrast:Number($("channel-contrast").value)});
$("auto-range").onclick=()=>{if(!frameData||busy)return;try{const source=displaySource(),n=frameData.width*frameData.height,values=frameData[source].subarray(displayActive*n,(displayActive+1)*n);if(!values)throw Error("No image is available.");updateDisplay({...Display.autoRange(values,frameData.intensity_domain?.[source]||[0,65535]),brightness:0,contrast:1});}catch(error){displayError(error.message);}};
$("reset-display").onclick=()=>{if(!frameData||busy)return;const source=displaySource(),domain=frameData.intensity_domain?.[source]||[0,65535],bounds=frameData.display_bounds?.[source]?.[displayActive];updateDisplay({...Display.limits(bounds||domain,domain),brightness:0,contrast:1});updateLayer(defaultLayer(displayActive));};
$("mask-style").onchange=()=>updateLayer({style:$("mask-style").value});
$("contour-opacity").oninput=()=>updateLayer({contourOpacity:Number($("contour-opacity").value)});
$("fill-opacity").oninput=()=>updateLayer({fillOpacity:Number($("fill-opacity").value)});
$("image-opacity").oninput=()=>updateLayer({imageOpacity:Number($("image-opacity").value)});
$("retry-preferences").onclick=()=>flushPreferences();
$("outline-color").oninput=()=>setOutline($("outline-color").value);
$("outline-preset").onchange=()=>{if($("outline-preset").value!=="custom")setOutline($("outline-preset").value);};
$("zoom").oninput=()=>{const value=$("zoom").valueAsNumber;if(value>=10&&value<=1600)zoomTo(value/100);};
$("zoom").onchange=()=>{zoomTo($("zoom").valueAsNumber/100);applyCamera();};
$("zoom-in").onclick=()=>zoomTo(camera.scale*1.25);$("zoom-out").onclick=()=>zoomTo(camera.scale/1.25);
$("zoom-reset").onclick=()=>zoomTo(1);$("fit").onclick=fitImage;
let brushWheelDelta=0, brushWheelTime=0;
$("brush").addEventListener("wheel",event=>{
  if(event.ctrlKey||event.metaKey||event.altKey||event.shiftKey||!event.deltaY) return;
  event.preventDefault();
  if(busy||drawing||$("brush").disabled) return;
  const now=performance.now();
  if(now-brushWheelTime>250||Math.sign(event.deltaY)!==Math.sign(brushWheelDelta)) brushWheelDelta=0;
  brushWheelTime=now;
  // Accumulate small trackpad movements; a wheel event changes at most one pixel.
  brushWheelDelta+=event.deltaMode===0?event.deltaY:Math.sign(event.deltaY)*40;
  if(Math.abs(brushWheelDelta)<40) return;
  const size=Number($("brush").value);
  $("brush").value=String(Math.max(1,Math.min(80,(Number.isFinite(size)?Math.round(size):5)-Math.sign(brushWheelDelta))));
  brushWheelDelta=0;canvas.focus({preventScroll:true});
  message(`Brush size: ${$("brush").value} px. Applies to Paint / Erase; tool shortcuts are active.`);
},{passive:false});
function changeTool(value) {
  stopPlayback();
  if(busy) return false;
  if(!requireCompletedDrawing()) return false;
  const mergeNow=value==="merge" && mergeIds.size>1;
  if(!["select","merge","pan"].includes(value)&&!requireSingleSelection()) return false;
  $("tool").value=value;stopPan();
  document.querySelectorAll("[data-tool]").forEach(button=>button.setAttribute("aria-pressed",String(button.dataset.tool===value)));
  $("hint").textContent={select:"Click a cell; Shift-click to add/remove cells, then click Merge. Background or Escape clears selection.",pan:"Drag to move the image. Scroll or pinch to zoom; Fit image brings it back.",paint:"Drag to paint. With no cell selected, a new mask is created. Otherwise, extend the selected cell. Use New cell for another cell. Enter commits brush size and returns to the image.",erase:"Drag to erase pixels from the selected cell. Enter commits brush size and returns to the image.",contour:"Click points, then Enter / Finish; or drag around a new cell and release to close the contour. Escape cancels.",redraw:"Select a cell first. Click points and press Enter, or drag its new contour and release to close it. Escape cancels.",split:"Select a cell, then drag a pencil line all the way across it. Release to split. The cut is one image pixel wide, independent of brush size; Escape cancels.",merge:"Click two or more cells, then Enter / Finish. Click background to clear; stay here for the next pair."}[value];render();cursor();
  if(mergeNow) guarded(()=>{if(ready()) mergeSelection();});
  return true;
}
function requireCompletedDrawing() {
  if(drawing||polygon.length) {
    message("Finish the current drawing, or press Escape to cancel it, before using another tool or action.",true);
    return false;
  }
  return true;
}
function requireSingleSelection() {
  if(mergeIds.size<2) return true;
  message("Select one cell for this action, or merge the selected cells first. Escape clears selection.",true);return false;
}
$("tool").onchange=()=>{const value=$("tool").value;$("tool").value=document.querySelector('[data-tool][aria-pressed="true"]').dataset.tool;changeTool(value);};
$("new").onclick=()=>guarded(()=>{if(ready()&&requireCompletedDrawing()){mergeIds.clear();current().editor.selected=current().editor.nextLabel();changeTool("paint");updateSelected();render();}});
document.querySelectorAll("[data-tool]").forEach(button=>button.onclick=()=>changeTool(button.dataset.tool));
$("discard").onclick=async()=>{if(busy||channels.some(c=>c.pending)){message("Resolve the pending save before discarding changes.",true);return;}if(!confirm("Discard unsaved changes in this frame and return to the last saved masks?"))return;polygon=[];mergeIds.clear();drawing=false;await loadFrame(videoId,position,true);};
$("finish").onclick=()=>guarded(finish);
$("delete").onclick=()=>guarded(()=>{if(ready()&&requireCompletedDrawing()&&requireSingleSelection()){mergeIds.clear();if(current().editor.deleteSelected())changed();}});
$("undo").onclick=()=>guarded(()=>{if(ready()&&requireCompletedDrawing()){mergeIds.clear();if(current().editor.undo())changed();else {updateSelected();render();}}});
$("redo").onclick=()=>guarded(()=>{if(ready()&&requireCompletedDrawing()){mergeIds.clear();if(current().editor.redo())changed();else {updateSelected();render();}}});
$("reset").onclick=()=>guarded(()=>{if(ready()&&requireCompletedDrawing()){mergeIds.clear();if(current().editor.restore(current().original))changed();}});
for(const [id,status] of [["cell-correct","correct"],["cell-incorrect","incorrect"],["cell-uncertain","uncertain"]]) $(id).onclick=()=>guarded(()=>reviewCell(status));
$("status").onchange=()=>guarded(()=>{if(ready()){current().review.status=$("status").value;current().dirty=true;updateSelected();}});
$("notes").oninput=()=>guarded(()=>{if(ready()){current().review.notes=$("notes").value;current().dirty=true;updateSelected();}});
$("save").onclick=save;
async function refreshLog() {
  const generation=++logRequest, id=videoId;
  const log=await api(`/api/correction-log?video=${encodeURIComponent(id)}`);
  if(generation!==logRequest || id!==videoId) return;
  $("history-list").replaceChildren();
  if(!log.actions.length) $("history-list").textContent="No saved corrections for this video. Save changes to record your actions.";
  for(const row of log.actions.slice(-100).reverse()) {
    const p=document.createElement("p");
    p.textContent=`Frame ${row.frame} · ${row.cell_type} · ${row.description||row.action} · ${row.reviewer||"Reviewer not recorded"} · ${new Date(row.saved_at).toLocaleString()} · ${row.changed_pixels ?? "Unrecorded"} pixels in this action; ${row.changed_pixels_from_original ?? "unrecorded"} different from original after this save. ${row.notes||""}`;
    $("history-list").append(p);
  }
}
$("history").onclick=()=>refreshLog().catch(error=>message(error.message,true));
$("export").onclick=async()=>{
  stopPlayback();
  if(anyDirty()||drawing||polygon.length){message("Save or discard pending changes and finish drawing before exporting.",true);return;}if(busy)return;
  setBusy(true);message("Exporting saved masks and checking every plane…");
  try{const result=await api("/api/export",{video:videoId});$("export-result").textContent=`Saved ${result.frames} frames${result.all_source_frames?" (complete video)":" (available samples only)"}:\n${result.directory}`;const id=result.export_id;for(const file of ["masks_corrected.tif","manifest.json","edit_history.json","correction_log.csv","correction_log.json"]){const link=document.createElement("a");link.href=runURL(`/api/export-file?id=${id}&file=${file}`);link.textContent="Download "+file;$("export-result").append(link);}message("Export complete. Corrected masks, original prediction source, and complete change logs are saved together.");}
  catch(error){message(error.message,true);}finally{setBusy(false);}
};
window.addEventListener("beforeunload",event=>{if(anyDirty()||drawing||polygon.length||preferenceQueue.size||preferenceTask){event.preventDefault();event.returnValue="";}});
window.addEventListener("keydown",event=>{
  if(event.isComposing) return;
  if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==="s"){event.preventDefault();save();return;}
  if(event.target===$("brush")&&event.key==="Enter") {
    event.preventDefault();
    const size=Number($("brush").value);
    if(!Number.isInteger(size)||size<1||size>80) {message("Brush diameter must be a whole number between 1 and 80 pixels.",true);return;}
    $("brush").value=String(size);canvas.focus({preventScroll:true});
    message(`Brush size: ${size} px. Tool shortcuts are active.`);return;
  }
  if(["INPUT","TEXTAREA","SELECT"].includes(event.target.tagName)||event.target.isContentEditable)return;
  if(["Enter"," "].includes(event.key)&&(["SUMMARY","A"].includes(event.target.tagName)||event.target.id==="backStudio"))return;
  if(!event.ctrlKey&&!event.metaKey&&!event.altKey&&!event.repeat) {
    const key=event.key.toLowerCase();
    if(key==="k"||event.key==="Escape") stopPlayback();
    if(key==="k"){event.preventDefault();return;}
    if(key==="j"||key==="l"){event.preventDefault();startPlayback(key==="j"?-1:1);return;}
  }
  if(busy)return;
  if(event.key==="Alt") {
    // Keep a brush stroke visible until the pointer is released.
    if(!event.ctrlKey&&!event.metaKey&&frameData&&!drawing) {event.preventDefault();peekMasks(true);}
    return;
  }
  if(masksHidden) return;
  if(event.key===" "){event.preventDefault();spaceHeld=true;cursor();return;}
  if(event.repeat) return;
  if(event.metaKey&&!event.ctrlKey&&!event.altKey&&!event.shiftKey&&["Backspace","Delete"].includes(event.key)) {event.preventDefault();$("delete").click();return;}
  if(!event.ctrlKey&&!event.metaKey&&!event.altKey) {
    const frameSteps={ArrowLeft:-1,ArrowUp:-1,ArrowRight:1,ArrowDown:1};
    if(!event.shiftKey&&frameSteps[event.key]!==undefined) {
      event.preventDefault();
      if(frameData) stepFrame(frameSteps[event.key]);
      return;
    }
    const tools={"1":"select","2":"pan","3":"paint","4":"erase","5":"contour","6":"redraw","7":"split","8":"merge",v:"select",h:"pan",b:"paint",e:"erase",p:"contour",r:"redraw",x:"split",m:"merge"};
    if(tools[event.key.toLowerCase()]){event.preventDefault();changeTool(tools[event.key.toLowerCase()]);return;}
    if(event.key==="9"||event.key.toLowerCase()==="n"){event.preventDefault();$("new").click();return;}
    if(event.key==="Delete"){event.preventDefault();$("delete").click();return;}
    if(event.key==="+"||event.key==="="){event.preventDefault();zoomTo(camera.scale*1.25);return;}
    if(event.key==="-"){event.preventDefault();zoomTo(camera.scale/1.25);return;}
    if(event.key==="0"){event.preventDefault();fitImage();return;}
  }
  if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==="z"){event.preventDefault();$(event.shiftKey?"redo":"undo").click();}
  if(event.key==="Enter"){event.preventDefault();guarded(finish);}
  if(event.key==="Escape"){cancelStroke();polygon=[];clearSelection();}
});
window.addEventListener("keyup",event=>{if(event.key==="Alt")peekMasks(false);if(event.key===" "){spaceHeld=false;cursor();}});
window.addEventListener("blur",()=>{stopPlayback();cancelStroke();peekMasks(false);spaceHeld=false;stopPan();});
document.addEventListener("visibilitychange",()=>{if(document.hidden){stopPlayback();cancelStroke();peekMasks(false);}});
document.addEventListener("focusin",event=>{if(["INPUT","TEXTAREA","SELECT"].includes(event.target.tagName)||event.target.isContentEditable)peekMasks(false);});

function buildLayers() {
  NAMES=catalog.display_layers.map(l=>l.name);
  DEFAULT_OUTLINES=catalog.display_layers.map(l=>l.color);
  COLORS=DEFAULT_OUTLINES.map(Display.color);
  $("layer-list").replaceChildren();
  $("channel-buttons").replaceChildren();
  for(const c of displayIndices()) {
    const row=document.createElement("div");row.className="layer-row";
    const button=document.createElement("button");button.id="display"+c;button.textContent=NAMES[c];
    button.title="Adjust the display of "+NAMES[c];button.setAttribute("aria-describedby","layer-help");
    const select=document.createElement("select");select.id="layer-mode"+c;select.setAttribute("aria-label",NAMES[c]+" visibility");
    select.title=isReference(c)?"Show or hide the reference image.":"Choose whether to show the image, masks, both or neither.";
    const modes=isReference(c)?[["image","Image only"],["hidden","Hidden"]]:[["both","Image + masks"],["image","Image only"],["masks","Masks only"],["hidden","Hidden"]];
    for(const [value,label] of modes) {const option=document.createElement("option");option.value=value;option.textContent=label;select.append(option);}
    row.append(button,select);$("layer-list").append(row);
    if(!isReference(c)) {
      const edit=document.createElement("button");edit.id="channel"+c;edit.textContent=NAMES[c];
      edit.title="Edit "+NAMES[c]+" masks in this frame";edit.setAttribute("aria-describedby","edit-help");
      $("channel-buttons").append(edit);
    }
  }
for(const c of maskIndices()) $("channel"+c).onclick=()=>{stopPlayback();if(busy||drawing)return;if(polygon.length){message("Finish or cancel the current drawing before switching channels.",true);return;}selectChannel(c);};
for(const c of displayIndices()) {
  $("display"+c).onclick=()=>{if(busy||!frameData)return;displayActive=c;syncDisplay();};
  $("layer-mode"+c).onchange=()=>{if(busy||!frameData)return;if((drawing||polygon.length)&&c===active){$("layer-mode"+c).value=layerSettings(c).mode;message("Finish or cancel the drawing before hiding its layer.",true);return;}displayActive=c;updateLayer({mode:$("layer-mode"+c).value});};
}
}

async function refreshRuns() {
  const data=await api("/api/runs");
  const local=data.runs.filter(batch=>batch.available);
  $("run").replaceChildren(...local.map(batch=>{const option=document.createElement("option"),source=batch.prediction_source;option.value=batch.id;option.textContent=`${source.label}${source.host?" ("+source.host+")":""} · ${batch.name}`;return option;}));
  $("run").value=runId||data.default_run;
  $("batch-availability").textContent=`${local.length} ${local.length===1?"project":"projects"} with local masks.`;
  return data;
}
async function selectBatch(nextRun) {
  stopPlayback();
  if(busy||anyDirty()||drawing||polygon.length){$("run").value=runId;message("Save or discard mask edits and finish drawing before switching projects.",true);return;}
  if(!(await flushPreferences())){$("run").value=runId;return;}
  clearTimeout(prefetchTimer);setBusy(true);message("Opening project…");
  try {
    const [nextCatalog,nextPreferences]=await Promise.all([api("/api/catalog",undefined,nextRun),api("/api/preferences",undefined,nextRun)]);
    if(!nextCatalog.videos.length) throw Error("This project has no local masks.");
    catalog=nextCatalog;preferences=nextPreferences;runId=catalog.run_id;frameCache.clear();frameData=null;channels=[];logRequest++;
    ctx.clearRect(0,0,canvas.width,canvas.height);backgroundFrame=null;active=0;displayActive=0;fitMode=true;
    $("run").value=runId;$("run-label").textContent=`Project: ${catalog.run_name} · ${catalog.channels.length} mask layers`;
    buildLayers();
    const source=catalog.prediction_source;
    $("source-label").textContent=`${source.model} · ${source.label}${source.host?" ("+source.host+")":""}${source.device?" · "+source.device:""}`;
    for(const id of ["run-label","source-label"]) $(id).title=$(id).textContent;
    $("batch-source").textContent=`${source.model} · ${source.label}${source.host?" / "+source.host:""}${source.job_ids?" · jobs "+source.job_ids.join(", "):""}`;
    $("batch-source").title=`Plan ${source.plan_id}\nCorrections: ${catalog.review_directory}`;
    $("video").replaceChildren(...catalog.videos.map(v=>{const option=document.createElement("option");option.value=v.id;option.textContent=v.id;return option;}));
    $("log-csv").href=runURL("/api/correction-log?format=csv");$("log-json").href=runURL("/api/correction-log?download=1");
    preferenceStatus("Display preferences restored · changes save automatically.");
    videoId=catalog.videos[0].id;position=0;setBusy(false);await loadFrame(videoId,0,true);
  }catch(error){$("run").value=runId;message(error.message,true);}
  finally{setBusy(false);}
}
$("run").onchange=()=>selectBatch($("run").value);
$("refresh-runs").onclick=()=>{if(!busy)refreshRuns().catch(error=>message(error.message,true));};
(async()=>{try{const runs=await refreshRuns();$("reviewer").value=localStorage.getItem("imaging-reviewer")||"";await selectBatch(runs.default_run);}catch(error){message(error.message,true);}})();

if (window.location?.hash === "#studio" && window.location.pathname.startsWith("/editor/")) {
  const back = document.createElement("button");
  back.id = "backStudio";
  back.textContent = "← Review runs";
  back.title = "Return to saved runs in Studio";
  back.onclick = async () => {
    stopPlayback();
    if(preferenceTask || preferenceQueue.size) {
      back.disabled=true;
      try {if(!await flushPreferences()) return;}
      finally {back.disabled=false;}
    }
    if(busy) return message("Wait for the current operation to finish before returning to Studio.");
    if(!requireCompletedDrawing()) return;
    if(anyDirty()) return message("Save or discard your changes before returning to Studio.",true);
    if(window.history.length>1 && sessionStorage.getItem("reviewState")) window.history.back();
    else window.location.replace("/");
  };
  document.querySelector("header").prepend(back);
}
