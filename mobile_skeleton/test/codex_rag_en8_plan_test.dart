import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:neuro_awareness_app/models/scenario_clip_plan.dart';
import 'package:neuro_awareness_app/models/scenario_graph.dart';
import 'package:neuro_awareness_app/screens/clip_production_plan_screen.dart';

void main() {
  test('Codex RAG draft preserves adjacent states, all-eight-second clips, English exports and the card window', () {
    final graph = ScenarioGraph.fromJsonString(File('assets/scenarios/d01_codex_rag_en8_graph.json').readAsStringSync());
    final plan = ScenarioClipPlan.fromJsonString(File('assets/scenarios/d01_codex_rag_en8_plan.json').readAsStringSync());
    final source = jsonDecode(File('assets/scenarios/d01_codex_rag_en8_source.json').readAsStringSync()) as Map<String, dynamic>;
    graph.validate();
    plan.validateAgainst(graph);
    plan.validateResponseTiming(graph);
    expect(plan.validateProduction(graph, null).values.single, 64);
    expect(plan.clips.length, 8);
    expect(plan.clips.every((c) => c.targetDurationS == 8), isTrue);
    expect(source['geminiUsed'], false);
    expect(source['retrieval']['sourceId'], 'Davranis_Kartlari_v02.md');
    expect(source['schedule']['observationWindowGlobalS'], [32, 42]);
    expect(plan.d01CallTiming!.single.clipId, plan.clips[3].id);
    expect(plan.d01CallTiming!.single.callEndS, 8);
    expect(plan.d01ObservationDurations(graph, requireTiming: true).values.single, greaterThanOrEqualTo(10));
    final observationIds = graph.scenes.where((s) => s.eventPhase == 'response_observation').map((s) => s.id).toSet();
    expect(plan.clips.where((c) => observationIds.contains(c.sceneId)).fold<double>(0, (n, c) => n + c.targetDurationS), 16);
    for (var i = 1; i < plan.clips.length; i++) {
      expect(plan.clips[i].initialState, plan.clips[i - 1].finalState);
      expect(plan.clips[i].productionPrompt, contains('latest ACCEPTED source video'));
    }
    final prompts = [
      plan.initialImagePromptFor(plan.clips.first, english: true),
      plan.initialVideoPromptFor(plan.clips.first, english: true),
      planPromptText(graph, plan),
      ...plan.clips.map((c) => plan.combinedPromptFor(c, english: true)),
    ];
    for (final prompt in prompts) {
      expect(RegExp(r'[^\x00-\x7f]').hasMatch(prompt), isFalse, reason: 'All new prompt text must remain English ASCII.');
    }
    final firstImage = prompts.first;
    expect(firstImage, contains(plan.clips.first.initialState));
    expect(firstImage, isNot(contains(plan.clips.first.plannedAction)));
    expect(plan.clips[3].voiceoverInstructions, contains('exactly ONCE'));
    expect(plan.clips[4].voiceoverInstructions, contains('No name call'));
  });
}
