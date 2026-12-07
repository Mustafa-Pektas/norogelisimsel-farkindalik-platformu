import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/testing.dart';
import 'package:neuro_awareness_app/models/scenario_clip_plan.dart';
import 'package:neuro_awareness_app/models/scenario_graph.dart';
import 'package:neuro_awareness_app/widgets/video_production_panel.dart';

void main() {
  final graph = ScenarioGraph.fromJsonString(
    File('assets/scenarios/d01_scenario_graph.json').readAsStringSync(),
  );
  ScenarioClipPlan loadPlan({bool withAudio = true}) {
    final json = jsonDecode(File('assets/scenarios/d01_clip_plan.json').readAsStringSync()) as Map<String, dynamic>;
    final clips = json['clips'] as List;
    if (withAudio) {
      (clips.first as Map)['voiceoverInstructions'] = 'TEST: konuşma ve müzik yok; sessizlik.';
    }
    // The first item in the JSON is deliberately not the first playback clip.
    json['clips'] = clips.reversed.toList();
    return ScenarioClipPlan.fromJson(json);
  }

  test('still prompt uses initial state; first video retains motion, end and source audio without changing plan', () {
    final plan = loadPlan();
    final clip = plan.clipsForScene(graph.startSceneId).first;
    final before = plan.toJsonString();
    final image = plan.initialImagePromptFor(clip);
    final video = plan.initialVideoPromptFor(clip);
    expect(image, contains(clip.initialState));
    expect(image, contains(plan.continuityNotes));
    expect(image, isNot(contains(clip.plannedAction)));
    expect(image, isNot(contains(clip.finalState)));
    expect(image, isNot(contains(clip.productionPrompt)));
    expect(image, isNot(contains(clip.voiceoverInstructions!)));
    expect(image, contains('Zamana, konuşmaya ve sonraki kliplere ait yönergeleri bu kareye uygulama.'));
    expect(video, contains('Bu görseli ilk kare olarak kullan.'));
    for (final source in [clip.initialState, clip.plannedAction, clip.finalState,
      clip.productionPrompt, clip.voiceoverInstructions!]) {
      expect(video, contains(source));
    }
    expect(plan.toJsonString(), before);
  });

  testWidgets('copy image then first video locally without auth or network; playback order wins over JSON order', (tester) async {
    final plan = loadPlan();
    final clip = plan.clipsForScene(graph.startSceneId).first;
    final copied = <String>[];
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, (call) async {
      if (call.method == 'Clipboard.setData') copied.add((call.arguments as Map)['text'] as String);
      return null;
    });
    addTearDown(() => tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, null));
    var networkCalls = 0;
    final client = MockClient((_) async {
      networkCalls++;
      throw StateError('Prompt preparation must not call the server.');
    });
    addTearDown(client.close);
    await tester.pumpWidget(MaterialApp(home: Scaffold(body: SingleChildScrollView(
      child: VideoProductionPanel(graph: graph, plan: plan, client: client),
    ))));
    expect(find.text('İlk klip: ${clip.id} · ${clip.targetDurationS} sn'), findsOneWidget);
    for (final key in ['copy-initial-image-prompt', 'copy-initial-video-prompt']) {
      final button = find.byKey(ValueKey(key));
      await tester.ensureVisible(button);
      await tester.tap(button);
      await tester.pumpAndSettle();
    }
    expect(copied, [plan.initialImagePromptFor(clip), plan.initialVideoPromptFor(clip)]);
    expect(networkCalls, 0);
    expect(tester.takeException(), isNull);
  });

  testWidgets('legacy plan exposes missing audio and still permits image prompt preparation', (tester) async {
    final plan = loadPlan(withAudio: false);
    await tester.pumpWidget(MaterialApp(home: Scaffold(body: SingleChildScrollView(
      child: VideoProductionPanel(graph: graph, plan: plan),
    ))));
    expect(tester.widget<OutlinedButton>(find.byKey(const ValueKey('copy-initial-image-prompt'))).onPressed, isNotNull);
    expect(tester.widget<OutlinedButton>(find.byKey(const ValueKey('copy-initial-video-prompt'))).onPressed, isNull);
    expect(find.textContaining('Bu eski planda ayrı ses yönergesi eksik.'), findsOneWidget);
    expect(find.byKey(const ValueKey('copy-initial-video-visual-prompt')), findsOneWidget);
  });
}
