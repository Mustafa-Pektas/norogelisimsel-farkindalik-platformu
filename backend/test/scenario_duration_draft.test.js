const test = require('node:test');
const assert = require('node:assert/strict');
const { createDurationDraft, validateDurationDraft } = require('../scenario_duration_draft');
const { durationDraftFor, buildPlanPrompts, validatePlan } = require('../scenario_clip_generation');
const { loadCard, createScenarioInputHandler } = require('../scenario_input_generation');
const { EventEmitter } = require('node:events');
const existing = require('./fixtures/duration_draft_existing_d01.json');
const reported = require('./fixtures/reported_shared_call_1795342168250066.json');
let card;
test.before(async () => { card = await loadCard(existing.request); });

function fill(draft, input = existing) {
  return {schemaVersion:'1.1',planId:input.planId,scenarioId:input.graph.scenarioId,
    ageGroup:input.request.ageGroup,authoringNote:'Controlled text fill, not a provider output.',
    continuityNotes:'Same room and child.',visualSuggestions:'Controlled visual suggestion.',
    d01CallTiming:structuredClone(draft.d01CallTiming),durationBudget:structuredClone(draft.durationBudget),
    clips:draft.clips.map(c=>({id:c.id,sceneId:c.sceneId,orderInScene:c.orderInScene,targetDurationS:c.targetDurationS,
      plannedAction:'Distinct controlled event '+c.id,initialState:'Before '+c.id,finalState:'After '+c.id,
      productionPrompt:'Controlled visual '+c.id,voiceoverInstructions:'Separate audio instructions.'}))};
}

// Exact supplied narrative; request metadata is controlled scaffolding, not a recovered HTTP request.
function reportedInput() {
  return {planId:'generated-reported-shared-call',request:{requestVersion:'3.0',behaviors:[{behaviorId:'D01',cardVersion:'0.2'}],
    ageGroup:{contractVersion:'1.0',id:'24_36'},sceneContext:'Controlled request for recorded narrative.',
    production:{structure:'branched',targetDurationS:150,maxClipDurationS:8,acceptedDurationRangeS:{min:120,max:180}}},
    graph:{schemaVersion:'1.2',scenarioId:'generated-1795342168250066-1',title:'İsme tepki verme senaryo taslağı',language:'tr',
      ageGroup:{contractVersion:'1.0',id:'24_36'},behaviorId:'D01',cardVersion:'0.2',behaviors:[{behaviorId:'D01',cardVersion:'0.2'}],
      startSceneId:'start',scenes:[{id:'start',description:reported.commonStart,behaviorIds:['D01']},
        ...reported.alternatives.flatMap((a,i)=>[
          {id:`alternative_${i+1}`,description:a.continuation,behaviorIds:a.behaviorIds},
          {id:`ending_${i+1}`,description:a.ending,behaviorIds:a.behaviorIds}])],
      transitions:reported.alternatives.flatMap((a,i)=>[
        {fromSceneId:'start',toSceneId:`alternative_${i+1}`,description:a.continuation,label:a.title},
        {fromSceneId:`alternative_${i+1}`,toSceneId:`ending_${i+1}`,description:a.ending,label:'Bitiş'}]),
      endSceneIds:reported.alternatives.map((_,i)=>`ending_${i+1}`)}};
}

test('Reported normal narrative: one shared terminal utterance, references never create calls, graph unchanged', async () => {
  const input=reportedInput(), original=JSON.stringify(input);
  const {validateNarrative}=require('../scenario_input_generation');
  assert.deepEqual(validateNarrative(JSON.stringify(reported),input.request),reported);
  const draft=durationDraftFor(input,card);
  assert.equal(JSON.stringify(input),original);
  assert.equal(draft.d01CallTiming.length,1);
  const call=draft.d01CallTiming[0], slot=draft.clips.find(c=>c.id===call.clipId);
  assert.equal(slot.sceneId,'start');assert.equal(slot.phase,'shared_call');
  assert.equal(slot.startS+call.callEndS,slot.endS);
  assert.equal(draft.clips.filter(c=>c.sceneId==='start').at(-1).id,slot.id);
  for(const path of draft.durationBudget.paths) {
    assert.equal(path.targetDurationS,150);
    assert.equal(draft.clips.filter(c=>path.sceneIds.includes(c.sceneId) && draft.d01CallTiming.some(t=>t.clipId===c.id)).length,1);
  }
  for(const id of ['alternative_1','alternative_2']) {
    const observation=draft.clips.filter(c=>c.sceneId===id && c.phase==='response_observation');
    assert.equal(observation[0].startS,slot.endS);
    assert.equal(observation.at(-1).endS,slot.endS+10);
  }
  validatePlan(JSON.stringify(fill(draft,input)),input,card);
  class Response extends EventEmitter {status(n){this.statusCode=n;return this;} json(b){this.body=b;}}
  const res=new Response();let calls=0;
  await createScenarioInputHandler({clipPlan:true,modelName:'controlled',generate:async(_name,prompts)=>{
    calls++;assert.deepEqual(JSON.parse(prompts.user).graph,input.graph);
    return JSON.stringify(fill(JSON.parse(prompts.user).durationDraft,input));
  }})({body:input},res);
  assert.equal(calls,1);assert.equal(res.statusCode ?? 200,200);assert.equal(res.body.success,true);
});

test('Utterance grammar is independent of child name; quoted/unquoted and past-call references', () => {
  for(const utterance of ['Anne bir kez “Ece” der.','Baba bir kez Ali der.',"Anne çocuğun adını doğal sesle bir kez söyler."]) {
    const input=reportedInput();input.graph.scenes[0].description=utterance;
    input.graph.scenes[1].description='Anne adını söyledikten sonra çocuk ona yönelir.';
    input.graph.scenes[3].description='Anne seslendiğinde çocuk oynamaya devam eder.';
    assert.equal(durationDraftFor(input,card).d01CallTiming.length,1);
  }
});

test('Missing, partial, duplicate, repeated and out-of-episode actual calls stop without provider', async () => {
  const mutations=[
    i=>i.graph.scenes[0].description='Çocuk oynar; çağrının nerede olduğu belirtilmemiştir.',
    i=>{i.graph.scenes[0].description='Çocuk oynar.';i.graph.scenes[1].description='Anne adını söyler.';},
    i=>i.graph.scenes[1].description='Anne adını söyler. Çocuk ona yönelir.',
    i=>i.graph.scenes[0].description='Anne adını söyler. Anne adını tekrar söyler.',
    i=>i.graph.scenes[0].description='Anne adını iki kez söyler.',
    i=>i.graph.scenes[2].description='Anne adını söyler. Oyun biter.',
    i=>i.graph.scenes[0].description='Anne belki adını söyler.',
    i=>i.graph.scenes[1].description='Anne adını söyleyebilir. Çocuk ona bakar.',
  ];
  for(const mutate of mutations) {
    const input=reportedInput();mutate(input);
    assert.throws(()=>durationDraftFor(input,card),/placement|ambiguous|call location/);
    class Response extends EventEmitter {status(n){this.statusCode=n;return this;} json(b){this.body=b;}}
    const res=new Response();let count=0;
    await createScenarioInputHandler({clipPlan:true,modelName:'controlled',generate:async()=>{count++;}})({body:input},res);
    assert.equal(count,0);assert.equal(res.statusCode,400);assert.equal(res.body.code,'duration_draft_infeasible');
  }
  // Existing alternative-local explicit calls stay in alternatives, one per path.
  const input=reportedInput();input.graph.scenes[0].description='Çocuk sessizce oynar.';
  input.graph.scenes[1].description='Anne adını söyler. Çocuk ona yönelir.';
  input.graph.scenes[3].description='Anne adını söyler. Çocuk oynamaya devam eder.';
  const draft=durationDraftFor(input,card);
  assert.deepEqual(draft.d01CallTiming.map(c=>draft.clips.find(s=>s.id===c.clipId).sceneId),['alternative_1','alternative_2']);
  validatePlan(JSON.stringify(fill(draft,input)),input,card);
});

test('Existing D01 graph: deterministic 150s per path, shared scene once, fixed card window', () => {
  const before=JSON.stringify(existing), draft=durationDraftFor(existing,card);
  assert.deepEqual(draft,durationDraftFor(existing,card));
  assert.equal(JSON.stringify(existing),before);
  assert.deepEqual(draft.durationBudget.scenes.map(s=>s.targetDurationS),[67,12,71,12,71]);
  assert.deepEqual(draft.durationBudget.paths.map(p=>p.targetDurationS),[150,150]);
  assert.deepEqual(draft.durationBudget.paths.map(p=>p.clipCount),[21,21]);
  assert.equal(draft.clips.filter(c=>c.sceneId==='start').length,9);
  assert.equal(draft.clips.length,33); // 9 shared + 2*2 observation + 2*10 continuation/closure.
  assert.ok(draft.clips.every(c=>c.targetDurationS>0 && c.targetDurationS<=8));
  assert.equal(draft.observationWindowS,10);
  const calls=draft.d01CallTiming.map(c=>{
    const clip=draft.clips.find(s=>s.id===c.clipId);return clip.startS+c.callEndS;
  });
  assert.deepEqual(calls,[69,69]);
  for(const id of ['alternative_1','alternative_2']) {
    const observation=draft.clips.filter(c=>c.sceneId===id);
    assert.equal(observation.at(-1).endS,79);
    assert.ok(observation.every(c=>c.phase==='call_response_observation'));
  }
  for(const id of ['ending_1','ending_2']) {
    const tail=draft.clips.filter(c=>c.sceneId===id);
    assert.equal(tail[0].startS,79);assert.equal(tail.at(-1).phase,'closure');assert.equal(tail.at(-1).endS,150);
  }
  validatePlan(JSON.stringify(fill(draft)),existing,card);
});

test('120/150/180 and clip limits change play allocation, never stretch observation', () => {
  for(const total of [120,150,180]) for(const limit of [1,2,3,8]) {
    const i=structuredClone(existing);Object.assign(i.request.production,{targetDurationS:total,maxClipDurationS:limit});
    const draft=durationDraftFor(i,card);
    assert.ok(draft.durationBudget.paths.every(p=>p.targetDurationS===total));
    assert.ok(draft.clips.every(c=>c.targetDurationS<=limit));
    for(const id of ['alternative_1','alternative_2']) {
      const slots=draft.clips.filter(c=>c.sceneId===id);
      assert.equal(Math.round((slots.reduce((s,c)=>s+c.targetDurationS,0)-draft.callPrefixS)*1000),10000);
    }
  }
  const revised={...card,commonRules:card.commonRules.replaceAll('10 saniye','13 saniye')};
  const draft=durationDraftFor(existing,revised);
  assert.equal(draft.observationWindowS,13);
  assert.equal(draft.durationBudget.scenes.find(s=>s.sceneId==='alternative_1').targetDurationS,15);
});

test('Model receives fixed identities/times; within-range reallocation, omission and call changes fail', () => {
  const draft=durationDraftFor(existing,card), payload=JSON.parse(buildPlanPrompts(existing,card).user);
  assert.deepEqual(payload.durationDraft,draft);
  assert.deepEqual(payload.graph,existing.graph);
  for(const mutate of [
    p=>p.clips[0].id+='-renamed', p=>p.clips[0].orderInScene++,
    p=>p.clips.pop(),p=>p.clips.push(p.clips[0]),
    p=>{p.clips[0].targetDurationS-=1;p.clips[1].targetDurationS+=1;},
    p=>p.d01CallTiming[0].callEndS+=1,
  ]) {
    const p=fill(draft);mutate(p);assert.throws(()=>validateDurationDraft(p,draft),/draft mismatch/);
  }
});

test('Shared call stays at shared scene end, with exactly card-window observation in branches', () => {
  const i=structuredClone(existing);
  i.graph.scenes[0].description='Anne adını söyler.';
  i.graph.scenes[1].description='Başını anneye çevirir.';
  i.graph.scenes[3].description='Oyuna odaklanır.';
  const draft=durationDraftFor(i,card);
  assert.equal(draft.d01CallTiming.length,1);
  const call=draft.d01CallTiming[0], slot=draft.clips.find(c=>c.id===call.clipId);
  assert.equal(slot.endS,slot.startS+call.callEndS);
  const branch=draft.clips.filter(c=>c.sceneId==='alternative_1');
  assert.equal(branch[0].startS,slot.endS);
  assert.equal(branch.at(-1).endS-branch[0].startS,10);
});

test('Generic DAG unequal branches and merge share boundaries and each sum to target', () => {
  const i={request:{behaviorId:'D02',production:{targetDurationS:150,maxClipDurationS:8}},
    graph:{behaviorId:'D02',startSceneId:'s',endSceneIds:['e'],
      scenes:['s','a','b','c','m','e'].map(id=>({id,description:'Scene action'})),
      transitions:[['s','a'],['s','b'],['a','m'],['b','c'],['c','m'],['m','e']].map(([fromSceneId,toSceneId])=>({fromSceneId,toSceneId}))}};
  const draft=createDurationDraft(i);
  assert.ok(draft.durationBudget.paths.every(p=>p.targetDurationS===150));
  assert.equal(draft.durationBudget.scenes.filter(s=>s.sceneId==='m').length,1);
  assert.equal(new Set(draft.clips.map(c=>c.id)).size,draft.clips.length);
});

test('Impossible range and positive-duration shortcuts stop before provider; targetless unchanged', async () => {
  const i=structuredClone(existing);i.request.production={...i.request.production,targetDurationS:10,acceptedDurationRangeS:{min:8,max:11}};
  assert.throws(()=>durationDraftFor(i,card),/exceeds accepted range/);
  class Response extends EventEmitter {status(n){this.statusCode=n;return this;} json(b){this.body=b;}}
  const res=new Response();let calls=0;
  await createScenarioInputHandler({clipPlan:true,modelName:'controlled',generate:async()=>{calls++;throw Error('must not run');}})({body:i},res);
  assert.equal(calls,0);assert.equal(res.statusCode,400);assert.equal(res.body.code,'duration_draft_infeasible');
  const shortcut={request:{behaviorId:'D02',production:{targetDurationS:150,maxClipDurationS:8}},graph:{
    behaviorId:'D02',startSceneId:'s',endSceneIds:['e'],scenes:['s','a','e'].map(id=>({id,description:'Action'})),
    transitions:[['s','a'],['s','e'],['a','e']].map(([fromSceneId,toSceneId])=>({fromSceneId,toSceneId}))}};
  assert.throws(()=>createDurationDraft(shortcut),/positive scene durations/);
  const legacy=structuredClone(existing);delete legacy.request.production;
  assert.equal(durationDraftFor(legacy,card),null);
  assert.deepEqual(JSON.parse(buildPlanPrompts(legacy,card).user),legacy);
});

test('Controlled normal handler sends draft to content filler and echoes original HTTP input', async () => {
  class Response extends EventEmitter {status(n){this.statusCode=n;return this;} json(b){this.body=b;}}
  const res=new Response();let calls=0;
  await createScenarioInputHandler({clipPlan:true,modelName:'controlled',generate:async(_model,prompts)=>{
    calls++;const payload=JSON.parse(prompts.user);
    assert.deepEqual(payload.graph,existing.graph);
    assert.equal(payload.durationDraft.durationBudget.paths[0].targetDurationS,150);
    return JSON.stringify(fill(payload.durationDraft));
  }})({body:existing},res);
  assert.equal(calls,1);assert.equal(res.statusCode ?? 200,200);assert.equal(res.body.success,true);
  assert.deepEqual(res.body.input,existing);assert.ok(!Object.hasOwn(res.body.input,'durationDraft'));
});

test('Targeted endpoint rejects changed slots; invalid request ranges never reach provider', async () => {
  class Response extends EventEmitter {status(n){this.statusCode=n;return this;} json(b){this.body=b;}}
  const badPlan = new Response(); let calls=0;
  await createScenarioInputHandler({clipPlan:true,modelName:'controlled',generate:async(_model,prompts)=>{
    calls++;const p=fill(JSON.parse(prompts.user).durationDraft);
    p.clips[0].targetDurationS-=1; return JSON.stringify(p);
  }})({body:existing},badPlan);
  assert.equal(calls,1);assert.equal(badPlan.statusCode,502);
  assert.equal(badPlan.body.success,false);assert.equal(badPlan.body.plan,undefined);
  assert.ok(badPlan.body.rawResponse.includes('targetDurationS'));
  for(const range of [{min:0,max:180},{min:151,max:180},{min:120,max:149},{min:120.5,max:180},{min:120,max:180,extra:true}]) {
    const i=structuredClone(existing);i.request.production.acceptedDurationRangeS=range;
    const res=new Response();let invoked=0;
    await createScenarioInputHandler({clipPlan:true,modelName:'controlled',generate:async()=>{invoked++;}})({body:i},res);
    assert.equal(invoked,0);assert.equal(res.statusCode,400);assert.equal(res.body.success,false);
  }
});
