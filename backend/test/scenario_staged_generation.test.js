'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),{EventEmitter}=require('node:events');
const {scenario}=require('./support/action_contract_fixture');
const staged=require('../scenario_staged_generation');
const {createScenarioInputHandler,validateRequest,loadCard}=require('../scenario_input_generation');
const request=validateRequest({requestVersion:'3.0',eventStructureVersion:'2.0',behaviors:[{behaviorId:'D01',cardVersion:'0.2'}],ageGroup:{contractVersion:'1.0',id:'24_36'},sceneContext:'Controlled staged Deniz blocks.',production:{structure:'branched',targetDurationS:150,maxClipDurationS:8,acceptedDurationRangeS:{min:120,max:180}}});
class Response extends EventEmitter{status(n){this.statusCode=n;return this;}json(b){this.body=b;}}
function statesFor(value) {
  const states={issues:[],continuity:value.continuity,changeStates:[],eventStates:[]};
  for(const event of [...value.commonEvents,...value.alternatives.flatMap(a=>a.events),...value.closingEvents]) {
    const group=event.production.actionKind==='change'?'changeStates':'eventStates';
    states[group].push({eventId:event.id,...Object.fromEntries(
      ['subjects','preconditions','effects','audio'].map(key=>[key,event.production[key]]))});
  }
  return states;
}
function harness(value) {
  let calls=0;const handler=createScenarioInputHandler({modelName:'controlled',generate:async(_model,prompts)=>{
    calls++;return JSON.stringify(JSON.parse(prompts.user).acceptedOutline?statesFor(value):staged.project(value));
  }});
  return {calls:()=>calls,async send(stage,extra={}){const r=new Response();await handler({body:{request,stage,...extra}},r);return {status:r.statusCode??200,...r.body};}};
}
for(const branchCall of [false,true])test('two model calls and zero plan calls; graph, capacity, observation, prompts; '+branchCall,async()=>{
  const value=scenario({branchCall}),h=harness(value),first=await h.send('outline');assert.equal(first.status,200);
  const outline=JSON.parse(first.rawResponse),second=await h.send('states',{outline});assert.equal(second.status,200);
  const result=await h.send('plan',{outline,statesRaw:second.rawResponse,scenarioId:'generated-staged-test'});
  assert.equal(result.status,200);assert.equal(result.providerCalls,0);assert.equal(h.calls(),2);
  assert.equal(result.source,'code_from_validated_events');
  for(const path of result.plan.durationBudget.paths) {
    assert.equal(path.targetDurationS,150);const clips=result.plan.clips.filter(c=>path.sceneIds.includes(c.sceneId));
    assert.ok(clips.every(c=>c.targetDurationS<=8));
    const phase=id=>result.graph.scenes.find(e=>e.id===id).eventPhase;
    assert.equal(clips.filter(c=>phase(c.sceneId)==='name_call').length,1);
    assert.equal(clips.filter(c=>phase(c.sceneId)==='response_observation').reduce((s,c)=>s+c.targetDurationS,0),10);
  }
  assert.match(result.plan.clips.find(c=>c.sceneId.startsWith('call')).voiceoverInstructions,/once/);
  assert.match(result.plan.clips[0].voiceoverInstructions,/Silence/);
});
test('insufficient first stage stops before second provider; raw retained and no automatic padding',async()=>{
  const v=scenario();v.commonEvents=v.commonEvents.filter(e=>!e.id.startsWith('place_'));
  const h=harness(v),first=await h.send('outline');assert.equal(first.status,502);assert.equal(h.calls(),1);
  assert.equal(first.rawResponse,JSON.stringify(staged.project(v)));
  const second=await h.send('states',{outline:staged.project(v)});assert.equal(second.status,400);assert.equal(h.calls(),1);
});
test('second-stage identity, order, branch, description, phase and budgets cannot change',async()=>{
  const card=await loadCard(request);
  const source=scenario(),outline=staged.project(source),states=statesFor(source);
  assert.deepEqual(staged.validate(JSON.stringify(states),'states',request,outline,card),source);
  for(const change of [v=>v.eventStates.pop(),v=>v.eventStates.push(v.eventStates[0]),v=>v.eventStates[0].eventId='unknown',v=>v.eventStates[0].description='changed',v=>v.eventStates[0].maxDurationS=8,v=>v.changeStates.push(v.eventStates.shift()),v=>v.issues=['Shared closure needs separate entry states']]) {
    const v=structuredClone(states);change(v);
    assert.throws(()=>staged.validate(JSON.stringify(v),'states',request,outline,card),/olay|çözülemeyen/i);
  }
  for(const change of [v=>v.commonEvents[0].id+='x',v=>v.commonEvents.reverse(),v=>v.alternatives.reverse(),v=>v.commonEvents[1].description+='extra',v=>v.commonEvents[1].production.maxDurationS=7,v=>v.alternatives[0].title+='x',v=>v.commonEvents[0].eventPhase='play']) {
    const original=scenario(),v=structuredClone(original);change(v);const raw=JSON.stringify(v);
    assert.throws(()=>staged.validate(raw,'states',request,staged.project(original),card,{allowLegacy:true}),/değiştirdi/);assert.equal(JSON.stringify(v),raw);
  }
});
test('states schema uses typed arrays; change effects are required without a union schema',async()=>{
  const source=scenario(),outline=staged.project(source),card=await loadCard(request);
  const longObservation=outline.alternatives[0].events[1];
  longObservation.production.maxDurationS=10;
  const {schema,prompts}=staged.prepare('states',request,outline,card);
  const {changeStates,eventStates}=schema.properties;
  const move=outline.commonEvents.find(e=>e.production.actionKind==='change');
  assert.equal(changeStates.items.type,'object');
  assert.equal(changeStates.items.properties.effects.minItems,1);
  assert.equal(eventStates.items.type,'object');
  assert.equal(eventStates.items.properties.effects.maxItems,undefined);
  assert.ok(!JSON.stringify(schema).includes('anyOf'));
  assert.deepEqual(JSON.parse(prompts.user).acceptedOutline,outline);
  assert.deepEqual(schema.required,['issues']);
  const response=statesFor(source);
  response.changeStates.find(entry=>entry.eventId===move.id).effects=[];
  assert.throws(()=>staged.validate(JSON.stringify(response),'states',request,outline,card),/needs a visible effect/);
  const old=statesFor(source);
  old.eventStates.push(...old.changeStates);delete old.changeStates;
  assert.deepEqual(staged.validate(JSON.stringify(old),'states',request,staged.project(source),card,{allowLegacy:true}),source);
});
test('reaction duration is independent from 2-second call; remaining observation stays contiguous',async()=>{
  const v=scenario();const a=v.alternatives[0].events;a[0].production.preferredDurationS=3;a[1].production.preferredDurationS=7;
  const card=await loadCard(request);staged.validate(JSON.stringify(statesFor(v)),'states',request,staged.project(v),card);
  const {plan}=staged.codePlan(request,v,'generated-reaction-three',card);
  assert.equal(plan.clips.find(c=>c.sceneId==='orient').targetDurationS,3);
  assert.equal(plan.d01CallTiming[0].callEndS,2);
  assert.equal(plan.clips.filter(c=>c.sceneId==='observe_turn').reduce((n,c)=>n+c.targetDurationS,0),7);
  const bad=structuredClone(v);bad.alternatives[0].events[0].production.maxDurationS=10;
  assert.throws(()=>staged.validate(JSON.stringify(statesFor(bad)),'states',request,staged.project(bad),card),/state-changing observation/);
});
