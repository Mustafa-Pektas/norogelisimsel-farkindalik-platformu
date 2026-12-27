const {test}=require('node:test');
const assert=require('node:assert/strict');
const {validateRequest,validateNarrative,narrativeSchemaFor,buildNarrativePrompts,loadCard}=require('../scenario_input_generation');
const {validateEvents,eventPaths}=require('../scenario_events');
const {validatePlanRequest,durationDraftFor,validatePlan}=require('../scenario_clip_generation');
const {validateEventResponseTiming}=require('../scenario_event_duration');
const fixtures=['structured_events_shared_call','structured_events_branch_calls'];
const request=validateRequest({requestVersion:'3.0',behaviors:[{behaviorId:'D01',cardVersion:'0.2'}],
  ageGroup:{contractVersion:'1.0',id:'24_36'},sceneContext:'controlled',eventStructureVersion:'1.0',
  production:{structure:'branched',targetDurationS:150,maxClipDurationS:8,acceptedDurationRangeS:{min:120,max:180}}});

for(const [index,name] of fixtures.entries()) test(name+': normal narrative → graph → draft → plan',async()=>{
  const narrative=require('./fixtures/'+name+'.json'),raw=JSON.stringify(narrative),before=structuredClone(narrative);
  if(index===0) {
    const original=require('./fixtures/reported_shared_call_1795342168250066.json');
    assert.equal(narrative.commonStart,original.commonStart);
    assert.deepEqual(narrative.alternatives.map(({events,...a})=>a),original.alternatives);
  }
  assert.deepEqual(validateNarrative(raw,request),narrative);
  const eg=validateEvents(narrative,['D01']);
  const graph={...eg,schemaVersion:'1.2',scenarioId:'controlled',title:'controlled',language:'tr',
    ageGroup:request.ageGroup,behaviors:request.behaviors,behaviorId:'D01',cardVersion:'0.2',
    transitions:eg.transitions.map(e=>({...e,description:'controlled link'}))};
  const input=validatePlanRequest({request,graph,planId:'generated-controlled'}),card=await loadCard(request);
  const draft=durationDraftFor(input,card);
  assert.equal(eventPaths(graph).length,index===0?2:3);
  assert.equal(draft.d01CallTiming.length,index===0?1:3);
  assert.equal(draft.durationBudget.scenes.length,graph.scenes.length);
  for(const path of draft.durationBudget.paths) {
    assert.equal(path.targetDurationS,150);
    assert.equal(draft.d01CallTiming.filter(c=>draft.clips.some(s=>s.id===c.clipId&&path.sceneIds.includes(s.sceneId))).length,1);
    assert.equal(draft.clips.filter(c=>path.sceneIds.includes(c.sceneId)&&c.phase==='response_observation').reduce((n,c)=>n+c.targetDurationS,0),10);
  }
  const plan={schemaVersion:'1.1',planId:input.planId,scenarioId:graph.scenarioId,ageGroup:request.ageGroup,
    authoringNote:'Controlled',continuityNotes:'Same actor and props.',visualSuggestions:'Controlled',d01CallTiming:draft.d01CallTiming,
    durationBudget:draft.durationBudget,clips:draft.clips.map(c=>({id:c.id,sceneId:c.sceneId,orderInScene:c.orderInScene,
      targetDurationS:c.targetDurationS,plannedAction:'Controlled',initialState:'Controlled',finalState:'Controlled',
      productionPrompt:'Controlled',voiceoverInstructions:c.phase==='name_call'?'One name call.':'Silence.'}))};
  validatePlan(JSON.stringify(plan),input,card);
  const changed=structuredClone(plan);changed.d01CallTiming[0].callEndS-=0.5;
  assert.throws(()=>validatePlan(JSON.stringify(changed),input,card));
  assert.throws(()=>validateEventResponseTiming(changed,graph,10),/call-event boundary/);
  const short=structuredClone(plan);
  short.clips.find(c=>graph.scenes.find(s=>s.id===c.sceneId).eventPhase==='response_observation').targetDurationS-=1;
  assert.throws(()=>validateEventResponseTiming(short,graph,10),/contiguous card window/);
  assert.deepEqual(narrative,before);
  assert.ok(narrativeSchemaFor(request).required.includes('commonEvents'));
  assert.match(buildNarrativePrompts(request,card).system,/Sabit olay veya alternatif sayısı yoktur/);
});

test('structured contract rejects missing, repeated, misplaced and ambiguous event data',()=>{
  const original=require('./fixtures/structured_events_shared_call.json');
  for(const mutate of [v=>delete v.commonEvents,v=>v.commonEvents.push({...v.commonEvents.at(-1)}),
    v=>v.alternatives[0].events[0].eventPhase='name_call',
    v=>v.commonEvents[0].eventPhase='unknown',v=>v.alternatives[0].events.reverse(),
    v=>v.alternatives[0].events[0].behaviorIds=['D02']]) {
    const v=structuredClone(original);mutate(v);
    assert.throws(()=>validateNarrative(JSON.stringify(v),request));
  }
  assert.throws(()=>validateNarrative(JSON.stringify(require('./fixtures/reported_shared_call_1795342168250066.json')),request));
});
