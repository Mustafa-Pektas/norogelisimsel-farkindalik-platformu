import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:neuro_awareness_app/models/scenario_age_group.dart';
import 'package:neuro_awareness_app/models/scenario_behavior_ref.dart';
import 'package:neuro_awareness_app/models/scenario_clip_plan.dart';
import 'package:neuro_awareness_app/models/scenario_generation_request.dart';
import 'package:neuro_awareness_app/models/scenario_graph.dart';
import 'package:neuro_awareness_app/models/scenario_input.dart';
import 'package:neuro_awareness_app/models/scenario_workspace_draft.dart';
import 'package:neuro_awareness_app/screens/clip_production_plan_screen.dart';
import 'package:neuro_awareness_app/screens/staged_scenario_screen.dart';
import 'package:neuro_awareness_app/screens/synthetic_video_studio_screen.dart';
import 'package:neuro_awareness_app/services/clip_plan_generation_service.dart';
import 'package:neuro_awareness_app/services/graph_playback_controller.dart';
import 'package:neuro_awareness_app/services/http_scenario_generation_service.dart';
import 'package:neuro_awareness_app/services/scenario_draft_store.dart';
import 'package:neuro_awareness_app/services/scenario_generation_service.dart';
import 'package:neuro_awareness_app/services/scenario_graph_converter.dart';

import 'support/fake_graph_playback.dart';

class _RecordingGenerationService implements ScenarioGenerationService {
  final requests = <ScenarioGenerationRequest>[];

  @override
  bool get isAvailable => true;

  @override
  String get availabilityMessage => 'Hazır';

  @override
  ScenarioGenerationJob start(ScenarioGenerationRequest request) {
    requests.add(request);
    final raw = request.linear
        ? jsonEncode({
            'structure': 'linear',
            'commonStart': 'Anne ve çocuk halıda oynuyor.',
            'alternatives': [],
            'linearScenes': [
              {'title': 'Hazırlık', 'description': 'Çocuk bloklarla oynar.', 'behaviorIds': ['D02']},
              {'title': 'İşaret', 'description': 'Anne ayıcığı işaret eder.', 'behaviorIds': ['D02']},
              {'title': 'Kapanış', 'description': 'Oyun sakin biter.', 'behaviorIds': ['D02']},
            ],
          })
        : jsonEncode({
      'structure': request.production?.structure ?? 'branched',
      'eventStructureVersion': request.eventStructureVersion,
      'commonStart': 'Anne ve çocuk halıda oynuyor.',
      'commonBehaviorIds': request.behaviors.map((b) => b.behaviorId).toList(),
      'commonEvents': [
        {
          'id': 'prep_1',
          'title': 'Hazırlık',
          'description': 'Çocuk bloklarla oynar.',
          'behaviorIds': ['D02'],
          'eventPhase': 'preparation',
          if (request.eventStructureVersion == '2.0')
            'production': {
              'actionKind': 'establish',
              'subjects': ['child', 'mother', 'blocks'],
              'minDurationS': 3,
              'preferredDurationS': 3,
              'maxDurationS': 3,
              'preconditions': [],
              'effects': [],
              'audio': {'kind': 'silence'},
            },
        },
      ],
      'alternatives': [
        {
          'title': 'İşarete bakar',
          'continuation': 'Çocuk raftaki ayıcığa bakar.',
          'ending': 'Oyun sakin biter.',
          'behaviorIds': ['D02'],
          'events': [
            {
              'id': 'a_play',
              'title': 'İşaret ve bakış',
              'description': 'Anne raftaki ayıcığı işaret eder; çocuk ayıcığa bakar.',
              'behaviorIds': ['D02'],
              'eventPhase': 'play',
              if (request.eventStructureVersion == '2.0')
                'production': {
                  'actionKind': 'change',
                  'subjects': ['child', 'mother', 'bear'],
                  'minDurationS': 30,
                  'preferredDurationS': 38,
                  'maxDurationS': 40,
                  'preconditions': [],
                  'effects': [
                    {'entityId': 'child', 'property': 'gazeTarget', 'from': 'blocks', 'to': 'bear'},
                  ],
                  'audio': {'kind': 'silence'},
                },
            },
            {
              'id': 'a_end',
              'title': 'Kapanış A',
              'description': 'Çocuk tekrar bloklara bakar.',
              'behaviorIds': ['D02'],
              'eventPhase': 'closure',
              if (request.eventStructureVersion == '2.0')
                'production': {
                  'actionKind': 'change',
                  'subjects': ['child', 'blocks'],
                  'minDurationS': 4,
                  'preferredDurationS': 4,
                  'maxDurationS': 6,
                  'preconditions': [],
                  'effects': [
                    {'entityId': 'child', 'property': 'gazeTarget', 'from': 'bear', 'to': 'blocks'},
                  ],
                  'audio': {'kind': 'silence'},
                },
            },
          ],
        },
      ],
      'closingEvents': [],
      if (request.eventStructureVersion == '2.0')
        'continuity': {
          'entities': [
            {'id': 'child', 'role': 'child', 'appearance': 'Mavi tişörtlü çocuk'},
            {'id': 'mother', 'role': 'adult', 'appearance': 'Yeşil kazaklı anne'},
            {'id': 'bear', 'role': 'object', 'appearance': 'Sarı peluş ayı'},
            {'id': 'blocks', 'role': 'object', 'appearance': 'Ahşap bloklar'},
          ],
          'initialState': [
            {'entityId': 'child', 'property': 'location', 'value': 'hali_onu'},
            {'entityId': 'child', 'property': 'posture', 'value': 'sitting'},
            {'entityId': 'child', 'property': 'gazeTarget', 'value': 'blocks'},
            {'entityId': 'mother', 'property': 'location', 'value': 'hali_yani'},
            {'entityId': 'mother', 'property': 'posture', 'value': 'sitting'},
            {'entityId': 'mother', 'property': 'gazeTarget', 'value': 'child'},
            {'entityId': 'bear', 'property': 'location', 'value': 'raf'},
            {'entityId': 'bear', 'property': 'status', 'value': 'upright'},
            {'entityId': 'blocks', 'property': 'location', 'value': 'hali_onu'},
            {'entityId': 'blocks', 'property': 'status', 'value': 'loose'},
          ],
        },
    });
    return _ImmediateJob(raw);
  }
}

class _ImmediateJob implements ScenarioGenerationJob {
  _ImmediateJob(String raw) : response = Future.value(raw);
  @override
  final Future<String> response;
  @override
  Future<void> cancel() async {}
  @override
  Future<void> dispose() async {}
}

class _UnusedClipPlanService implements ClipPlanGenerationService {
  @override
  ScenarioGenerationJob startPlan(ClipPlanGenerationRequest input) {
    throw UnimplementedError();
  }
}

class _MemoryDraftStore extends ScenarioDraftStore {
  @override
  Future<ScenarioWorkspaceDraft?> load() async => null;
  @override
  Future<void> save(ScenarioWorkspaceDraft draft) async {}
  @override
  Future<void> delete() async {}
}

ScenarioGraph _branched45sGraph() => ScenarioGraph(
  schemaVersion: '1.2',
  scenarioId: 'generated-happywan-45s',
  title: 'D01+D02 45 sn segment grafı',
  language: 'tr',
  ageGroup: ScenarioAgeGroup.months24To36,
  behaviorId: 'D01',
  cardVersion: '0.2',
  behaviors: [
    ScenarioBehaviorRef(behaviorId: 'D01', cardVersion: '0.2'),
    ScenarioBehaviorRef(behaviorId: 'D02', cardVersion: '0.2'),
  ],
  clipProfile: ScenarioProductionSettings.segment45sClipProfile,
  startSceneId: 'common',
  scenes: [
    ScenarioScene(id: 'common', title: 'Ortak başlangıç', description: 'Çocuk halıda oynar, anne adını bir kez söyler.', behaviorIds: ['D01']),
    ScenarioScene(id: 'branch_a', title: 'İsme yönelir', description: 'Çocuk anneye döner.', behaviorIds: ['D01']),
    ScenarioScene(id: 'branch_b', title: 'İsme yönelmez', description: 'Çocuk oyuncakta kalır.', behaviorIds: ['D01']),
    ScenarioScene(id: 'end_a', title: 'İşaret kapanış A', description: 'Anne ayıcığı işaret eder; çocuk bakar.', behaviorIds: ['D02']),
    ScenarioScene(id: 'end_b', title: 'İşaret kapanış B', description: 'Anne ayıcığı işaret eder; çocuk bakmaz.', behaviorIds: ['D02']),
  ],
  transitions: [
    ScenarioTransition(fromSceneId: 'common', toSceneId: 'branch_a', label: 'Yönelme var', description: 'Çocuk anneye bakar.'),
    ScenarioTransition(fromSceneId: 'common', toSceneId: 'branch_b', label: 'Yönelme yok', description: 'Çocuk oyuncağa bakar.'),
    ScenarioTransition(fromSceneId: 'branch_a', toSceneId: 'end_a', description: 'A kapanışı'),
    ScenarioTransition(fromSceneId: 'branch_b', toSceneId: 'end_b', description: 'B kapanışı'),
  ],
  endSceneIds: ['end_a', 'end_b'],
);

ScenarioClipPlan _branched45sPlan() => ScenarioClipPlan(
  schemaVersion: '1.1',
  planId: 'generated-happywan-plan-45s',
  scenarioId: 'generated-happywan-45s',
  ageGroup: ScenarioAgeGroup.months24To36,
  clipProfile: ScenarioProductionSettings.segment45sClipProfile,
  authoringNote: '45 sn HappyWan segment taslağı; insan incelemesi gerekir.',
  continuityNotes: 'Aynı oturma odası, aynı ahşap bloklar ve sarı peluş ayı.',
  visualSuggestions: 'Üretilmiş görsel öneri: sabit geniş kadraj.',
  d01CallTiming: [D01PlannedCall(clipId: 'clip_common', callEndS: 45)],
  clips: [
    PlannedClip(
      id: 'clip_common',
      sceneId: 'common',
      orderInScene: 1,
      targetDurationS: 45,
      maxAllowedDurationS: 45,
      plannedAction: 'Ortak oyun ve 45. saniyede isim çağrısı bitişi.',
      initialState: 'Çocuk bloklarla oynuyor.',
      finalState: 'Anne bir kez adını söyledi.',
      productionPrompt: 'Sabit geniş kadraj, çocuk halıda bloklarla oynuyor.',
      voiceoverInstructions: 'Anne 43. saniyede bir kez adını söyler, 45. saniyede biter.',
    ),
    PlannedClip(
      id: 'clip_a',
      sceneId: 'branch_a',
      orderInScene: 1,
      targetDurationS: 45,
      maxAllowedDurationS: 45,
      plannedAction: 'Çocuk anneye dönüp gülümser ve gözlem penceresi tamamlanır.',
      initialState: 'Anne adını söyledi.',
      finalState: 'Çocuk anneye bakıyor.',
      productionPrompt: 'Çocuk başını anneye çevirir ve oyunu sürdürür.',
      voiceoverInstructions: 'Sessizlik.',
    ),
    PlannedClip(
      id: 'clip_b',
      sceneId: 'branch_b',
      orderInScene: 1,
      targetDurationS: 45,
      maxAllowedDurationS: 45,
      plannedAction: 'Çocuk bloklarla oynamaya devam eder.',
      initialState: 'Anne adını söyledi.',
      finalState: 'Çocuk bloklara bakmayı sürdürüyor.',
      productionPrompt: 'Çocuk başını kaldırmadan blok dizmeye devam eder.',
      voiceoverInstructions: 'Sessizlik.',
    ),
    PlannedClip(
      id: 'clip_end_a',
      sceneId: 'end_a',
      orderInScene: 1,
      targetDurationS: 45,
      maxAllowedDurationS: 45,
      plannedAction: 'Anne raftaki ayıcığı işaret eder, çocuk ayıcığa bakar.',
      initialState: 'Çocuk anneye bakıyor.',
      finalState: 'Çocuk raftaki ayıcığa bakıyor.',
      productionPrompt: 'Anne raftaki sarı ayıcığı işaret eder, çocuk yönelir.',
      voiceoverInstructions: 'Sessizlik.',
    ),
    PlannedClip(
      id: 'clip_end_b',
      sceneId: 'end_b',
      orderInScene: 1,
      targetDurationS: 45,
      maxAllowedDurationS: 45,
      plannedAction: 'Anne raftaki ayıcığı işaret eder, çocuk blokta kalır.',
      initialState: 'Çocuk bloklara bakıyor.',
      finalState: 'Çocuk bloklara bakmayı sürdürüyor.',
      productionPrompt: 'Anne raftaki sarı ayıcığı işaret eder, çocuk blokla oynar.',
      voiceoverInstructions: 'Sessizlik.',
    ),
  ],
);

void main() {
  group('45 sn HappyWan klip profili sözleşmesi', () {
    test('ScenarioProductionSettings segment_45s 45 sn kabul eder, varsayılan 8 sn sınırını korur', () {
      final prod45 = ScenarioProductionSettings(
        structure: 'branched',
        targetDurationS: 135,
        maxClipDurationS: 45,
        clipProfile: ScenarioProductionSettings.segment45sClipProfile,
        acceptedDurationMinS: 120,
        acceptedDurationMaxS: 180,
      );
      expect(prod45.isSegment45s, isTrue);
      expect(prod45.profileMaxClipDurationS, 45);
      final roundTrip = ScenarioProductionSettings.fromJson(prod45.toJson());
      expect(roundTrip.clipProfile, ScenarioProductionSettings.segment45sClipProfile);
      expect(roundTrip.maxClipDurationS, 45);

      // 45 sn profilinde 46 sn reddedilir.
      expect(
        () => ScenarioProductionSettings(
          structure: 'branched',
          targetDurationS: 135,
          maxClipDurationS: 46,
          clipProfile: ScenarioProductionSettings.segment45sClipProfile,
        ),
        throwsFormatException,
      );

      // Bilinmeyen profil reddedilir.
      expect(
        () => ScenarioProductionSettings(
          structure: 'branched',
          targetDurationS: 135,
          maxClipDurationS: 30,
          clipProfile: 'unknown_profile',
        ),
        throwsFormatException,
      );

      // Varsayılan 8 sn profili toJson() içinde clipProfile eklemez ve 9 sn'yi reddeder.
      final prod8 = ScenarioProductionSettings(
        structure: 'branched',
        targetDurationS: 120,
        maxClipDurationS: 8,
      );
      expect(prod8.toJson().containsKey('clipProfile'), isFalse);
      expect(
        () => ScenarioProductionSettings(
          structure: 'branched',
          targetDurationS: 120,
          maxClipDurationS: 9,
        ),
        throwsFormatException,
      );
    });

    test('ScenarioClipPlan segment_45s 3x45=135 sn dallı planı doğrular ve JSON gidiş-dönüşünü korur', () {
      final graph = _branched45sGraph();
      final plan = _branched45sPlan();
      final production = ScenarioProductionSettings(
        structure: 'branched',
        targetDurationS: 135,
        maxClipDurationS: 45,
        clipProfile: ScenarioProductionSettings.segment45sClipProfile,
        acceptedDurationMinS: 120,
        acceptedDurationMaxS: 180,
      );

      final parsed = ScenarioClipPlan.fromJsonString(plan.toJsonString());
      expect(parsed.isSegment45s, isTrue);
      expect(parsed.profileMaxClipDurationS, 45);
      expect(parsed.clips.first.targetDurationS, 45);

      parsed.validateAgainst(graph);
      final pathTotals = parsed.validateProduction(graph, production);
      expect(pathTotals.values, everyElement(135.0));
      final obs = parsed.d01ObservationDurations(graph, requireTiming: true);
      expect(obs.values, everyElement(45.0));
      parsed.validateResponseTiming(graph);

      // 8 sn üretim ayarı 45 sn planı reddeder.
      final production8s = ScenarioProductionSettings(
        structure: 'branched',
        targetDurationS: 135,
        maxClipDurationS: 8,
      );
      expect(() => parsed.validateProduction(graph, production8s), throwsFormatException);

      // clipProfile olmayan JSON 9 sn klibi hâlâ reddeder.
      final json8s = parsed.toJson()..remove('clipProfile');
      expect(() => ScenarioClipPlan.fromJson(json8s), throwsFormatException);
      expect(
        () => PlannedClip(
          id: 'bad',
          sceneId: 'common',
          orderInScene: 1,
          targetDurationS: 9,
          plannedAction: 'a',
          initialState: 'b',
          finalState: 'c',
          productionPrompt: 'd',
        ),
        throwsFormatException,
      );
    });

    test('GraphPlaybackController 45 sn segment planlı dallı grafı sorunsuz oynatır', () async {
      final graph = _branched45sGraph();
      final plan = _branched45sPlan();
      final harness = GraphPlaybackHarness(graph, plan);
      final controller = harness.controller(prepareNextClip: false);
      addTearDown(controller.dispose);

      await controller.start();
      expect(controller.phase, GraphPlaybackPhase.playing);
      expect(controller.clip.id, 'clip_common');
      expect(controller.clip.targetDurationS, 45);

      harness.latestPlayerForClip('clip_common').finish();
      await Future<void>.delayed(Duration.zero);
      expect(controller.phase, GraphPlaybackPhase.choosing);
      expect(controller.choices, hasLength(2));

      await controller.choose(0);
      expect(controller.phase, GraphPlaybackPhase.playing);
      expect(controller.clip.id, 'clip_a');

      harness.latestPlayerForClip('clip_a').finish();
      await Future<void>.delayed(Duration.zero);
      expect(controller.phase, GraphPlaybackPhase.playing);
      expect(controller.clip.id, 'clip_end_a');

      harness.latestPlayerForClip('clip_end_a').finish();
      await Future<void>.delayed(Duration.zero);
      expect(controller.phase, GraphPlaybackPhase.completed);
    });
  });

  group('45 sn segment arayüz akışları', () {
    testWidgets('ClipProductionPlanScreen 45 sn plan için üst sınırı 45 sn gösterir', (tester) async {
      final graph = _branched45sGraph();
      final plan = _branched45sPlan();
      await tester.pumpWidget(MaterialApp(
        home: ClipProductionPlanScreen(
          providedPlan: (graph: graph, plan: plan),
          videoStore: EmptyClipVideoStore(),
        ),
      ));
      await tester.pumpAndSettle();

      expect(find.textContaining('zorunlu klip üst sınırı 45 sn'), findsOneWidget);
      expect(find.textContaining('135 sn'), findsWidgets);
    });

    testWidgets('Stüdyo ekranında 45 sn HappyWan segment seçimi dallı aşamalı ve doğrusal akışlara yansır, 8 sn moduna geri dönülebilir', (tester) async {
      SharedPreferences.setMockInitialValues({});
      await tester.binding.setSurfaceSize(const Size(1100, 1200));
      addTearDown(() => tester.binding.setSurfaceSize(null));

      final httpService = HttpScenarioGenerationService(
        resolveServerUrl: () async => 'http://localhost:8000',
        clientFactory: () => MockClient((_) async => http.Response('{}', 200)),
      );
      await tester.pumpWidget(MaterialApp(
        home: SyntheticVideoStudioScreen(
          initialOntologyCode: 'D02',
          generationService: httpService,
          clipPlanService: _UnusedClipPlanService(),
          scenarioDraftStore: _MemoryDraftStore(),
          playbackVideoStore: EmptyClipVideoStore(),
        ),
      ));
      await tester.pumpAndSettle();

      // Yaş grubu ve sahne bağlamını doldur.
      final ageChip = find.byKey(const ValueKey('scenario-age-group-24_36'));
      await tester.ensureVisible(ageChip);
      await tester.tap(ageChip);
      await tester.pumpAndSettle();

      await tester.enterText(
        find.byKey(const ValueKey('scenario-request-context')),
        'Anne ve çocuk halıda bloklarla oynuyor.',
      );
      await tester.pumpAndSettle();

      // Süre ve klip hedeflerini aç, süre hedefini etkinleştir ve 45 sn profilini seç.
      final goalsTile = find.text('Süre ve klip hedefleri');
      await tester.ensureVisible(goalsTile);
      await tester.tap(goalsTile);
      await tester.pumpAndSettle();

      final goalsSwitch = find.byKey(const ValueKey('scenario-production-goals'));
      await tester.ensureVisible(goalsSwitch);
      await tester.tap(goalsSwitch);
      await tester.pumpAndSettle();

      final chip45 = find.byKey(const ValueKey('studio-clip-profile-45s'));
      await tester.ensureVisible(chip45);
      await tester.tap(chip45);
      await tester.pumpAndSettle();

      expect(find.text('45 saniye'), findsOneWidget);
      expect(find.text('135 saniye'), findsOneWidget);

      // Dallı + süre hedefli akışta StagedScenarioScreen 45 sn klip profiliyle açılır.
      final generateBtn = find.byKey(const ValueKey('studio-generate-scenario'));
      await tester.ensureVisible(generateBtn);
      await tester.tap(generateBtn);
      await tester.pumpAndSettle();

      final staged = tester.widget<StagedScenarioScreen>(find.byType(StagedScenarioScreen));
      expect(staged.request.production?.clipProfile, ScenarioProductionSettings.segment45sClipProfile);
      expect(staged.request.production?.maxClipDurationS, 45);
      expect(staged.request.production?.targetDurationS, 135);
      expect((staged.request.toJson()['production'] as Map)['clipProfile'], 'segment_45s');
      expect(find.textContaining('135 sn hedef · 45 sn klip sınırı'), findsOneWidget);

      await tester.pageBack();
      await tester.pumpAndSettle();
    });

    testWidgets('Doğrusal (Tek Yol) akışta 45 sn profili seçilir, grafa taşınır ve 8 sn moduna geri dönülebilir', (tester) async {
      SharedPreferences.setMockInitialValues({});
      await tester.binding.setSurfaceSize(const Size(1100, 1200));
      addTearDown(() => tester.binding.setSurfaceSize(null));

      final generation = _RecordingGenerationService();
      await tester.pumpWidget(MaterialApp(
        home: SyntheticVideoStudioScreen(
          initialOntologyCode: 'D02',
          generationService: generation,
          clipPlanService: _UnusedClipPlanService(),
          scenarioDraftStore: _MemoryDraftStore(),
          playbackVideoStore: EmptyClipVideoStore(),
        ),
      ));
      await tester.pumpAndSettle();

      await tester.ensureVisible(find.byKey(const ValueKey('scenario-age-group-24_36')));
      await tester.tap(find.byKey(const ValueKey('scenario-age-group-24_36')));
      await tester.pumpAndSettle();
      await tester.enterText(
        find.byKey(const ValueKey('scenario-request-context')),
        'Anne ve çocuk halıda bloklarla oynuyor.',
      );
      await tester.pumpAndSettle();

      await tester.ensureVisible(find.byKey(const ValueKey('scenario-structure-linear')));
      await tester.tap(find.byKey(const ValueKey('scenario-structure-linear')));
      await tester.pumpAndSettle();

      await tester.ensureVisible(find.text('Süre ve klip hedefleri'));
      await tester.tap(find.text('Süre ve klip hedefleri'));
      await tester.pumpAndSettle();

      await tester.ensureVisible(find.byKey(const ValueKey('studio-clip-profile-45s')));
      await tester.tap(find.byKey(const ValueKey('studio-clip-profile-45s')));
      await tester.pumpAndSettle();

      await tester.ensureVisible(find.byKey(const ValueKey('studio-generate-scenario')));
      await tester.tap(find.byKey(const ValueKey('studio-generate-scenario')));
      await tester.pumpAndSettle(const Duration(milliseconds: 400));

      expect(generation.requests, hasLength(1));
      final sentLinear45 = generation.requests.single;
      expect(sentLinear45.linear, isTrue);
      expect(sentLinear45.production?.clipProfile, ScenarioProductionSettings.segment45sClipProfile);
      expect(sentLinear45.production?.maxClipDurationS, 45);
      expect(sentLinear45.production?.targetDurationS, 135);

      final prepared = sentLinear45.prepareInput(
        await generation.start(sentLinear45).response,
        scenarioId: 'generated-linear-45s',
        edited: false,
      );
      final converted = const ScenarioGraphConverter().convert(
        ScenarioInput.fromJsonString(prepared.json),
      );
      expect(converted.isSegment45s, isTrue);
      expect(converted.profileMaxClipDurationS, 45);

      // 8 sn kısa klip moduna geri dönünce klip üst sınırı tekrar 8 sn'ye düşer.
      await tester.ensureVisible(find.byKey(const ValueKey('studio-clip-profile-8s')));
      await tester.tap(find.byKey(const ValueKey('studio-clip-profile-8s')));
      await tester.pumpAndSettle();
      expect(find.text('8 saniye'), findsOneWidget);
    });
  });
}
