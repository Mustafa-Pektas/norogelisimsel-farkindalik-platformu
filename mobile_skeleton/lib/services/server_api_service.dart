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

class ServerApiService {
  static const String _configuredBaseUrl = String.fromEnvironment('SCENARIO_SERVER_URL');
  static String get defaultBaseUrl => _configuredBaseUrl.isNotEmpty ? _configuredBaseUrl :
      !kIsWeb && defaultTargetPlatform == TargetPlatform.android
        ? 'http://10.0.2.2:18088' : 'http://127.0.0.1:18088';
  static const Set<String> _legacyLocalServerUrls = {
    'http://10.0.2.2:8000',
    'http://10.0.2.2:18000',
  };
  static String baseUrl = defaultBaseUrl;
  static const String _serverUrlKey = 'custom_server_base_url';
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

  /// Sunucu adresini günceller ve kaydeder
  static Future<void> setBaseUrl(String url) async {
    var cleanUrl = url.trim();
    if (!cleanUrl.startsWith('http://') && !cleanUrl.startsWith('https://')) {
      cleanUrl = 'http://$cleanUrl';
    }
    // Sondaki slash'ı kaldır
    if (cleanUrl.endsWith('/')) {
      cleanUrl = cleanUrl.substring(0, cleanUrl.length - 1);
    }
    baseUrl = cleanUrl;
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setString(_serverUrlKey, baseUrl);
    } catch (_) {}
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
    final response = await http
        .post(
          Uri.parse('$baseUrl/api/generate-scenario'),
          headers: {'Content-Type': 'application/json'},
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
      final errBody = jsonDecode(utf8.decode(response.bodyBytes));
      throw Exception(errBody['error'] ?? 'Sunucu HTTP hatası: ${response.statusCode}');
    }
  }

  /// Sunucuda devam eden bir otonom analiz işini en iyi çabayla iptal eder.
  static Future<void> cancelAnalysisJob(String jobId) async {
    final trimmed = jobId.trim();
    if (trimmed.isEmpty) return;
    try {
      final activeBaseUrl = await getBaseUrl();
      await http
          .delete(Uri.parse('$activeBaseUrl/api/analysis/jobs/$trimmed'))
          .timeout(const Duration(seconds: 5));
    } catch (_) {
      // İptal isteği en iyi çaba (best-effort) çalışır; kullanıcı akışını bloklamaz.
    }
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
  }) async {
    final activeBaseUrl = await getBaseUrl();
    onStage?.call('connecting');
    final health = await checkHealth(activeBaseUrl);
    if (!health.isOnline) {
      throw Exception(
        'Analiz sunucusuna ulaşılamadı ($activeBaseUrl). Bilgisayarın aynı ağda açık olduğunu ve sağ üstteki sunucu ayarından güncel IP adresini doğrulayın.',
      );
    }

    if (isCancelled?.call() == true) {
      throw Exception('Analiz iptal edildi.');
    }

    final request = http.MultipartRequest(
      'POST',
      Uri.parse('$activeBaseUrl/api/analysis/jobs'),
    );
    if (childName != null && childName.trim().isNotEmpty) {
      request.fields['childName'] = childName.trim();
    }
    request.files.add(
      await http.MultipartFile.fromPath('video', videoFile.path),
    );

    onStage?.call('uploading');
    final streamedResponse = await request.send().timeout(const Duration(minutes: 2));
    final createResponse = await http.Response.fromStream(streamedResponse);

    if (createResponse.statusCode != 202 && createResponse.statusCode != 200) {
      final errBody = jsonDecode(utf8.decode(createResponse.bodyBytes));
      throw Exception(errBody['error'] ?? 'Analiz başlatılamadı (HTTP ${createResponse.statusCode})');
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

    final deadline = DateTime.now().add(maxWait);
    while (DateTime.now().isBefore(deadline)) {
      if (isCancelled?.call() == true) {
        await cancelAnalysisJob(jobId);
        throw Exception('Analiz iptal edildi.');
      }
      await Future.delayed(pollInterval);
      if (isCancelled?.call() == true) {
        await cancelAnalysisJob(jobId);
        throw Exception('Analiz iptal edildi.');
      }
      final statusRes = await http
          .get(Uri.parse('$activeBaseUrl/api/analysis/jobs/$jobId'))
          .timeout(const Duration(seconds: 20));
      if (statusRes.statusCode != 200) {
        final errBody = jsonDecode(utf8.decode(statusRes.bodyBytes));
        throw Exception(errBody['error'] ?? 'Analiz durumu alınamadı (HTTP ${statusRes.statusCode})');
      }
      final statusJson = jsonDecode(utf8.decode(statusRes.bodyBytes)) as Map<String, dynamic>;
      final status = statusJson['status']?.toString() ?? '';
      onStage?.call(statusJson['stage']?.toString() ?? status);

      if (status == 'completed') {
        final resultRes = await http
            .get(Uri.parse('$activeBaseUrl/api/analysis/jobs/$jobId/result'))
            .timeout(const Duration(seconds: 30));
        if (resultRes.statusCode != 200) {
          final errBody = jsonDecode(utf8.decode(resultRes.bodyBytes));
          throw Exception(errBody['error'] ?? 'Analiz sonucu okunamadı (HTTP ${resultRes.statusCode})');
        }
        return jsonDecode(utf8.decode(resultRes.bodyBytes)) as Map<String, dynamic>;
      }
      if (status == 'failed' || status == 'cancelled') {
        throw Exception(statusJson['error'] ?? 'Video analizi tamamlanamadı ($status).');
      }
    }

    throw Exception('Otonom video analizi zaman aşımına uğradı.');
  }
}
