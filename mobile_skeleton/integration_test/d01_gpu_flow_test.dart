import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';
import 'package:neuro_awareness_app/main.dart';
import 'package:neuro_awareness_app/widgets/d01_roi_preview.dart';
import 'package:neuro_awareness_app/models/d01_marked_input.dart';
void main() {
 IntegrationTestWidgetsFlutterBinding.ensureInitialized();
 testWidgets('Normal Video Analizi to local CUDA D01 result', (tester) async {
  Future<void> tap(String key) async {
   final f=find.byKey(ValueKey(key)); await tester.ensureVisible(f); await tester.pumpAndSettle(); await tester.tap(f); await tester.pumpAndSettle();
  }
  await tester.pumpWidget(const NeuroAwarenessApp()); await tester.pumpAndSettle();
  await tester.tap(find.text('Video Analizi').last); await tester.pumpAndSettle();
  await tap('open-d01-pilot-analysis'); await tap('video-source-button');
  await tester.tap(find.text('Galeri')); await tester.pump(const Duration(seconds:1));
  debugPrint('D01_GPU_PICK_GALLERY');
  final clock=Stopwatch()..start();
  while(find.byType(D01RoiPreview).evaluate().isEmpty && clock.elapsed.inSeconds<120) {
   // Enable the user-selected target once the file is ready.
   final toggle=find.byKey(const ValueKey('pilot-user-marked'));
   if(toggle.evaluate().isNotEmpty && tester.widget<SwitchListTile>(toggle).onChanged!=null) {
    if(!tester.widget<SwitchListTile>(toggle).value) await tap('pilot-user-marked');
   }
   await tester.pump(const Duration(milliseconds:500));
  }
  final canvas=find.byKey(const ValueKey('pilot-roi-canvas')); await tester.ensureVisible(canvas); await tester.pumpAndSettle();
  final preview=tester.widget<D01RoiPreview>(find.byType(D01RoiPreview));
  final rect=D01Roi.videoRect(tester.getSize(canvas),preview.controller.value.size);
  await tester.tapAt(tester.getTopLeft(canvas)+Offset(rect.left+rect.width*.3,rect.top+rect.height*.46)); await tester.pumpAndSettle();
  for(final entry in {'pilot-address':'http://10.0.2.2:8000','pilot-key':'local-gpu-acceptance'}.entries) {
   final f=find.byKey(ValueKey(entry.key)); await tester.ensureVisible(f); await tester.enterText(f,entry.value); await tester.testTextInput.receiveAction(TextInputAction.done); await tester.pumpAndSettle();
  }
  await tap('pilot-start');
  final wait=Stopwatch()..start();
  while(find.byKey(const ValueKey('pilot-coverage')).evaluate().isEmpty && wait.elapsed.inSeconds<300) {
   await tester.pump(const Duration(milliseconds:500));
   final m=find.byKey(const ValueKey('pilot-message'));
   if(m.evaluate().isNotEmpty && tester.widget<Text>(m).data!.contains('tamamlayamad')) fail(tester.widget<Text>(m).data!);
  }
  expect(find.byKey(const ValueKey('pilot-coverage')),findsOneWidget);
  expect(find.byKey(const ValueKey('pilot-cuda-evidence')),findsOneWidget);
  debugPrint('D01_GPU_MOBILE_PASS result received via 10.0.2.2');
 });
}
