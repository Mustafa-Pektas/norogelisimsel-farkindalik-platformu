import 'dart:convert';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:neuro_awareness_app/models/scenario_behavior_ref.dart';
import 'package:neuro_awareness_app/models/scenario_age_group.dart';
import 'package:neuro_awareness_app/models/scenario_generation_request.dart';
import 'package:neuro_awareness_app/models/scenario_generation_result.dart';
import 'package:neuro_awareness_app/models/scenario_input.dart';
import 'package:neuro_awareness_app/models/scenario_graph.dart';
import 'package:neuro_awareness_app/models/scenario_workspace_draft.dart';
import 'package:neuro_awareness_app/screens/synthetic_video_studio_screen.dart';
import 'package:neuro_awareness_app/screens/guided_video_screen.dart';
import 'package:neuro_awareness_app/screens/clip_production_plan_screen.dart';
import 'package:neuro_awareness_app/services/scenario_generation_service.dart';
import 'package:neuro_awareness_app/services/scenario_graph_converter.dart';
import 'package:neuro_awareness_app/services/scenario_draft_store.dart';
import 'package:neuro_awareness_app/services/clip_plan_generation_service.dart';
import 'package:neuro_awareness_app/services/http_scenario_generation_service.dart';
import 'support/fake_graph_playback.dart';

final _refs = ['D01','D02','D03'].map((id) => ScenarioBehaviorRef(behaviorId: id, cardVersion: '0.2')).toList();
ScenarioGenerationRequest _request({bool linear = false}) => ScenarioGenerationRequest(
  behaviorId: 'D01', cardVersion: '0.2', behaviors: _refs, ageGroup: ScenarioAgeGroup.months24To36, sceneContext: '  Evde oyun.  ',
  production: linear ? ScenarioProductionSettings(structure: 'linear26', targetDurationS: 210, maxClipDurationS: 8) : null);
List<String> _paths(ScenarioGenerationRequest request) {
  var paths = <String>[''];
  for (final ref in request.behaviors) {
    paths = [for (final path in paths) ...['$path+${ref.behaviorId}', '$path-${ref.behaviorId}']];
  }
  return paths;
}
String _raw(ScenarioGenerationRequest request) => request.eventStructureVersion == null ? ' \n${jsonEncode({
  'structure': request.linear ? 'linear26' : 'branched', 'commonStart': '  Ortak anlatı.  ',
  if (request.linear) 'linearScenes': [for (var i = 0; i < 26; i++) {
    'title': 'Sahne ${i + 1}', 'description': '  Sahne anlatısı ${i + 1}.  ',
    'behaviorIds': [i < 3 ? 'D01' : request.behaviors[1 + (i % (request.behaviors.length-1))].behaviorId],
  }] else 'commonBehaviorIds': request.behaviors.map((ref) => ref.behaviorId).toList(),
  if (!request.linear) 'stages': [for (var i = 0; i < request.behaviors.length; i++) {
    'stageIndex': i + 1, 'behaviorId': request.behaviors[i].behaviorId,
    'title': 'Stage ${i+1}', 'prompt': 'Prompt ${i+1}',
    'branches': [for (final type in ['typical', 'atypical']) {
      'branchType': type, 'title': type, 'continuation': 'Continue $type',
    }],
  }],
  'alternatives': request.linear ? [] : [for (final path in _paths(request)) {
    'outcomeKey': path, 'title': path, 'continuation': 'Continue $path',
    'ending': 'End $path', 'behaviorIds': request.behaviors.map((ref) => ref.behaviorId).toList(),
  }],
})}\n ' : _eventRaw(request);
String _eventRaw(ScenarioGenerationRequest r) {
  Map<String,Object> event(String id,String phase,List<String> ids) => {'id':id,'title':id,
    'description':'Controlled event $id','behaviorIds':ids,'eventPhase':phase};
  final ids=r.behaviors.map((b)=>b.behaviorId).toList();
  return jsonEncode({'structure':'branched','eventStructureVersion':'1.0','commonStart':'Controlled common events',
    'commonBehaviorIds':ids,'commonEvents':[event('start','preparation',ids),event('call','name_call',['D01'])],
    'closingEvents':[event('close','closure',ids)],'alternatives':[for(final label in ['observed','not_observed']) {
      'title':label,'continuation':'Controlled $label','ending':'Shared close','behaviorIds':ids,
      'events':[event('response_$label','response_observation',['D01']),
        event('object_$label','continuation',['D02']),event('task_$label','continuation',['D03'])],
    }]});
}

class _Store extends ScenarioDraftStore {
  ScenarioWorkspaceDraft? value;
  @override
  Future<ScenarioWorkspaceDraft?> load() async => value;
  @override
  Future<void> save(ScenarioWorkspaceDraft draft) async { value = ScenarioWorkspaceDraft.fromJsonString(draft.toJsonString()); }
  @override
  Future<void> delete() async { value = null; }
}
class _Job implements ScenarioGenerationJob {
  _Job(this.raw);
  final String raw;
  int disposals = 0;
  @override
  Future<String> get response async => raw;
  @override
  Future<void> cancel() async {}
  @override
  Future<void> dispose() async { disposals++; }
}
class _Generation implements ScenarioGenerationService {
  final requests = <ScenarioGenerationRequest>[];
  @override
  bool get isAvailable => true;
  @override
  String get availabilityMessage => 'Kontrollü hizmet';
  @override
  ScenarioGenerationJob start(ScenarioGenerationRequest request) {
    requests.add(request); return _Job(_raw(request));
  }
}
class _Plans implements ClipPlanGenerationService {
  final requests = <ClipPlanGenerationRequest>[];
  @override
  ScenarioGenerationJob startPlan(ClipPlanGenerationRequest request) {
    requests.add(request);
    return _Job(jsonEncode({'schemaVersion': request.request.ageGroup == null ? '1.0' : '1.1',
      if (request.request.ageGroup != null) 'ageGroup': request.request.ageGroup!.toJson(),
      'planId': request.planId, 'scenarioId': request.graph.scenarioId,
      'authoringNote': 'İncelenmedi.', 'continuityNotes': 'Aynı karakter ve ortam.', 'visualSuggestions': 'Üretilmiş görsel öneri.',
      'd01CallTiming': [{'clipId': request.graph.eventStructureVersion == null ? 'clip-start' : 'clip-call', 'callEndS': 8}],
      'clips': [for (final scene in request.graph.scenes)
        for(var n=1;n<=(scene.eventPhase=='response_observation'?2:1);n++) {
        'id': 'clip-${scene.id}${n==1?'':'-2'}', 'sceneId': scene.id, 'orderInScene': n, 'targetDurationS': scene.eventPhase=='response_observation'?5:8,
        'plannedAction': scene.description, 'initialState': 'Önce', 'finalState': 'Sonra',
        'productionPrompt': '  Tam görsel prompt ${scene.id}  ', 'voiceoverInstructions': 'Ayrı ses yönergesi.',
      }],
    }));
  }
}
Future<void> _tap(WidgetTester tester, String key) async {
  final target = find.byKey(ValueKey(key)); await tester.ensureVisible(target);
  expect(target.hitTestable(), findsOneWidget); await tester.tap(target); await tester.pumpAndSettle();
}
Future<void> _field(WidgetTester tester, String key, String value) async {
  final target = find.byKey(ValueKey(key)); await tester.ensureVisible(target); await tester.enterText(target,value);
  await tester.testTextInput.receiveAction(TextInputAction.done); await tester.pump();
}
Future<void> _selectAgeGroup(WidgetTester tester, String id) => _tap(tester, 'scenario-age-group-$id');
void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  String? copied;
  setUp(() {
    SharedPreferences.setMockInitialValues({}); copied = null;
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, (call) async {
      if (call.method == 'Clipboard.setData') { copied = (call.arguments as Map)['text'] as String; }
      return null;
    });
  });
  tearDown(() => TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, null));
  test('Çoklu istek/girdi/graf/taslak bütün kartları ve ham metni korur; v1/v2 eski kayıt okunur', () {
    final request = _request();
    expect(ScenarioGenerationRequest.fromJson(jsonDecode(jsonEncode(request.toJson())) as Map<String,dynamic>).toJson(), request.toJson());
    final result = ScenarioGenerationResult.fromServer(request, {'rawResponse': _raw(request)});
    final input = ScenarioInput.fromJsonString(request.prepareInput(result.rawResponse, scenarioId: result.scenarioId, edited: false).json);
    final graph = const ScenarioGraphConverter().convert(input);
    expect(graph.behaviors.map((ref) => ref.behaviorId), ['D01','D02','D03']);
    expect(graph.scenes.expand(graph.behaviorIdsFor).toSet(), {'D01','D02','D03'});
    expect(ScenarioGraph.fromJson(graph.toJson()).toJson(), graph.toJson());
    final draft = ScenarioWorkspaceDraft(inputType: 'scenario', scenarioJson: request.prepareInput(result.rawResponse,
      scenarioId: result.scenarioId, edited: false).json, graphJson: '', ageText: '31', contextText: request.sceneContext,
      instructionsText: '', generationRaw: result.rawResponse, responseRequest: request, responseScenarioId: result.scenarioId,
      responseResult: result, editorRequest: request, editorScenarioId: result.scenarioId, editorResult: result);
    final restored = ScenarioWorkspaceDraft.fromJsonString(draft.toJsonString());
    expect(restored.responseRequest!.toJson(), request.toJson()); expect(restored.responseResult!.scenarioId, result.scenarioId);
    expect(restored.generationRaw, result.rawResponse); expect(restored.scenarioJson, draft.scenarioJson);
    final legacy = ScenarioGenerationRequest(behaviorId: 'D01', cardVersion: '0.2', ageMonths: 30, sceneContext: 'Ev');
    final oldRaw = jsonEncode({'commonStart': 'Başlangıç', 'alternatives': [{'title':'Devam','continuation':'Oyun','ending':'Bitiş'}]});
    final old = ScenarioGenerationResult(scenarioId: 'legacy-record', request: legacy,
      rawResponse: oldRaw, outputContract: 'scenario-input-narrative-v2');
    expect(ScenarioGenerationResult.fromJson(old.toJson()).rawResponse, oldRaw);
    expect(() => ScenarioGenerationResult.fromServer(legacy, old.toJson()), throwsFormatException);
    expect(legacy.toJson().containsKey('requestVersion'), isFalse);
  });
  test('26 gerçek anlatı sahnesi doğrusal grafa dönüşür; metinler ve sıra korunur, dal eklenmez', () {
    final request = _request(linear: true), raw = _raw(_request(linear: true));
    final input = ScenarioInput.fromJsonString(request.prepareInput(raw, scenarioId: 'linear', edited: false).json);
    final graph = const ScenarioGraphConverter().convert(input);
    expect(graph.scenes, hasLength(26)); expect(graph.transitions, hasLength(25)); expect(input.alternatives, isEmpty);
    for (var i = 0; i < 26; i++) {
      expect(graph.scenes[i].description, '  Sahne anlatısı ${i + 1}.  ');
      expect(graph.transitions.where((edge) => edge.fromSceneId == graph.scenes[i].id).length, i == 25 ? 0 : 1);
    }
    final invalid = jsonDecode(raw) as Map<String,dynamic>; (invalid['linearScenes'] as List).removeLast();
    expect(() => request.prepareInput(jsonEncode(invalid), scenarioId: 'linear', edited: false), throwsFormatException);
    expect(() => request.prepareInput('{"title":"Eski","scenes":[]}', scenarioId: 'linear', edited: false), throwsFormatException);
  });
  test('Eksik davranış ilişkisi ve üretim hedefi reddedilir; seçimi ilk karta düşürmez', () {
    final request = _request(), value = jsonDecode(_raw(_request())) as Map<String,dynamic>;
    value['commonBehaviorIds'] = ['D01']; value['alternatives'] = [(value['alternatives'] as List).first];
    value['alternatives'][0]['behaviorIds'] = ['D01'];
    expect(() => request.prepareInput(jsonEncode(value), scenarioId: 'missing', edited: false), throwsFormatException);
    expect(() => ScenarioProductionSettings(structure: 'linear26', targetDurationS: 210, maxClipDurationS: 9), throwsFormatException);
  });
  test('Normal ve A/B/C/D HTTP bütün seçimleri aynı değişmez istekten taşır; anahtar body/export içinde değildir', () async {
    final request = _request();
    final bodies = <Map<String,dynamic>>[];
    final protocol = List.filled(64,'a').join();
    final service = HttpScenarioGenerationService(resolveServerUrl: () async => 'http://controlled:8000',
      resolveAccessKey: () => 'controlled-session-only', clientFactory: () => MockClient((sent) async {
        expect(sent.headers['Authorization'] ?? sent.headers['authorization'], 'Bearer controlled-session-only');
        expect(sent.body, isNot(contains('controlled-session-only')));
        final body = jsonDecode(sent.body) as Map<String,dynamic>; bodies.add(body);
        final compare = sent.url.path.endsWith('compare-scenario');
        expect(compare ? body['request'] : body, request.toJson());
        final info = {'arm': body['arm'], 'protocolId': protocol, 'outputContract': ScenarioGenerationResult.contract,
          'source': {'cardVersion': '0.2', 'behaviors': request.behaviors.map((ref) => ref.toJson()).toList()}};
        return http.Response.bytes(utf8.encode(jsonEncode({'success': true, 'request': request.toJson(),
          if (body['action'] == 'preview') 'preview': info else ...{
            'rawResponse': _raw(request), if (compare) 'comparison': info
            else 'outputContract': ScenarioGenerationResult.contract,
          }})), 200, headers: {'content-type':'application/json; charset=utf-8'});
      }));
    final normal = service.start(request); expect(await normal.response, _raw(request)); await normal.dispose();
    for (final arm in ['A','B','C','D']) {
      final preview = service.startComparison(request, arm: arm, preview: true); await preview.result; await preview.dispose();
      final job = service.startComparison(request, arm: arm, preview: false, protocolId: protocol);
      expect((await job.result)['rawResponse'], _raw(request)); await job.dispose();
    }
    expect(bodies, hasLength(9)); expect(request.behaviors, hasLength(3));
  });
  for (final linear in [false,true]) {
    testWidgets('Tek form çoklu seçim ve $linear düzenini aktif sahne/prompt planına taşır', (tester) async {
      await tester.binding.setSurfaceSize(const Size(1100,1000)); addTearDown(() => tester.binding.setSurfaceSize(null));
      final service = _Generation(), plans = _Plans(), store = _Store();
      final videos = EmptyClipVideoStore();
      await tester.pumpWidget(MaterialApp(home: SyntheticVideoStudioScreen(generationService: service,
        clipPlanService: plans, scenarioDraftStore: store, playbackVideoStore: videos)));
      await tester.pumpAndSettle();
      await _selectAgeGroup(tester, '18_24'); await _field(tester,'scenario-request-context','  Evde oyun.  ');
      if (linear) {
        await _tap(tester,'studio-advanced-research');
        await _tap(tester,'scenario-structure-linear26');
        final goals = find.text('Süre ve klip hedefleri');
        await tester.ensureVisible(goals); await tester.tap(goals); await tester.pumpAndSettle();
        expect(find.text('Toplam süre hedefi'), findsOneWidget);
        expect(find.text('Klip başına zorunlu üst sınır'), findsOneWidget);
        final form = find.byKey(const ValueKey('studio-request-form'));
        final timePickers = find.descendant(of: form, matching: find.byType(PopupMenuButton<int>));
        expect(timePickers, findsNWidgets(2));
        await tester.ensureVisible(timePickers.at(0)); await tester.tap(timePickers.at(0));
        await tester.pumpAndSettle(); await tester.tap(find.text('210 saniye').last); await tester.pumpAndSettle();
        await tester.ensureVisible(timePickers.at(1)); await tester.tap(timePickers.at(1));
        await tester.pumpAndSettle(); await tester.tap(find.text('8 saniye').last); await tester.pumpAndSettle();
        expect(find.text('210 saniye'), findsOneWidget);
        expect(find.text('8 saniye'), findsOneWidget);
        final capacityNote = find.byKey(const ValueKey('scenario-production-duration-capacity-note'));
        await tester.ensureVisible(capacityNote);
        await tester.pumpAndSettle();
        expect(capacityNote, findsOneWidget);
        expect(capacityNote.hitTestable(), findsOneWidget);
        expect(find.textContaining('En az 27 klip gerekir; klip sayısı sabit değildir'), findsOneWidget);
      }
      if (!linear) {
        await _tap(tester, 'studio-guided-video');
        final guided = tester.widget<GuidedVideoScreen>(find.byType(GuidedVideoScreen));
        expect(guided.request['behaviors'].map((ref) => ref['behaviorId']), ['D01', 'D02', 'D03']);
        expect(guided.request['ageGroup']['id'], '18_24');
        expect(guided.request['sceneContext'].trim(), 'Evde oyun.');
        expect(find.text('Video süresi (saniye)'), findsOneWidget);
        await tester.pageBack();
        await tester.pumpAndSettle();
      }
      expect(service.requests,isEmpty); await _tap(tester,'studio-generate-scenario');
      expect(service.requests.single.behaviors.map((ref) => ref.behaviorId), ['D01','D02','D03']);
      expect(service.requests.single.ageGroup, ScenarioAgeGroup.months18To24);
      expect(service.requests.single.ageMonths, isNull);
      expect(service.requests.single.linear, linear);
      if (linear) {
        expect(service.requests.single.production!.targetDurationS, 210);
        expect(service.requests.single.production!.maxClipDurationS, 8);
      }
      final producedRequest = service.requests.single;
      final narrative = ScenarioInput.fromJsonString(producedRequest.prepareInput(_raw(producedRequest),
        scenarioId: 'controlled-path-review', edited: false).json);
      final producedGraph = const ScenarioGraphConverter().convert(narrative);
      if (linear) {
        expect(find.byKey(const ValueKey('narrative-scene:scene_26')), findsOneWidget);
      } else {
        expect(producedGraph.eventStructureVersion,'1.0');
        expect(producedGraph.eventPaths(),hasLength(2));
        expect(producedGraph.scenes.where((s)=>s.eventPhase=='name_call'),hasLength(1));
        for(final path in producedGraph.eventPaths()) {
          expect(path.where((id)=>producedGraph.scenes.singleWhere((s)=>s.id==id).behaviorIds!.contains('D02')).length,greaterThan(0));
          expect(path.last,'close');
        }
      }
      await _tap(tester,'studio-continue-result'); await _tap(tester,'scenario-accept-result');
      await _tap(tester,'scenario-import-validate');
      expect(find.text('Davranışlar: D01 (0.2), D02 (0.2), D03 (0.2)'), findsOneWidget);
      final graphView = find.text('Grafı görüntüle'); await tester.ensureVisible(graphView);
      await tester.tap(graphView); await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('scenario-graph-behavior-summary')), findsOneWidget);
      expect(find.textContaining('Davranışlar: D01, D02, D03'), findsOneWidget);
      await tester.pageBack(); await tester.pumpAndSettle();
      await _tap(tester,'scenario-draft-save');
      expect(store.value!.responseRequest!.behaviors,hasLength(3));
      final editor = tester.widget<TextField>(find.byKey(const ValueKey('scenario-import-json'))).controller!.text;
      expect(ScenarioInput.fromJsonString(editor).behaviors,hasLength(3));
      await _tap(tester,'scenario-request-clip-plan'); expect(plans.requests,hasLength(1));
      expect(plans.requests.single.graph.scenes.length,linear ? 26 : 9);
      expect(plans.requests.single.graph.endSceneIds, hasLength(1));
      await _tap(tester,'scenario-view-clip-plan');
      final screen = tester.widget<ClipProductionPlanScreen>(find.byType(ClipProductionPlanScreen));
      expect(screen.videoStore, same(videos));
      expect(videos.loadedPlanIds, [screen.providedPlan!.plan.planId]);
      expect(screen.providedPlan!.graph.scenarioId,store.value!.editorScenarioId);
      expect((screen.sourceContext!['request'] as Map)['behaviors'],hasLength(3));
      final title = find.descendant(of:find.byKey(const ValueKey('clip-scene:start')),matching:find.byType(ListTile));
      await tester.ensureVisible(title); await tester.tap(title); await tester.pumpAndSettle();
      await _tap(tester,'copy-clip-prompt:clip-start');
      expect(copied,screen.providedPlan!.plan.visualPromptFor(screen.providedPlan!.plan.clipsForScene('start').first));
      expect(find.text('Ayrı seslendirme yönergeleri'),findsOneWidget);
      await tester.pumpWidget(const SizedBox.shrink()); await tester.pumpAndSettle(); expect(tester.takeException(),isNull);
    });
  }
  testWidgets('320px iki kat yazı: yaş grubu seçimi erişilir; seçim gereksinimi görünür ve eylemler korunur', (tester) async {
    await tester.binding.setSurfaceSize(const Size(320,800)); addTearDown(() => tester.binding.setSurfaceSize(null));
    final service = _Generation();
    await tester.pumpWidget(MaterialApp(builder:(context,child) => MediaQuery(
      data:MediaQuery.of(context).copyWith(textScaler:TextScaler.linear(2)),child:child!),
      home:SyntheticVideoStudioScreen(generationService:service)));
    await tester.pumpAndSettle();
    final age = find.byKey(const ValueKey('scenario-request-age')); await tester.ensureVisible(age);
    expect(tester.getRect(age).top,greaterThan(tester.getRect(find.text('Yaş grubu (zorunlu)')).top));
    await _tap(tester,'scenario-request-validate');
    expect(find.text('Üretime devam etmek için bir yaş grubu seçin.'),findsOneWidget);
    await _selectAgeGroup(tester, '24_36');
    expect(find.text('Üretime devam etmek için bir yaş grubu seçin.'),findsNothing);
    for (final mode in ['linear','branched']) { await _tap(tester,'scenario-structure-$mode'); }
    await tester.ensureVisible(find.byKey(const ValueKey('studio-generate-scenario')));
    expect(find.byKey(const ValueKey('studio-generate-scenario')).hitTestable(),findsOneWidget);
    expect(service.requests,isEmpty); expect(tester.takeException(),isNull);
    await tester.pumpWidget(const SizedBox.shrink()); await tester.pumpAndSettle();
  });

  testWidgets('Tek Yol (Dinamik) sabit 26 sahne olmadan dinamik doğrusal istek üretir', (tester) async {
    await tester.binding.setSurfaceSize(const Size(1100, 1000));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    final service = _Generation();
    await tester.pumpWidget(MaterialApp(home: SyntheticVideoStudioScreen(generationService: service)));
    await tester.pumpAndSettle();
    await _selectAgeGroup(tester, '24_36');
    await _field(tester, 'scenario-request-context', 'Salonda ahşap blok oyunu.');
    await _tap(tester, 'scenario-structure-linear');
    await _tap(tester, 'studio-generate-scenario');
    expect(service.requests, hasLength(1));
    final req = service.requests.single;
    expect(req.production?.structure, 'linear');
    expect(req.toJson()['production'], isNot(contains('targetSceneCount')));
    expect(req.linear, isTrue);
    expect(req.linear26, isFalse);
    await tester.pumpWidget(const SizedBox.shrink());
    await tester.pumpAndSettle();
  });
}
