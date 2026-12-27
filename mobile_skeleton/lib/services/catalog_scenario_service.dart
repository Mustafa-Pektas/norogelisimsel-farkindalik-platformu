import 'dart:convert';

import 'package:flutter/services.dart';

import '../models/scenario_clip_plan.dart';
import '../models/scenario_graph.dart';
import '../models/scenario_input.dart';
import '../models/video_catalog.dart';
import 'catalog_video_matching_service.dart';
import 'scenario_graph_converter.dart';

typedef CatalogScenario = ({
  ScenarioGraph graph,
  ScenarioClipPlan plan,
  Map<String, dynamic> sourceContext,
});

/// Kaynak örneğin anlatısını mevcut dönüştürücüyle yeni graf ve plana taşır.
/// Yaş metadata'sı kaynak grafın kurmaca karakterine aittir; videodan çıkarılmaz.
class CatalogScenarioService {
  const CatalogScenarioService();

  Future<CatalogScenario> load(AssetBundle bundle) async {
    final catalog = VideoCatalog.fromJsonString(
      await bundle.loadString(VideoCatalog.assetPath),
    );
    final sourceGraph = ScenarioGraph.fromJsonString(
      await bundle.loadString(catalog.sourceGraph),
    );
    final sourcePlan = ScenarioClipPlan.fromJsonString(
      await bundle.loadString(catalog.sourcePlan),
    );
    final sourceSelections = const CatalogVideoMatchingService().resolve(
      sourceGraph,
      sourcePlan,
      catalog,
    );
    if (sourceSelections.length != sourcePlan.clips.length ||
        sourceGraph.ageMonths == null) {
      throw const FormatException(
        'Katalog kaynak grafı ve video kategorileri uyuşmuyor.',
      );
    }
    final alternatives = <Map<String, dynamic>>[];
    for (final edge in sourceGraph.transitions.where(
      (edge) => edge.fromSceneId == sourceGraph.startSceneId,
    )) {
      final first = sourceGraph.scenes.firstWhere(
        (scene) => scene.id == edge.toSceneId,
      );
      final next = sourceGraph.transitions
          .where((edge) => edge.fromSceneId == first.id)
          .toList();
      if (next.length != 1 ||
          !sourceGraph.endSceneIds.contains(next.single.toSceneId)) {
        throw const FormatException(
          'Katalog kaynak senaryosunun devam yapısı desteklenmiyor.',
        );
      }
      final ending = sourceGraph.scenes.firstWhere(
        (scene) => scene.id == next.single.toSceneId,
      );
      alternatives.add({
        'title': edge.label ?? first.title ?? first.id,
        'continuation': first.description,
        'ending': ending.description,
      });
    }
    final narrative = <String, dynamic>{
      'schemaVersion': '1.0',
      'scenarioId': '${catalog.id}-scenario',
      'title': 'D01 — Kayıtlı videolarla isme yönelme',
      'language': sourceGraph.language,
      'ageMonths': sourceGraph.ageMonths,
      'behaviorId': catalog.behaviorId,
      'cardVersion': catalog.cardVersion,
      'source': 'manual_example',
      'commonStart': sourceGraph.scenes
          .firstWhere((scene) => scene.id == sourceGraph.startSceneId)
          .description,
      'alternatives': alternatives,
    };
    final graph = const ScenarioGraphConverter().convert(
      ScenarioInput.fromJsonString(jsonEncode(narrative)),
    );
    final plan = ScenarioClipPlan(
      schemaVersion: '1.0',
      planId: '${catalog.id}-plan',
      scenarioId: graph.scenarioId,
      authoringNote: '${catalog.notice} ${catalog.mappingSource}',
      continuityNotes: sourcePlan.continuityNotes,
      clips: [
        for (final scene in graph.scenes)
          PlannedClip(
            id: 'catalog-${scene.id}',
            sceneId: scene.id,
            orderInScene: 1,
            targetDurationS: 8,
            plannedAction: scene.title ?? scene.description,
            initialState: 'Kaynak senaryonun kayıtlı klibi.',
            finalState: 'İlerleme videonun gerçek bitiş bildirimiyle yapılır.',
            productionPrompt: 'Kayıtlı katalog videosu kullanılır; yeni video üretimi yapılmaz.',
          ),
      ],
    );
    plan.validateAgainst(graph);
    if (const CatalogVideoMatchingService()
            .resolve(graph, plan, catalog)
            .length !=
        plan.clips.length) {
      throw const FormatException(
        'Katalog anlatısından oluşturulan plan tam eşlenemedi.',
      );
    }
    return (
      graph: graph,
      plan: plan,
      sourceContext: {
        'source': 'video_catalog',
        'catalogId': catalog.id,
        'sourceGraph': catalog.sourceGraph,
        'sourcePlan': catalog.sourcePlan,
        'mappingSource': catalog.mappingSource,
        'scenarioInput': narrative,
      },
    );
  }
}
