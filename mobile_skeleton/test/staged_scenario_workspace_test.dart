import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:neuro_awareness_app/models/staged_scenario_workspace.dart';
import 'package:neuro_awareness_app/models/scenario_generation_request.dart';

import 'support/staged_backend_bridge.dart';

void main() {
  final request = ScenarioGenerationRequest.fromJson({
    'requestVersion': '3.0',
    'eventStructureVersion': '2.0',
    'behaviors': [
      {'behaviorId': 'D01', 'cardVersion': '0.2'},
    ],
    'ageGroup': {'contractVersion': '1.0', 'id': '24_36'},
    'sceneContext': 'Controlled Deniz blocks.',
    'production': {
      'structure': 'branched',
      'targetDurationS': 150,
      'maxClipDurationS': 8,
      'acceptedDurationRangeS': {'min': 120, 'max': 180},
    },
  });
  Map<String, dynamic> fixture() => jsonDecode(
    File('../backend/test/fixtures/structured_actions_shared_call.json')
        .readAsStringSync(),
  ) as Map<String, dynamic>;
  setUp(
    () =>
        SharedPreferences.setMockInitialValues({'old_workspace': 'preserved'}),
  );
  test('save/reopen at both review gates, exactly two model calls and zero plan call; edit invalidates downstream', () async {
    final bridge = StagedBridge(fixture());
    StagedScenarioWorkspace make() => StagedScenarioWorkspace(
      request: request,
      send: bridge.send,
      preferences: SharedPreferences.getInstance,
    );
    var w = make();
    await w.generateOutline();
    expect(w.error, isNull);
    expect(w.budgetValid, true);
    final raw = w.outlineRaw;
    w = make();
    await w.restore();
    expect(w.outlineRaw, raw);
    expect(w.reviewed, false);
    await expectLater(w.generateStates(), throwsStateError);
    expect(bridge.modelCalls, 1);
    await w.approveOutline();
    await w.generateStates();
    expect(w.error, isNull);
    w = make();
    await w.restore();
    expect(w.states, isNotNull);
    expect(w.plan, isNull);
    expect(w.statesReviewed, false);
    await w.approveStates();
    await w.buildPlan();
    expect(w.error, isNull);
    expect(bridge.modelCalls, 2);
    final before = w.plan!.toJson(),
        prompt = w.plan!.combinedPromptFor(w.plan!.clips.first);
    w = make();
    await w.restore();
    expect(w.plan!.toJson(), before);
    expect(w.plan!.combinedPromptFor(w.plan!.clips.first), prompt);
    await w.editDescription('setup', 'Changed visible setup description.');
    expect(w.plan, isNull);
    expect(w.states, isNull);
    expect(w.budgetValid, false);
    expect(w.outlineRaw, raw);
    expect(w.history.length, 4);
    expect(w.history.last['eventId'], 'setup');
    await expectLater(w.generateStates(), throwsStateError);
    await w.reviewBudget();
    expect(w.budgetValid, true);
    expect(bridge.modelCalls, 2);
    final prefs = await SharedPreferences.getInstance();
    expect(prefs.getString('old_workspace'), 'preserved');
  });
  test('closure revision keeps original source, reasons and each path budget on reopen', () async {
    final source = fixture();
    final closing = (source['alternatives'][0]['events'] as List).removeLast();
    (source['alternatives'][1]['events'] as List).removeLast();
    source['closingEvents'] = [closing];
    final bridge = StagedBridge(source);
    StagedScenarioWorkspace make() => StagedScenarioWorkspace(
      request: request, send: bridge.send, preferences: SharedPreferences.getInstance,
    );
    final w = make();
    await w.generateOutline();
    expect(w.error, isNull);
    final raw = w.outlineRaw;
    final before = w.budget;
    await w.approveOutline();
    await w.separateClosures('Objects differ when the branches end.');
    expect(w.reviewed, false);
    expect(w.budgetValid, false);
    expect(w.outline!['closingEvents'], isEmpty);
    await w.reviewBudget();
    expect(w.error, isNull);
    final reopened = make();
    await reopened.restore();
    expect(reopened.outlineRaw, raw);
    expect(reopened.budgetValid, true);
    expect(reopened.history.any((e) => e['reason'] == 'Objects differ when the branches end.'), true);
    for (var i = 0; i < 2; i++) {
      expect(reopened.budget!['paths'][i]['targetDurationS'], before!['paths'][i]['targetDurationS']);
      expect((reopened.outline!['alternatives'][i]['events'] as List).last['id'], '${closing['id']}_dal_${i+1}');
    }
    expect(bridge.modelCalls, 1);
  });
  test(
    'failed outline raw and failure reopen; second call is blocked',
    () async {
      final v = fixture();
      (v['commonEvents'] as List).removeWhere(
        (e) => (e['id'] as String).startsWith('place_'),
      );
      final bridge = StagedBridge(v);
      final w = StagedScenarioWorkspace(
        request: request,
        send: bridge.send,
        preferences: SharedPreferences.getInstance,
      );
      await w.generateOutline();
      expect(w.error, isNotNull);
      expect(w.outlineRaw, isNotNull);
      expect(w.outline, isNull);
      await expectLater(w.generateStates(), throwsStateError);
      expect(bridge.modelCalls, 1);
      final next = StagedScenarioWorkspace(
        request: request,
        send: bridge.send,
        preferences: SharedPreferences.getInstance,
      );
      await next.restore();
      expect(next.error, w.error);
      expect(next.outlineRaw, w.outlineRaw);
      expect(next.history, w.history);
      expect(next.outlineAttempted, true);
    },
  );
  test('states mutation rejected and preserved; interrupted pending call never auto repeats', () async {
    final bridge = StagedBridge(fixture());
    final w = StagedScenarioWorkspace(
      request: request,
      send: bridge.send,
      preferences: SharedPreferences.getInstance,
    );
    await w.generateOutline();
    await w.approveOutline();
    bridge.value['commonEvents'][1]['description'] =
        'Changed without permission';
    await w.generateStates();
    expect(w.error, contains('olay durum kaydı'));
    expect(w.states, isNull);
    expect(w.statesRaw, contains('Changed without permission'));
    expect(bridge.modelCalls, 2);
    final copy = StagedScenarioWorkspace(
      request: request,
      send: bridge.send,
      preferences: SharedPreferences.getInstance,
    );
    await copy.restore();
    expect(copy.statesRaw, w.statesRaw);
    await expectLater(copy.generateStates(), throwsStateError);
    copy.pending = 'states';
    await copy.save();
    final interrupted = StagedScenarioWorkspace(
      request: request,
      send: bridge.send,
      preferences: SharedPreferences.getInstance,
    );
    await interrupted.restore();
    expect(interrupted.error, contains('sonucu bilinmiyor'));
    expect(bridge.modelCalls, 2);
  });
}
