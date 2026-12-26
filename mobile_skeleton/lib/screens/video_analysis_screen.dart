import 'dart:async';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:http/http.dart' as http;
import 'package:image_picker/image_picker.dart';
import 'package:video_player/video_player.dart';

import '../models/models.dart';
import '../widgets/floating_video_controls.dart';
import '../widgets/expandable_finding_card.dart';
import '../widgets/fullscreen_video_screen.dart';
import '../widgets/api_key_dialog.dart';
import '../widgets/finding_notification_pill.dart';
import '../services/server_api_service.dart';
import '../services/d01_pilot_service.dart';
import '../widgets/d01_pilot_panel.dart';
import '../widgets/d01_roi_preview.dart';
import '../models/d01_marked_input.dart';
import '../theme/app_theme.dart';
import '../widgets/app_ui_kit.dart';
import 'institutions_screen.dart';

class VideoAnalysisScreen extends StatefulWidget {
  final Future<XFile?> Function(ImageSource)? pickVideo;
  final ValueNotifier<bool>? tabVisibility;
  final dynamic analysisService;
  final Future<Map<String, dynamic>> Function(
    File videoFile, {
    void Function(String stage)? onStage,
  })?
  analyzeVideo;
  final Future<void> Function(String jobId)? cancelAnalysisJob;
  final bool experimentalD01;
  final D01PilotApi? pilotApi;
  final String initialPilotAccessKey;

  const VideoAnalysisScreen({
    super.key,
    this.pickVideo,
    this.tabVisibility,
    this.analysisService,
    this.analyzeVideo,
    this.cancelAnalysisJob,
    this.experimentalD01 = false,
    this.pilotApi,
    this.initialPilotAccessKey = '',
  });

  @override
  State<VideoAnalysisScreen> createState() => _VideoAnalysisScreenState();
}

class _VideoAnalysisScreenState extends State<VideoAnalysisScreen>
    with WidgetsBindingObserver {
  final int _selectedCaseIndex = 0; // 0: Deniz Senaryosu
  VideoPlayerController? _controller;
  bool _isAnalyzing = false;
  BehaviorFinding? _activeFinding;
  BehaviorFinding? _lastNonNullFinding;

  // Kontrol Çubuğu Otomatik Gizleme & Akıllı Konumlandırma
  bool _showControls = true;
  Timer? _controlsTimer;
  final ScrollController _scrollController = ScrollController();
  final _previewKey = GlobalKey();
  int _pilotSeekRequest = 0;
  bool _pilotUserMarked = false;
  bool _pilotBusy = false;
  D01Roi? _pilotRoi;
  List<double>? _pilotTargetPoint;

  // Özel Video Yükleme Durumu
  bool _isCustomVideo = false;
  String? _customVideoName;
  File? _customVideoFile;
  bool _customAnalysisDone = false;
  String _analysisStage = '';
  List<BehaviorFinding> _customFindings = [];
  String? _customSummary;
  AwarenessLevel _customLevel = AwarenessLevel.yellow;
  String? _annotatedVideoUrl;
  File? _cachedAnnotatedFile;
  bool _showAnnotatedVideo = false;
  bool _switchingVideoSource = false;
  List<Map<String, dynamic>> _customSpeechStimuli = [];
  Map<String, dynamic>? _customGazeSummary;
  bool _speechSectionExpanded = false;
  int _videoModeRequest = 0;
  bool _openingVideo = false;
  String? _videoOpenError;
  int _selectionRequest = 0;
  int _analysisRequest = 0;
  String? _activeServerJobId;
  final Set<VideoPlayerController> _pendingCandidates = {};
  final Map<VideoPlayerController, Future<void>> _candidateDisposals = {};
  final Map<VideoPlayerController, Completer<void>> _candidateInvalidations =
      {};

  void _startHideControlsTimer() {
    _controlsTimer?.cancel();
    if (_controller != null && _controller!.value.isPlaying) {
      _controlsTimer = Timer(const Duration(milliseconds: 2600), () {
        if (mounted && _controller != null && _controller!.value.isPlaying) {
          setState(() {
            _showControls = false;
          });
        }
      });
    }
  }

  void _toggleControls() {
    setState(() {
      _showControls = !_showControls;
    });
    if (_showControls) {
      _startHideControlsTimer();
    }
  }

  List<Map<String, dynamic>> get _clinicalCases => [
    {
      'title': 'Deniz — Doğal Gözlem Kaydı',
      'videoAsset': 'assets/videos/d01_name_turning/20261024200425.mp4',
      'level': AwarenessLevel.yellow,
      'summary': 'Video kaydında çocuğun ilk bölümlerde isme yönelim ve sosyal gülümsemesi tipik normlarda izlenirken; 65. saniyede kısa süreli göz teması (takip) ve 88. saniyede tekrarlayıcı motor hareket (risk) bulguları saptanmıştır. Gelişimsel göstergeler zaman çizelgesine işlenmiştir.',
      'findings': [
        const BehaviorFinding(
          code: 'ONT-01',
          name: 'İsme Tepki',
          detected: true,
          latencySec: 1.8,
          evidenceTimeframe: '00:05 – 00:09',
          level: AwarenessLevel.green,
          explanation: 'Seslenme sonrasında baş ses yönüne dönmüş ve göz teması kurulmuştur.',
        ),
        const BehaviorFinding(
          code: 'ONT-06',
          name: 'Sosyal Gülümseme',
          detected: true,
          latencySec: 1.0,
          evidenceTimeframe: '00:18 – 00:22',
          level: AwarenessLevel.green,
          explanation: 'Göz teması ile eş zamanlı tebessüm ve olumlu duygulanım paylaşımı gerçekleşmiştir.',
        ),
        const BehaviorFinding(
          code: 'ONT-02',
          name: 'Ortak Dikkate Yanıt',
          detected: true,
          latencySec: 2.1,
          evidenceTimeframe: '00:42 – 00:46',
          level: AwarenessLevel.green,
          explanation: 'İşaret edilen nesneye bakış yönlendirilmiş ve odaklanma sağlanmıştır.',
        ),
        const BehaviorFinding(
          code: 'ONT-03',
          name: 'Kısa Süreli Göz Teması',
          detected: true,
          latencySec: 3.1,
          evidenceTimeframe: '01:05 – 01:10',
          level: AwarenessLevel.yellow,
          explanation: 'Klinisyenin yeni yönergesinde göz teması 0.9 sn ile sınırlı kalmış, bakış hızla çevredeki nesnelere kaymıştır (Takip önerilir).',
        ),
        const BehaviorFinding(
          code: 'ONT-12',
          name: 'Tekrarlayıcı Motor Hareket',
          detected: true,
          latencySec: null,
          evidenceTimeframe: '01:28 – 01:33',
          level: AwarenessLevel.red,
          explanation: 'Oyun esnasında parmak uçlarında ritmik hareket ve nesneyi kendi ekseninde stereotipik döndürme saptanmıştır.',
        ),
      ],
      'bookmarks': [
        {'timeSec': 5, 'label': '00:05 İsme Tepki', 'color': Color(0xFF10B981)},
        {'timeSec': 18, 'label': '00:18 Gülümseme', 'color': Color(0xFF10B981)},
        {
          'timeSec': 42,
          'label': '00:42 Ortak Dikkat',
          'color': Color(0xFF10B981),
        },
        {
          'timeSec': 65,
          'label': '01:05 Göz Teması',
          'color': Color(0xFFF59E0B),
        },
        {
          'timeSec': 88,
          'label': '01:28 Motor Örüntü',
          'color': Color(0xFFEF4444),
        },
      ],
    },
    {
      'title': 'Gecikmeli Tepki / Takip Gerektiren Vaka',
      'videoAsset': 'assets/videos/d01_name_turning/20261024200833.mp4',
      'level': AwarenessLevel.yellow,
      'summary': 'Yapılan analizde, çocuğun 1. seslenişte tepki vermediği, 2. sesleniş sonrasında gecikmeyle kısa süreli göz teması kurduğu gözlenmiştir. Nesne odaklanması yüksek seyretmektedir; gelişimsel periyodik takip önerilir.',
      'findings': [
        const BehaviorFinding(
          code: 'ONT-01',
          name: 'Gecikmeli İsme Tepki',
          detected: true,
          latencySec: 3.2,
          evidenceTimeframe: '00:03 – 00:07',
          level: AwarenessLevel.yellow,
          explanation: '1. seslenişe yanıtsızlık, 2. seslenişte 3.2 sn gecikmeli ve zayıf (28° açı) baş dönüşü.',
        ),
        const BehaviorFinding(
          code: 'ONT-03',
          name: 'Kısa Süreli Göz Teması',
          detected: true,
          latencySec: 2.8,
          evidenceTimeframe: '00:12 – 00:15',
          level: AwarenessLevel.yellow,
          explanation: 'Klinisyenle kurulan göz teması 0.8 sn sürmüş, bakış hızla yerdeki bloklara kaymıştır.',
        ),
        const BehaviorFinding(
          code: 'ONT-04',
          name: 'Nesneye Aşırı Odaklanma',
          detected: true,
          latencySec: null,
          evidenceTimeframe: '00:22 – 00:30',
          level: AwarenessLevel.yellow,
          explanation: 'Sosyal etkileşim yerine oyuncağın tekerlek mekanizmasına uzun süreli odaklanma.',
        ),
      ],
      'bookmarks': [
        {
          'timeSec': 3,
          'label': '00:03 Gecikmeli İsim',
          'color': Color(0xFFF59E0B),
        },
        {
          'timeSec': 12,
          'label': '00:12 Kısa Bakış',
          'color': Color(0xFFF59E0B),
        },
        {
          'timeSec': 22,
          'label': '00:22 Nesne Odağı',
          'color': Color(0xFFF59E0B),
        },
      ],
    },
    {
      'title': 'Atipik Tepki / İnceleme Gerektiren Vaka',
      'videoAsset': 'assets/videos/d01_name_turning/20261024201633.mp4',
      'level': AwarenessLevel.red,
      'summary': 'Yapılan analizde, 3 kez tekrarlanan işitsel uyarana karşın baş çevirme veya göz teması gerçekleşmemiştir (Δt > 5.0 sn). Aynı zamanda tekrarlayıcı nesne döndürme ve ortak dikkat başlatmama bulguları saptanmıştır. Çocuk Ruh Sağlığı uzmanı değerlendirmesi tavsiye edilir.',
      'findings': [
        const BehaviorFinding(
          code: 'ONT-01',
          name: 'İsme Tepkisizlik (Tepki Yok)',
          detected: false,
          latencySec: 5.5,
          evidenceTimeframe: '00:02 – 00:08',
          level: AwarenessLevel.red,
          explanation: '3 kez yüksek sesli uyaran verilmesine rağmen baş açısı değişmemiştir (ΔYaw < 8°).',
        ),
        const BehaviorFinding(
          code: 'ONT-04',
          name: 'Tekrarlayıcı Tekerlek Çevirme',
          detected: true,
          latencySec: null,
          evidenceTimeframe: '00:10 – 00:25',
          level: AwarenessLevel.red,
          explanation: 'Araba tekerleğini parmak ucuyla sürekli döndürme ve stereotipik hareket örüntüsü saptandı.',
        ),
        const BehaviorFinding(
          code: 'ONT-02',
          name: 'Ortak Dikkate Katılmama (IJA/RJA)',
          detected: false,
          latencySec: null,
          evidenceTimeframe: '00:26 – 00:35',
          level: AwarenessLevel.red,
          explanation: 'Klinisyenin işaret ettiği nesneye bakış yönlendirilmemiş, sosyal paylaşım oluşmamıştır.',
        ),
      ],
      'bookmarks': [
        {
          'timeSec': 2,
          'label': '00:02 Tepkisizlik',
          'color': Color(0xFFEF4444),
        },
        {
          'timeSec': 10,
          'label': '00:10 Tekerlek Çevirme',
          'color': Color(0xFFEF4444),
        },
        {
          'timeSec': 26,
          'label': '00:26 Ortak Dikkat Yok',
          'color': Color(0xFFEF4444),
        },
      ],
    },
  ];

  @override
  void initState() {
    super.initState();
    unawaited(ServerApiService.getBaseUrl());
    if (widget.experimentalD01) {
      WidgetsBinding.instance.addObserver(this);
    }
    widget.tabVisibility?.addListener(_tabVisibilityChanged);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted && !widget.experimentalD01) {
        _loadVideoForCurrentCase();
      }
    });
  }

  @override
  void didUpdateWidget(covariant VideoAnalysisScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.tabVisibility != widget.tabVisibility) {
      oldWidget.tabVisibility?.removeListener(_tabVisibilityChanged);
      widget.tabVisibility?.addListener(_tabVisibilityChanged);
      _tabVisibilityChanged();
    }
  }

  void _tabVisibilityChanged() {
    if (!mounted || (widget.tabVisibility?.value ?? true)) {
      return;
    }
    _controlsTimer?.cancel();
    final controller = _controller;
    if (controller != null &&
        controller.value.isInitialized &&
        controller.value.isPlaying) {
      unawaited(controller.pause().catchError((Object _) {}));
    }
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (widget.experimentalD01 && state != AppLifecycleState.resumed) {
      final controller = _controller;
      if (controller != null && controller.value.isInitialized) {
        unawaited(controller.pause().catchError((Object _) {}));
      }
    }
  }

  void _onVideoTick() {
    if (!mounted || _controller == null || !_controller!.value.isInitialized) {
      return;
    }

    if (!_isCustomVideo || !_customAnalysisDone) {
      if (_activeFinding != null) {
        setState(() => _activeFinding = null);
      }
      return;
    }

    final currentSec = _controller!.value.position.inSeconds;
    final findings = _customFindings;

    BehaviorFinding? matched;
    for (final f in findings) {
      if (currentSec >= f.startSec && currentSec <= f.endSec) {
        matched = f;
        break;
      }
    }

    if (matched != _activeFinding) {
      setState(() {
        _activeFinding = matched;
        if (matched != null) {
          _lastNonNullFinding = matched;
        }
      });
    }
  }

  void _cancelActiveServerJob() {
    final jobId = _activeServerJobId;
    _activeServerJobId = null;
    if (jobId != null && jobId.isNotEmpty) {
      final cancelFn =
          widget.cancelAnalysisJob ?? ServerApiService.cancelAnalysisJob;
      unawaited(cancelFn(jobId).catchError((Object _) {}));
    }
  }

  Future<bool> _openCandidate(
    VideoPlayerController candidate,
    int request, {
    required bool custom,
    String? name,
    File? file,
  }) async {
    for (final pending in _pendingCandidates.toList()) {
      final invalidation = _candidateInvalidations[pending];
      if (invalidation != null && !invalidation.isCompleted) {
        invalidation.complete();
      }
      unawaited(_disposePendingCandidate(pending));
    }
    _pendingCandidates.add(candidate);
    final invalidated = Completer<void>();
    _candidateInvalidations[candidate] = invalidated;
    if (mounted && request == _selectionRequest) {
      setState(() {
        _openingVideo = true;
        _videoOpenError = null;
      });
    }
    try {
      await Future.any<void>([candidate.initialize(), invalidated.future]);
      if (!mounted || request != _selectionRequest || invalidated.isCompleted) {
        await _disposePendingCandidate(candidate);
        return false;
      }
      final oldController = _controller;
      oldController?.removeListener(_onVideoTick);
      candidate.addListener(_onVideoTick);
      _pendingCandidates.remove(candidate);
      setState(() {
        _controller = candidate;
        _pilotRoi = null;
        _pilotTargetPoint = null;
        _pilotBusy = false;
        _isCustomVideo = custom;
        _customVideoName = name;
        _customVideoFile = file;
        _customAnalysisDone = false;
        _customFindings = [];
        _customSummary = null;
        _annotatedVideoUrl = null;
        _deleteCachedAnnotatedFile();
        _showAnnotatedVideo = false;
        _switchingVideoSource = false;
        _customSpeechStimuli = [];
        _customGazeSummary = null;
        _speechSectionExpanded = false;
        _activeFinding = null;
        _lastNonNullFinding = null;
        _isAnalyzing = false;
        _openingVideo = false;
        _videoOpenError = null;
        ++_analysisRequest;
        ++_videoModeRequest;
      });
      _cancelActiveServerJob();
      if (oldController != null) {
        try {
          await oldController.dispose();
        } catch (_) {
          debugPrint('Önceki video oynatıcı kapatılamadı.');
        }
      }
      if (!mounted ||
          request != _selectionRequest ||
          !identical(_controller, candidate)) {
        return false;
      }
      return true;
    } catch (_) {
      await _disposePendingCandidate(candidate);
      if (mounted && request == _selectionRequest) {
        final error = custom ? 'Video açılamadı' : 'Örnek video açılamadı';
        final previousKept = _controller?.value.isInitialized == true
            ? '. Önceki video korundu.'
            : '.';
        setState(() {
          _openingVideo = false;
          _videoOpenError = '$error$previousKept';
        });
      }
      return false;
    } finally {
      _candidateInvalidations.remove(candidate);
    }
  }

  Future<void> _disposePendingCandidate(VideoPlayerController candidate) async {
    final existingDisposal = _candidateDisposals[candidate];
    if (existingDisposal != null) {
      await existingDisposal;
      return;
    }
    if (!_pendingCandidates.remove(candidate)) return;
    final disposal = _disposeCandidate(candidate);
    _candidateDisposals[candidate] = disposal;
    await disposal;
  }

  Future<void> _disposeCandidate(VideoPlayerController candidate) async {
    try {
      await candidate.dispose();
    } catch (_) {
      // Aday zaten kapanmış olabilir; çalışan oynatıcı korunur.
    }
  }

  Future<void> _loadVideoForCurrentCase() async {
    final request = ++_selectionRequest;
    final currentCase = _clinicalCases[_selectedCaseIndex];
    final assetPath = currentCase['videoAsset'] as String;
    await _openCandidate(
      VideoPlayerController.asset(assetPath),
      request,
      custom: false,
    );
  }

  Future<void> _pickVideo(ImageSource source) async {
    final request = ++_selectionRequest;
    try {
      final picked =
          await (widget.pickVideo?.call(source) ??
              ImagePicker().pickVideo(source: source));
      if (picked == null || !mounted || request != _selectionRequest) return;
      final file = File(picked.path);
      final opened = await _openCandidate(
        VideoPlayerController.file(file),
        request,
        custom: true,
        name: picked.name,
        file: file,
      );
      if (!opened || !mounted || request != _selectionRequest) {
        return;
      }
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text('Video açıldı.'),
          behavior: SnackBarBehavior.floating,
          duration: Duration(seconds: 2),
        ),
      );
    } catch (_) {
      if (mounted && request == _selectionRequest) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(
            content: Text(
              'Video seçilemedi. Mevcut videonuz korundu; tekrar deneyin.',
            ),
          ),
        );
      }
    }
  }

  Future<void> _resetToDefaultVideo() async {
    await _loadVideoForCurrentCase();
  }

  void _showVideoSourceSheet() {
    ScaffoldMessenger.of(context).removeCurrentSnackBar();
    showModalBottomSheet(
      context: context,
      backgroundColor: Colors.white,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(20)),
      ),
      builder: (context) {
        return SafeArea(
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 16),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  mainAxisAlignment: MainAxisAlignment.spaceBetween,
                  children: [
                    const Expanded(
                      child: Text(
                        'Video Kaynağı',
                        style: TextStyle(
                          fontSize: 16,
                          fontWeight: FontWeight.bold,
                          color: Color(0xFF0F172A),
                        ),
                      ),
                    ),
                    IconButton(
                      key: const ValueKey('video-source-close'),
                      icon: const Icon(Icons.close, size: 20),
                      onPressed: () => Navigator.pop(context),
                    ),
                  ],
                ),
                const SizedBox(height: 8),
                ListTile(
                  leading: const Icon(
                    Icons.photo_library_outlined,
                    color: Color(0xFF0F172A),
                  ),
                  title: const Text(
                    'Galeri',
                    style: TextStyle(fontWeight: FontWeight.w600, fontSize: 14),
                  ),
                  onTap: () {
                    Navigator.pop(context);
                    _pickVideo(ImageSource.gallery);
                  },
                ),
                ListTile(
                  leading: const Icon(
                    Icons.videocam_outlined,
                    color: Color(0xFF0F172A),
                  ),
                  title: const Text(
                    'Kamera',
                    style: TextStyle(fontWeight: FontWeight.w600, fontSize: 14),
                  ),
                  onTap: () {
                    Navigator.pop(context);
                    _pickVideo(ImageSource.camera);
                  },
                ),
                if (_isCustomVideo && !widget.experimentalD01) ...[
                  const Divider(height: 16),
                  ListTile(
                    leading: const Icon(
                      Icons.restore_outlined,
                      color: Color(0xFF0F172A),
                    ),
                    title: const Text(
                      'Örnek Video',
                      style: TextStyle(
                        fontWeight: FontWeight.w600,
                        fontSize: 14,
                      ),
                    ),
                    onTap: () {
                      Navigator.pop(context);
                      _resetToDefaultVideo();
                    },
                  ),
                ],
              ],
            ),
          ),
        );
      },
    );
  }

  void _scrollToVideoPreview() {
    final previewContext = _previewKey.currentContext;
    if (previewContext != null && previewContext.mounted) {
      unawaited(
        Scrollable.ensureVisible(
          previewContext,
          duration: const Duration(milliseconds: 300),
          curve: Curves.easeOutCubic,
          alignment: 0.02,
        ),
      );
      return;
    }
    if (_scrollController.hasClients) {
      unawaited(
        _scrollController.animateTo(
          0,
          duration: const Duration(milliseconds: 300),
          curve: Curves.easeOutCubic,
        ),
      );
    }
  }

  void _seekToDuration(Duration position) {
    if (_controller != null && _controller!.value.isInitialized) {
      final duration = _controller!.value.duration;
      final clamped = position < Duration.zero
          ? Duration.zero
          : (duration > Duration.zero && position > duration ? duration : position);
      _controller!.seekTo(clamped);
      _controller!.play();

      final seconds = clamped.inSeconds;
      final findings = _isCustomVideo && _customAnalysisDone
          ? _customFindings
          : const <BehaviorFinding>[];
      BehaviorFinding? matched;
      for (final f in findings) {
        if (seconds >= f.startSec && seconds <= f.endSec) {
          matched = f;
          break;
        }
      }
      if (matched != null) {
        setState(() {
          _activeFinding = matched;
          _lastNonNullFinding = matched;
          _showControls = true;
        });
      } else {
        setState(() {
          _showControls = true;
        });
      }
      _startHideControlsTimer();
      _scrollToVideoPreview();
    }
  }

  void _deleteCachedAnnotatedFile() {
    final f = _cachedAnnotatedFile;
    _cachedAnnotatedFile = null;
    if (f != null) {
      unawaited(f.delete().catchError((Object _) => f));
    }
  }

  Future<File> _downloadAnnotatedVideoToTemp(String url) async {
    final existing = _cachedAnnotatedFile;
    if (existing != null && await existing.exists()) {
      return existing;
    }
    final targetUri = Uri.parse(url);
    if (targetUri.scheme != 'http' && targetUri.scheme != 'https') {
      throw const HttpException('Geçersiz işaretli video adresi.');
    }
    final baseUri = Uri.parse(await ServerApiService.getBaseUrl());
    final activeKey = await ServerApiService.getAccessKey();
    final sameOrigin = ServerApiService.isSameOrigin(targetUri, baseUri);
    final client = http.Client();
    final tmp = File(
      '${Directory.systemTemp.path}${Platform.pathSeparator}norogelisim_annotated_${DateTime.now().millisecondsSinceEpoch}.mp4',
    );
    IOSink? sink;
    var writtenBytes = 0;
    try {
      final req = http.Request('GET', targetUri);
      if (sameOrigin) {
        req.headers.addAll(ServerApiService.authHeaders(activeKey));
      }
      final streamed = await client
          .send(req)
          .timeout(const Duration(seconds: 60));
      if (streamed.statusCode != 200) {
        throw HttpException('HTTP ${streamed.statusCode}');
      }
      sink = tmp.openWrite();
      await for (final chunk
          in streamed.stream.timeout(const Duration(seconds: 90))) {
        sink.add(chunk);
        writtenBytes += chunk.length;
      }
      await sink.flush();
      await sink.close();
      sink = null;
      if (writtenBytes == 0) {
        throw const HttpException('Boş işaretli video yanıtı');
      }
      _cachedAnnotatedFile = tmp;
      return tmp;
    } catch (_) {
      try {
        await sink?.close();
      } catch (_) {}
      if (await tmp.exists()) {
        unawaited(tmp.delete().catchError((Object _) => tmp));
      }
      rethrow;
    } finally {
      client.close();
    }
  }

  Future<void> _switchVideoMode(bool showAnnotated) async {
    if (!_isCustomVideo ||
        !_customAnalysisDone ||
        _isAnalyzing ||
        showAnnotated == _showAnnotatedVideo ||
        _switchingVideoSource) {
      return;
    }
    if (showAnnotated &&
        (_annotatedVideoUrl == null || _annotatedVideoUrl!.isEmpty)) {
      return;
    }
    if (!showAnnotated && _customVideoFile == null) {
      return;
    }

    final modeReq = ++_videoModeRequest;
    final selReq = _selectionRequest;
    final currentCtrl = _controller;
    final resumePos = currentCtrl?.value.isInitialized == true
        ? currentCtrl!.value.position
        : Duration.zero;
    final wasPlaying = currentCtrl?.value.isPlaying == true;

    setState(() {
      _switchingVideoSource = true;
    });

    VideoPlayerController candidate = showAnnotated
        ? (_cachedAnnotatedFile != null && _cachedAnnotatedFile!.existsSync()
              ? VideoPlayerController.file(_cachedAnnotatedFile!)
              : VideoPlayerController.networkUrl(Uri.parse(_annotatedVideoUrl!)))
        : VideoPlayerController.file(_customVideoFile!);

    try {
      try {
        await candidate.initialize();
      } catch (firstErr) {
        if (!showAnnotated || _annotatedVideoUrl == null) rethrow;
        await _disposeCandidate(candidate);
        final cached = await _downloadAnnotatedVideoToTemp(_annotatedVideoUrl!);
        candidate = VideoPlayerController.file(cached);
        await candidate.initialize();
      }
      if (!mounted ||
          modeReq != _videoModeRequest ||
          selReq != _selectionRequest) {
        await _disposeCandidate(candidate);
        return;
      }
      final oldController = _controller;
      oldController?.removeListener(_onVideoTick);
      candidate.addListener(_onVideoTick);

      if (resumePos > Duration.zero &&
          candidate.value.duration > Duration.zero &&
          resumePos < candidate.value.duration) {
        await candidate.seekTo(resumePos);
      }
      if (wasPlaying) {
        unawaited(candidate.play().catchError((Object _) {}));
      }

      setState(() {
        _controller = candidate;
        _showAnnotatedVideo = showAnnotated;
        _switchingVideoSource = false;
      });
      if (oldController != null) {
        await _disposeCandidate(oldController);
      }
    } catch (_) {
      await _disposeCandidate(candidate);
      if (mounted &&
          modeReq == _videoModeRequest &&
          selReq == _selectionRequest) {
        setState(() {
          _switchingVideoSource = false;
        });
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(
              showAnnotated
                  ? 'İşaretli analiz videosu yüklenemedi; orijinal video korundu.'
                  : 'Orijinal videoya dönülemedi.',
            ),
            behavior: SnackBarBehavior.floating,
          ),
        );
      }
    }
  }

  Future<void> _runPipelineAnalysis() async {
    if (widget.experimentalD01) {
      return;
    }
    final file = _customVideoFile;
    final controller = _controller;
    if (!_isCustomVideo ||
        file == null ||
        controller?.value.isInitialized != true ||
        _isAnalyzing ||
        _openingVideo) {
      return;
    }
    final videoDuration = controller!.value.duration;
    if (videoDuration.inSeconds > 600) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(
            'Video çok uzun (${videoDuration.inSeconds} sn). En fazla 10 dakika (600 sn) uzunluğunda gözlem videoları analiz edilebilir.',
          ),
          backgroundColor: const Color(0xFFDC2626),
          behavior: SnackBarBehavior.floating,
        ),
      );
      return;
    }
    if (videoDuration.inSeconds > 0 && videoDuration.inSeconds < 3) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text(
            'Video analiz için çok kısa. En az 3 saniyelik bir gözlem kaydı seçin.',
          ),
          backgroundColor: Color(0xFFD97706),
          behavior: SnackBarBehavior.floating,
        ),
      );
      return;
    }
    if (_switchingVideoSource) {
      return;
    }
    final request = ++_analysisRequest;
    _cancelActiveServerJob();
    setState(() {
      _isAnalyzing = true;
      _analysisStage = 'Video sunucuya yükleniyor...';
    });
    try {
      void handleStage(String stage) {
        if (!mounted || request != _analysisRequest) return;
        final label = switch (stage) {
          'connecting' => 'Sunucu bağlantısı doğrulanıyor...',
          'uploading' => 'Video sunucuya yükleniyor...',
          'queued' => 'Analiz sıraya alındı...',
          'reconnecting' => 'Bağlantı yenileniyor, analiz sunucuda sürüyor...',
          'analyzing_video' =>
            'Otonom yüz, ses, bakış (PaGE) ve davranış analizi yapılıyor...',
          'evaluating_wp5' =>
            'Farkındalık göstergesi (Yeşil/Sarı/Kırmızı) hesaplanıyor...',
          'generating_summary' => 'Türkçe özet açıklama hazırlanıyor...',
          _ => 'Analiz işleniyor...',
        };
        setState(() => _analysisStage = label);
      }

      final Map<String, dynamic> aiResult;
      if (widget.analyzeVideo != null) {
        aiResult = await widget.analyzeVideo!(file, onStage: handleStage);
      } else {
        aiResult = await ServerApiService.analyzeVideo(
          file,
          onStage: handleStage,
          onJobCreated: (jobId) {
            if (mounted && request == _analysisRequest) {
              _activeServerJobId = jobId;
            } else {
              final cancelFn =
                  widget.cancelAnalysisJob ??
                  ServerApiService.cancelAnalysisJob;
              unawaited(cancelFn(jobId).catchError((Object _) {}));
            }
          },
          isCancelled: () => !mounted || request != _analysisRequest,
        );
      }
      if (request == _analysisRequest) {
        _activeServerJobId = null;
      }
      if (!mounted ||
          request != _analysisRequest ||
          !identical(controller, _controller) ||
          _customVideoFile?.path != file.path) {
        return;
      }
      final rawFindings = aiResult['findings'];
      if (rawFindings is! List) {
        throw const FormatException('Servis yanıtında bulgu listesi yok.');
      }
      if (aiResult['summary'] is! String ||
          (aiResult['summary'] as String).trim().isEmpty) {
        throw const FormatException('Servis yanıtında açıklama yok.');
      }
      final parsedFindings = <BehaviorFinding>[];
      for (final item in rawFindings) {
        if (item is! Map ||
            item['code'] is! String ||
            item['name'] is! String ||
            item['detected'] is! bool ||
            item['evidenceTimeframe'] is! String ||
            item['explanation'] is! String) {
          throw const FormatException(
            'Servis yanıtındaki bulgu alanları eksik veya geçersiz.',
          );
        }
        final levelValue = (item['level'] ?? '').toString().toLowerCase();
        final level = switch (levelValue) {
          'green' => AwarenessLevel.green,
          'yellow' => AwarenessLevel.yellow,
          'red' => AwarenessLevel.red,
          _ => AwarenessLevel.inconclusive,
        };
        final parsedMetrics = item['metrics'] is Map
            ? Map<String, dynamic>.from(item['metrics'] as Map)
            : const <String, dynamic>{};
        parsedFindings.add(
          BehaviorFinding(
            code: item['code'] as String,
            name: item['name'] as String,
            detected: item['detected'] as bool,
            latencySec: item['latencySec'] is num
                ? (item['latencySec'] as num).toDouble()
                : null,
            startSeconds: item['startSeconds'] is num
                ? (item['startSeconds'] as num).toDouble()
                : null,
            endSeconds: item['endSeconds'] is num
                ? (item['endSeconds'] as num).toDouble()
                : null,
            evidenceTimeframe: item['evidenceTimeframe'] as String,
            level: level,
            explanation: item['explanation'] as String,
            metrics: parsedMetrics,
          ),
        );
      }
      final overallValue = (aiResult['overallLevel'] ?? '')
          .toString()
          .toLowerCase();
      final overall = switch (overallValue) {
        'green' => AwarenessLevel.green,
        'yellow' => AwarenessLevel.yellow,
        'red' => AwarenessLevel.red,
        _ => AwarenessLevel.inconclusive,
      };
      String? resolvedAnnotatedUrl;
      final rawAnnotatedUrl = aiResult['annotatedVideoUrl'];
      if (rawAnnotatedUrl is String && rawAnnotatedUrl.trim().isNotEmpty) {
        final trimmed = rawAnnotatedUrl.trim();
        resolvedAnnotatedUrl =
            trimmed.startsWith('http://') || trimmed.startsWith('https://')
            ? trimmed
            : '${ServerApiService.baseUrl}$trimmed';
      }
      final parsedStimuli = <Map<String, dynamic>>[];
      final rawSpeech = aiResult['speech'];
      if (rawSpeech is Map && rawSpeech['stimuli'] is List) {
        for (final s in rawSpeech['stimuli'] as List) {
          if (s is Map) {
            parsedStimuli.add(Map<String, dynamic>.from(s));
          }
        }
      }
      final parsedGaze = aiResult['gaze'] is Map
          ? Map<String, dynamic>.from(aiResult['gaze'] as Map)
          : null;
      setState(() {
        _customFindings = parsedFindings;
        _customSummary = aiResult['summary'] is String
            ? aiResult['summary'] as String
            : null;
        _customLevel = overall;
        _annotatedVideoUrl = resolvedAnnotatedUrl;
        _deleteCachedAnnotatedFile();
        _showAnnotatedVideo = false;
        _switchingVideoSource = false;
        _customSpeechStimuli = parsedStimuli;
        _customGazeSummary = parsedGaze;
        _speechSectionExpanded = false;
        _customAnalysisDone = true;
        _isAnalyzing = false;
        _analysisStage = '';
      });
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text(
            'Otonom analiz tamamlandı. Bu sonuç klinik tanı değildir.',
          ),
          behavior: SnackBarBehavior.floating,
        ),
      );
    } catch (err) {
      if (request == _analysisRequest) {
        _activeServerJobId = null;
      }
      if (!mounted ||
          request != _analysisRequest ||
          !identical(controller, _controller)) {
        return;
      }
      setState(() {
        _isAnalyzing = false;
        _customAnalysisDone = false;
        _analysisStage = '';
      });
      final rawMsg = err.toString().replaceFirst('Exception: ', '').trim();
      final displayMsg = rawMsg.isNotEmpty && rawMsg.length <= 260
          ? rawMsg
          : 'Analiz yanıtı alınamadı veya video gözlem analizine uygun değil.';
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(displayMsg),
          backgroundColor: const Color(0xFFDC2626),
          behavior: SnackBarBehavior.floating,
          duration: const Duration(seconds: 6),
        ),
      );
    } finally {
      if (mounted && request == _analysisRequest && _isAnalyzing) {
        setState(() {
          _isAnalyzing = false;
          _analysisStage = '';
        });
      }
    }
  }

  Future<void> _showServerSettingsDialog() async {
    final currentUrl = await ServerApiService.getBaseUrl();
    final currentKey = await ServerApiService.getAccessKey();
    if (!mounted) return;
    final urlController = TextEditingController(text: currentUrl);
    final keyController = TextEditingController(text: currentKey);
    String? testMessage;
    bool? testOk;
    bool testing = false;
    bool obscureKey = true;

    await showDialog<void>(
      context: context,
      builder: (dialogCtx) => StatefulBuilder(
        builder: (ctx, setDialogState) => AlertDialog(
          title: const Row(
            children: [
              Icon(Icons.dns_outlined, size: 20, color: Color(0xFF0F172A)),
              SizedBox(width: 8),
              Text('Sunucu Bağlantı Ayarları', style: TextStyle(fontSize: 16)),
            ],
          ),
          content: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              const Text(
                'Analiz sunucusunun adresini (HTTPS alan adı veya yerel Wi-Fi IP) ve uzak sunucu kullanıyorsanız erişim anahtarını girin:',
                style: TextStyle(fontSize: 12.5, color: Color(0xFF475569)),
              ),
              const SizedBox(height: 10),
              TextField(
                controller: urlController,
                keyboardType: TextInputType.url,
                autocorrect: false,
                decoration: const InputDecoration(
                  labelText: 'Sunucu Adresi',
                  hintText: 'https://sunucu.ornek.com',
                  border: OutlineInputBorder(),
                  isDense: true,
                ),
              ),
              const SizedBox(height: 10),
              TextField(
                controller: keyController,
                obscureText: obscureKey,
                autocorrect: false,
                decoration: InputDecoration(
                  labelText: 'Ekip Erişim Anahtarı (opsiyonel)',
                  hintText: 'Uzak sunucuda gerekliyse girin',
                  border: const OutlineInputBorder(),
                  isDense: true,
                  suffixIcon: IconButton(
                    icon: Icon(
                      obscureKey ? Icons.visibility_outlined : Icons.visibility_off_outlined,
                      size: 18,
                    ),
                    onPressed: () => setDialogState(() => obscureKey = !obscureKey),
                  ),
                ),
              ),
              if (testMessage != null) ...[
                const SizedBox(height: 10),
                Container(
                  padding: const EdgeInsets.all(8),
                  decoration: BoxDecoration(
                    color: testOk == true
                        ? const Color(0xFFECFDF5)
                        : const Color(0xFFFEF2F2),
                    borderRadius: BorderRadius.circular(8),
                    border: Border.all(
                      color: testOk == true
                          ? const Color(0xFF10B981)
                          : const Color(0xFFEF4444),
                    ),
                  ),
                  child: Text(
                    testMessage!,
                    style: TextStyle(
                      fontSize: 12,
                      color: testOk == true
                          ? const Color(0xFF065F46)
                          : const Color(0xFF991B1B),
                    ),
                  ),
                ),
              ],
            ],
          ),
          actions: [
            TextButton(
              onPressed: testing
                  ? null
                  : () async {
                      final candidate = ServerApiService.normalizeServerUrl(
                        urlController.text,
                      );
                      if (candidate.isEmpty) return;
                      setDialogState(() {
                        testing = true;
                        testMessage = null;
                      });
                      final status = await ServerApiService.checkConnection(
                        testUrl: candidate,
                        testAccessKey: keyController.text.trim(),
                      );
                      if (!ctx.mounted) return;
                      setDialogState(() {
                        testing = false;
                        testOk = status.isFullyReady;
                        testMessage = status.message;
                      });
                    },
              child: Text(testing ? 'Test ediliyor...' : 'Test Et'),
            ),
            TextButton(
              onPressed: () => Navigator.of(dialogCtx).pop(),
              child: const Text('Kapat'),
            ),
            FilledButton(
              onPressed: () async {
                final text = urlController.text.trim();
                if (text.isEmpty) return;
                await ServerApiService.setBaseUrl(text);
                await ServerApiService.setAccessKey(keyController.text.trim());
                if (!dialogCtx.mounted) return;
                Navigator.of(dialogCtx).pop();
                if (!mounted) return;
                ScaffoldMessenger.of(context).showSnackBar(
                  SnackBar(
                    content: Text(
                      'Sunucu ayarları kaydedildi: ${ServerApiService.baseUrl}',
                    ),
                    behavior: SnackBarBehavior.floating,
                  ),
                );
              },
              child: const Text('Kaydet'),
            ),
          ],
        ),
      ),
    );
    urlController.dispose();
    keyController.dispose();
  }

  void _openFullscreen() {
    if (_openingVideo ||
        _controller == null ||
        !_controller!.value.isInitialized) {
      return;
    }
    final findings = _isCustomVideo && _customAnalysisDone
        ? _customFindings
        : const <BehaviorFinding>[];

    Navigator.push(
      context,
      MaterialPageRoute(
        builder: (context) => FullscreenVideoScreen(
          controller: _controller!,
          title: _isCustomVideo
              ? (_showAnnotatedVideo
                    ? '${_customVideoName ?? 'Video'} (İşaretli)'
                    : (_customVideoName ?? 'Seçilen video'))
              : 'Örnek video — analiz edilmedi',
          badgeColor: const Color(0xFF10B981),
          findings: findings,
        ),
      ),
    );
  }

  Future<void> _seekPilot(
    VideoPlayerController? expected,
    Duration target,
  ) async {
    final request = ++_pilotSeekRequest;
    final selection = _selectionRequest;
    final controller = _controller;
    if (_openingVideo ||
        controller == null ||
        !identical(controller, expected) ||
        !controller.value.isInitialized ||
        target < Duration.zero ||
        target >= controller.value.duration) {
      return;
    }
    bool current() =>
        mounted &&
        request == _pilotSeekRequest &&
        selection == _selectionRequest &&
        identical(controller, _controller) &&
        !_openingVideo &&
        ModalRoute.of(context)?.isCurrent != false;
    try {
      await controller.pause();
      if (!current()) return;
      await controller.seekTo(target);
      if (!current()) return;
      _controlsTimer?.cancel();
      setState(() => _showControls = true);
      final previewContext = _previewKey.currentContext;
      if (previewContext != null && previewContext.mounted) {
        await Scrollable.ensureVisible(
          previewContext,
          duration: const Duration(milliseconds: 250),
          curve: Curves.easeOutCubic,
          alignment: 0,
        );
      }
    } catch (_) {
      if (!mounted || !current()) return;
      final messenger = ScaffoldMessenger.of(context);
      messenger.removeCurrentSnackBar();
      messenger.showSnackBar(
        const SnackBar(
          content: Text('Aday zamanına gidilemedi. Yeniden deneyin.'),
        ),
      );
    }
  }

  @override
  void dispose() {
    ++_pilotSeekRequest;
    WidgetsBinding.instance.removeObserver(this);
    ++_selectionRequest;
    ++_analysisRequest;
    ++_videoModeRequest;
    _cancelActiveServerJob();
    widget.tabVisibility?.removeListener(_tabVisibilityChanged);
    _controlsTimer?.cancel();
    _scrollController.dispose();
    for (final candidate in _pendingCandidates.toList()) {
      final invalidation = _candidateInvalidations[candidate];
      if (invalidation != null && !invalidation.isCompleted) {
        invalidation.complete();
      }
      unawaited(_disposePendingCandidate(candidate));
    }
    _deleteCachedAnnotatedFile();
    _controller?.removeListener(_onVideoTick);
    _controller?.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final pilotController = _controller;
    final hasServerResult = _isCustomVideo && _customAnalysisDone;
    final findings = hasServerResult
        ? _customFindings
        : const <BehaviorFinding>[];
    final bookmarks = hasServerResult
        ? (_customFindings
              .map(
                (finding) => <String, dynamic>{
                  'timeSec': finding.startSec,
                  'seekDuration': finding.startDuration,
                  'label': '${finding.evidenceTimeframe} ${finding.name}',
                  'color': switch (finding.level) {
                    AwarenessLevel.green => const Color(0xFF10B981),
                    AwarenessLevel.yellow => const Color(0xFFD97706),
                    AwarenessLevel.red => const Color(0xFFDC2626),
                    AwarenessLevel.inconclusive => const Color(0xFF64748B),
                  },
                },
              )
              .toList()
            ..sort(
              (a, b) => (a['seekDuration'] as Duration).compareTo(
                b['seekDuration'] as Duration,
              ),
            ))
        : <Map<String, dynamic>>[];
    final level = hasServerResult ? _customLevel : AwarenessLevel.inconclusive;
    final summary = hasServerResult
        ? _customSummary!
        : _isCustomVideo
        ? 'Bu video için sunucu yanıtı bekleniyor.'
        : 'Örnek video analiz edilmedi.';

    return Scaffold(
      backgroundColor: const Color(0xFFF8FAFC),
      appBar: AppBar(
        title: Text(
          widget.experimentalD01 ? 'D01 pilot' : 'Video Analizi',
          style: const TextStyle(fontWeight: FontWeight.bold, fontSize: 17),
        ),
        backgroundColor: const Color(0xFF0F172A),
        foregroundColor: Colors.white,
        elevation: 0,
        actions: [
          if (!widget.experimentalD01) ...[
            IconButton(
              key: const ValueKey('video-analysis-server-settings'),
              tooltip: 'Sunucu Adresi',
              icon: const Icon(Icons.dns_outlined, size: 20),
              onPressed: _showServerSettingsDialog,
            ),
            IconButton(
              tooltip: 'Gemini API Anahtarı',
              icon: const Icon(Icons.key_outlined, size: 20),
              onPressed: () => ApiKeyDialog.show(context),
            ),
          ],
        ],
      ),
      body: SingleChildScrollView(
        controller: _scrollController,
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            if (!widget.experimentalD01) ...[
              const AppSectionHeader(
                title: 'Otonom Davranış Analizi',
                subtitle:
                    'Gözlem videosu seçin (en fazla 10 dk). Sistem çocuğu ve davranış anlarını otomatik tarar; Yeşil, Sarı veya Kırmızı farkındalık göstergesi üretir.',
              ),
              const Padding(
                padding: EdgeInsets.only(bottom: 12),
                child: Wrap(
                  spacing: 6,
                  runSpacing: 6,
                  children: [
                    AppStatusBadge(
                      label: 'Otomatik Çocuk Tespiti',
                      background: AppColors.tealSoft,
                      foreground: AppColors.teal,
                    ),
                    AppStatusBadge(
                      label: 'Çoklu Davranış (D01–D10)',
                      background: Color(0xFFE0F2FE),
                      foreground: Color(0xFF0369A1),
                    ),
                    AppStatusBadge(
                      label: 'Yeşil · Sarı · Kırmızı',
                      background: Color(0xFFFEF3C7),
                      foreground: Color(0xFFB45309),
                    ),
                  ],
                ),
              ),
            ],

            if (!_isCustomVideo && !widget.experimentalD01)
              Container(
                key: const ValueKey('video-analysis-example-notice'),
                width: double.infinity,
                padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 9),
                margin: const EdgeInsets.only(bottom: 12),
                decoration: BoxDecoration(
                  color: AppColors.surfaceMuted,
                  borderRadius: BorderRadius.circular(12),
                  border: Border.all(color: AppColors.border),
                ),
                child: const Row(
                  children: [
                    Icon(Icons.info_outline_rounded, size: 16, color: AppColors.inkSecondary),
                    SizedBox(width: 8),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            'Örnek video — analiz edilmedi.',
                            style: TextStyle(fontSize: 12.5, color: AppColors.inkSecondary, fontWeight: FontWeight.w600),
                          ),
                          SizedBox(height: 2),
                          Text(
                            'Analiz başlatmak için aşağıdan "Video seç" ile bir gözlem videosu yükleyin.',
                            style: TextStyle(fontSize: 11.5, color: AppColors.inkMuted),
                          ),
                        ],
                      ),
                    ),
                  ],
                ),
              ),

            // VİDEO EKRANI & YÜZEN KONTROLLER
            Container(
              key: _previewKey,
              decoration: BoxDecoration(
                borderRadius: BorderRadius.circular(16),
                boxShadow: [
                  BoxShadow(
                    color: Colors.black.withValues(alpha: 0.08),
                    blurRadius: 12,
                    offset: const Offset(0, 4),
                  ),
                ],
              ),
              child: ClipRRect(
                borderRadius: BorderRadius.circular(16),
                child: GestureDetector(
                  behavior: HitTestBehavior.opaque,
                  onTap: _toggleControls,
                  child: Stack(
                    alignment: Alignment.center,
                    children: [
                      AspectRatio(
                        aspectRatio: 16 / 9,
                        child:
                            _controller != null &&
                                _controller!.value.isInitialized
                            ? widget.experimentalD01 && _pilotUserMarked
                                  ? D01RoiPreview(
                                      key: ValueKey(_controller),
                                      controller: _controller!,
                                      pointMode: true,
                                      onPointSelected: (point) {
                                        if (mounted) {
                                          setState(
                                            () => _pilotTargetPoint = point,
                                          );
                                        }
                                      },
                                      enabled: !_openingVideo && !_pilotBusy,
                                      onSelected: (roi) {
                                        if (mounted) {
                                          setState(() => _pilotRoi = roi);
                                        }
                                      },
                                    )
                                  : ColoredBox(
                                      color: const Color(0xFF0F172A),
                                      child: Center(
                                        child: AspectRatio(
                                          aspectRatio:
                                              _controller!.value.aspectRatio > 0
                                              ? _controller!.value.aspectRatio
                                              : 16 / 9,
                                          child: VideoPlayer(_controller!),
                                        ),
                                      ),
                                    )
                            : Container(
                                color: const Color(0xFF0F172A),
                                child: Center(
                                  child:
                                      widget.experimentalD01 &&
                                          !_openingVideo &&
                                          _videoOpenError == null
                                      ? const Text(
                                          'Önizleme için video seçin.',
                                          style: TextStyle(color: Colors.white),
                                        )
                                      : _videoOpenError == null
                                      ? CircularProgressIndicator(
                                          key: ValueKey(
                                            'video-opening-spinner',
                                          ),
                                          color: Colors.white,
                                        )
                                      : Icon(
                                          Icons.error_outline_rounded,
                                          key: ValueKey('video-open-failed'),
                                          color: Colors.white,
                                          size: 36,
                                        ),
                                ),
                              ),
                      ),

                      // DİNAMİK YÜZEN BİLDİRİM KAPSÜLÜ (KONTROLLER VARKEN YUKARIDA, YOKKEN EN ALTA İNER)
                      AnimatedPositioned(
                        duration: const Duration(milliseconds: 260),
                        curve: Curves.easeOutCubic,
                        bottom: _showControls
                            ? (_showAnnotatedVideo ? 74 : 58)
                            : (_showAnnotatedVideo ? 44 : 12),
                        left: 0,
                        right: 0,
                        child: Center(
                          child:
                              _customAnalysisDone && _lastNonNullFinding != null
                              ? FindingNotificationPill(
                                  finding: _lastNonNullFinding,
                                  isVisible: _activeFinding != null,
                                )
                              : const SizedBox.shrink(),
                        ),
                      ),

                      // YÜZEN ŞEFFAF KONTROL KAPSÜLÜ (OTOMATİK GİZLENİR / DOKUNUNCA AÇILIR)
                      if (_controller != null &&
                          _controller!.value.isInitialized)
                        Positioned(
                          bottom: 4,
                          left: widget.experimentalD01 ? 0 : null,
                          right: widget.experimentalD01 ? 0 : null,
                          child: AnimatedOpacity(
                            duration: const Duration(milliseconds: 260),
                            curve: Curves.easeInOut,
                            opacity: _showControls ? 1.0 : 0.0,
                            child: IgnorePointer(
                              ignoring: !_showControls,
                              child: FloatingVideoControls(
                                controller: _controller!,
                                wrapControls: widget.experimentalD01,
                                onFullscreenToggle: _openingVideo
                                    ? null
                                    : _openFullscreen,
                              ),
                            ),
                          ),
                        ),
                    ],
                  ),
                ),
              ),
            ),
            if (_openingVideo || _switchingVideoSource)
              const LinearProgressIndicator(key: ValueKey('video-opening')),
            if (hasServerResult &&
                !widget.experimentalD01 &&
                _annotatedVideoUrl != null) ...[
              const SizedBox(height: 10),
              _buildVideoModeSwitcher(),
            ],
            const SizedBox(height: 12),

            // VİDEO YÜKLEME VE KAYNAK SEÇİMİ
            Row(
              children: [
                Expanded(
                  child: OutlinedButton.icon(
                    key: const ValueKey('video-source-button'),
                    style: OutlinedButton.styleFrom(
                      foregroundColor: const Color(0xFF0F172A),
                      backgroundColor: Colors.white,
                      side: const BorderSide(color: Color(0xFFCBD5E1)),
                      shape: RoundedRectangleBorder(
                        borderRadius: BorderRadius.circular(12),
                      ),
                      padding: const EdgeInsets.symmetric(vertical: 11),
                    ),
                    onPressed: _showVideoSourceSheet,
                    icon: Icon(
                      _isCustomVideo
                          ? Icons.sync_rounded
                          : Icons.upload_file_outlined,
                      size: 18,
                      color: const Color(0xFF0F172A),
                    ),
                    label: Text(
                      _isCustomVideo ? 'Video Değiştir' : 'Video seç',
                      style: const TextStyle(
                        fontWeight: FontWeight.bold,
                        fontSize: 13,
                      ),
                    ),
                  ),
                ),
                if (_isCustomVideo && !widget.experimentalD01) ...[
                  const SizedBox(width: 8),
                  IconButton.filledTonal(
                    key: const ValueKey('video-reset-example'),
                    tooltip: 'Örnek Video',
                    icon: const Icon(Icons.restore_rounded, size: 20),
                    onPressed: _resetToDefaultVideo,
                  ),
                ],
              ],
            ),
            const SizedBox(height: 12),

            // ÖZEL VİDEO BİLGİSİ VEYA ZAMAN ÇİZELGESİ
            if (_isCustomVideo && !_customAnalysisDone) ...[
              Container(
                width: double.infinity,
                padding: const EdgeInsets.symmetric(
                  vertical: 12,
                  horizontal: 14,
                ),
                decoration: BoxDecoration(
                  color: Colors.white,
                  borderRadius: BorderRadius.circular(12),
                  border: Border.all(color: const Color(0xFFE2E8F0)),
                ),
                child: Row(
                  children: [
                    const Icon(
                      Icons.video_file_outlined,
                      color: Color(0xFF0F172A),
                      size: 20,
                    ),
                    const SizedBox(width: 8),
                    Expanded(
                      child: Text(
                        _customVideoName ?? 'Video Yüklendi',
                        style: const TextStyle(
                          fontWeight: FontWeight.w600,
                          fontSize: 13,
                          color: Color(0xFF0F172A),
                        ),
                        overflow: TextOverflow.ellipsis,
                      ),
                    ),
                  ],
                ),
              ),
              const SizedBox(height: 12),
            ] else if (bookmarks.isNotEmpty) ...[
              // BÖLÜMLENDİRİLMİŞ ZAMAN ÇİZELGESİ (Bölüm İmleri / Bookmarks)
              Container(
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(
                  color: Colors.white,
                  borderRadius: BorderRadius.circular(16),
                  border: Border.all(color: const Color(0xFFE2E8F0)),
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: [
                        const Flexible(
                          child: Row(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              Icon(
                                Icons.bookmarks_outlined,
                                size: 16,
                                color: Color(0xFF64748B),
                              ),
                              SizedBox(width: 6),
                              Flexible(
                                child: Text(
                                  'Önemli Anlar',
                                  overflow: TextOverflow.ellipsis,
                                  style: TextStyle(
                                    fontSize: 12,
                                    fontWeight: FontWeight.bold,
                                    color: Color(0xFF334155),
                                  ),
                                ),
                              ),
                            ],
                          ),
                        ),
                        const SizedBox(width: 8),
                        Text(
                          '${bookmarks.length} Kanıt Noktası',
                          style: const TextStyle(
                            fontSize: 11,
                            color: Color(0xFF94A3B8),
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: 10),

                    // TIKLANABİLİR ZAMAN DAMGALARI
                    Wrap(
                      spacing: 8,
                      runSpacing: 8,
                      children: bookmarks.map((b) {
                        final timeSec = b['timeSec'] as int;
                        final seekDur = b['seekDuration'] is Duration
                            ? b['seekDuration'] as Duration
                            : Duration(seconds: timeSec);
                        final label = b['label'] as String;
                        final color = b['color'] as Color;

                        return Material(
                          color: color.withValues(alpha: 0.12),
                          borderRadius: BorderRadius.circular(20),
                          child: InkWell(
                            borderRadius: BorderRadius.circular(20),
                            onTap: () => _seekToDuration(seekDur),
                            child: Container(
                              padding: const EdgeInsets.symmetric(
                                horizontal: 10,
                                vertical: 5,
                              ),
                              decoration: BoxDecoration(
                                borderRadius: BorderRadius.circular(20),
                                border: Border.all(
                                  color: color.withValues(alpha: 0.35),
                                ),
                              ),
                              child: Row(
                                mainAxisSize: MainAxisSize.min,
                                children: [
                                  Icon(
                                    Icons.play_circle_fill_rounded,
                                    size: 14,
                                    color: color,
                                  ),
                                  const SizedBox(width: 5),
                                  Flexible(
                                    child: Text(
                                      label,
                                      overflow: TextOverflow.ellipsis,
                                      style: TextStyle(
                                        fontSize: 11.5,
                                        fontWeight: FontWeight.bold,
                                        color: color,
                                      ),
                                    ),
                                  ),
                                ],
                              ),
                            ),
                          ),
                        );
                      }).toList(),
                    ),
                  ],
                ),
              ),
              const SizedBox(height: 12),
            ],

            // ANALİZ YÜRÜT BUTONU
            if (widget.experimentalD01) ...[
              if (_videoOpenError != null)
                Text(_videoOpenError!, key: const ValueKey('video-open-error')),
              D01PilotPanel(
                video: _customVideoFile,
                videoIdentity: _controller,
                duration: _controller?.value.duration ?? Duration.zero,
                openingVideo: _openingVideo,
                onSeek: (target) => _seekPilot(pilotController, target),
                fastAnalysis: true,
                targetPoint: _pilotTargetPoint,
                userMarked: _pilotUserMarked,
                roi: _pilotRoi,
                onBusyChanged: (busy) =>
                    WidgetsBinding.instance.addPostFrameCallback((_) {
                      if (mounted &&
                          identical(_controller, pilotController) &&
                          _pilotBusy != busy) {
                        setState(() => _pilotBusy = busy);
                      }
                    }),
                currentPosition: () =>
                    _controller?.value.position ?? Duration.zero,
                onUserMarkedChanged: (value) => setState(() {
                  _pilotUserMarked = value;
                  _pilotRoi = null;
                  _pilotTargetPoint = null;
                }),
                api: widget.pilotApi ?? const HttpD01PilotApi(),
                initialAccessKey: widget.initialPilotAccessKey,
              ),
            ] else ...[
              ElevatedButton.icon(
                style: ElevatedButton.styleFrom(
                  backgroundColor: const Color(0xFF0F172A),
                  foregroundColor: Colors.white,
                  minimumSize: const Size(double.infinity, 46),
                  shape: RoundedRectangleBorder(
                    borderRadius: BorderRadius.circular(14),
                  ),
                  elevation: 0,
                ),
                onPressed:
                    _isAnalyzing ||
                        _openingVideo ||
                        !_isCustomVideo ||
                        _customVideoFile == null
                    ? null
                    : _runPipelineAnalysis,
                icon: _isAnalyzing
                    ? const SizedBox(
                        width: 18,
                        height: 18,
                        child: CircularProgressIndicator(
                          strokeWidth: 2,
                          color: Colors.white,
                        ),
                      )
                    : const Icon(Icons.auto_graph_rounded),
                label: Text(
                  _isAnalyzing
                      ? 'Sunucu yanıtı bekleniyor...'
                      : (_customAnalysisDone
                            ? 'Yeniden analiz iste'
                            : 'Seçilen videodan analiz iste'),
                  style: const TextStyle(fontWeight: FontWeight.bold),
                ),
              ),
              const SizedBox(height: 16),

              // ANALİZ SÜRECİ ADIMLARI
              if (_videoOpenError != null)
                Padding(
                  padding: const EdgeInsets.only(bottom: 10),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        _videoOpenError!,
                        key: const ValueKey('video-open-error'),
                      ),
                      if (_controller == null)
                        TextButton(
                          key: const ValueKey('video-retry-example'),
                          onPressed: _openingVideo
                              ? null
                              : _loadVideoForCurrentCase,
                          child: const Text('Örnek videoyu yeniden dene'),
                        ),
                    ],
                  ),
                ),
              if (_isAnalyzing)
                Padding(
                  padding: const EdgeInsets.only(bottom: 12),
                  child: Text(
                    _analysisStage.isNotEmpty
                        ? _analysisStage
                        : 'Otonom video analizi çalışıyor...',
                    style: const TextStyle(
                      color: Color(0xFF334155),
                      fontSize: 13,
                      fontWeight: FontWeight.w500,
                    ),
                  ),
                ),

              if (hasServerResult) ...[
                // GENEL DEĞERLENDİRME KARTI (Traffic Light Pill)
                _buildResultCard(level, summary),
                const SizedBox(height: 16),

                // AÇILIR-KAPANIR KANIT KARTLARI LİSTESİ (Expandable Accordion Cards)
                const Text(
                  'Tespit Edilen Davranış Bulguları',
                  style: TextStyle(
                    fontWeight: FontWeight.bold,
                    fontSize: 15,
                    color: Color(0xFF0F172A),
                  ),
                ),
                const SizedBox(height: 8),

                ...findings.map((f) {
                  return ExpandableFindingCard(
                    finding: f,
                    onPlayEvidence: () => _seekToDuration(f.startDuration),
                  );
                }),
                if (_customSpeechStimuli.isNotEmpty) ...[
                  const SizedBox(height: 6),
                  _buildSpeechStimuliCard(),
                ],
                const SizedBox(height: 16),
              ],

              // YETKİLİ MERKEZLER BUTONU
              OutlinedButton.icon(
                style: OutlinedButton.styleFrom(
                  minimumSize: const Size(double.infinity, 48),
                  side: const BorderSide(color: Color(0xFFCBD5E1)),
                  shape: RoundedRectangleBorder(
                    borderRadius: BorderRadius.circular(14),
                  ),
                ),
                onPressed: () {
                  Navigator.push(
                    context,
                    MaterialPageRoute(
                      builder: (context) => const InstitutionsScreen(),
                    ),
                  );
                },
                icon: const Icon(
                  Icons.local_hospital_outlined,
                  color: Color(0xFF0F172A),
                ),
                label: const Text(
                  'Kurum bilgileri',
                  style: TextStyle(
                    color: Color(0xFF0F172A),
                    fontWeight: FontWeight.bold,
                  ),
                ),
              ),
              const SizedBox(height: 16),
              // GELİŞTİRİCİ / EKİP ARACI: Yalnız D01 pilotu (ana otonom analizden ayrı)
              Card(
                elevation: 0,
                color: AppColors.surfaceMuted,
                clipBehavior: Clip.antiAlias,
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(12),
                  side: const BorderSide(color: AppColors.border),
                ),
                child: ListTile(
                  key: const ValueKey('open-d01-pilot-analysis'),
                  dense: true,
                  contentPadding: const EdgeInsets.symmetric(horizontal: 12, vertical: 2),
                  leading: const Icon(Icons.science_outlined, color: AppColors.inkMuted, size: 20),
                  title: const Text(
                    'Geliştirici Aracı · Yalnız D01 Baş Hareketi Pilotu',
                    style: TextStyle(fontWeight: FontWeight.w600, fontSize: 12.5, color: AppColors.inkSecondary),
                  ),
                  subtitle: const Text(
                    'Elle hedef/çağrı işaretlemeli eski deney aracı',
                    style: TextStyle(fontSize: 11.5, color: AppColors.inkMuted),
                  ),
                  trailing: const Icon(Icons.chevron_right_rounded, color: AppColors.inkMuted, size: 18),
                  onTap: () => Navigator.of(context).push(
                    MaterialPageRoute<void>(
                      builder: (_) => VideoAnalysisScreen(
                        experimentalD01: true,
                        pilotApi: widget.pilotApi,
                        pickVideo: widget.pickVideo,
                        initialPilotAccessKey: widget.initialPilotAccessKey,
                      ),
                    ),
                  ),
                ),
              ),
            ],
          ],
        ),
      ),
    );
  }

  Widget _buildResultCard(AwarenessLevel level, String summary) {
    Color cardColor = const Color(0xFF10B981); // Emerald
    Color cardBg = const Color(0xFFECFDF5);
    Color borderColor = const Color(0xFFA7F3D0);
    IconData iconData = Icons.verified_rounded;

    if (level == AwarenessLevel.yellow) {
      cardColor = const Color(0xFFD97706);
      cardBg = const Color(0xFFFFFBEB);
      borderColor = const Color(0xFFFDE68A);
      iconData = Icons.warning_amber_rounded;
    } else if (level == AwarenessLevel.red) {
      cardColor = const Color(0xFFDC2626);
      cardBg = const Color(0xFFFEF2F2);
      borderColor = const Color(0xFFFECACA);
      iconData = Icons.priority_high_rounded;
    } else if (level == AwarenessLevel.inconclusive) {
      cardColor = const Color(0xFF475569);
      cardBg = const Color(0xFFF8FAFC);
      borderColor = const Color(0xFFCBD5E1);
      iconData = Icons.help_outline_rounded;
    }

    return Container(
      width: double.infinity,
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: cardBg,
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: borderColor),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Icon(iconData, color: cardColor, size: 24),
              const SizedBox(width: 8),
              Expanded(
                child: Text(
                  _friendlyResultTitle(level),
                  style: TextStyle(
                    color: cardColor,
                    fontWeight: FontWeight.bold,
                    fontSize: 14.5,
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 8),
          Text(
            summary,
            style: const TextStyle(
              color: Color(0xFF334155),
              fontSize: 13,
              height: 1.45,
            ),
          ),
          const SizedBox(height: 8),
          const Text(
            'Not: Bu farkındalık göstergesi tıbbi veya klinik bir tanı değildir.',
            style: TextStyle(
              color: Color(0xFF64748B),
              fontSize: 11.5,
              fontStyle: FontStyle.italic,
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildVideoModeSwitcher() {
    final gazeOk = _customGazeSummary?['status'] == 'ok';
    return Container(
      key: const ValueKey('video-mode-switcher'),
      padding: const EdgeInsets.all(6),
      decoration: BoxDecoration(
        color: Colors.white,
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: const Color(0xFFE2E8F0)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Expanded(
                child: _buildModeButton(
                  key: const ValueKey('video-mode-original'),
                  selected: !_showAnnotatedVideo,
                  icon: Icons.videocam_outlined,
                  label: 'Orijinal Video',
                  onTap: _switchingVideoSource
                      ? null
                      : () => _switchVideoMode(false),
                ),
              ),
              const SizedBox(width: 6),
              Expanded(
                child: _buildModeButton(
                  key: const ValueKey('video-mode-annotated'),
                  selected: _showAnnotatedVideo,
                  icon: Icons.layers_outlined,
                  label: 'İşaretli Analiz',
                  onTap: _switchingVideoSource
                      ? null
                      : () => _switchVideoMode(true),
                ),
              ),
            ],
          ),
          if (_showAnnotatedVideo || gazeOk) ...[
            const SizedBox(height: 6),
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 6),
              child: Text(
                _showAnnotatedVideo
                    ? 'Yeşil kutu: Çocuk · Mavi: Yetişkin · Pembe ok: PaGE bakış · Turuncu şerit: Algılanan seslenme'
                    : (gazeOk
                          ? 'PaGE gerçek bakış doğrulaması aktif — kutu ve bakış oklarını görmek için "İşaretli Analiz"e geçin.'
                          : 'Kutu ve seslenme zamanlarını video üzerinde görmek için "İşaretli Analiz"e geçin.'),
                style: const TextStyle(
                  fontSize: 11,
                  color: Color(0xFF64748B),
                  height: 1.35,
                ),
              ),
            ),
          ],
        ],
      ),
    );
  }

  Widget _buildModeButton({
    required Key key,
    required bool selected,
    required IconData icon,
    required String label,
    required VoidCallback? onTap,
  }) {
    return Material(
      color: selected ? const Color(0xFF0F172A) : const Color(0xFFF1F5F9),
      borderRadius: BorderRadius.circular(10),
      child: InkWell(
        key: key,
        borderRadius: BorderRadius.circular(10),
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.symmetric(vertical: 9, horizontal: 8),
          child: Row(
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              Icon(
                icon,
                size: 16,
                color: selected ? Colors.white : const Color(0xFF334155),
              ),
              const SizedBox(width: 6),
              Flexible(
                child: Text(
                  label,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(
                    fontSize: 12.5,
                    fontWeight: FontWeight.bold,
                    color: selected ? Colors.white : const Color(0xFF334155),
                  ),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }

  String _formatSpeechTime(num sec) {
    final s = sec.toDouble();
    final mins = s ~/ 60;
    final rem = s - mins * 60;
    final mm = mins.toString().padLeft(2, '0');
    final ss = rem.toStringAsFixed(2).padLeft(5, '0');
    return '$mm:$ss';
  }

  Widget _buildSpeechStimuliCard() {
    return Container(
      key: const ValueKey('speech-stimuli-card'),
      decoration: BoxDecoration(
        color: Colors.white,
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: const Color(0xFFE2E8F0)),
      ),
      child: Column(
        children: [
          InkWell(
            key: const ValueKey('speech-stimuli-toggle'),
            borderRadius: BorderRadius.circular(14),
            onTap: () => setState(
              () => _speechSectionExpanded = !_speechSectionExpanded,
            ),
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 11),
              child: Row(
                children: [
                  const Icon(
                    Icons.graphic_eq_rounded,
                    size: 18,
                    color: Color(0xFF0369A1),
                  ),
                  const SizedBox(width: 8),
                  const Expanded(
                    child: Text(
                      'Algılanan Ses ve Konuşma Zamanları',
                      style: TextStyle(
                        fontSize: 13,
                        fontWeight: FontWeight.bold,
                        color: Color(0xFF0F172A),
                      ),
                    ),
                  ),
                  Container(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 7,
                      vertical: 2,
                    ),
                    decoration: BoxDecoration(
                      color: const Color(0xFFE0F2FE),
                      borderRadius: BorderRadius.circular(10),
                    ),
                    child: Text(
                      '${_customSpeechStimuli.length}',
                      style: const TextStyle(
                        fontSize: 11,
                        fontWeight: FontWeight.bold,
                        color: Color(0xFF0369A1),
                      ),
                    ),
                  ),
                  const SizedBox(width: 4),
                  Icon(
                    _speechSectionExpanded
                        ? Icons.keyboard_arrow_up_rounded
                        : Icons.keyboard_arrow_down_rounded,
                    color: const Color(0xFF94A3B8),
                    size: 20,
                  ),
                ],
              ),
            ),
          ),
          if (_speechSectionExpanded)
            Padding(
              padding: const EdgeInsets.fromLTRB(12, 0, 12, 12),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Divider(color: Color(0xFFF1F5F9), height: 12),
                  const Text(
                    'Seslenme ve sözel yönerge zamanlarını dinleyerek doğrulamak için bir satıra dokunun:',
                    style: TextStyle(fontSize: 11.5, color: Color(0xFF64748B)),
                  ),
                  const SizedBox(height: 8),
                  ..._customSpeechStimuli.map((s) {
                    final card = (s['card'] ?? s['card_id'] ?? 'SES').toString();
                    final text = (s['text'] ?? '').toString().trim();
                    final startNum = s['start_s'];
                    final asrNum = s['asr_start_s'];
                    final shiftMs = s['onset_shift_ms'];
                    final startSec = startNum is num ? startNum.toDouble() : 0.0;
                    final shiftInfo = shiftMs is num
                        ? ' · perde ${shiftMs >= 0 ? '+' : ''}${shiftMs.round()} ms'
                        : '';
                    final asrInfo = asrNum is num
                        ? ' (ASR ${_formatSpeechTime(asrNum)}$shiftInfo)'
                        : '';
                    return Padding(
                      padding: const EdgeInsets.only(bottom: 6),
                      child: Material(
                        color: const Color(0xFFF8FAFC),
                        borderRadius: BorderRadius.circular(10),
                        child: InkWell(
                          borderRadius: BorderRadius.circular(10),
                          onTap: () => _seekToDuration(
                            Duration(milliseconds: (startSec * 1000).round()),
                          ),
                          child: Padding(
                            padding: const EdgeInsets.symmetric(
                              horizontal: 10,
                              vertical: 8,
                            ),
                            child: Row(
                              children: [
                                Container(
                                  padding: const EdgeInsets.symmetric(
                                    horizontal: 6,
                                    vertical: 2,
                                  ),
                                  decoration: BoxDecoration(
                                    color: const Color(0xFFFFEDD5),
                                    borderRadius: BorderRadius.circular(6),
                                  ),
                                  child: Text(
                                    card,
                                    style: const TextStyle(
                                      fontSize: 10.5,
                                      fontWeight: FontWeight.bold,
                                      color: Color(0xFF9A3412),
                                    ),
                                  ),
                                ),
                                const SizedBox(width: 8),
                                Expanded(
                                  child: Column(
                                    crossAxisAlignment: CrossAxisAlignment.start,
                                    children: [
                                      Text(
                                        text.isNotEmpty ? '"$text"' : 'Ses uyaranı',
                                        style: const TextStyle(
                                          fontSize: 12.5,
                                          fontWeight: FontWeight.w600,
                                          color: Color(0xFF0F172A),
                                        ),
                                      ),
                                      Text(
                                        '${_formatSpeechTime(startSec)}$asrInfo',
                                        style: const TextStyle(
                                          fontSize: 11,
                                          color: Color(0xFF64748B),
                                        ),
                                      ),
                                    ],
                                  ),
                                ),
                                const Icon(
                                  Icons.play_arrow_rounded,
                                  size: 18,
                                  color: Color(0xFF0F172A),
                                ),
                              ],
                            ),
                          ),
                        ),
                      ),
                    );
                  }),
                ],
              ),
            ),
        ],
      ),
    );
  }

  String _friendlyResultTitle(AwarenessLevel level) {
    switch (level) {
      case AwarenessLevel.green:
        return 'Yeşil — Belirgin Uyarı Göstergesi Gözlenmedi';
      case AwarenessLevel.yellow:
        return 'Sarı — Belirsiz veya İzlem Gerektiren Bulgular';
      case AwarenessLevel.red:
        return 'Kırmızı — Uzman Değerlendirmesi Düşünülmeli';
      case AwarenessLevel.inconclusive:
        return 'Değerlendirilemedi — Yeterli Görsel/Ses Kanıtı Yok';
    }
  }
}
