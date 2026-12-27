'use strict';

const phases = ['preparation', 'play', 'name_call', 'response_observation', 'continuation', 'closure'];
const eventSchema = (ids,version='1.0') => ({type:'array',items:{type:'object',properties:{
  id:{type:'string'},title:{type:'string'},description:{type:'string'},
  eventPhase:{type:'string',enum:phases,...(version==='2.0'?{description:'Narrative phase, NOT actionKind. preparation is a short initial prefix and can contain change actions; closure is a terminal sequence and can contain change actions. name_call requires name_call kind; response_observation requires observe kind.'}:{})},behaviorIds:ids,
  ...(version==='2.0'?{production:require('./scenario_action_contract').productionSchema}:{}),
},required:['id','title','description','eventPhase','behaviorIds',...(version==='2.0'?['production']:[])]}});
function validateEvents(value, selected, options = {}) {
  const fail = m => { throw new Error('Structured events: '+m); };
  const ids = new Set();
  const groups = [value.commonEvents, ...value.alternatives.map(a=>a.events), value.closingEvents];
  for (const group of groups) {
    if (!Array.isArray(group)) fail('event lists are required; narrative is not split automatically.');
    for (const e of group) {
      if (!e || Object.keys(e).some(k=>!['id','title','description','eventPhase','behaviorIds',...(value.eventStructureVersion==='2.0'?['production']:[])].includes(k)) ||
          !['id','title','description'].every(k=>typeof e[k]==='string' && e[k].trim()) ||
          ids.has(e.id) || !phases.includes(e.eventPhase) || !Array.isArray(e.behaviorIds) ||
          !e.behaviorIds.length || new Set(e.behaviorIds).size!==e.behaviorIds.length || e.behaviorIds.some(id=>!selected.includes(id))) fail('invalid/duplicate event identity, phase or behavior binding.');
      ids.add(e.id);
    }
  }
  if (!value.commonEvents.length || value.alternatives.some(a=>!a.events.length)) fail('common and alternative events must not be empty.');
  if(value.commonEvents.slice(0,-1).some(e=>e.eventPhase==='name_call') ||
     value.alternatives.some(a=>a.events.slice(1).some(e=>e.eventPhase==='name_call'))) fail('name_call must finish the common sequence or begin each alternative.');
  if (value.closingEvents.some(e=>e.eventPhase!=='closure')) fail('shared closingEvents must contain only closure events.');
  const scenes = groups.flat();
  const transitions = [];
  const link = (a,b)=>transitions.push({fromSceneId:a.id,toSceneId:b.id});
  for (const group of groups) for(let i=1;i<group.length;i++) link(group[i-1],group[i]);
  for (const a of value.alternatives) {
    link(value.commonEvents.at(-1),a.events[0]);
    if(value.closingEvents.length) link(a.events.at(-1),value.closingEvents[0]);
  }
  const graph = {eventStructureVersion:value.eventStructureVersion,scenes,transitions,startSceneId:value.commonEvents[0].id,
    ...(value.continuity?{continuity:value.continuity}:{}),
    endSceneIds:value.closingEvents.length?[value.closingEvents.at(-1).id]:value.alternatives.map(a=>a.events.at(-1).id)};
  eventPaths(graph, options); // also enforces single call and response order per path
  return graph;
}
function eventPaths(graph, options = {}) {
  const fail=m=>{throw new Error('Structured events: '+m);};
  if(!['1.0','2.0'].includes(graph.eventStructureVersion)) fail('unsupported version.');
  const scenes=new Map(graph.scenes.map(s=>[s.id,s]));
  if(scenes.size!==graph.scenes.length || graph.scenes.some(s=>!phases.includes(s.eventPhase))) fail('invalid identity/phase.');
  const paths=[];
  function walk(id,prefix) {
    if(prefix.includes(id) || !scenes.has(id)) fail('cycle or missing event.');
    const path=[...prefix,id];
    const next=graph.transitions.filter(e=>e.fromSceneId===id).map(e=>e.toSceneId);
    if(graph.endSceneIds.includes(id)) {
      if(next.length || scenes.get(id).eventPhase!=='closure') fail('path must end with closure.');
      if(paths.length>=1000) fail('too many paths.');
      const d01=path.some(id=>scenes.get(id).behaviorIds?.includes('D01'));
      if(d01) {
        const calls=path.filter(id=>scenes.get(id).eventPhase==='name_call');
        if(calls.length!==1) fail('exactly one name_call per D01 path is required.');
        const ci=path.indexOf(calls[0]);
        const observations=path.filter(id=>scenes.get(id).eventPhase==='response_observation');
        if(!observations.length || path[ci+1]!==observations[0] || observations.some((id,i)=>path[ci+1+i]!==id)) fail('response_observation events must immediately follow the single call, contiguously.');
        for(const id of [calls[0],...observations]) if(scenes.get(id).behaviorIds.length!==1 || scenes.get(id).behaviorIds[0]!=='D01') fail('call/observation cannot mix other tasks.');
      } else if(path.some(id=>['name_call','response_observation'].includes(scenes.get(id).eventPhase))) fail('D01 call/observation requires D01 binding.');
      paths.push(path);return;
    }
    if(!next.length || new Set(next).size!==next.length) fail('missing ending or duplicate transition.');
    for(const n of next) walk(n,path);
  }
  walk(graph.startSceneId,[]);
  if(new Set(paths.flat()).size!==scenes.size) fail('unreachable events.');
  if(graph.eventStructureVersion==='2.0') require('./scenario_action_contract').validateActionGraph(graph,paths,options);
  return paths;
}
module.exports={eventSchema,validateEvents,eventPaths,phases};
