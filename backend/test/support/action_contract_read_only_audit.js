'use strict';
// Forensic inspection of recorded JSON, NEVER a production validator/repair path.
// Walks the source's declared effects even when its action kind is invalid.
// Unknown initial facts stay unknown; no defaults or inferred prose states.
function inspect(value,request,{d01WindowS=10}={}) {
  const findings=[],seen=new Set(),add=(code,at,detail)=>{
    const k=JSON.stringify([code,at,detail]);if(!seen.has(k)){seen.add(k);findings.push({code,at,detail});}
  };
  const c=value.continuity,entities=new Map(c.entities.map(e=>[e.id,e])),initial=new Map();
  const properties=['location','posture','gazeTarget','status','heldBy','orientation'];
  function stateValue(property,v,at) {
    if(property==='posture'&&!['sitting','standing','kneeling','crouching','lying'].includes(v)) add('posture_enum',at,v);
    if(['heldBy','gazeTarget'].includes(property)&&v!=='none'&&!entities.has(v)) add('unregistered_state_target',at,v);
  }
  for(const f of c.initialState) {
    const k=f.entityId+'.'+f.property;
    if(initial.has(k))add('duplicate_initial_fact',k,f.value);
    if(!entities.has(f.entityId)||!properties.includes(f.property))add('invalid_initial_fact',k,f.value);
    initial.set(k,f.value);stateValue(f.property,f.value,k);
  }
  for(const e of c.entities)for(const p of ['child','adult'].includes(e.role)?['location','posture','gazeTarget']:e.role==='object'?['location','status']:[]) {
    if(!initial.has(e.id+'.'+p))add('missing_initial_fact',e.id+'.'+p,'No initial value supplied.');
  }
  const groups=[value.commonEvents,...value.alternatives.map(a=>a.events),value.closingEvents],all=groups.flat();
  const ids=new Set();
  for(const e of all) {
    if(ids.has(e.id))add('duplicate_event_id',e.id,e.id);ids.add(e.id);
    const p=e.production,t=[p.minDurationS,p.preferredDurationS,p.maxDurationS];
    if(t.some(n=>!Number.isFinite(n)||n<=0||Math.abs(n*1000-Math.round(n*1000))>1e-6)||t[0]>t[1]||t[1]>t[2])add('duration_bounds',e.id,t);
    if(!p.subjects.length||new Set(p.subjects).size!==p.subjects.length||p.subjects.some(id=>!entities.has(id)))add('subjects',e.id,p.subjects);
    if(['establish','hold','name_call'].includes(p.actionKind)&&p.effects.length)add('static_effects',e.id,{kind:p.actionKind,effects:p.effects});
    if(p.actionKind==='change'&&(!p.effects.length||new Set(p.effects.map(f=>f.entityId)).size!==1))add('change_effects',e.id,p.effects);
    if((e.eventPhase==='name_call')!==(p.actionKind==='name_call')||(e.eventPhase==='response_observation')!==(p.actionKind==='observe'))add('phase_kind',e.id,[e.eventPhase,p.actionKind]);
    const limit=request.production.maxClipDurationS;
    if((e.eventPhase!=='response_observation'||p.effects.length)&&p.maxDurationS>limit)add('atomic_clip_limit',e.id,p.maxDurationS);
    if((p.actionKind==='establish'&&p.maxDurationS>4)||(p.actionKind==='hold'&&p.maxDurationS>2))add('static_limit',e.id,p.maxDurationS);
    if(p.audio.kind==='silence'&&Object.keys(p.audio).length!==1)add('silence_fields',e.id,p.audio);
    if(p.audio.kind==='speech'&&(!entities.has(p.audio.speakerId)||!p.audio.text?.trim()))add('speech_identity',e.id,p.audio);
    if(e.eventPhase==='name_call') {
      if(t.some(n=>n!==2))add('call_duration',e.id,t);
      if(p.audio.kind!=='speech'||p.audio.speakerId!==c.nameCall?.speakerId||p.audio.text!==c.nameCall?.name)add('call_audio',e.id,p.audio);
    } else if(p.audio.kind==='speech'&&entities.get(p.audio.speakerId)?.role==='adult'&&e.behaviorIds.includes('D01'))add('extra_adult_speech',e.id,p.audio);
    for(const f of p.effects) {
      stateValue(f.property,f.from,e.id+'.effects.from.'+f.entityId+'.'+f.property);
      stateValue(f.property,f.to,e.id+'.effects.to.'+f.entityId+'.'+f.property);
      if(!p.subjects.includes(f.entityId)||!properties.includes(f.property)||f.from===f.to)add('invalid_effect',e.id,f);
    }
    for(const f of p.preconditions) stateValue(f.property,f.value,e.id+'.precondition.'+f.entityId+'.'+f.property);
  }
  const paths=value.alternatives.map((a,i)=>({name:'alternative_'+(i+1),events:[...value.commonEvents,...a.events,...value.closingEvents]}));
  const arrivals=new Map(),capacities=[];
  for(const {name,events} of paths) {
    const state=new Map(initial),signatures=new Set();let leftPrep=false,closing=false;
    const call=events.filter(e=>e.eventPhase==='name_call'),obs=events.filter(e=>e.eventPhase==='response_observation');
    if(call.length!==1)add('call_count',name,call.length);
    const ci=events.indexOf(call[0]);
    if(!obs.length||obs.some((e,i)=>events[ci+1+i]!==e))add('observation_order',name,obs.map(e=>e.id));
    for(const e of [...call,...obs])if(e.behaviorIds.length!==1||e.behaviorIds[0]!=='D01')add('d01_binding',e.id,e.behaviorIds);
    for(const e of events) {
      const p=e.production;
      if(e.eventPhase==='preparation'&&leftPrep)add('preparation_prefix',e.id,name);
      if(e.eventPhase!=='preparation')leftPrep=true;
      if(closing&&e.eventPhase!=='closure')add('closure_suffix',e.id,name);
      if(e.eventPhase==='closure')closing=true;
      const sig=JSON.stringify([p.actionKind,[...p.subjects].sort(),p.effects.map(f=>[f.entityId,f.property,f.from,f.to]).sort()]);
      if(!['name_call','response_observation'].includes(e.eventPhase)&&signatures.has(sig))add('duplicate_action',e.id,name);signatures.add(sig);
      const arrival=JSON.stringify([...state].sort());
      if(arrivals.has(e.id)&&arrivals.get(e.id)!==arrival)add('merge_state',e.id,name);arrivals.set(e.id,arrival);
      for(const f of p.preconditions) {
        const k=f.entityId+'.'+f.property;
        if(!state.has(k))add('unknown_precondition_state',e.id,{key:k,required:f.value});
        else if(state.get(k)!==f.value)add('precondition_mismatch',e.id,{key:k,declaredIncoming:state.get(k),required:f.value});
      }
      const changed=new Set();
      for(const f of p.effects) {
        const k=f.entityId+'.'+f.property;
        if(!state.has(k))add('effect_property_absent',e.id,{key:k,from:f.from});
        else if(state.get(k)!==f.from)add('effect_from_mismatch',e.id,{key:k,declaredIncoming:state.get(k),from:f.from});
        if(changed.has(k))add('duplicate_effect_property',e.id,k);changed.add(k);
      }
      // Replay supplied effects only, including invalid ones; never claim acceptance.
      for(const f of p.effects)state.set(f.entityId+'.'+f.property,f.to);
    }
    if(events.at(-1).eventPhase!=='closure')add('missing_closure',name,events.at(-1).id);
    const sum=(es,k)=>es.reduce((n,e)=>n+e.production[k],0),setup=events.filter(e=>e.eventPhase==='preparation');
    const statics=events.filter(e=>['establish','hold'].includes(e.production.actionKind));
    if(sum(statics,'preferredDurationS')>8)add('static_budget',name,sum(statics,'preferredDurationS'));
    if(sum(setup,'minDurationS')>Math.min(15,request.production.targetDurationS/10))add('setup_budget',name,sum(setup,'minDurationS'));
    if(sum(obs,'minDurationS')>d01WindowS||sum(obs,'maxDurationS')<d01WindowS)add('observation_capacity',name,{min:sum(obs,'minDurationS'),max:sum(obs,'maxDurationS'),required:d01WindowS});
    const effective=(e,k)=>['establish','hold'].includes(e.production.actionKind)?e.production.preferredDurationS:e.production[k];
    const max=events.reduce((n,e)=>n+effective(e,'maxDurationS'),0),min=events.reduce((n,e)=>n+effective(e,'minDurationS'),0);
    const goal=request.production.targetDurationS,pad=request.production.maxClipDurationS,range=request.production.acceptedDurationRangeS??{min:goal>=120&&goal<=180?Math.max(120,goal-pad):goal-pad,max:goal>=120&&goal<=180?Math.min(180,goal+pad):goal+pad};
    if(max<range.min||min>range.max)add('path_capacity',name,{min,max,accepted:range,alsoBelow120:max<120});
    capacities.push({path:name,min,max,observationMin:sum(obs,'minDurationS'),observationMax:sum(obs,'maxDurationS'),requiredObservation:d01WindowS,accepted:range});
  }
  return {method:'Independent read-only forensic checks, NOT production acceptance. Ledger follows supplied effects even after invalid kind; downstream mismatches refer to that declared ledger. Missing initial values stay unknown, never defaulted. Capacity bounds ignore other violations and are only impossibility proofs, not feasible plans.',findings,capacities};
}
module.exports={inspect};
