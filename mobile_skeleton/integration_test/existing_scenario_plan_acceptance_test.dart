import 'dart:convert';
import 'dart:io';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';
import 'package:path_provider/path_provider.dart';
import 'package:neuro_awareness_app/main.dart';
import 'package:neuro_awareness_app/services/scenario_draft_store.dart';

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();
  testWidgets('Existing scenario: one real plan and reopen', (tester) async {
    if (!const bool.fromEnvironment('REAL_EXISTING_PLAN')) return;
    const store = ScenarioDraftStore();
    final before = (await store.load())!;
    expect(before.editorScenarioId, 'generated-1795276947060433-1');
    Future<void> tap(String key) async {
      final f = find.byKey(ValueKey(key));
      expect(f, findsOneWidget);
      await tester.ensureVisible(f);
      await tester.pumpAndSettle();
      await tester.tap(f);
      await tester.pumpAndSettle();
    }
    Future<void> open() async {
      await tester.pumpWidget(const NeuroAwarenessApp());
      await tester.pumpAndSettle();
      await tester.tap(find.text('Sim\u00fclasyon ve E\u011fitim').last);
      await tester.pumpAndSettle();
      await tap('studio-engine-server');
      await tap('open-scenario-content');
    }
    await open();
    await tap('scenario-import-validate');
    await tap('scenario-plan-weekly-range');
    await tap('scenario-request-clip-plan');
    final clock = Stopwatch()..start();
    while (find.byKey(const ValueKey('scenario-view-clip-plan')).evaluate().isEmpty &&
        find.byKey(const ValueKey('clip-plan-error')).evaluate().isEmpty && clock.elapsed.inSeconds < 160) {
      await tester.pump(const Duration(milliseconds: 500));
    }
    final after = (await store.load())!;
    final dir = await getApplicationDocumentsDirectory();
    final result = <String,dynamic>{'scenarioId': before.editorScenarioId, 'sameScenario': before.scenarioJson == after.scenarioJson,
      'planSaved': after.savedPlan != null, 'providerCallsRequested': 1};
    if (after.savedPlan != null) {
      final saved = after.savedPlan!;
      result['workspace'] = jsonDecode(after.toJsonString());
      final path = ['start','alternative_1','ending_1'];
      final clips = saved.plan.clips.where((c) => path.contains(c.sceneId)).toList();
      final seconds = clips.fold<double>(0, (s,c) => s+c.targetDurationS);
      result['selectedPath'] = path; result['selectedPathDurationS'] = seconds;
      result['selectedClipCount'] = clips.length; result['totalClipCount'] = saved.plan.clips.length;
      await File('${dir.path}/existing_plan_acceptance.json').writeAsString(jsonEncode(result),flush:true);
      expect(seconds, inInclusiveRange(120,180));
      await tap('scenario-view-clip-plan');
      expect(find.byKey(const ValueKey('clip-plan-count-summary')), findsOneWidget);
      await tester.pumpWidget(const SizedBox.shrink()); await tester.pumpAndSettle();
      await open();
      await tap('scenario-view-clip-plan');
      expect(find.byKey(const ValueKey('clip-plan-count-summary')), findsOneWidget);
      final reopened = (await store.load())!.savedPlan!;
      expect(reopened.plan.toJsonString(), saved.plan.toJsonString());
      result['reopenedSamePlanAndPrompts'] = true;
    } else {
      final error = find.byKey(const ValueKey('clip-plan-error'));
      result['error'] = error.evaluate().isEmpty ? 'No terminal plan before timeout' : tester.widget<Text>(error).data;
    }
    await File('${dir.path}/existing_plan_acceptance.json').writeAsString(jsonEncode(result),flush:true);
  });
}
