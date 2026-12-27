import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:http/http.dart' as http;
import 'package:image_picker/image_picker.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:video_player/video_player.dart';

import '../services/guided_plan_graph_converter.dart';
import '../services/llm_rag_service.dart';
import '../services/server_api_service.dart';
import '../theme/app_theme.dart';
import '../widgets/app_ui_kit.dart';
import '../widgets/video_production_review.dart';
import 'scenario_graph_screen.dart';

class GuidedVideoScreen extends StatefulWidget {
  const GuidedVideoScreen({
    super.key,
    required this.request,
    required this.accessKey,
    this.openArchiveOnStart = false,
    this.initialProfilePreset,
    this.client,
    this.resolveServerUrl,
    this.pickImage,
  });

  final Map<String, dynamic> request;
  final String accessKey;
  final bool openArchiveOnStart;
  final String? initialProfilePreset;
  final http.Client? client;
  final Future<String> Function()? resolveServerUrl;
  final Future<XFile?> Function()? pickImage;

  static String formatApiError(String? code, {int maxTotalSeconds = 180}) {
    if (code != null) {
      if (code.startsWith('guided_gemini_http_') ||
          code.startsWith('guided_openai_http_')) {
        return 'Sahne planlayıcı yapay zekâ servisi şu an yanıt veremedi ($code). Kısa süre sonra yeniden deneyin.';
      }
      if (code.startsWith('guided_fal_image_http_') ||
          code.startsWith('guided_fal_image_download_')) {
        return 'Başlangıç görseli üreticisi şu an yanıt veremedi ($code). Yeniden deneyebilirsiniz.';
      }
    }
    return switch (code) {
      'video_access_required' =>
        'Sunucu oturum anahtarı gerekiyor. Aşağıdaki bağlantı ayarından anahtarı girip tekrar deneyin.',
      'guided_duration_invalid' =>
        'Süre 2–$maxTotalSeconds saniye arasında olmalı ve seçilen davranışların gözlem pencerelerine yetmeli.',
      'guided_gemini_disabled' =>
        'Sunucuda senaryo ve başlangıç görseli hazırlığı henüz etkin değil.',
      'guided_cue_invalid' ||
      'guided_timeline_invalid' ||
      'guided_plan_invalid' ||
      'guided_plan_json_invalid' ||
      'guided_name_call_invalid' ||
      'guided_point_call_invalid' =>
        'Sahne planı seçilen davranış kurallarını karşılamadı. Yeniden hazırlayabilirsiniz.',
      'guided_instruction_call_invalid' =>
        'D08 (jestsiz sözel yönerge) için kısa bir Türkçe yönerge cümlesi planlanamadı. Planı yeniden hazırlayabilirsiniz.',
      'guided_behavior_profiles_invalid' =>
        'Seçilen davranış profilleri seçili kartlarla uyuşmuyor. Profilleri kontrol edip tekrar deneyin.',
      'guided_profile_mismatch' =>
        'Üretilen sahne planı seçtiğiniz Gözlendi / Gözlenmedi / Belirsiz profiliyle uyuşmadı. Planı yeniden hazırlayabilirsiniz.',
      'guided_revision_invalid' =>
        'Görsel düzeltme notu geçersiz veya çok uzun (en fazla 400 karakter). Daha kısa yazıp tekrar deneyin.',
      'guided_request_invalid' =>
        'Sahne metni boş veya geçersiz. Senaryo Stüdyosundan ortam ve sahneyi yazıp tekrar deneyin.',
      'guided_budget_invalid' => 'Proje kota ayarı geçersiz.',
      'guided_cards_changed' =>
        'Davranış kartları güncellendi. Yeni bir çalışma başlatarak devam edin.',
      'guided_image_missing' =>
        'Başlangıç görseli alınamadı. Tekrar üretebilir veya galeriden yükleyebilirsiniz.',
      'guided_gemini_incomplete' =>
        'Sahne planı yarıda kaldı. Planı yeniden hazırlayabilirsiniz.',
      'guided_gemini_timeout' =>
        'Sahne planlayıcı yapay zekâ sunucusu yoğunluk nedeniyle zaman aşımına uğradı. Kısa süre sonra yeniden deneyin.',
      'guided_model_invalid' => 'Sunucudaki yapay zekâ model ayarı geçersiz.',
      'guided_project_required' =>
        'Bu işlem yalnızca aktif bir senaryo video çalışmasında kullanılabilir.',
      'guided_quote_not_ready' =>
        'Üretim için önce sahne planının ve başlangıç görselinin hazır olması gerekiyor.',
      'guided_stage_superseded' =>
        'Aynı adımda daha yeni bir istek başlatıldı. Durumu yenileyip devam edin.',
      'guided_happywan_required' || 'guided_live_disabled' =>
        'Video motoru sunucuda henüz canlı moda alınmamış.',
      'budget_limit' || 'video_total_budget_limit' =>
        'Sunucu üretim kotası doldu. Yöneticiyle iletişime geçin.',
      'reliable_price_required' =>
        'Sunucudaki video servisi bağlantısı yenilenmeli.',
      'video_provider_changed' =>
        'Sunucu modu değişti. Yeni bir çalışma başlatarak devam edin.',
      'guided_stage_unavailable' =>
        'Bu adım şu anda devam ediyor veya deneme sınırına ulaşıldı.',
      'guided_behavior_evidence_required' =>
        'Her davranışın gözlem zamanını ve bulgusunu girin.',
      'guided_accept_not_ready' =>
        'Video teknik denetimden geçmeden onaylanamaz.',
      'guided_segment_review_unavailable' || 'guided_segment_review_busy' =>
        'Parça durumu değişti. Durumu yenileyip tekrar deneyin.',
      'guided_retry_unavailable' =>
        'Bu video için tekrar deneme hakkı kullanıldı. Yeni çalışma başlatabilirsiniz.',
      'guided_continuation_prompt_required' =>
        'Devam sahnesinde ne olacağını kısaca yazın.',
      'guided_continuation_limit' =>
        'Bu video için en fazla devam sayısına ulaşıldı.',
      'guided_continuation_source_required' ||
      'guided_continuation_review_required' =>
        'Devam etmek için önce mevcut videoyu onaylayın.',
      'guided_continuation_in_progress' =>
        'Bu video için devam isteği zaten hazırlanıyor. Kısa süre sonra yenileyin.',
      'guided_template_not_enough_cues' =>
        '3 × 45 sn şablon modu için 9 yuvayı dolduracak kadar davranış (en az 6–7 kart) gerekir. Daha az davranış için şablonu kapatıp serbest modu kullanın.',
      'guided_template_card_unsupported' =>
        'Seçilen davranışlardan biri (D03/D04) şablon modunda henüz desteklenmiyor. Serbest modu kullanabilirsiniz.',
      'guided_template_name_invalid' =>
        'Çocuğun adı yalnızca harf içermeli (tırnak veya özel karakter olmadan).',
      'guided_template_d08_before_d10' =>
        'Şablonda D10 (Karalama), D08 (Kalemi bana ver) öncesinde yer almalıdır.',
      'guided_template_does_not_fit' || 'guided_template_gap_too_long' =>
        'Seçilen davranışların süreleri 3 × 45 sn şablon düzenine uymadı.',
      'guided_template_invalid' ||
      'guided_template_cards_invalid' ||
      'guided_template_behaviors_mismatch' ||
      'guided_template_too_many_cues' ||
      'guided_template_forbidden_term' ||
      'guided_template_gap_invalid' ||
      'guided_template_layout_invalid' =>
        'Şablon ayarları seçilen davranışlarla veya kurallarla uyuşmuyor.',
      'project_stopped' =>
        'Bu çalışma durduruldu veya tamamlandı. Yeni bir çalışma başlatabilirsiniz.',
      'project_access_denied' || 'operation_not_found' =>
        'Kayıtlı çalışma bulunamadı veya erişim yetkisi uyuşmuyor.',
      'source_content_changed' ||
      'source_changed' ||
      'media_integrity_required' =>
        'Kaynak video dosyası değişti veya doğrulanamadı. Yeni bir çalışma başlatın.',
      'reference_image_upload_invalid' ||
      'reference_image_size_invalid' ||
      'reference_image_format_invalid' ||
      'reference_image_dimensions_invalid' =>
        'Başlangıç görseli geçersiz (PNG, JPG veya WEBP, en fazla 8 MB ve uygun boyutta olmalı).',
      'reference_image_locked' ||
      'reference_image_changed' ||
      'reference_image_required' =>
        'Başlangıç görseli şu an değiştirilemiyor veya eksik. Durumu yenileyip tekrar deneyin.',
      'pending_operation' =>
        'Bu çalışma için devam eden bir işlem zaten var. Durumu yenileyin.',
      'attempt_limit' || 'limits_exceeded' =>
        'Bu çalışma için deneme veya kota sınırına ulaşıldı.',
      'video_media_not_ready' => 'Video dosyası henüz oynatmaya hazır değil.',
      'review_not_available' ||
      'review_evidence_required' ||
      'human_review_required' ||
      'technical_review_failed' ||
      'technical_review_required' ||
      'invalid_evidence_times' ||
      'transition_evidence_required' ||
      'event_order_invalid' ||
      'event_evidence_required' ||
      'accepted_inspection_required' ||
      'current_inspection_required' =>
        'İnceleme onayı için tüm zorunlu gözlem zamanları ve kontrol kutuları eksiksiz doldurulmalıdır.',
      'video_operation_failed' =>
        'Sunucuda beklenmeyen bir video işlem hatası oluştu. Durumu yenileyip tekrar deneyin.',
      'expired_or_cancelled' => 'Oturum süresi doldu veya çalışma durduruldu.',
      _ => 'İşlem tamamlanamadı${code == null ? '.' : ' ($code).'}',
    };
  }

  @override
  State<GuidedVideoScreen> createState() => _GuidedVideoScreenState();
}

class _GuidedVideoScreenState extends State<GuidedVideoScreen> {
  static String _sessionAccessKey = '';
  late final _key = TextEditingController(
    text: _sessionAccessKey.isNotEmpty
        ? _sessionAccessKey
        : (ServerApiService.dedicatedVideoAccessKey.isNotEmpty
              ? ServerApiService.dedicatedVideoAccessKey
              : (widget.accessKey.trim().isNotEmpty
                    ? widget.accessKey.trim()
                    : ServerApiService.defaultVideoAccessKey)),
  );
  final _duration = TextEditingController();
  final _revisionNote = TextEditingController();
  final _continuationPrompt = TextEditingController();
  final _continuationSeconds = TextEditingController(text: '8');
  late final http.Client _client = widget.client ?? http.Client();
  Map<String, dynamic>? _project;
  String? _id;
  String? _error;
  String? _activity;
  Timer? _timer;
  Timer? _elapsedTicker;
  bool _autoImage = true;
  bool _reviewBetweenSegments = false;
  bool _needsAccessKey = false;
  bool _configLoaded = false;
  bool _serverAllowsClientGeminiKey = false;
  bool _pollingInFlight = false;
  int _maxImageGenerations = 5;
  int _maxTotalSeconds = 180;
  String? _cachedImageKey;
  Future<Map<String, dynamic>>? _cachedImageFuture;

  static const _timedBehaviors = {'D01', 'D02', 'D06', 'D07', 'D08'};

  // Tüm 10 davranış kartı (serbest mod profil seçimi ve etiketleme için).
  static const _allCardNames = {
    'D01': 'İsme tepki',
    'D02': 'İşarete yönelme',
    'D03': 'İstemek için işaret',
    'D04': 'Hayali oyun',
    'D05': 'Nesne gösterme',
    'D06': 'Motor taklit',
    'D07': 'Gülümsemeye karşılık',
    'D08': 'Jestsiz sözel yönerge',
    'D09': 'Kaba yerleştirme',
    'D10': 'Karalama',
  };

  static String _profileLabel(String? profile) => switch (profile) {
        'atipik' => 'Gözlenmedi',
        'belirsiz' => 'Belirsiz',
        'tipik' => 'Gözlendi',
        _ => 'Gözlendi',
      };

  static String? _profileSummaryBadge(dynamic rawProfiles) {
    if (rawProfiles is! Map || rawProfiles.isEmpty) return null;
    final values = rawProfiles.values.map((v) => v.toString()).toSet();
    if (values.length == 1) {
      return switch (values.first) {
        'atipik' => 'Atipik',
        'belirsiz' => 'Belirsiz',
        'tipik' => 'Tipik',
        _ => null,
      };
    }
    return 'Karma';
  }

  static Color _profileBadgeColor(String? badge) => switch (badge) {
        'Atipik' => AppColors.rose,
        'Karma' || 'Belirsiz' => AppColors.amber,
        _ => AppColors.emerald,
      };

  static Map<String, dynamic>? _resolveProjectProfiles(Map? guided) {
    final direct = guided?['behaviorProfiles'];
    if (direct is Map && direct.isNotEmpty) {
      return Map<String, dynamic>.from(direct);
    }
    final cards = guided?['template']?['cards'];
    if (cards is List && cards.isNotEmpty) {
      final out = <String, dynamic>{};
      for (final pair in cards) {
        if (pair is List && pair.length >= 2) {
          out[pair[0].toString()] = pair[1].toString();
        }
      }
      if (out.isNotEmpty) return out;
    }
    return null;
  }

  // 3 × 45 sn şablon modu (kural tabanlı plan; Gemini planı kullanılmaz).
  static const _templateCardNames = {
    'D01': 'İsme tepki',
    'D02': 'İşarete yönelme',
    'D05': 'Nesne gösterme',
    'D06': 'Motor taklit',
    'D07': 'Gülümsemeye karşılık',
    'D08': 'Jestsiz sözel yönerge',
    'D09': 'Kaba yerleştirme',
    'D10': 'Karalama',
  };
  static const _templateRepeatable = {'D01', 'D07', 'D06'};
  bool _templateMode = false;
  final _childName = TextEditingController(text: 'Deniz');
  final _target = TextEditingController(
    text: 'the red ball on the white shelf behind them',
  );
  String _pronoun = 'she';
  String _adult = 'father';
  final Map<String, String> _profiles = {};

  bool get _hasUnsupportedTemplateCard =>
      _behaviorIds.any((id) => !_templateCardNames.containsKey(id));

  bool get _hasEnoughTemplateCards {
    final repeatable = _behaviorIds.where(_templateRepeatable.contains).length;
    return _behaviorIds.length + repeatable >= 9;
  }

  bool get _templateSupported =>
      _behaviorIds.isNotEmpty &&
      !_hasUnsupportedTemplateCard &&
      _hasEnoughTemplateCards;

  bool get _useTemplate => _templateMode && _templateSupported;

  Map<String, dynamic> _templateBody() {
    // D10 (karalama) her zaman D08 (kalemi ver) öncesinde sıralanmalı.
    final ordered = List<String>.from(_behaviorIds);
    final i08 = ordered.indexOf('D08');
    final i10 = ordered.indexOf('D10');
    if (i08 >= 0 && i10 > i08) {
      ordered.removeAt(i10);
      ordered.insert(i08, 'D10');
    }
    return {
      'childName': _childName.text.trim(),
      'pronoun': _pronoun,
      'adult': _adult,
      if (ordered.contains('D02') && _target.text.trim().isNotEmpty)
        'target': _target.text.trim(),
      'cards': [
        for (final id in ordered)
          [id, _profiles[id] == 'atipik' ? 'atipik' : 'tipik'],
      ],
    };
  }

  Map<String, String> _freeProfilesBody() => {
        for (final id in _behaviorIds) id: _profiles[id] ?? 'tipik',
      };

  void _populateProfilePreset(String preset) {
    for (var i = 0; i < _behaviorIds.length; i++) {
      final id = _behaviorIds[i];
      _profiles[id] = switch (preset) {
        'atipik' => 'atipik',
        'belirsiz' => 'belirsiz',
        'karma' => i.isEven ? 'atipik' : 'tipik',
        _ => 'tipik',
      };
    }
  }

  void _applyProfilePreset(String preset) {
    setState(() => _populateProfilePreset(preset));
  }

  String _gateReasonText(Object? reasons) {
    final list = (reasons as List? ?? []).map((r) => r.toString()).toList();
    if (list.isEmpty) return 'konuşma beklenen gibi değil';
    return list
        .map((r) {
          final parts = r.split(':');
          return switch (parts.first) {
            'speech_count' =>
              '"${parts.length > 1 ? parts[1] : ''}" ${parts.length > 2 ? parts[2].split('/').first : '?'} kez söylendi (beklenen ${parts.length > 2 ? parts[2].split('/').last : '1'})',
            'speech_shift' =>
              '"${parts.length > 1 ? parts[1] : ''}" plana göre ${parts.length > 2 ? parts[2] : '?'} sn kaydı',
            'speech_spacing' => 'iki konuşma birbirine çok yakın',
            'speech_gate_unavailable' => 'konuşma dökümü alınamadı',
            _ => r,
          };
        })
        .join('; ');
  }

  @override
  void initState() {
    super.initState();
    final preset = widget.initialProfilePreset;
    if (preset != null && preset.isNotEmpty) {
      _populateProfilePreset(preset);
    }
    if (widget.openArchiveOnStart) {
      WidgetsBinding.instance.addPostFrameCallback((_) async {
        await _syncSavedAccessKey();
        if (mounted) _openArchive();
      });
    } else {
      unawaited(_syncSavedAccessKey());
    }
  }

  Future<void> _syncSavedAccessKey() async {
    if (_key.text.trim().isNotEmpty) return;
    await ServerApiService.getAccessKey();
    final fallback = ServerApiService.defaultVideoAccessKey.trim();
    if (!mounted || fallback.isEmpty || _key.text.trim().isNotEmpty) return;
    setState(() {
      _key.text = fallback;
    });
  }

  int get _minimumSeconds =>
      (widget.request['behaviors'] as List? ?? []).fold<int>(
        2,
        (seconds, card) =>
            seconds + (_timedBehaviors.contains(card['behaviorId']) ? 11 : 2),
      );

  List<String> get _behaviorIds {
    final loaded =
        _project?['context']?['guided']?['request']?['behaviors'] as List?;
    final source = (loaded != null && loaded.isNotEmpty)
        ? loaded
        : (widget.request['behaviors'] as List? ?? []);
    return source
        .map((card) => (card as Map)['behaviorId']?.toString() ?? '')
        .where((id) => id.isNotEmpty)
        .toList();
  }

  Map<String, dynamic>? get _operation {
    final operations = _project?['operations'] as List?;
    return operations?.isNotEmpty == true
        ? operations!.last as Map<String, dynamic>
        : null;
  }

  Map? get _autoChain => _project?['context']?['guided']?['autoChain'] as Map?;

  int get _activeStep {
    final op = _operation;
    final state = op?['state'];
    if (op != null &&
        [
          'SUBMITTING',
          'RUNNING',
          'CHECKING',
          'REVIEW_REQUIRED',
          'ACCEPTED',
          'FAILED',
          'SUBMISSION_UNKNOWN',
        ].contains(state)) {
      return 3;
    }
    final guided = _project?['context']?['guided'] as Map?;
    if (guided?['plan'] != null) return 2;
    return 1;
  }

  bool _isSubmitting(Object? state) =>
      ['SUBMITTING', 'RUNNING', 'CHECKING'].contains(state) ||
      _autoChain?['status'] == 'running';

  bool _canRetryStage(Map? guided, String stage) {
    final status = guided?[stage];
    final attempt = guided?['stageAttempts']?[stage] as Map?;
    final startedAt = attempt?['startedAt'] as num?;
    final limit = stage == 'image' ? _maxImageGenerations : 2;
    return (attempt?['count'] as num? ?? 1) < limit &&
        (status == 'failed' ||
            (status == 'running' &&
                (startedAt == null ||
                    DateTime.now().millisecondsSinceEpoch - startedAt >=
                        150000)));
  }

  bool _canRegenerateImage(Map? guided) {
    final attempt = guided?['stageAttempts']?['image'] as Map?;
    final count = attempt?['count'] as num? ?? 0;
    return guided?['planState'] == 'ready' &&
        guided?['image'] == 'ready' &&
        count < _maxImageGenerations &&
        (_project?['attempts'] ?? 0) == 0 &&
        !_isSubmitting(_operation?['state']);
  }

  String _formatElapsed(int totalSeconds) {
    final safe = totalSeconds < 0 ? 0 : totalSeconds;
    final mins = safe ~/ 60;
    final secs = safe % 60;
    if (mins == 0) return '$secs sn';
    return '$mins dk ${secs.toString().padLeft(2, '0')} sn';
  }

  int? _elapsedGenerationSeconds(Map<String, dynamic>? op) {
    if (op == null) return null;
    final chain = _autoChain;
    final chainTotalMs = chain?['totalElapsedMs'] as num?;
    if (chain != null && chain['status'] != 'running') {
      if (chainTotalMs != null && chainTotalMs > 0) {
        return (chainTotalMs / 1000).round();
      }
    }
    final data = op['data'] as Map?;
    final direct = data?['elapsedMs'] as num?;
    final priorMs =
        chain != null &&
            chain['status'] == 'running' &&
            chainTotalMs != null &&
            chainTotalMs > 0
        ? chainTotalMs
        : 0;
    if (direct != null && direct >= 0) {
      return ((priorMs + direct) / 1000).round().clamp(0, 86400);
    }
    final started =
        (data?['submittedAt'] as num?) ?? (op['approval']?['at'] as num?);
    if (started == null) {
      return priorMs > 0 ? (priorMs / 1000).round().clamp(0, 86400) : null;
    }
    final finished =
        (data?['completedAt'] as num?) ??
        (data?['inspection']?['checkedAt'] as num?);
    final endMs = finished ?? DateTime.now().millisecondsSinceEpoch;
    final currentMs = (endMs - started).clamp(0, 86400000);
    return ((priorMs + currentMs) / 1000).round().clamp(0, 86400);
  }

  Future<Uri> _url(String route) async {
    final base =
        await (widget.resolveServerUrl ?? ServerApiService.getBaseUrl)();
    final server = Uri.parse(base);
    if (server.scheme != 'https' &&
        !(server.scheme == 'http' &&
            ['localhost', '127.0.0.1', '10.0.2.2'].contains(server.host))) {
      throw const FormatException(
        'Video üretimi için yerel veya HTTPS sunucu adresi gerekli.',
      );
    }
    return server.resolve('/api/video-production$route');
  }

  Future<Map<String, String>> _headers({bool includeGeminiKey = false}) async {
    var key = _key.text.trim();
    if (key.isEmpty) {
      await ServerApiService.getAccessKey();
      key = ServerApiService.defaultVideoAccessKey.trim();
      if (key.isNotEmpty && mounted && _key.text.trim().isEmpty) {
        _key.text = key;
      }
    }
    if (key.isNotEmpty) _sessionAccessKey = key;
    String? geminiKey;
    if (includeGeminiKey && _serverAllowsClientGeminiKey) {
      geminiKey = (await LlmRagService.getApiKey())?.trim();
    }
    return {
      if (key.isNotEmpty) 'Authorization': 'Bearer $key',
      if (geminiKey != null && geminiKey.isNotEmpty)
        'x-gemini-api-key': geminiKey,
    };
  }

  String _apiError(String? code) => GuidedVideoScreen.formatApiError(
    code,
    maxTotalSeconds: _maxTotalSeconds,
  );

  Future<Map<String, dynamic>> _decode(http.Response response) async {
    Map<String, dynamic>? payload;
    try {
      payload =
          jsonDecode(utf8.decode(response.bodyBytes)) as Map<String, dynamic>;
    } catch (_) {
      /* Servers may return non-JSON errors. */
    }
    if (response.statusCode == 401) {
      if (mounted) setState(() => _needsAccessKey = true);
      throw FormatException(_apiError('video_access_required'));
    }
    if (response.statusCode != 200 || payload == null) {
      throw FormatException(_apiError(payload?['code'] as String?));
    }
    if (_needsAccessKey && mounted) setState(() => _needsAccessKey = false);
    return payload;
  }

  Future<Map<String, dynamic>> _request(
    String route, {
    Map<String, dynamic>? body,
    bool includeGeminiKey = false,
  }) async {
    final url = await _url(route);
    final headers = await _headers(includeGeminiKey: includeGeminiKey);
    final request = body == null
        ? _client.get(url, headers: headers)
        : _client.post(
            url,
            headers: {...headers, 'Content-Type': 'application/json'},
            body: jsonEncode(body),
          );
    return _decode(await request.timeout(const Duration(seconds: 210)));
  }

  Future<String> _storageKey() async =>
      'guided-video:${(await _url('')).origin}';

  Future<void> _readProject() async {
    final id = _id;
    if (id == null) return;
    var project = await _request('/projects/$id');
    // Follow multi-segment auto-chain transparently to the latest active/stitched segment.
    final latestId =
        project['context']?['guided']?['autoChain']?['latestProjectId']
            as String?;
    if (latestId != null && latestId != id) {
      _id = latestId;
      final prefs = await SharedPreferences.getInstance();
      await prefs.setString(await _storageKey(), latestId);
      project = await _request('/projects/$latestId');
    }
    if (!mounted) return;
    setState(() => _project = project);
    _syncElapsedTicker();
  }

  void _syncElapsedTicker() {
    final active = _isSubmitting(_operation?['state']);
    if (active && _elapsedTicker == null) {
      _elapsedTicker = Timer.periodic(const Duration(seconds: 1), (_) {
        if (mounted && _isSubmitting(_operation?['state'])) {
          setState(() {});
        } else {
          _elapsedTicker?.cancel();
          _elapsedTicker = null;
        }
      });
    } else if (!active && _elapsedTicker != null) {
      _elapsedTicker?.cancel();
      _elapsedTicker = null;
    }
  }

  @override
  void reassemble() {
    super.reassemble();
    _cachedImageKey = null;
    _cachedImageFuture = null;
    _schedulePoll();
    _syncElapsedTicker();
  }

  Future<void> _work(
    String label,
    Future<void> Function() action, {
    bool polling = false,
  }) async {
    if (_activity != null) return;
    _timer?.cancel();
    setState(() {
      _activity = label;
      _error = null;
    });
    var retryPoll = true;
    try {
      await action();
    } catch (error) {
      retryPoll = polling;
      if (mounted) {
        setState(
          () => _error = error is FormatException ? error.message : 'Sunucuyla bağlantı kurulamadı. Durumu yenileyip tekrar deneyin.',
        );
      }
      if (!polling && _id != null) {
        try {
          await _readProject();
        } catch (_) {
          /* Keep the original error. */
        }
      }
    } finally {
      if (mounted) {
        setState(() => _activity = null);
        if (retryPoll) _schedulePoll();
        _syncElapsedTicker();
      }
    }
  }

  void _schedulePoll() {
    final op = _operation;
    final chainRunning = _autoChain?['status'] == 'running';
    final guided = _project?['context']?['guided'] as Map?;
    final stageRunning =
        guided?['planState'] == 'running' || guided?['image'] == 'running';
    if (!chainRunning &&
        !stageRunning &&
        (op == null || !['RUNNING', 'CHECKING'].contains(op['state']))) {
      return;
    }
    _timer?.cancel();
    _timer = Timer(const Duration(seconds: 4), _pollSilently);
  }

  Future<void> _pollSilently() async {
    if (!mounted || _pollingInFlight || _activity != null) {
      if (mounted) _schedulePoll();
      return;
    }
    final op = _operation;
    final chainRunning = _autoChain?['status'] == 'running';
    final guided = _project?['context']?['guided'] as Map?;
    final stageRunning =
        guided?['planState'] == 'running' || guided?['image'] == 'running';
    if (!chainRunning &&
        !stageRunning &&
        (op == null || !['RUNNING', 'CHECKING'].contains(op['state']))) {
      return;
    }
    _pollingInFlight = true;
    try {
      if (op != null && _project?['simulated'] == true) {
        await _request('/operations/${op['id']}/poll', body: {});
      }
      final id = _id;
      if (id != null) {
        var project = await _request('/projects/$id');
        final latestId =
            project['context']?['guided']?['autoChain']?['latestProjectId']
                as String?;
        if (latestId != null && latestId != id) {
          _id = latestId;
          final prefs = await SharedPreferences.getInstance();
          await prefs.setString(await _storageKey(), latestId);
          project = await _request('/projects/$latestId');
        }
        if (mounted && jsonEncode(project) != jsonEncode(_project)) {
          setState(() => _project = project);
          _syncElapsedTicker();
        }
      }
    } catch (_) {
      // Keep current screen steady; next poll cycle retries silently.
    } finally {
      _pollingInFlight = false;
      if (mounted) _schedulePoll();
    }
  }

  Future<Map<String, dynamic>> _referenceImageData(String hash) {
    final cacheKey = '$_id:$hash:${_key.text.trim().hashCode}';
    if (_cachedImageKey != cacheKey || _cachedImageFuture == null) {
      _cachedImageKey = cacheKey;
      _cachedImageFuture = Future(
        () async => {
          'url': (await _url('/projects/$_id/reference-image')).replace(
            queryParameters: hash.isEmpty ? null : {'v': hash},
          ),
          'headers': await _headers(),
        },
      );
    }
    return _cachedImageFuture!;
  }

  Future<Map<String, dynamic>> _syncConfig() async {
    final config = await _request('/guided/config');
    _configLoaded = true;
    _serverAllowsClientGeminiKey = config['allowClientGeminiKey'] == true;
    if (config['maxImageGenerations'] is int) {
      _maxImageGenerations = config['maxImageGenerations'] as int;
    }
    if (config['maxTotalSeconds'] is int) {
      _maxTotalSeconds = config['maxTotalSeconds'] as int;
    }
    return config;
  }

  Future<void> _prepare() async {
    if (_useTemplate) return _prepareTemplate();
    if ((widget.request['sceneContext'] as String? ?? '').trim().isEmpty) {
      throw FormatException(_apiError('guided_request_invalid'));
    }
    final text = _duration.text.trim();
    final seconds = int.tryParse(text);
    if (_minimumSeconds > _maxTotalSeconds) {
      throw FormatException(
        'Seçilen davranışların gözlem pencereleri $_maxTotalSeconds saniyeye sığmıyor.',
      );
    }
    if (text.isNotEmpty &&
        (seconds == null ||
            seconds < _minimumSeconds ||
            seconds > _maxTotalSeconds)) {
      throw FormatException(
        'Süreyi boş bırakın veya $_minimumSeconds–$_maxTotalSeconds arasında tam saniye girin.',
      );
    }
    final config = await _syncConfig();
    final localGeminiKey = _serverAllowsClientGeminiKey
        ? (await LlmRagService.getApiKey())?.trim() ?? ''
        : '';
    final clientGeminiReady =
        _serverAllowsClientGeminiKey && localGeminiKey.length > 15;
    if (config['geminiEnabled'] != true &&
        config['aiReady'] != true &&
        !clientGeminiReady) {
      throw FormatException(_apiError('guided_gemini_disabled'));
    }
    final project = await _request(
      '/guided/projects',
      body: {
        'request': widget.request,
        'seconds': seconds,
        'behaviorProfiles': _freeProfilesBody(),
      },
    );
    final id = project['id'] as String;
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(await _storageKey(), id);
    _id = id;
    if (!mounted) return;
    setState(() {
      _project = project;
      _activity = 'Sahne planı ve İngilizce promptlar hazırlanıyor…';
    });
    await _preparePlan();
  }

  Future<void> _prepareTemplate() async {
    if (!RegExp(
      r"^[\p{L}]+(?:[-'’][\p{L}]+)*$",
      unicode: true,
    ).hasMatch(_childName.text.trim())) {
      throw const FormatException(
        'Çocuğun adını tırnaksız, tek kelime olarak yazın (ör. Deniz).',
      );
    }
    final config = await _syncConfig();
    if (_autoImage && config['imageReady'] != true) {
      throw const FormatException(
        'Başlangıç görseli otomatik üretilemiyor. Otomatik üretimi kapatıp kendi görselinizi yükleyin.',
      );
    }
    final project = await _request(
      '/guided/projects',
      body: {'request': widget.request, 'template': _templateBody()},
    );
    final id = project['id'] as String;
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(await _storageKey(), id);
    _id = id;
    if (!mounted) return;
    setState(() {
      _project = project;
      _activity = '3 × 45 sn şablon planı hazırlanıyor…';
    });
    await _preparePlan();
  }

  Future<void> _preparePlan({bool retry = false}) async {
    if (!_configLoaded) await _syncConfig();
    final id = _id;
    await _request(
      '/guided/projects/$id/plan',
      body: {'retry': retry},
      includeGeminiKey: true,
    );
    await _readProject();
    if (mounted &&
        _autoImage &&
        _project?['context']?['guided']?['deferImage'] != true) {
      setState(() => _activity = 'Başlangıç görseli üretiliyor…');
      await _generateImage();
    }
  }

  Future<void> _reviseScene(Map guided) async {
    final request = Map<String, dynamic>.from(guided['request'] as Map);
    final originalScene = request['sceneContext'] as String? ?? '';
    final originalInstructions =
        request['additionalInstructions'] as String? ?? '';
    var scene = originalScene;
    var instructions = originalInstructions;
    final form = GlobalKey<FormState>();
    final edited = await showDialog<(String, String)>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        scrollable: true,
        title: const Text('Senaryoyu düzenle'),
        content: SizedBox(
          width: 520,
          child: Form(
            key: form,
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                const Text(
                  'Düzenleme yeni bir taslak açar. Önceki plan ve görsel arşivde kalır.',
                ),
                const SizedBox(height: 12),
                TextFormField(
                  key: const ValueKey('guided-edit-scene-input'),
                  initialValue: originalScene,
                  onChanged: (value) => scene = value,
                  validator: (value) =>
                      (value ?? '').trim().isEmpty ? 'Senaryoyu yazın.' : null,
                  minLines: 4,
                  maxLines: 7,
                  maxLength: 5000,
                  decoration: const InputDecoration(
                    labelText: 'Ortam ve sahne',
                  ),
                ),
                TextFormField(
                  initialValue: originalInstructions,
                  onChanged: (value) => instructions = value,
                  minLines: 1,
                  maxLines: 3,
                  maxLength: 2000,
                  decoration: const InputDecoration(labelText: 'Ek yönerge'),
                ),
              ],
            ),
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(dialogContext).pop(),
            child: const Text('Vazgeç'),
          ),
          FilledButton(
            onPressed: () {
              if (form.currentState?.validate() == true) {
                Navigator.of(dialogContext)
                    .pop((scene.trim(), instructions.trim()));
              }
            },
            child: const Text('Yeni Planı Hazırla'),
          ),
        ],
      ),
    );
    if (!mounted ||
        edited == null ||
        (edited.$1 == originalScene.trim() &&
            edited.$2 == originalInstructions.trim())) {
      return;
    }
    await _work('Yeni sahne planı hazırlanıyor…', () async {
      request['sceneContext'] = edited.$1;
      if (edited.$2.isEmpty) {
        request.remove('additionalInstructions');
      } else {
        request['additionalInstructions'] = edited.$2;
      }
      final project = await _request(
        '/guided/projects',
        body: {
          'request': request,
          'seconds': guided['seconds'] ?? guided['plan']?['duration'],
          if (guided['behaviorProfiles'] is Map)
            'behaviorProfiles': guided['behaviorProfiles'],
          'deferImage': true,
        },
      );
      final id = project['id'] as String;
      _id = id;
      final prefs = await SharedPreferences.getInstance();
      await prefs.setString(await _storageKey(), id);
      if (!mounted) return;
      setState(() {
        _project = project;
        _revisionNote.clear();
      });
      await _preparePlan();
    });
  }

  Future<void> _generateImage({
    bool retry = false,
    bool regenerate = false,
  }) async {
    if (!_configLoaded) await _syncConfig();
    final note = _revisionNote.text.trim();
    await _request(
      '/guided/projects/$_id/image',
      body: {
        if (retry) 'retry': true,
        if (regenerate) 'regenerate': true,
        if (regenerate && note.isNotEmpty) 'revisionNote': note,
      },
      includeGeminiKey: true,
    );
    if (regenerate && mounted) _revisionNote.clear();
    await _readProject();
  }

  Future<void> _produce({bool retry = false}) async {
    final segments =
        _project?['context']?['guided']?['plan']?['segments'] as List?;
    final updated = await _request(
      '/guided/projects/$_id/produce',
      body: {
        if (retry) 'retry': true,
        if (_reviewBetweenSegments && (segments?.length ?? 0) > 1)
          'reviewBetweenSegments': true,
      },
    );
    if (mounted) {
      setState(() => _project = updated);
      _syncElapsedTicker();
    }
  }

  Future<void> _reviewSegment(String operationId, String decision) async {
    await _request(
      '/guided/projects/$_id/segment-review',
      body: {'operationId': operationId, 'decision': decision},
    );
    await _readProject();
  }

  Future<void> _quickAccept() async {
    final updated = await _request(
      '/guided/projects/$_id/accept',
      body: {'note': 'Kullanıcı videoyu izleyip onayladı.'},
    );
    if (mounted) {
      setState(() => _project = updated);
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text(
            'Video onaylandı. Artık indirebilir veya son kareden uzatabilirsiniz.',
          ),
        ),
      );
    }
  }

  Future<void> _continueFromLastFrame() async {
    final prompt = _continuationPrompt.text.trim();
    final seconds = int.tryParse(_continuationSeconds.text.trim());
    if (prompt.isEmpty) {
      throw const FormatException(
        'Devam sahnesinde ne olacağını kısaca yazın.',
      );
    }
    if (seconds == null || seconds < 2 || seconds > 45) {
      throw const FormatException(
        'Devam süresi 2–45 saniye arasında tam sayı olmalıdır.',
      );
    }
    final child = await _request(
      '/guided/projects/$_id/continue',
      body: {
        'continuationPrompt': prompt,
        'seconds': seconds,
        'autoProduce': true,
      },
    );
    final childId = child['id'] as String;
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(await _storageKey(), childId);
    _id = childId;
    _continuationPrompt.clear();
    if (mounted) {
      setState(() => _project = child);
      _syncElapsedTicker();
    }
  }

  Future<void> _openArchive() async {
    List<Map<String, dynamic>>? items;
    await _work('Video arşivi yükleniyor…', () async {
      final res = await _request('/guided/projects');
      items = (res['projects'] as List? ?? []).cast<Map<String, dynamic>>();
    });
    if (!mounted || items == null) return;
    final archiveItems = items!;
    final selectedId = await showModalBottomSheet<String>(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      builder: (ctx) => SafeArea(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(16, 4, 16, 16),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              const AppSectionHeader(
                title: 'Üretilen Videolarım',
                subtitle: 'Sunucuda kayıtlı tüm video çalışmalarınızı buradan tekrar açıp izleyebilirsiniz.',
              ),
              if (archiveItems.isEmpty)
                const Padding(
                  padding: EdgeInsets.symmetric(vertical: 24),
                  child: Text(
                    'Henüz kayıtlı bir video çalışması yok.',
                    textAlign: TextAlign.center,
                    style: TextStyle(color: AppColors.inkMuted),
                  ),
                )
              else
                ConstrainedBox(
                  constraints: const BoxConstraints(maxHeight: 420),
                  child: ListView.separated(
                    shrinkWrap: true,
                    itemCount: archiveItems.length,
                    separatorBuilder: (_, _) => const Divider(height: 1),
                    itemBuilder: (_, i) {
                      final item = archiveItems[i];
                      final behaviors = (item['behaviors'] as List? ?? []).join(
                        ', ',
                      );
                      final dur =
                          item['actualDurationS'] ?? item['plannedDurationS'];
                      final durLabel = dur is num
                          ? '${dur.toStringAsFixed(0)} sn'
                          : '—';
                      final elapsedMs = item['elapsedMs'] as num?;
                      final elapsedLabel = elapsedMs != null
                          ? ' · ${_formatElapsed((elapsedMs / 1000).round())}'
                          : '';
                      final st = item['state'] as String? ?? '';
                      final statusLabel = item['chainStatus'] == 'reviewing'
                          ? 'Parça onayı bekliyor'
                          : item['chainStatus'] == 'running'
                          ? 'Üretiliyor'
                          : switch (st) {
                              'ACCEPTED' || 'COMPLETED' => 'Onaylandı',
                              'REVIEW_REQUIRED' => 'Hazır',
                              'RUNNING' ||
                              'CHECKING' ||
                              'SUBMITTING' => 'Üretiliyor',
                              'SUBMISSION_UNKNOWN' => 'Gönderim Belirsiz',
                              'FAILED' => 'Başarısız',
                              _ => 'Taslak',
                            };
                      final statusColor = item['chainStatus'] == 'reviewing'
                          ? AppColors.amber
                          : item['chainStatus'] == 'running'
                          ? AppColors.primary
                          : switch (st) {
                              'ACCEPTED' ||
                              'COMPLETED' ||
                              'REVIEW_REQUIRED' => AppColors.emerald,
                              'RUNNING' ||
                              'CHECKING' ||
                              'SUBMITTING' => AppColors.primary,
                              'SUBMISSION_UNKNOWN' => AppColors.amber,
                              'FAILED' => AppColors.rose,
                              _ => AppColors.inkMuted,
                            };
                      final profileBadge = _profileSummaryBadge(
                        item['behaviorProfiles'],
                      );
                      final profileBadgeColor = _profileBadgeColor(profileBadge);
                      return ListTile(
                        contentPadding: const EdgeInsets.symmetric(
                          horizontal: 4,
                          vertical: 4,
                        ),
                        leading: Icon(
                          item['hasVideo'] == true
                              ? Icons.play_circle_fill_rounded
                              : Icons.movie_outlined,
                          color: statusColor,
                          size: 28,
                        ),
                        title: Wrap(
                          spacing: 6,
                          runSpacing: 4,
                          crossAxisAlignment: WrapCrossAlignment.center,
                          children: [
                            Text(
                              '$behaviors · $durLabel$elapsedLabel',
                              style: const TextStyle(
                                fontWeight: FontWeight.w600,
                                fontSize: 13.5,
                              ),
                            ),
                            AppStatusBadge(
                              label: statusLabel,
                              foreground: statusColor,
                              background: statusColor.withValues(alpha: 0.12),
                            ),
                            if (profileBadge != null)
                              AppStatusBadge(
                                label: profileBadge,
                                foreground: profileBadgeColor,
                                background: profileBadgeColor.withValues(
                                  alpha: 0.12,
                                ),
                              ),
                          ],
                        ),
                        subtitle: Text(
                          item['sceneContext'] as String? ?? '',
                          maxLines: 2,
                          overflow: TextOverflow.ellipsis,
                          style: const TextStyle(fontSize: 12),
                        ),
                        onTap: () =>
                            Navigator.of(ctx).pop(item['id'] as String),
                      );
                    },
                  ),
                ),
            ],
          ),
        ),
      ),
    );
    if (selectedId != null && mounted) {
      await _work('Kayıtlı çalışma açılıyor…', () async {
        _id = selectedId;
        final prefs = await SharedPreferences.getInstance();
        await prefs.setString(await _storageKey(), selectedId);
        await _syncConfig();
        await _readProject();
      });
    }
  }

  Future<void> _pickImage() async {
    final file = await (widget.pickImage != null
        ? widget.pickImage!()
        : ImagePicker().pickImage(source: ImageSource.gallery));
    if (file == null) return;
    final bytes = await file.readAsBytes();
    if (bytes.isEmpty || bytes.length > 8 * 1024 * 1024) {
      throw const FormatException('Başlangıç görseli en fazla 8 MB olabilir.');
    }
    final headers = await _headers();
    final request =
        http.MultipartRequest(
            'POST',
            await _url('/projects/$_id/reference-image'),
          )
          ..headers.addAll(headers)
          ..files.add(
            http.MultipartFile.fromBytes('image', bytes, filename: file.name),
          );
    await _decode(
      await http.Response.fromStream(
        await _client.send(request).timeout(const Duration(seconds: 45)),
      ),
    );
    await _readProject();
  }

  Future<void> _playVideo(
    Map<String, dynamic> op, {
    bool segmentPreview = false,
  }) async {
    final url = await _playbackUrl(op);
    if (!mounted) return;
    final canQuickAccept =
        !segmentPreview &&
        op['state'] == 'REVIEW_REQUIRED' &&
        op['data']?['inspection']?['technicalPassed'] == true;
    final offsetSeconds =
        _project?['context']?['guided']?['continuationOf']?['seconds'] as num?;
    final audio = op['data']?['result']?['audioEvidence'] as Map?;
    final transcript = audio?['transcript'] as String?;
    final acceptRequested = await showDialog<bool>(
      context: context,
      builder: (_) => _SimpleVideoPlayerDialog(
        url: url,
        canAccept: canQuickAccept,
        transcript: transcript,
        startPosition: segmentPreview && offsetSeconds != null
            ? Duration(milliseconds: (offsetSeconds * 1000).round())
            : Duration.zero,
      ),
    );
    if (acceptRequested == true && mounted) {
      await _quickAccept();
    }
  }

  Future<void> _review(Map<String, dynamic> op) async {
    final inspection = op['data']['inspection'] as Map<String, dynamic>;
    final url = await _playbackUrl(op);
    if (!mounted) return;
    final review = await showDialog<Map<String, dynamic>>(
      context: context,
      builder: (_) => VideoProductionReview(
        url: url,
        token: '',
        eventId: op['quote']['eventId'] as String,
        inspectionId: inspection['id'] as String,
        technicalPassed: inspection['technicalPassed'] == true,
        expectedAction: inspection['expectedAction'] as String?,
        behaviorTargets: (inspection['behaviorTargets'] as List? ?? [])
            .cast<Map<String, dynamic>>(),
        audioEvidence: inspection['audioEvidence'] as Map<String, dynamic>?,
        initialReview: op['data']['review'] as Map<String, dynamic>?,
        readOnly: op['state'] == 'ACCEPTED',
        completed: const [],
        previousTimes: const [],
      ),
    );
    if (review != null && op['state'] == 'REVIEW_REQUIRED') {
      await _request('/operations/${op['id']}/review', body: review);
      await _readProject();
    }
  }

  Future<Uri> _playbackUrl(Map<String, dynamic> op) async {
    final ticket = await _request('/operations/${op['id']}/playback');
    return (await _url('')).resolve(ticket['path'] as String);
  }

  Future<void> _copyDownloadLink(Map<String, dynamic> op) async {
    final url = await _playbackUrl(op);
    final downloadUrl = url
        .replace(queryParameters: {...url.queryParameters, 'download': '1'})
        .toString();
    await Clipboard.setData(ClipboardData(text: downloadUrl));
    if (mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text(
            'Video indirme bağlantısı panoya kopyalandı (15 dk geçerli).',
          ),
        ),
      );
    }
  }

  @override
  void dispose() {
    _timer?.cancel();
    _elapsedTicker?.cancel();
    if (widget.client == null) _client.close();
    _key.dispose();
    _duration.dispose();
    _childName.dispose();
    _target.dispose();
    _revisionNote.dispose();
    _continuationPrompt.dispose();
    _continuationSeconds.dispose();
    super.dispose();
  }

  Widget _stepPill(int step, String label) {
    final current = _activeStep;
    final done = current > step;
    final active = current == step;
    final bg = done
        ? AppColors.emeraldSoft
        : active
        ? AppColors.primarySoft
        : AppColors.surfaceSubtle;
    final fg = done
        ? AppColors.emerald
        : active
        ? AppColors.primary
        : AppColors.inkMuted;
    return AppStatusBadge(
      label: '$step. $label',
      background: bg,
      foreground: fg,
      icon: done
          ? Icons.check_circle_rounded
          : active
          ? Icons.radio_button_checked_rounded
          : Icons.circle_outlined,
    );
  }

  @override
  Widget build(BuildContext context) {
    final guided = _project?['context']?['guided'] as Map?;
    final plan = guided?['plan'] as Map?;
    final op = _operation;
    final state = op?['state'];
    final busy = _activity != null;
    final hasImage = _project?['referenceImage'] != null;
    final isContinuation = guided?['continuationOf'] != null;
    final chain = _autoChain;
    final totalSegments =
        (chain?['totalSegments'] as int?) ??
        ((plan?['segments'] as List?)?.length ?? 1);
    final currentSegment = ((chain?['segmentIndex'] as int?) ?? 0) + 1;
    final reviewingSegment = chain?['status'] == 'reviewing';
    final rejectedSegment = chain?['stopReason'] == 'segment_quality_rejected';
    final playable =
        (state == 'REVIEW_REQUIRED' || state == 'ACCEPTED') &&
        _project?['simulated'] != true &&
        chain?['status'] != 'running';
    final videoReady = playable && !reviewingSegment && !rejectedSegment;
    final elapsedSeconds = _elapsedGenerationSeconds(op);
    final actualDuration =
        op?['data']?['result']?['technical']?['durationSeconds'] as num?;
    final activeProfiles = _resolveProjectProfiles(guided);
    final activeProfileBadge = _profileSummaryBadge(activeProfiles);

    return Scaffold(
      appBar: AppBar(
        toolbarHeight: 60,
        title: const Text('Senaryodan Video Üret'),
        actions: [
          AppCircleIconButton(
            iconKey: const ValueKey('guided-archive-button'),
            tooltip: 'Üretilen Videolarım',
            onPressed: busy ? null : _openArchive,
            icon: Icons.video_library_outlined,
          ),
          if (_id != null)
            AppCircleIconButton(
              tooltip: 'Durumu yenile',
              onPressed: busy
                  ? null
                  : () => _work('Durum yenileniyor…', _readProject),
              icon: Icons.refresh_rounded,
            ),
          const SizedBox(width: 10),
        ],
      ),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          AppHeroBanner(
            title: 'Otomatik Video Stüdyosu',
            subtitle: 'Önce başlangıç görselini onaylayın; ardından video (180 sn\'ye kadar) otomatik olarak hazırlanır.',
            chips: [
              for (final id in _behaviorIds)
                AppHeroChip(icon: Icons.psychology_outlined, label: id),
              if (activeProfileBadge != null)
                AppHeroChip(
                  icon: Icons.tune_rounded,
                  label: 'Profil: $activeProfileBadge',
                ),
              if (plan != null)
                AppHeroChip(
                  label: '${plan['duration']} sn',
                  icon: Icons.timer_outlined,
                ),
              if (totalSegments > 1)
                AppHeroChip(
                  label: '$totalSegments parça otomatik zincir',
                  icon: Icons.auto_awesome_motion_rounded,
                ),
              if (isContinuation && totalSegments <= 1)
                const AppHeroChip(
                  label: 'Son Kareden Devam',
                  icon: Icons.auto_awesome_motion_rounded,
                ),
            ],
          ),
          const SizedBox(height: 14),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              _stepPill(1, 'Sahne'),
              _stepPill(2, 'İlk Görsel Onayı'),
              _stepPill(3, 'Video'),
            ],
          ),
          const SizedBox(height: 14),
          if (busy) ...[
            Card(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      _activity!,
                      style: const TextStyle(
                        fontWeight: FontWeight.w600,
                        color: AppColors.ink,
                      ),
                    ),
                    const SizedBox(height: 10),
                    const LinearProgressIndicator(),
                  ],
                ),
              ),
            ),
            const SizedBox(height: 12),
          ],
          if (_error != null) ...[
            Card(
              color: AppColors.roseSoft,
              child: Padding(
                padding: const EdgeInsets.all(14),
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const Icon(
                      Icons.error_outline_rounded,
                      color: AppColors.rose,
                      size: 20,
                    ),
                    const SizedBox(width: 10),
                    Expanded(
                      child: Text(
                        _error!,
                        style: const TextStyle(
                          color: AppColors.rose,
                          fontSize: 13.5,
                        ),
                      ),
                    ),
                  ],
                ),
              ),
            ),
            const SizedBox(height: 12),
          ],
          if (_needsAccessKey) ...[
            Card(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const AppSectionHeader(
                      title: 'Sunucu Bağlantı Anahtarı',
                      subtitle: 'Bu sunucuda video üretimi için erişim anahtarı gerekiyor.',
                    ),
                    TextField(
                      key: const ValueKey('guided-access-key'),
                      controller: _key,
                      obscureText: true,
                      enabled: !busy,
                      onSubmitted: (_) {
                        if (!busy && _key.text.trim().isNotEmpty) {
                          _openArchive();
                        }
                      },
                      decoration: const InputDecoration(
                        labelText: 'Erişim anahtarı',
                      ),
                    ),
                    const SizedBox(height: 10),
                    FilledButton.icon(
                      onPressed: busy ? null : _openArchive,
                      icon: const Icon(Icons.video_library_outlined, size: 18),
                      label: const Text('Bağlan ve Videolarımı Göster'),
                    ),
                  ],
                ),
              ),
            ),
            const SizedBox(height: 12),
          ],

          // ADIM 1: Sahne özeti ve hazırlık
          Card(
            key: const ValueKey('guided-step-1-card'),
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  const AppSectionHeader(
                    title: '1. Sahne Özeti',
                    subtitle: 'Seçilen davranışlar ve sahne metni İngilizce prodüksiyon planına dönüştürülür.',
                  ),
                  if ((guided?['request']?['sceneContext'] as String? ??
                          widget.request['sceneContext'] as String)
                      .trim()
                      .isNotEmpty)
                    Text(
                      guided?['request']?['sceneContext'] as String? ??
                          widget.request['sceneContext'] as String,
                      style: const TextStyle(
                        fontSize: 14,
                        height: 1.45,
                        color: AppColors.ink,
                      ),
                    ),
                  if (_id == null) ...[
                    const SizedBox(height: 12),
                    SwitchListTile(
                      key: const ValueKey('guided-template-switch'),
                      contentPadding: EdgeInsets.zero,
                      title: const Text('3 × 45 sn sabit şablon (isteğe bağlı)'),
                      subtitle: Text(
                        _templateSupported
                            ? 'Denenmiş davranış tarifleri, parça kapısı ve son durgun kareden devam. Toplam 135 sn.'
                            : _hasUnsupportedTemplateCard
                            ? 'Seçilen davranışlardan biri (D03/D04) şablonda henüz yok; serbest mod kullanılır.'
                            : '3 × 45 sn şablon için en az 6–7 davranış (9 yuva) gerekir; şu an serbest mod aktif.',
                      ),
                      value: _useTemplate,
                      onChanged: busy || !_templateSupported
                          ? null
                          : (value) => setState(() => _templateMode = value),
                    ),
                    if (_useTemplate) ...[
                      TextField(
                        key: const ValueKey('guided-template-name'),
                        controller: _childName,
                        enabled: !busy,
                        decoration: const InputDecoration(
                          labelText: 'Çocuğun adı (seslenmede kullanılır)',
                        ),
                      ),
                      const SizedBox(height: 10),
                      Wrap(
                        spacing: 12,
                        runSpacing: 8,
                        children: [
                          SegmentedButton<String>(
                            segments: const [
                              ButtonSegment(value: 'she', label: Text('Kız')),
                              ButtonSegment(value: 'he', label: Text('Erkek')),
                            ],
                            selected: {_pronoun},
                            onSelectionChanged: busy
                                ? null
                                : (v) => setState(() => _pronoun = v.first),
                          ),
                          SegmentedButton<String>(
                            segments: const [
                              ButtonSegment(
                                value: 'father',
                                label: Text('Baba'),
                              ),
                              ButtonSegment(
                                value: 'mother',
                                label: Text('Anne'),
                              ),
                            ],
                            selected: {_adult},
                            onSelectionChanged: busy
                                ? null
                                : (v) => setState(() => _adult = v.first),
                          ),
                        ],
                      ),
                      if (_behaviorIds.contains('D02')) ...[
                        const SizedBox(height: 10),
                        TextField(
                          controller: _target,
                          enabled: !busy,
                          decoration: const InputDecoration(
                            labelText: 'İşaret edilecek oyuncak (İngilizce, görseldeki gibi)',
                          ),
                        ),
                      ],
                      const SizedBox(height: 12),
                      for (final id in _behaviorIds)
                        Padding(
                          padding: const EdgeInsets.only(bottom: 6),
                          child: Row(
                            children: [
                              Expanded(
                                child: Text(
                                  '$id · ${_templateCardNames[id] ?? ''}',
                                  style: const TextStyle(fontSize: 13.5),
                                ),
                              ),
                              SegmentedButton<String>(
                                key: ValueKey('guided-template-profile-$id'),
                                segments: const [
                                  ButtonSegment(
                                    value: 'tipik',
                                    label: Text('Tipik'),
                                  ),
                                  ButtonSegment(
                                    value: 'atipik',
                                    label: Text('Atipik'),
                                  ),
                                ],
                                selected: {
                                  _profiles[id] == 'atipik'
                                      ? 'atipik'
                                      : 'tipik',
                                },
                                onSelectionChanged: busy
                                    ? null
                                    : (v) => setState(
                                        () => _profiles[id] = v.first,
                                      ),
                              ),
                            ],
                          ),
                        ),
                      if (_behaviorIds.any((id) => _profiles[id] == 'belirsiz'))
                        const Padding(
                          padding: EdgeInsets.only(bottom: 6),
                          child: Text(
                            'Not: 3 × 45 sn şablon modu Tipik ve Atipik destekler; Belirsiz seçilen kartlar şablonda Tipik alınır.',
                            style: TextStyle(
                              fontSize: 12,
                              color: AppColors.amber,
                            ),
                          ),
                        ),
                      const Text(
                        'Her parçada 3 uyaran olur; boş kalan yerler ikinci seslenme/gülümseme denemesiyle dolar. Etiketler videoda ölçülen zamanlardan çıkarılır.',
                        style: TextStyle(
                          fontSize: 12,
                          color: AppColors.inkMuted,
                        ),
                      ),
                    ],
                    const SizedBox(height: 16),
                    if (!_useTemplate) ...[
                      const Text(
                        'Davranış profili (hedef tepki)',
                        style: TextStyle(
                          fontWeight: FontWeight.w600,
                          fontSize: 13.5,
                          color: AppColors.ink,
                        ),
                      ),
                      const SizedBox(height: 4),
                      const Text(
                        'Her kart için Gözlendi, Gözlenmedi (atipik) veya Belirsiz seçebilirsiniz.',
                        style: TextStyle(
                          fontSize: 12,
                          color: AppColors.inkMuted,
                        ),
                      ),
                      const SizedBox(height: 8),
                      Wrap(
                        spacing: 6,
                        runSpacing: 6,
                        children: [
                          ActionChip(
                            key: const ValueKey('guided-profile-preset-tipik'),
                            label: const Text('Tümü Gözlendi'),
                            onPressed: busy
                                ? null
                                : () => _applyProfilePreset('tipik'),
                          ),
                          ActionChip(
                            key: const ValueKey('guided-profile-preset-atipik'),
                            label: const Text('Tümü Gözlenmedi (Atipik)'),
                            onPressed: busy
                                ? null
                                : () => _applyProfilePreset('atipik'),
                          ),
                          ActionChip(
                            key: const ValueKey('guided-profile-preset-karma'),
                            label: const Text('Karma (Atipik + Tipik)'),
                            onPressed: busy
                                ? null
                                : () => _applyProfilePreset('karma'),
                          ),
                        ],
                      ),
                      const SizedBox(height: 10),
                      for (final id in _behaviorIds)
                        Padding(
                          padding: const EdgeInsets.only(bottom: 8),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(
                                '$id · ${_allCardNames[id] ?? ''}',
                                style: const TextStyle(
                                  fontSize: 13,
                                  fontWeight: FontWeight.w500,
                                  color: AppColors.ink,
                                ),
                              ),
                              const SizedBox(height: 4),
                              Wrap(
                                spacing: 6,
                                runSpacing: 4,
                                children: [
                                  for (final opt in const [
                                    ('tipik', 'Gözlendi', AppColors.emeraldSoft),
                                    ('atipik', 'Gözlenmedi', AppColors.roseSoft),
                                    ('belirsiz', 'Belirsiz', AppColors.amberSoft),
                                  ])
                                    ChoiceChip(
                                      key: ValueKey(
                                        'guided-free-profile-$id-${opt.$1}',
                                      ),
                                      visualDensity: VisualDensity.compact,
                                      label: Text(
                                        opt.$2,
                                        style: const TextStyle(fontSize: 12),
                                      ),
                                      selected:
                                          (_profiles[id] ?? 'tipik') == opt.$1,
                                      selectedColor: opt.$3,
                                      onSelected: busy
                                          ? null
                                          : (selected) {
                                              if (selected) {
                                                setState(
                                                  () => _profiles[id] = opt.$1,
                                                );
                                              }
                                            },
                                    ),
                                ],
                              ),
                            ],
                          ),
                        ),
                      const SizedBox(height: 8),
                      TextField(
                        key: const ValueKey('guided-duration-input'),
                        controller: _duration,
                        enabled: !busy,
                        keyboardType: TextInputType.number,
                        onChanged: (_) => setState(() {}),
                        decoration: InputDecoration(
                          labelText: 'Video süresi (saniye)',
                          helperMaxLines: 2,
                          helperText: _minimumSeconds > _maxTotalSeconds
                              ? 'Seçilen davranışlar $_maxTotalSeconds saniyeyi aşıyor.'
                              : 'En az $_minimumSeconds sn · en fazla $_maxTotalSeconds sn (3 dk). 45 sn üzeri otomatik parçalanıp birleştirilir.',
                        ),
                      ),
                      Builder(
                        builder: (_) {
                          final entered = int.tryParse(_duration.text.trim());
                          final effectiveS = entered ?? _minimumSeconds;
                          final segs = (effectiveS / 45).ceil().clamp(1, 4);
                          if (_behaviorIds.length <= segs * 3) {
                            return const SizedBox.shrink();
                          }
                          return Padding(
                            padding: const EdgeInsets.only(top: 6),
                            child: Text(
                              'Öneri: 45 sn’lik parçaya 3’ten fazla davranış sıkışması hareket hızını ve nesne sürekliliğini zorlaştırabilir. '
                              '${_behaviorIds.length >= 10 ? '180 sn seçmeniz veya ' : ''}daha az davranışla ilerlemeniz önerilir.',
                              style: const TextStyle(
                                fontSize: 12,
                                color: AppColors.amber,
                              ),
                            ),
                          );
                        },
                      ),
                    ],
                    const SizedBox(height: 8),
                    SwitchListTile(
                      contentPadding: EdgeInsets.zero,
                      title: const Text('Başlangıç görselini otomatik üret'),
                      subtitle: const Text(
                        'Kapatırsanız galeriden kendi fotoğrafınızı yükleyebilirsiniz.',
                      ),
                      value: _autoImage,
                      onChanged: busy
                          ? null
                          : (value) => setState(() => _autoImage = value),
                    ),
                    const SizedBox(height: 10),
                    FilledButton.icon(
                      key: const ValueKey('guided-prepare-button'),
                      onPressed: busy
                          ? null
                          : () => _work('Sahne doğrulanıyor…', _prepare),
                      icon: const Icon(Icons.auto_awesome_rounded),
                      label: Text(
                        _autoImage
                            ? 'Başlangıç Görselini ve Planı Hazırla'
                            : 'Sahne Planını Hazırla',
                      ),
                    ),
                    const SizedBox(height: 6),
                    Wrap(
                      spacing: 8,
                      runSpacing: 4,
                      children: [
                        TextButton.icon(
                          key: const ValueKey('guided-open-archive'),
                          onPressed: busy ? null : _openArchive,
                          icon: const Icon(
                            Icons.video_library_outlined,
                            size: 18,
                          ),
                          label: const Text('Üretilen Videolarım'),
                        ),
                        TextButton.icon(
                          key: const ValueKey('guided-open-last'),
                          onPressed: busy
                              ? null
                              : () => _work(
                                  'Kayıtlı çalışma açılıyor…',
                                  () async {
                                    final prefs =
                                        await SharedPreferences.getInstance();
                                    final id = prefs.getString(
                                      await _storageKey(),
                                    );
                                    if (id == null) {
                                      throw const FormatException(
                                        'Bu sunucuda kayıtlı bir video çalışması bulunamadı.',
                                      );
                                    }
                                    _id = id;
                                    await _syncConfig();
                                    await _readProject();
                                  },
                                ),
                          icon: const Icon(Icons.history_rounded, size: 18),
                          label: const Text('Son kayıtlı çalışmayı aç'),
                        ),
                      ],
                    ),
                  ] else ...[
                    if (activeProfiles != null && activeProfiles.isNotEmpty) ...[
                      const SizedBox(height: 10),
                      Wrap(
                        key: const ValueKey('guided-active-profiles-summary'),
                        spacing: 6,
                        runSpacing: 6,
                        children: [
                          for (final id in _behaviorIds)
                            if (activeProfiles[id] != null)
                              AppStatusBadge(
                                label:
                                    '$id: ${_profileLabel(activeProfiles[id]?.toString())}',
                                foreground: _profileBadgeColor(
                                  _profileSummaryBadge({id: activeProfiles[id]}),
                                ),
                                background: _profileBadgeColor(
                                  _profileSummaryBadge({id: activeProfiles[id]}),
                                ).withValues(alpha: 0.12),
                              ),
                        ],
                      ),
                    ],
                    const SizedBox(height: 12),
                    Wrap(
                      spacing: 8,
                      runSpacing: 8,
                      children: [
                        if (_project != null && guided?['planState'] == null)
                          FilledButton(
                            onPressed: busy
                                ? null
                                : () => _work(
                                    'Sahne planı hazırlanıyor…',
                                    _preparePlan,
                                  ),
                            child: const Text('Sahne Planını Hazırla'),
                          ),
                        if (_project != null && guided?['planState'] == 'running' && !busy)
                          OutlinedButton.icon(
                            onPressed: () => _work('Durum yenileniyor…', _readProject),
                            icon: const Icon(Icons.sync_rounded, size: 18),
                            label: const Text('Plan durumunu yenile'),
                          ),
                        if (_canRetryStage(guided, 'planState'))
                          OutlinedButton.icon(
                            onPressed: busy
                                ? null
                                : () => _work(
                                    'Sahne planı yeniden hazırlanıyor…',
                                    () => _preparePlan(retry: true),
                                  ),
                            icon: const Icon(Icons.refresh_rounded, size: 18),
                            label: const Text('Planı Yeniden Hazırla'),
                          ),
                        if (guided != null &&
                            guided['request'] is Map &&
                            guided['template'] == null &&
                            !isContinuation)
                          OutlinedButton.icon(
                            key: const ValueKey('guided-edit-scene'),
                            onPressed: busy ? null : () => _reviseScene(guided),
                            icon: const Icon(Icons.edit_outlined, size: 18),
                            label: const Text('Senaryoyu düzenle'),
                          ),
                        TextButton.icon(
                          onPressed: busy
                              ? null
                              : () {
                                  _timer?.cancel();
                                  _elapsedTicker?.cancel();
                                  _elapsedTicker = null;
                                  setState(() {
                                    _id = null;
                                    _project = null;
                                    _error = null;
                                    _cachedImageKey = null;
                                    _cachedImageFuture = null;
                                    _revisionNote.clear();
                                  });
                                },
                          icon: const Icon(Icons.add_rounded, size: 18),
                          label: const Text('Yeni çalışma başlat'),
                        ),
                      ],
                    ),
                  ],
                ],
              ),
            ),
          ),

          // ADIM 2: Başlangıç Görseli Onayı
          if (plan != null) ...[
            const SizedBox(height: 14),
            Card(
              key: const ValueKey('guided-step-2-card'),
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    AppSectionHeader(
                      title: '2. Başlangıç Görseli Onayı',
                      subtitle:
                          'Yüzler, eller ve tüm nesneler net ve kadraj içinde olmalı; gerekiyorsa düzeltme notuyla yenileyin.',
                      badge: hasImage
                          ? const AppStatusBadge(
                              label: 'Görsel Hazır',
                              background: AppColors.emeraldSoft,
                              foreground: AppColors.emerald,
                              icon: Icons.check_circle_outline_rounded,
                            )
                          : const AppStatusBadge(
                              label: 'Görsel Bekleniyor',
                              background: AppColors.amberSoft,
                              foreground: AppColors.amber,
                            ),
                    ),
                    if (hasImage) ...[
                      ClipRRect(
                        borderRadius: BorderRadius.circular(12),
                        child: Container(
                          color: AppColors.surfaceSubtle,
                          constraints: const BoxConstraints(maxHeight: 280),
                          child: FutureBuilder<Map<String, dynamic>>(
                            future: _referenceImageData(
                              '${_project?['referenceImage']?['hash'] ?? ''}',
                            ),
                            builder: (context, snapshot) {
                              final data = snapshot.data;
                              if (data == null) {
                                return const SizedBox(
                                  height: 180,
                                  child: Center(
                                    child: CircularProgressIndicator(),
                                  ),
                                );
                              }
                              return Image.network(
                                (data['url'] as Uri).toString(),
                                headers: data['headers'] as Map<String, String>,
                                fit: BoxFit.contain,
                                key: ValueKey(
                                  _project?['referenceImage']?['hash'],
                                ),
                                errorBuilder: (_, _, _) => const Padding(
                                  padding: EdgeInsets.all(24),
                                  child: Text(
                                    'Başlangıç görseli önizlenemedi.',
                                    textAlign: TextAlign.center,
                                  ),
                                ),
                              );
                            },
                          ),
                        ),
                      ),
                      const SizedBox(height: 12),
                    ],
                    if ((_project?['attempts'] ?? 0) == 0 &&
                        !_isSubmitting(state)) ...[
                      if (hasImage && _canRegenerateImage(guided)) ...[
                        TextField(
                          key: const ValueKey('guided-image-revision-input'),
                          controller: _revisionNote,
                          enabled: !busy,
                          maxLines: 2,
                          maxLength: 400,
                          decoration: const InputDecoration(
                            labelText: 'Görsel düzeltme notu (isteğe bağlı · yeniden üretmek için)',
                            hintText: 'Türkçe veya İngilizce yazabilirsiniz · Örn: Kamerayı biraz geri çek, mavi kova çocuğun önünde olsun',
                          ),
                        ),
                        const SizedBox(height: 10),
                      ],
                      if (hasImage && totalSegments > 1)
                        CheckboxListTile(
                          key: const ValueKey('guided-review-between-segments'),
                          contentPadding: EdgeInsets.zero,
                          title: const Text(
                            'Sonraki parçadan önce görüntüyü onayla',
                          ),
                          value: _reviewBetweenSegments,
                          onChanged: busy
                              ? null
                              : (value) => setState(() {
                                  _reviewBetweenSegments = value == true;
                                }),
                        ),
                      if (hasImage)
                        FilledButton.icon(
                          key: const ValueKey('guided-produce-button'),
                          onPressed: busy
                              ? null
                              : () => _work(
                                  'Video üretimi başlatılıyor…',
                                  _produce,
                                ),
                          icon: const Icon(Icons.movie_creation_rounded),
                          label: Text(
                            totalSegments > 1
                                ? 'Görsel Uygun — ${plan['duration']} sn Videoyu Üret ($totalSegments Parça)'
                                : 'Görsel Uygun — Videoyu Üret',
                          ),
                        ),
                      const SizedBox(height: 8),
                      Wrap(
                        spacing: 8,
                        runSpacing: 8,
                        children: [
                          if (!hasImage && guided?['image'] == null)
                            FilledButton.tonalIcon(
                              key: const ValueKey('guided-generate-image'),
                              onPressed: busy
                                  ? null
                                  : () => _work(
                                      'Başlangıç görseli üretiliyor…',
                                      _generateImage,
                                    ),
                              icon: const Icon(Icons.image_outlined, size: 18),
                              label: const Text('Başlangıç Görseli Üret'),
                            ),
                          if (hasImage && _canRegenerateImage(guided))
                            OutlinedButton.icon(
                              key: const ValueKey('guided-regenerate-image'),
                              onPressed: busy
                                  ? null
                                  : () => _work(
                                      'Başlangıç görseli yeniden üretiliyor…',
                                      () => _generateImage(regenerate: true),
                                    ),
                              icon: const Icon(
                                Icons.auto_fix_high_rounded,
                                size: 18,
                              ),
                              label: const Text('Görseli Yeniden Üret'),
                            ),
                          if (!hasImage && _canRetryStage(guided, 'image'))
                            OutlinedButton.icon(
                              key: const ValueKey('guided-retry-image'),
                              onPressed: busy
                                  ? null
                                  : () => _work(
                                      'Başlangıç görseli tekrar üretiliyor…',
                                      () => _generateImage(retry: true),
                                    ),
                              icon: const Icon(Icons.refresh_rounded, size: 18),
                              label: const Text('Tekrar Üret'),
                            ),
                          OutlinedButton.icon(
                            key: const ValueKey('guided-pick-image'),
                            onPressed: busy
                                ? null
                                : () => _work('Görsel yükleniyor…', _pickImage),
                            icon: const Icon(
                              Icons.photo_library_outlined,
                              size: 18,
                            ),
                            label: const Text('Galeriden Seç'),
                          ),
                        ],
                      ),
                    ],
                    const SizedBox(height: 8),
                    if ((guided == null
                            ? null
                            : GuidedPlanGraphConverter.convert(
                                Map<String, dynamic>.from(guided),
                                projectId: _id,
                              ))
                        case final graphBundle?) ...[
                      OutlinedButton.icon(
                        key: const ValueKey('guided-open-scenario-graph'),
                        onPressed: () {
                          Navigator.of(context).push(
                            MaterialPageRoute<void>(
                              builder: (_) => ScenarioGraphScreen(
                                graph: graphBundle.graph,
                                sourceLabel: graphBundle.sourceLabel,
                                highlight: graphBundle.highlight,
                              ),
                            ),
                          );
                        },
                        icon: const Icon(Icons.account_tree_outlined, size: 18),
                        label: const Text('Senaryo Grafını Göster'),
                      ),
                      const SizedBox(height: 4),
                    ],
                    ExpansionTile(
                      key: const PageStorageKey('guided-prompts-tile'),
                      tilePadding: EdgeInsets.zero,
                      title: const Text(
                        'Sahne zamanlaması ve İngilizce promptlar',
                        style: TextStyle(fontSize: 13.5),
                      ),
                      children: [
                        for (final cue in plan['cues'] as List? ?? [])
                          Padding(
                            padding: const EdgeInsets.only(bottom: 6),
                            child: Align(
                              alignment: Alignment.centerLeft,
                              child: Text(
                                '${cue['behaviorId']}'
                                '${cue['profile'] == null ? '' : ' [${_profileLabel(cue['profile'] as String?)}]'}'
                                ' · ${cue['start']}–${cue['end']} sn · gözlem ${cue['observeUntil']} sn\'ye kadar'
                                '${cue['target'] == null ? '' : ' (${cue['target']})'}',
                                style: const TextStyle(
                                  fontSize: 12.5,
                                  color: AppColors.inkMuted,
                                ),
                              ),
                            ),
                          ),
                        const SizedBox(height: 6),
                        const Align(
                          alignment: Alignment.centerLeft,
                          child: Text(
                            'Başlangıç görseli promptu',
                            style: TextStyle(
                              fontWeight: FontWeight.w600,
                              fontSize: 12.5,
                            ),
                          ),
                        ),
                        const SizedBox(height: 4),
                        SelectionArea(
                          child: Text(
                            plan['imagePrompt'] as String,
                            style: const TextStyle(fontSize: 12),
                          ),
                        ),
                        const SizedBox(height: 10),
                        const Align(
                          alignment: Alignment.centerLeft,
                          child: Text(
                            'Video promptu',
                            style: TextStyle(
                              fontWeight: FontWeight.w600,
                              fontSize: 12.5,
                            ),
                          ),
                        ),
                        const SizedBox(height: 4),
                        SelectionArea(
                          child: Text(
                            plan['videoPrompt'] as String,
                            style: const TextStyle(fontSize: 12),
                          ),
                        ),
                      ],
                    ),
                  ],
                ),
              ),
            ),
          ],

          // ADIM 3: Video Durumu, Üretim Süresi, Oynatma ve Son Kareden Devam
          if (op != null && _activeStep == 3) ...[
            const SizedBox(height: 14),
            Card(
              key: const ValueKey('guided-step-3-card'),
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    AppSectionHeader(
                      title: '3. Video Üretimi',
                      subtitle: _isSubmitting(state)
                          ? (totalSegments > 1
                                ? 'Parça $currentSegment / $totalSegments üretiliyor. Uygulamayı kapatsanız bile sunucu zinciri tamamlar.'
                                : 'Video hazırlanıyor. Uygulamayı kapatsanız bile sunucu takibe devam eder.')
                          : reviewingSegment
                          ? 'Parça $currentSegment / $totalSegments hazır. Kişilerin doğal hareketini, nesne sürekliliğini ve davranışın temposunu izleyip karar verin.'
                          : videoReady
                          ? 'Video hazır; doğrudan izleyebilir, tek tıkla onaylayabilir veya indirebilirsiniz.'
                          : state == 'SUBMISSION_UNKNOWN'
                          ? 'Gönderim yanıtı kayboldu; çift ücret riskine karşı otomatik tekrar yapılmaz. Sağlayıcı panelinden durumu kontrol edin.'
                          : state == 'FAILED'
                          ? 'Video üretimi tamamlanamadı.'
                          : 'İşlem kaydı güncel.',
                      badge: videoReady
                          ? AppStatusBadge(
                              label: state == 'ACCEPTED'
                                  ? 'Onaylandı'
                                  : 'Hazır',
                              background: AppColors.emeraldSoft,
                              foreground: AppColors.emerald,
                              icon: Icons.check_circle_rounded,
                            )
                          : _isSubmitting(state)
                          ? AppStatusBadge(
                              label: totalSegments > 1
                                  ? 'Parça $currentSegment/$totalSegments'
                                  : 'Üretiliyor',
                              background: AppColors.primarySoft,
                              foreground: AppColors.primary,
                              icon: Icons.hourglass_top_rounded,
                            )
                          : state == 'SUBMISSION_UNKNOWN'
                          ? const AppStatusBadge(
                              label: 'Gönderim Belirsiz',
                              background: AppColors.amberSoft,
                              foreground: AppColors.amber,
                              icon: Icons.warning_amber_rounded,
                            )
                          : state == 'FAILED'
                          ? const AppStatusBadge(
                              label: 'Başarısız',
                              background: AppColors.roseSoft,
                              foreground: AppColors.rose,
                            )
                          : null,
                    ),
                    if (elapsedSeconds != null)
                      Padding(
                        padding: const EdgeInsets.only(bottom: 10),
                        child: Wrap(
                          spacing: 8,
                          runSpacing: 6,
                          children: [
                            AppStatusBadge(
                              key: const ValueKey('guided-elapsed-badge'),
                              label: _isSubmitting(state)
                                  ? 'Geçen üretim süresi: ${_formatElapsed(elapsedSeconds)}'
                                  : 'Üretim süresi: ${_formatElapsed(elapsedSeconds)}',
                              background: AppColors.surfaceSubtle,
                              foreground: AppColors.inkSecondary,
                              icon: Icons.schedule_rounded,
                            ),
                            if (actualDuration != null)
                              AppStatusBadge(
                                label:
                                    'Video: ${actualDuration.toStringAsFixed(1)} sn',
                                background: AppColors.primarySoft,
                                foreground: AppColors.primary,
                                icon: Icons.videocam_outlined,
                              ),
                          ],
                        ),
                      ),
                    if (chain?['status'] == 'stopped')
                      Padding(
                        padding: const EdgeInsets.only(bottom: 10),
                        child: Text(
                          rejectedSegment
                              ? 'Parça reddedildi. Sonraki parçalar başlatılmadı.'
                              : chain?['stopReason'] == 'speech_gate_failed'
                              ? 'Parça kapısı zinciri durdurdu: ${_gateReasonText(chain?['gateReasons'])}. Sonraki parça için ücret harcanmadı.'
                              : videoReady
                              ? 'Otomatik parça zinciri durdu; bu ana kadar birleştirilen bölüm aşağıda hazırdır.'
                              : 'Otomatik parça zinciri durduruldu; güvenli tarafta kalmak için yeni parça başlatılmadı.',
                          style: const TextStyle(
                            color: AppColors.amber,
                            fontSize: 12.5,
                            fontWeight: FontWeight.w500,
                          ),
                        ),
                      ),
                    if (_project?['simulated'] == true)
                      const Padding(
                        padding: EdgeInsets.only(bottom: 10),
                        child: Text(
                          'Deneme modu aktif (gerçek video üretilmez).',
                          style: TextStyle(
                            color: AppColors.inkMuted,
                            fontSize: 13,
                          ),
                        ),
                      ),
                    if (_isSubmitting(state))
                      const Padding(
                        padding: EdgeInsets.symmetric(vertical: 8),
                        child: LinearProgressIndicator(),
                      ),
                    if (state == 'SUBMISSION_UNKNOWN')
                      const Text(
                        'Üretim sonucu henüz doğrulanamadı. Bir süre sonra yenileyin.',
                        style: TextStyle(color: AppColors.amber),
                      ),
                    for (final check
                        in op['data']?['inspection']?['checks'] as List? ?? [])
                      if (check['status'] == 'FAIL')
                        Padding(
                          padding: const EdgeInsets.only(bottom: 6),
                          child: Text(
                            check['message'] as String,
                            style: const TextStyle(
                              color: AppColors.rose,
                              fontSize: 13,
                            ),
                          ),
                        ),
                    if (state == 'FAILED' &&
                        _project?['attempts'] == 1 &&
                        plan != null)
                      FilledButton.icon(
                        key: const ValueKey('guided-retry-produce'),
                        onPressed: busy
                            ? null
                            : () => _work(
                                'Video üretimi tekrar başlatılıyor…',
                                () => _produce(retry: true),
                              ),
                        icon: const Icon(Icons.replay_rounded),
                        label: const Text('Aynı Görselle Tekrar Üret'),
                      ),
                    if ((reviewingSegment || rejectedSegment) && playable)
                      Wrap(
                        spacing: 8,
                        runSpacing: 8,
                        children: [
                          FilledButton.tonalIcon(
                            key: const ValueKey('guided-preview-segment'),
                            onPressed: busy
                                ? null
                                : () => _work(
                                    'Parça açılıyor…',
                                    () => _playVideo(op, segmentPreview: true),
                                  ),
                            icon: const Icon(Icons.play_circle_outline_rounded),
                            label: const Text('Parçayı İzle'),
                          ),
                          if (reviewingSegment) ...[
                            FilledButton(
                              key: const ValueKey('guided-approve-segment'),
                              onPressed: busy
                                  ? null
                                  : () => _work(
                                      'Sonraki parça başlatılıyor…',
                                      () => _reviewSegment(
                                        op['id'] as String,
                                        'continue',
                                      ),
                                    ),
                              child: const Text(
                                'Onayla ve Sonraki Parçayı Üret',
                              ),
                            ),
                            OutlinedButton(
                              key: const ValueKey('guided-stop-chain'),
                              onPressed: busy
                                  ? null
                                  : () => _work(
                                      'Zincir durduruluyor…',
                                      () => _reviewSegment(
                                        op['id'] as String,
                                        'stop',
                                      ),
                                    ),
                              child: const Text('Parçayı Reddet ve Durdur'),
                            ),
                          ],
                        ],
                      ),
                    if (videoReady) ...[
                      Wrap(
                        spacing: 8,
                        runSpacing: 8,
                        children: [
                          FilledButton.icon(
                            key: const ValueKey('guided-open-video'),
                            onPressed: busy
                                ? null
                                : () => _work(
                                    'Video açılıyor…',
                                    () => _playVideo(op),
                                  ),
                            icon: const Icon(Icons.play_circle_outline_rounded),
                            label: const Text('Videoyu İzle'),
                          ),
                          if (state == 'REVIEW_REQUIRED' &&
                              op['data']?['inspection']?['technicalPassed'] ==
                                  true)
                            FilledButton.tonalIcon(
                              key: const ValueKey('guided-quick-accept'),
                              onPressed: busy
                                  ? null
                                  : () => _work(
                                      'Video onaylanıyor…',
                                      _quickAccept,
                                    ),
                              icon: const Icon(Icons.check_rounded, size: 18),
                              label: const Text('Videoyu Onayla'),
                            ),
                          OutlinedButton.icon(
                            key: const ValueKey('guided-download-video'),
                            onPressed: busy
                                ? null
                                : () => _work(
                                    'İndirme bağlantısı hazırlanıyor…',
                                    () => _copyDownloadLink(op),
                                  ),
                            icon: const Icon(Icons.download_rounded, size: 18),
                            label: const Text('İndirme Bağlantısı'),
                          ),
                        ],
                      ),
                      const SizedBox(height: 6),
                      Align(
                        alignment: Alignment.centerLeft,
                        child: TextButton.icon(
                          key: const ValueKey('guided-researcher-review'),
                          onPressed: busy
                              ? null
                              : () => _work(
                                  'Araştırmacı incelemesi açılıyor…',
                                  () => _review(op),
                                ),
                          icon: const Icon(Icons.fact_check_outlined, size: 16),
                          label: const Text(
                            'Detaylı araştırmacı incelemesi (isteğe bağlı)',
                            style: TextStyle(fontSize: 12.5),
                          ),
                        ),
                      ),
                      if (state == 'ACCEPTED') ...[
                        const SizedBox(height: 8),
                        ExpansionTile(
                          key: const ValueKey('guided-continue-section'),
                          tilePadding: EdgeInsets.zero,
                          title: const Text(
                            'Son Kareden Sahneyi Uzat',
                            style: TextStyle(
                              fontWeight: FontWeight.w600,
                              fontSize: 14,
                            ),
                          ),
                          subtitle: const Text(
                            'Bu videonun son karesinden yeni bir klip üretip otomatik birleştirir.',
                            style: TextStyle(fontSize: 12),
                          ),
                          children: [
                            const SizedBox(height: 8),
                            TextField(
                              key: const ValueKey('guided-continuation-prompt'),
                              controller: _continuationPrompt,
                              enabled: !busy,
                              maxLines: 3,
                              decoration: const InputDecoration(
                                labelText: 'Devam sahnesinde ne olsun?',
                                hintText: 'Örn: Çocuk blokları kutuya bırakır, anne gülümseyerek sessizce izler.',
                              ),
                            ),
                            const SizedBox(height: 10),
                            TextField(
                              key: const ValueKey(
                                'guided-continuation-seconds',
                              ),
                              controller: _continuationSeconds,
                              enabled: !busy,
                              keyboardType: TextInputType.number,
                              decoration: const InputDecoration(
                                labelText: 'Eklenecek süre (2–45 sn)',
                              ),
                            ),
                            const SizedBox(height: 10),
                            Align(
                              alignment: Alignment.centerLeft,
                              child: FilledButton.tonalIcon(
                                key: const ValueKey('guided-continue-button'),
                                onPressed: busy
                                    ? null
                                    : () => _work(
                                        'Son kare alınıp devam videosu başlatılıyor…',
                                        _continueFromLastFrame,
                                      ),
                                icon: const Icon(
                                  Icons.auto_awesome_motion_rounded,
                                ),
                                label: const Text('Son Kareden Devam Üret'),
                              ),
                            ),
                            const SizedBox(height: 8),
                          ],
                        ),
                      ] else ...[
                        const SizedBox(height: 4),
                        const Text(
                          'Son kareden devam üretmek için önce "Videoyu Onayla" butonuna basın.',
                          style: TextStyle(
                            fontSize: 12.5,
                            color: AppColors.inkMuted,
                          ),
                        ),
                      ],
                    ],
                  ],
                ),
              ),
            ),
          ],
        ],
      ),
    );
  }
}

class _SimpleVideoPlayerDialog extends StatefulWidget {
  const _SimpleVideoPlayerDialog({
    required this.url,
    required this.canAccept,
    this.transcript,
    this.startPosition = Duration.zero,
  });

  final Uri url;
  final bool canAccept;
  final String? transcript;
  final Duration startPosition;

  @override
  State<_SimpleVideoPlayerDialog> createState() =>
      _SimpleVideoPlayerDialogState();
}

class _SimpleVideoPlayerDialogState extends State<_SimpleVideoPlayerDialog> {
  late final VideoPlayerController _controller =
      VideoPlayerController.networkUrl(widget.url);
  String? _error;

  @override
  void initState() {
    super.initState();
    _controller
        .initialize()
        .then((_) async {
          if (!mounted) return;
          if (widget.startPosition > Duration.zero) {
            await _controller.seekTo(widget.startPosition);
          }
          if (!mounted) return;
          setState(() {});
          await _controller.play();
        })
        .catchError((_) {
          if (mounted) setState(() => _error = 'Video oynatılamadı.');
        });
    _controller.addListener(() {
      if (mounted) setState(() {});
    });
  }

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final initialized = _controller.value.isInitialized;
    final playing = _controller.value.isPlaying;
    return AlertDialog(
      title: const Text('Üretilen Video'),
      content: SizedBox(
        width: 560,
        child: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              if (_error != null)
                Text(_error!, style: const TextStyle(color: AppColors.rose))
              else if (!initialized)
                const SizedBox(
                  height: 220,
                  child: Center(child: CircularProgressIndicator()),
                )
              else ...[
                ClipRRect(
                  borderRadius: BorderRadius.circular(10),
                  child: AspectRatio(
                    aspectRatio: _controller.value.aspectRatio > 0
                        ? _controller.value.aspectRatio
                        : 16 / 9,
                    child: VideoPlayer(_controller),
                  ),
                ),
                const SizedBox(height: 8),
                VideoProgressIndicator(_controller, allowScrubbing: true),
                const SizedBox(height: 8),
                Row(
                  children: [
                    IconButton(
                      onPressed: () =>
                          playing ? _controller.pause() : _controller.play(),
                      icon: Icon(
                        playing
                            ? Icons.pause_circle_filled_rounded
                            : Icons.play_circle_filled_rounded,
                        size: 32,
                        color: AppColors.primary,
                      ),
                    ),
                    Text(
                      '${_controller.value.position.inSeconds} / ${_controller.value.duration.inSeconds} sn',
                      style: const TextStyle(
                        fontSize: 13,
                        color: AppColors.inkSecondary,
                      ),
                    ),
                  ],
                ),
              ],
              if (widget.transcript != null &&
                  widget.transcript!.trim().isNotEmpty) ...[
                const SizedBox(height: 8),
                Text(
                  'Algılanan ses: "${widget.transcript}"',
                  style: const TextStyle(
                    fontSize: 12.5,
                    color: AppColors.inkMuted,
                  ),
                ),
              ],
            ],
          ),
        ),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.of(context).pop(false),
          child: const Text('Kapat'),
        ),
        if (widget.canAccept)
          FilledButton.icon(
            onPressed: () => Navigator.of(context).pop(true),
            icon: const Icon(Icons.check_rounded, size: 18),
            label: const Text('Videoyu Onayla'),
          ),
      ],
    );
  }
}
