import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:image_picker/image_picker.dart';
import 'package:neuro_awareness_app/screens/clip_production_plan_screen.dart';
import 'support/catalog_fixtures.dart';
import 'support/fake_graph_playback.dart';

void main() {
  testWidgets('Missing clip opens category approval; incompatible category cannot save or open picker', (tester) async {
    await tester.binding.setSurfaceSize(const Size(1100, 1000));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    final data = generatedCatalogPlan();
    var picks = 0;
    await tester.pumpWidget(DefaultAssetBundle(bundle: CatalogFixtureBundle(), child: MaterialApp(
      home: ClipProductionPlanScreen(providedPlan: data,
        videoStore: FakeGraphStore(data.plan)..bindings.clear(),
        pickVideo: () async { picks++; return XFile('unused.mp4'); }))));
    await tester.pumpAndSettle();
    Future<void> tap(String key) async {
      final finder = find.byKey(ValueKey(key));
      await tester.ensureVisible(finder); await tester.tap(finder); await tester.pumpAndSettle();
    }
    await tap('clip-missing-mapping:fresh-alternative_1');
    await tap('missing-reusable-video:fresh-alternative_1');
    expect(find.text('D01 / 0.2 · Dal içindeki 1/2. klip'), findsOneWidget);
    await tester.tap(find.byType(DropdownButton<String>)); await tester.pumpAndSettle();
    await tester.tap(find.text('Oyuna devam').last); await tester.pumpAndSettle();
    expect(tester.widget<FilledButton>(find.byKey(const ValueKey('confirm-video-category'))).onPressed, isNull);
    expect(find.textContaining('bu sahneyle uyumsuz'), findsOneWidget);
    expect(picks, 0);
    await tester.tap(find.text('Vazgeç')); await tester.pumpAndSettle();
    expect(picks, 0);
  });
}
