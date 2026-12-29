"use strict";
(() => {
  let run, timer, settings={}, signature="", refreshing=false, preparedSignature;
  const root=$("workflowContent"),config=elt("div",null,"executionGrid"),populationRow=elt("div",null,"pair");
  function control(id,title,type="input",values){
    const row=elt("label",title),input=elt(type);input.id="workflow-"+id;
    if(type==="select")options(input,values);row.append(input);config.append(row);return input;
  }
  const route=control("route","Workflow","select",[["review_first","1 · Review masks first"],["combine","2 · Combine candidates with Ultrack"]]);
  const mode=control("mode","Analysis","select",[["contacts","Contacts only"],["outcomes","Contacts and outcomes"]]);
  const stop=control("stop","Stop after","select",[["interactions","Interaction proposals"],["tracks","Trajectories for review"],["masks","Segmentation masks"]]);
  const reviewer=control("reviewer","Reviewer");reviewer.value=localStorage.getItem("cv-reviewer")||"";
  const tracker=control("tracker","Tracker for approved masks","select",["btrack","trackpy","trackmate","ultrack","nearest"]);
  const displacement=control("displacement","Maximum displacement (px)");displacement.type="number";displacement.value="30";displacement.min="0.01";
  const distance=control("distance","Contact distance (µm when calibrated; otherwise px)");distance.type="number";distance.step="any";distance.min="0";distance.value="1";
  const profiles={};for(const stage of ["segmentation","tracking","interactions"])profiles[stage]=control(stage+"-profile",label(stage)+" destination","select",[["","Use segmentation destination below"]]);
  const populations=["A","B"].map((id,index)=>{
    const card=elt("div",null,"population"),name=elt("input"),choices=elt("div"),signal=elt("select"),signalLabel=elt("label",index?"Optional outcome reporter (raw)":"Optional contact fluorescence (raw)");
    name.id="workflow-name-"+id;name.value="Population "+id;name.setAttribute("aria-label","Population "+id+" name");
    choices.id="workflow-candidates-"+id;signal.id="workflow-signal-"+id;signalLabel.append(signal);
    const divisions=elt("input");divisions.type="checkbox";divisions.id="workflow-divisions-"+id;
    const divisionLabel=elt("label",null,"inline");divisionLabel.append(divisions,document.createTextNode("Allow real divisions"));
    card.append(elt("strong","Biological population "+id),name,elt("small","Candidate mask layers"),choices,signalLabel,divisionLabel);populationRow.append(card);
    return {id,index,name,choices,signal,divisions};
  });
  function updateCandidates(){
    const key=JSON.stringify(layers.map(l=>[l.name,l.channel]));if(key===signature)return;
    signature=key;
    populations.forEach(p=>{
      const prior=[...p.choices.querySelectorAll("input:checked")].map(x=>Number(x.value)),initial=!p.choices.childElementCount;
      p.choices.replaceChildren(...layers.map((layer,i)=>{
        const row=elt("label",null,"inline"),input=elt("input");input.type="checkbox";input.value=i;
        const distinct=[...new Set(layers.map(l=>l.channel))];
        input.checked=initial?(distinct.length>1?layer.channel===distinct[p.index]:p.index===0?i===0:i===1):prior.includes(i);
        row.append(input,document.createTextNode(layer.name));return row;
      }));
      options(p.signal,[["","None"],...(field()?.channels||[]).map((n,i)=>[i,n])]);
    });
  }
  function populationSettings(){return populations.map(p=>{
    const candidates=[...p.choices.querySelectorAll("input:checked")].map(x=>Number(x.value));
    return {id:p.id,name:p.name.value.trim(),mask_layer:candidates[0],candidates,divisions:p.divisions.checked,
      fluorescence_channel:p.index===0&&p.signal.value!==""?Number(p.signal.value):null,
      reporter_channel:p.index===1&&p.signal.value!==""?Number(p.signal.value):null};
  });}
  function selectionSettings(){
    updateCandidates();
    return {ids:[...selected],layers:layers.map(l=>({...l,channel_name:field().channels[l.channel]})),populations:populationSettings(),route:route.value,stop_after:stop.value};
  }
  const summary=elt("p"),runSelect=elt("select"),tableRoot=elt("div"),detail=elt("details"),raw=elt("pre");
  summary.id="workflow-status";summary.setAttribute("aria-live","polite");runSelect.id="workflow-runs";runSelect.setAttribute("aria-label","Saved complete workflow");
  detail.append(elt("summary","Saved configuration and job details"),raw);
  function report(result){
    run=result;localStorage.setItem("cv-workflow-"+state.workspace,result.name||"");raw.textContent=JSON.stringify(result,null,2);
    const counts=result.counts||{};
    summary.textContent=`${label(result.state||"prepared")} · ${counts.movies??""} movies · ${counts.segmentation??0} segmentation, ${counts.tracking??0} tracking and ${counts.interactions??0} interaction tasks`;
    summary.dataset.state=result.state||"prepared";
    const fields=Array.isArray(result.fields)?result.fields:Object.values(result.fields||{});
    table(tableRoot,["Movie","State","Review and continue"],fields.map(f=>{
      const row=elt("div",null,"row"),project=f.project;
      if(project){
        row.append(button("Review masks",async()=>{sessionStorage.setItem("cv-workflow-return",result.name);await openEditor(project,"edit");}));
        row.append(button("Review tracks",()=>window.cvAnalysis.open(project,"segmentations","tracking")));
        if(f.state==="awaiting_review"&&f.review_pending==="masks")row.append(button("Approve masks and continue",()=>approve(f,"masks"),"primary"));
        if(f.state==="awaiting_review"&&f.review_pending==="tracks")row.append(button("Approve tracks and continue",()=>approve(f,"tracks"),"primary"));
        if(f.state==="completed"&&f.review_pending==="interactions")row.append(button("Review interactions",()=>window.cvAnalysis.open(project,"segmentations","interactions")));
      }
      return [f.name||f.path||f.source_id||f.id||f.record_id,label(f.state)+(f.revision!=null?" · revision "+f.revision:"")+(f.error?" · "+f.error:""),row];
    }));
    clearTimeout(timer);
    if(["running","submitted","unknown"].includes(result.state))timer=setTimeout(safe(()=>operate("advance")),2000);
  }
  async function approve(field,stage){
    const identity=reviewer.value.trim();if(!identity)throw Error("Enter your reviewer name before approving.");
    report(await job("workflow_approve",{name:run.name,field:field.source_id||field.id||field.record_id,stage,base_revision:field.revision,reviewer:identity}));
    await refresh();
  }
  async function operate(operation){
    const name=runSelect.value||run?.name;if(!name)throw Error("Prepare a complete workflow first.");
    report(await (operation==="status"?post:job)("workflow_operate",{name,operation}));await refreshPlans();
  }
  async function refreshPlans(){
    if(refreshing)return;refreshing=true;
    try{
      const all=await post("workflow_plans");options(runSelect,all.map(r=>[r.name,`${label(r.state)} · ${r.counts?.movies??r.movies??""} movies`]),run?.name||localStorage.getItem("cv-workflow-"+state.workspace));
      const value=await post("execution_profiles");settings=value.profiles;
      for(const select of Object.values(profiles))options(select,[["","Use segmentation destination below"],...Object.keys(settings)]);
    }finally{refreshing=false;}
  }
  function completeSettings(){
    const identity=reviewer.value.trim();if(!identity)throw Error("Enter your reviewer name before preparing analysis.");
    const base=window.cvAnalysis.segmentationProfile(),destinations={};
    for(const [stage,select] of Object.entries(profiles))destinations[stage]=select.value?settings[select.value]:base;
    return {...selectionSettings(),...selection(),mode:mode.value,reviewer:identity,profiles:destinations,
      tracking_options:{method:tracker.value,max_distance:Number(displacement.value)},interaction_options:{distance_threshold:Number(distance.value),candidate_radius:Math.max(8,Number(distance.value))}};
  }
  async function prepareComplete(){
    const request=completeSettings();
    const result=await job("workflow_prepare",request);
    preparedSignature=JSON.stringify(request);run=result;await refreshPlans();
    const preview=await post("candidate_job",{name:result.candidate_job,operation:"preview"});
    report({...result,transfer_preview:preview});clearTimeout(timer);
    $("workflow-status").dataset.state="prepared";
    detail.open=true;
    return result;
  }
  const controls=elt("div",null,"row");controls.append(button("Preview complete workflow",prepareComplete),button("Start complete analysis",async()=>{
    const request=completeSettings(),same=preparedSignature===JSON.stringify(request)&&run?.state==="planned";
    if(!same){
      if(Object.values(request.profiles).some(p=>p.kind!=="local"||p.host))throw Error("Preview the current complete workflow and its transfer files before remote execution.");
      await prepareComplete();
    }
    await operate("advance");
  },"primary"),runSelect,button("Resume and refresh",()=>operate("advance")),button("Retry incomplete tasks",()=>operate("retry")),button("Cancel workflow",()=>operate("cancel")));
  root.append(elt("p","Assign each candidate to one population. Completed movies advance independently; masks and trajectories require explicit review before the next stage."),config,populationRow,controls,summary,tableRoot,detail);
  route.onchange=()=>{tracker.disabled=route.value==="combine";};
  runSelect.onchange=safe(()=>operate("status"));
  $("workflowPanel").addEventListener("toggle",safe(async()=>{if($("workflowPanel").open){updateCandidates();await refreshPlans();if(runSelect.value)await operate("status");}}));
  window.addEventListener("cv-catalogue",safe(async()=>{
    if(field())updateCandidates();await refreshPlans();
    const returning=sessionStorage.getItem("cv-workflow-return");
    if(returning){sessionStorage.removeItem("cv-workflow-return");show("process");$("workflowPanel").open=true;runSelect.value=returning;await operate("advance");}
  }));
})();
