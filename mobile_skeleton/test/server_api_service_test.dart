import 'dart:convert';
import 'dart:io';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:neuro_awareness_app/models/scenarios_data.dart';
import 'package:neuro_awareness_app/services/server_api_service.dart';

void main() {
  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    ServerApiService.accessKey = '';
  });

  test('accessKey persists via SharedPreferences and formats Bearer authHeaders safely', () async {
    expect(await ServerApiService.getAccessKey(), '');
    expect(ServerApiService.authHeaders(), isEmpty);

    await ServerApiService.setAccessKey('  team-secret-key-2026  ');
    expect(ServerApiService.accessKey, 'team-secret-key-2026');
    expect(await ServerApiService.getAccessKey(), 'team-secret-key-2026');
    expect(
      ServerApiService.authHeaders(),
      equals({'Authorization': 'Bearer team-secret-key-2026'}),
    );
    expect(ServerApiService.defaultVideoAccessKey, 'team-secret-key-2026');

    await ServerApiService.setAccessKey('   ');
    expect(await ServerApiService.getAccessKey(), '');
    expect(ServerApiService.authHeaders(), isEmpty);
  });

  test('normalizeServerUrl defaults local hosts to http and remote domains to https; isSameOrigin enforces origin', () {
    expect(ServerApiService.normalizeServerUrl('localhost:8123/'), 'http://localhost:8123');
    expect(ServerApiService.normalizeServerUrl('127.0.0.1:18088'), 'http://127.0.0.1:18088');
    expect(ServerApiService.normalizeServerUrl('api.example.com/'), 'https://api.example.com');
    expect(ServerApiService.normalizeServerUrl('https://api.example.com///'), 'https://api.example.com');

    expect(
      ServerApiService.isSameOrigin(
        Uri.parse('https://api.example.com:443/api/analysis/jobs/1/annotated-video'),
        Uri.parse('https://api.example.com'),
      ),
      isTrue,
    );
    expect(
      ServerApiService.isSameOrigin(
        Uri.parse('https://evil.example.com/video.mp4'),
        Uri.parse('https://api.example.com'),
      ),
      isFalse,
    );
  });

  test('checkConnection verifies both /health and /api/auth/verify without false positives', () async {
    final mockClient = MockClient((req) async {
      if (req.url.path == '/health') {
        return http.Response(jsonEncode({'status': 'online'}), 200);
      }
      if (req.url.path == '/api/auth/verify') {
        if (req.headers['Authorization'] == 'Bearer valid-key-123456') {
          return http.Response(jsonEncode({'ok': true, 'mode': 'deployment'}), 200);
        }
        return http.Response(jsonEncode({'code': 'team_access_required'}), 401);
      }
      return http.Response('not found', 404);
    });

    final wrongKeyRes = await ServerApiService.checkConnection(
      testUrl: 'https://api.example.com',
      testAccessKey: 'wrong-key',
      client: mockClient,
    );
    expect(wrongKeyRes.isOnline, isTrue);
    expect(wrongKeyRes.authVerified, isFalse);
    expect(wrongKeyRes.isFullyReady, isFalse);

    final validKeyRes = await ServerApiService.checkConnection(
      testUrl: 'https://api.example.com',
      testAccessKey: 'valid-key-123456',
      client: mockClient,
    );
    expect(validKeyRes.isOnline, isTrue);
    expect(validKeyRes.authVerified, isTrue);
    expect(validKeyRes.isFullyReady, isTrue);

    final legacyMock = MockClient((req) async {
      if (req.url.path == '/health') {
        return http.Response(jsonEncode({'status': 'online'}), 200);
      }
      return http.Response('not found', 404);
    });
    final legacyRes = await ServerApiService.checkConnection(
      testUrl: 'https://api.example.com',
      testAccessKey: 'any-key',
      client: legacyMock,
    );
    expect(legacyRes.isOnline, isTrue);
    expect(legacyRes.authVerified, isNull);
    expect(legacyRes.isFullyReady, isFalse);
  });

  test('legacy offline scenario catalog contains no diagnostic or clinical scale claims', () {
    final banned = RegExp(
      r'm-chat|ados-2|yüksek\s+otizm\s+riski|tanısal\s+gösterge|kesin\s+klinik|otizm\s+erken\s+tanı',
      caseSensitive: false,
    );
    for (final scenario in ScenariosRepository.allScenarios) {
      for (final branch in scenario.branches) {
        expect(banned.hasMatch(branch.clinicalOutcome), isFalse, reason: '${scenario.code}: ${branch.clinicalOutcome}');
      }
      for (final group in scenario.ageSpecificBranches.values) {
        for (final branch in group) {
          expect(banned.hasMatch(branch.clinicalOutcome), isFalse, reason: '${scenario.code}: ${branch.clinicalOutcome}');
        }
      }
    }
  });

  test('extractErrorMessage reads JSON errors and handles non-JSON proxy errors without crashing', () {
    final jsonErr = http.Response.bytes(
      utf8.encode(jsonEncode({'error': 'Özel sunucu uyarısı'})),
      422,
      headers: {'content-type': 'application/json; charset=utf-8'},
    );
    expect(ServerApiService.extractErrorMessage(jsonErr, 'fallback'), 'Özel sunucu uyarısı');

    final html401 = http.Response('<html><body>401 Unauthorized</body></html>', 401);
    expect(
      ServerApiService.extractErrorMessage(html401, 'fallback'),
      contains('erişim anahtarı'),
    );

    final html413 = http.Response('<html><body>413 Request Entity Too Large</body></html>', 413);
    expect(
      ServerApiService.extractErrorMessage(html413, 'fallback'),
      contains('boyut sınırını'),
    );

    final html502 = http.Response('<html><body>502 Bad Gateway</body></html>', 502);
    expect(
      ServerApiService.extractErrorMessage(html502, 'fallback'),
      contains('HTTP 502'),
    );
  });

  test('validateVideoUploadSize enforces 350 MB limit and uploadTimeout supports large videos', () {
    expect(ServerApiService.validateVideoUploadSize(0), isNotNull);
    expect(ServerApiService.validateVideoUploadSize(-1), isNotNull);
    expect(ServerApiService.validateVideoUploadSize(120 * 1024 * 1024), isNull);
    expect(ServerApiService.validateVideoUploadSize(ServerApiService.maxUploadVideoBytes), isNull);
    expect(
      ServerApiService.validateVideoUploadSize(ServerApiService.maxUploadVideoBytes + 1),
      contains('350 MB'),
    );
    expect(ServerApiService.uploadTimeout, greaterThanOrEqualTo(const Duration(minutes: 5)));
  });

  group('analyzeVideo bağlantı kopması', () {
    late Directory dir;
    late File video;
    setUp(() async {
      dir = await Directory.systemTemp.createTemp('analiz_kopma_');
      video = File('${dir.path}/v.mp4')..writeAsBytesSync([1, 2, 3]);
      await ServerApiService.setBaseUrl('https://api.example.com');
    });
    tearDown(() => dir.delete(recursive: true));

    Future<Map<String, dynamic>> run(
      http.Response Function(String path) onPoll, {
      List<String>? stages,
      Duration maxWait = const Duration(seconds: 30),
    }) {
      final client = MockClient((req) async {
        if (req.url.path == '/health') {
          return http.Response(jsonEncode({'status': 'online'}), 200);
        }
        if (req.method == 'POST') return http.Response(jsonEncode({'jobId': 'j1'}), 202);
        return onPoll(req.url.path);
      });
      return http.runWithClient(
        () => ServerApiService.analyzeVideo(
          video,
          onStage: stages?.add,
          pollInterval: const Duration(milliseconds: 1),
          maxWait: maxWait,
        ),
        () => client,
      );
    }

    test('uzun kopmadan ve sonuç alınırken kopmadan sonra sonucu getirir', () async {
      var polls = 0;
      var results = 0;
      final stages = <String>[];
      final res = await run((path) {
        if (path.endsWith('/result')) {
          if (++results <= 5) throw const SocketException('Failed host lookup');
          return http.Response(jsonEncode({'ok': true}), 200);
        }
        if (++polls <= 20) throw const SocketException('Failed host lookup');
        return http.Response(jsonEncode({'status': 'completed'}), 200);
      }, stages: stages);
      expect(res['ok'], isTrue);
      expect(stages.where((s) => s == 'reconnecting').length, 25);
    });

    test('süre dolduktan sonra da son bir kez sorar', () async {
      final res = await run(
        (path) => http.Response(
          jsonEncode(path.endsWith('/result') ? {'ok': true} : {'status': 'completed'}),
          200,
        ),
        maxWait: Duration.zero,
      );
      expect(res['ok'], isTrue);
    });

    test('bağlantı hiç gelmezse anlaşılır mesajla durur', () async {
      await expectLater(
        run((_) => throw const SocketException('Failed host lookup'),
            maxWait: const Duration(milliseconds: 50)),
        throwsA(predicate((e) => e.toString().contains('yeniden bağlanılamadı'))),
      );
    });

    test('sunucunun bildirdiği hatada beklemeden durur', () async {
      var polls = 0;
      await expectLater(
        run((_) {
          polls++;
          return http.Response(jsonEncode({'status': 'failed', 'error': 'bozuk video'}), 200);
        }),
        throwsA(predicate((e) => e.toString().contains('bozuk video'))),
      );
      expect(polls, 1);
    });
  });
}
