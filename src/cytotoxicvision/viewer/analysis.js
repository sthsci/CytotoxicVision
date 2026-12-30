"use strict";
(() => {
  let current, selectedProject, stage="tracking", plane, selectedCell="", playing, dirty=false;
  let centre=[.5,.5], generation=0, playbackGeneration=0, fitted=false, drag;
  const palette=["#62b4ff","#ffa65c"];
  const savedKey="cv-analysis-selectedCell";
  const parseCell=value=>{const [population,id]=value.split(":");return {population,track:Number(id)};};
  const identity=node=>node.population+":"+node.track;
  const nodes=()=>Object.values(current?.tracks||{}).flatMap(t=>t.nodes);
  const reviewer=()=>{
    const value=$("analysisReviewer").value.trim();
    if(!value)throw Error("Enter your reviewer name before saving.");
    localStorage.setItem("cv-reviewer",value);return value;
  };
  const address=()=>{
    if(!selectedProject)throw Error("Choose a saved mask project first.");
    return selectedProject;
  };
  const payload=extra=>({...address(),base_revision:current.revision,reviewer:reviewer(),...extra});
  const setDirty=()=>{dirty=true;status();};
  function remember(){
    sessionStorage.setItem(savedKey,JSON.stringify({...selectedProject,stage,selectedCell,frame:Number($("analysisFrame").value)}));
  }
  function status(){
    if(!current)return;
    const tracks=Object.values(current.tracks),stale=tracks.some(t=>t.stale)||current.contacts?.stale;
    const text=dirty?"Unsaved population settings":stale?"Needs review · source masks or identities changed":
      tracks.length?tracks.every(t=>t.status==="approved")?"Tracks approved":"Review trajectories before contact analysis":"Review and save both mask layers";
    txt("analysisStatus",`${current.metadata.name} · Revision ${current.revision} · ${text}`);
    $("analysisStatus").classList.toggle("needsReview",!!stale||dirty);
  }
  function channelSelect(value){
    const control=elt("select");options(control,[["","None"],...current.metadata.channel_names.map((n,i)=>[i,n])],value??"");
    return control;
  }
  function populationControls(){
    const root=$("analysisPopulations");root.replaceChildren();
    for(const [index,population] of current.populations.entries()){
      const block=elt("div",null,"population");block.dataset.population=population.id;
      block.append(elt("strong","Population "+population.id));
      const name=elt("label","Name"),input=elt("input");input.value=population.name;input.dataset.field="name";name.append(input);
      const masks=elt("label","Primary mask layer"),select=elt("select");select.dataset.field="mask_layer";
      options(select,current.metadata.mask_names.map((n,i)=>[i,n]),population.mask_layer);masks.append(select);
      const candidates=elt("div",null,"candidateChoices");
      candidates.append(elt("small","Candidate masks for this population"));
      current.metadata.mask_names.forEach((n,i)=>{
        const row=elt("label"),check=elt("input");check.type="checkbox";check.value=i;check.dataset.candidate="true";
        check.checked=population.candidates.includes(i);row.append(check,document.createTextNode(n));candidates.append(row);
      });
      const all=button("Select all compatible candidates",()=>{
        const other=current.populations[1-index].candidates;
        candidates.querySelectorAll("input").forEach(c=>c.checked=!other.includes(Number(c.value)));setDirty();
      });
      const signal=elt("label",index===0?"Contact fluorescence (raw)":"Optional outcome reporter (raw)");
      const key=index===0?"fluorescence_channel":"reporter_channel",channel=channelSelect(population[key]);channel.dataset.field=key;signal.append(channel);
      const divisions=elt("label",null,"inline"),divide=elt("input");divide.type="checkbox";divide.checked=population.divisions;divide.dataset.field="divisions";
      divisions.append(divide,document.createTextNode("Allow real divisions"));
      block.append(name,masks,candidates,all,signal,divisions);root.append(block);
      block.addEventListener("input",setDirty);
    }
  }
  function populations(){
    return [...$("analysisPopulations").children].map((block,i)=>{
      const value=key=>block.querySelector(`[data-field="${key}"]`);
      const result={...current.populations[i],name:value("name").value,mask_layer:Number(value("mask_layer").value),
        candidates:[...block.querySelectorAll("[data-candidate]:checked")].map(e=>Number(e.value)),divisions:value("divisions").checked};
      for(const key of ["fluorescence_channel","reporter_channel"]){
        if(value(key))result[key]=value(key).value===""?null:Number(value(key).value);
      }
      return result;
    });
  }
  function route(){
    const combine=$("analysisRoute").value==="combine";
    $("analysisApproveMasks").hidden=combine;
    if(combine)$("analysisTracker").value="ultrack";
    $("analysisTracker").disabled=combine;
    document.querySelectorAll(".candidateChoices").forEach(e=>e.hidden=!combine);
  }
  function setStage(value){
    stage=value;show("analysis");$("analysisExportStage").value=stage;
    txt("analysisHeading",stage==="tracking"?"Tracking":"Interactions");
    $("trackingSettings").hidden=$("trackReview").hidden=stage!=="tracking";
    $("contactSettings").hidden=$("contactReview").hidden=$("contactPlots").hidden=stage!=="interactions";
    document.querySelectorAll("nav button[data-page=analysis]").forEach(b=>{
      b.classList.toggle("active",b.dataset.stage===stage);
      if(b.dataset.stage===stage)b.setAttribute("aria-current","step");else b.removeAttribute("aria-current");
    });
    stop();if(current){timeline();remember();}
  }
  async function load(){
    if(!selectedProject)return;
    current=await post("analysis_state",address());dirty=false;
    options($("analysisChannel"),current.metadata.channel_names.map((n,i)=>[i,n]));
    options($("analysisTracker"),Object.entries(current.backends).map(([key,info])=>[key,(info.label||info.name||label(key))+(info.available?"":" · unavailable")]));
    options($("selectedTracker"),Object.entries(current.backends).map(([key,info])=>[key,(info.label||info.name||label(key))+(info.available?"":" · unavailable")]));
    if(!$("analysisTracker").value)$("analysisTracker").value="btrack";
    $("analysisRoute").value=current.route;$("analysisMode").value=current.mode;
    $("analysisFrame").max=$("trackFrame").max=$("contactEnd").max=$("contactStart").max=current.metadata.shape[0]-1;
    options($("analysisHistory"),current.history.map(h=>[h.id,`${h.id} · ${h.operation} · ${h.reviewer}`]),current.revision);
    options($("assayPresets"),Object.keys(current.assay_presets));
    populationControls();route();cells();episodes();status();
    options($("alternativeCandidate"),current.metadata.mask_names.map((n,i)=>[i,n]));
    txt("selectedComparison",current.selected_review?.pending?Object.entries(current.selected_review.pending.comparison).map(([id,c])=>`${current.populations.find(p=>p.id===id).name} (${id})\nDetections: ${c.old_detections} → ${c.new_detections}\nPixels changed: ${c.changed_pixels}\nLink additions or removals: ${c.changed_links}\nProtected detections retained: ${c.protected_detections}; removed by review: ${c.removed_protected_detections}\nLink differences from the unconstrained proposal: ${c.overridden_links}`).join("\n\n"):"No pending comparison.");
    $("adoptSelected").disabled=!current.selected_review?.pending||current.selected_review.pending.stale;
    $("outcomeReview").hidden=current.mode!=="outcomes";
    txt("distanceUnits",current.metadata.pixel_size_yx_um||current.metadata.pixel_size_um?"(µm)":"(px)");
    txt("analysisCaution",`Apparent 2D contacts${typeof current.z==="string"?" · Projection can superimpose cells at different depths":""}. Display contrast does not change raw measurements.`);
    await frame();await executionRefresh();
  }
  async function mutate(action,extra={}){
    stop();await post(action,payload(extra));await load();remember();
  }
  async function open(name,folder="segmentations",workstation="tracking"){
    if(dirty)throw Error("Save population settings before changing fields.");
    selectedProject={name,folder};fitted=false;
    $("analysisProject").value=folder+"/"+name;
    setStage(workstation);await load();
  }
  window.cvAnalysis={open,load,resume:async()=>{
    const saved=JSON.parse(sessionStorage.getItem(savedKey)||"null");
    if(saved){selectedCell=saved.selectedCell;$("analysisFrame").value=saved.frame;await open(saved.name,saved.folder,saved.stage);}
  }};
  document.querySelectorAll("nav button[data-stage]").forEach(b=>b.onclick=safe(async()=>{
    setStage(b.dataset.stage);
    if(!selectedProject&&$("analysisProject").value){const [folder,...name]=$("analysisProject").value.split("/");await open(name.join("/"),folder,stage);}
    else if(selectedProject)await load();
  }));
  window.addEventListener("cv-catalogue",()=>{
    options($("analysisProject"),[...state.runs.map(r=>["segmentations/"+r.name,r.source_path||r.name]),
      ...(state.projects||[]).map(n=>["projects/"+n,n])],selectedProject?selectedProject.folder+"/"+selectedProject.name:undefined);
  });
  $("analysisProject").onchange=safe(async()=>{const [folder,...name]=$("analysisProject").value.split("/");await open(name.join("/"),folder,stage);});
  $("analysisReload").onclick=safe(load);
  $("analysisRoute").onchange=()=>{route();setDirty();};$("analysisMode").onchange=setDirty;
  $("analysisReviewer").value=localStorage.getItem("cv-reviewer")||"";
  $("analysisConfigure").onclick=safe(()=>mutate("analysis_configure",{populations:populations(),route:$("analysisRoute").value,mode:$("analysisMode").value}));
  $("analysisMasks").onclick=safe(async()=>{
    if(dirty)throw Error("Save population settings before opening the mask editor.");
    remember();await openEditor(address().name,address().folder==="projects"?"open_project":"edit");
  });
  $("analysisApproveMasks").onclick=safe(()=>mutate("analysis_approve_masks"));
  $("analysisTrack").onclick=safe(async()=>{
    if(dirty)throw Error("Save population settings before tracking.");
    if(current.route==="review_first"&&(!current.approved_masks.A||!current.approved_masks.B||Object.values(current.approved_masks).some(m=>m.stale)))await mutate("analysis_approve_masks");
    await job("analysis_track",payload({method:$("analysisTracker").value,options:{max_distance:Number($("analysisDistance").value),memory:Number($("analysisMemory").value)}}));
    await load();message("Tracking saved. Review identities, gaps and boundaries before approval.");
  });
  $("analysisApproveTracks").onclick=safe(async()=>{await mutate("analysis_approve_tracks");setStage("interactions");});
  $("analysisRestore").onclick=safe(()=>mutate("analysis_restore",{revision:Number($("analysisHistory").value),notes:$("analysisNotes").value}));
  function qualityLabel(q){
    const names={large_jump:"Large displacement",area_change:"Abrupt area change",competing_link:"Competing link",coincident_centroids:"Coincident cell centres",short_fragment:"Short trajectory",missing_detection:"Missing observations"};
    const detail=[q.track?"cell "+q.track:null,q.tracks?"cells "+q.tracks.join(", "):null,Number.isInteger(q.frame)?"frame "+q.frame:null,q.distance_px!=null?Number(q.distance_px).toFixed(1)+" px":null,q.area_ratio!=null?"area ratio "+Number(q.area_ratio).toFixed(2):null].filter(Boolean);
    return (names[q.kind]||label(q.kind))+" · "+detail.join(" · ");
  }
  function cells(){
    const all=[...new Set(nodes().map(identity))].sort((a,b)=>a.localeCompare(b,undefined,{numeric:true}));
    options($("analysisCell"),[["","Select a cell"],...all],selectedCell);
    options($("contactA"),all.filter(x=>x.startsWith("A:")));options($("contactB"),all.filter(x=>x.startsWith("B:")));
    if(!all.includes(selectedCell))selectedCell="";
    const quality=Object.entries(current.tracks).flatMap(([p,t])=>(t.quality||t.flags||[]).map(q=>p+" · "+(typeof q==="string"?q:qualityLabel(q))));
    $("analysisFlags").replaceChildren(...(quality.length?quality.map(q=>elt("p",q)):[elt("p","No automatic flags. Review links before approval.")]));
  }
  async function selectCell(value){
    selectedCell=value;$("analysisCell").value=value;remember();drawImage();timeline();
    if(!value){$("analysisCellDetails").replaceChildren();$("analysisTrace").replaceChildren();return;}
    const {population,track}=parseCell(value),selected=nodes().filter(n=>identity(n)===value);
    const first=selected[0]?.frame,last=selected.at(-1)?.frame;
    txt("analysisCellDetails",`${value} · ${current.populations.find(p=>p.id===population).name} · ${selected.length} detections · frames ${first}–${last}`);
    const trace=await post("analysis_trace",{...address(),population,track,channel:Number($("analysisChannel").value)});
    if(selectedCell===value)chart($("analysisTrace"),"Original intensity · "+value,trace,["mean_intensity"],"source_frame");
  }
  $("analysisCell").onchange=safe(()=>selectCell($("analysisCell").value));
  $("analysisEditTrack").onclick=safe(async()=>{
    if(!selectedCell)throw Error("Select a trajectory first.");
    await mutate("analysis_edit",{...parseCell(selectedCell),action:$("trackAction").value,frame:Number($("trackFrame").value),
      other:$("trackAction").value==="division"?$("trackOther").value.split(",").map(s=>Number(s.trim())):$("trackOther").value?Number($("trackOther").value):null,notes:$("analysisNotes").value});
  });
  let suggestions=[];
  $("findJoins").onclick=safe(async()=>{
    if(!selectedCell)throw Error("Select a trajectory to choose its population.");
    suggestions=await post("analysis_suggestions",{...address(),population:parseCell(selectedCell).population,method:"btrack",max_distance:Number($("analysisDistance").value),memory:Math.max(1,Number($("analysisMemory").value))});
    options($("joinSuggestions"),suggestions.map((s,i)=>[i,`${s.track} → ${s.other} · ${s.gap_frames} missing frames · ${fmt(s.displacement_px)} px`]));
    if(suggestions.length)await previewJoin();else txt("joinPreview","No Bayesian endpoint joins proposed.");
  });
  async function previewJoin(){
    const proposal=suggestions[Number($("joinSuggestions").value)];if(!proposal)return;
    const frames=await Promise.all([proposal.source_frame,proposal.frame].map(frame=>post("analysis_frame",{...address(),frame,channel:Number($("analysisChannel").value)})));
    $("joinPreview").replaceChildren();
    for(const f of frames){
      const fig=elt("figure"),canvas=elt("canvas"),raw=new Float64Array(decode(f.raw).buffer);let lo=Infinity,hi=-Infinity;
      for(const x of raw){lo=Math.min(lo,x);hi=Math.max(hi,x);}const pixels=Uint8Array.from(raw,x=>(x-lo)*255/(hi-lo||1));
      draw(canvas,{width:f.width,height:f.height,data:btoa(Array.from(pixels,x=>String.fromCharCode(x)).join(""))},f.masks[parseCell(selectedCell).population==="A"?0:1]);
      canvas.style.width="100%";fig.append(canvas,elt("figcaption","Frame "+current.source_frames[f.frame]));$("joinPreview").append(fig);
    }
  }
  $("joinSuggestions").onchange=safe(previewJoin);
  $("acceptJoin").onclick=safe(async()=>{
    const s=suggestions[Number($("joinSuggestions").value)];if(!s)throw Error("Choose a proposed join.");
    await mutate("analysis_edit",{population:parseCell(selectedCell).population,action:"join",track:s.track,frame:s.frame,other:s.other,notes:$("analysisNotes").value});
  });
  $("rejectJoin").onclick=safe(async()=>{
    const s=suggestions[Number($("joinSuggestions").value)];if(!s)throw Error("Choose a proposed join.");
    await mutate("analysis_edit",{population:parseCell(selectedCell).population,action:"reject",track:s.other,frame:s.frame,notes:$("analysisNotes").value});
  });
  $("selectedMaskEditor").onclick=safe(async()=>{
    const result=await post("analysis_selected_editor",payload());remember();
    sessionStorage.setItem("reviewState",JSON.stringify({workstation:stage,workspace:state.workspace,selected:[...selected],picked:[...picked],layers,activeLayer,focus,controls:{}}));
    location.href=result.url+"#studio";
  });
  $("useAlternative").onclick=safe(async()=>{
    const node=nodes().find(n=>identity(n)===selectedCell&&n.frame===Number($("analysisFrame").value));
    if(!node)throw Error("Select a detected cell in the current frame.");
    await mutate("analysis_alternative",{population:node.population,frame:node.frame,label:node.label,candidate_layer:Number($("alternativeCandidate").value),candidate_label:Number($("alternativeLabel").value),notes:$("analysisNotes").value});
  });
  $("compareSelected").onclick=safe(async()=>{
    await job("analysis_selected_prepare",payload({method:$("selectedTracker").value,options:{max_distance:Number($("analysisDistance").value),memory:Number($("analysisMemory").value)}}));await load();
  });
  $("adoptSelected").onclick=safe(()=>mutate("analysis_selected_adopt"));

  function fit(){
    if(!plane)return;
    let low=Infinity,high=-Infinity;
    for(const x of plane.pixels)if(Number.isFinite(x)){low=Math.min(low,x);high=Math.max(high,x);}
    $("analysisLow").value=Number.isFinite(low)?low:0;$("analysisHigh").value=high>low?high:low+1;fitted=true;
  }
  async function frame(){
    if(!current)return;
    const thisGeneration=++generation,index=Number($("analysisFrame").value);
    const response=await post("analysis_frame",{...address(),frame:index,channel:Number($("analysisChannel").value)});
    if(thisGeneration!==generation)return;
    plane={...response,pixels:new Float64Array(decode(response.raw).buffer),labels:response.masks.map(x=>new Uint32Array(decode(x).buffer))};
    if(!fitted)fit();
    $("trackFrame").value=index;
    const time=current.metadata.timestamps_s[index];
    txt("analysisFrameLabel",`Frame ${current.source_frames[index]} (index ${index})${time==null?"":` · ${fmt(time)} s`}`);
    drawImage();remember();
  }
  function drawImage(){
    if(!plane)return;
    const canvas=$("analysisCanvas"),w=plane.width,h=plane.height;
    const resolution=Math.max(1,Math.ceil(canvas.clientWidth/w));canvas.width=w*resolution;canvas.height=h*resolution;
    const base=document.createElement("canvas");base.width=w;base.height=h;
    const ctx=base.getContext("2d"),image=ctx.createImageData(w,h),low=Number($("analysisLow").value),high=Number($("analysisHigh").value);
    const opacity=Number($("analysisOpacity").value),selected=parseCell(selectedCell);
    const selectedEpisode=current.contacts?.episodes.find(e=>e.id===$("analysisEpisode").value);
    for(let i=0;i<w*h;i++){
      let v=Math.max(0,Math.min(255,(plane.pixels[i]-low)*255/(high-low||1)));if(!Number.isFinite(v))v=0;
      image.data.set([v,v,v,255],i*4);
      plane.labels.forEach((labels,p)=>{
        const id=labels[i];if(!id)return;
        const edge=i%w===0||i%w===w-1||i<w||i>=w*(h-1)||[i-1,i+1,i-w,i+w].some(k=>labels[k]!==id);
        if(!edge)return;
        const colour=p===0?[98,180,255]:[255,166,92];
        for(let c=0;c<3;c++)image.data[i*4+c]=v*(1-opacity)+colour[c]*opacity;
      });
    }
    ctx.putImageData(image,0,0);
    const out=canvas.getContext("2d"),z=Number($("analysisZoom").value);out.scale(resolution,resolution);
    centre=centre.map(v=>Math.max(.5/z,Math.min(1-.5/z,v)));
    const ox=(centre[0]-.5/z)*w,oy=(centre[1]-.5/z)*h;
    out.imageSmoothingEnabled=false;out.drawImage(base,ox,oy,w/z,h/z,0,0,w,h);
    const point=n=>[(n.x/plane.step-ox)*z,(n.y/plane.step-oy)*z];
    if($("analysisTrails").checked){
      const grouped=new Map();nodes().forEach(n=>{const id=identity(n);if(!grouped.has(id))grouped.set(id,[]);grouped.get(id).push(n);});
      for(const [id,path] of grouped){
        const visible=plane.nodes.find(n=>n.track!=null&&identity(n)===id);if(!visible)continue;
        const chosen=id===selectedCell||[selectedEpisode?.cell_a,selectedEpisode?.cell_b].includes(id);
        out.strokeStyle=chosen?"#ffffff":palette[id.startsWith("A:")?0:1];out.lineWidth=chosen?2.5:1;
        let prev;
        for(const n of path.filter(n=>n.frame<=plane.frame)){
          if(prev){out.setLineDash(n.frame-prev.frame>1?[3,3]:[]);out.beginPath();out.moveTo(...point(prev));out.lineTo(...point(n));out.stroke();}prev=n;
        }
        out.setLineDash([]);
        const node=visible,[x,y]=point(node);
        out.font=`${Math.max(2,14/(canvas.clientWidth/w))}px sans-serif`;out.lineWidth=3;out.strokeStyle="#081624";out.fillStyle=chosen?"white":palette[node.population==="A"?0:1];
        out.strokeText(id,x+5,y-5);out.fillText(id,x+5,y-5);
        if(chosen){out.beginPath();out.arc(x,y,7,0,Math.PI*2);out.strokeStyle="#fff";out.lineWidth=2;out.stroke();}
      }
      for(const node of plane.nodes.filter(n=>n.track==null)){
        const [x,y]=point(node);out.font=`${Math.max(2,14/(canvas.clientWidth/w))}px sans-serif`;out.fillStyle="#fff";
        out.fillText(`${node.population}:? (${node.label})`,x+5,y-5);
      }
    }
  }
  function canvasPoint(event){
    const r=$("analysisCanvas").getBoundingClientRect(),scale=Math.min(r.width/plane.width,r.height/plane.height);
    const x=(event.clientX-r.left-(r.width-plane.width*scale)/2)/scale;
    const y=(event.clientY-r.top-(r.height-plane.height*scale)/2)/scale;
    const z=Number($("analysisZoom").value);
    return [Math.floor(x/z+(centre[0]-.5/z)*plane.width),Math.floor(y/z+(centre[1]-.5/z)*plane.height)];
  }
  const canvas=$("analysisCanvas");
  canvas.onpointerdown=e=>{drag={x:e.clientX,y:e.clientY,moved:false};canvas.setPointerCapture(e.pointerId);};
  canvas.onpointermove=e=>{
    if(!drag||!plane)return;
    const dx=e.clientX-drag.x,dy=e.clientY-drag.y;
    if(Math.abs(dx)+Math.abs(dy)>3)drag.moved=true;
    if(drag.moved){const z=Number($("analysisZoom").value);centre[0]-=dx/canvas.clientWidth/z;centre[1]-=dy/canvas.clientHeight/z;drag.x=e.clientX;drag.y=e.clientY;drawImage();}
  };
  canvas.onpointerup=safe(async e=>{
    if(!plane||!drag)return;
    const moved=drag.moved;drag=null;if(moved)return;
    const [x,y]=canvasPoint(e);if(x<0||x>=plane.width||y<0||y>=plane.height)return;
    const matches=plane.nodes.filter(n=>n.track!=null&&plane.labels[n.population==="A"?0:1][y*plane.width+x]===n.label);
    const node=matches.find(n=>identity(n)!==selectedCell)||matches[0];
    if(node)await selectCell(identity(node));
  });
  const seek=async delta=>{stop();$("analysisFrame").value=Math.max(0,Math.min(Number($("analysisFrame").max),Number($("analysisFrame").value)+delta));await frame();};
  function stop(){playbackGeneration++;if(playing)clearTimeout(playing);playing=null;txt("analysisPlay","Play");}
  async function play(){
    if(playing){stop();return;}
    txt("analysisPlay","Pause");
    const token=++playbackGeneration;
    const tick=async()=>{
      if(token!==playbackGeneration)return;
      $("analysisFrame").value=(Number($("analysisFrame").value)+1)%(Number($("analysisFrame").max)+1);
      try{await frame();if(token===playbackGeneration)playing=setTimeout(tick,180);}catch(e){if(token===playbackGeneration){stop();message(e.message,true);}}
    };
    playing=setTimeout(tick,180);
  }
  $("analysisPlay").onclick=safe(play);$("analysisPrevious").onclick=safe(()=>seek(-1));$("analysisNext").onclick=safe(()=>seek(1));
  $("analysisFrame").oninput=safe(async()=>{stop();await frame();});
  $("analysisChannel").onchange=safe(async()=>{fitted=false;await frame();if(selectedCell)await selectCell(selectedCell);});
  ["analysisLow","analysisHigh","analysisZoom","analysisOpacity","analysisTrails"].forEach(id=>$(id).oninput=drawImage);
  $("analysisRange").onclick=()=>{fit();drawImage();};$("analysisResetView").onclick=()=>{centre=[.5,.5];$("analysisZoom").value=1;drawImage();};
  canvas.onkeydown=safe(async e=>{
    if(e.key==="ArrowLeft"||e.key==="ArrowRight"){e.preventDefault();await seek(e.key==="ArrowLeft"?-1:1);}
    if(e.key===" "){e.preventDefault();await play();}
  });
  const contactOptions=()=>({method:$("contactMethod").value,distance_threshold:Number($("contactDistance").value),
    candidate_radius:Number($("contactRadius").value),fluorescence_threshold:Number($("contactFluorescence").value),
    weight_scale:Number($("contactWeight").value),minimum_samples:Number($("contactPersistence").value),
    gap_policy:$("contactGap").value,max_gap:Number($("contactMaxGap").value),follow_up_frames:Number($("contactFollowup").value),
    follow_up_s:$("contactFollowupSeconds").value?Number($("contactFollowupSeconds").value):null,
    timing_threshold:Number($("timingThreshold").value),nanowell_full_frame:$("timingWell").checked,
    reporter_threshold:$("reporterThreshold").value?Number($("reporterThreshold").value):null});
  $("analysisDetect").onclick=safe(async()=>{if(dirty)throw Error("Save population settings first.");await job("analysis_detect",payload({options:contactOptions()}));await load();});
  $("assaySave").onclick=safe(()=>mutate("analysis_preset",{kind:"assay_presets",preset:$("assayName").value,value:contactOptions()}));
  $("assayLoad").onclick=()=>{
    const values=current.assay_presets[$("assayPresets").value]||{};
    const map={method:"contactMethod",distance_threshold:"contactDistance",candidate_radius:"contactRadius",fluorescence_threshold:"contactFluorescence",weight_scale:"contactWeight",minimum_samples:"contactPersistence",gap_policy:"contactGap",max_gap:"contactMaxGap",follow_up_frames:"contactFollowup",follow_up_s:"contactFollowupSeconds",timing_threshold:"timingThreshold",reporter_threshold:"reporterThreshold"};
    for(const [key,id] of Object.entries(map))if(values[key]!=null)$(id).value=values[key];
    $("timingWell").checked=!!values.nanowell_full_frame;
  };
  function episodes(){
    const episodes=current.contacts?.episodes||[];
    options($("analysisEpisode"),episodes.map(e=>[e.id,`${e.cell_a} · ${e.cell_b} | ${e.start_frame}–${e.end_frame} | ${e.contact}`]));
    options($("outcomeDeath"),[["","No linked death"],...(current.contacts?.deaths||[]).map(d=>[d.id,`${d.cell_b} · frame ${d.frame}`])]);
    episode();timeline();
  }
  function episode(){
    const e=current.contacts?.episodes.find(e=>e.id===$("analysisEpisode").value);
    $("contactSave").disabled=!e;
    if(!e){$("contactMeasurements").replaceChildren();$("reporterTrace").replaceChildren();options($("deathProposal"),[["","No proposal"]]);txt("contactEvidence",current.contacts?"No proposed episodes. Add a missed contact or complete a zero-contact cell review.":"Detect contacts from approved tracks.");return;}
    $("contactA").value=e.cell_a;$("contactB").value=e.cell_b;$("contactStart").value=e.start_frame;$("contactEnd").value=e.end_frame;
    $("contactDecision").value=["confirmed","rejected","uncertain"].includes(e.contact)?e.contact:"uncertain";
    $("contactOutcome").value=e.outcome||"unreviewed";$("outcomeDeath").value=e.death_id||"";$("contactNotes").value=e.notes||"";
    txt("contactEvidence",`${e.contact} · ${e.observed_frames?.length||0} observed frames · ${(e.flags||[]).map(label).join("; ")||"No automatic uncertainty flags"}${e.simultaneous_partners?" · overlapping partners":""}`);
    const measurements=current.contacts.measurements.filter(r=>r.cell_a===e.cell_a&&r.cell_b===e.cell_b);
    const units=measurements.find(r=>r.distance_units)?.distance_units||"px";
    chart($("contactMeasurements"),`Boundary distance · ${e.cell_a} and ${e.cell_b} (${units})`,measurements,["distance"],"source_frame");
    const signals=current.contacts.target_measurements.filter(r=>r.cell_b===e.cell_b);
    chart($("reporterTrace"),`Reporter · ${e.cell_b} (raw intensity units)`,signals,["reporter_mean","reporter_signal"],"source_frame");
    options($("deathProposal"),[["","No proposal selected"],...(current.contacts.death_proposals||[]).filter(p=>p.cell_b===e.cell_b).map(p=>[p.id,`Frame ${p.frame} · ${p.status}`])]);
    $("inspectDeathProposal").disabled=!current.contacts.death_proposals?.some(p=>p.cell_b===e.cell_b);
    drawImage();
  }
  $("analysisEpisode").onchange=safe(async()=>{episode();const e=current.contacts?.episodes.find(e=>e.id===$("analysisEpisode").value);if(e){$("analysisFrame").value=e.start_frame;await frame();await selectCell(e.cell_a);}});
  const contactChange=()=>({episode_id:$("analysisEpisode").value,contact:$("contactDecision").value,cell_a:$("contactA").value,cell_b:$("contactB").value,
    start_frame:Number($("contactStart").value),end_frame:Number($("contactEnd").value),notes:$("contactNotes").value});
  $("contactSave").onclick=safe(()=>mutate("analysis_review",{action:"contact",...contactChange()}));
  $("contactAdd").onclick=safe(()=>{const change=contactChange();delete change.episode_id;return mutate("analysis_review",{action:"add_contact",...change});});
  $("contactCellReviewed").onclick=safe(()=>mutate("analysis_review",{action:"cell",cell_id:selectedCell,notes:$("contactNotes").value}));
  $("inspectDeathProposal").onclick=safe(async()=>{
    const proposal=current.contacts.death_proposals.find(p=>p.id===$("deathProposal").value);
    if(!proposal)throw Error("Choose a reporter-supported proposal to inspect.");
    $("analysisFrame").value=$("deathFrame").value=proposal.frame;$("deathBasis").value="reporter-supported";$("deathDecision").value="uncertain";$("deathConfidence").value="unspecified";
    await frame();await selectCell(proposal.cell_b);message("Inspect the reporter and cell identity, then record evidence and observation state.");
  });
  $("outcomeDeath").onchange=()=>{
    const death=current.contacts?.deaths.find(d=>d.id===$("outcomeDeath").value);if(!death)return;
    $("deathFrame").value=death.frame;$("deathEvidence").value=death.evidence;$("deathBasis").value=death.basis;$("deathDecision").value=death.status;$("deathConfidence").value=death.confidence;
  };
  $("deathSave").onclick=safe(()=>mutate("analysis_review",{action:"death",cell_b:$("contactB").value,frame:Number($("deathFrame").value),
    evidence:$("deathEvidence").value,basis:$("deathBasis").value,status:$("deathDecision").value,confidence:$("deathConfidence").value,notes:$("contactNotes").value}));
  $("outcomeSave").onclick=safe(()=>{
    const outcome=$("contactOutcome").value,change={action:"outcome",episode_id:$("analysisEpisode").value,outcome,notes:$("contactNotes").value,evidence:$("deathEvidence").value};
    if(outcome==="lethal")change.death_id=$("outcomeDeath").value;
    if(outcome==="non-lethal")Object.assign(change,{follow_up_end_frame:Number($("outcomeFollowup").value),follow_up_observed:$("outcomeObserved").checked});
    return mutate("analysis_review",change);
  });
  $("attributionSave").onclick=safe(()=>mutate("analysis_review",{action:"attribute",death_id:$("outcomeDeath").value,attribution:$("deathAttribution").value,
    contributors:$("deathContributors").value.split(",").map(s=>s.trim()).filter(Boolean),evidence:$("deathEvidence").value,notes:$("contactNotes").value}));
  function timeline(){
    if(!current)return;
    const count=current.metadata.shape[0],items=stage==="interactions"?(current.contacts?.episodes||[]).map(e=>({name:e.cell_a+" · "+e.cell_b,frames:e.observed_frames,id:e.id,status:e.contact})):
      [...new Set(nodes().map(identity))].filter(id=>!selectedCell||id===selectedCell).map(id=>({name:id,frames:nodes().filter(n=>identity(n)===id).map(n=>n.frame),id,status:current.tracks[id[0]]?.status}));
    table($("analysisTimeline"),["Identity","Observed frames","Review"],items.map(item=>{
      const bar=button("",async()=>{if(stage==="interactions"){$("analysisEpisode").value=item.id;await $("analysisEpisode").onchange();}else await selectCell(item.id);},"timelineCell");
      bar.setAttribute("aria-label",item.name+" timeline");
      for(const f of item.frames||[]){const span=elt("span");span.style.left=(100*f/count)+"%";span.style.width=Math.max(.6,100/count)+"%";bar.append(span);}
      return [item.name,bar,label(item.status)];
    }));
  }
  $("analysisExport").onclick=safe(async()=>{
    const result=await post("analysis_export",{...address(),destination:$("analysisExportName").value,reviewed_only:$("analysisReviewedOnly").checked,stage:$("analysisExportStage").value});
    txt("analysisExportPath",result.directory);message("Saved revision "+result.revision+" to "+result.directory);
  });
  $("sceneExport").onclick=safe(async()=>{
    if(dirty)throw Error("Save population settings before exporting a scene.");
    stop();
    const [width,height]=$("sceneSize").value.split(",").map(Number);
    const result=await job("analysis_export_scene",{...address(),destination:$("sceneExportName").value,
      base_revision:current.revision,frame:Number($("analysisFrame").value),view:$("sceneView").value,
      width,height,transparent:$("sceneTransparent").checked});
    txt("sceneExportPath",result.directory);
    const links=$("sceneExportLinks");links.replaceChildren();
    for(const [label,url,download] of [["Download PNG",result.image_url,"scene.png"],
      ["Open interactive scene",result.scene_url,null],["Save interactive HTML",result.scene_url,"scene.html"],
      ["Export metadata",result.manifest_url,"scene_manifest.json"]]){
      const link=elt("a",label);link.href=url;
      if(download)link.download=download;else{link.target="_blank";link.rel="noopener";}
      links.append(link);
    }
    $("sceneExportPreview").src=result.image_url;$("sceneExportPreview").hidden=false;
    message("Saved image and interactive scene from revision "+result.revision+" to "+result.directory);
  });
  let preparedJob, executionTimer;
  const executionFields={kind:["Destination","select",["local","ssh","pbs","slurm"]],host:["Trusted SSH host alias","text"],
    workdir:["Remote working directory","text"],python:["Worker Python executable","text"],runtime:["Runtime","select",["python","apptainer"]],
    image:["Apptainer image (.sif)","text"],model_cache:["Writable model cache (Apptainer)","text"],account:["Account","text"],queue:["PBS queue","text"],partition:["Slurm partition","text"],
    cpus:["CPUs","number",1],memory_gb:["RAM (GB)","number",4],gpus:["GPUs","number",0],max_concurrent:["Maximum concurrent tasks","number",1],
    walltime_minutes:["Time limit (minutes)","number",30],scratch:["Scratch directory","text"]};
  const executionRoot=$("executionContent"),form=elt("div",null,"executionGrid");
  for(const [key,[title,type,values]] of Object.entries(executionFields)){
    const row=elt("label",title),input=elt(type==="select"?"select":"input");input.id="exec-"+key;input.name="cv-execution-"+key;input.autocomplete="off";
    if(type==="select")options(input,values);else{input.type=type;if(type==="number"){input.value=values;input.min=key==="gpus"?0:1;input.step=1;}}
    if(key==="model_cache"){input.placeholder="/analysis/models";input.title="Dedicated writable directory on the worker host for downloaded Cellpose and StarDist weights. Required for Apptainer.";}
    row.append(input);form.append(row);
  }
  const transfer=elt("label",null,"inline"),transferInput=elt("input");transferInput.id="exec-transfer";transferInput.type="checkbox";
  transfer.append(transferInput,document.createTextNode("Transfer only the files listed in the preview to this trusted destination"));
  const profileRow=elt("div",null,"row"),profileName=elt("input");profileName.id="exec-name";profileName.value="local-default";profileName.setAttribute("aria-label","Execution profile name");
  const profiles=elt("select");profiles.id="exec-profiles";profiles.setAttribute("aria-label","Saved execution profile");
  function executionProfile(){
    const p={transfer:transferInput.checked};
    for(const [key,[,type]] of Object.entries(executionFields)){
      const value=$("exec-"+key).value;if(value!=="")p[key]=type==="number"?Number(value):value;
    }
    if(p.kind==="local"){delete p.host;delete p.workdir;}
    return p;
  }
  profileRow.append(profileName,button("Save profile",()=>mutate("analysis_preset",{kind:"execution_profiles",preset:profileName.value,value:executionProfile()})),profiles,
    button("Load profile",()=>{const p=current.execution_profiles[profiles.value];if(!p)return;for(const key of Object.keys(executionFields))$("exec-"+key).value=p[key]??"";transferInput.checked=!!p.transfer;}));
  const taskStage=elt("select");taskStage.id="exec-stage";taskStage.setAttribute("aria-label","Stage to execute");options(taskStage,[["tracking","Tracking"],["interactions","Interactions"]]);
  const jobSelect=elt("select");jobSelect.id="exec-jobs";jobSelect.setAttribute("aria-label","Saved job");
  const report=elt("pre");report.id="exec-report";
  const executionStatus=elt("p");executionStatus.id="exec-status";executionStatus.setAttribute("aria-live","polite");
  const reportDetails=elt("details"),reportHeading=elt("summary","Job details and logs");reportDetails.append(reportHeading,report);
  function executionReport(result){
    report.textContent=JSON.stringify(result,null,2);report.dataset.state=result.state||"planned";
    const tasks=result.task_status||[],done=tasks.filter(t=>t.state==="completed").length;
    executionStatus.textContent=result.revision?`Saved analysis revision ${result.revision}.`:result.state?`${label(result.state)}${tasks.length?` · ${done} of ${tasks.length} tasks complete`:""}`:`${result.task_count} tasks prepared. Review resources and transfer files in Job details before starting.`;
    const active=["submitted","running","submitting","unknown","cancelling"].includes(result.state);
    manage.querySelectorAll("button").forEach(b=>{
      b.disabled=b.dataset.action==="cancel"?!active:b.dataset.action==="adopt"?result.state!=="ready_for_review":b.dataset.action==="collect"?!["completed","failed","cancelled","ready_to_collect","ready_for_review"].includes(result.state):b.dataset.action==="retry"?!["failed","cancelled"].includes(result.state):false;
    });
  }
  async function executionRefresh(){
    if(!current)return;
    if(!$("exec-python").value)$("exec-python").value=current.worker_python;
    options(profiles,Object.keys(current.execution_profiles));
    const list=await post("analysis_jobs",address());
    options(jobSelect,list.map(j=>[j.name,`${j.stage} · ${j.state} · revision ${j.input_revision}`]),preparedJob||jobSelect.value);
  }
  async function jobOperation(action){
    const job=jobSelect.value||preparedJob;if(!job)throw Error("Prepare a stage first.");
    const result=await post("analysis_job",{...address(),job,action,...(action==="adopt"?{reviewer:reviewer()}:{})});
    executionReport(result);await executionRefresh();
    clearTimeout(executionTimer);
    if(["submitted","running","submitting","unknown","cancelling"].includes(result.state)&&!$("analysis").hidden)executionTimer=setTimeout(safe(()=>jobOperation("status")),1200);
    if(action==="adopt")await load();
  }
  const controls=elt("div",null,"row");controls.append(taskStage,button("Preview stage",async()=>{
    if(dirty)throw Error("Save population settings before preparing a job.");
    const selectedStage=taskStage.value;
    const result=await post("analysis_prepare_job",{...address(),stage:selectedStage,profile:executionProfile(),options:selectedStage==="tracking"?
      {method:$("analysisTracker").value,max_distance:Number($("analysisDistance").value),memory:Number($("analysisMemory").value)}:contactOptions()});
    preparedJob=result.name;executionReport(result);await executionRefresh();
  }),button("Start analysis",()=>jobOperation("submit"),"primary"),jobSelect);
  const manage=elt("div",null,"row");
  for(const [name,action] of [["Refresh status","status"],["Cancel job","cancel"],["Retry failed tasks","retry"],["Collect and compare","collect"],["Adopt checked result","adopt"]]){const control=button(name,()=>jobOperation(action));control.dataset.action=action;manage.append(control);}
  executionRoot.append(profileRow,form,transfer,controls,manage,executionStatus,reportDetails);
  jobSelect.onchange=safe(()=>jobOperation("preview"));

  let candidatePrepared, candidateSignature;
  const segForm=form.cloneNode(true);
  segForm.querySelectorAll("[id]").forEach(e=>{e.id=e.id.replace("exec-","seg-");e.name=e.id;});
  const segRoot=$("segExecutionContent"),segControls=elt("div",null,"row"),segName=elt("input"),segProfiles=elt("select"),segJobs=elt("select"),segReport=elt("pre");
  segName.value="segmentation-worker";segName.setAttribute("aria-label","Segmentation profile name");segProfiles.setAttribute("aria-label","Segmentation profile");segJobs.setAttribute("aria-label","Segmentation job");
  const segTransfer=elt("input");segTransfer.type="checkbox";segTransfer.id="seg-transfer";
  const segTransferLabel=elt("label",null,"inline");segTransferLabel.append(segTransfer,document.createTextNode("Allow transfer of the files shown in the preview"));
  function segmentationProfile(){
    const p={transfer:segTransfer.checked};
    for(const [key,[,type]] of Object.entries(executionFields)){const value=$("seg-"+key).value;if(value!=="")p[key]=type==="number"?Number(value):value;}
    if(p.kind==="local"){delete p.host;delete p.workdir;}
    return p;
  }
  async function segmentationRefresh(){
    const settings=await post("execution_profiles");if(!$("seg-python").value)$("seg-python").value=settings.python;
    options(segProfiles,Object.keys(settings.profiles));segProfiles.onchange=()=>{
      const p=settings.profiles[segProfiles.value];if(!p)return;
      for(const key of Object.keys(executionFields))$("seg-"+key).value=p[key]??"";segTransfer.checked=!!p.transfer;
    };
    const list=await post("candidate_jobs");options(segJobs,list.map(j=>[j.name,`${j.fields} fields · ${j.task_count} candidates · ${j.state}`]),candidatePrepared||segJobs.value);
  }
  window.cvAnalysis.segmentationProfile=segmentationProfile;
  window.cvAnalysis.preparedCandidates=p=>{
    if(candidatePrepared&&JSON.stringify(p)===candidateSignature)return candidatePrepared;
    if(p.profile.host)throw Error("Preview the current candidate tasks and transfer list before starting remote execution.");
    return null;
  };
  segControls.append(segName,button("Save execution profile",async()=>{await post("execution_profiles",{save:true,name:segName.value,profile:segmentationProfile()});await segmentationRefresh();}),segProfiles,
    button("Preview candidate tasks",async()=>{
      const payload={ids:[...selected],layers:layers.map(l=>({...l,channel_name:field().channels[l.channel]})),...selection(),profile:segmentationProfile()};
      const result=await job("candidate_prepare",payload);candidatePrepared=result.name;candidateSignature=JSON.stringify(payload);
      segReport.textContent=JSON.stringify(result,null,2);await segmentationRefresh();
    }),segJobs);
  const segManage=elt("div",null,"row");
  for(const [title,operation] of [["Refresh status","status"],["Preview saved job","preview"],["Retry failed candidates","retry"],["Collect completed fields","collect"],["Cancel candidate job","cancel"]]){
    segManage.append(button(title,async()=>{const result=await post("candidate_job",{name:segJobs.value,operation});segReport.textContent=JSON.stringify(result,null,2);await segmentationRefresh();if(operation==="collect")await refresh();}));
  }
  segRoot.append(segForm,segTransferLabel,segControls,segManage,segReport);
  window.addEventListener("cv-catalogue",safe(segmentationRefresh));

  window.addEventListener("beforeunload",e=>{if(dirty){e.preventDefault();e.returnValue="";}});
  document.addEventListener("visibilitychange",()=>{if(document.hidden)stop();});
})();
