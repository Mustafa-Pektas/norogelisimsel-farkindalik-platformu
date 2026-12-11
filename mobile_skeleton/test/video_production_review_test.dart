import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:neuro_awareness_app/widgets/video_production_review.dart';
// Reuse the installed player platform contract; no new dependency or real network.
// ignore: depend_on_referenced_packages
import 'package:video_player_platform_interface/video_player_platform_interface.dart';

class _Player extends VideoPlayerPlatform {
  @override
  Future<void> init() async {}
  @override
  Future<int?> createWithOptions(VideoCreationOptions options) async => 1;
  @override
  Stream<VideoEvent> videoEventsFor(int playerId) => Stream.value(
    VideoEvent(
      eventType: VideoEventType.initialized,
      size: const Size(640, 360),
      duration: const Duration(seconds: 16),
    ),
  );
  @override
  Future<void> dispose(int playerId) async {}
  @override
  Future<void> play(int playerId) async {}
  @override
  Future<void> pause(int playerId) async {}
  @override
  Future<void> seekTo(int playerId, Duration position) async {}
  @override
  Future<Duration> getPosition(int playerId) async => Duration.zero;
  @override
  Future<void> setLooping(int playerId, bool looping) async {}
  @override
  Future<void> setVolume(int playerId, double volume) async {}
  @override
  Future<void> setPlaybackSpeed(int playerId, double speed) async {}
  @override
  Widget buildViewWithOptions(VideoViewOptions options) => const SizedBox();
}

Map<String, dynamic> draft(double confidence) => {
  'note': 'Ses ve hareket geçişi incelendi.',
  'confidence': confidence,
  for (final key in [
    'behaviorMatches',
    'orderMatches',
    'charactersMatch',
    'environmentMatches',
    'audioRelationMatches',
  ])
    key: true,
  'technicalReview': {
    'noRepetition': true,
    'continuousTimeline': true,
    'transitionMatches': true,
    'sourcePreserved': true,
  },
  'observed': {
    'positions': {'description': 'Çocuk halıda, anne sağda.'},
    'continuity': 'Küp sağ elde.',
  },
  'timestamps': [
    {'eventId': 'e1', 'start': 8, 'end': 10, 'finding': 'Başını çevirdi.'},
  ],
  'transitionEvidence': {'finding': 'Geçişte el ve ses devam ediyor.'},
};

Future<void> open(
  WidgetTester tester,
  Map<String, dynamic> initial,
  bool technicalPassed,
  void Function(Map<String, dynamic>?) capture, {
  List<Map<String, dynamic>> targets = const [],
}) async {
  await tester.pumpWidget(
    MaterialApp(
      home: Builder(
        builder: (context) => Scaffold(
          body: TextButton(
            onPressed: () async => capture(
              await showDialog<Map<String, dynamic>>(
                context: context,
                builder: (_) => VideoProductionReview(
                  url: Uri.parse('https://example.test/video'),
                  token: 'controlled',
                  eventId: 'e1',
                  completed: const ['e0'],
                  previousTimes: const [],
                  inspectionId: 'inspection-1',
                  sourceSeconds: targets.isEmpty ? 8 : 0,
                  technicalPassed: technicalPassed,
                  initialReview: initial,
                  behaviorTargets: targets,
                ),
              ),
            ),
            child: const Text('Review'),
          ),
        ),
      ),
    ),
  );
  await tester.tap(find.text('Review'));
  await tester.pumpAndSettle();
}

void main() {
  late VideoPlayerPlatform original;
  setUp(() {
    original = VideoPlayerPlatform.instance;
    VideoPlayerPlatform.instance = _Player();
  });
  tearDown(() {
    VideoPlayerPlatform.instance = original;
  });

  testWidgets(
    'blocked technical inspection disables acceptance and still allows review notes',
    (tester) async {
      Map<String, dynamic>? result;
      await open(tester, draft(0.3), false, (value) => result = value);
      expect(
        tester
            .widget<FilledButton>(
              find.widgetWithText(FilledButton, 'Kanıtla kabul et'),
            )
            .onPressed,
        isNull,
      );
      await tester.tap(find.text('Notları kaydet / incelemede tut'));
      await tester.pumpAndSettle();
      expect(result?['decision'], 'defer');
      expect(result?['confidence'], 0.3);
      expect(result?['note'], 'Ses ve hareket geçişi incelendi.');
    },
  );
  testWidgets(
    'low confidence cannot accept; timestamped extend evidence binds the current inspection',
    (tester) async {
      Map<String, dynamic>? result;
      await open(tester, draft(0.3), true, (value) => result = value);
      await tester.tap(find.text('Kanıtla kabul et'));
      await tester.pumpAndSettle();
      expect(result, isNull);
      expect(find.byType(VideoProductionReview), findsOneWidget);
      await tester.tap(find.text('Notları kaydet / incelemede tut'));
      await tester.pumpAndSettle();
      await open(tester, draft(0.95), true, (value) => result = value);
      await tester.tap(find.text('Kanıtla kabul et'));
      await tester.pumpAndSettle();
      expect(result?['accept'], true);
      expect(result?['inspectionId'], 'inspection-1');
      expect(result?['transitionEvidence'], {
        'start': 7.0,
        'end': 9.0,
        'finding': 'Geçişte el ve ses devam ediyor.',
      });
      expect(result?['observed']['completedEvents'], ['e0', 'e1']);
    },
  );

  testWidgets(
    'guided acceptance requires both behavior findings and uses observed timestamps',
    (tester) async {
      final targets = [
        {
          'behaviorId': 'D01',
          'start': 3,
          'observeUntil': 8,
          'dialogue': 'Deniz',
          'action': 'Calls once',
          'response': 'Looks up',
        },
        {
          'behaviorId': 'D02',
          'start': 9,
          'observeUntil': 16,
          'dialogue': 'Bak',
          'action': 'Points once',
          'response': 'Looks at cube',
        },
      ];
      final findings = [
        {
          'behaviorId': 'D01',
          'decision': 'matches',
          'start': 3.5,
          'end': 6,
          'note': 'Döndü',
        },
        {
          'behaviorId': 'D02',
          'decision': 'uncertain',
          'start': 9.5,
          'end': 12,
          'note': 'Hedef görünür',
        },
      ];
      Map<String, dynamic>? result;
      final initial = {...draft(0.95), 'behaviorFindings': findings};
      await open(
        tester,
        initial,
        true,
        (value) => result = value,
        targets: targets,
      );
      await tester.tap(find.text('Kanıtla kabul et'));
      await tester.pumpAndSettle();
      expect(result, isNull);
      await tester.tap(find.text('Notları kaydet / incelemede tut'));
      await tester.pumpAndSettle();
      expect(result?['behaviorFindings'][1]['decision'], 'uncertain');

      findings[1]['decision'] = 'matches';
      await open(
        tester,
        initial,
        true,
        (value) => result = value,
        targets: targets,
      );
      await tester.tap(find.text('Kanıtla kabul et'));
      await tester.pumpAndSettle();
      expect(result?['accept'], true);
      expect(result?['behaviorFindings'], findings);
      expect(result?['timestamps'].single['start'], 3.5);
      expect(result?['timestamps'].single['end'], 12);
    },
  );
}
