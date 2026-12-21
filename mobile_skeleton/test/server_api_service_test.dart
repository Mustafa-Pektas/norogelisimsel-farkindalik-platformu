import 'dart:convert';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:shared_preferences/shared_preferences.dart';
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
}
