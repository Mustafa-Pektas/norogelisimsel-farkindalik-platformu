import 'dart:convert';
import 'dart:io';
import 'package:flutter/foundation.dart' show kIsWeb, defaultTargetPlatform, TargetPlatform;
import 'package:http/http.dart' as http;
import 'package:shared_preferences/shared_preferences.dart';

class ServerHealthStatus {
  final bool isOnline;
  final bool geminiConfigured;
  final String message;

  const ServerHealthStatus({
    required this.isOnline,
    required this.geminiConfigured,
    required this.message,
  });
}

class ServerConnectionCheckResult {
  final bool isOnline;
  final bool? authVerified;
  final bool geminiConfigured;
  final String message;

  const ServerConnectionCheckResult({
    required this.isOnline,
    required this.authVerified,
    required this.geminiConfigured,
    required this.message,
  });

  bool get isFullyReady => isOnline && authVerified == true;
}

class ServerApiService {
  static const String _configuredBaseUrl = String.fromEnvironment('SCENARIO_SERVER_URL');
  static const String _configuredAccessKey = String.fromEnvironment('TEAM_ACCESS_KEY');
  static const String _configuredVideoAccessKey = String.fromEnvironment('VIDEO_ACCESS_TOKEN');
  static String get defaultBaseUrl => _configuredBaseUrl.isNotEmpty ? _configuredBaseUrl :
      !kIsWeb && defaultTargetPlatform == TargetPlatform.android
        ? 'http://10.0.2.2:18088' : 'http://127.0.0.1:18088';
  static const Set<String> _legacyLocalServerUrls = {
    'http://10.0.2.2:8000',
    'http://10.0.2.2:18000',
  };
  static String baseUrl = defaultBaseUrl;
  static const String _serverUrlKey = 'custom_server_base_url';
  static String accessKey = _configuredAccessKey;
  static const String _accessKeyPrefKey = 'custom_server_access_key';
  static String get dedicatedVideoAccessKey => _configuredVideoAccessKey.trim();
  static String get defaultVideoAccessKey =>
      _configuredVideoAccessKey.isNotEmpty ? _configuredVideoAccessKey : accessKey;
  static String selectedArm = 'B';
  static const String _serverArmKey = 'custom_server_arm';

  /// Kayıtlı sunucu adresini yükler
  static Future<String> getBaseUrl() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final saved = prefs.getString(_serverUrlKey);
      if (saved != null && saved.trim().isNotEmpty) {
        final normalized = saved.trim();
        if (_legacyLocalServerUrls.contains(normalized) || Uri.tryParse(normalized)?.host == '31.77.69.171') {
          // Migrate only known old defaults and the retired server the user
          // explicitly stopped using. Preserve all other custom addresses.
          await prefs.remove(_serverUrlKey);
          baseUrl = defaultBaseUrl;
        } else {
          baseUrl = normalized;
        }
      } else {
        baseUrl = defaultBaseUrl;
      }
      final savedArm = prefs.getString(_serverArmKey);
      if (savedArm != null && ['A', 'B', 'C', 'D'].contains(savedArm)) {
        selectedArm = savedArm;
      }
    } catch (_) {}
    return baseUrl;
  }

  /// Deney kolunu ayarlar ('A' Baseline, 'B' Kural Enjeksiyonlu, 'C' Full-Context)
  static Future<void> setSelectedArm(String arm) async {
    selectedArm = ['A', 'B', 'C', 'D'].contains(arm) ? arm : 'D';
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setString(_serverArmKey, selectedArm);
    } catch (_) {}
  }

  /// Yerel geliştirme adreslerini ayırır (Release ortamında uzak adresler HTTPS varsayılanı alır).
  static bool isLocalHost(String host) {
    final h = host.trim().toLowerCase();
    return h == 'localhost' || h == '127.0.0.1' || h == '::1' || h == '10.0.2.2';
  }

  /// Kullanıcı protokol yazmadıysa yerel adreslere http://, uzak alan adlarına https:// ekler.
  static String normalizeServerUrl(String url) {
    var cleanUrl = url.trim();
    if (cleanUrl.isEmpty) return '';
    if (!cleanUrl.startsWith('http://') && !cleanUrl.startsWith('https://')) {
      final hostPart = cleanUrl.split('/').first.split(':').first;
      final scheme = isLocalHost(hostPart) ? 'http' : 'https';
      cleanUrl = '$scheme://$cleanUrl';
    }
    while (cleanUrl.endsWith('/')) {
      cleanUrl = cleanUrl.substring(0, cleanUrl.length - 1);
    }
    return cleanUrl;
  }

  /// İki URI'nin aynı şema, alan adı ve porta sahip olup olmadığını kontrol eder.
  static bool isSameOrigin(Uri a, Uri b) {
    if (a.scheme.toLowerCase() != b.scheme.toLowerCase()) return false;
    if (a.host.toLowerCase() != b.host.toLowerCase()) return false;
    int effectivePort(Uri u) =>
        u.hasPort ? u.port : (u.scheme.toLowerCase() == 'https' ? 443 : 80);
    return effectivePort(a) == effectivePort(b);
  }

  /// Sunucu adresini günceller ve kaydeder
  static Future<void> setBaseUrl(String url) async {
    final cleanUrl = normalizeServerUrl(url);
    if (cleanUrl.isEmpty) return;
    baseUrl = cleanUrl;
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setString(_serverUrlKey, baseUrl);
    } catch (_) {}
  }

  /// Uzak dağıtım (deployment) sunucusu için kayıtlı ekip erişim anahtarını yükler.
  static Future<String> getAccessKey() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final saved = prefs.getString(_accessKeyPrefKey);
      if (saved != null && saved.trim().isNotEmpty) {
        accessKey = saved.trim();
      } else {
        accessKey = _configuredAccessKey;
      }
    } catch (_) {}
    return accessKey;
  }

  /// Ekip erişim anahtarını günceller ve kaydeder (boş değer kaydı temizler).
  static Future<void> setAccessKey(String key) async {
    final clean = key.trim();
    accessKey = clean.isNotEmpty ? clean : _configuredAccessKey;
    try {
      final prefs = await SharedPreferences.getInstance();
      if (clean.isEmpty) {
        await prefs.remove(_accessKeyPrefKey);
      } else {
        await prefs.setString(_accessKeyPrefKey, clean);
      }
    } catch (_) {}
  }

  /// Geçerli erişim anahtarı varsa Bearer kimlik doğrulama başlığını döndürür.
  static Map<String, String> authHeaders([String? explicitKey]) {
    final key = (explicitKey ?? accessKey).trim();
    return key.isEmpty ? const <String, String>{} : {'Authorization': 'Bearer $key'};
  }

  /// Ters vekil (Nginx/Caddy) HTML hata sayfalarında bile çökmeden Türkçe hata mesajı çıkarır.
  static String extractErrorMessage(http.Response response, String fallback) {
    try {
      final parsed = jsonDecode(utf8.decode(response.bodyBytes));
      if (parsed is Map && parsed['error'] is String && (parsed['error'] as String).trim().isNotEmpty) {
        return (parsed['error'] as String).trim();
      }
    } catch (_) {
      // JSON olmayan ters vekil/ağ yanıtlarını durum koduna göre çevir.
    }
    if (response.statusCode == 401) {
      return 'Sunucu erişim anahtarı geçersiz veya eksik. Sağ üstteki Sunucu Bağlantı Ayarlarından erişim anahtarını girin.';
    }
    if (response.statusCode == 413) {
      return 'Video dosyası sunucu yükleme boyut sınırını aşıyor.';
    }
    if (response.statusCode >= 502 && response.statusCode <= 504) {
      return 'Sunucu geçici olarak yanıt veremedi (HTTP ${response.statusCode}). Kısa süre sonra tekrar deneyin.';
    }
    return fallback;
  }

  /// Sunucu ayakta mı ve Gemini bağlı mı kontrol eder
  static Future<ServerHealthStatus> checkHealth([String? testUrl]) async {
    final target = testUrl ?? baseUrl;
    try {
      final res = await http
          .get(Uri.parse('$target/health'))
          .timeout(const Duration(seconds: 4));

      if (res.statusCode == 200) {
        final data = jsonDecode(res.body);
        return ServerHealthStatus(
          isOnline: true,
          geminiConfigured: data['geminiConfigured'] == true,
          message: data['message'] ?? 'Sunucu çevrimiçi.',
        );
      }
      return ServerHealthStatus(
        isOnline: false,
        geminiConfigured: false,
        message: 'Sunucu yanıt kodu: ${res.statusCode}',
      );
    } catch (e) {
      return ServerHealthStatus(
        isOnline: false,
        geminiConfigured: false,
        message: 'Sunucuya bağlanılamadı (${e.toString()})',
      );
    }
  }

  /// Hem sunucu erişimini (/health) hem de ekip erişim anahtarını (/api/auth/verify) doğrular.
  static Future<ServerConnectionCheckResult> checkConnection({
    String? testUrl,
    String? testAccessKey,
    http.Client? client,
  }) async {
    final target = normalizeServerUrl(testUrl ?? baseUrl);
    final httpClient = client ?? http.Client();
    final ownsClient = client == null;
    try {
      final healthRes = await httpClient
          .get(Uri.parse('$target/health'))
          .timeout(const Duration(seconds: 5));
      if (healthRes.statusCode != 200) {
        return ServerConnectionCheckResult(
          isOnline: false,
          authVerified: null,
          geminiConfigured: false,
          message: 'Sunucu yanıt kodu: ${healthRes.statusCode}',
        );
      }
      var geminiConfigured = false;
      try {
        final data = jsonDecode(healthRes.body);
        if (data is Map) geminiConfigured = data['geminiConfigured'] == true;
      } catch (_) {}

      final keyToTest = (testAccessKey ?? await getAccessKey()).trim();
      final authRes = await httpClient
          .get(
            Uri.parse('$target/api/auth/verify'),
            headers: authHeaders(keyToTest),
          )
          .timeout(const Duration(seconds: 5));
      if (authRes.statusCode == 200) {
        return ServerConnectionCheckResult(
          isOnline: true,
          authVerified: true,
          geminiConfigured: geminiConfigured,
          message: 'Bağlantı ve erişim anahtarı doğrulandı: $target',
        );
      }
      if (authRes.statusCode == 401) {
        return ServerConnectionCheckResult(
          isOnline: true,
          authVerified: false,
          geminiConfigured: geminiConfigured,
          message:
              'Sunucu açık ancak Ekip Erişim Anahtarı eksik veya hatalı (HTTP 401). Lütfen doğru anahtarı girin.',
        );
      }
      return ServerConnectionCheckResult(
        isOnline: true,
        authVerified: null,
        geminiConfigured: geminiConfigured,
        message:
            'Sunucu açık ancak erişim anahtarı doğrulanamadı (HTTP ${authRes.statusCode}). Sunucunun güncel sürümde olduğundan emin olun.',
      );
    } catch (e) {
      return ServerConnectionCheckResult(
        isOnline: false,
        authVerified: null,
        geminiConfigured: false,
        message:
            'Sunucuya ulaşılamadı ($target). Sunucu adresini ve internet/Wi-Fi bağlantısını kontrol edin.',
      );
    } finally {
      if (ownsClient) httpClient.close();
    }
  }

  /// Sunucudaki Gemini Veo Motoru ile 26 sahneli klinik senaryo üretir (Timeout: 120 sn)
  static Future<Map<String, dynamic>> generateScenario({
    required int ageMonths,
    required String ontologyCode,
    required String riskProfile,
    String? arm,
    String childName = 'Deniz',
    String materials = 'Kırmızı Ahşap Araba ve Kayın Bloklar',
    String language = 'tr',
  }) async {
    final effectiveArm = arm ?? selectedArm;
    final activeBaseUrl = await getBaseUrl();
    final activeAccessKey = await getAccessKey();
    final response = await http
        .post(
          Uri.parse('$activeBaseUrl/api/generate-scenario'),
          headers: {
            'Content-Type': 'application/json',
            ...authHeaders(activeAccessKey),
          },
          body: jsonEncode({
            'arm': effectiveArm,
            'ageMonths': ageMonths,
            'ontologyCode': ontologyCode,
            'ontologyCodes': [ontologyCode],
            'riskProfile': riskProfile.toUpperCase(),
            'childName': childName,
            'materials': materials,
            'language': language,
          }),
        )
        .timeout(const Duration(seconds: 120));

    if (response.statusCode == 200) {
      final data = jsonDecode(utf8.decode(response.bodyBytes));
      if (data['success'] == true) {
        final sc = data['scenario'];
        Map<String, dynamic> result;
        if (sc is Map<String, dynamic>) {
          result = Map<String, dynamic>.from(sc);
        } else if (sc is Map) {
          result = Map<String, dynamic>.from(sc);
        } else {
          result = {'summary': sc.toString(), 'title': 'Klinik Protokol'};
        }

        // Metodoloji v2 Benchmark ve Doğrulama verilerini ekle
        result['_benchmark'] = data['benchmark'];
        result['_validation'] = data['validation'];
        result['_arm'] = data['arm'] ?? effectiveArm;
        result['_model'] = data['model'];
        return result;
      } else {
        throw Exception(data['error'] ?? 'Bilinmeyen sunucu hatası');
      }
    } else {
      throw Exception(
        extractErrorMessage(response, 'Sunucu HTTP hatası: ${response.statusCode}'),
      );
    }
  }

  /// Sunucuda devam eden bir otonom analiz işini en iyi çabayla iptal eder.
  static Future<void> cancelAnalysisJob(String jobId) async {
    final trimmed = jobId.trim();
    if (trimmed.isEmpty) return;
    try {
      final activeBaseUrl = await getBaseUrl();
      final activeAccessKey = await getAccessKey();
      await http
          .delete(
            Uri.parse('$activeBaseUrl/api/analysis/jobs/$trimmed'),
            headers: authHeaders(activeAccessKey),
          )
          .timeout(const Duration(seconds: 5));
    } catch (_) {
      // İptal isteği en iyi çaba (best-effort) çalışır; kullanıcı akışını bloklamaz.
    }
  }

  /// Sunucudaki 350 MB (350 MiB) yükleme sınırı ile hizalı istemci ön kontrolü.
  static const int maxUploadVideoBytes = 350 * 1024 * 1024;

  /// Büyük 1080p videoların (200–350 MB) mobil/Wi-Fi bağlantıda kesilmeden yüklenmesi için zaman aşımı.
  static const Duration uploadTimeout = Duration(minutes: 6);

  /// Yükleme başlamadan önce video dosya boyutunu doğrular; uygunsa `null` döner.
  static String? validateVideoUploadSize(int fileBytes) {
    if (fileBytes <= 0) {
      return 'Seçilen video dosyası boş görünüyor.';
    }
    if (fileBytes > maxUploadVideoBytes) {
      final sizeMb = (fileBytes / (1024 * 1024)).toStringAsFixed(0);
      return 'Video dosyası çok büyük ($sizeMb MB). En fazla 350 MB boyutunda gözlem videoları yüklenebilir.';
    }
    return null;
  }

  /// Seçilen 2-3 dk videoyu elle yüz/zaman seçimi olmadan otonom analiz hattına
  /// (/api/analysis/jobs) gönderir, iş tamamlanana kadar izler ve WP5
  /// (yeşil/sarı/kırmızı farkındalık göstergesi + zaman damgalı bulgular) sonucunu döndürür.
  static Future<Map<String, dynamic>> analyzeVideo(
    File videoFile, {
    String? childName,
    void Function(String stage)? onStage,
    void Function(String jobId)? onJobCreated,
    bool Function()? isCancelled,
    Duration pollInterval = const Duration(seconds: 2),
    Duration maxWait = const Duration(minutes: 10),
    Duration uploadTimeout = ServerApiService.uploadTimeout,
  }) async {
    final fileBytes = await videoFile.length();
    final sizeError = validateVideoUploadSize(fileBytes);
    if (sizeError != null) {
      throw Exception(sizeError);
    }

    final activeBaseUrl = await getBaseUrl();
    final activeAccessKey = await getAccessKey();
    final headers = authHeaders(activeAccessKey);
    onStage?.call('connecting');
    final health = await checkHealth(activeBaseUrl);
    if (!health.isOnline) {
      throw Exception(
        'Analiz sunucusuna ulaşılamadı ($activeBaseUrl). Sunucunun açık olduğunu ve sağ üstteki sunucu ayarından güncel adresi doğrulayın.',
      );
    }

    if (isCancelled?.call() == true) {
      throw Exception('Analiz iptal edildi.');
    }

    final request = http.MultipartRequest(
      'POST',
      Uri.parse('$activeBaseUrl/api/analysis/jobs'),
    );
    request.headers.addAll(headers);
    if (childName != null && childName.trim().isNotEmpty) {
      request.fields['childName'] = childName.trim();
    }
    request.files.add(
      await http.MultipartFile.fromPath('video', videoFile.path),
    );

    onStage?.call('uploading');
    final streamedResponse = await request.send().timeout(uploadTimeout);
    final createResponse = await http.Response.fromStream(streamedResponse);

    if (createResponse.statusCode != 202 && createResponse.statusCode != 200) {
      throw Exception(
        extractErrorMessage(
          createResponse,
          'Analiz başlatılamadı (HTTP ${createResponse.statusCode})',
        ),
      );
    }

    final created = jsonDecode(utf8.decode(createResponse.bodyBytes)) as Map<String, dynamic>;
    final jobId = created['jobId']?.toString();
    if (jobId == null || jobId.isEmpty) {
      throw Exception('Sunucu analiz iş kimliği döndürmedi.');
    }

    if (isCancelled?.call() == true) {
      await cancelAnalysisJob(jobId);
      throw Exception('Analiz iptal edildi.');
    }
    onJobCreated?.call(jobId);

    // Analiz sunucuda sürerken telefonun interneti kesilebilir (ekran kapanması,
    // arka plana geçme, zayıf çekim). İş kaybolmasın diye süre dolana kadar
    // yeniden denenir. Süre denemeden SONRA kontrol edilir: uygulama arka planda
    // uzun kalsa bile dönünce en az bir kez daha sorulur.
    final deadline = DateTime.now().add(maxWait);
    Future<http.Response?> getOrNull(String path, Duration timeout) async {
      try {
        final res = await http
            .get(Uri.parse('$activeBaseUrl$path'), headers: headers)
            .timeout(timeout);
        return res.statusCode >= 502 && res.statusCode <= 504 ? null : res;
      } on Exception {
        return null;
      }
    }

    void waitForReconnect() {
      if (DateTime.now().isAfter(deadline)) {
        throw Exception(
          'Sunucuya yeniden bağlanılamadı. İnternet bağlantınızı kontrol edip analizi tekrar başlatın.',
        );
      }
      onStage?.call('reconnecting');
    }

    while (true) {
      if (isCancelled?.call() == true) {
        await cancelAnalysisJob(jobId);
        throw Exception('Analiz iptal edildi.');
      }
      await Future.delayed(pollInterval);
      if (isCancelled?.call() == true) {
        await cancelAnalysisJob(jobId);
        throw Exception('Analiz iptal edildi.');
      }
      final statusRes = await getOrNull(
        '/api/analysis/jobs/$jobId',
        const Duration(seconds: 20),
      );
      if (statusRes == null) {
        waitForReconnect();
        continue;
      }
      if (statusRes.statusCode != 200) {
        throw Exception(
          extractErrorMessage(
            statusRes,
            'Analiz durumu alınamadı (HTTP ${statusRes.statusCode})',
          ),
        );
      }
      final statusJson = jsonDecode(utf8.decode(statusRes.bodyBytes)) as Map<String, dynamic>;
      final status = statusJson['status']?.toString() ?? '';
      onStage?.call(statusJson['stage']?.toString() ?? status);

      if (status == 'completed') {
        final resultRes = await getOrNull(
          '/api/analysis/jobs/$jobId/result',
          const Duration(seconds: 30),
        );
        if (resultRes == null) {
          waitForReconnect();
          continue;
        }
        if (resultRes.statusCode != 200) {
          throw Exception(
            extractErrorMessage(
              resultRes,
              'Analiz sonucu okunamadı (HTTP ${resultRes.statusCode})',
            ),
          );
        }
        return jsonDecode(utf8.decode(resultRes.bodyBytes)) as Map<String, dynamic>;
      }
      if (status == 'failed' || status == 'cancelled') {
        throw Exception(statusJson['error'] ?? 'Video analizi tamamlanamadı ($status).');
      }
      if (DateTime.now().isAfter(deadline)) {
        throw Exception('Otonom video analizi zaman aşımına uğradı.');
      }
    }
  }
}
