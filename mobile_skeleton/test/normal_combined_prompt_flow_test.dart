import 'dart:convert';
import 'dart:io';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:neuro_awareness_app/main.dart';
import 'package:neuro_awareness_app/models/scenario_clip_plan.dart';
import 'package:neuro_awareness_app/screens/clip_production_plan_screen.dart';
import 'package:neuro_awareness_app/screens/synthetic_video_studio_screen.dart';
import 'package:neuro_awareness_app/services/http_scenario_generation_service.dart';
import 'support/staged_backend_bridge.dart';
import 'package:neuro_awareness_app/services/scenario_draft_store.dart';
import 'support/fake_graph_playback.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  for (final name in ['structured_actions_shared_call','structured_actions_branch_calls']) {
  final controlledRaw=File('../backend/test/fixtures/$name.json').readAsStringSync();
  final narrative=jsonDecode(controlledRaw) as Map<String,dynamic>;
  final shared=name=='structured_actions_shared_call';
  testWidgets('Normal home structured $name ? validated plan ? combined prompt ? save/reopen; controlled provider', (tester) async {
    SharedPreferences.setMockInitialValues({});
    expect(await const ScenarioDraftStore().load(),isNull);
    await tester.binding.setSurfaceSize(const Size(1200,1200));addTearDown(()=>tester.binding.setSurfaceSize(null));
    final bridge=StagedBridge(narrative);
    final videos=EmptyClipVideoStore();
    final service=HttpScenarioGenerationService(resolveServerUrl:() async=>'http://controlled.local',
      clientFactory:()=>MockClient((sent) async {
        expect(sent.url.path,'/api/generate-scenario-input');
        final body=jsonDecode(sent.body) as Map<String,dynamic>;
        expect(body['request']['production']['acceptedDurationRangeS'],{'min':120,'max':180});
        final reply=await bridge.send(body);
        return http.Response.bytes(utf8.encode(jsonEncode(reply)),reply['httpStatus'] as int,headers:{'content-type':'application/json'});
      }));
    Widget app()=>NeuroAwarenessApp(studio:SyntheticVideoStudioScreen(initialOntologyCode:'D01',initialAgeMonths:30,
      comparisonService:service,clipPlanService:service,playbackVideoStore:videos));
    Future<void> tap(String key) async {
      final f=find.byKey(ValueKey(key));await tester.ensureVisible(f);await tester.pumpAndSettle();
      await tester.tap(f);await tester.pump(const Duration(milliseconds:500));await tester.pumpAndSettle();
    }
    Future<void> studio() async {
      await tester.pumpWidget(app());await tester.pumpAndSettle();
      await tester.tap(find.text('Simülasyon ve Eğitim').last);await tester.pumpAndSettle();
    }
    await studio();await tap('studio-engine-server');
    final goals=find.text('Süre ve klip hedefleri');await tester.ensureVisible(goals);await tester.tap(goals);await tester.pumpAndSettle();
    await tap('scenario-production-goals');
    final picker=find.byType(PopupMenuButton<int>).first;await tester.ensureVisible(picker);await tester.tap(picker);await tester.pumpAndSettle();
    await tester.tap(find.text('150 saniye').last);await tester.pumpAndSettle();
    final context=find.byKey(const ValueKey('scenario-request-context'));await tester.ensureVisible(context);
    await tester.enterText(context,'Deniz evde ahşap bloklarla oynar; anne arka sağdadır.');
    await tester.testTextInput.receiveAction(TextInputAction.done);await tester.pumpAndSettle();
    await tap('studio-generate-scenario');
    expect(bridge.modelCalls,0);
    Future<void> press(String text) async {
      if(find.text(text).evaluate().isEmpty) {
        await tester.scrollUntilVisible(find.text(text),400,scrollable:find.byType(Scrollable).first,maxScrolls:50);await tester.pumpAndSettle();
      }
      expect(find.text(text),findsWidgets,reason:tester.widgetList<Text>(find.byType(Text)).map((t)=>t.data).join('\n'));
      final f=find.text(text).last;await tester.ensureVisible(f);await tester.pumpAndSettle();await tester.tap(f);await tester.pumpAndSettle();
    }
    // Labels are taken from the actual stage screen below.
    await press('Olayları ve bütçeyi üret');expect(bridge.modelCalls,1);
    Future<void> reopen() async {
      await tester.pumpWidget(const SizedBox.shrink());await tester.pumpAndSettle();await studio();
      await press('Aşamalı çalışmaya devam et');
    }
    await reopen();expect(bridge.modelCalls,1);
    await press('Olayları inceledim; devam et');await press('Durumları ve geçişleri üret');expect(bridge.modelCalls,2);
    await reopen();expect(bridge.modelCalls,2);
    await press('Durumları inceledim; planı aç');await press('Klip planını kodla hazırla');
    await press('Planı ve birleşik promptları aç');
    final screen=tester.widget<ClipProductionPlanScreen>(find.byType(ClipProductionPlanScreen));
    final data=screen.providedPlan!,plan=data.plan;
    expect(data.graph.eventPaths().length,2);expect(data.graph.scenes.length,shared?32:34);
    plan.validateResponseTiming(data.graph);expect(plan.clips.every((c)=>c.targetDurationS<=8),true);
    for(final path in data.graph.eventPaths()) {
      expect(plan.clips.where((c)=>path.contains(c.sceneId)).fold<double>(0,(sum,c)=>sum+c.targetDurationS),150);
    }
    final changed=jsonDecode(jsonEncode(plan.toJson())) as Map<String,dynamic>;
    changed['d01CallTiming'][0]['callEndS']-=0.5;
    expect(()=>ScenarioClipPlan.fromJson(changed).validateResponseTiming(data.graph),throwsFormatException);
    String? clipboard;
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform,(call) async {
      if(call.method=='Clipboard.setData')clipboard=(call.arguments as Map)['text'] as String;return null;
    });
    addTearDown(()=>tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform,null));
    final call=plan.clips.singleWhere((c)=>c.id==plan.d01CallTiming!.first.clipId);
    await tap('clip-missing-mapping:${call.id}');await tap('copy-clip-combined:${call.id}');
    expect(clipboard,plan.combinedPromptFor(call));expect('"Deniz"'.allMatches(clipboard!).length,1);
    await tap('copy-clip-voiceover:${call.id}');expect(clipboard,call.voiceoverInstructions);
    await tap('copy-clip-prompt:${call.id}');expect(clipboard,plan.visualPromptFor(call));
    await press('Kapat');
    final silent=plan.clips.first;
    await tap('clip-missing-mapping:${silent.id}');await tap('copy-clip-combined:${silent.id}');
    expect(clipboard,contains(silent.voiceoverInstructions!));expect(clipboard,isNot(contains('"Deniz"')));await press('Kapat');
    expect(bridge.modelCalls,2);expect(bridge.stages,['outline','states','plan']);
    expect(screen.sourceContext!['outlineRaw'],isA<String>());expect(screen.sourceContext!['statesRaw'],isA<String>());
    await reopen();await press('Planı ve birleşik promptları aç');
    final reopened=tester.widget<ClipProductionPlanScreen>(find.byType(ClipProductionPlanScreen));
    expect(reopened.providedPlan!.plan.toJson(),plan.toJson());expect(reopened.providedPlan!.graph.toJson(),data.graph.toJson());
    expect(bridge.modelCalls,2);expect(bridge.stages,['outline','states','plan']);
  });
  }
}
