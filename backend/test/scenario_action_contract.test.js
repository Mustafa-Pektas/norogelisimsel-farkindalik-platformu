const {test}=require('node:test'),assert=require('node:assert/strict');
const {scenario}=require('./support/action_contract_fixture');
const {validateRequest,validateNarrative,loadCard,createScenarioInputHandler}=require('../scenario_input_generation');
const {validateEvents}=require('../scenario_events');
const {durationDraftFor,validatePlanRequest,validatePlan}=require('../scenario_clip_generation');
const request=validateRequest({requestVersion:'3.0',behaviors:[{behaviorId:'D01',cardVersion:'0.2'}],ageGroup:{contractVersion:'1.0',id:'24_36'},
  sceneContext:'Controlled action-budget regression.',eventStructureVersion:'2.0',production:{structure:'branched',targetDurationS:150,maxClipDurationS:8,acceptedDurationRangeS:{min:120,max:180}}});
test('related child/object effects retain complete ledger, duration and branch-merge checks',()=>{
  const {validateActionGraph}=require('../scenario_action_contract');
  function value(){const v=scenario();v.continuity.initialState.push({entityId:'block_1',property:'heldBy',value:'none'});
    const e=structuredClone(v.commonEvents[1]);e.id='pickup';e.description='Deniz looks at and takes the block.';e.production.subjects=['child','block_1'];
    e.production.preconditions=[{entityId:'child',property:'gazeTarget',value:'work_area'},{entityId:'block_1',property:'heldBy',value:'none'}];
    e.production.effects=[{entityId:'child',property:'gazeTarget',from:'work_area',to:'block_1'},{entityId:'block_1',property:'heldBy',from:'none',to:'child'}];
    return {continuity:v.continuity,scenes:[e]};}
  const g=value(),ledger=validateActionGraph(g,[['pickup']]);assert.equal(ledger.states.get('pickup').after.get('block_1.heldBy'),'child');assert.equal(ledger.states.get('pickup').after.get('child.gazeTarget'),'block_1');
  for(const mutate of [g=>g.scenes[0].production.effects[1].from='mother',g=>g.scenes[0].production.effects.push({...g.scenes[0].production.effects[1],to:'mother'}),g=>g.scenes[0].production.maxDurationS=9,g=>g.scenes[0].production.preconditions[0].value='mother']) {
    const bad=value();mutate(bad);assert.throws(()=>validateActionGraph(bad,[['pickup']]),/causal|clip limit|atomic events|precondition/);
  }
  const merged=value(),hold=structuredClone(merged.scenes[0]);hold.id='merge';hold.eventPhase='closure';hold.production={...hold.production,actionKind:'hold',minDurationS:1,preferredDurationS:1,maxDurationS:1,preconditions:[],effects:[]};
  merged.scenes.push(hold);assert.throws(()=>validateActionGraph(merged,[['pickup','merge'],['merge']]),/branch merge contradicts/);
});
test('v2 provider schema and prompt explicitly describe per-role initial ledger coverage',async()=>{
  const {narrativeSchemaFor,buildNarrativePrompts}=require('../scenario_input_generation');
  const c=narrativeSchemaFor(request).properties.continuity;
  assert.ok(c.required.includes('initialState'));
  assert.deepEqual(c.properties.initialState.items.required,['entityId','property','value']);
  assert.deepEqual(c.properties.initialState.items.properties.property.enum,['location','posture','gazeTarget','status','heldBy','orientation']);
  for(const phrase of ['EVERY child and adult','location, posture, gazeTarget','EVERY object','location, status','NOT a location fact']) assert.ok(c.properties.initialState.description.includes(phrase));
  const prompts=buildNarrativePrompts(request,await loadCard(request));
  assert.match(prompts.system,/HER child ve adult/);assert.match(prompts.system,/HER object/);
  assert.match(prompts.system,/status=on_floor ayrı location/);
});
test('unchanged real rejected continuity reports every missing fact and is never repaired',async()=>{
  const rejected=require('./fixtures/rejected_action_v2_initial_state.json');
  const v=scenario();v.continuity=structuredClone(rejected.continuity);
  const raw=JSON.stringify(v),card=await loadCard(request);
  assert.throws(()=>validateNarrative(raw,request,card),error=>{
    assert.equal(error.message,'Action contract: initialState missing required facts: '+rejected.expectedMissingFacts.join(', ')+'. Supply explicit facts; status/appearance/narrative do not replace location, posture or gazeTarget.');return true;
  });
  const {EventEmitter}=require('node:events');
  class Response extends EventEmitter {status(n){this.statusCode=n;return this;}json(b){this.body=b;}}
  const response=new Response();let calls=0;
  await createScenarioInputHandler({modelName:'controlled',generate:async()=>{calls++;return raw;}})({body:request},response);
  assert.equal(calls,1);assert.equal(response.statusCode,502);assert.equal(response.body.rawResponse,raw);
  for(const fact of rejected.expectedMissingFacts) assert.ok(response.body.error.includes(fact));
  assert.deepEqual(v.continuity,rejected.continuity);
});
function graph(value) {
  const g=validateEvents(value,['D01']);
  return {...g,schemaVersion:'1.2',scenarioId:'controlled-actions',title:'Controlled',language:'tr',behaviorId:'D01',cardVersion:'0.2',behaviors:request.behaviors,
    ageGroup:request.ageGroup,transitions:g.transitions.map(e=>({...e,description:'Explicit sequence'}))};
}
function plan(input,draft) {return {schemaVersion:'1.1',planId:input.planId,scenarioId:input.graph.scenarioId,ageGroup:request.ageGroup,
  authoringNote:'Controlled projection, not actual provider acceptance.',continuityNotes:draft.continuityNotes,visualSuggestions:draft.visualSuggestions,
  clips:draft.clips.map(s=>({id:s.id,sceneId:s.sceneId,orderInScene:s.orderInScene,targetDurationS:s.targetDurationS,...s.content})),
  d01CallTiming:draft.d01CallTiming,durationBudget:draft.durationBudget};}
test('provider directions cover phase-kind, effects, ledger, observation capacity and immutable plan fields',async()=>{
  const {narrativeSchemaFor,buildNarrativePrompts}=require('../scenario_input_generation');
  const {buildPlanPrompts}=require('../scenario_clip_generation');
  const card=await loadCard(request),schema=narrativeSchemaFor(request),production=schema.properties.commonEvents.items.properties.production;
  function supported(s) {
    for(const k of Object.keys(s))assert.ok(['type','format','description','nullable','items','enum','properties','required','example'].includes(k),'unsupported SDK schema keyword: '+k);
    if(s.items)supported(s.items);for(const child of Object.values(s.properties??{}))supported(child);
  }
  supported(schema);
  assert.ok(schema.properties.continuity.required.includes('nameCall'));
  assert.match(production.properties.actionKind.description,/establish\/hold\/name_call MUST have effects: \[\]/);
  assert.match(production.description,/preparation\/play\/continuation\/closure may use change/);
  assert.match(production.properties.effects.description,/all related changes/);
  assert.deepEqual(production.properties.effects.items.properties.property.enum,production.properties.preconditions.items.properties.property.enum);
  const text=buildNarrativePrompts(request,card).system;
  for(const phrase of ['preparation + change','effects MUTLAKA []','bütün ilişkili değişimlerini','TAM durum defteri','gözlem min toplamı','10 sn','Bütün dalların aynı toplam','ilk closure'])assert.ok(text.includes(phrase),phrase);
  const input=validatePlanRequest({request,graph:graph(scenario()),planId:'generated-controlled-copy'}),prompts=buildPlanPrompts(input,card);
  assert.match(prompts.system,/copy slot.content verbatim/);
  assert.doesNotMatch(prompts.system,/Only fill distinct meaningful|Each slot needs a distinct|Üretilmiş görsel öneri|Her promptta aynı karakter/);
  assert.match(prompts.system,/static shot or an observation without effects need not invent a state transition/);
});
test('preparation change is supported; static/call effects, empty changes and invalid effect subjects remain forbidden',()=>{
  const v=scenario({branchCall:true});assert.equal(v.commonEvents[0].eventPhase,'preparation');assert.equal(v.commonEvents[0].production.actionKind,'change');
  assert.doesNotThrow(()=>graph(v));
  for(const kind of ['establish','hold','name_call']) {
    const bad=scenario(),e=bad.commonEvents.find(s=>kind==='name_call'?s.eventPhase==='name_call':s.eventPhase==='preparation');
    e.production.actionKind=kind;e.production.effects=[{entityId:'child',property:'posture',from:'sitting',to:'standing'}];
    assert.throws(()=>graph(bad),/static\/call/);
  }
  for(const effects of [[],[{entityId:'child',property:'posture',from:'sitting',to:'standing'},{entityId:'mother',property:'posture',from:'standing',to:'sitting'}]]) {
    const bad=scenario({branchCall:true});bad.commonEvents[0].production.effects=effects;assert.throws(()=>graph(bad),/change|effect/);
  }
});
test('forensic inspection accumulates independent errors without altering raw or production validation',()=>{
  const {inspect}=require('./support/action_contract_read_only_audit'),v=scenario();
  v.continuity.initialState=v.continuity.initialState.filter(f=>!(f.entityId==='child'&&f.property==='location'));
  v.commonEvents[0].production.effects=[{entityId:'child',property:'posture',from:'sitting',to:'resting'}];
  v.alternatives[0].events=v.alternatives[0].events.filter(e=>e.eventPhase!=='response_observation'||e.id==='orient');
  const raw=JSON.stringify(v),result=inspect(v,request);
  for(const code of ['missing_initial_fact','static_effects','posture_enum','observation_capacity'])assert.ok(result.findings.some(f=>f.code===code),code);
  assert.equal(JSON.stringify(v),raw);assert.throws(()=>graph(v),/initialState missing required facts/);
});
for(const branchCall of [false,true]) test('normal v2 narrative -> graph -> bounded draft -> canonical plan; branchCall='+branchCall,async()=>{
  const value=scenario({branchCall}),raw=JSON.stringify(value),card=await loadCard(request);
  assert.deepEqual(validateNarrative(raw,request,card),value);
  const input=validatePlanRequest({request,graph:graph(value),planId:'generated-actions'}),draft=durationDraftFor(input,card);
  assert.equal(draft.targetDurationS,150);assert.equal(draft.d01CallTiming.length,branchCall?2:1);
  assert.equal(draft.durationBudget.scenes.find(s=>s.sceneId==='setup').targetDurationS,4);
  for(const path of draft.durationBudget.paths) {
    assert.equal(path.targetDurationS,150);
    assert.equal(draft.clips.filter(c=>path.sceneIds.includes(c.sceneId)&&c.phase==='response_observation').reduce((n,c)=>n+c.targetDurationS,0),10);
    assert.equal(draft.clips.filter(c=>path.sceneIds.includes(c.sceneId)&&c.phase==='closure').reduce((n,c)=>n+c.targetDurationS,0),14);
  }
  const result=plan(input,draft);validatePlan(JSON.stringify(result),input,card);
  const bad=structuredClone(result);bad.continuityNotes+=' Mother is seated.';
  assert.throws(()=>validatePlan(JSON.stringify(bad),input,card),/authoritative catalog/);
  for(const field of ['initialState','finalState','plannedAction','productionPrompt','voiceoverInstructions']) {
    const changed=structuredClone(result);changed.clips[1][field]+=' Unplanned state/action.';
    assert.throws(()=>validatePlan(JSON.stringify(changed),input,card),/authoritative action\/state\/audio/);
  }
  assert.equal(JSON.stringify(value),raw);
});
test('insufficient action capacity is rejected instead of stretching setup to 67s',async()=>{
  const v=scenario();v.commonEvents=v.commonEvents.filter(e=>!e.id.startsWith('place_')||e.id==='place_1');
  const card=await loadCard(request);
  assert.throws(()=>validateNarrative(JSON.stringify(v),request,card),/insufficient concrete action capacity/);
});
test('unearned fallen object, duplicate static padding, malformed effects and extra speech fail',()=>{
  for(const change of [
    v=>v.alternatives[1].events.at(-2).production.preconditions.push({entityId:'block_16',property:'status',value:'fallen'}),
    v=>v.commonEvents[1].production.effects[0].from='fallen',
    v=>v.commonEvents[0].production.maxDurationS=67,
    v=>v.commonEvents[1].production.effects=[],
    v=>v.commonEvents[1].production.audio={kind:'speech',speakerId:'mother',text:'Again'},
  ]) {const v=scenario();change(v);assert.throws(()=>graph(v),/Action contract/);}
});
test('repeated static action cannot evade duplicate checking with a redundant precondition',()=>{
  const v=scenario(),wait=structuredClone(v.alternatives[1].events.at(-1));
  wait.eventPhase='continuation';wait.production.actionKind='hold';wait.production.effects=[];wait.production.preconditions=[];
  wait.production.minDurationS=1;wait.production.preferredDurationS=1;wait.production.maxDurationS=2;
  wait.id='wait_1';const repeated=structuredClone(wait);repeated.id='wait_2';
  repeated.production.preconditions.push({entityId:'mother',property:'posture',value:'standing'});
  v.alternatives[1].events.splice(1,0,wait,repeated);
  assert.throws(()=>graph(v),/duplicate action\/state transition/);
});
test('a tip then repair is causal; repair without the tip is not',()=>{
  const v=scenario(),e=v.alternatives[1].events.at(-2);
  const tip=structuredClone(e);tip.id='tip';tip.title='Tip';tip.description='Deniz tips the loose block.';tip.eventPhase='continuation';
  tip.production.preconditions=[{entityId:'block_16',property:'status',value:'loose'}];tip.production.effects=[{entityId:'block_16',property:'status',from:'loose',to:'fallen'}];
  e.production.preconditions=[{entityId:'block_16',property:'status',value:'fallen'}];e.production.effects=[{entityId:'block_16',property:'status',from:'fallen',to:'upright'}];
  v.alternatives[1].events.splice(1,0,tip);assert.doesNotThrow(()=>graph(v));
  v.alternatives[1].events.splice(1,1);assert.throws(()=>graph(v),/unearned initial state/);
});
test('bounded capacity chooses an in-range feasible duration instead of padding to 150',async()=>{
  const v=scenario();v.commonEvents=v.commonEvents.filter(e=>e.id!=='place_8');
  const card=await loadCard(request),input={request,graph:graph(v),planId:'generated-capacity'};
  const draft=durationDraftFor(input,card);
  assert.equal(draft.targetDurationS,144);
  assert.equal(draft.durationBudget.scenes.find(s=>s.sceneId==='setup').targetDurationS,4);
  assert.throws(()=>durationDraftFor({...input,request:{...request,production:{...request.production,acceptedDurationRangeS:{min:150,max:150}}}},card),/insufficient concrete action capacity/);
});
test('normal handler keeps rejected insufficient narrative raw; does not silently repair it',async()=>{
  const {EventEmitter}=require('node:events');
  class Response extends EventEmitter {status(n){this.statusCode=n;return this;}json(b){this.body=b;}}
  const v=scenario();v.commonEvents=v.commonEvents.filter(e=>!e.id.startsWith('place_'));
  const raw=JSON.stringify(v),response=new Response();let calls=0;
  await createScenarioInputHandler({modelName:'controlled',generate:async()=>{calls++;return raw;}})({body:request},response);
  assert.equal(calls,1);assert.equal(response.statusCode,502);assert.equal(response.body.rawResponse,raw);
  assert.match(response.body.error,/insufficient concrete action capacity/);
});
test('new target plan from legacy event details stops before provider while saved legacy validators remain available',async()=>{
  const {EventEmitter}=require('node:events');
  class Response extends EventEmitter {status(n){this.statusCode=n;return this;}json(b){this.body=b;}}
  const value=require('./fixtures/structured_events_shared_call.json');
  const oldRequest={...request,eventStructureVersion:'1.0'},g=graph(value),response=new Response();let calls=0;
  await createScenarioInputHandler({clipPlan:true,modelName:'controlled',generate:async()=>{calls++;throw Error('must not run');}})(
    {body:{request:oldRequest,graph:g,planId:'generated-legacy-detail'}},response);
  assert.equal(calls,0);assert.equal(response.statusCode,400);assert.equal(response.body.code,'action_detail_required');
});
