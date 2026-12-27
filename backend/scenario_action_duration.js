'use strict';
const {validateActionGraph,commonText,contentFor}=require('./scenario_action_contract');

function createActionDurationDraft(input,paths,{d01WindowS,budgetOnly=false}={}) {
  const g=input.graph,p=input.request.production,limit=p.maxClipDurationS||8;
  const ledger=budgetOnly?null:validateActionGraph(g,paths,{maxClipDurationS:limit,targetDurationS:p.targetDurationS});
  const fail=m=>{throw new Error('Action duration: '+m);};
  const nodes=['zero',...g.scenes.flatMap(s=>['in:'+s.id,'out:'+s.id])],edges=[];
  const min=(a,b,n)=>edges.push([a,b,n]);
  const eq=(a,b,n)=>{min(a,b,n);min(b,a,-n);};
  const bounded=(a,b,lo,hi)=>{min(a,b,lo);min(b,a,-hi);};
  const ms=n=>Math.round(n*1000);
  eq('zero','in:'+g.startSceneId,0);
  for(const e of g.transitions) eq('out:'+e.fromSceneId,'in:'+e.toSceneId,0);
  for(const s of g.scenes) {
    if(['establish','hold'].includes(s.production.actionKind)) eq('in:'+s.id,'out:'+s.id,ms(s.production.preferredDurationS));
    else bounded('in:'+s.id,'out:'+s.id,ms(s.production.minDurationS),ms(s.production.maxDurationS));
  }
  for(const id of g.endSceneIds.slice(1)) eq('out:'+g.endSceneIds[0],'out:'+id,0);
  for(const path of paths) {
    const scenes=path.map(id=>g.scenes.find(s=>s.id===id));
    const prep=scenes.filter(s=>s.eventPhase==='preparation');
    if(prep.length) bounded('in:'+prep[0].id,'out:'+prep.at(-1).id,0,ms(Math.min(15,p.targetDurationS/10)));
    const obs=scenes.filter(s=>s.eventPhase==='response_observation');
    if(obs.length) {
      if(!(d01WindowS>0)) fail('card observation window missing.');
      eq('in:'+obs[0].id,'out:'+obs.at(-1).id,ms(d01WindowS));
    }
  }
  function bounds(seed) {
    const d=new Map(nodes.map(n=>[n,-Infinity]));d.set(seed,0);
    for(let i=0;i<nodes.length;i++) {
      let changed=false;
      for(const [a,b,w] of edges) if(d.get(a)+w>d.get(b)) {d.set(b,d.get(a)+w);changed=true;}
      if(!changed) return d;
      if(i===nodes.length-1) fail('event duration bounds, preparation or observation constraints conflict; no padding was added.');
    }
  }
  const end='out:'+g.endSceneIds[0],lower=bounds('zero').get(end),upper=-bounds(end).get('zero');
  const target=p.targetDurationS,pad=p.maxClipDurationS||8,boundedTarget=target>=120&&target<=180;
  const range=p.acceptedDurationRangeS??{min:boundedTarget?Math.max(120,target-pad):Math.max(1,target-pad),max:boundedTarget?Math.min(180,target+pad):target+pad};
  const lo=Math.max(ms(range.min),lower),hi=Math.min(ms(range.max),upper);
  if(lo>hi) fail(`insufficient concrete action capacity or excessive minimum: feasible ${lower/1000}–${upper/1000}s, accepted ${range.min}–${range.max}s. Generate adequate structured actions; do not stretch static setup or invent repetitions.`);
  const total=Math.max(lo,Math.min(ms(target),hi));eq('zero',end,total);
  // Preserve establishing/holding and closing preferences first. Flexible *real*
  // actions absorb only their declared bounded slack; no blind midpoint split.
  const ordered=[...g.scenes].sort((a,b)=>priority(a)-priority(b));
  function priority(s) {return ['establish','hold','name_call'].includes(s.production.actionKind)?0:s.eventPhase==='closure'?1:s.eventPhase==='response_observation'?2:3;}
  for(const s of ordered) {
    const a='in:'+s.id,b='out:'+s.id,low=bounds(a).get(b),high=-bounds(b).get(a);
    const preferred=ms(s.production.preferredDurationS),chosen=Math.max(low,Math.min(preferred,high));
    eq(a,b,chosen);bounds('zero');
  }
  const time=bounds('zero'),clips=[],calls=[],sceneBudgets=[];
  for(const s of g.scenes) {
    let pos=time.get('in:'+s.id);const duration=time.get('out:'+s.id)-pos;
    const count=Math.ceil(duration/(limit*1000)),base=Math.floor(duration/count),extra=duration%count;
    if(!budgetOnly&&count>1&&s.production.effects.length) fail('state-changing action requires an atomic single clip: '+s.id);
    for(let i=0;i<count;i++) {
      const length=base+(i<extra?1:0);
      const clip={id:`draft-${s.id}-${i+1}`,sceneId:s.id,orderInScene:i+1,targetDurationS:length/1000,
        phase:s.eventPhase,startS:pos/1000,endS:(pos+length)/1000,...(budgetOnly?{}:{content:contentFor(g,s,...['before','after'].map(key=>g.continuity.initialState.map(f=>({...f,value:ledger.states.get(s.id)[key].get(f.entityId+'.'+f.property)}))))})};
      clips.push(clip);pos+=length;
      if(s.eventPhase==='name_call') calls.push({clipId:clip.id,callEndS:length/1000});
    }
    sceneBudgets.push({sceneId:s.id,targetDurationS:duration/1000,clipCount:count});
  }
  return {version:'2.0',targetDurationS:total/1000,maxClipDurationS:limit,observationWindowS:d01WindowS??null,
    callPrefixS:calls.length?Math.min(2,limit):null,...(budgetOnly?{}:{continuityNotes:commonText(g)}),
    visualSuggestions:'Use the registered appearance and each clip state. Do not invent object, posture or position changes.',
    clips,d01CallTiming:calls,durationBudget:{scenes:sceneBudgets,paths:paths.map(sceneIds=>({sceneIds,targetDurationS:total/1000,clipCount:clips.filter(c=>sceneIds.includes(c.sceneId)).length}))}};
}
module.exports={createActionDurationDraft};
