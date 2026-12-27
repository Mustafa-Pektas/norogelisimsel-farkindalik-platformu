'use strict';
const {eventPaths}=require('./scenario_events');

// Production allocation over explicit events. No narrative parsing or new events.
function createEventDurationDraft(input,{d01WindowS}={}) {
  const g=input.graph,p=input.request.production,paths=eventPaths(g,{maxClipDurationS:p?.maxClipDurationS,targetDurationS:p?.targetDurationS});
  if(g.eventStructureVersion==='2.0') return require('./scenario_action_duration').createActionDurationDraft(input,paths,{d01WindowS});
  const fail=m=>{throw new Error('Duration draft: '+m);};
  const limit=p.maxClipDurationS||8,callMs=Math.min(2,limit)*1000;
  const fixed=new Map(),scenes=new Map(g.scenes.map(s=>[s.id,s]));
  for(const s of g.scenes) {
    if(s.eventPhase==='name_call') fixed.set(s.id,callMs);
    if(s.eventPhase==='closure') fixed.set(s.id,Math.min(4,limit)*1000);
  }
  for(const path of paths) {
    const obs=path.filter(id=>scenes.get(id).eventPhase==='response_observation');
    if(!obs.length) continue;
    if(!Number.isFinite(d01WindowS)||d01WindowS<=0) fail('D01 card observation window missing.');
    const total=Math.round(d01WindowS*1000),base=Math.floor(total/obs.length);
    if(base<1) fail('too many observation events for card window.');
    obs.forEach((id,i)=>{
      const ms=base+(i<total%obs.length?1:0);
      if(fixed.has(id)&&fixed.get(id)!==ms) fail('shared observation has incompatible path allocation.');
      fixed.set(id,ms);
    });
  }
  const nodes=['zero',...g.scenes.flatMap(s=>['in:'+s.id,'out:'+s.id])];
  const edges=[];
  const min=(a,b,n)=>edges.push([a,b,n]); // b >= a+n
  const eq=(a,b,n)=>{min(a,b,n);min(b,a,-n);};
  eq('zero','in:'+g.startSceneId,0);
  for(const t of g.transitions) eq('out:'+t.fromSceneId,'in:'+t.toSceneId,0);
  for(const s of g.scenes) {
    if(fixed.has(s.id)) eq('in:'+s.id,'out:'+s.id,fixed.get(s.id));
    else min('in:'+s.id,'out:'+s.id,Math.min(4,limit)*1000);
  }
  // Longest feasible difference bounds; positive cycles mean contradictory timing.
  function bounds(seed,reverse=false) {
    const d=new Map(nodes.map(n=>[n,-Infinity]));d.set(seed,0);
    const es=reverse?edges.map(([a,b,w])=>[b,a,w]):edges;
    for(let i=0;i<nodes.length;i++) {
      let changed=false;
      for(const [a,b,w] of es) if(d.get(a)+w>d.get(b)) {d.set(b,d.get(a)+w);changed=true;}
      if(!changed) return d;
      if(i===nodes.length-1) fail('incompatible event timing constraints; no event was moved or invented.');
    }
  }
  for(const id of g.endSceneIds.slice(1)) eq('out:'+g.endSceneIds[0],'out:'+id,0);
  const end='out:'+g.endSceneIds[0],early=bounds('zero');
  const target=p.targetDurationS,bounded=target>=120&&target<=180;
  const lo=p.acceptedDurationRangeS?.min??(bounded?Math.max(120,target-limit):Math.max(1,target-limit));
  const hi=p.acceptedDurationRangeS?.max??(bounded?Math.min(180,target+limit):target+limit);
  const total=Math.max(target*1000,lo*1000,early.get(end));
  if(!Number.isFinite(total)||total>hi*1000) fail('event/call/observation minimum exceeds accepted range.');
  eq('zero',end,total);
  const earliest=bounds('zero'),back=bounds('zero',true);
  const time=new Map(nodes.map(n=>[n,Math.floor((earliest.get(n)-back.get(n))/2)]));
  const clips=[],calls=[],budgets=[];
  for(const s of g.scenes) {
    const ms=time.get('out:'+s.id)-time.get('in:'+s.id);
    if(!Number.isFinite(ms)||ms<=0) fail('event duration is infeasible.');
    const n=Math.ceil(ms/(limit*1000)),base=Math.floor(ms/n);let pos=time.get('in:'+s.id);
    for(let i=0;i<n;i++) {
      const duration=base+(i<ms%n?1:0);
      const clip={id:`draft-${s.id}-${i+1}`,sceneId:s.id,orderInScene:i+1,targetDurationS:duration/1000,
        phase:s.eventPhase,startS:pos/1000,endS:(pos+duration)/1000};
      clips.push(clip);pos+=duration;
      if(s.eventPhase==='name_call') calls.push({clipId:clip.id,callEndS:duration/1000});
    }
    budgets.push({sceneId:s.id,targetDurationS:ms/1000,clipCount:n});
  }
  return {version:'1.0',targetDurationS:total/1000,maxClipDurationS:limit,observationWindowS:d01WindowS??null,
    callPrefixS:calls.length?callMs/1000:null,clips,d01CallTiming:calls,
    durationBudget:{scenes:budgets,paths:paths.map(sceneIds=>({sceneIds,targetDurationS:total/1000,
      clipCount:clips.filter(c=>sceneIds.includes(c.sceneId)).length}))}};
}

function validateEventResponseTiming(plan,graph,requiredWindow,options={}) {
  const paths=eventPaths(graph,options),calls=new Map((plan.d01CallTiming||[]).map(c=>[c.clipId,c.callEndS]));
  const fail=m=>{throw new Error('Structured response timing: '+m);};
  let alignedCallEnd;
  const tolerance=Number.EPSILON*Math.max(1,plan.clips.reduce((n,c)=>n+c.targetDurationS,0))*plan.clips.length;
  for(const path of paths) {
    let obs=0,callCount=0,time=0;
    for(const id of path) {
      const scene=graph.scenes.find(s=>s.id===id);
      const clips=plan.clips.filter(c=>c.sceneId===id).sort((a,b)=>a.orderInScene-b.orderInScene);
      if(scene.eventPhase==='name_call') {
        if(clips.length!==1||!calls.has(clips[0].id)||Math.abs(calls.get(clips[0].id)-clips[0].targetDurationS)>tolerance) fail('call must finish at the explicit call-event boundary.');
        callCount++;
        const end=time+calls.get(clips[0].id);
        if(alignedCallEnd != null && Math.abs(end-alignedCallEnd)>tolerance) fail('alternative observation windows must start at the same post-call boundary.');
        alignedCallEnd=end;
      } else if(clips.some(c=>calls.has(c.id))) fail('call timing outside name_call event.');
      if(scene.eventPhase==='response_observation') obs+=clips.reduce((n,c)=>n+c.targetDurationS,0);
      time+=clips.reduce((n,c)=>n+c.targetDurationS,0);
    }
    if(path.some(id=>graph.scenes.find(s=>s.id===id).behaviorIds.includes('D01')) &&
       (callCount!==1||obs+tolerance<requiredWindow)) fail('one call and complete contiguous card window are required.');
  }
}
module.exports={createEventDurationDraft,validateEventResponseTiming};
