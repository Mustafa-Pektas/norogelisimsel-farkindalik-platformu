const test = require('node:test');
const assert = require('node:assert/strict');
const { validateRequest, loadCard } = require('../scenario_input_generation');
const { validatePlanRequest, planSchemaFor, buildPlanPrompts, validatePlan, durationDraftFor } = require('../scenario_clip_generation');
const { budgetGraph, codePlan } = require('../scenario_staged_generation');

const ageGroup = { contractVersion: '1.0', id: '24_36' };
const d01d02Refs = [
  { behaviorId: 'D01', cardVersion: '0.2' },
  { behaviorId: 'D02', cardVersion: '0.2' },
];

test('segment_45s profili 45 sn klip ust sinirini acar, 8 sn varsayilani aynen korunur', () => {
  const req45 = validateRequest({
    requestVersion: '3.0',
    behaviors: d01d02Refs,
    ageGroup,
    sceneContext: 'Oturma odasinda hali uzerinde anne ve cocuk oyun oynuyor.',
    production: {
      structure: 'branched',
      clipProfile: 'segment_45s',
      targetDurationS: 135,
      maxClipDurationS: 45,
      acceptedDurationRangeS: { min: 120, max: 180 },
    },
  });
  assert.equal(req45.production.clipProfile, 'segment_45s');
  assert.equal(req45.production.maxClipDurationS, 45);

  // 45 sn profilinde 46 sn reddedilir.
  assert.throws(() => validateRequest({
    requestVersion: '3.0',
    behaviors: d01d02Refs,
    ageGroup,
    sceneContext: 'Oturma odasinda oyun.',
    production: { structure: 'branched', clipProfile: 'segment_45s', targetDurationS: 135, maxClipDurationS: 46 },
  }), /45 saniye/);

  // Bilinmeyen profil reddedilir.
  assert.throws(() => validateRequest({
    requestVersion: '3.0',
    behaviors: d01d02Refs,
    ageGroup,
    sceneContext: 'Oturma odasinda oyun.',
    production: { structure: 'branched', clipProfile: 'segment_60s', targetDurationS: 120, maxClipDurationS: 30 },
  }));

  // Varsayilan (clipProfile yok) ve short_8s hala 9 sn'yi reddeder.
  for (const prod of [
    { structure: 'branched', targetDurationS: 120, maxClipDurationS: 9 },
    { structure: 'branched', clipProfile: 'short_8s', targetDurationS: 120, maxClipDurationS: 9 },
  ]) {
    assert.throws(() => validateRequest({
      requestVersion: '3.0',
      behaviors: d01d02Refs,
      ageGroup,
      sceneContext: 'Oturma odasinda oyun.',
      production: prod,
    }), /8 saniye/);
  }
});

test('segment_45s klip plani sema, prompt, 135 sn (3x45) butce ve D01 gozlem penceresiyle dogrulanir', async () => {
  const request = validateRequest({
    requestVersion: '3.0',
    behaviors: d01d02Refs,
    ageGroup,
    sceneContext: 'Anne ve cocuk halida ahşap bloklarla oynuyor.',
    production: {
      structure: 'branched',
      clipProfile: 'segment_45s',
      targetDurationS: 135,
      maxClipDurationS: 45,
      acceptedDurationRangeS: { min: 120, max: 180 },
    },
  });
  const card = await loadCard(request);
  const graph = {
    schemaVersion: '1.2',
    scenarioId: 'generated-happywan-45s',
    title: 'D01+D02 45 sn segment senaryosu',
    language: 'tr',
    ageGroup,
    behaviorId: 'D01',
    cardVersion: '0.2',
    behaviors: d01d02Refs,
    startSceneId: 'common',
    scenes: [
      { id: 'common', title: 'Ortak baslangic', description: 'Cocuk halida bloklarla oynar. Anne bir kez "Deniz" der.', behaviorIds: ['D01'] },
      { id: 'resp_a', title: 'Yonelme var', description: 'Cocuk anneye doner ve gulumser.', behaviorIds: ['D01'] },
      { id: 'resp_b', title: 'Yonelme yok', description: 'Cocuk bloklara bakmayi surdurur.', behaviorIds: ['D01'] },
      { id: 'end_a', title: 'Isarete yonelme A', description: 'Anne raftaki ayicigi isaret eder; cocuk bakar.', behaviorIds: ['D02'] },
      { id: 'end_b', title: 'Isarete yonelme B', description: 'Anne raftaki ayicigi isaret eder; cocuk yerdeki blokta kalir.', behaviorIds: ['D02'] },
    ],
    transitions: [
      { fromSceneId: 'common', toSceneId: 'resp_a', description: 'Isme yonelir' },
      { fromSceneId: 'common', toSceneId: 'resp_b', description: 'Isme yonelmez' },
      { fromSceneId: 'resp_a', toSceneId: 'end_a', description: 'Devam A' },
      { fromSceneId: 'resp_b', toSceneId: 'end_b', description: 'Devam B' },
    ],
    endSceneIds: ['end_a', 'end_b'],
  };

  const input = validatePlanRequest({ request, graph, planId: 'generated-happywan-plan-1' });
  const schema = planSchemaFor(input);
  assert.ok(schema.required.includes('clipProfile'));
  assert.deepEqual(schema.properties.clipProfile.enum, ['segment_45s']);

  const prompts = buildPlanPrompts(input, card);
  assert.match(prompts.system, /targetDurationS <= 45 saniye/);
  assert.match(prompts.system, /Her klip en fazla 45 saniyedir/);
  assert.match(prompts.system, /segment_45s/);

  const draft = durationDraftFor(input, card);
  assert.equal(draft.maxClipDurationS, 45);
  assert.equal(draft.targetDurationS, 135);
  assert.ok(draft.clips.some(c => c.targetDurationS > 8 && c.targetDurationS <= 45),
    '45 sn modunda 8 sn ustu uzun segment klipleri uretilmelidir');
  assert.ok(draft.clips.every(c => c.targetDurationS > 0 && c.targetDurationS <= 45));

  const validPlan = {
    schemaVersion: '1.1',
    planId: input.planId,
    scenarioId: graph.scenarioId,
    ageGroup,
    clipProfile: 'segment_45s',
    authoringNote: '45 sn HappyWan segment taslagi; insan incelemesi gerekir.',
    continuityNotes: 'Ayni oda, ayni kiyafet ve ayni ahsap bloklar.',
    visualSuggestions: 'Uretilmis gorsel oneri: sabit genis kadraj.',
    clips: draft.clips.map(slot => ({
      id: slot.id,
      sceneId: slot.sceneId,
      orderInScene: slot.orderInScene,
      targetDurationS: slot.targetDurationS,
      plannedAction: `Eylem ${slot.id}`,
      initialState: 'Baslangic durumu',
      finalState: 'Bitis durumu',
      productionPrompt: `Prompt ${slot.id}`,
      voiceoverInstructions: 'Sessizlik.',
    })),
    d01CallTiming: draft.d01CallTiming,
    durationBudget: draft.durationBudget,
  };
  assert.deepEqual(validatePlan(JSON.stringify(validPlan), input, card), validPlan);

  // clipProfile eksikse reddedilir.
  const withoutProfile = structuredClone(validPlan);
  delete withoutProfile.clipProfile;
  assert.throws(() => validatePlan(JSON.stringify(withoutProfile), input, card), /profil/i);

  // 8 sn istekte planSchemaFor clipProfile istemez ve clipProfile gelirse reddeder.
  const input8s = structuredClone(input);
  input8s.request = validateRequest({
    ...request,
    production: { structure: 'branched', targetDurationS: 135, maxClipDurationS: 8 },
  });
  assert.ok(!Object.hasOwn(planSchemaFor(input8s).properties, 'clipProfile'));
});

test('segment_45s asamali v2 (codePlan) 40 sn atomik eylemle calisir ve 45 sn tek hedefi destekler', async () => {
  const request = validateRequest({
    requestVersion: '3.0',
    behaviors: [{ behaviorId: 'D02', cardVersion: '0.2' }],
    ageGroup,
    sceneContext: 'Anne raftaki ayicigi isaret ediyor.',
    eventStructureVersion: '2.0',
    production: {
      structure: 'branched',
      clipProfile: 'segment_45s',
      targetDurationS: 45,
      maxClipDurationS: 45,
    },
  });
  const card = await loadCard(request);
  const continuity = {
    entities: [
      { id: 'child', role: 'child', appearance: 'Mavi tisortlu cocuk' },
      { id: 'mother', role: 'adult', appearance: 'Yesil kazakli anne' },
      { id: 'bear', role: 'object', appearance: 'Sari pelus ayicik' },
      { id: 'blocks', role: 'object', appearance: 'Ahsap bloklar' },
    ],
    initialState: [
      { entityId: 'child', property: 'location', value: 'hali_onu' },
      { entityId: 'child', property: 'posture', value: 'sitting' },
      { entityId: 'child', property: 'gazeTarget', value: 'blocks' },
      { entityId: 'mother', property: 'location', value: 'hali_yani' },
      { entityId: 'mother', property: 'posture', value: 'sitting' },
      { entityId: 'mother', property: 'gazeTarget', value: 'child' },
      { entityId: 'bear', property: 'location', value: 'raf' },
      { entityId: 'bear', property: 'status', value: 'upright' },
      { entityId: 'blocks', property: 'location', value: 'hali_onu' },
      { entityId: 'blocks', property: 'status', value: 'loose' },
    ],
  };
  const value = {
    commonStart: 'Anne ve cocuk halida oturuyor.',
    structure: 'branched',
    commonBehaviorIds: ['D02'],
    eventStructureVersion: '2.0',
    continuity,
    commonEvents: [
      {
        id: 'prep_1',
        title: 'Hazirlik',
        description: 'Cocuk halidaki bloklara bakar.',
        behaviorIds: ['D02'],
        eventPhase: 'preparation',
        production: {
          actionKind: 'establish',
          subjects: ['child', 'mother', 'blocks'],
          minDurationS: 3,
          preferredDurationS: 3,
          maxDurationS: 3,
          preconditions: [],
          effects: [],
          audio: { kind: 'silence' },
        },
      },
    ],
    alternatives: [
      {
        title: 'Ayiciga bakar',
        continuation: 'Anne raftaki ayicigi isaret eder, cocuk ayiciga bakar.',
        ending: 'Oyun sakin biter.',
        behaviorIds: ['D02'],
        events: [
          {
            id: 'a_point',
            title: 'Isaret ve bakis',
            description: 'Anne raftaki ayicigi isaret eder; cocuk basini ayiciga cevirir.',
            behaviorIds: ['D02'],
            eventPhase: 'play',
            production: {
              actionKind: 'change',
              subjects: ['child', 'mother', 'bear'],
              minDurationS: 30,
              preferredDurationS: 38,
              maxDurationS: 40,
              preconditions: [],
              effects: [{ entityId: 'child', property: 'gazeTarget', from: 'blocks', to: 'bear' }],
              audio: { kind: 'silence' },
            },
          },
          {
            id: 'a_close',
            title: 'Kapanis A',
            description: 'Cocuk tekrar bloklara doner.',
            behaviorIds: ['D02'],
            eventPhase: 'closure',
            production: {
              actionKind: 'change',
              subjects: ['child', 'blocks'],
              minDurationS: 4,
              preferredDurationS: 4,
              maxDurationS: 6,
              preconditions: [],
              effects: [{ entityId: 'child', property: 'gazeTarget', from: 'bear', to: 'blocks' }],
              audio: { kind: 'silence' },
            },
          },
        ],
      },
      {
        title: 'Bloklarda kalir',
        continuation: 'Anne isaret eder; cocuk bloklarla oynamaya devam eder.',
        ending: 'Oyun sakin biter.',
        behaviorIds: ['D02'],
        events: [
          {
            id: 'b_play',
            title: 'Blok dizme',
            description: 'Cocuk ahsap bloklari ust uste dizer.',
            behaviorIds: ['D02'],
            eventPhase: 'play',
            production: {
              actionKind: 'change',
              subjects: ['child', 'blocks'],
              minDurationS: 30,
              preferredDurationS: 38,
              maxDurationS: 40,
              preconditions: [],
              effects: [{ entityId: 'blocks', property: 'status', from: 'loose', to: 'stacked' }],
              audio: { kind: 'silence' },
            },
          },
          {
            id: 'b_close',
            title: 'Kapanis B',
            description: 'Cocuk bloklari halinin uzerine birakir.',
            behaviorIds: ['D02'],
            eventPhase: 'closure',
            production: {
              actionKind: 'change',
              subjects: ['child', 'blocks'],
              minDurationS: 4,
              preferredDurationS: 4,
              maxDurationS: 6,
              preconditions: [],
              effects: [{ entityId: 'blocks', property: 'status', from: 'stacked', to: 'spread' }],
              audio: { kind: 'silence' },
            },
          },
        ],
      },
    ],
    closingEvents: [],
  };

  const outline = structuredClone(value);
  delete outline.continuity;
  for (const e of [...outline.commonEvents, ...outline.alternatives.flatMap(a => a.events)]) {
    e.production = {
      actionKind: e.production.actionKind,
      minDurationS: e.production.minDurationS,
      preferredDurationS: e.production.preferredDurationS,
      maxDurationS: e.production.maxDurationS,
    };
  }
  const reviewed = budgetGraph(outline, request, card);
  assert.equal(reviewed.draft.targetDurationS, 45);

  const { plan } = codePlan(request, value, 'generated-staged-45s', card);
  assert.equal(plan.clipProfile, 'segment_45s');
  assert.equal(plan.clips.find(c => c.sceneId === 'a_point').targetDurationS, 38);
  assert.ok(plan.durationBudget.paths.every(p => p.targetDurationS === 45));
});
