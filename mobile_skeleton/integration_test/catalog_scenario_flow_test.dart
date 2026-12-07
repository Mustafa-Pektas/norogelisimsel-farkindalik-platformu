import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';
import 'package:neuro_awareness_app/main.dart';
import 'package:neuro_awareness_app/screens/clip_production_plan_screen.dart';
import 'package:neuro_awareness_app/screens/graph_playback_screen.dart';

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();

  testWidgets(
    'Android normal giriş: kalıcı otomatik eşleme ve iki dalın gerçek video sonuna ulaşması',
    (tester) async {
      Future<void> waitFor(
        Finder finder, {
        Duration timeout = const Duration(seconds: 40),
      }) async {
        final clock = Stopwatch()..start();
        while (finder.evaluate().isEmpty && clock.elapsed < timeout) {
          final error = find.byKey(const ValueKey('graph-playback-error'));
          if (error.evaluate().isNotEmpty) {
            fail(tester.widget<Text>(error).data!);
          }
          await tester.pump(const Duration(milliseconds: 250));
        }
        expect(finder, findsOneWidget);
      }

      Future<void> tapKey(String key) async {
        final finder = find.byKey(ValueKey(key));
        await waitFor(finder);
        await tester.ensureVisible(finder);
        await tester.pump(const Duration(milliseconds: 300));
        await tester.tap(finder);
        await tester.pump(const Duration(milliseconds: 300));
      }

      await tester.pumpWidget(const NeuroAwarenessApp());
      await tester.pumpAndSettle();
      await tester.tap(find.text('Simülasyon ve Eğitim').last);
      await tester.pumpAndSettle();
      await tapKey('open-catalog-scenario');
      await waitFor(find.byKey(const ValueKey('catalog-match-summary')));
      final planScreen = tester.widget<ClipProductionPlanScreen>(
        find.byType(ClipProductionPlanScreen),
      );
      final data = planScreen.providedPlan!;
      expect(data.plan.clips, hasLength(7));
      expect(
        find.byKey(const ValueKey('plan-missing-video-bindings')),
        findsNothing,
      );

      for (var branch = 0; branch < 2; branch++) {
        await tapKey('open-graph-playback');
        final playerScreen = tester.widget<GraphPlaybackScreen>(
          find.byType(GraphPlaybackScreen),
        );
        final bindings = await playerScreen.videoStore.loadPlan(
          data.plan.planId,
        );
        expect(bindings, hasLength(7));
        expect(
          bindings['catalog-alternative_1']!.fileName,
          '20261024200833.mp4',
        );
        expect(
          bindings['catalog-alternative_2']!.fileName,
          '20261024201633.mp4',
        );
        await tapKey('graph-playback-start');
        await waitFor(find.byKey(ValueKey('graph-playback-choice:$branch')));
        await tapKey('graph-playback-choice:$branch');
        final number = branch + 1;
        expect(
          tester
              .widget<Text>(
                find.byKey(const ValueKey('graph-playback-current')),
              )
              .data,
          data.graph.scenes.firstWhere((scene) => scene.id == 'alternative_$number').title,
        );
        await waitFor(find.byKey(const ValueKey('graph-playback-completed')));
        expect(
          tester
              .widget<Text>(
                find.byKey(const ValueKey('graph-playback-current')),
              )
              .data,
          data.graph.scenes.firstWhere((scene) => scene.id == 'ending_$number').title,
        );
        debugPrint(
          'CATALOG_DEVICE_PASS branch=$number actual_native_video_completed=true bindings=${bindings.length}',
        );
        await tester.pageBack();
        await tester.pumpAndSettle();
      }
      await tester.pageBack();
      await tester.pumpAndSettle();
      await tapKey('open-catalog-scenario');
      await waitFor(
        find.text('0 video eşlendi · 7 kayıt korundu · 0 e?leme sorunu'),
      );
      debugPrint('CATALOG_DEVICE_PASS reopen_preserved=7');
    },
  );
}
