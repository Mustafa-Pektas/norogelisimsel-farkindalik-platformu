'use strict';

// v2: explicit atomic actions, bounded production time and a state ledger.
// This verifies declared structure, not the truth/realism of natural-language prose.
const string={type:'string'},number={type:'number'};
const stateProperties=['location','posture','gazeTarget','status','heldBy','orientation'];
const initialStateDescription='Complete initial state ledger: for EVERY child and adult entity include THREE separate facts: location, posture, gazeTarget. For EVERY object include TWO separate facts: location, status. A status such as on_floor is NOT a location fact. Include initial values for every property later used by a precondition or effect.from (including heldBy/orientation). Entity IDs must match entities. Do not infer missing facts from appearance or narrative.';
const factSchema={type:'object',properties:{entityId:{...string,description:'Registered entity ID; one fact per entityId/property pair.'},property:{type:'string',enum:stateProperties},value:{...string,description:'Nonempty exact state value. posture: sitting/standing/kneeling/crouching/lying only; gazeTarget and heldBy: registered entity ID or none. No pending/resting pseudo-state for these properties.'}},required:['entityId','property','value']};
const factsSchema={type:'array',items:factSchema};
const continuitySchema={type:'object',properties:{
  entities:{type:'array',description:'Nonempty catalog with globally unique nonempty IDs. Appearance is immutable colour/shape/clothing, not current posture, position or assembled state.',items:{type:'object',properties:{id:string,role:{type:'string',enum:['child','adult','object','environment']},appearance:string},required:['id','role','appearance']}},
  initialState:{...factsSchema,description:initialStateDescription},
  nameCall:{type:'object',properties:{speakerId:string,childId:string,name:string},required:['speakerId','childId','name']},
},required:['entities','initialState']};
const productionSchema={type:'object',description:'Event phase is narrative function, actionKind is state behaviour. preparation/play/continuation/closure may use change. Only name_call phase <-> name_call kind and response_observation phase <-> observe kind are coupled.',properties:{
  actionKind:{type:'string',enum:['establish','hold','change','name_call','observe'],description:'establish/hold/name_call MUST have effects: []. change MUST have nonempty effects for one coherent action, including related changes to multiple registered entities. observe may have empty effects or explicit visible response effects; do not change its kind to change.'},
  subjects:{type:'array',items:string,description:'Nonempty unique registered entity IDs; include every entity changed by effects.'},
  minDurationS:{...number,description:'Positive seconds, at most three decimal places; min <= preferred <= max.'},
  preferredDurationS:{...number,description:'Realistic action preference within bounds. establish/hold are fixed at this value by the scheduler; never padded.'},
  maxDurationS:{...number,description:'Atomic changes must fit request clip limit. establish <= 4, hold <= 2. Only observe with empty effects may exceed the clip limit. name_call min/preferred/max are all exactly 2 seconds.'},
  preconditions:{...factsSchema,description:'May be empty. Every supplied fact must exactly match state arriving from initialState plus prior explicit effects on this path.'},
  effects:{type:'array',description:'[] for establish/hold/name_call. Nonempty for change, covering all related changes of one coherent action across registered entities (multiple properties allowed). Every effect entity must be in subjects; entityId/property must already exist, from must exactly match prior state, to must differ, each property changes at most once in an event. Observe effects allowed only within one clip. No implicit state creation.',items:{type:'object',properties:{entityId:string,property:{type:'string',enum:stateProperties},from:string,to:string},required:['entityId','property','from','to']}},
  audio:{type:'object',description:'Silence: exactly {kind:"silence"}, OMIT speakerId/text. Speech: kind, registered speakerId, nonempty text required. name_call: exactly continuity.nameCall speaker/name, once; no adult speech elsewhere in D01.',properties:{kind:{type:'string',enum:['silence','speech']},speakerId:string,text:string},required:['kind']},
},required:['actionKind','subjects','minDurationS','preferredDurationS','maxDurationS','preconditions','effects','audio']};
const fail=m=>{throw new Error('Action contract: '+m);};
const obj=x=>x&&typeof x==='object'&&!Array.isArray(x);
const text=x=>typeof x==='string'&&x.trim().length>0;
function keys(x,allowed) {return obj(x)&&Object.keys(x).every(k=>allowed.includes(k));}
function stateKey(f) {return f.entityId+'.'+f.property;}
function facts(value,entities) {
  if(!Array.isArray(value)||!value.length) fail('complete state facts required.');
  const map=new Map();
  for(const f of value) {
    if(!keys(f,['entityId','property','value'])||!entities.has(f.entityId)||
      !stateProperties.includes(f.property)||!text(f.value)||map.has(stateKey(f))) fail('invalid/duplicate state fact.');
    if(f.property==='posture'&&!['sitting','standing','kneeling','crouching','lying'].includes(f.value)) fail('unknown posture.');
    if(['gazeTarget','heldBy'].includes(f.property)&&f.value!=='none'&&!entities.has(f.value)) fail('state target must name a registered entity.');
    map.set(stateKey(f),f.value);
  }
  return map;
}
function same(a,b) {return a.size===b.size&&[...a].every(([k,v])=>b.get(k)===v);}
function validateActionGraph(g,paths,{maxClipDurationS=8,targetDurationS}={}) {
  const c=g.continuity;
  if(!keys(c,['entities','initialState','nameCall'])||!Array.isArray(c.entities)||!c.entities.length) fail('continuity catalog required.');
  const entities=new Map();
  const missing=[];
  for(const e of c.entities) {
    if(!keys(e,['id','role','appearance'])||!text(e.id)||!text(e.appearance)||!['child','adult','object','environment'].includes(e.role)||entities.has(e.id)) fail('entity identity/appearance required.');
    entities.set(e.id,e);
  }
  const initial=facts(c.initialState,entities),states=new Map();
  for(const e of c.entities) {
    const required=['child','adult'].includes(e.role)?['location','posture','gazeTarget']:e.role==='object'?['location','status']:[];
    missing.push(...required.filter(p=>!initial.has(e.id+'.'+p)).map(p=>e.id+'.'+p));
  }
  if(missing.length) fail('initialState missing required facts: '+missing.join(', ')+'. Supply explicit facts; status/appearance/narrative do not replace location, posture or gazeTarget.');
  if(c.nameCall&&(!keys(c.nameCall,['speakerId','childId','name'])||entities.get(c.nameCall.speakerId)?.role!=='adult'||
    entities.get(c.nameCall.childId)?.role!=='child'||!text(c.nameCall.name))) fail('name-call identity invalid.');
  const signatures=new Map();
  for(const s of g.scenes) {
    const p=s.production;
    if(!keys(p,Object.keys(productionSchema.properties))||!['establish','hold','change','name_call','observe'].includes(p.actionKind)||
       !Array.isArray(p.subjects)||!p.subjects.length||new Set(p.subjects).size!==p.subjects.length||p.subjects.some(id=>!entities.has(id))) fail('atomic action/subjects missing: '+s.id);
    const times=[p.minDurationS,p.preferredDurationS,p.maxDurationS];
    if(times.some(n=>!Number.isFinite(n)||n<=0||Math.abs(n*1000-Math.round(n*1000))>1e-6)||times[0]>times[1]||times[1]>times[2]) fail('ordered millisecond duration bounds required: '+s.id);
    if(!Array.isArray(p.preconditions)||!Array.isArray(p.effects)||p.effects.some(e=>!obj(e))) fail('preconditions/effects required: '+s.id);
    if(['establish','hold','name_call'].includes(p.actionKind)&&p.effects.length) fail('static/call action cannot silently change state: '+s.id);
    if(p.actionKind==='change'&&!p.effects.length) fail('concrete change action needs a visible effect: '+s.id);
    if((s.eventPhase==='name_call')!==(p.actionKind==='name_call')||(s.eventPhase==='response_observation')!==(p.actionKind==='observe')) fail('action kind/phase mismatch: '+s.id);
    if(s.eventPhase!=='response_observation'&&p.maxDurationS>maxClipDurationS) fail('split compound actions into atomic events, not duration-filling clips: '+s.id);
    if(s.eventPhase==='response_observation'&&p.effects.length&&p.maxDurationS>maxClipDurationS) fail('state-changing observation must fit one clip: '+s.id);
    if(p.actionKind==='establish'&&p.maxDurationS>4) fail('establishing shot cannot stretch beyond 4 production seconds.');
    if(p.actionKind==='hold'&&p.maxDurationS>2) fail('non-observation hold cannot fill duration beyond 2 seconds.');
    if(!keys(p.audio,['kind','speakerId','text'])||!['silence','speech'].includes(p.audio.kind)) fail('explicit audio required: '+s.id);
    if(p.audio.kind==='silence'&&Object.keys(p.audio).length!==1) fail('silence cannot carry hidden speech.');
    if(p.audio.kind==='speech'&&(!entities.has(p.audio.speakerId)||!text(p.audio.text))) fail('speech speaker/text missing.');
    if(s.eventPhase==='name_call') {
      if(!c.nameCall||p.audio.kind!=='speech'||p.audio.speakerId!==c.nameCall.speakerId||p.audio.text!==c.nameCall.name) fail('call audio must be exactly the registered name.');
      const seconds=Math.min(2,maxClipDurationS);
      if(times.some(n=>n!==seconds)) fail('D01 call production duration is fixed; do not change it.');
    } else if(p.audio.kind==='speech'&&entities.get(p.audio.speakerId).role==='adult'&&s.behaviorIds.includes('D01')) fail('do not add an adult instruction/name repetition in D01.');
    const signature=JSON.stringify([p.actionKind,[...p.subjects].sort(),p.effects.map(e=>[e.entityId,e.property,e.from,e.to]).sort()]);
    signatures.set(s.id,signature);
  }
  for(const path of paths) {
    let current=new Map(initial); const seen=new Set();
    for(const id of path) {
      const s=g.scenes.find(s=>s.id===id),p=s.production;
      if(!['response_observation','name_call'].includes(s.eventPhase)&&seen.has(signatures.get(id))) fail('duplicate action/state transition cannot fill duration: '+id);
      seen.add(signatures.get(id));
      const previous=states.get(id);
      if(previous&&!same(current,previous.before)) {
        const differences=[...current.keys()].filter(key=>current.get(key)!==previous.before.get(key));
        fail('branch merge contradicts state: '+id+' ('+differences.map(key=>key+': '+previous.before.get(key)+' / '+current.get(key)).join(', ')+')');
      }
      if(p.preconditions.length) {
        const required=facts(p.preconditions,entities);
        const mismatch=[...required].find(([key,value])=>current.get(key)!==value);
        if(mismatch) {
          const [key,value]=mismatch;
          fail('unearned initial state/precondition: '+id+' '+key+' (incoming '+(current.get(key)??'undefined')+', required '+value+')');
        }
      }
      const before=new Map(current),changed=new Set();
      for(const e of p.effects) {
        const k=stateKey(e);
        if(!keys(e,['entityId','property','from','to'])||!p.subjects.includes(e.entityId)||!text(e.from)||!text(e.to)||!before.has(k)||e.from===e.to||before.get(k)!==e.from||changed.has(k)) fail('effect lacks a prior causal state: '+id+' '+k+' (incoming '+(before.get(k)??'undefined')+', from '+e.from+', to '+e.to+')');
        changed.add(k);current.set(k,e.to);
      }
      // Validate enum/reference values after all explicit changes.
      facts(c.initialState.map(f=>({...f,value:current.get(stateKey(f))})),entities);
      states.set(id,{before,after:new Map(current)});
    }
  }
  for(const path of paths) {
    const scenes=path.map(id=>g.scenes.find(s=>s.id===id));
    let leftPreparation=false,leftClosing=false;
    for(const s of scenes) {
      if(s.eventPhase!=='preparation') leftPreparation=true;
      else if(leftPreparation) fail('preparation must be a short prefix.');
      if(s.eventPhase==='closure') leftClosing=true;
      else if(leftClosing) fail('split continuation from the terminal closure sequence.');
    }
    if(scenes.filter(s=>['establish','hold'].includes(s.production.actionKind)).reduce((n,s)=>n+s.production.preferredDurationS,0)>8) fail('static non-observation shots cannot fill the target.');
    const setup=scenes.filter(s=>s.eventPhase==='preparation').reduce((n,s)=>n+s.production.minDurationS,0);
    const cap=Math.min(15,(targetDurationS??150)/10);
    if(setup>cap) fail('preparation minimum exceeds short setup budget; use actual play/continuation actions.');
  }
  return {entities,states};
}
function renderState(facts) {const groups=new Map();for(const f of [...facts].sort((a,b)=>stateKey(a)<stateKey(b)?-1:stateKey(a)>stateKey(b)?1:0)) {if(!groups.has(f.entityId)) groups.set(f.entityId,[]);groups.get(f.entityId).push(`${f.property}=${f.value}`);}return [...groups].map(([id,values])=>`${id}: ${values.join('; ')}`).join('\n');}
function commonText(g) {return g.continuity.entities.map(e=>`${e.id} [${e.role}]: ${e.appearance}`).join('\n')+'\nCurrent posture, position and object assembly come ONLY from each clip state; do not impose future states.';}
function contentFor(g,s,before,after) {
  const p=s.production,active=new Set([...p.subjects,...g.continuity.entities.filter(e=>['child','adult'].includes(e.role)).map(e=>e.id)]);
  return {plannedAction:s.description,initialState:renderState(before.filter(f=>active.has(f.entityId))),finalState:renderState(after.filter(f=>active.has(f.entityId))),
    productionPrompt:`${s.title}: ${s.description}\nComplete scene state before this action:\n${renderState(before)}\nApply only the declared state transition from Initial state to Final state; all other registered facts stay unchanged.`,
    voiceoverInstructions:p.audio.kind==='silence'?'Silence. No speech, narrator, music or added sound effects.':
      `${p.audio.speakerId} says exactly ${JSON.stringify(p.audio.text)} once.${s.eventPhase==='name_call'?` The name call ends at ${p.preferredDurationS} s in this clip; no second call or instruction.`:''}`};
}
function validateActionPlan(plan,input,draft) {
  if(input.graph.eventStructureVersion!=='2.0') return;
  if(plan.continuityNotes!==draft.continuityNotes||plan.visualSuggestions!==draft.visualSuggestions) fail('shared appearance/continuity text must copy the authoritative catalog.');
  for(const slot of draft.clips) {
    const clip=plan.clips.find(c=>c.id===slot.id);
    if(clip?.extraStimulusStartS!=null) fail('unplanned extra stimulus is outside the declared action/audio contract: '+slot.id);
    for(const [key,value] of Object.entries(slot.content)) if(clip?.[key]!==value) fail('clip changed authoritative action/state/audio: '+slot.id+'.'+key);
  }
}
module.exports={continuitySchema,productionSchema,validateActionGraph,renderState,commonText,contentFor,validateActionPlan};
