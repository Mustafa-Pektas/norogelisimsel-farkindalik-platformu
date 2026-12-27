const test = require('node:test');
const assert = require('node:assert/strict');
const { EventEmitter } = require('node:events');
const { validatePlanRequest, validatePlan, buildPlanPrompts, validateD01Observation, requiredD01ObservationSeconds, validateCharacterAge, validateD01ResponseTiming, durationDraftFor } = require('../scenario_clip_generation');
const { createScenarioInputHandler, loadCard, validateRequest } = require('../scenario_input_generation');
const request = { behaviorId: 'D01', cardVersion: '0.2', ageMonths: 31,
  sceneContext: 'Deniz evde küplerle oynuyor.', additionalInstructions: null };
const graph = { schemaVersion: '1.0', scenarioId: 'server-story', title: 'Taslak', language: 'tr',
  behaviorId: 'D01', cardVersion: '0.2', ageMonths: 31, startSceneId: 'start',
  scenes: ['start', 'a', 'b'].map(id => ({ id, description: id === 'start' ? 'Hazırlık oyunu. Anne adını söyler.' : `Sahne ${id}` })),
  transitions: ['a', 'b'].map(id => ({ fromSceneId: 'start', toSceneId: id, description: id })),
  endSceneIds: ['a', 'b'] };
const input = { request, graph, planId: 'generated-controlled-1' };
let sourceCard;
test.before(async () => { sourceCard = await loadCard(request); });
function plan() { return { schemaVersion: '1.0', planId: input.planId, scenarioId: graph.scenarioId,
  authoringNote: 'İncelenmemiş üretim taslağı.', continuityNotes: 'Aynı Deniz ve ev.',
  visualSuggestions: 'Üretilmiş görsel öneri: krem kıyafet.',
  d01CallTiming: [{ clipId: 'start-2', callEndS: 6 }],
  clips: graph.scenes.flatMap(s => [1, 2].map(orderInScene => ({ id: `${s.id}-${orderInScene}`,
    sceneId: s.id, orderInScene, targetDurationS: 6, plannedAction: s.description,
    initialState: ' Önce ', finalState: ' Sonra ', productionPrompt: ' Tam görsel metin ',
    voiceoverInstructions: ' Ayrı seslendirme; henüz ses üretilmedi. ' }))) }; }
class Response extends EventEmitter {
  constructor() { super(); this.statusCode = 200; this.bodies = []; }
  status(code) { this.statusCode = code; return this; }
  json(body) { this.bodies.push(body); }
}
function shortObservationPlan(endingDuration = 3) {
  const value = plan();
  value.d01CallTiming = [{clipId:'start-1',callEndS:3}];
  value.authoringNote = 'Gözlem penceresi tamamlandı.'; // Bu serbest iddia doğrulama yerine geçmez.
  value.clips = value.clips.filter(c => c.sceneId !== 'start' || c.orderInScene === 1);
  for (const c of value.clips) {
    c.targetDurationS = c.sceneId === 'start' ? 4 : c.orderInScene === 1 ? 5 : endingDuration;
  }
  return value;
}
test('Gerçek örneğin kontrollü karşılığı: 4−3+5+3=9 sn reddedilir; ham yanıt onarılmaz', async () => {
  const value = shortObservationPlan();
  assert.throws(() => validatePlan(JSON.stringify(value), input, sourceCard), /9 sn, gerekli 10 sn/);
  const raw = ` \n${JSON.stringify(value)}\n `;
  const res = new Response();
  await createScenarioInputHandler({ clipPlan: true, modelName: 'controlled', generate: async () => raw })({ body: input }, res);
  assert.equal(res.statusCode, 502);
  assert.equal(res.bodies[0].success, false);
  assert.equal(res.bodies[0].rawResponse, raw);
  assert.equal(res.bodies[0].plan, undefined);
  assert.deepEqual(value, shortObservationPlan());
});
test('Sınırda 10 sn her dal için ayrı kabul edilir; yalnız bir dal 9 sn ise plan reddedilir', () => {
  const value = shortObservationPlan(4);
  validateD01Observation(value, input, sourceCard);
  assert.deepEqual(validateD01Observation(value, input, sourceCard).map(p => p.postCallDurationS), [10, 10]);
  value.clips.find(c => c.id === 'b-2').targetDurationS = 3;
  assert.throws(() => validatePlan(JSON.stringify(value), input, sourceCard), /start → b; 9 sn/);
});
test('Çağrı zamanlaması eksik, tekrarlı, metinsel veya klip dışında olamaz', () => {
  for (const timing of [undefined, null, [], [{ clipId: 'missing', callEndS: 3 }],
    ...[0, -1, 4.01, '3', null].map(callEndS => [{ clipId: 'start-1', callEndS }]),
    [{ clipId: 'start-1', callEndS: 3 }, { clipId: 'start-1', callEndS: 3 }],
    [{ clipId: 'a-1', callEndS: 1 }], // Diğer yolda çağrı yok.
    [{ clipId: 'start-1', callEndS: 3 }, { clipId: 'a-1', callEndS: 1 }]]) {
    const value = shortObservationPlan(4); value.d01CallTiming = timing;
    assert.throws(() => validatePlan(JSON.stringify(value), input, sourceCard));
  }
});
test('Gerekli süre güvenilir kart kaynağından gelir; kaynak eksikse varsayılan 10 atanmaz', () => {
  const revised = { ...sourceCard, commonRules: sourceCard.commonRules.replaceAll('10 saniye', '13 saniye') };
  assert.equal(requiredD01ObservationSeconds(revised), 13);
  assert.throws(() => validatePlan(JSON.stringify(shortObservationPlan(4)), input, revised), /gerekli 13 sn/);
  assert.throws(() => requiredD01ObservationSeconds({ commonRules: '' }), /okunamadı/);
});
test('Ayrı dallarda birer çağrı olabilir; ortak çağrı eklenirse aynı yoldaki ikinci çağrı reddedilir', () => {
  const value = plan();
  value.d01CallTiming = [{ clipId: 'a-1', callEndS: 2 }, { clipId: 'b-1', callEndS: 2 }];
  assert.deepEqual(validateD01Observation(value, input, sourceCard).map(p => p.postCallDurationS), [10, 10]);
  value.d01CallTiming.push({ clipId: 'start-1', callEndS: 3 });
  assert.throws(() => validatePlan(JSON.stringify(value), input, sourceCard), /birden fazla çağrı/);
});
test('Ortak çağrı klibi d01CallTiming içinde bir kez listelenir; şema ve istem aynı tekil kayıt kuralını açıklar', async () => {
  const value = shortObservationPlan(4);
  value.d01CallTiming = [{ clipId: 'start-1', callEndS: 3 }];
  assert.deepEqual(validateD01Observation(value, input, sourceCard).map(path => path.postCallDurationS), [10, 10]);
  const schema = require('../scenario_clip_generation').planSchemaFor(input);
  assert.equal(schema.required.filter(field => field === 'd01CallTiming').length, 1);
  assert.equal(Object.keys(schema.properties).filter(field => field === 'd01CallTiming').length, 1);
  assert.match(schema.properties.d01CallTiming.description, /tek kayıt/);
  const prompt = buildPlanPrompts(input, sourceCard).system;
  assert.match(prompt, /HER BENZERSİZ KLİP için yalnız bir kayıt/);
  assert.match(prompt, /clipId kaydını dallar için TEKRARLAMA/);
});
test('D01 zamanı başka davranışa genellenmez; kamera koşulu istemde insan incelemesi olarak kalır', async () => {
  const value = plan(); delete value.d01CallTiming;
  const other = { ...input, request: { ...request, behaviorId: 'D02' }, graph: { ...graph, behaviorId: 'D02' } };
  validatePlan(JSON.stringify(value), other);
  const prompt = buildPlanPrompts(input, sourceCard).system;
  assert.ok(prompt.includes('başlangıç görüş alanı dışında, fakat kamera kadrajında görünür'));
  assert.ok(prompt.includes('Bu kamera/yerleşim koşulu insan incelemesindedir'));
});
test('Graf/istek referansları, erişim ve bitiş kuralları doğrulanır; dallar korunur', () => {
  assert.deepEqual(validatePlanRequest(input), input);
  for (const mutate of [x => x.graph.ageMonths = 24, x => x.graph.startSceneId = 'missing',
    x => x.graph.scenes.push(x.graph.scenes[0]), x => x.graph.transitions.pop(),
    x => x.graph.endSceneIds = ['start'], x => x.planId = 'd01-elle-hazirlanmis-klip-plani-001',
    x => delete x.request.sceneContext]) {
    const value = structuredClone(input); mutate(value); assert.throws(() => validatePlanRequest(value));
  }
});
function budgetFor(value, g = graph) {
  const paths = [];
  function walk(id, prefix) {
    const current = [...prefix,id];
    if (g.endSceneIds.includes(id)) { paths.push(current); return; }
    for (const edge of g.transitions.filter(e=>e.fromSceneId===id)) walk(edge.toSceneId,current);
  }
  walk(g.startSceneId,[]);
  const summary = ids => {
    const clips = value.clips.filter(c=>ids.includes(c.sceneId));
    return {targetDurationS:clips.reduce((sum,c)=>sum+c.targetDurationS,0),clipCount:clips.length};
  };
  return {scenes:g.scenes.map(s=>({sceneId:s.id,...summary([s.id])})),paths:paths.map(sceneIds=>({sceneIds,...summary(sceneIds)}))};
}
function draftedPlan(i) {
  const draft = durationDraftFor(i,sourceCard), value = plan();
  value.clips = draft.clips.map(slot=>({...value.clips[0],id:slot.id,sceneId:slot.sceneId,
    orderInScene:slot.orderInScene,targetDurationS:slot.targetDurationS,plannedAction:'Distinct event '+slot.id}));
  value.d01CallTiming = structuredClone(draft.d01CallTiming);
  value.durationBudget = structuredClone(draft.durationBudget);
  return value;
}
test('Fixed target draft accepts exact slots and rejects both short paths and in-range duration changes', () => {
  const i=structuredClone(input);
  i.request.production={structure:'branched',targetDurationS:150,maxClipDurationS:8};
  const value=draftedPlan(i);
  validatePlan(JSON.stringify(value),i,sourceCard);
  const short=structuredClone(value);
  for(const c of short.clips.filter(c=>c.sceneId==='b')) c.targetDurationS=1;
  assert.throws(()=>validatePlan(JSON.stringify(short),i,sourceCard),/hedefi 150 sn/);
  i.request.production.acceptedDurationRangeS={min:120,max:180};
  validatePlan(JSON.stringify(value),i,sourceCard);
  const changed=structuredClone(value);
  for(const c of changed.clips.filter(c=>c.sceneId==='b')) c.targetDurationS-=1;
  assert.throws(()=>validatePlan(JSON.stringify(changed),i,sourceCard),/draft mismatch/);
  const requestBody={requestVersion:'2.0',behaviors:[{behaviorId:'D01',cardVersion:'0.2'}],ageMonths:31,
    sceneContext:request.sceneContext,production:i.request.production};
  for(const range of [{min:151,max:180},{min:120,max:149},{min:0,max:180}]) {
    requestBody.production={...i.request.production,acceptedDurationRangeS:range};
    assert.throws(()=>validateRequest(requestBody),/acceptedDurationRangeS/);
  }
});
test('Sürümlü yaş grubu graf ve klip planında tam eşleşir; eski ay şeması değişmeden kalır', async () => {
  for (const id of ['12_18', '18_24', '24_36']) {
    const ageGroup = { contractVersion: '1.0', id };
    const ageRequest = { requestVersion: '3.0', behaviors: [{ behaviorId: 'D01', cardVersion: '0.2' }],
      ageGroup, sceneContext: request.sceneContext, additionalInstructions: request.additionalInstructions };
    const ageGraph = structuredClone(graph);
    ageGraph.schemaVersion = '1.2'; delete ageGraph.ageMonths; ageGraph.ageGroup = ageGroup;
    ageGraph.behaviors = ageRequest.behaviors;
    for (const scene of ageGraph.scenes) scene.behaviorIds = ['D01'];
    const ageInput = validatePlanRequest({ request: ageRequest, graph: ageGraph, planId: input.planId });
    const result = plan(); result.schemaVersion = '1.1'; result.ageGroup = ageGroup;
    assert.deepEqual(validatePlan(JSON.stringify(result), ageInput, sourceCard), result);
    const prompt = buildPlanPrompts(ageInput, sourceCard);
    assert.match(prompt.system, new RegExp(`Age-group contract metadata must match the graph exactly:.*${id}`));
    assert.ok(prompt.system.includes('Do not invent a representative month'));
    const wrong = structuredClone(result); wrong.ageGroup = { contractVersion: '1.0', id: '12_18' === id ? '18_24' : '12_18' };
    assert.throws(() => validatePlan(JSON.stringify(wrong), ageInput, sourceCard));
  }
});
test('Klipler tüm sahneleri kesintisiz sırayla kapsar; süre, kimlik ve ses alanı zorunlu', () => {
  assert.deepEqual(validatePlan(JSON.stringify(plan()), input, sourceCard), plan());
  for (const mutate of [p => p.clips = p.clips.filter(c => c.sceneId !== 'b'),
    p => p.clips[0].targetDurationS = 8.1, p => p.clips[0].targetDurationS = 0,
    p => p.clips[0].orderInScene = 3, p => p.clips[0].sceneId = 'missing',
    p => p.clips[0].id = p.clips[1].id, p => p.scenarioId = 'd01',
    p => delete p.clips[0].voiceoverInstructions, p => delete p.visualSuggestions]) {
    const value = plan(); mutate(value); assert.throws(() => validatePlan(JSON.stringify(value), input, sourceCard));
  }
});
test('Aynı güncel kart kaynağı; yaş/bağlam ve tam dallı graf modele gider', async () => {
  const card = await loadCard(request);
  const prompts = buildPlanPrompts(input, card);
  assert.deepEqual(JSON.parse(prompts.user), input);
  assert.ok(prompts.system.includes(card.section));
  assert.ok(prompts.system.includes(card.commonRules));
  assert.match(prompts.system, /voiceoverInstructions/);
  assert.match(prompts.system, /Üretilmiş görsel öneri/);
});
test('Alternatif sayısı sabit değildir; ortak başlangıç tek sahne olarak kalır', () => {
  const value = structuredClone(input);
  value.graph.scenes.push({ id: 'third', description: 'Üçüncü bitiş' });
  value.graph.endSceneIds.push('third');
  value.graph.transitions.push({ fromSceneId: 'start', toSceneId: 'third', description: 'Üçüncü alternatif' });
  const before = JSON.stringify(value.graph);
  validatePlanRequest(value);
  const result = plan();
  result.clips.push({ ...result.clips[0], id: 'third-1', sceneId: 'third' }, { ...result.clips[1], id: 'third-2', sceneId: 'third' });
  validatePlan(JSON.stringify(result), value, sourceCard);
  assert.equal(JSON.stringify(value.graph), before);
  assert.equal(value.graph.scenes.filter(s => s.id === 'start').length, 1);
});

test('D01 plan istemi tek çağrıyı, alan uyumunu ve bağımsız klip sürekliliğini ister; grafı değiştirmez', async () => {
  const value = structuredClone(input);
  value.graph.scenes[0].description = 'Deniz evde oynar. Annesi bir kez adını söyler.';
  const before = JSON.stringify(value);
  const prompts = buildPlanPrompts(value, await loadCard(request));
  assert.equal(prompts.user, before);
  assert.equal(JSON.stringify(value), before);
  for (const rule of ['D01 ÇAĞRI VE GÖZLEM PLANI', 'tek çağrıyı çoğaltma',
    'Yalnız çağrı klibinin plannedAction', 'initialState ve finalState',
    'voiceoverInstructions', 'çağrı bitiminden itibaren planla',
    'çağrı öncesi süreyi pencereye dahil etme', 'her alternatif yol için ayrı hesapla',
    'birbirini dışlayan dalların sürelerini toplayarak', 'devam kliplerinde çağrı tekrarlanmaz',
    'Her klip dış araçta bağımsız üretilir', 'kamera/kadraj',
    'Kaynakta verilen yetişkin konumu/duruşu', 'plannedAction,', 'initialState, finalState, productionPrompt ve continuityNotes',
    'ilgili klip alanlarında aynı öneriyi tutarlı taşı', 'baş/bakış yönünün çağıran kişiye dönmesidir',
    'göz teması veya tüm bedenin dönmesi gerekmez', 'Sesli/sözel yanıt varsa bunu yönelmeden ayrı olay olarak belirt',
    'yalnız yapısaldır', 'kesintisiz D01 denemesi ve zaman kanıtı henüz doğrulanmadı']) {
    assert.ok(prompts.system.includes(rule), rule);
  }
});

test('Klip istemi açık kamera tercihini korur; D02 nesne/konum/hedef eksiklerini öneri diye ayırır', async () => {
  const cameraRequest = { ...request, additionalInstructions: 'Sabit kamera, geniş açı.' };
  const cameraPrompts = buildPlanPrompts({ ...input, request: cameraRequest }, sourceCard);
  assert.ok(cameraPrompts.system.includes('İstek, ek yönerge veya graf sabit kamera açısı/kadrajı açıkça belirtiyorsa'));
  assert.ok(cameraPrompts.system.includes('gerekçesiz yakın plan, zoom veya yeniden kadraj ekleme'));
  assert.ok(cameraPrompts.system.includes('Sabit açı/kadraj belirtilmemişse bunu kullanıcı tercihi gibi varsayma'));

  const d02Request = { ...request, behaviorId: 'D02', additionalInstructions: 'Sabit kamera.' };
  const d02Input = { ...input, request: d02Request, graph: { ...graph, behaviorId: 'D02' } };
  const d02Card = await loadCard(d02Request);
  const d02Prompts = buildPlanPrompts(d02Input, d02Card);
  assert.ok(d02Prompts.system.includes('D02 NESNE VE HEDEF SÜREKLİLİĞİ'));
  assert.ok(d02Prompts.system.includes('iki sabit nesneyi birbirinden ayırt edilebilir kimlik ve görünür konumlarıyla belirt'));
  assert.ok(d02Prompts.system.includes('hangi nesnenin işaret edilen hedef olduğunu açıkça yaz'));
  assert.ok(d02Prompts.system.includes('Üretilmiş görsel öneri'));
  assert.ok(d02Prompts.system.includes('anlamsal olarak doğrulamaz ve içerik onayı değildir'));
  assert.deepEqual(JSON.parse(d02Prompts.user), d02Input);

  const d01Prompts = buildPlanPrompts(input, sourceCard);
  assert.ok(!d01Prompts.system.includes('D02 NESNE VE HEDEF SÜREKLİLİĞİ'));
});

test('Pilot pencere güncel kart metninden gelir; istemde bağımsız sabit süre veya klinik eşik yoktur', async () => {
  const card = await loadCard(request);
  assert.ok(card.commonRules.includes('10 saniyelik kesintisiz gözlem'));
  const original = buildPlanPrompts(input, card);
  assert.ok(original.system.includes(card.commonRules));
  // Yalnız testteki kaynak girdisi değiştirilir; gerçek kart dosyası değiştirilmez.
  const revised = { ...card, commonRules: card.commonRules.replaceAll('10 saniye', '13 saniye') };
  const modified = buildPlanPrompts(input, revised);
  assert.ok(modified.system.includes(revised.commonRules));
  assert.ok(modified.system.includes('13 saniyelik kesintisiz gözlem'));
  assert.ok(!modified.system.includes('10 saniye'));
  assert.ok(modified.system.includes('klinik tepki eşiği veya yanıt için son tarih değildir'));
});

test('D01 plan ayrıntıları başka kartın görev kurallarının yerine geçmez', async () => {
  const req = { ...request, behaviorId: 'D02' };
  const value = { ...input, request: req, graph: { ...graph, behaviorId: req.behaviorId } };
  const prompts = buildPlanPrompts(value, await loadCard(req));
  assert.ok(!prompts.system.includes('D01 ÇAĞRI VE GÖZLEM PLANI'));
  assert.deepEqual(JSON.parse(prompts.user), value);
});
test('Uyuşmayan graf isteği Gemini çağrılmadan reddedilir', async () => {
  let calls = 0;
  const value = structuredClone(input); value.graph.cardVersion = '0.1';
  const res = new Response();
  await createScenarioInputHandler({ clipPlan: true, modelName: 'controlled',
    generate: async () => { ++calls; return JSON.stringify(plan()); } })({ body: value }, res);
  assert.equal(res.statusCode, 400); assert.equal(calls, 0);
});
test('Endpoint: tek gerçek sağlayıcı çağrısının ham metni korunur; eksik plan başarı olmaz', async () => {
  for (const invalid of [false, true]) {
    const value = plan();
    if (invalid) value.clips = value.clips.filter(c => c.sceneId !== 'b');
    const raw = ` \n${JSON.stringify(value)}\n `;
    let calls = 0;
    const handler = createScenarioInputHandler({ clipPlan: true, modelName: 'controlled',
      generate: async (_, prompts) => { ++calls; assert.deepEqual(JSON.parse(prompts.user), input); return raw; } });
    const res = new Response(); await handler({ body: input }, res);
    assert.equal(calls, 1); assert.equal(res.statusCode, invalid ? 502 : 200);
    assert.equal(res.bodies[0].rawResponse, raw);
    assert.equal(res.bodies[0].success, !invalid);
    if (!invalid) {
      assert.deepEqual(res.bodies[0].input, input);
      assert.equal(res.bodies[0].validation, 'structure_only'); // Anlamsal onay değildir.
    }
  }
});
test('Timeout, bağlantı kapanışı ve sağlayıcı hatası örnek plan üretmez', async () => {
  for (const mode of ['timeout', 'disconnect', 'provider']) {
    let signalStarted, finish, timeout;
    const started = new Promise(r => { signalStarted = r; });
    const gate = new Promise(r => { finish = r; });
    const res = new Response();
    const handler = createScenarioInputHandler({ clipPlan: true, modelName: 'controlled',
      reportProviderError: () => {},
      timers: { setTimeout: fn => { timeout = fn; return 1; }, clearTimeout: () => {} },
      generate: async () => { signalStarted(); if (mode === 'provider') throw new Error('secret-not-logged'); return gate; } });
    const done = handler({ body: input }, res);
    await started;
    if (mode === 'timeout') timeout();
    if (mode === 'disconnect') res.emit('close');
    await done;
    finish(JSON.stringify(plan()));
    if (mode === 'disconnect') assert.equal(res.bodies.length, 0);
    else { assert.equal(res.bodies[0].success, false); assert.equal(res.statusCode, mode === 'timeout' ? 504 : 502); }
    assert.equal(res.listenerCount('close'), 0);
  }
});

test('Raw plan archived before rejected validation', async () => {
  const raw = JSON.stringify({ broken: true });
  let captured;
  const res = new Response();
  await createScenarioInputHandler({ clipPlan: true, modelName: 'controlled',
    generate: async () => raw, archivePlanResponse: async value => { captured = value; }
  })({ body: input }, res);
  assert.equal(captured.rawResponse, raw);
  assert.deepEqual(captured.input, input);
  assert.equal(res.statusCode, 502);
});

test('Age prose conflict is rejected, matching range is accepted', () => {
  const i = structuredClone(input); i.request.ageGroup = { contractVersion: '1.0', id: '12_18' };
  const p = plan(); p.schemaVersion = '1.1'; p.ageGroup = i.request.ageGroup;
  p.clips[0].productionPrompt = '30-36 ayl\u0131k Deniz';
  assert.throws(() => validatePlan(JSON.stringify(p), i, sourceCard), /Character age/);
  p.clips[0].productionPrompt = '12-18 ayl\u0131k Deniz';
  validatePlan(JSON.stringify(p), i, sourceCard);
});
test('D01 excludes following D02 task and explicitly timed extra stimulus', () => {
  const i = structuredClone(input);
  i.graph.scenes.find(s => s.id === 'b').behaviorIds = ['D02'];
  assert.throws(() => validatePlan(JSON.stringify(plan()), i, sourceCard), /yetersiz/);
  const p = plan(); p.clips.find(c => c.id === 'start-2').extraStimulusStartS = 0;
  assert.throws(() => validatePlan(JSON.stringify(p), input, sourceCard), /ek uyaran zamanlaması çelişkili/);
});

test('Separate extra stimulus: omission is absence; zero/before/equal call end is contradictory, later still cuts observation', () => {
  const p = plan();
  p.d01CallTiming = [{clipId:'a-1',callEndS:2}, {clipId:'b-1',callEndS:2}];
  validatePlan(JSON.stringify(p), input, sourceCard);
  const call = p.clips.find(c => c.id === 'a-1');
  for (const time of [0, 1, 2]) {
    call.extraStimulusStartS = time;
    assert.throws(() => validatePlan(JSON.stringify(p), input, sourceCard),
      /a-1; extraStimulusStartS=.*callEndS=2.*0 yok anlamına gelmez/);
    assert.equal(call.extraStimulusStartS, time);
  }
  call.extraStimulusStartS = 3;
  assert.throws(() => validatePlan(JSON.stringify(p), input, sourceCard), /1 sn, gerekli 10 sn/);
  delete call.extraStimulusStartS;
  p.clips.find(c => c.id === 'a-2').extraStimulusStartS = 6;
  validatePlan(JSON.stringify(p), input, sourceCard);
  p.clips.find(c => c.id === 'a-2').extraStimulusStartS = 0;
  assert.throws(() => validatePlan(JSON.stringify(p), input, sourceCard), /4 sn, gerekli 10 sn/);
  const schema = require('../scenario_clip_generation').planSchemaFor(input).properties.clips.items;
  assert(!schema.required.includes('extraStimulusStartS'));
  assert.match(schema.properties.extraStimulusStartS.description, /Omit this field/);
  assert.match(buildPlanPrompts(input,sourceCard).system, /NEVER the primary name call/);
  assert.match(buildPlanPrompts(input,sourceCard).system, /OMIT extraStimulusStartS entirely/);
});

// Synthetic regression; original recordings stay outside the commit.
const reported = require('./fixtures/d01_timeline_regression.json');
const reportedGraph = { behaviorId:'D01', startSceneId:'start', endSceneIds:['ending_1','ending_2'],
  scenes:['start','alternative_1','alternative_2','ending_1','ending_2'].map(id => ({id})),
  transitions:[['start','alternative_1'],['start','alternative_2'],['alternative_1','ending_1'],['alternative_2','ending_2']]
    .map(([fromSceneId,toSceneId]) => ({fromSceneId,toSceneId})) };
test('Recorded failure regression: both synthetic ASCII age expressions conflict with 18_24', () => {
  for (const value of [reported.continuityNotes,reported.productionPrompt]) {
    assert.throws(() => validateCharacterAge({continuityNotes:value,clips:[]}, reported.ageGroup), /ageGroup=18_24: 24-36 ay/);
  }
});
test('Recorded failure regression: sufficient 138s does not validate a fork 115s after call end', () => {
  assert.equal(reported.clips.filter(c => c.sceneId==='start').reduce((s,c)=>s+c.targetDurationS,0),128);
  assert.deepEqual(validateD01Observation(reported,{graph:reportedGraph},sourceCard).map(p=>p.postCallDurationS),[138,138]);
  assert.throws(() => validateD01ResponseTiming(reported,reportedGraph), /fork at 128 s.*call end 13 s/);
});
test('Aligned shared call or equal per-alternative call prefixes; no clinical latency constant', () => {
  validateD01ResponseTiming(plan(),graph);
  const p=plan();p.d01CallTiming=[{clipId:'a-1',callEndS:2},{clipId:'b-1',callEndS:2}];
  validateD01ResponseTiming(p,graph);
  p.d01CallTiming[1].callEndS=3;
  assert.throws(()=>validateD01ResponseTiming(p,graph),/same call-prefix timing/);
});

test('Targeted prompt provides authoritative code slots without changing the request', () => {
  const i=structuredClone(input);
  i.request.production={structure:'branched',targetDurationS:150,maxClipDurationS:8,acceptedDurationRangeS:{min:120,max:180}};
  const before=JSON.stringify(i);
  const {system,user}=buildPlanPrompts(i,sourceCard);
  assert.match(system,/CODE-COMPUTED DURATION DRAFT IS AUTHORITATIVE/);
  assert.match(system,/Copy EVERY supplied clip id/);
  assert.match(system,/Copy durationBudget and d01CallTiming exactly/);
  assert.match(system,/preparation_play before the call/);
  assert.match(system,/Remaining time is play_continuation and closure after observation/);
  assert.match(system,/repeated actions\/poses, static waiting, slow motion, loops/);
  const payload=JSON.parse(user), {durationDraft,...unchanged}=payload;
  assert.deepEqual(unchanged,i);assert.equal(JSON.stringify(i),before);
  assert.deepEqual(durationDraft,durationDraftFor(i,sourceCard));
  assert.ok(durationDraft.durationBudget.paths.every(p=>p.targetDurationS===150));
  const schema=require('../scenario_clip_generation').planSchemaFor(i);
  assert.ok(schema.required.includes('durationBudget'));
  const legacy=require('../scenario_clip_generation').planSchemaFor(input);
  assert.ok(!legacy.required.includes('durationBudget'));
  assert.ok(!Object.hasOwn(legacy.properties,'durationBudget'));
});
test('Controlled 47s path is rejected even when model claims 150s; acceptance stays 120-180', () => {
  const i=structuredClone(input);
  i.request.production={structure:'branched',targetDurationS:150,maxClipDurationS:8,acceptedDurationRangeS:{min:120,max:180}};
  const p=plan();
  p.clips=graph.scenes.flatMap(scene=>[8,8,scene.id==='start'?8:7].map((targetDurationS,index)=>({
    ...p.clips[0], id:scene.id+'-'+(index+1),sceneId:scene.id,orderInScene:index+1,targetDurationS})));
  p.d01CallTiming=[{clipId:'start-3',callEndS:8}];p.durationBudget=budgetFor(p);
  for(const b of p.durationBudget.paths) b.targetDurationS=150;
  assert.throws(()=>validatePlan(JSON.stringify(p),i,sourceCard),/47 sn.*120.*180/);
});
test('Independent scene/path sums reject false budgets, missing/duplicate coverage and clip counts', () => {
  const i=structuredClone(input);
  i.request.production={structure:'branched',targetDurationS:24,maxClipDurationS:8};
  const p=draftedPlan(i);
  assert.deepEqual(validatePlan(JSON.stringify(p),i,sourceCard),p);
  for (const mutate of [
    q=>delete q.durationBudget,
    q=>q.durationBudget.scenes[0].targetDurationS++,
    q=>q.durationBudget.scenes[0].clipCount++,
    q=>q.durationBudget.paths[0].targetDurationS++,
    q=>q.durationBudget.paths[0].clipCount++,
    q=>q.durationBudget.paths[1]=q.durationBudget.paths[0],
    q=>q.durationBudget.scenes[1]=q.durationBudget.scenes[0],
    q=>q.durationBudget.paths[0].sceneIds.reverse(),
  ]) {
    const changed=structuredClone(p);mutate(changed);
    assert.throws(()=>validatePlan(JSON.stringify(changed),i,sourceCard),/budget/i);
  }
});
