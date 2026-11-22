import 'package:crypto/crypto.dart';
import '../models/reusable_video.dart';
import 'package:flutter/services.dart';

import '../models/scenario_clip_plan.dart';
import '../models/scenario_graph.dart';
import '../models/video_catalog.dart';
import 'clip_video_store.dart';

typedef CatalogClipSelection = ({VideoCategory category, CatalogVideo video});

class CatalogMatchReport {
  CatalogMatchReport({
    required this.matched,
    required this.preserved,
    required this.issues,
    required this.categoriesByClip,
  });
  final int matched, preserved;
  final Map<String, String> issues;
  final Map<String, String> categoriesByClip;
}

/// Kategori ve graf sırasını kullanır; anlatı metninden klinik sonuç çıkarmaz.
class CatalogVideoMatchingService {
  const CatalogVideoMatchingService();

  Map<String, CatalogClipSelection> resolve(
    ScenarioGraph graph,
    ScenarioClipPlan plan,
    VideoCatalog catalog,
  ) {
    graph.validate();
    plan.validateAgainst(graph);
    if (graph.behaviors.length != 1 ||
        graph.behaviorId != catalog.behaviorId ||
        graph.cardVersion != catalog.cardVersion) {
      return {};
    }
    final choices = graph.transitions
        .where((edge) => edge.fromSceneId == graph.startSceneId)
        .toList();
    if (choices.length < 2) return {};
    final result = <String, CatalogClipSelection>{};
    final ambiguous = <String>{};
    for (final edge in choices) {
      final target = graph.scenes.firstWhere(
        (scene) => scene.id == edge.toSceneId,
      );
      final names = [
        edge.label, target.title,
        // Converter'ın doğrulanmış stage branchType kimlikleri.
        if (target.id == 'stage1_typical') 'typical',
        if (target.id == 'stage1_atypical') 'atypical',
      ].whereType<String>().map(normalizeVideoCategory).toSet();
      final categories = catalog.categories
          .where(
            (category) =>
                category.id != 'common' &&
                category.aliases.any(
                  (alias) => names.contains(normalizeVideoCategory(alias)),
                ),
          )
          .toList();
      if (categories.length != 1) continue;
      final category = categories.single;
      final pathClips = <PlannedClip>[];
      final visited = <String>{graph.startSceneId};
      var sceneId = edge.toSceneId;
      var complete = false;
      while (visited.add(sceneId)) {
        pathClips.addAll(plan.clipsForScene(sceneId));
        if (graph.endSceneIds.contains(sceneId)) {
          complete = true;
          break;
        }
        final next = graph.transitions
            .where((transition) => transition.fromSceneId == sceneId)
            .toList();
        if (next.length != 1) break;
        sceneId = next.single.toSceneId;
      }
      // Eksik/fazla parçaya video tekrar ederek süre veya sahne uydurulmaz.
      if (!complete || pathClips.length != category.videos.length) continue;
      for (var i = 0; i < pathClips.length; i++) {
        final clipId = pathClips[i].id;
        final old = result[clipId];
        if (old != null &&
            old.video.assetPath != category.videos[i].assetPath) {
          ambiguous.add(clipId);
        }
        result[clipId] = (category: category, video: category.videos[i]);
      }
    }
    for (final clipId in ambiguous) {
      result.remove(clipId);
    }
    final start = plan.clipsForScene(graph.startSceneId);
    final common = catalog.categories.singleWhere(
      (category) => category.id == 'common',
    );
    if (result.isNotEmpty && start.length == common.videos.length) {
      for (var i = 0; i < start.length; i++) {
        result[start[i].id] = (category: common, video: common.videos[i]);
      }
    }
    return Map.unmodifiable(result);
  }

  VideoReuseScope scopeFor(VideoCatalog catalog, CatalogClipSelection selection) => VideoReuseScope(
    behaviorId: catalog.behaviorId, cardVersion: catalog.cardVersion,
    categoryId: selection.category.id, slot: selection.category.videos.indexOf(selection.video),
    clipCount: selection.category.videos.length);

  Future<CatalogMatchReport> match({
    required ScenarioGraph graph,
    required ScenarioClipPlan plan,
    required VideoCatalog catalog,
    required AssetBundle bundle,
    required ClipVideoStore store,
    bool Function()? isCancelled,
  }) async {
    final selections = resolve(graph, plan, catalog);
    final library = await store.loadLibrary();
    final issues = <String, String>{}, categories = <String, String>{};
    var matched = 0, preserved = 0;
    var bindings = await store.loadPlan(plan.planId);
    for (final clip in plan.clips) {
      if (isCancelled?.call() == true) break;
      final current = bindings[clip.id];
      if (current != null) {
        preserved++;
        if (!await store.fileExists(current)) {
          issues[clip.id] = 'Kayıtlı video dosyası bulunamadı; mevcut eşleme korundu. Video seçerek değiştirebilirsiniz.';
        }
        continue;
      }
      final selection = selections[clip.id];
      if (selection == null) {
        issues[clip.id] = 'Bu dalın kategorisi veya klip sayısı kayıtlı videolarla eşleşmiyor. Video seçebilirsiniz.';
        continue;
      }
      categories[clip.id] = selection.category.label;
      // Son açık kullanıcı onayı paket videosundan önce gelir; klip kimliği kullanılmaz.
      final candidates = library.reversed.where((video) => video.scope.matches(scopeFor(catalog, selection)));
      if (candidates.isNotEmpty) {
        final userVideo = candidates.first;
        try {
          final source = await store.reusableFile(userVideo);
          if (!await source.exists()) {
            issues[clip.id] = 'Onaylı kullanıcı videosunun dosyası bulunamadı. Video seçerek yenileyin.';
            continue;
          }
          final bytes = await source.readAsBytes();
          if (bytes.isEmpty || sha256.convert(bytes).toString() != userVideo.sha256) {
            issues[clip.id] = 'Onaylı video dosyası katalog kaydıyla uyuşmuyor.';
            continue;
          }
          if (isCancelled?.call() == true) break;
          await store.attachBytes(planId: plan.planId, clipId: clip.id, bytes: bytes, fileName: userVideo.fileName);
          matched++;
        } catch (_) {
          final latest = await store.loadPlan(plan.planId);
          if (latest[clip.id] != null) {
            preserved++;
          } else {
            issues[clip.id] = 'Onaylı video kopyalanamadı veya kaydedilemedi; yeniden deneyin.';
          }
        }
        bindings = await store.loadPlan(plan.planId);
        continue;
      }
      late final ByteData data;
      try {
        data = await bundle.load(selection.video.assetPath);
      } catch (_) {
        issues[clip.id] = 'Katalogdaki video dosyası pakette bulunamadı.';
        continue;
      }
      if (isCancelled?.call() == true) break;
      final bytes = data.buffer.asUint8List(
        data.offsetInBytes,
        data.lengthInBytes,
      );
      if (bytes.isEmpty ||
          sha256.convert(bytes).toString() != selection.video.sha256) {
        issues[clip.id] =
            'Video dosyası katalog kaydıyla uyuşmuyor; eşleme yapılmadı.';
        continue;
      }
      try {
        final attached = await store.attachBytes(
          planId: plan.planId,
          clipId: clip.id,
          bytes: bytes,
          fileName: selection.video.assetPath.split('/').last,
        );
        matched++;
        if (attached.warning != null) issues[clip.id] = attached.warning!;
      } catch (_) {
        // Bu sırada başka ekran elle eşleme yaptıysa üzerine yazılmaz.
        final latest = await store.loadPlan(plan.planId);
        if (latest[clip.id] != null) {
          preserved++;
          if (!await store.fileExists(latest[clip.id]!)) {
            issues[clip.id] =
                'Kayıtlı video dosyası bulunamadı; mevcut eşleme korundu.';
          }
        } else {
          issues[clip.id] = 'Video kopyalanamadı veya eşleme kaydedilemedi; tekrar deneyebilirsiniz.';
        }
      }
      bindings = await store.loadPlan(plan.planId);
    }
    return CatalogMatchReport(
      matched: matched,
      preserved: preserved,
      issues: Map.unmodifiable(issues),
      categoriesByClip: Map.unmodifiable(categories),
    );
  }
}
