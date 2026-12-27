'use strict';
// Controlled source scenario, not an edited real response or a replacement workspace.
function scenario({branchCall=false}={}) {
  const entities=[{id:'child',role:'child',appearance:'Deniz; plain blue shirt and navy trousers.'},
    {id:'mother',role:'adult',appearance:'Plain grey shirt.'},{id:'work_area',role:'environment',appearance:'Fixed wide camera; rug and empty construction area.'},
    ...Array.from({length:18},(_,i)=>({id:`block_${i+1}`,role:'object',appearance:`Solid wooden block ${i+1}; fixed colour and shape.`}))];
  const fact=(entityId,property,value)=>({entityId,property,value});
  const initialState=[fact('child','location','rug'),fact('child','posture','sitting'),fact('child','gazeTarget','work_area'),
    fact('mother','location','rear_right'),fact('mother','posture','standing'),fact('mother','gazeTarget','child'),
    ...entities.filter(e=>e.role==='object').flatMap(e=>[fact(e.id,'location','tray'),fact(e.id,'status','loose')])];
  const effect=(entityId,property,from,to)=>({entityId,property,from,to});
  const event=(id,phase,kind,description,seconds,effects=[],audio={kind:'silence'})=>({id,title:id,description,eventPhase:phase,behaviorIds:['D01'],
    production:{actionKind:kind,subjects:[...new Set(['child',...effects.map(e=>e.entityId),...(kind==='name_call'?['mother']:[])])],
      minDurationS:kind==='name_call'?seconds:kind==='establish'?seconds:1,preferredDurationS:seconds,
      maxDurationS:kind==='name_call'||kind==='establish'?seconds:phase==='response_observation'&&!effects.length?10:8,
      preconditions:effects.map(e=>fact(e.entityId,e.property,e.from)),effects,audio}});
  const place=(n,id,phase='play',seconds=8)=>event(id,phase,'change',`Deniz places wooden block ${n} from its tray at grid position ${n}.`,seconds,
    [effect(`block_${n}`,'location','tray',`grid_${n}`),effect(`block_${n}`,'status','loose','placed')]);
  const call=id=>event(id,'name_call','name_call','Mother says the registered name once, without touching or another instruction.',2,[],{kind:'speech',speakerId:'mother',text:'Deniz'});
  const commonEvents=[branchCall?
    event('setup','preparation','change','Deniz moves the spare block from the tray to the staging area before play.',4,[effect('block_18','location','tray','staging_area')]):
    event('setup','preparation','establish','Establish the unchanged child, adult, camera and loose block inventory.',4),
    ...Array.from({length:branchCall?7:8},(_,i)=>place(i+1,`place_${i+1}`)),...(!branchCall?[call('call')]:[])];
  const alternatives=['turn','stay'].map((key,i)=>({title:key,continuation:`Visible ${key} response, followed by concrete closing actions.`,ending:'Close after the specified actions.',behaviorIds:['D01'],events:[
    ...(branchCall?[call('call_'+key)]:[]),
    ...(i===0?[event('orient','response_observation','observe','Deniz turns his gaze toward mother.',2,[effect('child','gazeTarget','work_area','mother')]),
      event('observe_turn','response_observation','observe','Keep the completed response visible without another stimulus.',8)]:
      [event('observe_stay','response_observation','observe','Observe Deniz continuing to look at the work area, without another stimulus.',10)]),
    ...Array.from({length:branchCall?8:7},(_,n)=>place(n+(branchCall?8:9),'continue_'+key+'_'+n,'continuation',8)),
    ...(i===0?[event('look_back','closure','change','Deniz returns his gaze to the work area.',2,[effect('child','gazeTarget','mother','work_area')])]:[]),
    place(16,'last_block_'+key,'closure',i===0?6:7),
    event('settle_'+key,'closure','change','Deniz shifts from sitting to kneeling after placing the last block.',i===0?6:7,[effect('child','posture','sitting','kneeling')]),
  ]}));
  return {structure:'branched',eventStructureVersion:'2.0',commonStart:'Deniz builds a sequence of distinct wooden block placements. Mother waits behind him.',
    commonBehaviorIds:['D01'],continuity:{entities,initialState,nameCall:{speakerId:'mother',childId:'child',name:'Deniz'}},commonEvents,closingEvents:[],alternatives};
}
module.exports={scenario};
