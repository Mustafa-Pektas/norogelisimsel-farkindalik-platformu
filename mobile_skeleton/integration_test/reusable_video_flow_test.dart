import 'dart:convert';
import 'dart:io';
import 'package:crypto/crypto.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:image_picker/image_picker.dart';
import 'package:integration_test/integration_test.dart';
import 'package:path_provider/path_provider.dart';
import 'package:neuro_awareness_app/main.dart';
import 'package:neuro_awareness_app/models/scenario_generation_request.dart';
import 'package:neuro_awareness_app/screens/clip_production_plan_screen.dart';
import 'package:neuro_awareness_app/screens/synthetic_video_studio_screen.dart';
import 'package:neuro_awareness_app/services/clip_plan_generation_service.dart';
import 'package:neuro_awareness_app/services/clip_video_store.dart';
import 'package:neuro_awareness_app/services/scenario_draft_store.dart';
import 'package:neuro_awareness_app/services/scenario_generation_service.dart';

// Üretim sağlayıcısı kontrollüdür. REUSE_NATIVE_PICKER=true ile gerçek galeri
// kullanılır; host test videosunu galeriye koyup sistem seçicisini işletir.
// SharedPreferences, belge dizini, dosya kopyaları ve native codec gerçektir.
// Süreçler arası kabul: ilk koşuda --no-uninstall kullanın; sonra aynı komuta
// --dart-define=REUSE_RESUME=true ekleyin. Test koşucusunun varsayılan uninstall
// temizliği uygulamanın verisini de siler. Native seçimde Movies klasörüne
// 20261024200833.mp4 örneğini koyup medya taraması yapın ve seçicide onaylayın.
class _Job implements ScenarioGenerationJob {
  _Job(String raw) : response = Future.value(raw);
  @override
  final Future<String> response;
  @override
  Future<void> cancel() async {}
  @override
  Future<void> dispose() async {}
}

class _Production implements ScenarioGenerationService, ClipPlanGenerationService {
  int narratives = 0, plans = 0;
  @override
  bool get isAvailable => true;
  @override
  String get availabilityMessage => 'Kontrollü kabul sağlayıcısı';
  @override
  ScenarioGenerationJob start(ScenarioGenerationRequest request) {
    narratives++;
    return _Job(jsonEncode({
      'structure': 'branched', 'commonBehaviorIds': ['D01'],
      'commonStart': 'Deniz küplerle oynar; annesi bir kez Deniz der.',
      'alternatives': [
        {'behaviorIds': ['D01'], 'title': 'Tipik', 'continuation': 'Annesine yönelir.', 'ending': 'Oyun biter.'},
        {'behaviorIds': ['D01'], 'title': 'Atipik', 'continuation': 'Oyuna devam eder.', 'ending': 'Oyun biter.'},
      ],
    }));
  }
  @override
  ScenarioGenerationJob startPlan(ClipPlanGenerationRequest input) {
    plans++;
    return _Job(jsonEncode({
      'schemaVersion': '1.1', 'ageGroup': input.request.ageGroup!.toJson(),
      'planId': input.planId, 'scenarioId': input.graph.scenarioId,
      'authoringNote': 'Kabul denemesi; içerik onayı değildir.',
      'continuityNotes': 'Aynı çocuk ve kamera.', 'visualSuggestions': 'Sabit kamera.',
      'd01CallTiming': [{'clipId': 'clip-${input.graph.startSceneId}', 'callEndS': 3}],
      'clips': [for (final scene in input.graph.scenes) {
        'id': 'clip-${scene.id}', 'sceneId': scene.id, 'orderInScene': 1,
        'targetDurationS': 8, 'plannedAction': scene.description,
        'initialState': 'Deniz küplerin yanında.', 'finalState': 'Sahne tamamlanır.',
        'productionPrompt': 'Sabit kamera, aynı çocuk ve küpler. Sahne: ${scene.description}',
        'voiceoverInstructions': 'Sakin anlatım. Çağrı yalnız başlangıçta bir kez: Deniz.',
      }],
    }));
  }
}

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();
  testWidgets('Normal giriş: eksik klip, onaylı katalog, süreç yeniden açılışı ve başka planda native dal bitişi', (tester) async {
    const resume = bool.fromEnvironment('REUSE_RESUME');
    const nativePicker = bool.fromEnvironment('REUSE_NATIVE_PICKER');
    final documents = await getApplicationDocumentsDirectory();
    final marker = File('${documents.path}/reuse_acceptance_expected.json');
    final store = ClipVideoStore(documentsDirectory: getApplicationDocumentsDirectory);
    final production = _Production();
    final external = File('${(await getTemporaryDirectory()).path}/external_generated_fixture.mp4');
    final asset = await rootBundle.load('assets/videos/d01_name_turning/20261024200833.mp4');
    await external.writeAsBytes(asset.buffer.asUint8List(asset.offsetInBytes, asset.lengthInBytes), flush: true);

    Widget app() => NeuroAwarenessApp(studio: SyntheticVideoStudioScreen(
      initialOntologyCode: 'D01', initialAgeMonths: 31,
      generationService: production, clipPlanService: production,
      pickClipVideo: nativePicker ? null : () async => XFile(external.path),
    ));
    Future<void> waitFor(Finder finder, {Duration timeout = const Duration(seconds: 45)}) async {
      final clock = Stopwatch()..start();
      while (finder.evaluate().isEmpty && clock.elapsed < timeout) {
        final error = find.byKey(const ValueKey('graph-playback-error'));
        if (error.evaluate().isNotEmpty) fail(tester.widget<Text>(error).data!);
        await tester.pump(const Duration(milliseconds: 250));
      }
      expect(finder, findsOneWidget);
    }
    Future<void> tap(String key) async {
      final finder = find.byKey(ValueKey(key));
      await waitFor(finder);
      await tester.ensureVisible(finder);
      await tester.pump(const Duration(milliseconds: 300));
      await tester.tap(finder);
      await tester.pump(const Duration(milliseconds: 500));
    }
    Future<void> studio() async {
      await tester.pumpWidget(app());
      await tester.pumpAndSettle();
      await tester.tap(find.text('Simülasyon ve Eğitim').last);
      await tester.pumpAndSettle();
    }
    Future<LoadedClipPlan> generate() async {
      await tap('studio-engine-server');
      final field = find.byKey(const ValueKey('scenario-request-context'));
      await tester.ensureVisible(field);
      await tester.enterText(field, 'Deniz evde küplerle oynar.');
      await tester.testTextInput.receiveAction(TextInputAction.done);
      await tester.pumpAndSettle();
      await tap('studio-generate-scenario');
      await tap('studio-continue-result');
      await tap('scenario-accept-result');
      if (find.text('Aktar').evaluate().isNotEmpty) {
        await tester.tap(find.text('Aktar')); await tester.pumpAndSettle();
      }
      await tap('scenario-import-validate');
      await tap('scenario-request-clip-plan');
      await tap('scenario-view-clip-plan');
      await waitFor(find.byKey(const ValueKey('match-catalog-videos')));
      return tester.widget<ClipProductionPlanScreen>(find.byType(ClipProductionPlanScreen)).providedPlan!;
    }
    Future<LoadedClipPlan> reopen() async {
      await tap('open-scenario-content');
      await tap('scenario-view-clip-plan');
      await waitFor(find.byKey(const ValueKey('match-catalog-videos')));
      return tester.widget<ClipProductionPlanScreen>(find.byType(ClipProductionPlanScreen)).providedPlan!;
    }

    await studio();
    String originalPlan;
    if (!resume) {
      final data = await generate();
      originalPlan = data.plan.planId;
      await tap('clip-missing-mapping:clip-alternative_1');
      await tap('copy-clip-prompt:clip-alternative_1');
      expect((await Clipboard.getData(Clipboard.kTextPlain))!.text,
        data.plan.clips.firstWhere((c) => c.id == 'clip-alternative_1').productionPrompt);
      await tap('copy-clip-voiceover:clip-alternative_1');
      expect((await Clipboard.getData(Clipboard.kTextPlain))!.text,
        data.plan.clips.firstWhere((c) => c.id == 'clip-alternative_1').voiceoverInstructions);
      await tap('missing-reusable-video:clip-alternative_1');
      debugPrint('REUSE_DEVICE_PICKER_START native=$nativePicker');
      await tap('confirm-video-category');
      final clock = Stopwatch()..start();
      while ((await store.loadPlan(originalPlan))['clip-alternative_1'] == null && clock.elapsed.inSeconds < 120) {
        await tester.pump(const Duration(milliseconds: 250));
      }
      final bound = (await store.loadPlan(originalPlan))['clip-alternative_1']!;
      expect(await store.fileExists(bound), isTrue);
      expect((await store.loadLibrary()).last.fileName, bound.fileName);
      expect(sha256.convert(await (await store.fileFor(bound)).readAsBytes()),
        sha256.convert(asset.buffer.asUint8List(asset.offsetInBytes, asset.lengthInBytes)));
      await tap('match-catalog-videos');
      await waitFor(find.text('4 video eşlendi · 1 kayıt korundu · 0 e?leme sorunu'));
      expect((await const ScenarioDraftStore().load())!.savedPlan!.plan.planId, originalPlan);
      await marker.writeAsString(jsonEncode({'planId': originalPlan, 'relativePath': bound.relativePath, 'fileName': bound.fileName}), flush: true);
      debugPrint('REUSE_DEVICE_PASS prompts_copied=true confirmed=true actual_file_imported=true native_picker=$nativePicker plan=$originalPlan');
      await tester.pumpWidget(const SizedBox.shrink()); await tester.pumpAndSettle();
      await studio();
    } else {
      originalPlan = (jsonDecode(await marker.readAsString()) as Map)['planId'] as String;
    }
    final restored = await reopen();
    expect(restored.plan.planId, originalPlan);
    final persisted = await store.loadPlan(originalPlan);
    final expected = jsonDecode(await marker.readAsString()) as Map;
    expect(persisted, hasLength(5));
    expect(persisted['clip-alternative_1']!.relativePath, expected['relativePath']);
    expect(production.narratives, resume ? 0 : 1);
    debugPrint('REUSE_DEVICE_PASS reopen_same_plan=true bindings=5 fresh_process=$resume');
    if (!resume) return;

    // Yeni üretim aynı klip adlarını taşısa da farklı plan/scenario kimliği alır.
    await tester.pumpWidget(const SizedBox.shrink()); await tester.pumpAndSettle();
    await studio();
    final other = await generate();
    expect(other.plan.planId, isNot(originalPlan));
    expect(other.graph.scenarioId, isNot(restored.graph.scenarioId));
    expect(await store.loadPlan(other.plan.planId), isEmpty);
    await tap('match-catalog-videos');
    await waitFor(find.text('5 video eşlendi · 0 kayıt korundu · 0 e?leme sorunu'));
    final matched = (await store.loadPlan(other.plan.planId))['clip-alternative_1']!;
    expect(matched.fileName, expected['fileName']);
    expect(matched.relativePath, isNot(expected['relativePath']));
    await tap('open-graph-playback');
    await tap('graph-playback-start');
    await tap('graph-playback-choice:0');
    await waitFor(find.byKey(const ValueKey('graph-playback-completed')));
    expect(tester.widget<Text>(find.byKey(const ValueKey('graph-playback-current'))).data, contains('ending_1'));
    debugPrint('REUSE_DEVICE_PASS different_plan=${other.plan.planId} auto_selected=${matched.fileName} native_branch_completed=true');
    expect(tester.takeException(), isNull);
  });
}
