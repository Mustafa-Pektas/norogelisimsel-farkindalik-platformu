import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:image_picker/image_picker.dart';
import 'package:neuro_awareness_app/models/models.dart';
import 'package:neuro_awareness_app/screens/video_analysis_screen.dart';
import 'package:neuro_awareness_app/widgets/expandable_finding_card.dart';
// ignore: depend_on_referenced_packages
import 'package:video_player_platform_interface/video_player_platform_interface.dart';

class _MockVideoPlatform extends VideoPlayerPlatform {
  final sources = <DataSource>[];
  final events = <int, StreamController<VideoEvent>>{};
  final positions = <int, Duration>{};
  final calls = <String>[];

  @override
  Future<void> init() async {}

  @override
  Future<int?> createWithOptions(VideoCreationOptions options) async {
    final id = sources.length;
    sources.add(options.dataSource);
    calls.add('create:$id:${options.dataSource.sourceType.name}');
    final stream = StreamController<VideoEvent>(onCancel: () async {});
    unawaited(stream.done);
    events[id] = stream;
    stream.add(
      VideoEvent(
        eventType: VideoEventType.initialized,
        size: const Size(854, 480),
        duration: const Duration(seconds: 90),
      ),
    );
    return id;
  }

  @override
  Stream<VideoEvent> videoEventsFor(int playerId) => events[playerId]!.stream;

  @override
  Future<void> dispose(int playerId) async {
    calls.add('dispose:$playerId');
    await events[playerId]?.close();
  }

  @override
  Future<void> play(int playerId) async {
    calls.add('play:$playerId');
  }

  @override
  Future<void> pause(int playerId) async {
    calls.add('pause:$playerId');
  }

  @override
  Future<void> seekTo(int playerId, Duration position) async {
    calls.add('seek:$playerId:${position.inMilliseconds}');
    positions[playerId] = position;
  }

  @override
  Future<Duration> getPosition(int playerId) async =>
      positions[playerId] ?? Duration.zero;

  @override
  Future<void> setLooping(int playerId, bool looping) async {}

  @override
  Future<void> setVolume(int playerId, double volume) async {}

  @override
  Future<void> setPlaybackSpeed(int playerId, double speed) async {}

  @override
  Widget buildViewWithOptions(VideoViewOptions options) =>
      const SizedBox.expand();
}

void main() {
  late VideoPlayerPlatform originalVideo;
  late _MockVideoPlatform platform;

  setUp(() {
    originalVideo = VideoPlayerPlatform.instance;
    platform = _MockVideoPlatform();
    VideoPlayerPlatform.instance = platform;
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(SystemChannels.platform, (_) async => null);
  });

  tearDown(() {
    VideoPlayerPlatform.instance = originalVideo;
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(SystemChannels.platform, null);
  });

  testWidgets('ExpandableFindingCard renders PaGE, onset shift, and speaker metrics', (
    tester,
  ) async {
    const finding = BehaviorFinding(
      code: 'D01',
      name: 'İsme Tepki Verme',
      detected: true,
      latencySec: 0.95,
      evidenceTimeframe: '00:04 – 00:08',
      level: AwarenessLevel.green,
      explanation: 'Seslenmeden sonra yetişkine yönelim ve bakış gözlendi.',
      metrics: {
        'call_text': 'Mert.',
        'call_start_s': 4.05,
        'asr_start_s': 3.30,
        'onset_shift_ms': 750,
        'peak_delta_deg': 26.4,
        'hold_s': 1.45,
        'expected_adult_side': 'sol',
        'turn_direction': 'yetiskine_dogru',
        'window_coverage': 0.92,
        'speaker_detection': {
          'status': 'matched',
          'matched_id': 'adult_1',
          'candidates': [
            {'person_id': 'adult_1', 'correlation': 0.65},
          ],
        },
        'gaze_verification': {
          'adult_fraction': 0.64,
          'gaze_confirmed': true,
        },
      },
    );

    await tester.pumpWidget(
      const MaterialApp(
        home: Scaffold(
          body: SingleChildScrollView(
            child: ExpandableFindingCard(finding: finding),
          ),
        ),
      ),
    );

    // Açmak için karta dokun
    await tester.tap(find.text('İsme Tepki Verme'));
    await tester.pumpAndSettle();

    expect(
      find.byKey(const ValueKey('finding-technical-evidence-D01')),
      findsOneWidget,
    );
    expect(find.text('Teknik Kanıt ve Ölçümler'), findsOneWidget);
    expect(find.textContaining('+750 ms', findRichText: true), findsOneWidget);
    expect(find.textContaining('%64', findRichText: true), findsOneWidget);
    expect(find.textContaining('adult_1', findRichText: true), findsOneWidget);
    expect(find.textContaining('26.4°', findRichText: true), findsOneWidget);
  });

  testWidgets('ExpandableFindingCard renders list adult_gesture_support, Grounding DINO, 6DRepNet360, and D04 VLM chips', (
    tester,
  ) async {
    const d08 = BehaviorFinding(
      code: 'D08',
      name: 'Sözel Yönergeyi Yerine Getirme',
      detected: false,
      evidenceTimeframe: '01:09 – 01:17',
      level: AwarenessLevel.inconclusive,
      explanation: 'Yetişkin jest desteği saptandı.',
      metrics: {
        'instruction_text': 'Arabayı bana ver.',
        'adult_gesture_support': ['isaret'],
        'object_verification': {
          'verified': true,
          'best_label': 'red toy car',
          'best_score': 0.74,
        },
        'headpose_recovery': {
          'backend': '6DRepNet360',
          'original_mp_coverage': 0.22,
        },
      },
    );
    const d04 = BehaviorFinding(
      code: 'D04',
      name: 'Hayali Oyun (Mış Gibi Yapma)',
      detected: true,
      evidenceTimeframe: '01:16 – 01:23',
      level: AwarenessLevel.green,
      explanation: 'Bebeğe fincanla içirme taklidi gözlendi.',
      metrics: {
        'vlm_model': 'ollama:qwen2.5vl:3b',
        'interaction_type': 'pretend_feeding',
        'vlm_confidence': 0.86,
        'visible_objects': ['baby_doll', 'toy_cup'],
      },
    );

    await tester.pumpWidget(
      const MaterialApp(
        home: Scaffold(
          body: SingleChildScrollView(
            child: Column(
              children: [
                ExpandableFindingCard(finding: d08),
                ExpandableFindingCard(finding: d04),
              ],
            ),
          ),
        ),
      ),
    );

    expect(find.byIcon(Icons.auto_awesome_rounded), findsOneWidget);
    await tester.tap(find.text('Sözel Yönergeyi Yerine Getirme'));
    await tester.tap(find.text('Hayali Oyun (Mış Gibi Yapma)'));
    await tester.pumpAndSettle();

    expect(find.textContaining('Jest desteği saptandı (işaret)', findRichText: true), findsOneWidget);
    expect(find.textContaining('red toy car (%74)', findRichText: true), findsOneWidget);
    expect(find.textContaining('6DRepNet360 (ham %22)', findRichText: true), findsOneWidget);
    expect(find.textContaining('ollama:qwen2.5vl:3b', findRichText: true), findsOneWidget);
    expect(find.textContaining('baby_doll, toy_cup', findRichText: true), findsOneWidget);
  });

  testWidgets(
    'VideoAnalysisScreen switches Original/Annotated video without losing findings and seeks speech stimuli',
    (tester) async {
      await tester.binding.setSurfaceSize(const Size(900, 1400));
      addTearDown(() => tester.binding.setSurfaceSize(null));

      await tester.pumpWidget(
        MaterialApp(
          home: VideoAnalysisScreen(
            pickVideo: (_) async => XFile('mert_test.mp4'),
            analyzeVideo: (file, {onStage}) async {
              onStage?.call('analyzing_video');
              return {
                'schemaVersion': 'wp5-awareness-1.0',
                'overallLevel': 'green',
                'summary': 'Değerlendirilen davranışlarda belirgin uyarı göstergesi gözlenmedi. Bu sonuç tanı değildir.',
                'annotatedVideoUrl': '/api/analysis/jobs/11111111-1111-1111-1111-111111111111/annotated-video',
                'gaze': {'status': 'ok', 'device': 'cuda', 'sample_count': 220},
                'speech': {
                  'status': 'ok',
                  'stimuli': [
                    {
                      'card_id': 'D01',
                      'text': 'Mert.',
                      'start_s': 4.05,
                      'asr_start_s': 3.30,
                      'onset_shift_ms': 750,
                    },
                    {
                      'card_id': 'D02',
                      'text': 'Bak!',
                      'start_s': 31.20,
                      'asr_start_s': 30.90,
                      'onset_shift_ms': 300,
                    },
                  ],
                },
                'findings': [
                  {
                    'code': 'D01',
                    'name': 'İsme Tepki Verme',
                    'detected': true,
                    'level': 'green',
                    'latencySec': 0.95,
                    'startSeconds': 4.05,
                    'endSeconds': 8.20,
                    'evidenceTimeframe': '00:04 – 00:08',
                    'explanation': 'Çocuk yetişkine döndü ve PaGE ile bakış doğrulandı.',
                    'metrics': {
                      'call_text': 'Mert.',
                      'onset_shift_ms': 750,
                      'gaze_verification': {
                        'adult_fraction': 0.64,
                        'gaze_confirmed': true,
                      },
                    },
                  },
                  {
                    'code': 'D02',
                    'name': 'İşaret Edilen Hedefe Yönelme',
                    'detected': true,
                    'level': 'green',
                    'latencySec': 1.2,
                    'evidenceTimeframe': '00:31 – 00:36',
                    'explanation': 'İşaret edilen hedefe bakış gözlendi.',
                    'metrics': {
                      'pointing_side': 'sag',
                      'direction_match': true,
                      'gaze_target': {
                        'oranlar': {'hedef': 0.54, 'parmak': 0.0, 'diger': 0.2},
                        'hedeften_yetiskine_dondu': true,
                      },
                    },
                  },
                ],
              };
            },
          ),
        ),
      );
      await tester.pumpAndSettle();

      // 1. Galeriden video seç
      await tester.tap(find.byKey(const ValueKey('video-source-button')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Galeri'));
      await tester.pumpAndSettle();
      expect(find.text('mert_test.mp4'), findsOneWidget);

      // 2. Otonom analizi başlat
      final analyzeBtn = find.text('Seçilen videodan analiz iste');
      await tester.ensureVisible(analyzeBtn);
      await tester.tap(analyzeBtn);
      await tester.pumpAndSettle();

      // 3. Sonuçlar ve Orijinal / İşaretli seçici göründü
      expect(find.byKey(const ValueKey('video-mode-switcher')), findsOneWidget);
      expect(find.byType(ExpandableFindingCard), findsNWidgets(2));
      expect(find.byKey(const ValueKey('speech-stimuli-card')), findsOneWidget);

      // 4. İşaretli Analiz Videosu moduna geç
      final annotatedBtn = find.byKey(const ValueKey('video-mode-annotated'));
      await tester.ensureVisible(annotatedBtn);
      await tester.tap(annotatedBtn);
      await tester.pumpAndSettle();

      expect(platform.sources.last.sourceType, DataSourceType.network);
      expect(
        platform.sources.last.uri,
        contains('/api/analysis/jobs/11111111-1111-1111-1111-111111111111/annotated-video'),
      );
      // Bulgular ve sonuç kartı korunmuş olmalı
      expect(find.byType(ExpandableFindingCard), findsNWidgets(2));

      // 5. Orijinal Video moduna geri dön
      final origBtn = find.byKey(const ValueKey('video-mode-original'));
      await tester.ensureVisible(origBtn);
      await tester.tap(origBtn);
      await tester.pumpAndSettle();
      expect(platform.sources.last.sourceType, DataSourceType.file);
      expect(find.byType(ExpandableFindingCard), findsNWidgets(2));

      // 6. Ses ve konuşma zamanları kartını açıp satıra dokun -> 4050 ms'ye seek etmeli
      final speechToggle = find.byKey(const ValueKey('speech-stimuli-toggle'));
      await tester.ensureVisible(speechToggle);
      await tester.tap(speechToggle);
      await tester.pumpAndSettle();
      expect(find.text('"Mert."'), findsOneWidget);
      expect(find.textContaining('+750 ms'), findsOneWidget);

      final mertRow = find.text('"Mert."');
      await tester.ensureVisible(mertRow);
      await tester.tap(mertRow);
      await tester.pumpAndSettle();
      expect(platform.calls, contains(matches(RegExp(r'^seek:\d+:4050$'))));

      // Temiz kapatma
      await tester.pumpWidget(const SizedBox.shrink());
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets(
    'ExpandableFindingCard renders VLM-verified D06 clapping without contradicting Çocuk 0 and D07 side-profile VLM recovery',
    (tester) async {
      const d06 = BehaviorFinding(
        code: 'D06',
        name: 'Basit Motor Hareketi Taklit Etme',
        detected: true,
        latencySec: 0.70,
        evidenceTimeframe: '00:57 – 01:09',
        level: AwarenessLevel.green,
        explanation: 'Yetişkinin el çırpmasını takiben çocukta el çırpma taklidi gözlendi (yerel VLM doğrulamalı).',
        metrics: {
          'adult_claps': 2,
          'adult_model_source': 'side_profile_vlm_candidate',
          'child_claps': 0,
          'vlm_adult_verification': {
            'adult_clapping': true,
            'confidence': 0.90,
            'model': 'ollama:qwen2.5vl:3b',
          },
          'vlm_child_verification': {
            'child_clapping': true,
            'confidence': 0.85,
            'model': 'ollama:qwen2.5vl:3b',
          },
        },
      );
      const d07 = BehaviorFinding(
        code: 'D07',
        name: 'Gülümsemeye Karşılık Verme',
        detected: true,
        latencySec: 2.33,
        evidenceTimeframe: '01:12 – 01:18',
        level: AwarenessLevel.green,
        explanation: 'Yan profildeki yetişkinin sıcak gülümsemesi yerel VLM ile doğrulandı.',
        metrics: {
          'child_smile_delta': 0.48,
          'side_profile_vlm_recovery': {
            'confirmed': true,
            'confidence': 0.88,
            'model': 'ollama:qwen2.5vl:3b',
          },
        },
      );

      await tester.pumpWidget(
        const MaterialApp(
          home: Scaffold(
            body: SingleChildScrollView(
              child: Column(
                children: [
                  ExpandableFindingCard(finding: d06),
                  ExpandableFindingCard(finding: d07),
                ],
              ),
            ),
          ),
        ),
      );

      await tester.tap(find.text('Basit Motor Hareketi Taklit Etme'));
      await tester.tap(find.text('Gülümsemeye Karşılık Verme'));
      await tester.pumpAndSettle();

      expect(
        find.textContaining('Yetişkin VLM doğrulamalı · Çocuk VLM doğrulamalı', findRichText: true),
        findsOneWidget,
      );
      expect(find.textContaining('Çocuk 0', findRichText: true), findsNothing);
      expect(find.textContaining('çocuk el çırpma (%85)', findRichText: true), findsOneWidget);
      expect(find.textContaining('yan profil gülümseme (%88)', findRichText: true), findsOneWidget);
    },
  );

  testWidgets(
    'Tapping a timestamp in findings or speech stimuli scrolls smoothly back up to the video player',
    (tester) async {
      await tester.binding.setSurfaceSize(const Size(390, 680));
      addTearDown(() => tester.binding.setSurfaceSize(null));

      await tester.pumpWidget(
        MaterialApp(
          home: VideoAnalysisScreen(
            pickVideo: (_) async => XFile('mert_scroll_test.mp4'),
            analyzeVideo: (file, {onStage}) async {
              return {
                'schemaVersion': 'wp5-awareness-1.0',
                'overallLevel': 'green',
                'summary': 'Değerlendirilen davranışlarda belirgin uyarı göstergesi gözlenmedi. Bu sonuç tanı değildir.',
                'annotatedVideoUrl': '/api/analysis/jobs/22222222-2222-2222-2222-222222222222/annotated-video',
                'speech': {
                  'status': 'ok',
                  'stimuli': [
                    {
                      'card_id': 'D01',
                      'text': 'Mert.',
                      'start_s': 4.05,
                    },
                  ],
                },
                'findings': [
                  {
                    'code': 'D01',
                    'name': 'İsme Tepki Verme',
                    'detected': true,
                    'level': 'green',
                    'latencySec': 0.95,
                    'startSeconds': 4.05,
                    'endSeconds': 8.20,
                    'evidenceTimeframe': '00:04 – 00:08',
                    'explanation': 'Seslenme sonrası çocuk yetişkine döndü.',
                    'metrics': {'call_text': 'Mert.'},
                  },
                  {
                    'code': 'D02',
                    'name': 'İşaret Edilen Hedefe Yönelme',
                    'detected': true,
                    'level': 'green',
                    'latencySec': 1.2,
                    'startSeconds': 31.2,
                    'endSeconds': 36.0,
                    'evidenceTimeframe': '00:31 – 00:36',
                    'explanation': 'İşaret edilen hedefe bakış gözlendi.',
                  },
                ],
              };
            },
          ),
        ),
      );
      await tester.pumpAndSettle();

      // 1. Video seç ve analizi çalıştır
      final sourceBtn = find.byKey(const ValueKey('video-source-button'));
      await tester.ensureVisible(sourceBtn);
      await tester.tap(sourceBtn);
      await tester.pumpAndSettle();
      await tester.tap(find.text('Galeri'));
      await tester.pumpAndSettle();

      final analyzeBtn = find.text('Seçilen videodan analiz iste');
      await tester.ensureVisible(analyzeBtn);
      await tester.tap(analyzeBtn);
      await tester.pumpAndSettle();

      // 2. Sayfayı en alta (Ses ve Konuşma Zamanları kartına) kaydır
      final scrollView = tester.widget<SingleChildScrollView>(
        find.byType(SingleChildScrollView),
      );
      final scrollCtrl = scrollView.controller!;
      final speechToggle = find.byKey(const ValueKey('speech-stimuli-toggle'));
      await tester.ensureVisible(speechToggle);
      await tester.tap(speechToggle);
      await tester.pumpAndSettle();

      final mertRow = find.text('"Mert."');
      await tester.ensureVisible(mertRow);
      await tester.pumpAndSettle();

      final offsetBeforeTap = scrollCtrl.offset;
      expect(offsetBeforeTap, greaterThan(250));

      // 3. Zaman damgasına dokun -> hem 4050 ms'ye gitmeli hem video oynatıcıya yukarı kaymalı
      await tester.tap(mertRow);
      await tester.pumpAndSettle();

      expect(platform.calls, contains(matches(RegExp(r'^seek:\d+:4050$'))));
      expect(scrollCtrl.offset, lessThan(offsetBeforeTap - 150));

      await tester.pumpWidget(const SizedBox.shrink());
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
    },
  );
}
