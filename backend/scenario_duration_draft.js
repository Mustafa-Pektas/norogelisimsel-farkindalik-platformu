'use strict';

// Recognize explicit adult utterances, not mentions of a previous call/response.
// Deliberately bounded grammar: unsupported or incomplete placement must fail.
function nameCallCount(description) {
  const normalized = description.normalize('NFKD').replace(/\p{M}/gu, '').toLowerCase().replaceAll('ı', 'i');
  const adult = /\b(?:anne|annesi|baba|babasi|yetiskin|ebeveyn|bakimveren|mother|father|parent|caregiver)\b/g;
  let count = 0;
  for (const sentence of normalized.split(/[.!?;\n]/)) {
    const actors = [...sentence.matchAll(adult)];
    if (actors.length && /\b(?:soyleyebilir|soylerse|soylese|seslenebilir|seslenirse|seslense|cagirabilir|cagirirsa|derse)\b/.test(sentence)) return Infinity;
    for (const verb of sentence.matchAll(/\b(?:soyler|soyluyor|soyledi|soyleyecek|der|diyor|dedi|diyecek|seslenir|sesleniyor|seslendi|seslenecek|cagirir|cagiriyor|cagirdi|cagiracak|calls?|says?)\b/g)) {
      const actor = actors.filter(a => a.index < verb.index).at(-1);
      if (!actor) continue;
      const prefix = sentence.slice(actor.index, verb.index);
      if (/\b(?:not|never)\s*$/.test(prefix)) continue;
      const name = /\b(?:adini|ismini|adiyla|ismiyle|name)\b/.test(prefix);
      const quoted = /["“'‘][\p{L}-]+["”'’]/u.test(prefix);
      const oneName = /\b(?:bir|tek) kez\s+[\p{L}-]+\s*$/u.test(prefix);
      const directCall = /^(?:seslen|cagir)/.test(verb[0]);
      const englishCall = /^calls?$/.test(verb[0]) && /\bname\b/.test(sentence.slice(verb.index));
      if (!(name || quoted || oneName || directCall || englishCall)) continue;
      // Repetition without an earlier explicit event cannot be invented either.
      if (/\b(?:tekrar|yeniden|ikinci|belki|gerekirse|may|might|could|bir kez daha|(?:iki|uc|dort|birden fazla)\s+(?:kez|defa))\b/.test(prefix)) return Infinity;
      count++;
    }
  }
  return count;
}

// Pure production-time allocation. No provider, RAG, graph mutation or content repair.
function createDurationDraft(input, { d01WindowS } = {}) {
  const production = input.request.production;
  if (production && input.graph.eventStructureVersion) return require('./scenario_event_duration').createEventDurationDraft(input,{d01WindowS});
  if (!Number.isInteger(production?.targetDurationS)) return null;
  const fail = message => { throw new Error('Duration draft: ' + message); };
  const graph = input.graph;
  const limit = production.maxClipDurationS || 8;
  const limitMs = limit * 1000;
  const target = production.targetDurationS;
  const bounded = target >= 120 && target <= 180;
  const minimum = production.acceptedDurationRangeS?.min ?? (bounded ? Math.max(120, target-limit) : Math.max(1, target-limit));
  const maximum = production.acceptedDurationRangeS?.max ?? (bounded ? Math.min(180, target+limit) : target+limit);
  const scenes = new Map(graph.scenes.map(scene => [scene.id, scene]));
  const outgoing = id => graph.transitions.filter(edge => edge.fromSceneId === id).map(edge => edge.toSceneId);
  const behaviors = scene => scene.behaviorIds || [graph.behaviorId];
  const d01 = (input.request.behaviors || [{ behaviorId: input.request.behaviorId }]).some(b => b.behaviorId === 'D01');
  const responseScenes = new Set();
  let fork = null, commonCall = false;
  if (d01) {
    if (!Number.isFinite(d01WindowS) || d01WindowS <= 0) fail('D01 card observation window missing.');
    const forks = graph.scenes.filter(scene => {
      const children = outgoing(scene.id);
      return children.length > 1 && behaviors(scene).includes('D01') && children.every(id => behaviors(scenes.get(id)).includes('D01'));
    });
    if (forks.length !== 1) fail('one unambiguous D01 response fork is required; graph was not changed.');
    fork = forks[0];
    const calls = new Map(graph.scenes.map(scene => [scene.id, nameCallCount(scene.description)]));
    if ([...calls.values()].some(count => count > 1)) fail('repeated or ambiguous name-call events require explicit event placement; one call per path is required.');
    commonCall = calls.get(fork.id) === 1;
    for (const id of outgoing(fork.id)) {
      if (behaviors(scenes.get(id)).some(b => b !== 'D01')) fail('D01 response scene mixes other tasks.');
      responseScenes.add(id);
    }
    if (commonCall && [...responseScenes].some(id => calls.get(id) > 0)) {
      fail('call location is ambiguous between shared and alternative scenes; do not duplicate or move it.');
    }
    if (graph.scenes.some(scene => scene.id !== fork.id && !responseScenes.has(scene.id) && calls.get(scene.id) > 0)) {
      fail('call outside the identified response episode requires explicit event placement.');
    }
    if (!commonCall && ![...responseScenes].every(id => calls.get(id) === 1)) {
      fail('name-call placement is missing or ambiguous; require one explicit shared call or one explicit call in every alternative.');
    }
  }
  // A short name-call production slot; this is NOT a clinical response deadline.
  const callMs = Math.min(2, limit) * 1000;
  const observationMs = d01 ? Math.round(d01WindowS * 1000) : 0;
  if (d01 && Math.abs(observationMs / 1000 - d01WindowS) > 1e-9) fail('card window needs sub-millisecond precision.');
  const actionMinMs = Math.min(4, limit) * 1000;
  const closureMs = actionMinMs;

  // Each edge equates predecessor end with successor start. All endings share T.
  // Unioning these boundaries exposes impossible positive-duration shortcut paths.
  const parents = new Map();
  const find = key => {
    if (!parents.has(key)) parents.set(key, key);
    if (parents.get(key) !== key) parents.set(key, find(parents.get(key)));
    return parents.get(key);
  };
  const union = (a,b) => parents.set(find(a),find(b));
  for (const scene of graph.scenes) { find('in:'+scene.id); find('out:'+scene.id); }
  for (const edge of graph.transitions) union('out:'+edge.fromSceneId,'in:'+edge.toSceneId);
  for (const end of graph.endSceneIds) union('out:'+end,'out:'+graph.endSceneIds[0]);
  const start = find('in:'+graph.startSceneId), end = find('out:'+graph.endSceneIds[0]);
  const groups = [...new Set([...parents.keys()].map(find))];
  const edges = graph.scenes.map(scene => {
    let min = actionMinMs;
    if (responseScenes.has(scene.id)) min = observationMs + (commonCall ? 0 : callMs);
    if (commonCall && scene.id === fork.id) min += callMs;
    if (graph.endSceneIds.includes(scene.id)) min += closureMs + (responseScenes.has(scene.id) ? actionMinMs : 0);
    return { scene, from:find('in:'+scene.id), to:find('out:'+scene.id), min };
  });
  if (start === end || edges.some(edge => edge.from === edge.to)) fail('positive scene durations cannot satisfy every path.');
  const degree = new Map(groups.map(g => [g,0]));
  for (const edge of edges) degree.set(edge.to,degree.get(edge.to)+1);
  const pending = groups.filter(g => degree.get(g) === 0), order = [];
  while (pending.length) {
    const g = pending.shift(); order.push(g);
    for (const edge of edges.filter(e => e.from === g)) {
      degree.set(edge.to,degree.get(edge.to)-1);
      if (degree.get(edge.to) === 0) pending.push(edge.to);
    }
  }
  if (order.length !== groups.length) fail('cyclic time-boundary constraints.');
  const earliest = new Map(groups.map(g => [g,-Infinity])); earliest.set(start,0);
  for (const g of order) for (const edge of edges.filter(e => e.from === g)) {
    earliest.set(edge.to,Math.max(earliest.get(edge.to),earliest.get(g)+edge.min));
  }
  const totalMs = Math.max(target * 1000, Math.ceil(minimum * 1000), earliest.get(end));
  if (!Number.isFinite(totalMs) || totalMs > maximum*1000) fail('minimum scene/call/observation budget exceeds accepted range.');
  earliest.set(end,totalMs);
  const latest = new Map(groups.map(g => [g,Infinity])); latest.set(end,totalMs);
  for (const g of [...order].reverse()) for (const edge of edges.filter(e => e.to === g)) {
    latest.set(edge.from,Math.min(latest.get(edge.from),latest.get(g)-edge.min));
  }
  latest.set(start,0);
  // Convex combination of earliest/latest feasible timings allocates slack to play,
  // without enumerating mutually exclusive alternatives into a single duration sum.
  const time = new Map(groups.map(g => [g,Math.floor((earliest.get(g)+latest.get(g))/2)]));
  const slots = [], calls = [], sceneBudgets = [];
  for (const edge of edges) {
    const duration = time.get(edge.to)-time.get(edge.from);
    if (!Number.isFinite(duration) || duration < edge.min) fail('infeasible scene boundary allocation.');
    const phases = [];
    let remaining = duration;
    if (responseScenes.has(edge.scene.id)) {
      const ms = observationMs + (commonCall ? 0 : callMs);
      phases.push({phase:commonCall?'response_observation':'call_response_observation',ms}); remaining -= ms;
    }
    const commonCallBudget = commonCall && edge.scene.id === fork.id ? callMs : 0;
    const closure = graph.endSceneIds.includes(edge.scene.id) ? closureMs : 0;
    const play = remaining-commonCallBudget-closure;
    if (play > 0) phases.push({phase:d01 && time.get(edge.to) <= time.get(find('out:'+fork.id)) && !responseScenes.has(edge.scene.id)
      ? 'preparation_play' : d01 ? 'play_continuation' : 'scene_action',ms:play});
    if (commonCallBudget) phases.push({phase:'shared_call',ms:commonCallBudget});
    if (closure) phases.push({phase:'closure',ms:closure});
    let position = time.get(edge.from), n = 0;
    for (const phase of phases) {
      const count = Math.ceil(phase.ms/limitMs), base = Math.floor(phase.ms/count), extra = phase.ms%count;
      for (let i=0;i<count;i++) {
        const ms = base+(i<extra?1:0);
        const slot = {id:`draft-${edge.scene.id}-${++n}`,sceneId:edge.scene.id,orderInScene:n,
          targetDurationS:ms/1000,phase:phase.phase,startS:position/1000,endS:(position+ms)/1000};
        slots.push(slot);
        if ((phase.phase === 'call_response_observation' && i===0) || phase.phase === 'shared_call') {
          if (ms < callMs) fail('first response clip cannot contain reserved call prefix.');
          calls.push({clipId:slot.id,callEndS:callMs/1000});
        }
        position += ms;
      }
    }
    sceneBudgets.push({sceneId:edge.scene.id,targetDurationS:duration/1000,clipCount:n});
  }
  const paths = [];
  function walk(id,prefix) {
    if (prefix.includes(id)) fail('cyclic graph path.');
    const sceneIds = [...prefix,id];
    if (graph.endSceneIds.includes(id)) {
      if (paths.length >= 1000) fail('too many graph paths.');
      const clips = sceneIds.flatMap(id=>slots.filter(c=>c.sceneId===id));
      const sum = clips.reduce((s,c)=>s+Math.round(c.targetDurationS*1000),0);
      if (sum !== totalMs) fail('internal path duration mismatch.');
      paths.push({sceneIds,targetDurationS:sum/1000,clipCount:clips.length}); return;
    }
    for (const next of outgoing(id)) walk(next,sceneIds);
  }
  walk(graph.startSceneId,[]);
  return {version:'1.0',targetDurationS:totalMs/1000,maxClipDurationS:limit,
    observationWindowS:d01?d01WindowS:null,callPrefixS:d01?callMs/1000:null,
    clips:slots,d01CallTiming:calls,durationBudget:{scenes:sceneBudgets,paths}};
}

function validateDurationDraft(plan,draft) {
  if (!draft) return;
  const fail = message => { throw new Error('Duration draft mismatch: '+message); };
  if (!Array.isArray(plan.clips) || plan.clips.length !== draft.clips.length) fail('clip count.');
  const clips = new Map(plan.clips.map(c=>[c.id,c]));
  if (clips.size !== draft.clips.length) fail('duplicate clip identity.');
  const equal = (a,b) => Number.isFinite(a) && Math.abs(a-b) <= Number.EPSILON*Math.max(1,Math.abs(a),Math.abs(b))*draft.clips.length;
  for (const slot of draft.clips) {
    const c = clips.get(slot.id);
    if (!c || c.sceneId !== slot.sceneId || c.orderInScene !== slot.orderInScene || !equal(c.targetDurationS,slot.targetDurationS)) fail('identity/order/duration: '+slot.id);
  }
  if (draft.d01CallTiming.length) {
    const timing = plan.d01CallTiming;
    if (!Array.isArray(timing) || timing.length !== draft.d01CallTiming.length || new Set(timing.map(c=>c.clipId)).size !== timing.length) fail('call identities.');
    for (const call of draft.d01CallTiming) {
      if (!equal(timing.find(c=>c.clipId===call.clipId)?.callEndS,call.callEndS)) fail('call prefix timing.');
    }
  }
}

module.exports = { createDurationDraft, validateDurationDraft };
