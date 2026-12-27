import 'dart:convert';
import 'dart:io';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:neuro_awareness_app/models/scenario_generation_request.dart';
import 'package:neuro_awareness_app/models/scenario_generation_result.dart';
import 'package:neuro_awareness_app/models/scenario_input.dart';
import 'package:neuro_awareness_app/models/scenario_graph.dart';
import 'package:neuro_awareness_app/models/scenario_clip_plan.dart';
import 'package:neuro_awareness_app/models/scenario_workspace_draft.dart';
import 'package:neuro_awareness_app/services/scenario_graph_converter.dart';
import 'package:neuro_awareness_app/services/clip_plan_generation_service.dart';
import 'package:neuro_awareness_app/services/scenario_generation_service.dart';
import 'package:neuro_awareness_app/services/scenario_draft_store.dart';
import 'package:neuro_awareness_app/screens/scenario_graph_import_screen.dart';

class _Store extends ScenarioDraftStore {
  _Store(this.value);
  ScenarioWorkspaceDraft value;
  int saves=0, deletes=0;
  @override Future<ScenarioWorkspaceDraft?> load() async => value;
  @override Future<void> save(ScenarioWorkspaceDraft next) async { saves++; value=next; }
  @override Future<void> delete() async { deletes++; }
}
class _FailedJob implements ScenarioGenerationJob {
  @override Future<String> get response => Future.error(const ScenarioGenerationFailure('Controlled placement error'));
  @override Future<void> cancel() async {}
  @override Future<void> dispose() async {}
}
class _FailPlan implements ClipPlanGenerationService {
  @override ScenarioGenerationJob startPlan(ClipPlanGenerationRequest request) => _FailedJob();
}

void main() {
  final raw=File('../backend/test/fixtures/reported_shared_call_1795342168250066.json').readAsStringSync();
  final narrative=jsonDecode(raw) as Map<String,dynamic>;
  // Controlled request envelope: the phone's full HTTP request was not supplied.
  final request=ScenarioGenerationRequest.fromJson({
    'requestVersion':'3.0','behaviors':[{'behaviorId':'D01','cardVersion':'0.2'}],
    'ageGroup':{'contractVersion':'1.0','id':'24_36'},'sceneContext':'Recorded narrative regression.',
    'production':{'structure':'branched','targetDurationS':150,'maxClipDurationS':8,
      'acceptedDurationRangeS':{'min':120,'max':180}},
  });
  const scenarioId='generated-1795342168250066-1';
  final result=ScenarioGenerationResult(scenarioId:scenarioId,request:request,rawResponse:raw);
  final input=ScenarioInput.fromJsonString(request.prepareInput(raw,scenarioId:scenarioId,edited:false).json);
  final graph=const ScenarioGraphConverter().convert(input);

  test('Exact recorded narrative → normal prepareInput/converter → real backend duration draft and validators', () async {
    expect(input.commonStart,narrative['commonStart']);
    expect(graph.scenarioId,scenarioId);
    expect(graph.scenes.first.description,narrative['commonStart']);
    for(var i=0;i<2;i++) {
      expect(graph.scenes.firstWhere((s)=>s.id=='alternative_${i+1}').description,narrative['alternatives'][i]['continuation']);
      expect(graph.scenes.firstWhere((s)=>s.id=='ending_${i+1}').description,narrative['alternatives'][i]['ending']);
    }
    final outgoing=ClipPlanGenerationRequest(request:request,graph:graph,planId:'generated-reported-converter-check').toJson();
    final process=await Process.start('node',['-e',r'''
const {validatePlanRequest,durationDraftFor,validatePlan}=require('../backend/scenario_clip_generation');
const {loadCard,validateNarrative}=require('../backend/scenario_input_generation');
let text='';process.stdin.setEncoding('utf8');process.stdin.on('data',s=>text+=s);
process.stdin.on('end',async()=>{try{
 const data=JSON.parse(text),input=validatePlanRequest(data.input),card=await loadCard(input.request);
 const narrative=validateNarrative(data.raw,input.request);
 require('node:assert/strict').equal(input.graph.scenes[0].description,narrative.commonStart);
 const draft=durationDraftFor(input,card);
 const plan={schemaVersion:'1.1',planId:input.planId,scenarioId:input.graph.scenarioId,ageGroup:input.request.ageGroup,
  authoringNote:'Controlled fill only; no provider call.',continuityNotes:'Same child and room.',visualSuggestions:'Controlled visual.',
  d01CallTiming:draft.d01CallTiming,durationBudget:draft.durationBudget,
  clips:draft.clips.map(s=>({id:s.id,sceneId:s.sceneId,orderInScene:s.orderInScene,targetDurationS:s.targetDurationS,
   initialState:'Before',plannedAction:'Event '+s.id,finalState:'After',productionPrompt:'Visual '+s.id,voiceoverInstructions:'Separate audio'}))};
 validatePlan(JSON.stringify(plan),input,card);
 process.stdout.write(JSON.stringify({input,draft,plan}));
}catch(e){process.stderr.write(e.message);process.exitCode=1;}});
''']);
    process.stdin.write(jsonEncode({'input':outgoing,'raw':raw}));
    await process.stdin.close();
    final texts=await Future.wait([process.stdout.transform(utf8.decoder).join(),process.stderr.transform(utf8.decoder).join()]);
    expect(await process.exitCode,0,reason:texts[1]);
    final response=jsonDecode(texts[0]) as Map<String,dynamic>;
    expect(response['input'],outgoing);
    final draft=response['draft'] as Map;
    final calls=draft['d01CallTiming'] as List;
    expect(calls.length,1);
    final slot=(draft['clips'] as List).singleWhere((s)=>s['id']==calls.single['clipId']);
    expect(slot['sceneId'],'start');expect(slot['phase'],'shared_call');
    final forkTime=(slot['startS'] as num)+(calls.single['callEndS'] as num);
    expect(forkTime,slot['endS']);
    for(final id in ['alternative_1','alternative_2']) {
      final observation=(draft['clips'] as List).where((s)=>s['sceneId']==id && s['phase']=='response_observation').toList();
      expect(observation.first['startS'],forkTime);expect(observation.last['endS'],forkTime+10);
    }
    final plan=ScenarioClipPlan.fromJson(response['plan']);
    plan.validateAgainst(graph);plan.validateResponseTiming(graph);
    plan.d01ObservationDurations(graph,requireTiming:true);
    expect(plan.validateProduction(graph,request.production).values.every((s)=>(s-150).abs()<1e-8),true);
  });

  final oldFixture=jsonDecode(File('test/fixtures/d01_150_production_revision.json').readAsStringSync()) as Map<String,dynamic>;
  ScenarioWorkspaceDraft oldWorkspace() {
    final oldPlan=ScenarioClipPlan.fromJson(oldFixture['plan']);
    final old=SavedClipWorkspace(graph:ScenarioGraph.fromJsonString(jsonEncode(oldFixture['graph'])),plan:oldPlan,
      request:ScenarioGenerationRequest.fromJson(oldFixture['request']),sourcePlanRaw:oldPlan.toJsonString(),revision:2);
    return ScenarioWorkspaceDraft(inputType:'graph',scenarioJson:'',graphJson:jsonEncode(oldFixture['graph']),ageText:'',
      contextText:old.request.sceneContext,instructionsText:old.request.additionalInstructions ?? '',
      editorRequest:old.request,editorScenarioId:old.graph.scenarioId,savedPlan:old);
  }
  Future<void> tap(WidgetTester tester,String key) async {
    final f=find.byKey(ValueKey(key));await tester.ensureVisible(f);await tester.pumpAndSettle();
    await tester.tap(f);await tester.pumpAndSettle();
  }

  testWidgets('Incoming actual scenario clears stale revision/raw/notices only after confirmation; old disk record survives', (tester) async {
    final previous=oldWorkspace();final disk=previous.toJsonString();final store=_Store(previous);
    await tester.binding.setSurfaceSize(const Size(1100,1000));addTearDown(()=>tester.binding.setSurfaceSize(null));
    await tester.pumpWidget(MaterialApp(home:ScenarioGraphImportScreen(draftStore:store,incomingResult:result,clipPlanService:_FailPlan())));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('clip-plan-revision-label')),findsOneWidget);
    await tap(tester,'scenario-request-clip-plan');
    expect(find.text('Controlled placement error'),findsOneWidget);
    await tap(tester,'scenario-accept-result');await tester.tap(find.text('Taslağı koru'));await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('clip-plan-revision-label')),findsOneWidget);
    expect(store.value.toJsonString(),disk);
    await tap(tester,'scenario-accept-result');await tester.tap(find.text('Aktar'));await tester.pumpAndSettle();
    await tap(tester,'scenario-import-validate');
    expect(find.byKey(const ValueKey('clip-plan-revision-label')),findsNothing);
    expect(find.byKey(const ValueKey('clip-plan-raw-source')),findsNothing);
    expect(find.byKey(const ValueKey('clip-plan-error')),findsNothing);
    expect(find.text('Controlled placement error'),findsNothing);
    expect(find.byKey(const ValueKey('scenario-draft-notice')),findsNothing);
    expect(find.byKey(const ValueKey('scenario-view-clip-plan')),findsNothing);
    final editor=tester.widget<TextField>(find.byKey(const ValueKey('scenario-import-json'))).controller!.text;
    final accepted=ScenarioInput.fromJsonString(editor);
    expect(accepted.scenarioId,scenarioId);expect(accepted.commonStart,narrative['commonStart']);
    expect(store.value.toJsonString(),disk);expect(store.saves,0);expect(store.deletes,0);
  });

  testWidgets('Manual replacement also clears old plan association without saving or deleting old disk data', (tester) async {
    final previous=oldWorkspace();final disk=previous.toJsonString();final store=_Store(previous);
    await tester.binding.setSurfaceSize(const Size(1100,1000));addTearDown(()=>tester.binding.setSurfaceSize(null));
    await tester.pumpWidget(MaterialApp(home:ScenarioGraphImportScreen(draftStore:store)));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('clip-plan-revision-label')),findsOneWidget);
    final field=find.byKey(const ValueKey('scenario-import-json'));await tester.ensureVisible(field);
    await tester.enterText(field,jsonEncode(graph.toJson()));await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pumpAndSettle();await tap(tester,'scenario-import-validate');
    expect(find.byKey(const ValueKey('clip-plan-revision-label')),findsNothing);
    expect(find.byKey(const ValueKey('clip-plan-raw-source')),findsNothing);
    expect(find.byKey(const ValueKey('scenario-view-clip-plan')),findsNothing);
    expect(store.value.toJsonString(),disk);expect(store.saves,0);expect(store.deletes,0);
  });
}
