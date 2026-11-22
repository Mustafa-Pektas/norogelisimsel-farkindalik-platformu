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
import 'package:neuro_awareness_app/services/scenario_draft_store.dart';
import 'support/fake_graph_playback.dart';

// Actual backend request/card/draft/plan validation. Only the provider boundary is
// controlled. Its phase-aware text is a technical fixture, not a real accepted plan.
const _controlledHandler=r'''
const {EventEmitter}=require('node:events');
const {createScenarioInputHandler}=require('../backend/scenario_input_generation');
const data=JSON.parse(require('node:fs').readFileSync(process.argv[1],'utf8'));
class Response extends EventEmitter {status(n){this.statusCode=n;return this;} json(b){this.body=b;}}
(async()=>{
 let controlledCalls=0;
 const response=new Response();
 const handler=createScenarioInputHandler({clipPlan:data.plan,modelName:'controlled-no-provider',
  generate:async(_model,prompts)=>{
   controlledCalls++;
   if(!data.plan) return data.raw;
   const input=JSON.parse(prompts.user),draft=input.durationDraft;
   if(!draft) throw Error('Normal UI must request a duration draft; no replacement plan supplied.');
   const calls=new Map(draft.d01CallTiming.map(c=>[c.clipId,c.callEndS]));
   return JSON.stringify({schemaVersion:'1.1',planId:input.planId,scenarioId:input.graph.scenarioId,
    ageGroup:input.request.ageGroup,authoringNote:'Controlled content filler; not a provider result.',
    continuityNotes:draft.continuityNotes||'Controlled continuity.',
    visualSuggestions:draft.visualSuggestions||'Controlled visuals.',
    d01CallTiming:draft.d01CallTiming,durationBudget:draft.durationBudget,
    clips:draft.clips.map(s=>({id:s.id,sceneId:s.sceneId,orderInScene:s.orderInScene,targetDurationS:s.targetDurationS,
      initialState:'Controlled initial state '+s.id,
      plannedAction:calls.has(s.id)?'Tek planlı isim çağrısının görsel hareketi.':'Controlled distinct visual event '+s.id,
      finalState:'Controlled final state '+s.id,productionPrompt:'Controlled visuals '+s.id,
      voiceoverInstructions:calls.has(s.id)?'0–'+calls.get(s.id)+' sn: yetiskin bir kez “'+data.name+'” der; çağrı tam '+calls.get(s.id)+' sn işaretinde biter. Sonrasında sessizlik.':'Sessizlik; konuşma, anlatıcı, müzik veya ses efekti yok.',...(s.content||{})}))});
  }});
 await handler({body:data.body},response);
 process.stdout.write(JSON.stringify({status:response.statusCode||200,body:response.body,controlledCalls}));
})().catch(e=>{process.stderr.write(e.message);process.exitCode=1;});
''';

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
    final paths=<String>[],planBodies=<Map<String,dynamic>>[];
    String? originalPlanRaw;
    var controlledCalls=0;
    final videos=EmptyClipVideoStore();
    final service=HttpScenarioGenerationService(resolveServerUrl:() async=>'http://controlled.local',
      clientFactory:()=>MockClient((sent) async {
        paths.add(sent.url.path);
        final body=jsonDecode(sent.body) as Map<String,dynamic>;
        final isPlan=sent.url.path=='/api/generate-clip-plan';
        expect(sent.url.path,isIn(['/api/generate-scenario-input','/api/generate-clip-plan']));
        if(isPlan) {
          planBodies.add(body);
          expect(body['request']['eventStructureVersion'],'2.0');
          expect(body['graph']['scenes'][0]['description'],narrative['commonEvents'][0]['description']);
          expect(body['request']['production']['targetDurationS'],150);
          final expected=[...narrative['commonEvents'] as List,
            for(final a in narrative['alternatives'] as List) ...a['events'] as List,
            ...narrative['closingEvents'] as List];
          expect((body['graph']['scenes'] as List).map((s)=>s['id']).toList(),expected.map((s)=>s['id']).toList());
        }
        // Keep the full controlled endpoint payload off Windows' command-line limit.
        final temp=Directory.systemTemp.createTempSync('action-contract-');
        final payload=File('${temp.path}/request.json')..writeAsStringSync(jsonEncode({'plan':isPlan,'body':body,'raw':controlledRaw,'name':'Deniz'}));
        late ProcessResult result;
        try { result=Process.runSync('node',['-e',_controlledHandler,payload.path],stdoutEncoding:utf8,stderrEncoding:utf8); }
        finally { payload.deleteSync();temp.deleteSync(); }
        expect(result.exitCode,0,reason:result.stderr as String);
        final answer=jsonDecode(result.stdout as String) as Map<String,dynamic>;
        expect(answer['status'],200,reason:answer['body'].toString());
        controlledCalls+=answer['controlledCalls'] as int;
        if(isPlan) originalPlanRaw=answer['body']['rawResponse'] as String;
        return http.Response.bytes(utf8.encode(jsonEncode(answer['body'])),answer['status'] as int,
          headers:{'content-type':'application/json; charset=utf-8'});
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
    expect(find.byKey(const ValueKey('studio-continue-result')),findsOneWidget,
      reason:tester.widgetList<Text>(find.byType(Text)).map((t)=>t.data).join('\n'));
    await tap('studio-continue-result');await tap('scenario-accept-result');
    await tap('scenario-import-validate');await tap('scenario-plan-weekly-range');
    await tap('scenario-request-clip-plan');await tap('scenario-view-clip-plan');
    final screen=tester.widget<ClipProductionPlanScreen>(find.byType(ClipProductionPlanScreen));
    final data=screen.providedPlan!,plan=data.plan;
    final raw=originalPlanRaw!;
    expect(screen.rawPlanJson,raw);expect(plan.d01CallTiming!.length,shared?1:2);
    expect(data.graph.eventPaths().length,2);
    expect(data.graph.scenes.length,shared?32:34);
    expect(data.graph.scenes.first.eventPhase,'preparation');
    expect(data.graph.scenes.first.production!['actionKind'],shared?'establish':'change');
    plan.validateResponseTiming(data.graph);
    final changed=jsonDecode(jsonEncode(plan.toJson())) as Map<String,dynamic>;
    changed['d01CallTiming'][0]['callEndS']-=0.5;
    expect(()=>ScenarioClipPlan.fromJson(changed).validateResponseTiming(data.graph),throwsFormatException);
    final short=jsonDecode(jsonEncode(plan.toJson())) as Map<String,dynamic>;
    final observationIds=data.graph.scenes.where((s)=>s.eventPhase=='response_observation').map((s)=>s.id).toSet();
    (short['clips'] as List).firstWhere((c)=>observationIds.contains(c['sceneId']))['targetDurationS']-=1;
    expect(()=>ScenarioClipPlan.fromJson(short).validateResponseTiming(data.graph),throwsFormatException);
    expect(plan.validateProduction(data.graph,(await const ScenarioDraftStore().load())!.savedPlan!.request.production).values
      .every((s)=>(s-150).abs()<1e-8),true);
    String? clipboard;
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform,(call) async {
      if(call.method=='Clipboard.setData') clipboard=(call.arguments as Map)['text'] as String;
      return null;
    });
    addTearDown(()=>tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform,null));
    final call=plan.clips.singleWhere((c)=>c.id==plan.d01CallTiming!.first.clipId);
    await tap('clip-missing-mapping:${call.id}');await tap('copy-clip-combined:${call.id}');
    expect(clipboard,plan.combinedPromptFor(call));expect(('"Deniz"').allMatches(clipboard!).length,1);
    expect(clipboard,contains('tam 2.0 sn işaretinde bitir'));
    await tap('copy-clip-voiceover:${call.id}');expect(clipboard,call.voiceoverInstructions);
    await tap('copy-clip-prompt:${call.id}');expect(clipboard,plan.visualPromptFor(call));
    await tester.tap(find.text('Kapat').last);await tester.pumpAndSettle();
    for(final silent in [plan.clips.first,plan.clipsForScene('orient').first]) {
      await tap('clip-missing-mapping:${silent.id}');await tap('copy-clip-combined:${silent.id}');
      expect(clipboard,plan.combinedPromptFor(silent));expect(clipboard,contains(silent.voiceoverInstructions!));
      expect(clipboard,isNot(contains('"Deniz"')));expect(clipboard,contains('yeni D01 isim çağrısı planlanmadı'));
      await tester.tap(find.text('Kapat').last);await tester.pumpAndSettle();
    }
    await tap('export-plan-prompts');expect(('"Deniz"').allMatches(clipboard!).length,shared?1:2);
    await tap('export-plan-json');expect(clipboard,raw);
    final saved=(await const ScenarioDraftStore().load())!;
    expect(saved.savedPlan!.sourcePlanRaw,raw);expect(saved.generationRaw,controlledRaw);
    expect(paths,['/api/generate-scenario-input','/api/generate-clip-plan']);expect(controlledCalls,2);
    expect(planBodies.length,1);
    await tester.pumpWidget(const SizedBox.shrink());await tester.pumpAndSettle();
    await studio();await tap('open-scenario-content');await tap('scenario-view-clip-plan');
    final reopened=tester.widget<ClipProductionPlanScreen>(find.byType(ClipProductionPlanScreen));
    expect(reopened.providedPlan!.plan.toJson(),plan.toJson());
    expect(reopened.providedPlan!.graph.toJson(),data.graph.toJson());
    reopened.providedPlan!.plan.validateResponseTiming(reopened.providedPlan!.graph);
    expect(reopened.sourceContext!['sourcePlanRaw'],raw);
    await tap('clip-missing-mapping:${call.id}');await tap('copy-clip-combined:${call.id}');
    expect(clipboard,plan.combinedPromptFor(call));expect(paths.length,2);
  });
  }
}

