import 'dart:convert';
import 'dart:io';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:neuro_awareness_app/models/scenario_generation_request.dart';
import 'package:neuro_awareness_app/models/scenario_age_group.dart';
import 'package:neuro_awareness_app/models/scenario_workspace_draft.dart';
import 'package:neuro_awareness_app/screens/scenario_graph_import_screen.dart';
import 'package:neuro_awareness_app/services/scenario_draft_store.dart';
import 'package:neuro_awareness_app/services/clip_plan_generation_service.dart';
import 'package:neuro_awareness_app/services/scenario_generation_service.dart';

class _FailedJob implements ScenarioGenerationJob {
  @override
  Future<String> get response async => throw const ScenarioGenerationFailure('Controlled failure; no provider call.');
  @override
  Future<void> cancel() async {}
  @override
  Future<void> dispose() async {}
}
class _Capture implements ClipPlanGenerationService {
  ClipPlanGenerationRequest? captured;
  @override
  ScenarioGenerationJob startPlan(ClipPlanGenerationRequest request) {
    captured=request;return _FailedJob();
  }
}
void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  final raw=File('../backend/test/fixtures/structured_events_shared_call.json').readAsStringSync();
  ScenarioWorkspaceDraft initial(int target,int limit,{bool ranged=false}) {
    final request=ScenarioGenerationRequest(behaviorId:'D01',cardVersion:'0.2',
      ageGroup:ScenarioAgeGroup.months24To36,sceneContext:'Controlled persistence regression.',eventStructureVersion:'1.0',
      production:ScenarioProductionSettings(structure:'branched',targetDurationS:target,maxClipDurationS:limit,
        acceptedDurationMinS:ranged?120:null,acceptedDurationMaxS:ranged?180:null));
    return ScenarioWorkspaceDraft(inputType:'scenario',scenarioJson:request.prepareInput(raw,scenarioId:'controlled-settings',edited:false).json,
      graphJson:'',ageText:'',contextText:request.sceneContext,instructionsText:'',behaviorId:'D01',cardVersion:'0.2',
      generationRaw:raw,responseRequest:request,responseScenarioId:'controlled-settings',
      editorRequest:request,editorScenarioId:'controlled-settings');
  }
  Future<void> tap(WidgetTester t,String key) async {
    final f=find.byKey(ValueKey(key));await t.ensureVisible(f);await t.pumpAndSettle();
    await t.tap(f);await t.pumpAndSettle();
  }
  for(final setup in [(150,8,true),(210,6,true),(210,6,false)]) {
    testWidgets('No plan: ${setup.$1}/${setup.$2}, weekly=${setup.$3} survives save, reopen and failed request', (t) async {
      SharedPreferences.setMockInitialValues({});
      await t.binding.setSurfaceSize(const Size(1100,1000));addTearDown(()=>t.binding.setSurfaceSize(null));
      const store=ScenarioDraftStore();final original=initial(setup.$1,setup.$2);await store.save(original);
      final service=_Capture();
      Future<void> mount() async {
        await t.pumpWidget(MaterialApp(home:ScenarioGraphImportScreen(initialScenarioContent:true,draftStore:store,clipPlanService:service)));
        await t.pumpAndSettle();await tap(t,'scenario-import-validate');
      }
      await mount();
      if(setup.$3) await tap(t,'scenario-plan-weekly-range');
      await tap(t,'scenario-draft-save');
      final saved=(await store.load())!;
      expect(saved.savedPlan,isNull);expect(saved.acceptWeeklyRange,setup.$3);
      expect(saved.editorRequest!.toJson(),original.editorRequest!.toJson());
      expect(saved.generationRaw,raw);expect(saved.scenarioJson,original.scenarioJson);
      await t.pumpWidget(const SizedBox.shrink());await t.pumpAndSettle();await mount();
      expect(t.widget<CheckboxListTile>(find.byKey(const ValueKey('scenario-plan-weekly-range'))).value,setup.$3);
      final label=t.widget<Text>(find.byKey(const ValueKey('scenario-plan-request-settings'))).data!;
      expect(label,contains('Hedef: ${setup.$3?150:setup.$1} sn'));
      if(setup.$3) expect(label,contains('120-180 sn'));
      await tap(t,'scenario-request-clip-plan');
      final production=service.captured!.request.production!;
      expect(production.targetDurationS,setup.$3?150:setup.$1);expect(production.maxClipDurationS,setup.$2);
      expect(production.acceptedDurationMinS,setup.$3?120:null);
      expect(production.acceptedDurationMaxS,setup.$3?180:null);
      await tap(t,'scenario-draft-save');
      await t.pumpWidget(const SizedBox.shrink());await t.pumpAndSettle();await mount();
      expect(t.widget<CheckboxListTile>(find.byKey(const ValueKey('scenario-plan-weekly-range'))).value,setup.$3);
      expect((await store.load())!.generationRaw,raw);expect((await store.load())!.savedPlan,isNull);
    });
  }
  testWidgets('Historical no-plan range comes from original request when new field is absent', (t) async {
    SharedPreferences.setMockInitialValues({});
    final old=initial(150,8,ranged:true);
    expect(jsonDecode(old.toJsonString()).containsKey('acceptWeeklyRange'),false);
    await const ScenarioDraftStore().save(old);
    await t.pumpWidget(MaterialApp(home:ScenarioGraphImportScreen(initialScenarioContent:true)));
    await t.pumpAndSettle();await tap(t,'scenario-import-validate');
    expect(t.widget<CheckboxListTile>(find.byKey(const ValueKey('scenario-plan-weekly-range'))).value,true);
    for(final invalid in ['true',0,null]) {
      final value=jsonDecode(old.toJsonString()) as Map<String,dynamic>;value['acceptWeeklyRange']=invalid;
      expect(()=>ScenarioWorkspaceDraft.fromJsonString(jsonEncode(value)),throwsFormatException);
    }
  });
}
