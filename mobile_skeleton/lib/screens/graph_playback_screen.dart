import 'dart:async';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:video_player/video_player.dart';

import '../models/scenario_clip_plan.dart';
import '../models/scenario_graph.dart';
import '../services/clip_video_store.dart';
import '../services/graph_playback_controller.dart';
import '../theme/app_theme.dart';
import '../widgets/app_ui_kit.dart';

class _NativeClipPlayer extends GraphClipPlayer {
  _NativeClipPlayer(File file) : _controller = VideoPlayerController.file(
    file,
    // Paket kendi lifecycle gözlemcisiyle geri dönüşte otomatik play yapmasın.
    // Arka plana geçişi ekran gözlemler ve controller.suspend ile duraklatır.
    videoPlayerOptions: VideoPlayerOptions(allowBackgroundPlayback: true),
  ) {
    _controller.addListener(_changed);
  }

  final VideoPlayerController _controller;
  Future<void>? _closing;
  void _changed() => notifyListeners();
  @override
  bool get completed => _controller.value.isCompleted;
  @override
  String? get error => _controller.value.errorDescription;
  @override
  Future<void> open() => _controller.initialize();
  @override
  Future<void> play() => _controller.play();
  @override
  Future<void> pause() => _controller.pause();
  @override
  Future<void> close() => _closing ??= _close();
  Future<void> _close() async {
    _controller.removeListener(_changed);
    super.dispose();
    // Native dispose oynatmayı durdurup zamanlayıcı ve aboneliği de kapatır.
    await _controller.dispose();
  }

  @override
  Widget buildView() => AspectRatio(
    aspectRatio: _controller.value.aspectRatio,
    child: VideoPlayer(_controller),
  );
}

class GraphPlaybackScreen extends StatefulWidget {
  const GraphPlaybackScreen({
    super.key,
    required this.graph,
    required this.plan,
    required this.videoStore,
    this.createPlayer,
    this.prepareNextClip = true,
    this.title = 'Grafı dene',
    this.notice = 'Geliştirici denemesi; video içeriği ve sürekliliği doğrulanmadı',
    this.showTechnicalDetails = true,
  });

  final ScenarioGraph graph;
  final ScenarioClipPlan plan;
  final ClipVideoStore videoStore;
  final GraphClipPlayer Function(File)? createPlayer;
  final bool prepareNextClip;
  final String title;
  final String notice;
  final bool showTechnicalDetails;

  @override
  State<GraphPlaybackScreen> createState() => _GraphPlaybackScreenState();
}

class _GraphPlaybackScreenState extends State<GraphPlaybackScreen>
    with WidgetsBindingObserver {
  late final GraphPlaybackController _flow;

  @override
  void initState() {
    super.initState();
    _flow = GraphPlaybackController(
      graph: widget.graph,
      plan: widget.plan,
      videoStore: widget.videoStore,
      createPlayer: widget.createPlayer ?? _NativeClipPlayer.new,
      prepareNextClip: widget.prepareNextClip,
    )..addListener(_changed);
    WidgetsBinding.instance.addObserver(this);
    final lifecycle = WidgetsBinding.instance.lifecycleState;
    if (lifecycle != null && lifecycle != AppLifecycleState.resumed) {
      unawaited(_flow.suspend());
    }
  }

  void _changed() { if (mounted) setState(() {}); }

  String _choiceLabel(ScenarioTransition transition) {
    final label = transition.label;
    if (label != null && label.trim().isNotEmpty) {
      return label;
    }
    final target = widget.graph.scenes.firstWhere(
      (scene) => scene.id == transition.toSceneId,
    );
    final title = target.title;
    if (title != null && title.trim().isNotEmpty) {
      return title;
    }
    return transition.description;
  }

  Widget _choice(int index, ScenarioTransition transition) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      OutlinedButton(
        key: ValueKey('graph-playback-choice:$index'),
        onPressed: () => _flow.choose(index),
        style: OutlinedButton.styleFrom(
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
          minimumSize: const Size(0, 48),
        ),
        child: Text(_choiceLabel(transition),
            softWrap: true, textAlign: TextAlign.center),
      ),
      ExpansionTile(
        key: ValueKey('graph-playback-choice-details:${transition.fromSceneId}:$index'),
        title: const Text('Geçiş ayrıntıları'),
        expandedCrossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 0, 16, 12),
            child: SelectableText(transition.description,
                key: ValueKey('graph-playback-choice-description:$index')),
          ),
        ],
      ),
      const SizedBox(height: 8),
    ],
  );

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) {
      _flow.resume();
    } else {
      unawaited(_flow.suspend());
    }
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _flow.removeListener(_changed);
    _flow.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final phase = _flow.phase;
    final playing = phase == GraphPlaybackPhase.playing;
    final canControl = !_flow.controlsBusy &&
        (playing || phase == GraphPlaybackPhase.paused);
    final scene = widget.graph.scenes.firstWhere((scene) => scene.id == _flow.sceneId);
    return PopScope<void>(
      onPopInvokedWithResult: (didPop, result) {
        if (didPop) {
          // Çıkış animasyonu sürerken yükleme bitse bile artık oynatma yapma.
          unawaited(_flow.close().catchError((Object _) {
            debugPrint('Graf denemesi kapatılırken hata oluştu.');
          }));
        }
      },
      child: Scaffold(
        backgroundColor: AppColors.canvas,
        appBar: AppBar(
          title: Text(widget.title),
        ),
        body: SafeArea(
          child: SingleChildScrollView(
            padding: const EdgeInsets.fromLTRB(16, 14, 16, 28),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                AppNoticeBanner(
                  icon: Icons.info_outline_rounded,
                  text: widget.notice,
                ),
                const SizedBox(height: 14),
                Card(
                  child: Padding(
                    padding: const EdgeInsets.all(16),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        if (widget.showTechnicalDetails) ...[
                          Text(
                            scene.title ?? scene.id,
                            style: AppTheme.display(
                              fontSize: 19,
                              color: AppColors.ink,
                              fontWeight: FontWeight.w600,
                              letterSpacing: -0.25,
                            ),
                          ),
                          const SizedBox(height: 4),
                        ],
                        Text(
                          widget.showTechnicalDetails
                              ? 'Sahne: ${_flow.sceneId} · Klip: ${_flow.clip.id}'
                              : scene.title ?? scene.id,
                          key: const ValueKey('graph-playback-current'),
                          style: widget.showTechnicalDetails
                              ? const TextStyle(fontSize: 12.5, color: AppColors.inkMuted)
                              : AppTheme.display(
                                  fontSize: 19,
                                  color: AppColors.ink,
                                  fontWeight: FontWeight.w600,
                                  letterSpacing: -0.25,
                                ),
                        ),
                        const SizedBox(height: 14),
                        if (phase == GraphPlaybackPhase.loading) ...[
                          const Padding(
                            padding: EdgeInsets.symmetric(vertical: 16),
                            child: Column(
                              children: [
                                CircularProgressIndicator(),
                                SizedBox(height: 10),
                                Text('Video yükleniyor…', style: TextStyle(fontSize: 13, color: AppColors.inkMuted)),
                              ],
                            ),
                          ),
                        ],
                        if ((playing || phase == GraphPlaybackPhase.paused) && _flow.player != null)
                          ClipRRect(
                            borderRadius: BorderRadius.circular(14),
                            child: _flow.player!.buildView(),
                          ),
                        if (phase == GraphPlaybackPhase.error)
                          Text(
                            _flow.error!,
                            key: const ValueKey('graph-playback-error'),
                            style: const TextStyle(color: AppColors.rose, fontSize: 13),
                          ),
                        if (phase == GraphPlaybackPhase.completed)
                          const AppNoticeBanner(
                            key: ValueKey('graph-playback-completed'),
                            icon: Icons.check_circle_outline_rounded,
                            accentColor: AppColors.forestDeep,
                            backgroundColor: AppColors.tealSoft,
                            text: 'Senaryo tamamlandı',
                          ),
                        if (phase == GraphPlaybackPhase.choosing) ...[
                          const Text(
                            'Bir devam seçin:',
                            style: TextStyle(fontSize: 14, fontWeight: FontWeight.w700, color: AppColors.ink),
                          ),
                          const SizedBox(height: 10),
                          for (var i = 0; i < _flow.choices.length; i++)
                            _choice(i, _flow.choices[i]),
                        ],
                        const SizedBox(height: 14),
                        Wrap(
                          spacing: 10,
                          runSpacing: 10,
                          children: [
                            if (phase == GraphPlaybackPhase.ready)
                              FilledButton.icon(
                                key: const ValueKey('graph-playback-start'),
                                onPressed: () => _flow.start(),
                                icon: const Icon(Icons.play_arrow_rounded, size: 18),
                                label: const Text('Başlat'),
                              ),
                            if (playing || phase == GraphPlaybackPhase.paused)
                              FilledButton.icon(
                                key: const ValueKey('graph-playback-toggle'),
                                onPressed: canControl ? () => _flow.togglePlayback() : null,
                                icon: Icon(playing ? Icons.pause_rounded : Icons.play_arrow_rounded, size: 18),
                                label: Text(playing ? 'Duraklat' : 'Devam et'),
                              ),
                            if (_flow.canReplayCompletedPath)
                              FilledButton.icon(
                                key: const ValueKey('graph-playback-replay-path'),
                                onPressed: () => _flow.replayCompletedPath(),
                                icon: const Icon(Icons.replay_rounded, size: 18),
                                label: const Text('Seçtiğim yolu tekrar oynat'),
                              ),
                            OutlinedButton.icon(
                              key: const ValueKey('graph-playback-restart'),
                              onPressed: phase == GraphPlaybackPhase.ready ||
                                  phase == GraphPlaybackPhase.loading || _flow.controlsBusy
                                  ? null : () => _flow.restart(),
                              icon: const Icon(Icons.replay_rounded, size: 18),
                              label: const Text('Yeniden seçimle baştan başlat'),
                            ),
                          ],
                        ),
                        if (phase == GraphPlaybackPhase.completed) ...[
                          const SizedBox(height: 10),
                          const Text(
                            'Aynı klipler sırayla yeniden oynatılır; yol yalnız bu ekran oturumunda tutulur.',
                            style: TextStyle(fontSize: 12, color: AppColors.inkMuted, height: 1.4),
                          ),
                        ],
                      ],
                    ),
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
