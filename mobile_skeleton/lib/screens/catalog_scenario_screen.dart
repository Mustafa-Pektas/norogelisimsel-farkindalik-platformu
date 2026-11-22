import 'dart:io';

import 'package:flutter/material.dart';

import '../services/catalog_scenario_service.dart';
import '../services/clip_video_store.dart';
import '../services/graph_playback_controller.dart';
import 'clip_production_plan_screen.dart';

class CatalogScenarioScreen extends StatefulWidget {
  const CatalogScenarioScreen({
    super.key,
    this.videoStore,
    this.createPlaybackPlayer,
  });
  final ClipVideoStore? videoStore;
  final GraphClipPlayer Function(File)? createPlaybackPlayer;

  @override
  State<CatalogScenarioScreen> createState() => _CatalogScenarioScreenState();
}

class _CatalogScenarioScreenState extends State<CatalogScenarioScreen> {
  AssetBundle? _bundle;
  late Future<CatalogScenario> _loading;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final bundle = DefaultAssetBundle.of(context);
    if (_bundle != bundle) {
      _bundle = bundle;
      _loading = const CatalogScenarioService().load(bundle);
    }
  }

  @override
  Widget build(BuildContext context) => FutureBuilder<CatalogScenario>(
    future: _loading,
    builder: (context, snapshot) {
      if (snapshot.hasData) {
        final data = snapshot.data!;
        return ClipProductionPlanScreen(
          providedPlan: (graph: data.graph, plan: data.plan),
          sourceContext: data.sourceContext,
          videoStore: widget.videoStore,
          createPlaybackPlayer: widget.createPlaybackPlayer,
          catalogScenario: true,
        );
      }
      return Scaffold(
        appBar: AppBar(title: const Text('Kayıtlı D01 senaryosu')),
        body: Center(
          child: snapshot.hasError
              ? Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    const Text(
                      'Kayıtlı senaryo açılamadı. Kaynak dosyalarını kontrol edin.',
                    ),
                    OutlinedButton(
                      onPressed: () => setState(() {
                        _loading = const CatalogScenarioService().load(
                          _bundle!,
                        );
                      }),
                      child: const Text('Tekrar dene'),
                    ),
                  ],
                )
              : const CircularProgressIndicator(),
        ),
      );
    },
  );
}
