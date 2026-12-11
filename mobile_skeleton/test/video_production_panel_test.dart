import 'dart:convert';
import 'dart:io';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:image_picker/image_picker.dart';
import 'package:neuro_awareness_app/models/scenario_graph.dart';
import 'package:neuro_awareness_app/models/scenario_clip_plan.dart';
import 'package:neuro_awareness_app/widgets/video_production_panel.dart';

void main() {
  testWidgets('queue result is checked automatically and stops at review without another extend', (tester) async {
    final graph = ScenarioGraph.fromJsonString(File('assets/scenarios/d01_scenario_graph.json').readAsStringSync());
    final plan = ScenarioClipPlan.fromJsonString(File('assets/scenarios/d01_clip_plan.json').readAsStringSync());
    SharedPreferences.setMockInitialValues({'video-production:${plan.planId}:0': 'p'});
    final calls = <String>[];
    final op = <String, dynamic>{'id': 'op', 'state': 'RUNNING', 'data': {},
      'quote': {'eventId': 'e0', 'type': 'generate', 'endpoint': 'fake/video', 'requestedSeconds': 8,
        'estimateMinor': 0, 'ceilingMinor': 0, 'currency': 'USD', 'promptSummary': 'Next action'}};
    final project = <String, dynamic>{'id': 'p', 'state': 'RUNNING', 'simulated': true,
      'estimatedMinor': 0, 'reservedMinor': 0, 'confirmedMinor': 0, 'operations': [op]};
    final client = MockClient((request) async {
      calls.add('${request.method} ${request.url.path}');
      if (request.url.path.endsWith('/poll')) {
        op['state'] = 'REVIEW_REQUIRED'; project['state'] = 'REVIEW_REQUIRED';
        op['data'] = {'inspection': {'id': 'inspection', 'technicalPassed': true,
          'expectedAction': 'Child turns after the call', 'checks': [
            {'status': 'PASS', 'message': 'Video çözülebiliyor.'},
            {'status': 'REVIEW_REQUIRED', 'message': 'Davranış kanıtı gerekli.'} ]},
          'review': {'note': 'Ses zamanlaması belirsiz'}};
      }
      return http.Response.bytes(utf8.encode(jsonEncode(project)), 200,
        headers: {'content-type': 'application/json; charset=utf-8'});
    });
    await tester.pumpWidget(MaterialApp(home: Scaffold(body: SingleChildScrollView(child:
      VideoProductionPanel(graph: graph, plan: plan, client: client, resolveServerUrl: () async => 'https://example.test')))));
    await tester.enterText(find.widgetWithText(TextField, 'Video üretimi oturum anahtarı'), 'controlled-key');
    await tester.pump();
    await tester.ensureVisible(find.text('Planla / kayıtlı işe dön'));
    await tester.tap(find.text('Planla / kayıtlı işe dön')); await tester.pumpAndSettle();
    expect(calls, ['GET /api/video-production/projects/p']);
    expect(find.text('Sıradaki işlem için yeni teklif hazırla'), findsNothing);
    await tester.pump(const Duration(seconds: 3)); await tester.pumpAndSettle();
    expect(calls, contains('POST /api/video-production/operations/op/poll'));
    expect(find.text('Denetim ve kabul bekleniyor. Yeni extend teklifi oluşturulamaz.'), findsOneWidget,
      reason: tester.widgetList<Text>(find.byType(Text)).map((t) => t.data).join('\n'));
    expect(find.text('Son inceleme notu: Ses zamanlaması belirsiz'), findsOneWidget);
    expect(find.text('Sıradaki işlem için yeni teklif hazırla'), findsNothing);
    final count = calls.length;
    await tester.pump(const Duration(seconds: 10)); await tester.pumpAndSettle();
    expect(calls.length, count);
    expect(calls.where((c) => c.contains('/poll')).length, 1);
    expect(calls.where((c) => c.contains('/submit') || c.contains('/quotes')), isEmpty);
  });
  testWidgets('plan and approval are separate; reopening only reads persisted project', (tester) async {
    SharedPreferences.setMockInitialValues({});
    final graph = ScenarioGraph.fromJsonString(File('assets/scenarios/d01_scenario_graph.json').readAsStringSync());
    final plan = ScenarioClipPlan.fromJsonString(File('assets/scenarios/d01_clip_plan.json').readAsStringSync());
    final calls = <String>[];
    final op = <String, dynamic>{'id': 'op', 'state': 'AWAITING_APPROVAL', 'fingerprint': 'hash', 'data': {},
      'quote': {'type': 'generate', 'endpoint': 'fake/video', 'requestedSeconds': 8,
        'estimateMinor': 0, 'ceilingMinor': 0, 'currency': 'USD', 'promptSummary': 'Next action'}};
    final project = <String, dynamic>{'id': 'p', 'state': 'AWAITING_APPROVAL', 'simulated': true,
      'estimatedMinor': 0, 'reservedMinor': 0, 'confirmedMinor': 0, 'operations': [op]};
    final client = MockClient((request) async {
      calls.add('${request.method} ${request.url.path}');
      expect(request.headers['authorization'], 'Bearer controlled-key');
      if (request.method == 'POST' && request.url.path.endsWith('/projects')) {
        expect(jsonDecode(request.body)['targetSeconds'], 24,
          reason: 'Send the selected path duration rather than forcing 60 seconds.');
      }
      if (request.url.path.endsWith('/approve')) {
        expect(jsonDecode(request.body), {'fingerprint': 'hash'});
        op['state'] = 'APPROVED';
      }
      return http.Response(jsonEncode(request.url.path.endsWith('/quotes') ? {} : project), 200);
    });
    Widget panel() => MaterialApp(home: Scaffold(body: SingleChildScrollView(child:
      VideoProductionPanel(graph: graph, plan: plan, client: client, resolveServerUrl: () async => 'https://example.test',
        pickReferenceImage: () async => XFile.fromData(base64Decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII='), name: 'initial.png')))));
    await tester.pumpWidget(panel());
    await tester.enterText(find.widgetWithText(TextField, 'Video üretimi oturum anahtarı'), 'controlled-key');
    await tester.enterText(find.widgetWithText(TextField, 'Senaryodaki karakter tanımı'), 'Deniz and mother');
    await tester.enterText(find.widgetWithText(TextField, 'Senaryodaki ortam tanımı'), 'room');
    await tester.ensureVisible(find.text('Planla / kayıtlı işe dön'));
    await tester.tap(find.text('Planla / kayıtlı işe dön')); await tester.pumpAndSettle();
    expect(calls, isEmpty);
    expect(find.text('İlk video için ürettiğiniz başlangıç görselini seçin.'), findsOneWidget);
    await tester.ensureVisible(find.text('Başlangıç görselini seç'));
    await tester.tap(find.text('Başlangıç görselini seç')); await tester.pumpAndSettle();
    await tester.ensureVisible(find.text('Planla / kayıtlı işe dön'));
    await tester.tap(find.text('Planla / kayıtlı işe dön')); await tester.pumpAndSettle();
    expect(calls.where((c) => c.contains('/submit')), isEmpty);
    expect(calls.where((c) => c.endsWith('/reference-image')).length, 1);
    await tester.ensureVisible(find.text('Yalnız bu teklifi onayla'));
    await tester.tap(find.text('Yalnız bu teklifi onayla')); await tester.pumpAndSettle();
    expect(calls.where((c) => c.contains('/approve')).length, 1);
    expect(calls.where((c) => c.contains('/submit')), isEmpty);
    await tester.pumpWidget(const SizedBox()); await tester.pumpWidget(panel());
    await tester.enterText(find.widgetWithText(TextField, 'Video üretimi oturum anahtarı'), 'controlled-key');
    await tester.pump();
    await tester.ensureVisible(find.text('Planla / kayıtlı işe dön'));
    final previous = calls.length;
    await tester.tap(find.text('Planla / kayıtlı işe dön')); await tester.pumpAndSettle();
    expect(calls.skip(previous).toList(), ['GET /api/video-production/projects/p']);
  });
}
