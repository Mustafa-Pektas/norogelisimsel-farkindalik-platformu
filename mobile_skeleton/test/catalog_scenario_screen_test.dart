import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:neuro_awareness_app/screens/clip_production_plan_screen.dart';
import 'package:neuro_awareness_app/screens/graph_playback_screen.dart';
import 'package:neuro_awareness_app/screens/synthetic_video_studio_screen.dart';
import 'package:neuro_awareness_app/services/catalog_scenario_service.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'support/catalog_fixtures.dart';
import 'support/fake_graph_playback.dart';

void main() {
  Future<void> tap(WidgetTester tester, String key) async {
    final target = find.byKey(ValueKey(key));
    await tester.ensureVisible(target);
    await tester.pumpAndSettle();
    await tester.tap(target);
    await tester.pumpAndSettle();
  }

  for (var branch = 0; branch < 3; branch++) {
    testWidgets(
      'Normal stüdyo seçimi -> otomatik katalog -> dal $branch -> bitiş ve yeniden açılış',
      (tester) async {
        SharedPreferences.setMockInitialValues({});
        final bundle = CatalogFixtureBundle();
        final data = await const CatalogScenarioService().load(bundle);
        final harness = GraphPlaybackHarness(data.graph, data.plan);
        harness.store.bindings.clear();
        tester.binding.handleAppLifecycleStateChanged(
          AppLifecycleState.resumed,
        );
        await tester.pumpWidget(
          DefaultAssetBundle(
            bundle: bundle,
            child: MaterialApp(
              home: SyntheticVideoStudioScreen(
                playbackVideoStore: harness.store,
                createPlaybackPlayer: harness.create,
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();
        await tap(tester, 'open-catalog-scenario');
        expect(
          find.text('7 video eşlendi · 0 kayıt korundu · 0 e?leme sorunu'),
          findsOneWidget,
        );
        expect(harness.store.bindings, hasLength(7));
        expect(harness.store.mutations, 7);
        expect(
          find.byKey(const ValueKey('plan-missing-video-bindings')),
          findsNothing,
        );
        await tap(tester, 'open-graph-playback');
        expect(find.byType(GraphPlaybackScreen), findsOneWidget);
        await tap(tester, 'graph-playback-start');
        expect(harness.events, contains('play:catalog-start'));
        harness.latestPlayerForClip('catalog-start').finish();
        await tester.pumpAndSettle();
        await tap(tester, 'graph-playback-choice:$branch');
        final number = branch + 1;
        for (final clipId in [
          'catalog-alternative_$number',
          'catalog-ending_$number',
        ]) {
          expect(harness.events, contains('play:$clipId'));
          harness.latestPlayerForClip(clipId).finish();
          await tester.pumpAndSettle();
        }
        expect(
          find.byKey(const ValueKey('graph-playback-completed')),
          findsOneWidget,
        );
        expect(harness.events.where((event) => event.startsWith('play:')), [
          'play:catalog-start',
          'play:catalog-alternative_$number',
          'play:catalog-ending_$number',
        ]);
        await tester.pageBack();
        await tester.pumpAndSettle();
        await tester.pageBack();
        await tester.pumpAndSettle();
        await tap(tester, 'open-catalog-scenario');
        expect(
          find.text('0 video eşlendi · 7 kayıt korundu · 0 e?leme sorunu'),
          findsOneWidget,
        );
        expect(harness.store.mutations, 7);
        await tester.pumpWidget(const SizedBox.shrink());
        await tester.pumpAndSettle();
        expect(harness.live, 0);
        expect(harness.maximumPlaying, lessThanOrEqualTo(1));
        expect(tester.takeException(), isNull);
      },
    );
  }

  testWidgets(
    'Eksik paket videosu ve eşlenemeyen kategori plan ekranında açık gösterilir',
    (tester) async {
      final bundle = CatalogFixtureBundle();
      final data = await const CatalogScenarioService().load(bundle);
      bundle.missing.add(bundle.catalog.categories[1].videos.first.assetPath);
      final harness = GraphPlaybackHarness(data.graph, data.plan);
      harness.store.bindings.clear();
      await tester.pumpWidget(
        DefaultAssetBundle(
          bundle: bundle,
          child: MaterialApp(
            home: ClipProductionPlanScreen(
              providedPlan: (graph: data.graph, plan: data.plan),
              catalogScenario: true,
              videoStore: harness.store,
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(
        find.byKey(const ValueKey('catalog-match-issue:catalog-alternative_1')),
        findsOneWidget,
      );
      expect(
        find.byKey(
          const ValueKey('clip-missing-mapping:catalog-alternative_1'),
        ),
        findsOneWidget,
      );
      expect(harness.store.bindings, hasLength(6));
      await tester.pumpWidget(const SizedBox.shrink());
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
    },
  );
}
