import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:neuro_awareness_app/screens/guided_video_screen.dart';
import 'package:neuro_awareness_app/screens/scenario_graph_screen.dart';
import 'package:neuro_awareness_app/services/guided_plan_graph_converter.dart';
import 'package:neuro_awareness_app/theme/app_theme.dart';
import 'package:shared_preferences/shared_preferences.dart';

Map<String, dynamic> _sampleGuidedPayload({
  List<Map<String, dynamic>>? cues,
  Map<String, String>? behaviorProfiles,
}) => {
  'request': {
    'requestVersion': '3.0',
    'behaviors': [
      {'behaviorId': 'D01', 'cardVersion': '0.2'},
      {'behaviorId': 'D02', 'cardVersion': '0.2'},
      {'behaviorId': 'D07', 'cardVersion': '0.2'},
    ],
    'ageGroup': {'contractVersion': '1.0', 'id': '24_36'},
    'sceneContext': 'Anne ve çocuk aydınlık oturma odasında halıda bloklarla oynuyor.',
  },
  'behaviorProfiles': behaviorProfiles ?? {'D01': 'tipik', 'D02': 'atipik', 'D07': 'tipik'},
  'planState': 'ready',
  'plan': {
    'duration': 135,
    'characters': '24 month toddler boy and his mother.',
    'environment': 'Bright living room rug with wooden blocks and shelf toy.',
    'opening': 'Child sits on the rug playing with blocks.',
    'imagePrompt': 'Opening photo prompt.',
    'videoPrompt': 'Video prompt.',
    'segments': [
      {'index': 0, 'duration': 45},
      {'index': 1, 'duration': 45},
      {'index': 2, 'duration': 45},
    ],
    'cues': cues ??
        [
          // Bilerek sırasız veriyoruz; dönüştürücü start saniyesine göre sıralamalı.
          {
            'behaviorId': 'D07',
            'profile': 'tipik',
            'start': 96,
            'end': 98,
            'observeUntil': 108,
            'target': 'adult face',
            'action': 'Mother gives a warm silent smile.',
            'dialogue': '',
            'response': 'Child smiles back warmly.',
          },
          {
            'behaviorId': 'D01',
            'profile': 'tipik',
            'start': 5,
            'end': 6,
            'observeUntil': 16,
            'target': 'mother',
            'action': 'Mother calls the child name once.',
            'dialogue': 'Deniz',
            'response': 'Child turns head toward mother.',
          },
          {
            'behaviorId': 'D02',
            'profile': 'atipik',
            'start': 50.5,
            'end': 52.5,
            'observeUntil': 62.5,
            'target': 'yellow duck on right shelf',
            'action': 'Mother points at the shelf duck and says Bak.',
            'dialogue': 'Bak',
            'response': 'Child keeps looking down at the foreground blocks.',
          },
        ],
  },
};

BorderSide _nodeBorder(WidgetTester tester, String sceneId) {
  final material = tester.widget<Material>(find.byKey(ValueKey('scene:$sceneId')));
  return (material.shape! as RoundedRectangleBorder).side;
}

void main() {
  group('GuidedPlanGraphConverter', () {
    test('Sıralı ontolojileri Evet/Hayır dallarına ayırır, yalnız videoda gerçekleşen kol devam eder', () {
      final bundle = GuidedPlanGraphConverter.convert(
        _sampleGuidedPayload(),
        projectId: 'proj-135',
      );
      expect(bundle, isNotNull);
      final graph = bundle!.graph;
      final highlight = bundle.highlight;

      expect(graph.isSegment45s, isTrue);
      expect(graph.startSceneId, 'start');
      // 1 start + 3*(cue + yes + no) + 1 completed = 11 düğüm
      expect(graph.scenes, hasLength(11));

      // Sıralama start saniyesine göre: 1. D01 (Evet), 2. D02 (Hayır), 3. D07 (Evet).
      expect(graph.scenes.firstWhere((s) => s.id == 'cue_1').title, contains('1. D01'));
      expect(graph.scenes.firstWhere((s) => s.id == 'cue_2').title, contains('2. D02'));
      expect(graph.scenes.firstWhere((s) => s.id == 'cue_3').title, contains('3. D07'));

      // D01 tipik -> step_1_yes cue_2'ye gider, step_1_no durur.
      expect(
        graph.transitions.any((t) => t.fromSceneId == 'step_1_yes' && t.toSceneId == 'cue_2'),
        isTrue,
      );
      expect(graph.transitions.any((t) => t.fromSceneId == 'step_1_no'), isFalse);
      expect(graph.endSceneIds, contains('step_1_no'));
      expect(highlight.stoppedSceneIds, contains('step_1_no'));

      // D02 atipik -> step_2_no cue_3'e gider, step_2_yes durur.
      expect(
        graph.transitions.any((t) => t.fromSceneId == 'step_2_no' && t.toSceneId == 'cue_3'),
        isTrue,
      );
      expect(graph.transitions.any((t) => t.fromSceneId == 'step_2_yes'), isFalse);
      expect(graph.endSceneIds, contains('step_2_yes'));
      expect(highlight.stoppedSceneIds, contains('step_2_yes'));

      // D07 tipik -> step_3_yes completed'a gider, step_3_no durur.
      expect(
        graph.transitions.any((t) => t.fromSceneId == 'step_3_yes' && t.toSceneId == 'completed'),
        isTrue,
      );
      expect(graph.transitions.any((t) => t.fromSceneId == 'step_3_no'), isFalse);
      expect(graph.endSceneIds, containsAll(['step_1_no', 'step_2_yes', 'step_3_no', 'completed']));

      // Aktif yol düğümleri tam olarak izlenen zinciri kapsar.
      expect(highlight.completed, isTrue);
      expect(highlight.activeSceneIds, {
        'start',
        'cue_1',
        'step_1_yes',
        'cue_2',
        'step_2_no',
        'cue_3',
        'step_3_yes',
        'completed',
      });
      expect(highlight.stoppedSceneIds, {'step_1_no', 'step_2_yes', 'step_3_no'});
      expect(highlight.stepGroups, hasLength(5));
    });

    test('Şablon modundaki tekrarlı kartları ve belirsiz profili çakışmasız dönüştürür; boş cues için null döner', () {
      expect(GuidedPlanGraphConverter.convert(_sampleGuidedPayload(cues: [])), isNull);

      final repeated = GuidedPlanGraphConverter.convert(_sampleGuidedPayload(
        cues: [
          {'behaviorId': 'D01', 'profile': 'tipik', 'start': 5, 'end': 7, 'observeUntil': 16},
          {'behaviorId': 'D01', 'profile': 'belirsiz', 'start': 95, 'end': 97, 'observeUntil': 108},
        ],
      ));
      expect(repeated, isNotNull);
      expect(repeated!.graph.behaviors, hasLength(1));
      expect(repeated.highlight.activeSceneIds, containsAll(['cue_1', 'step_1_yes', 'cue_2', 'step_2_uncertain', 'completed']));
      expect(repeated.highlight.stoppedSceneIds, containsAll(['step_1_no', 'step_2_yes', 'step_2_no']));
    });

    test('Küsuratlı tam saniyeleri (.0) temizler ve İngilizce hedef rollerini Türkçeleştirir', () {
      final payload = _sampleGuidedPayload(
        cues: [
          {
            'behaviorId': 'D07',
            'profile': 'atipik',
            'start': 49.98,
            'end': 52.01,
            'observeUntil': 62.02,
            'target': 'aunt',
            'dialogue': '',
          },
        ],
      );
      (payload['plan'] as Map<String, dynamic>)['duration'] = 89.98;
      final bundle = GuidedPlanGraphConverter.convert(payload)!;
      expect(bundle.sourceLabel, contains('90 sn'));
      expect(bundle.sourceLabel, isNot(contains('90.0')));
      final cueNode = bundle.graph.scenes.firstWhere((s) => s.id == 'cue_1');
      expect(cueNode.summary, '50–62 sn · Teyze');
      expect(cueNode.description, contains('Hedef: Teyze'));
    });

    test('Profil eksik D07 olumsuz yanıtını Hayır dalına yönlendirir ve gerçekleşmiş davranış iddiası taşımaz', () {
      final payload = _sampleGuidedPayload(
        behaviorProfiles: const {},
        cues: [
          {
            'behaviorId': 'D07',
            'start': 10,
            'end': 12,
            'observeUntil': 22,
            'target': 'mother',
            'response': 'Child does not smile back and continues playing.',
          },
        ],
      );
      final bundle = GuidedPlanGraphConverter.convert(payload)!;
      expect(bundle.highlight.activeSceneIds, contains('step_1_no'));
      expect(bundle.highlight.stoppedSceneIds, contains('step_1_yes'));
      final noNode = bundle.graph.scenes.firstWhere((s) => s.id == 'step_1_no');
      expect(noNode.summary, isNot(contains('Videoda gerçekleşti')));
      expect(noNode.summary, contains('Planda seçilen kol'));
    });
  });

  group('ScenarioGraphScreen yeşil yol vurgusu ve adım adım akış', () {
    testWidgets('Tamamlanmış grafta aktif yol yeşil çerçeve, duran dallar sönük olur; adım adım izleme bitince yeniden yeşile döner', (tester) async {
      final bundle = GuidedPlanGraphConverter.convert(_sampleGuidedPayload())!;
      await tester.pumpWidget(MaterialApp(
        home: ScenarioGraphScreen(
          graph: bundle.graph,
          sourceLabel: bundle.sourceLabel,
          highlight: bundle.highlight,
        ),
      ));
      await tester.pumpAndSettle();

      // Başlangıçta tüm dallanmalar tamamlanmış ve aktif yol yeşil çerçeveli.
      expect(find.byKey(const ValueKey('scenario-graph-completed-badge')), findsOneWidget);
      expect(_nodeBorder(tester, 'start').color, const Color(0xFF059669));
      expect(_nodeBorder(tester, 'start').width, 2.5);
      expect(_nodeBorder(tester, 'step_1_yes').color, const Color(0xFF059669));
      expect(_nodeBorder(tester, 'step_2_no').color, const Color(0xFF059669));
      expect(_nodeBorder(tester, 'completed').color, const Color(0xFF059669));

      // Duran yan dallar yeşil değil, sönük gri çerçeveli.
      expect(_nodeBorder(tester, 'step_1_no').color, const Color(0xFFD5DCE4));
      expect(_nodeBorder(tester, 'step_2_yes').color, const Color(0xFFD5DCE4));
      expect(_nodeBorder(tester, 'step_3_no').color, const Color(0xFFD5DCE4));

      // "Adım adım izle" başlatılınca ilerleme moduna geçer (mavi), tüm adımlar bitince tekrar yeşil olur.
      await tester.tap(find.byKey(const ValueKey('graph-step-replay')));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('scenario-graph-progress-badge')), findsOneWidget);
      expect(_nodeBorder(tester, 'start').color, const Color(0xFF1D4ED8));

      // Kalan 4 adımı sırayla ilerlet.
      for (var i = 0; i < 4; i++) {
        await tester.tap(find.byKey(const ValueKey('graph-step-next')));
        await tester.pumpAndSettle();
      }
      expect(find.byKey(const ValueKey('scenario-graph-completed-badge')), findsOneWidget);
      expect(_nodeBorder(tester, 'start').color, const Color(0xFF059669));
      expect(_nodeBorder(tester, 'completed').color, const Color(0xFF059669));
    });

    testWidgets('GuidedVideoScreen üzerinden Senaryo Grafını Göster düğmesi yeşil dallı grafı açar', (tester) async {
      SharedPreferences.setMockInitialValues({
        'guided-video:http://127.0.0.1:8000': 'graph-project',
      });
      final guided = _sampleGuidedPayload();
      final client = MockClient((request) async {
        if (request.url.path.endsWith('/guided/config')) {
          return http.Response(jsonEncode({'geminiEnabled': true, 'aiReady': true}), 200);
        }
        return http.Response.bytes(
          utf8.encode(jsonEncode({
            'id': 'graph-project',
            'state': 'DRAFT',
            'attempts': 0,
            'simulated': true,
            'context': {'guided': guided},
            'operations': [],
          })),
          200,
        );
      });
      tester.view.physicalSize = const Size(1000, 1800);
      tester.view.devicePixelRatio = 1;
      addTearDown(() {
        tester.view.resetPhysicalSize();
        tester.view.resetDevicePixelRatio();
      });

      await tester.pumpWidget(MaterialApp(
        theme: AppTheme.light,
        home: GuidedVideoScreen(
          request: Map<String, dynamic>.from(guided['request'] as Map),
          accessKey: 'test-key',
          client: client,
          resolveServerUrl: () async => 'http://127.0.0.1:8000',
        ),
      ));
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const ValueKey('guided-open-last')));
      await tester.pumpAndSettle();

      final openGraphBtn = find.byKey(const ValueKey('guided-open-scenario-graph'));
      expect(openGraphBtn, findsOneWidget);
      await tester.ensureVisible(openGraphBtn);
      await tester.tap(openGraphBtn);
      await tester.pumpAndSettle();

      expect(find.byType(ScenarioGraphScreen), findsOneWidget);
      expect(find.byKey(const ValueKey('scenario-graph-completed-badge')), findsOneWidget);
      expect(_nodeBorder(tester, 'step_1_yes').color, const Color(0xFF059669));
      expect(_nodeBorder(tester, 'step_2_no').color, const Color(0xFF059669));
      expect(_nodeBorder(tester, 'step_1_no').color, const Color(0xFFD5DCE4));
    });
  });
}
