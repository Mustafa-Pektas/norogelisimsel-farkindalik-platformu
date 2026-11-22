import 'dart:io';
import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:neuro_awareness_app/models/scenario_clip_plan.dart';
import 'package:neuro_awareness_app/models/scenario_graph.dart';
import 'package:neuro_awareness_app/models/scenario_generation_request.dart';
import 'package:neuro_awareness_app/models/scenario_input.dart';
import 'package:neuro_awareness_app/models/scenario_workspace_draft.dart';
import 'package:neuro_awareness_app/screens/clip_production_plan_screen.dart';
import 'package:neuro_awareness_app/screens/scenario_graph_import_screen.dart';
import 'package:neuro_awareness_app/services/clip_plan_generation_service.dart';
import 'package:neuro_awareness_app/services/clip_video_store.dart';
import 'package:neuro_awareness_app/services/http_scenario_generation_service.dart';
import 'package:neuro_awareness_app/services/scenario_draft_store.dart';
import 'package:neuro_awareness_app/services/scenario_generation_service.dart';
import 'package:neuro_awareness_app/services/scenario_graph_converter.dart';
import 'support/fake_graph_playback.dart';

final request = ScenarioGenerationRequest(behaviorId: 'D01', cardVersion: '0.2',
  ageMonths: 31, sceneContext: 'Deniz evde küplerle oynuyor.', additionalInstructions: 'Sabit kamera.');
final content = jsonEncode({
  'commonStart': '  Deniz oynar.  ',
  'alternatives': [
    {'title': 'Yönelme', 'continuation': 'Annesine döner.', 'ending': 'İlk bitiş.'},
    {'title': 'Oyun', 'continuation': 'Oynar.', 'ending': 'İkinci bitiş.'},
  ],
});
final editor = request.prepareInput(content, scenarioId: 'new-story', edited: false).json;
final graph = const ScenarioGraphConverter().convert(ScenarioInput.fromJsonString(editor));

Map<String, dynamic> planJson(ClipPlanGenerationRequest input) => {
  'schemaVersion': '1.0', 'planId': input.planId, 'scenarioId': input.graph.scenarioId,
  'authoringNote': 'İncelenmemiş üretim taslağı.', 'continuityNotes': ' Aynı çocuk ve ortam. ',
  'visualSuggestions': 'Üretilmiş görsel öneri: krem kıyafet.',
  'd01CallTiming': [<String, dynamic>{'clipId': '${input.graph.startSceneId}-2', 'callEndS': 6}],
  'clips': [for (final scene in input.graph.scenes) for (var order = 1; order <= 2; order++) {
    'id': '${scene.id}-$order', 'sceneId': scene.id, 'orderInScene': order, 'targetDurationS': 6,
    'plannedAction': scene.description, 'initialState': ' Önce ', 'finalState': ' Sonra ',
    'productionPrompt': '  Tam görsel prompt ${scene.id}-$order  ',
    'voiceoverInstructions': '  Ayrı ses ${scene.id}-$order  ',
  }],
};
Map<String, dynamic> shortPlan(ClipPlanGenerationRequest input, double endingDuration) {
  final value = planJson(input);
  value['d01CallTiming'] = [<String,dynamic>{'clipId':'${input.graph.startSceneId}-1','callEndS':3}];
  value['authoringNote'] = 'Gözlem penceresi tamamlandı.'; // İddia, süre kontrolü değildir.
  value['clips'] = [for (final raw in value['clips'] as List)
    if (raw['orderInScene'] == 1) {...(raw as Map<String, dynamic>),
      'targetDurationS': raw['sceneId'] == input.graph.startSceneId ? 4 :
        input.graph.endSceneIds.contains(raw['sceneId']) ? endingDuration : 5,
    }];
  return value;
}
ClipPlanGenerationRequest inputFor(String planId) => ClipPlanGenerationRequest(request: request, graph: graph, planId: planId);

class _DraftStore extends ScenarioDraftStore {
  @override
  Future<void> save(ScenarioWorkspaceDraft draft) async {
    // Plan üretimi artık çalışma alanını da kaydeder; platform sınırı bellek içindedir.
    ScenarioWorkspaceDraft.fromJsonString(draft.toJsonString());
  }
  @override
  Future<ScenarioWorkspaceDraft?> load() async => ScenarioWorkspaceDraft(
    inputType: 'scenario', scenarioJson: editor, graphJson: '', ageText: '31',
    contextText: request.sceneContext, instructionsText: request.additionalInstructions!,
    behaviorId: request.behaviorId, cardVersion: request.cardVersion,
    generationRaw: content, responseRequest: request, responseScenarioId: graph.scenarioId,
    editorRequest: request, editorScenarioId: graph.scenarioId,
  );
}
class _Job implements ScenarioGenerationJob {
  final answer = Completer<String>();
  final cancelGate = Completer<void>();
  int disposals = 0, cancellations = 0;
  @override
  Future<String> get response => answer.future;
  @override
  Future<void> cancel() async { ++cancellations; await cancelGate.future; }
  @override
  Future<void> dispose() async { ++disposals; } // Bekleyen iptalden bağımsız.
}
class _Plans implements ClipPlanGenerationService {
  final requests = <ClipPlanGenerationRequest>[];
  final jobs = <_Job>[];
  @override
  ScenarioGenerationJob startPlan(ClipPlanGenerationRequest request) {
    requests.add(request); final job = _Job(); jobs.add(job); return job;
  }
}
class _NoAssets extends CachingAssetBundle {
  @override
  Future<ByteData> load(String key) => throw StateError('Yeni plan sabit D01 asseti okumamalı: $key');
}

Future<void> tap(WidgetTester tester, String key) async {
  final target = find.byKey(ValueKey(key));
  await tester.ensureVisible(target);
  await tester.pumpAndSettle();
  expect(target.hitTestable(), findsOneWidget);
  await tester.tap(target);
  await tester.pumpAndSettle();
}
Future<void> mount(WidgetTester tester, ClipPlanGenerationService service,
    {Size size = const Size(1100, 1000), double scale = 1, ClipVideoStore? videoStore, ScenarioDraftStore? draftStore}) async {
  // No native directories or asynchronous disk IO inside the widget FakeAsync.
  final store = videoStore ?? (FakeGraphStore(ScenarioClipPlan.fromJson(planJson(inputFor('generated-test-empty-store'))))..bindings.clear());
  await tester.binding.setSurfaceSize(size);
  addTearDown(() => tester.binding.setSurfaceSize(null));
  await tester.pumpWidget(DefaultAssetBundle(bundle: _NoAssets(), child: MaterialApp(
    builder: (context, child) => MediaQuery(data: MediaQuery.of(context).copyWith(textScaler: TextScaler.linear(scale)), child: child!),
    home: Builder(builder: (context) => Scaffold(body: TextButton(
      key: const ValueKey('open'), child: const Text('Aç'), onPressed: () => Navigator.of(context).push(
        MaterialPageRoute<void>(builder: (_) => ScenarioGraphImportScreen(
          draftStore: draftStore ?? _DraftStore(), clipPlanService: service, clipVideoStore: store))),
    ))),
  )));
  await tap(tester, 'open');
  await tap(tester, 'scenario-import-validate');
}

class _RangeDraftStore extends ScenarioDraftStore {
  ScenarioWorkspaceDraft? value;
  @override
  Future<ScenarioWorkspaceDraft?> load() async => value;
  @override
  Future<void> save(ScenarioWorkspaceDraft draft) async { value = ScenarioWorkspaceDraft.fromJsonString(draft.toJsonString()); }
}

void main() {
  test('durationBudget is compatible with existing mobile parser and HTTP transport', () async {
    final input = inputFor('generated-duration-budget-compat');
    final json = planJson(input);
    json['durationBudget'] = {'scenes':[for(final scene in graph.scenes)
      {'sceneId':scene.id,'targetDurationS':12,'clipCount':2}],
      'paths':[for(final n in [1,2]) {'sceneIds':['start','alternative_$n','ending_$n'],'targetDurationS':36,'clipCount':6}]};
    final raw=jsonEncode(json);
    final parsed=ScenarioClipPlan.fromJsonString(raw);
    parsed.validateAgainst(graph); parsed.validateResponseTiming(graph);
    expect(parsed.clips.length, (json['clips'] as List).length);
    // Additional server-validated metadata is ignored by the domain model; raw HTTP reply is preserved.
    expect(parsed.toJson().containsKey('durationBudget'), isFalse);
    final client=MockClient((sent) async => http.Response.bytes(utf8.encode(jsonEncode({'success':true,'rawResponse':raw,'input':input.toJson()})),200));
    final job=HttpScenarioGenerationService(clientFactory:()=>client,resolveServerUrl:()async=>'http://controlled.invalid').startPlan(input);
    expect(await job.response,raw); await job.dispose();
  });

  test('Synthetic recorded-failure regression: age mismatch and delayed fork are independent failures', () {
    final report = jsonDecode(File('../backend/test/fixtures/d01_timeline_regression.json').readAsStringSync()) as Map<String,dynamic>;
    final g = graph.toJson();g['schemaVersion']='1.2';g.remove('ageMonths');g['ageGroup']=report['ageGroup'];
    g['behaviors']=[{'behaviorId':'D01','cardVersion':'0.2'}];
    for (final scene in g['scenes'] as List) {scene['behaviorIds']=['D01'];}
    final grouped = ScenarioGraph.fromJsonString(jsonEncode(g));
    // Only structural scaffolding for missing fields; never saved as a repaired user plan.
    final json = <String,dynamic>{'schemaVersion':'1.1','planId':'generated-synthetic-regression','scenarioId':graph.scenarioId,
      'ageGroup':report['ageGroup'],'authoringNote':'Regression scaffold', 'continuityNotes':report['continuityNotes'],
      'd01CallTiming':report['d01CallTiming'], 'clips':[for (final c in report['clips']) {...c,
        'plannedAction':'Regression scaffold','initialState':'Regression scaffold','finalState':'Regression scaffold',
        'productionPrompt':c['id']=='synthetic-1'?report['productionPrompt']:'Regression scaffold',
        'voiceoverInstructions':'Regression scaffold'}]};
    final p=ScenarioClipPlan.fromJsonString(jsonEncode(json));
    expect(() => p.validateAgainst(grouped), throwsA(isA<FormatException>().having((e) => e.message, 'age mismatch', contains('ageGroup=18_24'))));
    expect(p.d01ObservationDurations(grouped).values.toSet(), {138.0});
    expect(() => p.validateResponseTiming(grouped), throwsA(isA<FormatException>().having((e) => e.message, 'timeline mismatch', contains('fork at 128.0 s'))));
    expect(report['d01CallTiming'][0]['callEndS'],5);
    expect(report['clips'].length,24);
  });

  testWidgets('Saved age and explicit duration choices survive plan save and reopening', (tester) async {
    final original = ScenarioGenerationRequest(behaviorId: 'D01', cardVersion: '0.2', ageMonths: 31,
      sceneContext: 'Ev', production: ScenarioProductionSettings(structure: 'branched', targetDurationS: 36,
        maxClipDurationS: 8, acceptedDurationMinS: 30, acceptedDurationMaxS: 40));
    final store = _RangeDraftStore()..value = ScenarioWorkspaceDraft(inputType: 'scenario',
      scenarioJson: original.prepareInput(jsonEncode({...jsonDecode(content), 'structure':'branched', 'commonBehaviorIds':['D01'], 'alternatives':[for (final a in jsonDecode(content)['alternatives']) {...a, 'behaviorIds':['D01']}]}), scenarioId: 'new-story', edited: false).json,
      graphJson: '', ageText: '31', contextText: 'Ev', instructionsText: '',
      editorRequest: original, editorScenarioId: 'new-story');
    final service = _Plans(); await mount(tester, service, draftStore: store);
    expect(tester.widget<Text>(find.byKey(const ValueKey('scenario-plan-request-settings'))).data, contains('30-40'));
    await tap(tester, 'scenario-request-clip-plan');
    expect(service.requests.single.request.toJson(), original.toJson());
    service.jobs.single.answer.complete(jsonEncode(planJson(service.requests.single)));
    await tester.pumpAndSettle();
    expect(store.value!.savedPlan, isNotNull);
    await tester.pumpWidget(const SizedBox.shrink()); await tester.pumpAndSettle();
    await mount(tester, service, draftStore: store);
    expect(find.byKey(const ValueKey('scenario-view-clip-plan')), findsOneWidget);
    expect(store.value!.savedPlan!.request.toJson(), original.toJson());
  });

  test('Next task cannot fill D01 window', () {
    final g = graph.toJson(); g['schemaVersion'] = '1.1';
    g['behaviors'] = [{'behaviorId':'D01','cardVersion':'0.2'}, {'behaviorId':'D02','cardVersion':'0.2'}];
    for (final scene in g['scenes'] as List) { scene['behaviorIds'] = scene['id'] == 'start' ? ['D01'] : ['D02']; }
    final multi = ScenarioGraph.fromJsonString(jsonEncode(g));
    final plan = ScenarioClipPlan.fromJson(planJson(inputFor('generated-task-boundary')));
    expect(() => plan.d01ObservationDurations(multi), throwsFormatException);
  });

  test('Path duration has optional explicit bounds; visual prompt carries state but no audio', () {
    final plan = ScenarioClipPlan.fromJson(planJson(inputFor('generated-path-check')));
    expect(plan.validateProduction(graph, null).values.toSet(), {36.0});
    expect(() => plan.validateProduction(graph, ScenarioProductionSettings(structure: 'branched',
      targetDurationS: 150, maxClipDurationS: 8, acceptedDurationMinS: 120, acceptedDurationMaxS: 180)), throwsFormatException);
    final longJson = planJson(inputFor('generated-135'));
    longJson['clips'] = [for (final scene in graph.scenes) for (var n=1;n<=6;n++)
      {'id':'${scene.id}-$n', 'sceneId':scene.id, 'orderInScene':n, 'targetDurationS':7.5,
        'plannedAction':'Event $n', 'initialState':'Before', 'finalState':'After',
        'productionPrompt':'Visual', 'voiceoverInstructions':'Audio'}];
    final longPlan = ScenarioClipPlan.fromJson(longJson);
    expect(longPlan.validateProduction(graph, ScenarioProductionSettings(structure:'branched',
      targetDurationS:150, maxClipDurationS:8, acceptedDurationMinS:120, acceptedDurationMaxS:180)).values.toSet(), {135.0});
    expect(() => longPlan.validateProduction(graph, ScenarioProductionSettings(structure:'branched',
      targetDurationS:150, maxClipDurationS:8)), throwsFormatException);
    final c = plan.clips.first, prompt = plan.visualPromptFor(plan.clips.first);
    for (final text in [plan.continuityNotes, c.plannedAction, c.initialState, c.finalState, c.productionPrompt, '6.0']) {
      expect(prompt, contains(text));
    }
    expect(prompt, isNot(contains(c.voiceoverInstructions!)));
  });
  test('D01 extra stimulus stops observation and survives serialization', () {
    final value = planJson(inputFor('generated-stimulus'));
    (value['clips'] as List)[1]['extraStimulusStartS'] = 0;
    final plan = ScenarioClipPlan.fromJson(value);
    expect(plan.toJson()['clips'][1]['extraStimulusStartS'], 0);
    expect(() => plan.validateAgainst(graph), throwsFormatException);
  });
  test('Separate extra stimulus omits absence and rejects zero/before/equal call end explicitly', () {
    final value = planJson(inputFor('generated-stimulus-contract'));
    final clips = value['clips'] as List;
    final callId = '${graph.startSceneId}-2';
    final call = clips.firstWhere((c) => c['id'] == callId) as Map<String, dynamic>;
    ScenarioClipPlan.fromJson(value).validateAgainst(graph);
    expect(ScenarioClipPlan.fromJson(value).toJson()['clips'][1].containsKey('extraStimulusStartS'), false);
    for (final time in [0, 3, 6]) {
      call['extraStimulusStartS'] = time;
      final plan = ScenarioClipPlan.fromJson(value);
      expect(plan.toJson()['clips'][1]['extraStimulusStartS'], time);
      expect(() => plan.validateAgainst(graph), throwsA(isA<FormatException>().having(
        (e) => e.message, 'chronology', allOf(contains(callId), contains('callEndS=6'), contains('0 yok anlamına gelmez')))));
    }
    call.remove('extraStimulusStartS');
    final next = clips.firstWhere((c) => c['sceneId'] != graph.startSceneId) as Map<String,dynamic>;
    next['extraStimulusStartS'] = 0;
    expect(() => ScenarioClipPlan.fromJson(value).validateAgainst(graph), throwsFormatException);
    next.remove('extraStimulusStartS');
    ScenarioClipPlan.fromJson(value).validateAgainst(graph);
  });
  test('Character age prose cannot contradict age group metadata', () {
    final g = graph.toJson(); g['schemaVersion'] = '1.2'; g.remove('ageMonths');
    g['ageGroup'] = {'contractVersion': '1.0', 'id': '12_18'};
    g['behaviors'] = [{'behaviorId': 'D01', 'cardVersion': '0.2'}];
    for (final scene in g['scenes'] as List) { scene['behaviorIds'] = ['D01']; }
    final grouped = ScenarioGraph.fromJsonString(jsonEncode(g));
    final value = planJson(inputFor('generated-age-check')); value['schemaVersion'] = '1.1';
    value['ageGroup'] = g['ageGroup'];
    (value['clips'] as List)[0]['productionPrompt'] = '30-36 ayl\u0131k Deniz';
    expect(() => ScenarioClipPlan.fromJson(value).validateAgainst(grouped), throwsFormatException);
    (value['clips'] as List)[0]['productionPrompt'] = '12-18 ayl\u0131k Deniz';
    ScenarioClipPlan.fromJson(value).validateAgainst(grouped);
  });

  testWidgets('Legacy plan request remains unchanged without range control', (tester) async {
    final service = _Plans(); await mount(tester, service);
    expect(find.byKey(const ValueKey('scenario-plan-weekly-range')), findsNothing);
    await tap(tester, 'scenario-request-clip-plan');
    expect(service.requests.single.request.toJson(), request.toJson());
    service.jobs.single.answer.completeError(ScenarioGenerationFailure('controlled stop'));
    await tester.pumpAndSettle();
  });
  test('Explicit duration range survives request persistence; legacy remains absent', () {
    final legacy = ScenarioProductionSettings(structure: 'branched', targetDurationS: 150, maxClipDurationS: 8);
    expect(legacy.toJson().containsKey('acceptedDurationRangeS'), isFalse);
    final ranged = ScenarioProductionSettings(structure: 'branched', targetDurationS: 150,
      maxClipDurationS: 8, acceptedDurationMinS: 120, acceptedDurationMaxS: 180);
    expect(ScenarioProductionSettings.fromJson(ranged.toJson()).toJson(), ranged.toJson());
    expect(() => ScenarioProductionSettings(structure: 'branched', targetDurationS: 150,
      maxClipDurationS: 8, acceptedDurationMinS: 151, acceptedDurationMaxS: 180), throwsFormatException);
  });

  TestWidgetsFlutterBinding.ensureInitialized();
  test('Plan istek/graf metadata eşleşmesi ve ayrı ses/görsel alanları kayıpsızdır', () {
    final input = inputFor('generated-test-1');
    final plan = ScenarioClipPlan.fromJson(planJson(input));
    plan.validateAgainst(graph);
    expect(ScenarioClipPlan.fromJsonString(plan.toJsonString()).toJson(), planJson(input));
    final text = planPromptText(graph, plan);
    for (final c in plan.clips) {
      expect(text, contains(c.productionPrompt)); expect(text, contains(c.voiceoverInstructions!));
    }
    expect(() => ClipPlanGenerationRequest(request: ScenarioGenerationRequest(
      behaviorId: 'D01', cardVersion: '0.2', ageMonths: 30, sceneContext: 'Ev'),
      graph: graph, planId: 'generated-test-2'), throwsFormatException);
  });

  for (final mode in ['success', 'metadata', 'missing-scene', 'duration', 'http', 'broken', 'short-window', 'missing-timing', 'call-time']) {
    test('HTTP plan $mode: doğru endpoint; hata örnek başarıya dönmez', () async {
      final input = inputFor('generated-http');
      var calls = 0;
      String? raw;
      final client = MockClient((sent) async {
        ++calls;
        expect(sent.url.path, '/api/generate-clip-plan');
        expect(jsonDecode(sent.body), input.toJson());
        final plan = mode == 'short-window' ? shortPlan(input, 3) : planJson(input);
        if (mode == 'missing-timing') plan.remove('d01CallTiming');
        if (mode == 'call-time') (plan['d01CallTiming'] as List).first['callEndS'] = 7;
        if (mode == 'missing-scene') (plan['clips'] as List).removeWhere((c) => c['sceneId'] == graph.startSceneId);
        if (mode == 'duration') (plan['clips'] as List).first['targetDurationS'] = 9;
        raw = mode == 'broken' ? '{bozuk' : ' \n${jsonEncode(plan)}\n ';
        return http.Response.bytes(utf8.encode(jsonEncode({
          'success': mode != 'http', 'rawResponse': raw, 'error': 'Kontrollü hata',
          'input': mode == 'metadata' ? {...input.toJson(), 'planId': 'other'} : input.toJson(),
        })), mode == 'http' ? 502 : 200, headers: {'content-type': 'application/json; charset=utf-8'});
      });
      final service = HttpScenarioGenerationService(clientFactory: () => client, resolveServerUrl: () async => 'http://controlled:8000');
      final job = service.startPlan(input);
      if (mode == 'success') { expect(await job.response, raw); }
      else { await expectLater(job.response, throwsA(isA<ScenarioGenerationFailure>())); }
      await job.dispose(); expect(calls, 1);
    });
  }
  test('D01 çağrı-sonrası süre: 9 reddedilir, her dalda tam 10 kabul edilir', () {
    final input = inputFor('generated-timing');
    final short = ScenarioClipPlan.fromJson(shortPlan(input, 3));
    expect(() => short.validateAgainst(graph), throwsA(isA<FormatException>().having(
      (e) => e.message, 'açıklama', contains('9.0 sn, gerekli 10.0 sn'))));
    final enough = ScenarioClipPlan.fromJson(shortPlan(input, 4));
    enough.validateAgainst(graph);
    expect(enough.d01ObservationDurations(graph).values, everyElement(10));
    expect(enough.d01ObservationDurations(graph), hasLength(2));
    expect(ScenarioClipPlan.fromJsonString(enough.toJsonString()).toJson(), enough.toJson());
    final oneShort = shortPlan(input, 4);
    ((oneShort['clips'] as List).last as Map<String, dynamic>)['targetDurationS'] = 3;
    expect(() => ScenarioClipPlan.fromJson(oneShort).validateAgainst(graph), throwsFormatException);
  });
  test('D01 zamanları sayısal ve klip içinde olmalı; eski plansız-zamanlama yolu korunur', () {
    final input = inputFor('generated-times');
    for (final end in [0, -1, 4.01, '3', null]) {
      final value = shortPlan(input, 4);
      (value['d01CallTiming'] as List).first['callEndS'] = end;
      expect(() => ScenarioClipPlan.fromJson(value).validateAgainst(graph), throwsFormatException);
    }
    for (final calls in [[], [{'clipId': 'missing', 'callEndS': 3}],
      [{'clipId': '${graph.startSceneId}-1', 'callEndS': 3}, {'clipId': '${graph.startSceneId}-1', 'callEndS': 3}]]) {
      final value = shortPlan(input, 4); value['d01CallTiming'] = calls;
      expect(() => ScenarioClipPlan.fromJson(value).validateAgainst(graph), throwsFormatException);
    }
    final legacyJson = shortPlan(input, 3)..remove('d01CallTiming');
    final legacy = ScenarioClipPlan.fromJson(legacyJson);
    legacy.validateAgainst(graph); // Eski JSON'u yeni zamanlamayla yeniden etiketlemez.
    expect(() => legacy.d01ObservationDurations(graph, requireTiming: true), throwsFormatException);
  });
  testWidgets('9 saniyelik plan hazır gösterilmez; tam ham cevap inceleme için kalır', (tester) async {
    final service = _Plans(); await mount(tester, service);
    await tap(tester, 'scenario-request-clip-plan');
    final raw = ' \n${jsonEncode(shortPlan(service.requests.single, 3))}\n ';
    service.jobs.single.answer.complete(raw);
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('scenario-view-clip-plan')), findsNothing);
    expect(tester.widget<Text>(find.byKey(const ValueKey('clip-plan-error'))).data, contains('9.0 sn'));
    final header = find.text('Klip planının özgün sağlayıcı yanıtı');
    await tester.ensureVisible(header); await tester.tap(header); await tester.pumpAndSettle();
    expect(tester.widgetList<SelectableText>(find.byType(SelectableText)).map((widget) => widget.data), contains(raw));
    expect(service.jobs.single.disposals, 1);
  });
  testWidgets('Yeni plan isteği başlarken önceki ham plan cevabı temizlenir', (tester) async {
    final service = _Plans(); await mount(tester, service);
    await tap(tester, 'scenario-request-clip-plan');
    final oldRaw = jsonEncode(planJson(service.requests.single));
    service.jobs.single.answer.complete(oldRaw);
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('scenario-view-clip-plan')), findsOneWidget);

    await tap(tester, 'scenario-request-clip-plan');
    service.jobs.last.answer.completeError(ScenarioGenerationFailure('Gemini HTTP 503'));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('clip-plan-error')), findsOneWidget);
    expect(find.text('Klip planının özgün sağlayıcı yanıtı'), findsNothing);
    expect(find.textContaining(oldRaw), findsNothing);
  });

  test('HTTP iptal ve timeout: geç cevap reddedilir, sunucu iptali iddia edilmez', () async {
    for (final cancel in [false, true]) {
      final gate = Completer<http.Response>(), started = Completer<void>();
      final input = inputFor('generated-late');
      final client = MockClient((_) { started.complete(); return gate.future; });
      final service = HttpScenarioGenerationService(clientFactory: () => client,
        resolveServerUrl: () async => 'http://controlled:8000',
        timeout: cancel ? const Duration(seconds: 100) : Duration.zero);
      final job = service.startPlan(input);
      final response = expectLater(job.response, throwsA(isA<ScenarioGenerationFailure>()));
      await started.future;
      if (cancel) await expectLater(job.cancel(), throwsA(isA<ScenarioGenerationCancellationUnconfirmed>()));
      await response;
      gate.complete(http.Response.bytes(utf8.encode(jsonEncode({'success': true, 'rawResponse': jsonEncode(planJson(input)), 'input': input.toJson()})), 200,
        headers: {'content-type': 'application/json; charset=utf-8'}));
      await job.dispose();
    }
  });

  testWidgets('Gerçek düğme → HTTP → aynı plan ekranı; JSON/promptlar tam kopyalanır, plan video kontrollerine erişilir', (tester) async {
    final pending = Completer<http.Response>();
    Map<String, dynamic>? sentBody;
    String? raw;
    final client = MockClient((sent) { sentBody = jsonDecode(sent.body) as Map<String, dynamic>; return pending.future; });
    final store = FakeGraphStore(ScenarioClipPlan.fromJson(planJson(inputFor('generated-test-empty-store'))))..bindings.clear();
    await mount(tester, HttpScenarioGenerationService(clientFactory: () => client, resolveServerUrl: () async => 'http://controlled:8000'), videoStore: store);
    await tap(tester, 'scenario-request-clip-plan');
    expect(sentBody!['graph'], graph.toJson()); expect(sentBody!['request'], request.toJson());
    final input = inputFor(sentBody!['planId'] as String);
    raw = ' \n${jsonEncode(planJson(input))}\n ';
    pending.complete(http.Response.bytes(utf8.encode(jsonEncode({'success': true, 'rawResponse': raw, 'input': sentBody})), 200,
      headers: {'content-type': 'application/json; charset=utf-8'}));
    await tester.pumpAndSettle();
    final unchanged = tester.widget<TextField>(find.byKey(const ValueKey('scenario-import-json'))).controller!.text;
    await tap(tester, 'scenario-view-clip-plan');
    expect(find.byType(ClipProductionPlanScreen), findsOneWidget);
    expect(tester.widget<ClipProductionPlanScreen>(find.byType(ClipProductionPlanScreen)).videoStore, same(store));
    expect(find.byKey(const ValueKey('open-graph-playback')), findsOneWidget);
    expect(find.byKey(const ValueKey('plan-missing-video-bindings')), findsOneWidget);
    expect(store.mutations, 0);
    final scene = find.byKey(ValueKey('clip-scene:${graph.startSceneId}'));
    final title = graph.scenes.firstWhere((s) => s.id == graph.startSceneId).title ?? graph.startSceneId;
    final header = find.descendant(of: scene, matching: find.text(title));
    await tester.ensureVisible(header); await tester.tap(header); await tester.pumpAndSettle();
    expect(find.byKey(ValueKey('select-clip-video:${graph.startSceneId}-1')), findsOneWidget);
    String? clipboard;
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, (call) async {
      if (call.method == 'Clipboard.setData') clipboard = (call.arguments as Map)['text'] as String;
      return null;
    });
    addTearDown(() => tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, null));
    await tap(tester, 'export-plan-json'); expect(clipboard, raw);
    await tap(tester, 'export-plan-prompts');
    for (final c in ScenarioClipPlan.fromJsonString(raw).clips) {
      expect(clipboard, contains(c.productionPrompt)); expect(clipboard, contains(c.voiceoverInstructions!));
    }
    final firstClip = ScenarioClipPlan.fromJsonString(raw).clips.first;
    await tester.ensureVisible(find.text(firstClip.voiceoverInstructions!)); await tester.pumpAndSettle();
    expect(find.text(firstClip.voiceoverInstructions!), findsOneWidget);
    await tap(tester, 'copy-clip-prompt:${firstClip.id}');
    expect(clipboard, ScenarioClipPlan.fromJsonString(raw).visualPromptFor(firstClip));
    await tester.tap(find.byType(BackButton)); await tester.pumpAndSettle();
    expect(tester.widget<TextField>(find.byKey(const ValueKey('scenario-import-json'))).controller!.text, unchanged);
  });

  testWidgets('Çift başlatma, iptal/geç cevap ve F04; bekleyen hizmet iptali dispose engellemez', (tester) async {
    final service = _Plans(); await mount(tester, service);
    await tap(tester, 'scenario-request-clip-plan');
    final button = tester.widget<OutlinedButton>(find.byKey(const ValueKey('scenario-request-clip-plan')));
    expect(button.onPressed, isNull); expect(service.jobs, hasLength(1));
    await tester.tap(find.byType(BackButton)); await tester.pumpAndSettle();
    expect(find.byType(AlertDialog), findsOneWidget);
    await tap(tester, 'scenario-import-stay'); expect(service.jobs.single.disposals, 0);
    await tap(tester, 'cancel-clip-plan');
    expect(service.jobs.single.disposals, 1);
    service.jobs.single.answer.complete(jsonEncode(planJson(service.requests.single)));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('scenario-view-clip-plan')), findsNothing);
    await tap(tester, 'scenario-request-clip-plan');
    await tester.tap(find.byType(BackButton)); await tester.pumpAndSettle();
    await tap(tester, 'scenario-import-exit');
    expect(service.jobs.last.disposals, 1); expect(service.jobs.first.disposals, 1);
    for (final job in service.jobs) {
      job.cancelGate.complete();
      if (!job.answer.isCompleted) job.answer.completeError(StateError('Kapanış'));
    }
    await tester.pump();
  });
  testWidgets('320 piksel/büyük yazı: plan hata ve yeniden istek eylemleri erişilir', (tester) async {
    final service = _Plans(); await mount(tester, service, size: const Size(320, 900), scale: 1.8);
    await tap(tester, 'scenario-request-clip-plan');
    service.jobs.single.answer.completeError(const ScenarioGenerationFailure('Kontrollü sunucu hatası'));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.byKey(const ValueKey('clip-plan-error'))); await tester.pumpAndSettle();
    expect(find.text('Kontrollü sunucu hatası'), findsOneWidget);
    await tester.ensureVisible(find.byKey(const ValueKey('scenario-request-clip-plan'))); await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('scenario-request-clip-plan')).hitTestable(), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
}
