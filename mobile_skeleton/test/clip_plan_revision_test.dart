import 'dart:convert';
import 'dart:io';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:neuro_awareness_app/models/scenario_clip_plan.dart';
import 'package:neuro_awareness_app/models/scenario_graph.dart';
import 'package:neuro_awareness_app/models/scenario_generation_request.dart';
import 'package:neuro_awareness_app/models/scenario_workspace_draft.dart';
import 'package:neuro_awareness_app/models/video_catalog.dart';
import 'package:neuro_awareness_app/services/catalog_video_matching_service.dart';
import 'package:neuro_awareness_app/services/clip_video_store.dart';
import 'package:neuro_awareness_app/services/scenario_draft_store.dart';
import 'support/catalog_fixtures.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  final fixture = jsonDecode(File('test/fixtures/d01_150_production_revision.json').readAsStringSync()) as Map<String,dynamic>;
  final graph = ScenarioGraph.fromJsonString(jsonEncode(fixture['graph']));
  final request = ScenarioGenerationRequest.fromJson(fixture['request']);
  final raw = ' \n${jsonEncode(fixture['plan'])}\n'; // Curated fixture, not the real raw recording.
  SavedClipWorkspace source() => SavedClipWorkspace(graph:graph,request:request,
    plan:ScenarioClipPlan.fromJsonString(raw),sourcePlanRaw:raw);

  test('Text revision preserves raw source, schedule and provenance across actual serialization', () async {
    final content = jsonDecode(raw) as Map<String,dynamic>;
    content['continuityNotes'] = '${content['continuityNotes']} Sabit beyaz perde.';
    final edited = source().editProduction(jsonEncode(content));
    expect(edited.revision,1);
    expect(edited.sourcePlanRaw,raw);
    expect(edited.plan.planId,source().plan.planId);
    SharedPreferences.setMockInitialValues({'team-key':'preserve'});
    await const ScenarioDraftStore().save(ScenarioWorkspaceDraft(inputType:'graph',scenarioJson:'',
      graphJson:jsonEncode(fixture['graph']),ageText:'',contextText:request.sceneContext,
      instructionsText:request.additionalInstructions ?? '',editorRequest:request,
      editorScenarioId:graph.scenarioId,savedPlan:edited));
    final loaded=(await const ScenarioDraftStore().load())!.savedPlan!;
    expect(loaded.sourcePlanRaw,raw);
    expect(loaded.plan.toJson(),edited.plan.toJson());
    expect(loaded.revision,1);
    expect((await SharedPreferences.getInstance()).getString('team-key'),'preserve');
    expect(loaded.editProduction(loaded.plan.toJsonString()).revision,2);
  });

  test('IDs, age, order, lengths, call and extra stimulus timing cannot be edited', () {
    for(final mutate in <void Function(Map<String,dynamic>)>[
      (p)=>p['planId']='generated-other', (p)=>p['scenarioId']='other',
      (p)=>(p['ageGroup'] as Map)['id']='18_24',
      (p)=>p['clips'][0]['id']='other', (p)=>p['clips'][0]['sceneId']='ending_1',
      (p)=>p['clips'][0]['orderInScene']=2, (p)=>p['clips'][0]['targetDurationS']=7,
      (p)=>p['clips'].removeLast(), (p)=>p['d01CallTiming'][0]['callEndS']=3,
      (p)=>p['clips'][9]['extraStimulusStartS']=0,
    ]) {
      final content = jsonDecode(raw) as Map<String,dynamic>; mutate(content);
      expect(()=>source().editProduction(jsonEncode(content)),throwsFormatException);
      expect(source().sourcePlanRaw,raw);
    }
    expect(()=>SavedClipWorkspace(graph:graph,plan:source().plan,request:request,revision:1),throwsFormatException);
    expect(()=>SavedClipWorkspace(graph:graph,plan:source().plan,request:request).editProduction(raw),throwsFormatException);
    final changed=jsonDecode(raw) as Map<String,dynamic>;
    changed['continuityNotes']='Değişen metin';
    expect(()=>SavedClipWorkspace(graph:graph,plan:ScenarioClipPlan.fromJson(changed),request:request,
      sourcePlanRaw:raw),throwsFormatException);
  });

  test('Edited fixture keeps both 150s/21 paths, 10s response phase and concrete return transition', () {
    final s=source();
    for(final duration in s.plan.validateProduction(graph,request.production).values) { expect(duration,closeTo(150,1e-8)); }
    s.plan.validateResponseTiming(graph);
    expect(s.plan.clips.length,33);
    expect(s.plan.clipsForScene('start').length,9);
    expect(s.plan.clipsForScene('ending_1').length,10);
    expect(s.plan.clipsForScene('ending_1').first.initialState,contains('annesine dönüktür'));
    expect(s.plan.clipsForScene('ending_1').first.plannedAction,contains('geri çevirir'));
    expect(s.plan.clips.every((c)=>c.extraStimulusStartS==null),isTrue);
  });

  test('Long plan never pads short catalog; existing manual mapping survives with 32 explicit issues', () async {
    final directory=await Directory.systemTemp.createTemp('long-plan-match-');
    addTearDown(()=>directory.delete(recursive:true));
    final s=source(),bundle=CatalogFixtureBundle();
    final catalog=VideoCatalog.fromJsonString(File(VideoCatalog.assetPath).readAsStringSync());
    const matcher=CatalogVideoMatchingService();
    expect(matcher.resolve(graph,s.plan,catalog),isEmpty);
    // Even exact catalog category labels cannot make 12-slot branches fit 2 videos.
    final labeled=graph.toJson();
    for(final scene in labeled['scenes'] as List) {
      if(scene['id']=='alternative_1') scene['title']='Tipik';
      if(scene['id']=='alternative_2') scene['title']='Atipik';
    }
    for(final edge in labeled['transitions'] as List) {
      if(edge['fromSceneId']=='start') edge['label']=edge['toSceneId']=='alternative_1'?'Tipik':'Atipik';
    }
    expect(matcher.resolve(ScenarioGraph.fromJsonString(jsonEncode(labeled)),s.plan,catalog),isEmpty);
    final store=ClipVideoStore(documentsDirectory:() async=>directory);
    // A deliberate existing mapping is not interpreted as real video acceptance.
    final attached=await store.attachBytes(planId:s.plan.planId,clipId:s.plan.clips.first.id,
      bytes:File('assets/videos/d01_name_turning/20261024200833.mp4').readAsBytesSync(),fileName:'manual.mp4');
    final report=await matcher.match(graph:graph,plan:s.plan,catalog:catalog,bundle:bundle,store:store);
    expect(report.matched,0);expect(report.preserved,1);expect(report.issues.length,32);
    expect((await store.loadPlan(s.plan.planId)).values.single.relativePath,attached.binding.relativePath);
    expect(bundle.reads,isEmpty);
  });
}
