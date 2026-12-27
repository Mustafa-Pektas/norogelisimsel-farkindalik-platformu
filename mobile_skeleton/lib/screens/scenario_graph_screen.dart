import 'dart:math' as math;

import 'package:flutter/material.dart';

import '../models/scenario_graph.dart';
import '../theme/app_theme.dart';

/// Aktif izlenen yol, duran yan dallar ve adım adım ilerleme vurgusu.
class ScenarioGraphHighlight {
  const ScenarioGraphHighlight({
    required this.activeSceneIds,
    this.stoppedSceneIds = const {},
    this.completed = false,
    this.stepGroups,
    this.badgeText,
  });

  /// Videoda gerçekleşen / izlenen aktif yol üzerindeki düğüm kimlikleri.
  final Set<String> activeSceneIds;

  /// Gerçekleşmediği için dallanmayı durduran yan dal düğümleri.
  final Set<String> stoppedSceneIds;

  /// Tüm adımlar tamamlandığında aktif yol yeşil çerçeveyle vurgulanır.
  final bool completed;

  /// İsteğe bağlı adım adım görünürlük grupları (her adım bir sahne kimliği listesi).
  final List<List<String>>? stepGroups;

  /// Tüm adımlar tamamlandığında üstte gösterilen kısa durum etiketi.
  final String? badgeText;
}

class ScenarioGraphScreen extends StatefulWidget {
  const ScenarioGraphScreen({
    super.key,
    this.assetPath = d01AssetPath,
    this.graph,
    this.sourceLabel,
    this.highlight,
  });

  static const d01AssetPath = 'assets/scenarios/d01_scenario_graph.json';
  static const importedSourceLabel = 'Kullanıcının içe aktardığı taslak';
  final String assetPath;
  /// Verilirse asset okunmaz; kaynak etiketi yoksa kullanıcı taslağı gösterilir.
  final ScenarioGraph? graph;

  /// Yalnız dışarıdan verilen grafın kaynak açıklaması; köken doğrulaması değildir.
  final String? sourceLabel;

  /// Video senaryosu gibi akışlarda aktif yolu yeşil, duran dalları sönük vurgular.
  final ScenarioGraphHighlight? highlight;

  @override
  State<ScenarioGraphScreen> createState() => _ScenarioGraphScreenState();
}

class _ScenarioGraphScreenState extends State<ScenarioGraphScreen> {
  AssetBundle? _bundle;
  late Future<ScenarioGraph> _loading;

  Future<ScenarioGraph> _load() async {
    final graph = widget.graph;
    if (graph != null) {
      graph.validate();
      return graph;
    }
    return ScenarioGraph.fromJsonString(
      await _bundle!.loadString(widget.assetPath, cache: false),
    );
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
  void didUpdateWidget(covariant ScenarioGraphScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.assetPath != widget.assetPath || oldWidget.graph != widget.graph) {
      _loading = _load();
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    backgroundColor: Colors.white,
    appBar: AppBar(
      title: const Text('Senaryo Grafı'),
      backgroundColor: AppColors.ink,
      foregroundColor: Colors.white,
    ),
    body: SafeArea(
      child: FutureBuilder<ScenarioGraph>(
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
                    const Icon(Icons.error_outline, size: 36),
                    const SizedBox(height: 12),
                    const Text('Senaryo grafı açılamadı.'),
                    const SizedBox(height: 8),
                    Text(
                      error is FormatException
                          ? 'Örnek senaryo doğrulanamadı: ${error.message}'
                          : 'Örnek dosyası okunamadı. Uygulamayı yeniden '
                                'başlatıp tekrar deneyebilirsiniz.',
                      textAlign: TextAlign.center,
                    ),
                    const SizedBox(height: 16),
                    OutlinedButton.icon(
                      onPressed: () {
                        final loading = _load();
                        setState(() {
                          _loading = loading;
                        });
                      },
                      icon: const Icon(Icons.refresh),
                      label: const Text('Tekrar dene'),
                    ),
                  ],
                ),
              ),
            );
          }
          if (!snapshot.hasData) {
            return const Center(
              child: CircularProgressIndicator(
                semanticsLabel: 'Senaryo grafı yükleniyor',
              ),
            );
          }
          return _GraphView(
            graph: snapshot.data!,
            sourceLabel: widget.graph == null
                ? 'Elle hazırlanmış örnek'
                : widget.sourceLabel ?? ScenarioGraphScreen.importedSourceLabel,
            highlight: widget.highlight,
          );
        },
      ),
    ),
  );
}

const _navy = Color(0xFF142540);
const _background = Color(0xFFF3F5F8);
const _completedGreen = Color(0xFF059669);
const _completedGreenFill = Color(0xFFF0FDF4);
const _completedGreenPill = Color(0xFFDCFCE7);
const _completedGreenText = Color(0xFF065F46);
const _inProgressBlue = Color(0xFF1D4ED8);
const _inProgressBlueFill = Color(0xFFEFF6FF);
const _stoppedBorder = Color(0xFFD5DCE4);
const _stoppedFill = Color(0xFFF8FAFC);
const _stoppedText = Color(0xFF64748B);
const _bodyStyle = TextStyle(
  inherit: false,
  fontFamily: 'Roboto',
  letterSpacing: 0,
  fontSize: 13,
  height: 1.3,
  color: _navy,
);
const _headingStyle = TextStyle(
  inherit: false,
  fontFamily: 'Roboto',
  letterSpacing: 0,
  fontSize: 15,
  height: 1.2,
  color: _navy,
  fontWeight: FontWeight.bold,
);
const _edgeStyle = TextStyle(
  inherit: false,
  fontFamily: 'Roboto',
  letterSpacing: 0,
  fontSize: 12,
  height: 1.25,
  color: _navy,
);

String _title(ScenarioGraph graph, ScenarioScene scene) =>
    scene.title?.trim().isNotEmpty == true
    ? scene.title!
    : 'Sahne ${graph.scenes.indexOf(scene) + 1}';
String _summary(ScenarioScene scene) => scene.summary?.trim().isNotEmpty == true
    ? scene.summary!
    : scene.description;
String _label(ScenarioGraph graph, ScenarioTransition edge) =>
    edge.label?.trim().isNotEmpty == true
    ? edge.label!
    : _title(graph, graph.scenes.firstWhere((s) => s.id == edge.toSceneId));
String _role(ScenarioGraph graph, String id) => [
  if (id == graph.startSceneId) 'Başlangıç',
  if (graph.endSceneIds.contains(id)) 'Bitiş',
].join(' · ');

void _showScene(
  BuildContext context,
  ScenarioGraph graph,
  ScenarioScene scene,
) {
  final outgoing = graph.transitions.where((e) => e.fromSceneId == scene.id);
  showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    useSafeArea: true,
    showDragHandle: true,
    backgroundColor: Colors.white,
    builder: (context) => DraggableScrollableSheet(
      expand: false,
      initialChildSize: .65,
      minChildSize: .35,
      maxChildSize: .95,
      builder: (context, controller) => Column(
        key: const ValueKey('scene-details'),
        children: [
          Padding(
            padding: const EdgeInsets.only(left: 20, right: 8, bottom: 8),
            child: Row(
              children: [
                Expanded(
                  child: Text(
                    _title(graph, scene),
                    style: const TextStyle(
                      fontSize: 20,
                      fontWeight: FontWeight.bold,
                      color: _navy,
                    ),
                  ),
                ),
                IconButton(
                  tooltip: 'Ayrıntıları kapat',
                  onPressed: () => Navigator.of(context).pop(),
                  icon: const Icon(Icons.close),
                ),
              ],
            ),
          ),
          Expanded(
            child: ListView(
              key: const ValueKey('scene-details-scroll'),
              controller: controller,
              padding: const EdgeInsets.fromLTRB(20, 0, 20, 24),
              children: [
                if (_role(graph, scene.id).isNotEmpty)
                  Text(
                    _role(graph, scene.id),
                    style: const TextStyle(
                      fontWeight: FontWeight.w600,
                      color: _navy,
                    ),
                  ),
                const SizedBox(height: 12),
                Text(
                  scene.description,
                  key: const ValueKey('scene-full-description'),
                  style: const TextStyle(
                    fontSize: 16,
                    height: 1.5,
                    color: _navy,
                  ),
                ),
                const Divider(height: 32),
                const Text(
                  'Devam bağlantıları',
                  style: TextStyle(
                    fontSize: 17,
                    fontWeight: FontWeight.bold,
                    color: _navy,
                  ),
                ),
                const SizedBox(height: 8),
                if (outgoing.isEmpty)
                  const Text('Bu bir bitiş sahnesidir. Devam bağlantısı yok.'),
                for (final edge in outgoing)
                  Padding(
                    key: ValueKey(
                      'detail-transition:${graph.transitions.indexOf(edge)}',
                    ),
                    padding: const EdgeInsets.only(bottom: 16),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Row(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            const Icon(
                              Icons.arrow_forward,
                              size: 20,
                              color: _navy,
                            ),
                            const SizedBox(width: 8),
                            Expanded(
                              child: Text(
                                _title(
                                  graph,
                                  graph.scenes.firstWhere(
                                    (s) => s.id == edge.toSceneId,
                                  ),
                                ),
                                style: const TextStyle(
                                  fontWeight: FontWeight.w600,
                                  color: _navy,
                                ),
                              ),
                            ),
                          ],
                        ),
                        const SizedBox(height: 6),
                        Text(
                          edge.description,
                          style: const TextStyle(
                            fontSize: 16,
                            height: 1.5,
                            color: _navy,
                          ),
                        ),
                      ],
                    ),
                  ),
              ],
            ),
          ),
        ],
      ),
    ),
  );
}

class _GraphView extends StatefulWidget {
  const _GraphView({
    required this.graph,
    required this.sourceLabel,
    this.highlight,
  });
  final ScenarioGraph graph;
  final String sourceLabel;
  final ScenarioGraphHighlight? highlight;
  @override
  State<_GraphView> createState() => _GraphViewState();
}

class _GraphViewState extends State<_GraphView> {
  final _transform = TransformationController();
  Size? _lastCanvas;
  Size? _lastViewport;
  int _revealedSteps = 0;

  List<List<String>>? get _stepGroups => widget.highlight?.stepGroups;
  bool get _hasStepWalkthrough =>
      _stepGroups != null && _stepGroups!.length > 1;
  bool get _allStepsRevealed =>
      !_hasStepWalkthrough || _revealedSteps >= _stepGroups!.length;
  bool get _isCompletedGreen =>
      widget.highlight != null && widget.highlight!.completed && _allStepsRevealed;

  Set<String>? get _revealedSceneIds {
    if (!_hasStepWalkthrough || _allStepsRevealed) return null;
    final ids = <String>{};
    for (var i = 0; i < _revealedSteps && i < _stepGroups!.length; i++) {
      ids.addAll(_stepGroups![i]);
    }
    return ids;
  }

  @override
  void initState() {
    super.initState();
    _revealedSteps = _stepGroups?.length ?? 0;
  }

  @override
  void didUpdateWidget(covariant _GraphView oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.highlight != widget.highlight || oldWidget.graph != widget.graph) {
      _revealedSteps = _stepGroups?.length ?? 0;
    }
  }

  @override
  void dispose() {
    _transform.dispose();
    super.dispose();
  }

  void _fit(Size canvas, Size viewport) {
    final scale =
        (math.min(
                  viewport.width / canvas.width,
                  viewport.height / canvas.height,
                ) *
                .94)
            .clamp(.1, 1.0);
    _transform.value = Matrix4.diagonal3Values(scale, scale, 1)
      ..setTranslationRaw(
        (viewport.width - canvas.width * scale) / 2,
        (viewport.height - canvas.height * scale) / 2,
        0,
      );
  }

  void _zoom(double factor) {
    final viewport = _lastViewport;
    if (viewport == null) return;
    final center = viewport.center(Offset.zero);
    final point = _transform.toScene(center);
    final scale = (_transform.value.getMaxScaleOnAxis() * factor).clamp(
      .1,
      3.0,
    );
    _transform.value = Matrix4.diagonal3Values(scale, scale, 1)
      ..setTranslationRaw(
        center.dx - point.dx * scale,
        center.dy - point.dy * scale,
        0,
      );
  }

  @override
  Widget build(BuildContext context) {
    final graph = widget.graph;
    final highlight = widget.highlight;
    final revealedIds = _revealedSceneIds;
    final isCompletedGreen = _isCompletedGreen;
    final layout = _GraphLayout(graph, MediaQuery.textScalerOf(context));
    return LayoutBuilder(
      builder: (context, constraints) => Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          ConstrainedBox(
            // Uzun kaynak metni graf alanını tüketmesin; tamamı kaydırılabilir.
            constraints: BoxConstraints(maxHeight: constraints.maxHeight * .4),
            child: SingleChildScrollView(
              key: const ValueKey('scenario-graph-source-scroll'),
              child: Padding(
                padding: const EdgeInsets.fromLTRB(16, 10, 16, 2),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      widget.sourceLabel,
                      style: _bodyStyle.copyWith(fontWeight: FontWeight.w600),
                    ),
                    const SizedBox(height: 3),
                    Text(
                      'Davranışlar: ${graph.behaviors.map((ref) => ref.behaviorId).join(', ')} · Planlanan senaryo; gözlem değildir.',
                      key: const ValueKey('scenario-graph-behavior-summary'),
                      style: _edgeStyle,
                    ),
                    if (highlight != null) ...[
                      const SizedBox(height: 6),
                      Container(
                        key: ValueKey(
                          isCompletedGreen
                              ? 'scenario-graph-completed-badge'
                              : 'scenario-graph-progress-badge',
                        ),
                        padding: const EdgeInsets.symmetric(
                          horizontal: 10,
                          vertical: 5,
                        ),
                        decoration: BoxDecoration(
                          color: isCompletedGreen
                              ? _completedGreenPill
                              : _inProgressBlueFill,
                          borderRadius: BorderRadius.circular(999),
                          border: Border.all(
                            color: isCompletedGreen
                                ? _completedGreen
                                : _inProgressBlue,
                          ),
                        ),
                        child: Row(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            Icon(
                              isCompletedGreen
                                  ? Icons.check_circle_rounded
                                  : Icons.route_rounded,
                              size: 15,
                              color: isCompletedGreen
                                  ? _completedGreen
                                  : _inProgressBlue,
                            ),
                            const SizedBox(width: 6),
                            Flexible(
                              child: Text(
                                isCompletedGreen
                                    ? (highlight.badgeText ??
                                          'Tüm dallanmalar tamamlandı · İzlenen yol yeşil')
                                    : 'Adım adım ilerleme: $_revealedSteps / ${_stepGroups!.length} (bitince yeşil vurgulanır)',
                                style: _edgeStyle.copyWith(
                                  fontWeight: FontWeight.w600,
                                  color: isCompletedGreen
                                      ? _completedGreenText
                                      : _inProgressBlue,
                                ),
                              ),
                            ),
                          ],
                        ),
                      ),
                    ],
                  ],
                ),
              ),
            ),
          ),
          Wrap(
            alignment: WrapAlignment.center,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              IconButton(
                tooltip: 'Uzaklaştır',
                onPressed: () => _zoom(1 / 1.25),
                icon: const Icon(Icons.remove, color: _navy),
              ),
              IconButton(
                tooltip: 'Yakınlaştır',
                onPressed: () => _zoom(1.25),
                icon: const Icon(Icons.add, color: _navy),
              ),
              TextButton.icon(
                key: const ValueKey('show-all'),
                onPressed: () {
                  if (_lastViewport != null) _fit(layout.size, _lastViewport!);
                },
                icon: const Icon(Icons.fit_screen),
                label: const Text('Tümünü göster'),
                style: TextButton.styleFrom(foregroundColor: _navy),
              ),
              if (_hasStepWalkthrough && _allStepsRevealed)
                TextButton.icon(
                  key: const ValueKey('graph-step-replay'),
                  onPressed: () => setState(() => _revealedSteps = 1),
                  icon: const Icon(Icons.play_arrow_rounded),
                  label: const Text('Adım adım izle'),
                  style: TextButton.styleFrom(foregroundColor: _navy),
                ),
              if (_hasStepWalkthrough && !_allStepsRevealed) ...[
                FilledButton.tonalIcon(
                  key: const ValueKey('graph-step-next'),
                  onPressed: () => setState(() {
                    _revealedSteps =
                        (_revealedSteps + 1).clamp(1, _stepGroups!.length);
                  }),
                  icon: const Icon(Icons.navigate_next_rounded),
                  label: Text(
                    'Sonraki adım ($_revealedSteps/${_stepGroups!.length})',
                  ),
                ),
                TextButton(
                  key: const ValueKey('graph-step-complete'),
                  onPressed: () =>
                      setState(() => _revealedSteps = _stepGroups!.length),
                  child: const Text('Tamamla'),
                ),
              ],
            ],
          ),
          Expanded(
            child: LayoutBuilder(
              builder: (context, constraints) {
                final viewport = constraints.biggest;
                if (_lastCanvas != layout.size || _lastViewport != viewport) {
                  _lastCanvas = layout.size;
                  _lastViewport = viewport;
                  WidgetsBinding.instance.addPostFrameCallback((_) {
                    if (mounted) _fit(layout.size, viewport);
                  });
                }
                return ColoredBox(
                  color: _background,
                  child: InteractiveViewer(
                    key: const ValueKey('scenario-graph-viewer'),
                    transformationController: _transform,
                    constrained: false,
                    boundaryMargin: const EdgeInsets.all(160),
                    minScale: .1,
                    maxScale: 3,
                    child: SizedBox(
                      width: layout.size.width,
                      height: layout.size.height,
                      child: CustomPaint(
                        painter: _ConnectionsPainter(
                          layout,
                          graph: graph,
                          highlight: highlight,
                          revealedSceneIds: revealedIds,
                          completedGreen: isCompletedGreen,
                        ),
                        child: Stack(
                          children: [
                            for (final scene in graph.scenes)
                              Positioned.fromRect(
                                rect: layout.nodes[scene.id]!,
                                child: Builder(
                                  builder: (context) {
                                    final isRevealed =
                                        revealedIds == null ||
                                        revealedIds.contains(scene.id);
                                    final isActive =
                                        highlight?.activeSceneIds.contains(
                                          scene.id,
                                        ) ??
                                        false;
                                    final isStopped =
                                        highlight?.stoppedSceneIds.contains(
                                          scene.id,
                                        ) ??
                                        false;
                                    final Color cardColor;
                                    final Color borderColor;
                                    final double borderWidth;
                                    final Color textColor;
                                    if (highlight == null) {
                                      cardColor = Colors.white;
                                      borderColor = const Color(0xFFBAC4D0);
                                      borderWidth = 1;
                                      textColor = _navy;
                                    } else if (!isRevealed) {
                                      cardColor = _stoppedFill;
                                      borderColor = _stoppedBorder;
                                      borderWidth = 1;
                                      textColor = _stoppedText;
                                    } else if (isActive) {
                                      cardColor = isCompletedGreen
                                          ? _completedGreenFill
                                          : _inProgressBlueFill;
                                      borderColor = isCompletedGreen
                                          ? _completedGreen
                                          : _inProgressBlue;
                                      borderWidth = isCompletedGreen ? 2.5 : 2.0;
                                      textColor = _navy;
                                    } else if (isStopped) {
                                      cardColor = _stoppedFill;
                                      borderColor = _stoppedBorder;
                                      borderWidth = 1;
                                      textColor = _stoppedText;
                                    } else {
                                      cardColor = Colors.white;
                                      borderColor = const Color(0xFFBAC4D0);
                                      borderWidth = 1;
                                      textColor = _navy;
                                    }
                                    return Opacity(
                                      opacity: !isRevealed
                                          ? 0.22
                                          : (isStopped ? 0.72 : 1.0),
                                      child: Semantics(
                                        button: true,
                                        label:
                                            '${_title(graph, scene)}, ayrıntıları aç',
                                        child: Material(
                                          key: ValueKey('scene:${scene.id}'),
                                          color: cardColor,
                                          elevation: isActive && isRevealed ? 2 : 1,
                                          shape: RoundedRectangleBorder(
                                            borderRadius: BorderRadius.circular(12),
                                            side: BorderSide(
                                              color: borderColor,
                                              width: borderWidth,
                                            ),
                                          ),
                                          child: InkWell(
                                            borderRadius: BorderRadius.circular(12),
                                            onTap: () => _showScene(
                                              context,
                                              graph,
                                              scene,
                                            ),
                                            child: Padding(
                                              padding: const EdgeInsets.all(12),
                                              child: Column(
                                                crossAxisAlignment:
                                                    CrossAxisAlignment.start,
                                                children: [
                                                  Text(
                                                    _title(graph, scene),
                                                    maxLines: 2,
                                                    overflow:
                                                        TextOverflow.ellipsis,
                                                    style: _headingStyle.copyWith(
                                                      color: textColor,
                                                    ),
                                                  ),
                                                  const SizedBox(height: 6),
                                                  Text(
                                                    _summary(scene),
                                                    key: ValueKey(
                                                      'summary:${scene.id}',
                                                    ),
                                                    maxLines: 2,
                                                    overflow:
                                                        TextOverflow.ellipsis,
                                                    style: _bodyStyle.copyWith(
                                                      color: textColor,
                                                    ),
                                                  ),
                                                  if (_role(
                                                    graph,
                                                    scene.id,
                                                  ).isNotEmpty) ...[
                                                    const SizedBox(height: 6),
                                                    Row(
                                                      children: [
                                                        Icon(
                                                          isActive &&
                                                                  isCompletedGreen
                                                              ? Icons
                                                                    .check_circle_rounded
                                                              : isStopped
                                                              ? Icons
                                                                    .do_not_disturb_on_outlined
                                                              : scene.id ==
                                                                    graph
                                                                        .startSceneId
                                                              ? Icons
                                                                    .play_circle_outline
                                                              : Icons
                                                                    .outlined_flag,
                                                          size: 18,
                                                          color: isActive &&
                                                                  isCompletedGreen
                                                              ? _completedGreen
                                                              : textColor,
                                                        ),
                                                        const SizedBox(width: 4),
                                                        Expanded(
                                                          child: Text(
                                                            _role(
                                                              graph,
                                                              scene.id,
                                                            ),
                                                            maxLines: 1,
                                                            overflow:
                                                                TextOverflow
                                                                    .ellipsis,
                                                            style: _edgeStyle
                                                                .copyWith(
                                                                  color:
                                                                      textColor,
                                                                ),
                                                          ),
                                                        ),
                                                      ],
                                                    ),
                                                  ],
                                                ],
                                              ),
                                            ),
                                          ),
                                        ),
                                      ),
                                    );
                                  },
                                ),
                              ),
                            for (var i = 0; i < layout.edges.length; i++)
                              Positioned.fromRect(
                                rect: layout.edges[i].label,
                                child: Builder(
                                  builder: (context) {
                                    final edge = graph.transitions[i];
                                    final isRevealed =
                                        revealedIds == null ||
                                        (revealedIds.contains(edge.fromSceneId) &&
                                            revealedIds.contains(edge.toSceneId));
                                    final isActiveEdge =
                                        highlight != null &&
                                        highlight.activeSceneIds.contains(
                                          edge.fromSceneId,
                                        ) &&
                                        highlight.activeSceneIds.contains(
                                          edge.toSceneId,
                                        );
                                    final isStoppedEdge =
                                        highlight != null &&
                                        highlight.stoppedSceneIds.contains(
                                          edge.toSceneId,
                                        );
                                    return Opacity(
                                      opacity: !isRevealed
                                          ? 0.2
                                          : (isStoppedEdge ? 0.72 : 1.0),
                                      child: DecoratedBox(
                                        key: ValueKey('transition:$i'),
                                        decoration: BoxDecoration(
                                          color: isActiveEdge && isRevealed
                                              ? (isCompletedGreen
                                                    ? _completedGreenPill
                                                    : _inProgressBlueFill)
                                              : _background,
                                          borderRadius: BorderRadius.circular(6),
                                          border: isActiveEdge && isRevealed
                                              ? Border.all(
                                                  color: isCompletedGreen
                                                      ? _completedGreen
                                                      : _inProgressBlue,
                                                )
                                              : null,
                                        ),
                                        child: Padding(
                                          padding: const EdgeInsets.all(4),
                                          child: Text(
                                            _label(graph, edge),
                                            maxLines: 2,
                                            overflow: TextOverflow.ellipsis,
                                            textAlign: TextAlign.center,
                                            style: _edgeStyle.copyWith(
                                              fontWeight:
                                                  isActiveEdge && isRevealed
                                                  ? FontWeight.w600
                                                  : FontWeight.normal,
                                              color: isActiveEdge && isRevealed
                                                  ? (isCompletedGreen
                                                        ? _completedGreenText
                                                        : _inProgressBlue)
                                                  : (isStoppedEdge
                                                        ? _stoppedText
                                                        : _navy),
                                            ),
                                          ),
                                        ),
                                      ),
                                    );
                                  },
                                ),
                              ),
                          ],
                        ),
                      ),
                    ),
                  ),
                );
              },
            ),
          ),
        ],
      ),
    );
  }
}

class _GraphLayout {
  _GraphLayout(ScenarioGraph graph, TextScaler scaler) {
    const nodeWidth = 176.0;
    const horizontalGap = 24.0;
    const labelWidth = 170.0;
    double height(String text, TextStyle style, double width, {int? maxLines}) {
      final painter = TextPainter(
        text: TextSpan(text: text, style: style),
        textDirection: TextDirection.ltr,
        textScaler: scaler,
        maxLines: maxLines,
        ellipsis: maxLines == null ? null : '…',
      )..layout(maxWidth: width);
      return painter.height;
    }

    final depth = {graph.startSceneId: 0};
    final queue = [graph.startSceneId];
    final outgoing = <String, List<String>>{};
    for (final edge in graph.transitions) {
      outgoing.putIfAbsent(edge.fromSceneId, () => []).add(edge.toSceneId);
    }
    for (var i = 0; i < queue.length; i++) {
      for (final next in outgoing[queue[i]] ?? <String>[]) {
        if (!depth.containsKey(next)) {
          depth[next] = depth[queue[i]]! + 1;
          queue.add(next);
        }
      }
    }
    final layers = List.generate(
      depth.values.reduce(math.max) + 1,
      (_) => <ScenarioScene>[],
    );
    for (final scene in graph.scenes) {
      layers[depth[scene.id]!].add(scene);
    }
    final widths = [
      for (final layer in layers)
        layer.length * (nodeWidth + horizontalGap) - horizontalGap,
    ];
    final baseWidth = widths.reduce(math.max) + 32;
    final labelHeights = [
      for (final edge in graph.transitions)
        height(_label(graph, edge), _edgeStyle, labelWidth - 8, maxLines: 2) +
            8,
    ];
    final gap = (labelHeights.isEmpty ? 0 : labelHeights.reduce(math.max)) + 32;
    var y = 16.0;
    for (var layerIndex = 0; layerIndex < layers.length; layerIndex++) {
      final layer = layers[layerIndex];
      final rowHeight = layer
          .map(
            (scene) =>
                height(
                  _title(graph, scene),
                  _headingStyle,
                  nodeWidth - 24,
                  maxLines: 2,
                ) +
                height(
                  _summary(scene),
                  _bodyStyle,
                  nodeWidth - 24,
                  maxLines: 2,
                ) +
                30 +
                (_role(graph, scene.id).isEmpty
                    ? 0
                    : 6 +
                          math.max(
                            18,
                            height(
                              _role(graph, scene.id),
                              _edgeStyle,
                              nodeWidth - 46,
                              maxLines: 1,
                            ),
                          )),
          )
          .reduce(math.max);
      for (var i = 0; i < layer.length; i++) {
        nodes[layer[i].id] = Rect.fromLTWH(
          (baseWidth - widths[layerIndex]) / 2 +
              i * (nodeWidth + horizontalGap),
          y,
          nodeWidth,
          rowHeight,
        );
      }
      y += rowHeight + gap;
    }
    var sideLanes = 0;
    for (var i = 0; i < graph.transitions.length; i++) {
      final edge = graph.transitions[i];
      final from = nodes[edge.fromSceneId]!;
      final to = nodes[edge.toSceneId]!;
      final path = Path();
      late Rect label;
      late Offset tip;
      late Offset direction;
      if (to.top > from.bottom) {
        final split = from.bottom + 12;
        path.moveTo(from.center.dx, from.bottom);
        path.lineTo(from.center.dx, split);
        path.lineTo(to.center.dx, split);
        path.lineTo(to.center.dx, to.top);
        label = Rect.fromCenter(
          center: Offset(to.center.dx, (split + to.top) / 2),
          width: labelWidth,
          height: labelHeights[i],
        );
        tip = to.topCenter;
        direction = const Offset(0, 1);
      } else {
        // Geri bağlantılar/döngüler ayrı dış kanallara alınır.
        final lane =
            baseWidth + 30 + sideLanes++ * (labelWidth + 40) + labelWidth / 2;
        path.moveTo(from.right, from.center.dy);
        path.lineTo(lane, from.center.dy - 30);
        path.lineTo(lane, to.center.dy + 30);
        path.lineTo(to.right, to.center.dy);
        label = Rect.fromCenter(
          center: Offset(lane, (from.center.dy + to.center.dy) / 2),
          width: labelWidth,
          height: labelHeights[i],
        );
        tip = to.centerRight;
        direction = const Offset(-1, 0);
      }
      edges.add(_Edge(path, label, tip, direction));
    }
    size = Size(baseWidth + sideLanes * (labelWidth + 40), y - gap + 16);
  }
  final nodes = <String, Rect>{};
  final edges = <_Edge>[];
  late final Size size;
}

class _Edge {
  _Edge(this.path, this.label, this.tip, this.direction);
  final Path path;
  final Rect label;
  final Offset tip;
  final Offset direction;
}

class _ConnectionsPainter extends CustomPainter {
  _ConnectionsPainter(
    this.layout, {
    required this.graph,
    this.highlight,
    this.revealedSceneIds,
    this.completedGreen = false,
  });
  final _GraphLayout layout;
  final ScenarioGraph graph;
  final ScenarioGraphHighlight? highlight;
  final Set<String>? revealedSceneIds;
  final bool completedGreen;
  @override
  void paint(Canvas canvas, Size size) {
    for (var i = 0; i < layout.edges.length; i++) {
      final edge = layout.edges[i];
      final transition = graph.transitions[i];
      final isRevealed =
          revealedSceneIds == null ||
          (revealedSceneIds!.contains(transition.fromSceneId) &&
              revealedSceneIds!.contains(transition.toSceneId));
      final isActive =
          highlight != null &&
          highlight!.activeSceneIds.contains(transition.fromSceneId) &&
          highlight!.activeSceneIds.contains(transition.toSceneId);
      final isStopped =
          highlight != null &&
          highlight!.stoppedSceneIds.contains(transition.toSceneId);
      final Color strokeColor;
      final double strokeWidth;
      if (highlight == null) {
        strokeColor = const Color(0xFF596C82);
        strokeWidth = 2;
      } else if (!isRevealed) {
        strokeColor = _stoppedBorder.withValues(alpha: 0.45);
        strokeWidth = 1.5;
      } else if (isActive) {
        strokeColor = completedGreen ? _completedGreen : _inProgressBlue;
        strokeWidth = completedGreen ? 3.0 : 2.5;
      } else if (isStopped) {
        strokeColor = const Color(0xFFA0AEC0);
        strokeWidth = 1.5;
      } else {
        strokeColor = const Color(0xFF596C82);
        strokeWidth = 2;
      }
      final line = Paint()
        ..color = strokeColor
        ..strokeWidth = strokeWidth
        ..style = PaintingStyle.stroke;
      final fill = Paint()..color = strokeColor;
      canvas.drawPath(edge.path, line);
      final across = Offset(-edge.direction.dy, edge.direction.dx);
      final arrow = Path()..moveTo(edge.tip.dx, edge.tip.dy);
      final left = edge.tip - edge.direction * 8 + across * 4;
      final right = edge.tip - edge.direction * 8 - across * 4;
      arrow.lineTo(left.dx, left.dy);
      arrow.lineTo(right.dx, right.dy);
      arrow.close();
      canvas.drawPath(arrow, fill);
    }
  }

  @override
  bool shouldRepaint(covariant _ConnectionsPainter oldDelegate) =>
      oldDelegate.layout != layout ||
      oldDelegate.highlight != highlight ||
      oldDelegate.revealedSceneIds != revealedSceneIds ||
      oldDelegate.completedGreen != completedGreen;
}
