import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:neuro_awareness_app/screens/guided_video_screen.dart';
import 'package:neuro_awareness_app/screens/synthetic_video_studio_screen.dart';
import 'package:neuro_awareness_app/theme/app_theme.dart';
import 'package:shared_preferences/shared_preferences.dart';

void main() {
  testWidgets('Segment review can stop before the next paid segment', (
    tester,
  ) async {
    SharedPreferences.setMockInitialValues({
      'guided-video:http://127.0.0.1:8000': 'review-project',
    });
    var stopped = false;
    Map<String, dynamic>? decision;
    final client = MockClient((request) async {
      if (request.url.path.endsWith('/segment-review')) {
        decision = jsonDecode(request.body) as Map<String, dynamic>;
        stopped = true;
      }
      return http.Response.bytes(
        utf8.encode(
          jsonEncode({
            'id': 'review-project',
            'state': 'REVIEW_REQUIRED',
            'attempts': 1,
            'simulated': false,
            'context': {
              'guided': {
                'request': {'sceneContext': 'Ege ve annesi oyun oynuyor.'},
                'planState': 'ready',
                'plan': {
                  'duration': 135,
                  'imagePrompt': 'Opening',
                  'videoPrompt': 'Video',
                  'cues': [],
                },
                'autoChain': {
                  'status': stopped ? 'stopped' : 'reviewing',
                  'totalSegments': 3,
                  'segmentIndex': 0,
                  if (stopped) 'stopReason': 'segment_quality_rejected',
                },
              },
            },
            'operations': [
              {
                'id': 'review-op',
                'state': 'REVIEW_REQUIRED',
                'data': {
                  'inspection': {'technicalPassed': true},
                },
              },
            ],
          }),
        ),
        200,
      );
    });
    tester.view.physicalSize = const Size(1000, 1800);
    tester.view.devicePixelRatio = 1;
    addTearDown(() {
      tester.view.resetPhysicalSize();
      tester.view.resetDevicePixelRatio();
    });
    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.light,
        home: GuidedVideoScreen(
          request: const {'sceneContext': 'Ege ve annesi oyun oynuyor.'},
          accessKey: 'test-key',
          client: client,
          resolveServerUrl: () async => 'http://127.0.0.1:8000',
        ),
      ),
    );
    await tester.tap(find.byKey(const ValueKey('guided-open-last')));
    await tester.pumpAndSettle();
    expect(
      find.byKey(const ValueKey('guided-preview-segment')),
      findsOneWidget,
    );
    expect(
      find.byKey(const ValueKey('guided-approve-segment')),
      findsOneWidget,
    );
    expect(find.byKey(const ValueKey('guided-quick-accept')), findsNothing);
    await tester.tap(find.byKey(const ValueKey('guided-stop-chain')));
    await tester.pumpAndSettle();
    expect(decision, {'operationId': 'review-op', 'decision': 'stop'});
    expect(find.byKey(const ValueKey('guided-approve-segment')), findsNothing);
    expect(
      find.text('Parça reddedildi. Sonraki parçalar başlatılmadı.'),
      findsOneWidget,
    );
  });

  testWidgets('Scenario edits open a new draft and prepare only its plan', (
    tester,
  ) async {
    const root = '/api/video-production';
    const originalRequest = {
      'requestVersion': '3.0',
      'behaviors': [
        {'behaviorId': 'D01', 'cardVersion': '0.2'},
      ],
      'ageGroup': {'contractVersion': '1.0', 'id': '24_36'},
      'sceneContext': 'Deniz annesiyle oturuyor.',
      'additionalInstructions': 'Sabit kamera.',
    };
    SharedPreferences.setMockInitialValues({
      'guided-video:http://127.0.0.1:8000': 'previous',
    });
    final calls = <String>[];
    Map<String, dynamic>? submitted;
    var ready = false;
    http.Response response(Object body) =>
        http.Response.bytes(utf8.encode(jsonEncode(body)), 200);
    Map<String, dynamic> project(String id) => {
      'id': id,
      'state': 'DRAFT',
      'context': {
        'guided': {
          'request': id == 'previous' ? originalRequest : submitted!['request'],
          'seconds': 135,
          if (id == 'revision') 'deferImage': true,
          if (id == 'revision' && ready) 'planState': 'ready',
          if (id == 'revision' && ready)
            'plan': {
              'duration': 135,
              'imagePrompt': 'All family members in a wide shot.',
              'videoPrompt': 'The mother calls Deniz once.',
              'cues': [],
            },
        },
      },
      'operations': [],
    };
    final client = MockClient((req) async {
      final path = req.url.path;
      calls.add('${req.method} $path');
      switch (path) {
        case '$root/guided/config':
          return response({'geminiEnabled': true});
        case '$root/projects/previous':
          return response(project('previous'));
        case '$root/guided/projects':
          submitted = jsonDecode(req.body) as Map<String, dynamic>;
          return response(project('revision'));
        case '$root/guided/projects/revision/plan':
          ready = true;
          return response(project('revision'));
        case '$root/projects/revision':
          return response(project('revision'));
        default:
          fail('Unexpected request $path');
      }
    });
    tester.view.physicalSize = const Size(1000, 1800);
    tester.view.devicePixelRatio = 1;
    addTearDown(() {
      tester.view.resetPhysicalSize();
      tester.view.resetDevicePixelRatio();
    });
    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.light,
        home: GuidedVideoScreen(
          request: originalRequest,
          accessKey: 'test-key',
          client: client,
          resolveServerUrl: () async => 'http://127.0.0.1:8000',
        ),
      ),
    );
    await tester.tap(find.byKey(const ValueKey('guided-open-last')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('guided-edit-scene')));
    await tester.pumpAndSettle();
    await tester.enterText(
      find.byKey(const ValueKey('guided-edit-scene-input')),
      'Deniz, annesi ve babası halıda.',
    );
    await tester.tap(find.text('Yeni Planı Hazırla'));
    await tester.pumpAndSettle();
    expect(submitted, {
      'request': {
        ...originalRequest,
        'sceneContext': 'Deniz, annesi ve babası halıda.',
      },
      'seconds': 135,
      'deferImage': true,
    });
    expect(calls.where((call) => call.startsWith('POST ')), [
      'POST $root/guided/projects',
      'POST $root/guided/projects/revision/plan',
    ]);
    expect(find.byKey(const ValueKey('guided-generate-image')), findsOneWidget);
  });

  testWidgets(
    'GuidedVideoScreen previews budget, regenerates with note, produces and continues',
    (tester) async {
      SharedPreferences.setMockInitialValues({
        'user_gemini_api_key': 'test-local-gemini-key-do-not-leak-1234',
      });
      final calls = <String>[];
      final geminiHeaderPaths = <String>[];
      Map<String, dynamic>? regenPayload;
      Map<String, dynamic>? continuePayload;
      var imageHash = 'hash-1';
      var projectState = <String, dynamic>{};

      Map<String, dynamic> makeProject({
        String id = 'proj-1',
        bool withPlan = false,
        bool withImage = false,
        String? opState,
        bool isContinuation = false,
      }) => {
        'id': id,
        'state': opState == 'ACCEPTED' ? 'COMPLETED' : 'DRAFT',
        'simulated': false,
        'attempts': opState == null ? 0 : 1,
        'referenceImage': withImage
            ? {'hash': imageHash, 'origin': 'gemini-generated'}
            : null,
        'sharedBudget': {
          'limitMinor': 10000,
          'reservedMinor': 160,
          'remainingMinor': 9840,
          'estimatedMinor': 160,
          'confirmedMinor': 0,
          'attempts': opState == null ? 0 : 1,
        },
        'context': {
          'guided': {
            'request': {
              'sceneContext':
                  'Deniz halıda bloklarla oynarken annesi adını söyler.',
            },
            'planState': withPlan ? 'ready' : null,
            'image': withImage ? 'ready' : null,
            'stageAttempts': withImage
                ? {
                    'image': {'count': imageHash == 'hash-1' ? 1 : 2},
                  }
                : null,
            'continuationOf': isContinuation ? {'projectId': 'proj-1'} : null,
            'plan': withPlan
                ? {
                    'duration': 24,
                    'imagePrompt': 'Wide 16:9 opening photograph.',
                    'videoPrompt': 'Generate 24 seconds continuous shot.',
                    'cues': [
                      {
                        'behaviorId': 'D01',
                        'start': 3,
                        'end': 4,
                        'observeUntil': 14,
                        'target': 'mother',
                      },
                    ],
                  }
                : null,
          },
        },
        'operations': opState == null
            ? []
            : [
                {
                  'id': 'op-1',
                  'state': opState,
                  'quote': {
                    'eventId': 'ev-1',
                    'estimateMinor': 160,
                    'ceilingMinor': 160,
                  },
                  'data': {
                    'inspection': {
                      'id': 'insp-1',
                      'technicalPassed': true,
                      'checks': [],
                    },
                  },
                },
              ],
      };

      http.Response jsonOk(Object data) => http.Response.bytes(
        utf8.encode(jsonEncode(data)),
        200,
        headers: {'content-type': 'application/json; charset=utf-8'},
      );

      final client = MockClient((req) async {
        calls.add('${req.method} ${req.url.path}');
        if (req.headers.containsKey('x-gemini-api-key')) {
          geminiHeaderPaths.add(req.url.path);
        }
        final path = req.url.path;
        if (path.endsWith('/guided/config')) {
          return jsonOk({
            'geminiEnabled': true,
            'aiReady': true,
            'allowClientGeminiKey': false,
            'maxImageGenerations': 5,
          });
        }
        if (path.endsWith('/guided/projects') && req.method == 'POST') {
          final body = jsonDecode(req.body) as Map<String, dynamic>;
          expect(body.containsKey('budgetMinor'), isFalse);
          projectState = makeProject();
          return jsonOk(projectState);
        }
        if (path.endsWith('/plan')) {
          projectState = makeProject(withPlan: true);
          return jsonOk(projectState);
        }
        if (path.endsWith('/image')) {
          final body = jsonDecode(req.body) as Map<String, dynamic>;
          if (body['regenerate'] == true) {
            regenPayload = body;
            imageHash = 'hash-2';
          }
          projectState = makeProject(withPlan: true, withImage: true);
          return jsonOk(projectState);
        }
        if (path.endsWith('/produce')) {
          projectState = makeProject(
            withPlan: true,
            withImage: true,
            opState: 'ACCEPTED',
          );
          return jsonOk(projectState);
        }
        if (path.endsWith('/continue')) {
          continuePayload = jsonDecode(req.body) as Map<String, dynamic>;
          projectState = makeProject(
            id: 'proj-2',
            withPlan: true,
            withImage: true,
            opState: 'REVIEW_REQUIRED',
            isContinuation: true,
          );
          return jsonOk(projectState);
        }
        if (path.contains('/projects/') && req.method == 'GET') {
          return jsonOk(projectState);
        }
        return http.Response(jsonEncode({'code': 'unexpected'}), 404);
      });

      tester.view.physicalSize = const Size(1000, 1800);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(() {
        tester.view.resetPhysicalSize();
        tester.view.resetDevicePixelRatio();
      });

      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.light,
          home: GuidedVideoScreen(
            request: const {
              'requestVersion': '3.0',
              'behaviors': [
                {'behaviorId': 'D01', 'cardVersion': '0.2'},
              ],
              'ageGroup': {'contractVersion': '1.0', 'id': '24_36'},
              'sceneContext':
                  'Deniz halıda bloklarla oynarken annesi adını söyler.',
            },
            accessKey: 'test-key',
            client: client,
            resolveServerUrl: () async => 'http://127.0.0.1:8000',
          ),
        ),
      );

      // Zero cost/budget/token UI exposed to the user.
      expect(find.textContaining('USD'), findsNothing);
      expect(find.textContaining('bütçe'), findsNothing);
      expect(find.textContaining('rezerv'), findsNothing);
      expect(find.textContaining('token'), findsNothing);

      final listScroll = find.byType(Scrollable).first;

      // 1 kart seçildiğinde şablon modu otomatik kapalı kalır (9 yuva dolmayacağı için); serbest akış doğrudan hazır.
      expect(
        find.byKey(const ValueKey('guided-duration-input')),
        findsOneWidget,
      );

      // Step 1 -> Prepare plan + opening image
      await tester.scrollUntilVisible(
        find.byKey(const ValueKey('guided-prepare-button')),
        200,
        scrollable: listScroll,
      );
      await tester.tap(find.byKey(const ValueKey('guided-prepare-button')));
      await tester.pumpAndSettle();

      await tester.scrollUntilVisible(
        find.byKey(const ValueKey('guided-produce-button')),
        200,
        scrollable: listScroll,
      );
      expect(
        find.byKey(const ValueKey('guided-produce-button')),
        findsOneWidget,
      );
      expect(find.textContaining('USD'), findsNothing);
      expect(find.textContaining('rezerv'), findsNothing);

      // Step 2 -> Regenerate image with a revision note
      await tester.scrollUntilVisible(
        find.byKey(const ValueKey('guided-image-revision-input')),
        200,
        scrollable: listScroll,
      );
      await tester.enterText(
        find.byKey(const ValueKey('guided-image-revision-input')),
        'Anne biraz daha geride dursun',
      );
      await tester.scrollUntilVisible(
        find.byKey(const ValueKey('guided-regenerate-image')),
        200,
        scrollable: listScroll,
      );
      await tester.tap(find.byKey(const ValueKey('guided-regenerate-image')));
      await tester.pumpAndSettle();
      expect(regenPayload, {
        'regenerate': true,
        'revisionNote': 'Anne biraz daha geride dursun',
      });

      // Step 2 -> One-click produce (no separate quote/approve clicks)
      await tester.scrollUntilVisible(
        find.byKey(const ValueKey('guided-produce-button')),
        200,
        scrollable: listScroll,
      );
      await tester.tap(find.byKey(const ValueKey('guided-produce-button')));
      await tester.pumpAndSettle();
      expect(
        calls,
        contains('POST /api/video-production/guided/projects/proj-1/produce'),
      );
      expect(calls.where((c) => c.contains('/quotes')), isEmpty);
      await tester.scrollUntilVisible(
        find.byKey(const ValueKey('guided-open-video')),
        200,
        scrollable: listScroll,
      );
      expect(find.byKey(const ValueKey('guided-open-video')), findsOneWidget);

      // Step 3 -> Expand "Son Kareden Sahneyi Uzat" and continue
      await tester.scrollUntilVisible(
        find.byKey(const ValueKey('guided-continue-section')),
        200,
        scrollable: listScroll,
      );
      await tester.tap(find.byKey(const ValueKey('guided-continue-section')));
      await tester.pumpAndSettle();
      await tester.scrollUntilVisible(
        find.byKey(const ValueKey('guided-continuation-prompt')),
        200,
        scrollable: listScroll,
      );
      await tester.enterText(
        find.byKey(const ValueKey('guided-continuation-prompt')),
        'Çocuk bloğu bırakır ve oyuna döner.',
      );
      await tester.scrollUntilVisible(
        find.byKey(const ValueKey('guided-continue-button')),
        200,
        scrollable: listScroll,
      );
      await tester.tap(find.byKey(const ValueKey('guided-continue-button')));
      await tester.pumpAndSettle();
      expect(continuePayload, {
        'continuationPrompt': 'Çocuk bloğu bırakır ve oyuna döner.',
        'seconds': 8,
        'autoProduce': true,
      });
      // When server does not enable client Gemini key forwarding, never leak it on any request.
      expect(geminiHeaderPaths, isEmpty);
    },
  );

  testWidgets(
    'GuidedVideoScreen default 3 x 45 s template sends cards with profiles and needs no Gemini plan',
    (tester) async {
      SharedPreferences.setMockInitialValues({});
      Map<String, dynamic>? createBody;
      final paths = <String>[];
      http.Response jsonOk(Object data) => http.Response.bytes(
        utf8.encode(jsonEncode(data)),
        200,
        headers: {'content-type': 'application/json; charset=utf-8'},
      );
      final project = <String, dynamic>{
        'id': 'proj-t',
        'state': 'DRAFT',
        'simulated': true,
        'attempts': 0,
        'context': {
          'guided': {
            'request': {'sceneContext': 'Evde oyun.'},
            'planState': 'ready',
            'plan': {
              'duration': 135,
              'source': 'template',
              'imagePrompt': 'Opening',
              'videoPrompt': 'Video',
              'cues': [],
              'segments': [{}, {}, {}],
            },
          },
        },
        'operations': [],
      };
      final client = MockClient((req) async {
        paths.add(req.url.path);
        expect(req.headers.containsKey('x-gemini-api-key'), isFalse);
        if (req.url.path.endsWith('/guided/config')) {
          return jsonOk({
            'geminiEnabled': false,
            'aiReady': false,
            'imageReady': false,
            'allowClientGeminiKey': false,
            'maxImageGenerations': 5,
          });
        }
        if (req.method == 'POST' && req.url.path.endsWith('/guided/projects')) {
          createBody = jsonDecode(req.body) as Map<String, dynamic>;
        }
        return jsonOk(project);
      });
      tester.view.physicalSize = const Size(1000, 2400);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(() {
        tester.view.resetPhysicalSize();
        tester.view.resetDevicePixelRatio();
      });
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.light,
          home: GuidedVideoScreen(
            request: const {
              'requestVersion': '3.0',
              'behaviors': [
                {'behaviorId': 'D01', 'cardVersion': '0.2'},
                {'behaviorId': 'D02', 'cardVersion': '0.2'},
                {'behaviorId': 'D06', 'cardVersion': '0.2'},
                {'behaviorId': 'D05', 'cardVersion': '0.2'},
                {'behaviorId': 'D09', 'cardVersion': '0.2'},
                {'behaviorId': 'D07', 'cardVersion': '0.2'},
                {'behaviorId': 'D08', 'cardVersion': '0.2'},
                {'behaviorId': 'D10', 'cardVersion': '0.2'},
              ],
              'ageGroup': {'contractVersion': '1.0', 'id': '24_36'},
              'sceneContext': 'Evde oyun.',
            },
            accessKey: 'test-key',
            client: client,
            resolveServerUrl: () async => 'http://127.0.0.1:8000',
          ),
        ),
      );
      // Şablon modu varsayılan kapalıdır; serbest süre alanı görünür.
      expect(find.byKey(const ValueKey('guided-duration-input')), findsOneWidget);
      await tester.tap(find.byKey(const ValueKey('guided-template-switch')));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('guided-duration-input')), findsNothing);
      await tester.tap(
        find.descendant(
          of: find.byKey(const ValueKey('guided-template-profile-D07')),
          matching: find.text('Atipik'),
        ),
      );
      await tester.pumpAndSettle();
      // Görsel otomatik üretilemiyor → kendi görselini yükleme yolu.
      await tester.tap(find.text('Başlangıç görselini otomatik üret'));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('guided-prepare-button')));
      await tester.pumpAndSettle();
      // D10 otomatik olarak D08 öncesine sıralanır.
      expect(createBody?['template'], {
        'childName': 'Deniz',
        'pronoun': 'she',
        'adult': 'father',
        'target': 'the red ball on the white shelf behind them',
        'cards': [
          ['D01', 'tipik'],
          ['D02', 'tipik'],
          ['D06', 'tipik'],
          ['D05', 'tipik'],
          ['D09', 'tipik'],
          ['D07', 'atipik'],
          ['D10', 'tipik'],
          ['D08', 'tipik'],
        ],
      });
      expect(createBody?.containsKey('seconds'), isFalse);
      expect(
        paths,
        contains('/api/video-production/guided/projects/proj-t/plan'),
      );
      expect(paths.where((p) => p.endsWith('/image')), isEmpty);
    },
  );

  testWidgets(
    'GuidedVideoScreen forwards client Gemini key only to /plan and /image when explicitly enabled by server',
    (tester) async {
      SharedPreferences.setMockInitialValues({
        'user_gemini_api_key': 'test-allowed-gemini-key-fixture-12345',
      });
      final geminiHeaderPaths = <String>[];
      var projectState = <String, dynamic>{
        'id': 'proj-k',
        'state': 'DRAFT',
        'simulated': false,
        'attempts': 0,
        'referenceImage': {'hash': 'h1', 'origin': 'gemini-generated'},
        'context': {
          'guided': {
            'request': {'sceneContext': 'Evde oyun.'},
            'planState': 'ready',
            'image': 'ready',
            'plan': {
              'duration': 15,
              'imagePrompt': 'Opening',
              'videoPrompt': 'Video',
              'cues': [],
            },
          },
        },
        'operations': [],
      };
      http.Response jsonOk(Object data) => http.Response.bytes(
        utf8.encode(jsonEncode(data)),
        200,
        headers: {'content-type': 'application/json; charset=utf-8'},
      );
      final client = MockClient((req) async {
        if (req.headers.containsKey('x-gemini-api-key')) {
          geminiHeaderPaths.add(req.url.path);
        }
        if (req.url.path.endsWith('/guided/config')) {
          return jsonOk({
            'geminiEnabled': false,
            'aiReady': false,
            'allowClientGeminiKey': true,
            'maxImageGenerations': 5,
          });
        }
        return jsonOk(projectState);
      });
      tester.view.physicalSize = const Size(1000, 1800);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(() {
        tester.view.resetPhysicalSize();
        tester.view.resetDevicePixelRatio();
      });
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.light,
          home: GuidedVideoScreen(
            request: const {
              'requestVersion': '3.0',
              'behaviors': [
                {'behaviorId': 'D01', 'cardVersion': '0.2'},
              ],
              'ageGroup': {'contractVersion': '1.0', 'id': '24_36'},
              'sceneContext': 'Evde oyun.',
            },
            accessKey: 'test-key',
            client: client,
            resolveServerUrl: () async => 'http://127.0.0.1:8000',
          ),
        ),
      );
      // 1 kart seçildiğinde şablon modu otomatik kapalıdır; doğrudan serbest Gemini akışı çalışır.
      await tester.tap(find.byKey(const ValueKey('guided-prepare-button')));
      await tester.pumpAndSettle();
      expect(geminiHeaderPaths, [
        '/api/video-production/guided/projects/proj-k/plan',
        '/api/video-production/guided/projects/proj-k/image',
      ]);
    },
  );

  testWidgets(
    'GuidedVideoScreen syncs /guided/config when reopening a saved project so retrying a failed plan forwards the client Gemini key',
    (tester) async {
      SharedPreferences.setMockInitialValues({
        'user_gemini_api_key': 'test-reopen-gemini-key-fixture-12345',
        'guided-video:http://127.0.0.1:8000': 'proj-saved',
      });
      final geminiHeaderPaths = <String>[];
      var planRetried = false;
      http.Response jsonOk(Object data) => http.Response.bytes(
        utf8.encode(jsonEncode(data)),
        200,
        headers: {'content-type': 'application/json; charset=utf-8'},
      );
      final client = MockClient((req) async {
        if (req.headers.containsKey('x-gemini-api-key')) {
          geminiHeaderPaths.add(req.url.path);
        }
        if (req.url.path.endsWith('/guided/config')) {
          return jsonOk({
            'geminiEnabled': false,
            'aiReady': false,
            'allowClientGeminiKey': true,
            'maxImageGenerations': 5,
          });
        }
        if (req.url.path.endsWith('/plan')) {
          planRetried = true;
        }
        return jsonOk({
          'id': 'proj-saved',
          'state': 'DRAFT',
          'simulated': false,
          'attempts': 0,
          'referenceImage': planRetried
              ? {'hash': 'h2', 'origin': 'gemini-generated'}
              : null,
          'context': {
            'guided': {
              'request': {'sceneContext': 'Evde oyun.'},
              'planState': planRetried ? 'ready' : 'failed',
              'image': planRetried ? 'ready' : null,
              'stageAttempts': {
                'planState': {'count': planRetried ? 2 : 1},
              },
              'plan': planRetried
                  ? {
                      'duration': 15,
                      'imagePrompt': 'Opening',
                      'videoPrompt': 'Video',
                      'cues': [],
                    }
                  : null,
            },
          },
          'operations': [],
        });
      });
      tester.view.physicalSize = const Size(1000, 1800);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(() {
        tester.view.resetPhysicalSize();
        tester.view.resetDevicePixelRatio();
      });
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.light,
          home: GuidedVideoScreen(
            request: const {
              'requestVersion': '3.0',
              'behaviors': [
                {'behaviorId': 'D01', 'cardVersion': '0.2'},
              ],
              'ageGroup': {'contractVersion': '1.0', 'id': '24_36'},
              'sceneContext': 'Evde oyun.',
            },
            accessKey: 'test-key',
            client: client,
            resolveServerUrl: () async => 'http://127.0.0.1:8000',
          ),
        ),
      );
      await tester.tap(find.byKey(const ValueKey('guided-open-last')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Planı Yeniden Hazırla'));
      await tester.pumpAndSettle();
      expect(geminiHeaderPaths, [
        '/api/video-production/guided/projects/proj-saved/plan',
        '/api/video-production/guided/projects/proj-saved/image',
      ]);
    },
  );

  testWidgets(
    'GuidedVideoScreen opens archive list, shows generation elapsed time, and supports 1-click quick accept',
    (tester) async {
      SharedPreferences.setMockInitialValues({});
      var accepted = false;
      http.Response jsonOk(Object data) => http.Response.bytes(
        utf8.encode(jsonEncode(data)),
        200,
        headers: {'content-type': 'application/json; charset=utf-8'},
      );
      Map<String, dynamic> projPayload() => {
        'id': 'proj-arch',
        'state': accepted ? 'COMPLETED' : 'REVIEW_REQUIRED',
        'simulated': false,
        'attempts': 1,
        'referenceImage': {'hash': 'h-arch', 'origin': 'fal-generated'},
        'context': {
          'guided': {
            'request': {
              'sceneContext': 'Arşivdeki 15 sn video.',
              'behaviors': [
                {'behaviorId': 'D01', 'cardVersion': '0.2'},
                {'behaviorId': 'D03', 'cardVersion': '0.2'},
              ],
            },
            'planState': 'ready',
            'image': 'ready',
            'plan': {
              'duration': 15,
              'imagePrompt': 'Opening',
              'videoPrompt': 'Video',
              'cues': [],
            },
          },
        },
        'operations': [
          {
            'id': 'op-arch',
            'state': accepted ? 'ACCEPTED' : 'REVIEW_REQUIRED',
            'quote': {'eventId': 'ev-1'},
            'data': {
              'elapsedMs': 366000,
              'result': {
                'technical': {'durationSeconds': 15.0},
              },
              'inspection': {
                'id': 'insp-1',
                'technicalPassed': true,
                'checks': [],
              },
            },
          },
        ],
      };
      final client = MockClient((req) async {
        if (req.url.path.endsWith('/guided/config')) {
          return jsonOk({'geminiEnabled': true, 'aiReady': true});
        }
        if (req.url.path.endsWith('/guided/projects') && req.method == 'GET') {
          return jsonOk({
            'projects': [
              {
                'id': 'proj-arch',
                'state': 'REVIEW_REQUIRED',
                'behaviors': ['D01'],
                'sceneContext': 'Arşivdeki 15 sn video.',
                'plannedDurationS': 15,
                'actualDurationS': 15.0,
                'hasVideo': true,
                'elapsedMs': 366000,
              },
            ],
          });
        }
        if (req.url.path.endsWith('/reference-image')) {
          return http.Response.bytes(
            base64Decode(
              'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+X2dIAAAAASUVORK5CYII=',
            ),
            200,
            headers: {'content-type': 'image/png'},
          );
        }
        if (req.url.path.endsWith('/accept')) {
          accepted = true;
          return jsonOk(projPayload());
        }
        return jsonOk(projPayload());
      });
      tester.view.physicalSize = const Size(1000, 1800);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(() {
        tester.view.resetPhysicalSize();
        tester.view.resetDevicePixelRatio();
      });
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.light,
          home: GuidedVideoScreen(
            request: const {
              'requestVersion': '3.0',
              'behaviors': [
                {'behaviorId': 'D01', 'cardVersion': '0.2'},
              ],
              'ageGroup': {'contractVersion': '1.0', 'id': '24_36'},
              'sceneContext': 'Evde oyun.',
            },
            accessKey: 'test-key',
            client: client,
            resolveServerUrl: () async => 'http://127.0.0.1:8000',
          ),
        ),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('guided-open-archive')));
      await tester.pumpAndSettle();
      expect(find.text('Arşivdeki 15 sn video.'), findsOneWidget);
      await tester.tap(find.text('Arşivdeki 15 sn video.'));
      await tester.pumpAndSettle();
      expect(find.text('D03'), findsOneWidget);
      expect(find.textContaining('6 dk 06 sn'), findsOneWidget);
      expect(find.byKey(const ValueKey('guided-quick-accept')), findsOneWidget);
      await tester.tap(find.byKey(const ValueKey('guided-quick-accept')));
      await tester.pumpAndSettle();
      expect(
        find.byKey(const ValueKey('guided-continue-section')),
        findsOneWidget,
      );
    },
  );

  testWidgets(
    'GuidedVideoScreen warns in free mode when more than 3 behaviors are packed per 45s segment and clears at 180s',
    (tester) async {
      SharedPreferences.setMockInitialValues({});
      final client = MockClient((req) async {
        return http.Response.bytes(
          utf8.encode(jsonEncode({'geminiEnabled': true, 'aiReady': true})),
          200,
          headers: {'content-type': 'application/json; charset=utf-8'},
        );
      });
      tester.view.physicalSize = const Size(1000, 1800);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(() {
        tester.view.resetPhysicalSize();
        tester.view.resetDevicePixelRatio();
      });
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.light,
          home: GuidedVideoScreen(
            request: {
              'requestVersion': '3.0',
              'behaviors': [
                for (final id in [
                  'D01',
                  'D02',
                  'D03',
                  'D04',
                  'D05',
                  'D06',
                  'D07',
                  'D08',
                  'D09',
                  'D10',
                ])
                  {'behaviorId': id, 'cardVersion': '0.2'},
              ],
              'ageGroup': const {'contractVersion': '1.0', 'id': '24_36'},
              'sceneContext': 'Evde 10 davranışlı doğal oyun.',
            },
            accessKey: 'test-key',
            client: client,
            resolveServerUrl: () async => 'http://127.0.0.1:8000',
          ),
        ),
      );
      await tester.pumpAndSettle();
      // D03/D04 dahil 10 davranışta şablon modu otomatik kapalıdır; doğrudan serbest mod açılır.
      await tester.enterText(
        find.byKey(const ValueKey('guided-duration-input')),
        '135',
      );
      await tester.pumpAndSettle();
      expect(
        find.textContaining('45 sn’lik parçaya 3’ten fazla davranış'),
        findsOneWidget,
      );
      expect(find.textContaining('180 sn seçmeniz'), findsOneWidget);
      await tester.enterText(
        find.byKey(const ValueKey('guided-duration-input')),
        '180',
      );
      await tester.pumpAndSettle();
      expect(
        find.textContaining('45 sn’lik parçaya 3’ten fazla davranış'),
        findsNothing,
      );
    },
  );

  test(
    'GuidedVideoScreen.formatApiError maps all backend and HTTP error codes cleanly to Turkish without budget text',
    () {
      const codes = [
        'guided_revision_invalid',
        'guided_instruction_call_invalid',
        'guided_request_invalid',
        'guided_cards_changed',
        'guided_image_missing',
        'guided_gemini_incomplete',
        'guided_gemini_http_503',
        'guided_openai_http_429',
        'guided_fal_image_http_500',
        'guided_fal_image_download_502',
        'guided_stage_superseded',
        'guided_quote_not_ready',
        'project_stopped',
        'source_content_changed',
        'reference_image_size_invalid',
        'review_evidence_required',
        'video_operation_failed',
      ];
      for (final code in codes) {
        final msg = GuidedVideoScreen.formatApiError(code);
        expect(
          msg.startsWith('İşlem tamamlanamadı'),
          isFalse,
          reason: '$code fell through to generic fallback: $msg',
        );
        expect(msg, isNot(contains('USD')));
        expect(msg.toLowerCase(), isNot(contains('bütçe')));
        expect(msg.toLowerCase(), isNot(contains('rezerv')));
        expect(msg.toLowerCase(), isNot(contains('token')));
      }
    },
  );

  testWidgets(
    'GuidedVideoScreen blocks empty sceneContext locally before calling /guided/projects',
    (tester) async {
      SharedPreferences.setMockInitialValues({});
      final calls = <String>[];
      final client = MockClient((req) async {
        calls.add('${req.method} ${req.url.path}');
        return http.Response.bytes(
          utf8.encode(jsonEncode({'geminiEnabled': true, 'aiReady': true})),
          200,
        );
      });
      tester.view.physicalSize = const Size(1000, 1800);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(() {
        tester.view.resetPhysicalSize();
        tester.view.resetDevicePixelRatio();
      });
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.light,
          home: GuidedVideoScreen(
            request: const {
              'requestVersion': '3.0',
              'behaviors': [
                {'behaviorId': 'D01', 'cardVersion': '0.2'},
              ],
              'ageGroup': {'contractVersion': '1.0', 'id': '24_36'},
              'sceneContext': '   ',
            },
            accessKey: 'test-key',
            client: client,
            resolveServerUrl: () async => 'http://127.0.0.1:8000',
          ),
        ),
      );
      await tester.tap(find.byKey(const ValueKey('guided-prepare-button')));
      await tester.pumpAndSettle();
      expect(calls, isEmpty);
      expect(find.textContaining('Sahne metni boş veya geçersiz'), findsOneWidget);
    },
  );

  testWidgets(
    'SyntheticVideoStudioScreen diverse scene presets populate context cleanly without overflow on narrow 2x text screens',
    (tester) async {
      SharedPreferences.setMockInitialValues({});
      tester.view.physicalSize = const Size(320, 900);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(() {
        tester.view.resetPhysicalSize();
        tester.view.resetDevicePixelRatio();
      });
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.light,
          home: MediaQuery(
            data: const MediaQueryData(
              size: Size(320, 900),
              textScaler: TextScaler.linear(2.0),
            ),
            child: const SyntheticVideoStudioScreen(),
          ),
        ),
      );
      await tester.pumpAndSettle();
      final preset = find.byKey(const ValueKey('studio-scene-preset-kids_table'));
      await tester.ensureVisible(preset);
      await tester.tap(preset);
      await tester.pumpAndSettle();
      final contextField = tester.widget<TextField>(
        find.byKey(const ValueKey('scenario-request-context')),
      );
      expect(contextField.controller!.text, contains('anneannesi'));
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets(
    'GuidedVideoScreen accumulates prior segment totalElapsedMs continuously while segment 2 is running',
    (tester) async {
      SharedPreferences.setMockInitialValues({
        'guided-video:http://127.0.0.1:8000': 'seg2-running',
      });
      final submittedAt = DateTime.now()
          .subtract(const Duration(seconds: 60))
          .millisecondsSinceEpoch;
      final client = MockClient((req) async {
        if (req.url.path.endsWith('/guided/config')) {
          return http.Response.bytes(
            utf8.encode(jsonEncode({'geminiEnabled': true, 'aiReady': true})),
            200,
          );
        }
        return http.Response.bytes(
          utf8.encode(
            jsonEncode({
              'id': 'seg2-running',
              'state': 'RUNNING',
              'attempts': 1,
              'simulated': false,
              'context': {
                'guided': {
                  'request': {'sceneContext': 'Zeynep masa başında.'},
                  'planState': 'ready',
                  'plan': {
                    'duration': 135,
                    'imagePrompt': 'Opening',
                    'videoPrompt': 'Video',
                    'cues': [],
                  },
                  'autoChain': {
                    'status': 'running',
                    'segmentIndex': 1,
                    'totalSegments': 3,
                    'totalElapsedMs': 900000, // 15 dk from segment 1
                  },
                },
              },
              'operations': [
                {
                  'id': 'op-seg2',
                  'state': 'RUNNING',
                  'data': {'submittedAt': submittedAt},
                },
              ],
            }),
          ),
          200,
        );
      });
      tester.view.physicalSize = const Size(1000, 1800);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(() {
        tester.view.resetPhysicalSize();
        tester.view.resetDevicePixelRatio();
      });
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.light,
          home: GuidedVideoScreen(
            request: const {'sceneContext': 'Zeynep masa başında.'},
            accessKey: 'test-key',
            client: client,
            resolveServerUrl: () async => 'http://127.0.0.1:8000',
          ),
        ),
      );
      await tester.tap(find.byKey(const ValueKey('guided-open-last')));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 50));
      // 15 dk (prior) + ~1 dk (current) = 16 dk 00 sn..16 dk 05 sn (never resets to 1 dk).
      expect(find.textContaining('Geçen üretim süresi: 16 dk'), findsOneWidget);
      // Cleanly dispose active timers before test teardown.
      await tester.pumpWidget(const SizedBox.shrink());
    },
  );

  testWidgets(
    'GuidedVideoScreen free mode sends per-card tipik/atipik/belirsiz behaviorProfiles and formats profile errors',
    (tester) async {
      SharedPreferences.setMockInitialValues({});
      expect(
        GuidedVideoScreen.formatApiError('guided_behavior_profiles_invalid'),
        contains('davranış profilleri'),
      );
      expect(
        GuidedVideoScreen.formatApiError('guided_profile_mismatch'),
        contains('Gözlendi / Gözlenmedi / Belirsiz'),
      );
      Map<String, dynamic>? createBody;
      final project = <String, dynamic>{
        'id': 'proj-atipik',
        'state': 'DRAFT',
        'simulated': false,
        'targetSeconds': 45,
        'attempts': 0,
        'operations': const [],
        'context': {
          'guided': {
            'request': {
              'requestVersion': '3.0',
              'behaviors': const [
                {'behaviorId': 'D01', 'cardVersion': '0.2'},
                {'behaviorId': 'D02', 'cardVersion': '0.2'},
                {'behaviorId': 'D07', 'cardVersion': '0.2'},
              ],
              'ageGroup': {'contractVersion': '1.0', 'id': '24_36'},
              'sceneContext': 'Anne ve çocuk masada oynuyor.',
            },
            'behaviorProfiles': const {
              'D01': 'atipik',
              'D02': 'belirsiz',
              'D07': 'atipik',
            },
            'planState': 'ready',
            'plan': {
              'duration': 45,
              'imagePrompt': 'Wide 16:9 candid photo...',
              'videoPrompt': 'Generate 45 seconds...',
              'cues': const [
                {
                  'behaviorId': 'D01',
                  'profile': 'atipik',
                  'start': 4,
                  'end': 5,
                  'observeUntil': 15,
                  'target': 'mother',
                },
                {
                  'behaviorId': 'D02',
                  'profile': 'belirsiz',
                  'start': 18,
                  'end': 19,
                  'observeUntil': 30,
                  'target': 'yellow duck',
                },
              ],
            },
          },
        },
      };
      http.Response jsonUtf8(Object data) => http.Response.bytes(
        utf8.encode(jsonEncode(data)),
        200,
        headers: {'content-type': 'application/json; charset=utf-8'},
      );
      final client = MockClient((req) async {
        if (req.url.path.endsWith('/guided/config')) {
          return jsonUtf8({
            'geminiEnabled': true,
            'aiReady': true,
            'imageReady': true,
            'liveEnabled': true,
          });
        }
        if (req.method == 'POST' &&
            req.url.path.endsWith('/guided/projects')) {
          createBody = jsonDecode(req.body) as Map<String, dynamic>;
          return jsonUtf8(project);
        }
        return jsonUtf8(project);
      });
      tester.view.physicalSize = const Size(1000, 2600);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.reset);

      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.light,
          home: GuidedVideoScreen(
            request: const {
              'requestVersion': '3.0',
              'behaviors': [
                {'behaviorId': 'D01', 'cardVersion': '0.2'},
                {'behaviorId': 'D02', 'cardVersion': '0.2'},
                {'behaviorId': 'D07', 'cardVersion': '0.2'},
              ],
              'ageGroup': {'contractVersion': '1.0', 'id': '24_36'},
              'sceneContext': 'Anne ve çocuk masada oynuyor.',
            },
            accessKey: 'test-key',
            client: client,
            resolveServerUrl: () async => 'http://127.0.0.1:8000',
          ),
        ),
      );
      await tester.pumpAndSettle();

      // Apply 'Tümü Gözlenmedi (Atipik)' preset, then switch D02 to 'Belirsiz'.
      await tester.tap(
        find.byKey(const ValueKey('guided-profile-preset-atipik')),
      );
      await tester.pump();
      await tester.tap(
        find.byKey(const ValueKey('guided-free-profile-D02-belirsiz')),
      );
      await tester.pump();

      await tester.tap(find.byKey(const ValueKey('guided-prepare-button')));
      await tester.pumpAndSettle();

      expect(createBody?['behaviorProfiles'], {
        'D01': 'atipik',
        'D02': 'belirsiz',
        'D07': 'atipik',
      });
      // Active project shows profile badges in hero banner and Step 1 summary.
      expect(find.text('Profil: Karma'), findsOneWidget);
      expect(
        find.byKey(const ValueKey('guided-active-profiles-summary')),
        findsOneWidget,
      );
      expect(find.text('D01: Gözlenmedi'), findsOneWidget);
      expect(find.text('D02: Belirsiz'), findsOneWidget);
    },
  );

  testWidgets(
    'GuidedVideoScreen supports initialProfilePreset and toggling template mode after Belirsiz without crashing',
    (tester) async {
      SharedPreferences.setMockInitialValues({});
      final client = MockClient((req) async => http.Response('{}', 200));
      tester.view.physicalSize = const Size(1000, 2600);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.reset);

      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.light,
          home: GuidedVideoScreen(
            request: const {
              'requestVersion': '3.0',
              'behaviors': [
                {'behaviorId': 'D01', 'cardVersion': '0.2'},
                {'behaviorId': 'D02', 'cardVersion': '0.2'},
                {'behaviorId': 'D05', 'cardVersion': '0.2'},
                {'behaviorId': 'D06', 'cardVersion': '0.2'},
                {'behaviorId': 'D07', 'cardVersion': '0.2'},
                {'behaviorId': 'D09', 'cardVersion': '0.2'},
                {'behaviorId': 'D10', 'cardVersion': '0.2'},
              ],
              'ageGroup': {'contractVersion': '1.0', 'id': '24_36'},
              'sceneContext': 'Mutfakta baba ve çocuk oynuyor.',
            },
            accessKey: 'test-key',
            initialProfilePreset: 'atipik',
            client: client,
            resolveServerUrl: () async => 'http://127.0.0.1:8000',
          ),
        ),
      );
      await tester.pumpAndSettle();

      // initialProfilePreset='atipik' pre-selects Gözlenmedi on all cards.
      final d01AtipikChip = tester.widget<ChoiceChip>(
        find.byKey(const ValueKey('guided-free-profile-D01-atipik')),
      );
      expect(d01AtipikChip.selected, isTrue);

      // Select Belirsiz on D01, then enable 3 x 45 s template mode: must NOT throw AssertionError.
      await tester.tap(
        find.byKey(const ValueKey('guided-free-profile-D01-belirsiz')),
      );
      await tester.pump();
      await tester.tap(find.byKey(const ValueKey('guided-template-switch')));
      await tester.pumpAndSettle();

      expect(
        find.byKey(const ValueKey('guided-template-profile-D01')),
        findsOneWidget,
      );
      expect(
        find.textContaining('Belirsiz seçilen kartlar şablonda Tipik alınır'),
        findsOneWidget,
      );
    },
  );
}
