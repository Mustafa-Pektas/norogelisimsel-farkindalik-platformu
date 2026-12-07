import 'dart:convert';
import 'dart:io';
import 'package:flutter_test/flutter_test.dart';
import 'package:neuro_awareness_app/models/scenario_generation_request.dart';
import 'package:neuro_awareness_app/models/scenario_input.dart';
import 'package:neuro_awareness_app/models/scenario_graph.dart';
import 'package:neuro_awareness_app/models/scenario_action_contract.dart' as actions;
import 'package:neuro_awareness_app/services/scenario_graph_converter.dart';

void main() {
  test('real rejected initial ledger reports every missing fact without mutation',() {
    final rejected=jsonDecode(File('../backend/test/fixtures/rejected_action_v2_initial_state.json').readAsStringSync()) as Map<String,dynamic>;
    final continuity=rejected['continuity'],before=jsonEncode(continuity);
    expect(()=>actions.validateActionGraph({'continuity':continuity,'scenes':[]},[]),
      throwsA(isA<FormatException>().having((e)=>e.message,'all missing facts',
        'Action contract: initialState missing required facts: ${(rejected['expectedMissingFacts'] as List).join(', ')}. Supply explicit facts; status/appearance/narrative do not replace location, posture or gazeTarget.')));
    expect(jsonEncode(continuity),before);
  });
  final request=ScenarioGenerationRequest.fromJson({'requestVersion':'3.0',
    'behaviors':[{'behaviorId':'D01','cardVersion':'0.2'}],'ageGroup':{'contractVersion':'1.0','id':'24_36'},
    'sceneContext':'Controlled structured action regression.','eventStructureVersion':'2.0',
    'production':{'structure':'branched','targetDurationS':150,'maxClipDurationS':8}});
  Map<String,dynamic> fixture()=>jsonDecode(File('../backend/test/fixtures/structured_actions_shared_call.json').readAsStringSync()) as Map<String,dynamic>;
  test('related child/object effects accepted; contradictory from, duplicate property, duration and merge rejected',(){
    Map<String,dynamic> value(){final v=fixture();v['continuity']['initialState'].add({'entityId':'block_1','property':'heldBy','value':'none'});
      final e=v['commonEvents'][1];e['id']='pickup';e['production']['subjects']=['child','block_1'];
      e['production']['preconditions']=[{'entityId':'child','property':'gazeTarget','value':'work_area'},{'entityId':'block_1','property':'heldBy','value':'none'}];
      e['production']['effects']=[{'entityId':'child','property':'gazeTarget','from':'work_area','to':'block_1'},{'entityId':'block_1','property':'heldBy','from':'none','to':'child'}];
      return {'continuity':v['continuity'],'scenes':[e]};}
    final g=value(),ledger=actions.validateActionGraph(g,[['pickup']]);expect(ledger['pickup']!.after['block_1.heldBy'],'child');expect(ledger['pickup']!.after['child.gazeTarget'],'block_1');
    for(final mutate in <void Function(Map<String,dynamic>)>[
      (g)=>g['scenes'][0]['production']['effects'][1]['from']='mother',
      (g)=>g['scenes'][0]['production']['effects'].add({'entityId':'block_1','property':'heldBy','from':'none','to':'mother'}),
      (g)=>g['scenes'][0]['production']['maxDurationS']=9,
      (g)=>g['scenes'][0]['production']['preconditions'][0]['value']='mother',
    ]){final bad=value();mutate(bad);expect(()=>actions.validateActionGraph(bad,[['pickup']]),throwsFormatException);}
    final merged=value(),hold=jsonDecode(jsonEncode(merged['scenes'][0]));hold['id']='merge';hold['eventPhase']='closure';hold['production']={...hold['production'] as Map,'actionKind':'hold','minDurationS':1,'preferredDurationS':1,'maxDurationS':1,'preconditions':[],'effects':[]};
    merged['scenes'].add(hold);expect(()=>actions.validateActionGraph(merged,[['pickup','merge'],['merge']]),throwsFormatException);
  });
  ScenarioGraph graph(Map<String,dynamic> value)=>const ScenarioGraphConverter().convert(
    ScenarioInput.fromJsonString(request.prepareInput(jsonEncode(value),scenarioId:'controlled-action',edited:false).json));
  test('preparation change is independent of phase; static and call effects still fail',() {
    final v=fixture(),setup=v['commonEvents'][0];
    setup['production']['actionKind']='change';
    setup['production']['subjects']=['child','block_18'];
    setup['production']['effects']=[{'entityId':'block_18','property':'location','from':'tray','to':'staging_area'}];
    expect(graph(v).scenes.first.eventPhase,'preparation');
    for(final kind in ['establish','hold','name_call']) {
      final bad=fixture();final e=kind=='name_call'?(bad['commonEvents'] as List).last:bad['commonEvents'][0];
      e['production']['actionKind']=kind;
      e['production']['effects']=[{'entityId':'child','property':'posture','from':'sitting','to':'standing'}];
      expect(()=>graph(bad),throwsFormatException);
    }
  });
  test('normal source conversion retains bounded actions, immutable state metadata and shared call through JSON',() {
    final source=fixture(),before=jsonEncode(source),g=graph(source);
    expect(g.eventStructureVersion,'2.0');expect(g.scenes.length,32);expect(g.eventPaths().length,2);
    expect(g.scenes.where((s)=>s.eventPhase=='name_call'),hasLength(1));
    expect(ScenarioGraph.fromJsonString(g.toJsonString()).toJson(),g.toJson());
    expect(jsonEncode(source),before);
    expect(()=>g.scenes.first.production!['subjects'].add('new'),throwsUnsupportedError);
  });
  test('unearned fallen state and incompatible posture at a later event are rejected',() {
    for(final property in ['status','posture']) {
      final v=fixture(),closing=v['alternatives'][1]['events'].last;
      closing['production']['preconditions'].add({'entityId':property=='status'?'block_16':'mother','property':property,'value':property=='status'?'fallen':'sitting'});
      expect(()=>graph(v),throwsFormatException);
    }
  });
  test('static padding, uncaused effects and extra adult speech cannot enter normal graph',() {
    for(final mutate in <void Function(Map<String,dynamic>)>[
      (v)=>v['commonEvents'][0]['production']['maxDurationS']=67,
      (v)=>v['commonEvents'][1]['production']['effects'][0]['from']='fallen',
      (v)=>v['commonEvents'][1]['production']['audio']={'kind':'speech','speakerId':'mother','text':'Again'},
    ]) {final v=fixture();mutate(v);expect(()=>graph(v),throwsFormatException);}
  });
}
