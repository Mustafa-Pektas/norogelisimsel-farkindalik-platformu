import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:neuro_awareness_app/models/scenario_clip_plan.dart';
import 'package:neuro_awareness_app/screens/clip_production_plan_screen.dart';
import 'support/catalog_fixtures.dart';
import 'support/fake_graph_playback.dart';

void main() {
  PlannedClip clip(String id,{String? audio='Sessizlik; konuşma, anlatıcı ve müzik yok.',double? extra}) => PlannedClip(
    id:id,sceneId:'s',orderInScene:id=='before'?1:id=='call'?2:3,targetDurationS:6,
    initialState:'Çocuk blokları tutar.',plannedAction:'Çocuk bloğu yerleştirir.',finalState:'Blok zemindedir.',
    productionPrompt:'Sabit geniş açı ve doğal hareket.',voiceoverInstructions:audio,extraStimulusStartS:extra);
  ScenarioClipPlan plan(List<PlannedClip> clips) => ScenarioClipPlan(schemaVersion:'1.0',planId:'generated-combined',
    scenarioId:'story',authoringNote:'Controlled plan.',continuityNotes:'Aynı çocuk, kıyafet ve oda.',
    visualSuggestions:'Görünüm sabit; başlangıç düzenini klip belirler.',clips:clips,
    d01CallTiming:[D01PlannedCall(clipId:'call',callEndS:2)]);

  test('Combined prompt preserves sources, visual transition, exact speech and structured local call end', () {
    final call=clip('call',audio:'Anne ilk 2 sn içinde bir kez “Deniz” der, sonra sessiz kalır.');
    final p=plan([clip('before'),call,clip('after')]),raw=p.toJsonString();
    final combined=p.combinedPromptFor(call);
    for(final source in [p.continuityNotes,p.visualSuggestions!,call.initialState,call.plannedAction,
      call.finalState,call.productionPrompt,call.voiceoverInstructions!]) { expect(combined,contains(source)); }
    expect(combined,contains('0–6.0 sn'));expect(combined,contains('tam 2.0 sn işaretinde bitir'));
    expect(combined,contains('aynı tek olay'));expect(combined,contains('Başlangıç karesi yalnız Initial state'));
    expect('“Deniz”'.allMatches(combined).length,1);
    expect(combined,isNot(contains('Generate visuals only')));
    expect(p.visualPromptFor(call),contains('Generate visuals only; audio instructions are supplied separately.'));
    expect(p.toJsonString(),raw);
    final reopened=ScenarioClipPlan.fromJsonString(raw);
    expect(reopened.combinedPromptFor(reopened.clips[1]),combined);
  });

  test('Silent preparation/response clips never acquire spoken words or the primary call window', () {
    final p=plan([clip('before'),clip('call',audio:'Tek isim çağrısı.'),clip('after')]);
    for(final c in [p.clips.first,p.clips.last]) {
      final combined=p.combinedPromptFor(c);
      expect(combined,contains(c.voiceoverInstructions!));expect(combined,contains('Bu klipte yeni D01 isim çağrısı planlanmadı'));
      expect(combined,contains('Sessizlik belirtilmişse konuşma, anlatıcı, müzik veya ses efekti ekleme'));
      expect(combined,isNot(contains('“Deniz”')));expect(combined,isNot(contains('tam 2.0 sn işaretinde')));
    }
  });

  test('Zero additional-stimulus timestamp is retained; absent audio is an explicit blocker', () {
    final after=clip('after',audio:null,extra:0),p=plan([clip('before'),clip('call'),after]);
    final combined=p.combinedPromptFor(after);
    expect(combined,contains('Ses yönergesi eksik'));expect(combined,contains('ek uyaran başlangıcı: 0.0 sn'));
    expect(after.voiceoverInstructions,isNull);expect(after.extraStimulusStartS,0);
  });

  testWidgets('Legacy missing audio displays the blocker and disables combined copy', (tester) async {
    await tester.binding.setSurfaceSize(const Size(1100,1000));addTearDown(()=>tester.binding.setSurfaceSize(null));
    final data=generatedCatalogPlan();
    await tester.pumpWidget(DefaultAssetBundle(bundle:CatalogFixtureBundle(),child:MaterialApp(
      home:ClipProductionPlanScreen(providedPlan:data,videoStore:FakeGraphStore(data.plan)..bindings.clear()))));
    await tester.pumpAndSettle();
    final missing=find.byKey(const ValueKey('clip-missing-mapping:fresh-alternative_1'));
    await tester.ensureVisible(missing);await tester.tap(missing);await tester.pumpAndSettle();
    final button=tester.widget<OutlinedButton>(find.byKey(const ValueKey('copy-clip-combined:fresh-alternative_1')));
    expect(button.onPressed,isNull);
    expect(find.text('Birleşik prompt hazır değil: ayrı ses yönergesi eksik.'),findsOneWidget);
  });
}
