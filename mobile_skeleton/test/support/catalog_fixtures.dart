import 'dart:convert';
import 'dart:io';

import 'package:crypto/crypto.dart';
import 'package:flutter/services.dart';
import 'package:neuro_awareness_app/models/scenario_clip_plan.dart';
import 'package:neuro_awareness_app/models/scenario_graph.dart';
import 'package:neuro_awareness_app/models/scenario_input.dart';
import 'package:neuro_awareness_app/models/video_catalog.dart';
import 'package:neuro_awareness_app/services/scenario_graph_converter.dart';

/// Gerçek katalog metadata'sı; video baytları kontrollüdür, codec çalıştırılmaz.
class CatalogFixtureBundle extends CachingAssetBundle {
  CatalogFixtureBundle() {
    final json = jsonDecode(
      File(VideoCatalog.assetPath).readAsStringSync(),
    ) as Map<String, dynamic>;
    for (final category in json['categories'] as List) {
      for (final video in category['videos'] as List) {
        final path = video['assetPath'] as String;
        videos[path] = Uint8List.fromList(utf8.encode(path));
        video['sha256'] = sha256.convert(videos[path]!).toString();
      }
    }
    sources[VideoCatalog.assetPath] = jsonEncode(json);
    for (final key in ['sourceGraph', 'sourcePlan']) {
      final path = json[key] as String;
      sources[path] = File(path).readAsStringSync();
    }
  }
  final sources = <String, String>{};
  final videos = <String, Uint8List>{};
  final reads = <String>[];
  final missing = <String>{};

  VideoCatalog get catalog =>
      VideoCatalog.fromJsonString(sources[VideoCatalog.assetPath]!);

  @override
  Future<String> loadString(String key, {bool cache = true}) async =>
      sources[key]!;

  @override
  Future<ByteData> load(String key) async {
    reads.add(key);
    if (missing.contains(key) || !videos.containsKey(key)) {
      throw StateError('TEST: missing asset');
    }
    final bytes = videos[key]!;
    return ByteData.sublistView(bytes);
  }
}

({ScenarioGraph graph, ScenarioClipPlan plan}) generatedCatalogPlan({
  String first = 'typical',
  String second = 'atypical',
}) {
  final graph = const ScenarioGraphConverter().convert(
    ScenarioInput.fromJsonString(
      jsonEncode({
        'schemaVersion': '1.0',
        'scenarioId': 'fresh-server-scenario',
        'title': 'Yeni D01',
        'language': 'tr',
        'ageMonths': 30,
        'behaviorId': 'D01',
        'cardVersion': '0.2',
        'source': 'model_output',
        'commonStart': 'Ortak oyun.',
        'alternatives': [
          for (final title in [first, second])
            {
              'title': title,
              'continuation': 'Kayıtlı kategoriyle ilişkili devam.',
              'ending': 'Aynı dalın bitişi.',
            },
        ],
      }),
    ),
  );
  final plan = ScenarioClipPlan(
    schemaVersion: '1.0',
    planId: 'fresh-server-plan',
    scenarioId: graph.scenarioId,
    authoringNote: 'Kontrollü üretim.',
    continuityNotes: 'Kontrollü devamlılık.',
    d01CallTiming: [D01PlannedCall(clipId: 'fresh-start', callEndS: 2)],
    clips: [
      for (final scene in graph.scenes)
        PlannedClip(
          id: 'fresh-${scene.id}',
          sceneId: scene.id,
          orderInScene: 1,
          targetDurationS: 8,
          plannedAction: 'Plan',
          initialState: 'İlk',
          finalState: 'Son',
          productionPrompt: 'Prompt',
        ),
    ],
  );
  return (graph: graph, plan: plan);
}
