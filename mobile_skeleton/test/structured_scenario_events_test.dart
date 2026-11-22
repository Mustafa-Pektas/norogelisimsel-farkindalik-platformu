import 'dart:convert';
import 'dart:io';
import 'package:flutter_test/flutter_test.dart';
import 'package:neuro_awareness_app/models/scenario_generation_request.dart';
import 'package:neuro_awareness_app/models/scenario_age_group.dart';
import 'package:neuro_awareness_app/models/scenario_graph.dart';
import 'package:neuro_awareness_app/models/scenario_input.dart';
import 'package:neuro_awareness_app/services/scenario_graph_converter.dart';

void main() {
  ScenarioGenerationRequest request({bool events=true}) => ScenarioGenerationRequest(
    behaviorId:'D01',cardVersion:'0.2',ageGroup:ScenarioAgeGroup.months24To36,
    sceneContext:'Controlled fixture',eventStructureVersion:events?'1.0':null);
  Map<String,dynamic> fixture(String name) => jsonDecode(File('../backend/test/fixtures/$name.json').readAsStringSync()) as Map<String,dynamic>;
  ScenarioGraph convert(Map<String,dynamic> value,{bool events=true}) => const ScenarioGraphConverter().convert(
    ScenarioInput.fromJsonString(request(events:events).prepareInput(jsonEncode(value),scenarioId:'controlled',edited:false).json));

  test('Legacy prose stays five nodes; structured events preserve variable nodes, links and shared closure',() {
    final old=convert(fixture('reported_shared_call_1795342168250066'),events:false);
    expect(old.scenes.length,5);expect(old.transitions.length,4);
    for(final name in ['structured_events_shared_call','structured_events_branch_calls']) {
      final raw=fixture(name),g=convert(raw),shared=name.endsWith('shared_call');
      expect(g.scenes.length,shared?10:13);expect(g.transitions.length,shared?9:14);
      expect(g.eventPaths().length,shared?2:3);
      expect(g.scenes.where((s)=>s.eventPhase=='name_call').length,shared?1:3);
      expect(g.scenes.map((s)=>s.description),[
        ...raw['commonEvents'].map((e)=>e['description']),
        for(final a in raw['alternatives']) ...a['events'].map((e)=>e['description']),
        ...raw['closingEvents'].map((e)=>e['description']),
      ]);
      expect(ScenarioGraph.fromJsonString(g.toJsonString()).toJson(),g.toJson());
      expect(ScenarioGenerationRequest.fromJson(request().toJson()).toJson(),request().toJson());
      if(!shared) {
        expect(g.endSceneIds,['shared_close']);
        expect(g.transitions.where((e)=>e.toSceneId=='shared_close'),hasLength(3));
      }
    }
  });
  test('Missing events never fall back to narrative splitting; conflicting IDs and chronology fail',() {
    expect(()=>convert(fixture('reported_shared_call_1795342168250066')),throwsFormatException);
    for(final mutate in <void Function(Map<String,dynamic>)>[
      (v)=>v.remove('commonEvents'),
      (v)=>v['commonEvents'][0]['eventPhase']='unknown',
      (v)=>v['commonEvents'][1]['id']=v['commonEvents'][0]['id'],
      (v)=>v['alternatives'][0]['events'][0]['eventPhase']='name_call',
      (v)=>v['alternatives'][0]['events'][0]['eventPhase']='continuation',
      (v)=>v['commonEvents'][0]['eventPhase']='name_call',
    ]) {
      final value=fixture('structured_events_shared_call');mutate(value);
      expect(()=>convert(value),throwsFormatException);
    }
    expect(()=>convert(fixture('structured_events_shared_call'),events:false),throwsFormatException);
  });
}
