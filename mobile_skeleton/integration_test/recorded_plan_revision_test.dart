import 'dart:convert';
import 'dart:io';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';
import 'package:path_provider/path_provider.dart';
import 'package:neuro_awareness_app/main.dart';
import 'package:neuro_awareness_app/models/scenario_clip_plan.dart';
import 'package:neuro_awareness_app/models/scenario_workspace_draft.dart';
import 'package:neuro_awareness_app/screens/clip_production_plan_screen.dart';
import 'package:neuro_awareness_app/services/clip_video_store.dart';
import 'package:neuro_awareness_app/services/scenario_draft_store.dart';

// Recording is supplied only to this debug test's Android document directory.
// No raw recording is committed, bundled into release, or fetched from a provider.
void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();
  const resume=bool.fromEnvironment('D01_REVISION_RESUME');
  testWidgets('Recorded actual D01 plan: normal app import, edit, clipboard, Android persistence and safe missing mappings', (tester) async {
    final documents=await getApplicationDocumentsDirectory();
    final recording=await File('${documents.path}/recorded_workspace_input.json').readAsString();
    final revision=await File('${documents.path}/recorded_revision_input.json').readAsString();
    final original=ScenarioWorkspaceDraft.fromJsonString(recording).savedPlan!;
    final edited=ScenarioClipPlan.fromJsonString(revision);
    final marker=File('${documents.path}/recorded_plan_revision_acceptance.json');
    final store=ClipVideoStore(documentsDirectory:getApplicationDocumentsDirectory);
    Future<void> wait(Finder finder) async {
      final clock=Stopwatch()..start();
      while(finder.evaluate().isEmpty && clock.elapsed.inSeconds<45) { await tester.pump(const Duration(milliseconds:250)); }
      expect(finder,findsOneWidget);
    }
    Future<void> tap(String key) async {
      final f=find.byKey(ValueKey(key));await wait(f);await tester.ensureVisible(f);
      await tester.pump(const Duration(milliseconds:200));await tester.tap(f);await tester.pumpAndSettle();
    }
    await tester.pumpWidget(const NeuroAwarenessApp());await tester.pumpAndSettle();
    await tester.tap(find.text('Simülasyon ve Eğitim').last);await tester.pumpAndSettle();
    await tap('open-scenario-content');
    if(!resume) {
      final prior=await const ScenarioDraftStore().load();
      final priorBackup=File('${documents.path}/workspace_before_recorded_acceptance.json');
      if(prior!=null && !await priorBackup.exists()) await priorBackup.writeAsString(prior.toJsonString(),flush:true);
      await Clipboard.setData(ClipboardData(text:recording));
      await tap('scenario-workspace-import');await tap('confirm-workspace-import');
      await tap('scenario-view-clip-plan');
      final firstScreen=tester.widget<ClipProductionPlanScreen>(find.byType(ClipProductionPlanScreen));
      expect(firstScreen.providedPlan!.plan.toJson(),original.plan.toJson());
      await tester.pageBack();await tester.pumpAndSettle();
      await tap('scenario-edit-clip-plan');
      await tester.enterText(find.byKey(const ValueKey('clip-plan-edit-json')),revision);
      await tester.testTextInput.receiveAction(TextInputAction.done);
      await tap('clip-plan-edit-apply');
      await wait(find.byKey(const ValueKey('clip-plan-revision-label')));
      final saved=(await const ScenarioDraftStore().load())!.savedPlan!;
      expect(saved.revision,1);expect(saved.sourcePlanRaw,original.sourcePlanRaw);
      expect(saved.plan.toJson(),edited.toJson());
      // Existing manual mapping fixture, not an accepted production video.
      var mappings=await store.loadPlan(edited.planId);
      if(mappings.isEmpty) {
        final data=await rootBundle.load('assets/videos/d01_name_turning/20261024200833.mp4');
        await store.attachBytes(planId:edited.planId,clipId:edited.clips.first.id,
          bytes:data.buffer.asUint8List(data.offsetInBytes,data.lengthInBytes),fileName:'manual-preservation-fixture.mp4');
        mappings=await store.loadPlan(edited.planId);
      }
      await marker.writeAsString(jsonEncode({'plan':saved.plan.toJson(),'sourcePlanRaw':saved.sourcePlanRaw,
        'bindings':{for(final e in mappings.entries)e.key:e.value.toJson()}}),flush:true);
    }
    await tap('clip-plan-raw-source');
    expect(tester.widget<SelectableText>(find.byKey(const ValueKey('clip-plan-source-raw-text'))).data,original.sourcePlanRaw);
    await tap('scenario-view-clip-plan');
    await wait(find.byKey(const ValueKey('plan-revision-label')));
    final screen=tester.widget<ClipProductionPlanScreen>(find.byType(ClipProductionPlanScreen));
    expect(screen.providedPlan!.plan.toJson(),edited.toJson());
    expect(screen.sourceContext!['edited'],true);
    expect(screen.sourceContext!['sourcePlanRaw'],original.sourcePlanRaw);
    await tap('clip-missing-mapping:draft-alternative_1-1');
    await tap('copy-clip-prompt:draft-alternative_1-1');
    final c=edited.clips.firstWhere((c)=>c.id=='draft-alternative_1-1');
    expect((await Clipboard.getData(Clipboard.kTextPlain))!.text,edited.visualPromptFor(c));
    await tap('copy-clip-voiceover:draft-alternative_1-1');
    expect((await Clipboard.getData(Clipboard.kTextPlain))!.text,c.voiceoverInstructions);
    await tester.tap(find.text('Kapat').last);await tester.pumpAndSettle();
    final before=await store.loadPlan(edited.planId);
    await tap('match-catalog-videos');
    final after=await store.loadPlan(edited.planId);
    expect({for(final e in after.entries)e.key:e.value.toJson()},
      {for(final e in before.entries)e.key:e.value.toJson()});
    expect(after.length,lessThan(33));
    final persisted=(await const ScenarioDraftStore().load())!.savedPlan!;
    final expected=jsonDecode(await marker.readAsString()) as Map;
    expect(persisted.plan.toJson(),expected['plan']);
    expect(persisted.sourcePlanRaw,expected['sourcePlanRaw']);
    expect(persisted.revision,1);
    expect({for(final e in after.entries)e.key:e.value.toJson()},expected['bindings']);
    debugPrint('RECORDED_PLAN_DEVICE_PASS source=recorded_actual_response edited_revision=1 clips=33 paths=150s clipboard_visual=true clipboard_audio=true manual_preserved=${after.length} missing=${33-after.length} fresh_process=$resume provider_calls=0 real_video_acceptance=false');
  });
}
