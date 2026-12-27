import 'dart:io';
import 'dart:convert';

import 'package:flutter/foundation.dart' show kDebugMode;
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:image_picker/image_picker.dart';
import 'package:path_provider/path_provider.dart';

import '../models/scenario_clip_plan.dart';
import '../models/scenario_generation_request.dart';
import '../models/reusable_video.dart';
import '../models/scenario_graph.dart';
import '../services/clip_video_store.dart';
import '../services/graph_playback_controller.dart';
import '../models/video_catalog.dart';
import '../services/catalog_video_matching_service.dart';
import 'clip_video_preview_screen.dart';
import 'graph_playback_screen.dart';
import '../widgets/video_production_panel.dart';
import '../theme/app_theme.dart';
import '../widgets/app_ui_kit.dart';

typedef LoadedClipPlan = ({ScenarioGraph graph, ScenarioClipPlan plan});

/// Yerel üretim hazırlığı; kullanıcı yetkilendirmesi veya video doğrulaması değildir.
class ClipProductionPlanScreen extends StatefulWidget {
  const ClipProductionPlanScreen({
    super.key,
    this.graphAssetPath = d01GraphAssetPath,
    this.planAssetPath = d01PlanAssetPath,
    this.videoStore,
    this.pickVideo,
    this.providedPlan,
    this.rawPlanJson,
    this.sourceContext,
    this.createPlaybackPlayer,
    this.catalogScenario = false,
  });

  static const d01GraphAssetPath = 'assets/scenarios/d01_scenario_graph.json';
  static const d01PlanAssetPath = 'assets/scenarios/d01_clip_plan.json';

  /// Üretim alanı ve doğrudan D01 oynatma girişi aynı doğrulamayı kullanır.
  static Future<LoadedClipPlan> loadPlanAssets(
    AssetBundle bundle, {
    String graphAssetPath = d01GraphAssetPath,
    String planAssetPath = d01PlanAssetPath,
  }) async {
    final sources = await Future.wait([
      bundle.loadString(graphAssetPath, cache: false),
      bundle.loadString(planAssetPath, cache: false),
    ]);
    final graph = ScenarioGraph.fromJsonString(sources[0]);
    final plan = ScenarioClipPlan.fromJsonString(sources[1]);
    plan.validateAgainst(graph);
    return (graph: graph, plan: plan);
  }

  /// Üretilen plan kendi planId/clipId eşlemelerini kullanır; paket eşlemesi devralmaz.
  final LoadedClipPlan? providedPlan;
  final String? rawPlanJson;
  /// Kaynak plan JSON şemasına eklenmez; özgün cevap/kimlik ayrı dışa aktarılır.
  final Map<String, dynamic>? sourceContext;
  final String graphAssetPath;
  final String planAssetPath;
  final ClipVideoStore? videoStore;
  final Future<XFile?> Function()? pickVideo;
  final GraphClipPlayer Function(File)? createPlaybackPlayer;
  /// Kayıtlı video senaryosu üretim/gözlem zamanlaması iddiası taşımaz.
  final bool catalogScenario;

  @override
  State<ClipProductionPlanScreen> createState() => _ClipProductionPlanScreenState();
}

class _ClipProductionPlanScreenState extends State<ClipProductionPlanScreen> {
  AssetBundle? _bundle;
  late Future<LoadedClipPlan> _loading;
  late ClipVideoStore _videoStore;
  Map<String, ClipVideoBinding> _bindings = {};
  Map<String, bool> _videoExists = {};
  final _videoMessages = <String, String>{};
  bool _bindingsReady = false;
  String? _bindingError;
  String? _busyClip;
  String? _currentPlanId;
  int _loadEpoch = 0;
  bool _matchingVideos = false;
  CatalogMatchReport? _matchReport;
  String? _matchError;
  LoadedClipPlan? _loadedPlan;

  @override
  void initState() {
    super.initState();
    _videoStore = widget.videoStore ?? ClipVideoStore(documentsDirectory: getApplicationDocumentsDirectory);
  }

  Future<LoadedClipPlan> _load() async {
    final epoch = ++_loadEpoch;
    _bindingsReady = false;
    _currentPlanId = null;
    _bindings = {};
    _videoExists = {};
    _videoMessages.clear();
    _matchReport = null;
    _matchError = null;
    final provided = widget.providedPlan;
    late final LoadedClipPlan data;
    if (provided != null) {
      provided.graph.validate();
      provided.plan.validateAgainst(provided.graph);
      if (!widget.catalogScenario) {
        provided.plan.d01ObservationDurations(provided.graph, requireTiming: true);
      }
      data = provided;
    } else {
      data = await ClipProductionPlanScreen.loadPlanAssets(
        _bundle!, graphAssetPath: widget.graphAssetPath, planAssetPath: widget.planAssetPath,
      );
    }
    _loadedPlan = data;
    final graph = data.graph;
    final plan = data.plan;
    if (widget.catalogScenario) {
      await _matchCatalog(data, epoch);
    }
    try {
      final bindings = await _videoStore.loadPlan(plan.planId);
      final exists = <String, bool>{};
      for (final entry in bindings.entries) {
        exists[entry.key] = await _videoStore.fileExists(entry.value);
      }
      if (mounted && epoch == _loadEpoch) {
        _bindings = Map.of(bindings);
        _videoExists = exists;
        _bindingsReady = true;
        _bindingError = null;
      }
    } catch (_) {
      if (mounted && epoch == _loadEpoch) {
        _bindings = {};
        _videoExists = {};
        _bindingsReady = false;
        _bindingError = 'Video eşlemeleri okunamadı. Kayıtlar değiştirilmedi; yeniden yüklemeyi deneyin.';
      }
    }
    if (mounted && epoch == _loadEpoch) _currentPlanId = plan.planId;
    return (graph: graph, plan: plan);
  }

  Future<void> _matchCatalog(LoadedClipPlan data, int epoch) async {
    try {
      final catalog = VideoCatalog.fromJsonString(await _bundle!.loadString(VideoCatalog.assetPath));
      if (!mounted || epoch != _loadEpoch) return;
      final report = await const CatalogVideoMatchingService().match(
        graph: data.graph, plan: data.plan, catalog: catalog, bundle: _bundle!, store: _videoStore,
        isCancelled: () => !mounted || epoch != _loadEpoch,
      );
      if (mounted && epoch == _loadEpoch) {
        _matchReport = report;
        _matchError = null;
      }
    } catch (_) {
      if (mounted && epoch == _loadEpoch) {
        _matchError = 'Video kataloğu veya eşlemeler okunamadı. Önceki kayıtlar korundu; tekrar deneyebilirsiniz.';
      }
    }
  }

  Future<void> _matchVideos(LoadedClipPlan data) async {
    if (_matchingVideos || _busyClip != null || !_bindingsReady) return;
    setState(() { _matchingVideos = true; _matchError = null; });
    final epoch = _loadEpoch;
    try {
      await _matchCatalog(data, epoch);
      final bindings = await _videoStore.loadPlan(data.plan.planId);
      final exists = <String, bool>{};
      for (final entry in bindings.entries) {
        exists[entry.key] = await _videoStore.fileExists(entry.value);
      }
      if (mounted && epoch == _loadEpoch) {
        setState(() { _bindings = Map.of(bindings); _videoExists = exists; });
      }
    } catch (_) {
      if (mounted && epoch == _loadEpoch) {
        setState(() { _matchError = 'Video eşlemeleri okunamadı; yeniden yüklemeyi deneyin.'; });
      }
    } finally {
      if (mounted) setState(() { _matchingVideos = false; });
    }
  }

  Future<void> _selectVideo(String planId, String clipId, {bool reusable = false}) async {
    if (!_bindingsReady || _busyClip != null || _matchingVideos) return;
    setState(() {
      _busyClip = clipId;
      _videoMessages.remove(clipId);
    });
    var selecting = true;
    final epoch = _loadEpoch;
    try {
      VideoReuseScope? scope;
      if (reusable) {
        final data = _loadedPlan!;
        final catalog = VideoCatalog.fromJsonString(await _bundle!.loadString(VideoCatalog.assetPath));
        final matcher = const CatalogVideoMatchingService();
        final selection = matcher.resolve(data.graph, data.plan, catalog)[clipId];
        if (!mounted) return;
        if (selection == null) {
          setState(() { _videoMessages[clipId] = 'Kategori veya sahne sayısı katalog sözleşmesine uymuyor. Yalnız bu klibe video bağlayabilirsiniz.'; });
          ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(_videoMessages[clipId]!)));
          return;
        }
        final proposed = matcher.scopeFor(catalog, selection);
        var categoryId = selection.category.id;
        final approved = await showDialog<bool>(context: context, builder: (dialogContext) => StatefulBuilder(
          builder: (context, update) => AlertDialog(
            title: const Text('Yeniden kullanım kategorisini onayla'),
            content: SingleChildScrollView(child: Column(mainAxisSize: MainAxisSize.min, children: [
              Text('${catalog.behaviorId} / ${catalog.cardVersion} · Dal içindeki ${proposed.slot + 1}/${proposed.clipCount}. klip'),
              DropdownButton<String>(value: categoryId, isExpanded: true,
                items: [for (final category in catalog.categories) DropdownMenuItem(value: category.id, child: Text(category.label))],
                onChanged: (value) => update(() { categoryId = value!; })),
              Text(categoryId == selection.category.id
                ? 'Videonun bu kategoriye ve sahne sırasına uygunluğunu onaylıyorum. Bu klinik doğrulama değildir.'
                : 'Seçilen kategori bu sahneyle uyumsuz. Video kataloğa kaydedilemez.'),
            ])),
            actions: [TextButton(onPressed: () => Navigator.pop(dialogContext, false), child: const Text('Vazgeç')),
              FilledButton(key: const ValueKey('confirm-video-category'),
                onPressed: categoryId != selection.category.id ? null : () => Navigator.pop(dialogContext, true),
                child: const Text('Onayla ve video seç'))],
          )));
        if (approved != true || !mounted || epoch != _loadEpoch) return;
        scope = proposed;
      }
      final selected = await (widget.pickVideo?.call() ?? ImagePicker().pickVideo(source: ImageSource.gallery));
      if (selected == null || !mounted || epoch != _loadEpoch || _currentPlanId != planId) return;
      selecting = false;
      final result = scope == null ? await _videoStore.attach(
        planId: planId, clipId: clipId, source: File(selected.path), fileName: selected.name,
      ) : await _videoStore.attachReusable(planId: planId, clipId: clipId,
        source: File(selected.path), fileName: selected.name, scope: scope);
      if (mounted && epoch == _loadEpoch && _currentPlanId == planId) {
        setState(() {
          _bindings[clipId] = result.binding;
          _videoExists[clipId] = true;
          if (result.warning != null) _videoMessages[clipId] = result.warning!;
        });
        if (scope != null) {
          ScaffoldMessenger.of(context).showSnackBar(const SnackBar(
            content: Text('Video klibe bağlandı ve kategori onayıyla kataloğa kaydedildi.')));
        }
      }
    } catch (_) {
      if (mounted && _currentPlanId == planId) {
        setState(() {
          _videoMessages[clipId] = selecting
              ? 'Video seçilemedi. Galeri iznini kontrol edip tekrar deneyin; önceki eşleme korundu.'
              : 'Video kopyalanamadı veya eşleme kaydedilemedi. Önceki eşleme korundu.';
        });
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(_videoMessages[clipId]!)));
      }
    } finally {
      if (mounted) setState(() { _busyClip = null; });
    }
  }

  Future<void> _removeVideo(String planId, String clipId) async {
    if (!_bindingsReady || _busyClip != null || _matchingVideos) return;
    setState(() {
      _busyClip = clipId;
      _videoMessages.remove(clipId);
    });
    try {
      final warning = await _videoStore.remove(planId: planId, clipId: clipId);
      if (mounted && _currentPlanId == planId) {
        setState(() {
          _bindings.remove(clipId);
          _videoExists.remove(clipId);
          if (warning != null) _videoMessages[clipId] = warning;
        });
      }
    } catch (_) {
      if (mounted && _currentPlanId == planId) {
        setState(() {
          _videoMessages[clipId] = 'Bağlantı kaldırılamadı; kayıt hatası nedeniyle önceki eşleme korundu.';
        });
      }
    } finally {
      if (mounted) setState(() { _busyClip = null; });
    }
  }

  Widget _videoControls(String planId, String clipId) {
    final binding = _bindings[clipId];
    final status = !_bindingsReady ? 'Video durumu okunamadı'
        : binding == null ? 'Video yok'
        : _videoExists[clipId] == true ? 'Video bağlı' : 'Dosya bulunamadı';
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const Divider(),
        Text(status, key: ValueKey('clip-video-status:$clipId'), style: const TextStyle(fontWeight: FontWeight.bold)),
        if (!widget.catalogScenario) SelectableText('Plan: $planId · Klip: $clipId'),
        if (binding != null) SelectableText(binding.fileName, key: ValueKey('clip-video-name:$clipId')),
        const Text('İncelenmedi: video bağlanması davranışı, süreyi veya sürekliliği doğrulamaz.'),
        if (binding != null) const Text('Başka bir video seçerek değiştirebilirsiniz.'),
        if (_videoMessages[clipId] case final String message)
          Text(message, key: ValueKey('clip-video-message:$clipId')),
        if (_busyClip == clipId) const LinearProgressIndicator(),
        Wrap(
          spacing: 8, runSpacing: 8,
          children: [
            if (_bindingsReady && binding != null && _videoExists[clipId] == true)
              OutlinedButton.icon(
                key: ValueKey('preview-clip-video:$clipId'),
                onPressed: _busyClip != null ? null : () {
                  Navigator.of(context).push(MaterialPageRoute<void>(
                    builder: (_) => ClipVideoPreviewScreen(
                      binding: binding,
                      videoStore: _videoStore,
                    ),
                  ));
                },
                icon: const Icon(Icons.play_circle_outline),
                label: const Text('Videoyu izle'),
              ),
            OutlinedButton.icon(
              key: ValueKey('select-clip-video:$clipId'),
              onPressed: !_bindingsReady || _busyClip != null || _matchingVideos ? null : () => _selectVideo(planId, clipId),
              icon: const Icon(Icons.video_library_outlined),
              label: const Text('Video seç'),
            ),
            OutlinedButton.icon(
              key: ValueKey('select-reusable-video:$clipId'),
              onPressed: !_bindingsReady || _busyClip != null || _matchingVideos ? null : () => _selectVideo(planId, clipId, reusable: true),
              icon: const Icon(Icons.library_add_outlined), label: const Text('Kategori onayıyla kataloğa da ekle')),
            if (binding != null)
              TextButton(
                key: ValueKey('remove-clip-video:$clipId'),
                onPressed: !_bindingsReady || _busyClip != null || _matchingVideos ? null : () => _removeVideo(planId, clipId),
                child: const Text('Bağlantıyı kaldır'),
              ),
          ],
        ),
      ],
    );
  }

  Future<void> _export(String text) async {
    try {
      await Clipboard.setData(ClipboardData(text: text));
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Tam metin kopyalandı.')));
    } catch (_) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Metin kopyalanamadı.')));
    }
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final bundle = DefaultAssetBundle.of(context);
    if (_bundle != bundle) {
      _bundle = bundle;
      _loading = _load();
    }
  }

  @override
  void didUpdateWidget(covariant ClipProductionPlanScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.videoStore != widget.videoStore) {
      _videoStore = widget.videoStore ?? ClipVideoStore(documentsDirectory: getApplicationDocumentsDirectory);
    }
    if (oldWidget.providedPlan != widget.providedPlan || oldWidget.graphAssetPath != widget.graphAssetPath ||
        oldWidget.planAssetPath != widget.planAssetPath || oldWidget.videoStore != widget.videoStore ||
        oldWidget.catalogScenario != widget.catalogScenario) {
      _loading = _load();
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    backgroundColor: AppColors.canvas,
    appBar: AppBar(
      title: Text(widget.catalogScenario ? 'Kayıtlı D01 senaryosu' : 'Klip Üretim Planı'),
    ),
    body: SafeArea(
      child: FutureBuilder<LoadedClipPlan>(
        future: _loading,
        builder: (context, snapshot) {
          if (snapshot.hasError) {
            final error = snapshot.error;
            return Center(
              child: SingleChildScrollView(
                padding: const EdgeInsets.all(24),
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    const Text('Klip üretim planı açılamadı.'),
                    const SizedBox(height: 8),
                    Text(error is FormatException
                        ? 'Graf veya klip planı doğrulanamadı: ${error.message}'
                        : 'Örnek dosyaları okunamadı. Tekrar deneyebilirsiniz.'),
                    OutlinedButton(
                      onPressed: () {
                        final loading = _load();
                        setState(() {
                          _loading = loading;
                        });
                      },
                      child: const Text('Tekrar dene'),
                    ),
                  ],
                ),
              ),
            );
          }
          if (!snapshot.hasData) {
            return const Center(child: CircularProgressIndicator());
          }
          final data = snapshot.data!;
          if (widget.catalogScenario) return _catalogView(data);
          final durationTarget = _productionTarget(widget.sourceContext);
          final clipLimit = _productionClipLimit(widget.sourceContext, data.plan);
          return SingleChildScrollView(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                VideoProductionPanel(graph: data.graph, plan: data.plan, videoStore: _videoStore,
                  onImported: () => setState(() { _loading = _load(); })),
                Text(
                  widget.providedPlan == null
                    ? 'Elle hazırlanmış üretim planıdır; video veya gözlem kanıtı değildir'
                    : 'Sunucudan üretilmiş plan taslağı; içerik ayrıca incelenmelidir. Kayıtlı videoları kategoriye göre eşleyebilir veya her klip için video seçebilirsiniz.',
                  style: const TextStyle(fontWeight: FontWeight.bold, color: _navy),
                ),
                const SizedBox(height: 8),
                const Text(
                  'Hazır D01 için “Grafı dene” kontrolü yalnız debug derlemesinde görünür. '
                  'Bu görünürlük kullanıcı yetkilendirmesi değildir; üretilen planın içeriği ayrıca incelenmelidir.',
                ),
                const SizedBox(height: 8),
                OutlinedButton.icon(
                  key: const ValueKey('match-catalog-videos'),
                  onPressed: !_bindingsReady || _matchingVideos || _busyClip != null ? null : () => _matchVideos(data),
                  icon: const Icon(Icons.video_library_outlined),
                  label: const Text('Kayıtlı videoları otomatik eşle'),
                ),
                if (_matchingVideos) const LinearProgressIndicator(),
                if (_matchError != null) Text(_matchError!, key: const ValueKey('catalog-match-error')),
                if (_matchReport case final report?) ...[
                  Text('${report.matched} video eşlendi · ${report.preserved} kayıt korundu · ${report.issues.length} eşleme sorunu',
                    key: const ValueKey('catalog-match-summary')),
                  for (final entry in report.issues.entries)
                    Text('${entry.key}: ${entry.value}', key: ValueKey('catalog-match-issue:${entry.key}')),
                ],
                const SizedBox(height: 8),
                Text('${data.graph.scenes.length} sahne · ${data.plan.clips.length} klip kaydı · zorunlu klip üst sınırı $clipLimit sn',
                  key: const ValueKey('clip-plan-count-summary')),
                Text('Davranışlar: ${data.graph.behaviors.map((ref) => ref.behaviorId).join(', ')}',
                  key: const ValueKey('clip-plan-behavior-summary')),
                const Text('Sahne ve klip sayıları farklıdır; bir sahnede birden fazla klip olabilir. Dalların süreleri birbirine eklenmez.'),
                if (durationTarget != null)
                  Text('Toplam süre hedefi: $durationTarget sn (hedef; gerçek video ölçümü değildir).',
                    key: const ValueKey('clip-plan-duration-target')),
                _buildPathDurationSummary(data.graph, data.plan, durationTarget),
                if (widget.sourceContext != null) ...[
                  Text('Senaryo: ${data.graph.scenarioId} · kaynak: ${widget.sourceContext!['source']}',
                    key: const ValueKey('clip-plan-source')),
                  OutlinedButton(key: const ValueKey('export-plan-source'),
                    onPressed: () => _export(jsonEncode(widget.sourceContext)),
                    child: const Text('Özgün istek, ham cevap ve üretim kaynağını kopyala')),
                ],
                if (_bindingsReady && data.plan.clips.any((clip) => _bindings[clip.id] == null || _videoExists[clip.id] != true))
                  ExpansionTile(
                    key: const ValueKey('plan-missing-video-bindings'),
                    title: const Text('Eksik veya bulunamayan klip videoları'),
                    initiallyExpanded: true,
                    children: [
                      const Text('Eksik klip oynatılmaz veya atlanmaz. İlgili sahneyi açıp “Video seç” ile eşleyin.'),
                      for (final scene in data.graph.scenes)
                        for (final clip in data.plan.clipsForScene(scene.id))
                          if (_bindings[clip.id] == null || _videoExists[clip.id] != true)
                            ListTile(
                              key: ValueKey('clip-missing-mapping:${clip.id}'),
                              trailing: const Icon(Icons.description_outlined),
                              onTap: () => _showMissingClip(data, clip),
                              title: Text('Sahne: ${scene.id} · Sıra: ${clip.orderInScene} · Klip: ${clip.id}'),
                              subtitle: Text('Plan: ${data.plan.planId} · ${_bindings[clip.id] == null ? 'Eşleme yok' : 'Kayıtlı dosya bulunamadı'}'),
                            ),
                    ],
                  ),
                if (kDebugMode || widget.providedPlan != null)
                  Wrap(
                    spacing: 8, runSpacing: 8,
                    children: [
                      OutlinedButton.icon(
                        key: const ValueKey('open-graph-playback'),
                        onPressed: _busyClip != null || _matchingVideos || !_bindingsReady ? null : () {
                          Navigator.of(context).push(MaterialPageRoute<void>(
                            builder: (_) => GraphPlaybackScreen(
                              graph: data.graph,
                              plan: data.plan,
                              videoStore: _videoStore,
                              createPlayer: widget.createPlaybackPlayer,
                            ),
                          ));
                        },
                        icon: const Icon(Icons.account_tree_outlined),
                        label: const Text('Grafı dene'),
                      ),
                    ],
                  ),
                Wrap(spacing: 8, runSpacing: 8, children: [
                  OutlinedButton.icon(
                    key: const ValueKey('export-plan-json'),
                    onPressed: () => _export(widget.rawPlanJson ?? data.plan.toJsonString(pretty: true)),
                    icon: const Icon(Icons.copy), label: const Text('Plan JSON’unu kopyala'),
                  ),
                  OutlinedButton.icon(
                    key: const ValueKey('export-plan-prompts'),
                    onPressed: () => _export(planPromptText(data.graph, data.plan)),
                    icon: const Icon(Icons.copy), label: const Text('Tüm promptları kopyala'),
                  ),
                ]),
                if (data.plan.visualSuggestions != null)
                  if ((widget.sourceContext?['planRevision'] as int? ?? 0) > 0)
                    Text('Düzenlenmiş üretim revizyonu ${widget.sourceContext!['planRevision']}',key:const ValueKey('plan-revision-label')),
                if (data.plan.visualSuggestions != null)
                  ExpansionTile(title: const Text('Üretilmiş görsel öneriler — incelenmedi'),
                    children: [SelectableText(data.plan.visualSuggestions!)]),
                if (_bindingError != null) ...[
                  Text(_bindingError!),
                  TextButton(
                    onPressed: _busyClip != null ? null : () {
                      final loading = _load();
                      setState(() { _loading = loading; });
                    },
                    child: const Text('Video eşlemelerini yeniden yükle'),
                  ),
                ],
                if (_responseTimingWarning(data.plan, data.graph) != null)
                  Text(_responseTimingWarning(data.plan, data.graph)!, key: const ValueKey('d01-response-timeline-warning')),
                ExpansionTile(
                  title: const Text('Planlama ve gözlem sınırları'),
                  children: [
                    SelectableText(data.plan.authoringNote),
                    if (data.plan.d01CallTiming != null) ...[
                      const Text('Planlanan çağrı bitişleri — ölçülmüş video zamanı değildir'),
                      for (final call in data.plan.d01CallTiming!)
                        Text('${call.clipId}: klip içinde ${call.callEndS} sn'),
                      for (final entry in data.plan.d01ObservationDurations(data.graph).entries)
                        Text('${entry.key}: çağrı sonrası planlanan ${entry.value} sn'),
                      const Text('Bu süre hesabı klinik tepki eşiği veya kesintisiz video kanıtı değildir.'),
                    ],
                  ],
                ),
                ExpansionTile(
                  title: const Text('Karakter, ortam ve nesne sürekliliği'),
                  children: [SelectableText(data.plan.continuityNotes)],
                ),
                for (final section in _sections(data.graph)) ...[
                  Padding(
                    padding: const EdgeInsets.only(top: 20, bottom: 8),
                    child: Text(section.title,
                        style: const TextStyle(fontSize: 18, fontWeight: FontWeight.bold, color: _navy)),
                  ),
                  for (final scene in section.scenes)
                    Card(
                      color: const Color(0xFFF3F5F8),
                      child: ExpansionTile(
                        key: ValueKey('clip-scene:${scene.id}'),
                        title: Text(scene.title ?? scene.id),
                        subtitle: Text(
                          '${data.graph.scenes.indexOf(scene) + 1}. sahne · ${scene.id} · ${data.plan.clipsForScene(scene.id).length} klip · '
                          '${data.plan.clipsForScene(scene.id).fold<double>(0, (sum, clip) => sum + clip.targetDurationS)} sn planlandı · '
                          '${data.graph.behaviorIdsFor(scene).join(', ')}'
                          '${scene.id == data.graph.startSceneId ? ' · Başlangıç' : ''}'
                          '${data.graph.endSceneIds.contains(scene.id) ? ' · Bitiş' : ''}',
                        ),
                        children: [
                          for (final clip in data.plan.clipsForScene(scene.id))
                            _ClipDetails(plan: data.plan, clip: clip, english: data.graph.language == 'en', behaviorIds: data.graph.behaviorIdsFor(scene),
                              videoControls: _videoControls(data.plan.planId, clip.id)),
                        ],
                      ),
                    ),
                ],
              ],
            ),
          );
        },
      ),
    ),
  );

  void _showMissingClip(LoadedClipPlan data, PlannedClip clip) {
    showDialog<void>(context: context, builder: (dialogContext) => AlertDialog(
      title: const Text('Eksik klibi hazırla'),
      content: SizedBox(width: 600, child: SingleChildScrollView(child: _ClipDetails(plan: data.plan,
        clip: clip, english: data.graph.language == 'en', behaviorIds: data.graph.behaviors.map((b) => b.behaviorId).toList(),
        videoControls: Wrap(spacing: 8, children: [
          OutlinedButton(onPressed: () {
            Navigator.pop(dialogContext);
            _selectVideo(data.plan.planId, clip.id);
          }, child: const Text('Yalnız bu klibe video ekle')),
          OutlinedButton(key: ValueKey('missing-reusable-video:${clip.id}'), onPressed: () {
            Navigator.pop(dialogContext);
            _selectVideo(data.plan.planId, clip.id, reusable: true);
          }, child: const Text('Kategori onayıyla kataloğa da ekle')),
        ]),
      ))),
      actions: [TextButton(onPressed: () => Navigator.pop(dialogContext), child: const Text('Kapat'))],
    ));
  }

  Widget _catalogView(LoadedClipPlan data) {
    final missing = data.plan.clips.where((clip) => _bindings[clip.id] == null || _videoExists[clip.id] != true).toList();
    String label(PlannedClip clip) => data.graph.scenes.firstWhere((scene) => scene.id == clip.sceneId).title ?? clip.sceneId;
    return SingleChildScrollView(
      padding: const EdgeInsets.fromLTRB(16, 14, 16, 28),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Text(
          data.graph.title,
          style: AppTheme.display(
            fontSize: 22,
            color: AppColors.ink,
            fontWeight: FontWeight.w600,
            letterSpacing: -0.35,
            height: 1.2,
          ),
        ),
        const SizedBox(height: 8),
        const Text(
          'Ortak başlangıcı izleyin, ardından bir devam seçin. Seçtiğiniz dal son videoya kadar ilerler.',
          style: TextStyle(fontSize: 13.5, color: AppColors.inkSecondary, height: 1.48),
        ),
        const SizedBox(height: 12),
        const AppNoticeBanner(
          icon: Icons.info_outline_rounded,
          text: 'Kayıtlı sentetik kliplerdir; içerik ve süreklilik ayrıca incelenmelidir.',
        ),
        const SizedBox(height: 14),
        Card(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Row(
                  children: [
                    Icon(
                      missing.isEmpty ? Icons.check_circle_outline_rounded : Icons.video_library_outlined,
                      size: 18,
                      color: missing.isEmpty ? AppColors.forestDeep : AppColors.amber,
                    ),
                    const SizedBox(width: 8),
                    Expanded(
                      child: Text(
                        '${data.plan.clips.length - missing.length}/${data.plan.clips.length} kayıtlı video hazır',
                        style: const TextStyle(fontSize: 14, fontWeight: FontWeight.w700, color: AppColors.ink),
                      ),
                    ),
                  ],
                ),
                if (_matchReport case final report?) ...[
                  const SizedBox(height: 6),
                  Text(
                    '${report.matched} video eşlendi · ${report.preserved} kayıt korundu · ${report.issues.length} eşleme sorunu',
                    key: const ValueKey('catalog-match-summary'),
                    style: const TextStyle(fontSize: 12.5, color: AppColors.inkMuted),
                  ),
                  for (final entry in report.issues.entries)
                    Padding(
                      padding: const EdgeInsets.only(top: 4),
                      child: Text(
                        '${label(data.plan.clips.firstWhere((clip) => clip.id == entry.key))}: ${entry.value}',
                        key: ValueKey('catalog-match-issue:${entry.key}'),
                        style: const TextStyle(fontSize: 12, color: AppColors.rose),
                      ),
                    ),
                ],
                if (_matchError != null) ...[
                  const SizedBox(height: 6),
                  Text(_matchError!, key: const ValueKey('catalog-match-error'), style: const TextStyle(color: AppColors.rose, fontSize: 12.5)),
                ],
                if (_bindingError != null) ...[
                  const SizedBox(height: 6),
                  Text(_bindingError!, style: const TextStyle(color: AppColors.rose, fontSize: 12.5)),
                ],
                if (_matchingVideos) ...[
                  const SizedBox(height: 10),
                  const LinearProgressIndicator(),
                ],
                const SizedBox(height: 14),
                FilledButton.icon(
                  key: const ValueKey('open-graph-playback'),
                  onPressed: !_bindingsReady || _matchingVideos || _busyClip != null || missing.isNotEmpty ? null : () {
                    Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => GraphPlaybackScreen(
                      graph: data.graph, plan: data.plan, videoStore: _videoStore,
                      createPlayer: widget.createPlaybackPlayer, title: data.graph.title,
                      showTechnicalDetails: false,
                      notice: 'Kayıtlı sentetik senaryo; davranış analizi veya klinik değerlendirme değildir.',
                    )));
                  },
                  icon: const Icon(Icons.play_arrow_rounded),
                  label: const Text('Senaryoyu oynat'),
                ),
                const SizedBox(height: 10),
                OutlinedButton.icon(
                  key: const ValueKey('match-catalog-videos'),
                  onPressed: !_bindingsReady || _matchingVideos || _busyClip != null ? null : () => _matchVideos(data),
                  icon: const Icon(Icons.video_library_outlined),
                  label: const Text('Kayıtlı videoları otomatik eşle'),
                ),
                if (!_bindingsReady) ...[
                  const SizedBox(height: 10),
                  OutlinedButton(
                    onPressed: () {
                      final loading = _load(); setState(() { _loading = loading; });
                    },
                    child: const Text('Video eşlemelerini yeniden yükle'),
                  ),
                ],
              ],
            ),
          ),
        ),
        const SizedBox(height: 12),
        Card(
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 4),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                if (_bindingsReady && missing.isNotEmpty) ...[
                  ExpansionTile(
                    key: const ValueKey('plan-missing-video-bindings'),
                    initiallyExpanded: true,
                    tilePadding: EdgeInsets.zero,
                    expandedCrossAxisAlignment: CrossAxisAlignment.stretch,
                    shape: const Border(),
                    collapsedShape: const Border(),
                    title: const Text('Eksik veya bulunamayan videolar', style: TextStyle(fontSize: 14, fontWeight: FontWeight.w600)),
                    children: [for (final clip in missing) ListTile(
                      key: ValueKey('clip-missing-mapping:${clip.id}'),
                      contentPadding: EdgeInsets.zero,
                      trailing: const Icon(Icons.description_outlined),
                      onTap: () => _showMissingClip(data, clip),
                      title: Text(label(clip)),
                      subtitle: const Text('Aşağıdaki video listesinden dosyayı seçebilir veya eşlemeyi yeniden deneyebilirsiniz.'),
                    )],
                  ),
                  const Divider(height: 1),
                ],
                ExpansionTile(
                  tilePadding: EdgeInsets.zero,
                  expandedCrossAxisAlignment: CrossAxisAlignment.stretch,
                  shape: const Border(),
                  collapsedShape: const Border(),
                  title: const Text('Bağlı videoları gözden geçir', style: TextStyle(fontSize: 14, fontWeight: FontWeight.w600)),
                  children: [
                    for (final clip in data.plan.clips) Padding(
                      padding: const EdgeInsets.only(bottom: 12),
                      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                        Text(label(clip), style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 13.5, color: AppColors.ink)),
                        const SizedBox(height: 4),
                        _videoControls(data.plan.planId, clip.id),
                      ]),
                    ),
                  ],
                ),
                const Divider(height: 1),
                ExpansionTile(
                  tilePadding: EdgeInsets.zero,
                  expandedCrossAxisAlignment: CrossAxisAlignment.stretch,
                  shape: const Border(),
                  collapsedShape: const Border(),
                  title: const Text('Eşleme hakkında', style: TextStyle(fontSize: 14, fontWeight: FontWeight.w600)),
                  children: [
                    Padding(
                      padding: const EdgeInsets.only(bottom: 12),
                      child: Text(data.plan.authoringNote, style: const TextStyle(fontSize: 13, color: AppColors.inkSecondary, height: 1.48)),
                    ),
                  ],
                ),
              ],
            ),
          ),
        ),
      ]),
    );
  }
}

const _navy = AppColors.ink;

class _ClipDetails extends StatelessWidget {
  const _ClipDetails({required this.plan, required this.clip, required this.videoControls, required this.behaviorIds, this.english = false});
  final ScenarioClipPlan plan;
  final PlannedClip clip;
  final Widget videoControls;
  final List<String> behaviorIds;
  final bool english;

  Widget _field(String title, String value) => Padding(
    padding: const EdgeInsets.only(top: 12),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(title, style: const TextStyle(fontWeight: FontWeight.bold)),
        SelectableText(value),
      ],
    ),
  );

  @override
  Widget build(BuildContext context) => Container(
    key: ValueKey('production-clip:${clip.id}'),
    width: double.infinity,
    padding: const EdgeInsets.all(16),
    margin: const EdgeInsets.only(bottom: 8),
    color: Colors.white,
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text('${clip.orderInScene}. klip · Hedef süre: ${clip.targetDurationS} sn',
            style: const TextStyle(fontWeight: FontWeight.bold, color: _navy)),
        SelectableText(clip.id),
        Text('Bu klibin sahnesindeki davranışlar: ${behaviorIds.join(', ')}'),
        _field('Planlanan eylem', clip.plannedAction),
        _field('Başlangıç durumu', clip.initialState),
        _field('Bitiş durumu', clip.finalState),
        videoControls,
        _field('Birleşik video üretim promptu — görüntü ve ses', plan.combinedPromptFor(clip, english: english)),
        OutlinedButton.icon(key:ValueKey('copy-clip-combined:${clip.id}'),
          onPressed:clip.voiceoverInstructions == null ? null : () async {
            try {
              await Clipboard.setData(ClipboardData(text:plan.combinedPromptFor(clip, english: english)));
              if(context.mounted) ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content:Text('Birleşik video promptu kopyalandı.')));
            } catch (_) {
              if(context.mounted) ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content:Text('Birleşik prompt kopyalanamadı. Tekrar deneyin.')));
            }
          },icon:const Icon(Icons.copy),label:const Text('Birleşik video promptunu kopyala')),
        if(clip.voiceoverInstructions == null)
          const Text('Birleşik prompt hazır değil: ayrı ses yönergesi eksik.'),
        _field('Videonun ayrı görüntü yönergesi — durağan görsel için değildir', plan.visualPromptFor(clip)),
        if (clip.voiceoverInstructions != null)
          _field('Ayrı seslendirme yönergeleri', clip.voiceoverInstructions!),
        if (clip.voiceoverInstructions == null)
          const Text('Bu eski kayıtta ayrı seslendirme yönergesi yok.'),
        if (clip.voiceoverInstructions != null)
          OutlinedButton.icon(key: ValueKey('copy-clip-voiceover:${clip.id}'),
            onPressed: () async {
              try {
                await Clipboard.setData(ClipboardData(text: clip.voiceoverInstructions!));
                if (context.mounted) {
                  ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Seslendirme yönergesi kopyalandı.')));
                }
              } catch (_) {
                if (context.mounted) {
                  ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Seslendirme yönergesi kopyalanamadı. Tekrar deneyin.')));
                }
              }
            }, icon: const Icon(Icons.copy), label: const Text('Seslendirme yönergesini kopyala')),
        const SizedBox(height: 8),
        OutlinedButton.icon(
          key: ValueKey('copy-clip-prompt:${clip.id}'),
          onPressed: () async {
            try {
              await Clipboard.setData(ClipboardData(text: plan.visualPromptFor(clip)));
              if (context.mounted) {
                ScaffoldMessenger.of(context).showSnackBar(
                  const SnackBar(content: Text('Üretim promptu kopyalandı.')),
                );
              }
            } catch (_) {
              if (context.mounted) {
                ScaffoldMessenger.of(context).showSnackBar(
                  const SnackBar(content: Text('Prompt kopyalanamadı. Tekrar deneyin.')),
                );
              }
            }
          },
          icon: const Icon(Icons.copy),
          label: const Text('Video görüntü yönergesini kopyala'),
        ),
      ],
    ),
  );
}

typedef _Section = ({String title, List<ScenarioScene> scenes});
typedef _PathDuration = ({String label, double seconds});

int? _productionTarget(Map<String, dynamic>? sourceContext) {
  final request = sourceContext?['request'];
  if (request is! Map) return null;
  final production = request['production'];
  if (production is! Map) return null;
  final target = production['targetDurationS'];
  return target is int && target > 0 ? target : null;
}

int _productionClipLimit(Map<String, dynamic>? sourceContext, ScenarioClipPlan plan) {
  final fallback = plan.profileMaxClipDurationS;
  final request = sourceContext?['request'];
  if (request is! Map) return fallback;
  final production = request['production'];
  if (production is! Map) return fallback;
  final profile = production['clipProfile'];
  final profileCap = profile == ScenarioProductionSettings.segment45sClipProfile ? 45 : 8;
  final limit = production['maxClipDurationS'];
  return limit is int && limit > 0 && limit <= profileCap ? limit : profileCap;
}

List<_PathDuration> _pathDurations(ScenarioGraph graph, ScenarioClipPlan plan) {
  final outgoing = <String, List<ScenarioTransition>>{
    for (final scene in graph.scenes)
      scene.id: graph.transitions.where((edge) => edge.fromSceneId == scene.id).toList(),
  };
  final paths = <_PathDuration>[];
  var cycle = false;
  var tooMany = false;

  void visit(String sceneId, Set<String> ancestors, List<String> branchLabels, double seconds) {
    if (cycle || tooMany) return;
    if (ancestors.contains(sceneId)) {
      cycle = true;
      return;
    }
    final nextAncestors = {...ancestors, sceneId};
    final sceneDuration = plan.clipsForScene(sceneId).fold<double>(
      0,
      (total, clip) => total + clip.targetDurationS,
    );
    final nextSeconds = seconds + sceneDuration;
    if (graph.endSceneIds.contains(sceneId)) {
      if (paths.length == 100) {
        tooMany = true;
        return;
      }
      paths.add((
        label: branchLabels.isEmpty ? 'Tek doğrusal yol' : branchLabels.join(' → '),
        seconds: nextSeconds,
      ));
      return;
    }
    final edges = outgoing[sceneId] ?? const <ScenarioTransition>[];
    if (edges.isEmpty) {
      cycle = true; // Yapısal olarak terminal olmayan ve bitişe ulaşmayan yol.
      return;
    }
    for (final edge in edges) {
      final label = edge.label?.trim().isNotEmpty == true ? edge.label!.trim() : edge.description;
      visit(edge.toSceneId, nextAncestors,
        edges.length > 1 ? [...branchLabels, label] : branchLabels, nextSeconds);
    }
  }

  visit(graph.startSceneId, const <String>{}, const <String>[], 0);
  if (cycle) throw const FormatException('Döngü veya tamamlanmayan yol nedeniyle tek bir sonlu süre hesaplanamıyor.');
  if (tooMany) throw const FormatException('Yol sayısı özet sınırını aşıyor; süreler ayrı ayrı gösterilemiyor.');
  if (paths.isEmpty) throw const FormatException('Başlangıçtan bir bitişe giden süre hesaplanamadı.');
  return paths;
}

String _formatPlanSeconds(double value) =>
    value == value.roundToDouble() ? value.toStringAsFixed(0) : value.toStringAsFixed(1);

String _formatPlanDifference(double value) => value > 0
    ? '+${_formatPlanSeconds(value)}'
    : value < 0 ? '−${_formatPlanSeconds(value.abs())}' : '0';

Widget _buildPathDurationSummary(ScenarioGraph graph, ScenarioClipPlan plan, int? target) {
  late final List<_PathDuration> paths;
  try {
    paths = _pathDurations(graph, plan);
  } on FormatException catch (error) {
    return Text(error.message, key: const ValueKey('clip-plan-path-duration-error'));
  }
  return ExpansionTile(
    key: const ValueKey('clip-plan-path-durations'),
    initiallyExpanded: paths.length == 1,
    title: Text(paths.length == 1 ? 'Tek yolun planlanan süresi' : 'Her alternatif yolun planlanan süresi'),
    subtitle: Text(paths.length == 1 ? 'Tek yol' : '${paths.length} ayrı yol; süreler birleştirilmez'),
    children: [
      for (var index = 0; index < paths.length; index++)
        ListTile(
          key: ValueKey('clip-plan-path-duration:$index'),
          title: Text(paths[index].label),
          subtitle: Text(target == null
              ? 'Planlanan yol toplamı: ${_formatPlanSeconds(paths[index].seconds)} sn; video ölçümü değildir.'
              : 'Planlanan yol toplamı: ${_formatPlanSeconds(paths[index].seconds)} sn · hedef $target sn · '
                  'fark ${_formatPlanDifference(paths[index].seconds - target)} sn; video ölçümü değildir.'),
        ),
    ],
  );
}

/// İlk ayrımın ortak sahneleri bir kez, ayrı devamları kendi başlıklarında.
/// Dal seçmez; verilen grafın mevcut bağlantılarını görselleştirir.
List<_Section> _sections(ScenarioGraph graph) {
  final outgoing = {
    for (final scene in graph.scenes)
      scene.id: graph.transitions.where((edge) => edge.fromSceneId == scene.id).toList(),
  };
  final forks = graph.scenes.where((scene) => outgoing[scene.id]!.length > 1).toList();
  if (forks.isEmpty) return [(title: 'Ortak sahneler', scenes: graph.scenes)];
  final branches = outgoing[forks.first.id]!;
  Set<String> reachable(String start) {
    final seen = <String>{};
    final pending = [start];
    while (pending.isNotEmpty) {
      final id = pending.removeLast();
      if (seen.add(id)) pending.addAll(outgoing[id]!.map((edge) => edge.toSceneId));
    }
    return seen;
  }
  final paths = [for (final branch in branches) reachable(branch.toSceneId)];
  int count(String id) => paths.where((path) => path.contains(id)).length;
  return [
    (title: branches.length == 2 ? 'Ortak sahneler · iki dal için tek kez'
        : 'Ortak sahneler · ${branches.length} dal için tek kez',
     scenes: graph.scenes.where((scene) => count(scene.id) != 1).toList()),
    for (var i = 0; i < branches.length; i++)
      (title: 'Alternatif: ${branches[i].label ?? branches[i].description}',
       scenes: graph.scenes.where((scene) => count(scene.id) == 1 && paths[i].contains(scene.id)).toList()),
  ];
}

/// Metinlerin tamamı ve sıraları korunur; görsel prompt/seslendirme karıştırılmaz.
String planPromptText(ScenarioGraph graph, ScenarioClipPlan plan) {
  plan.validateAgainst(graph);
  return [
    'Plan: ${plan.planId} / ${graph.language == 'en' ? 'Scenario' : 'Senaryo'}: ${plan.scenarioId}',
    plan.authoringNote,
    graph.language == 'en'
      ? 'First clip: image-to-video. Every later clip extends the latest accepted video by eight new seconds. Inspect and accept each result before continuing. Planned durations are not measured footage.'
      : 'Her klip ayrı video üretim işidir. Alternatif yolları aynı izleme içinde birleştirmeyin.',
    for (final scene in graph.scenes)
      for (final clip in plan.clipsForScene(scene.id))
        '${graph.language == 'en' ? 'Scene' : 'Sahne'}: ${scene.id} / ${graph.language == 'en' ? 'Behaviours' : 'Davranışlar'}: ${graph.behaviorIdsFor(scene).join(', ')} / ${graph.language == 'en' ? 'Clip' : 'Klip'}: ${clip.id} / ${graph.language == 'en' ? 'Order' : 'Sıra'}: ${clip.orderInScene} / ${graph.language == 'en' ? 'Target duration' : 'Hedef süre'}: ${clip.targetDurationS} s\n'
        '${graph.language == 'en' ? 'Combined video prompt' : 'Birleşik video üretim promptu'}:\n${plan.combinedPromptFor(clip, english: graph.language == 'en')}',
  ].join('\n\n');
}

String? _responseTimingWarning(ScenarioClipPlan plan, ScenarioGraph graph) {
  try { plan.validateResponseTiming(graph); return null; }
  on FormatException catch (error) { return 'Tepki zaman cizelgesi onaylanmadi: ${error.message}'; }
}
