import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:crypto/crypto.dart';

import 'package:flutter_test/flutter_test.dart';
import 'package:neuro_awareness_app/models/scenario_clip_plan.dart';
import 'package:neuro_awareness_app/models/scenario_graph.dart';
import 'package:neuro_awareness_app/models/video_catalog.dart';
import 'package:neuro_awareness_app/services/catalog_scenario_service.dart';
import 'package:neuro_awareness_app/services/catalog_video_matching_service.dart';
import 'package:neuro_awareness_app/services/clip_video_store.dart';

import 'support/catalog_fixtures.dart';

void main() {
  const matcher = CatalogVideoMatchingService();
  late CatalogFixtureBundle bundle;
  setUp(() {
    bundle = CatalogFixtureBundle();
  });

  test('Paketli yedi videonun dosya özetleri gerçek katalogla eşleşir', () {
    final catalog = VideoCatalog.fromJsonString(
      File(VideoCatalog.assetPath).readAsStringSync(),
    );
    for (final category in catalog.categories) {
      for (final video in category.videos) {
        expect(
          sha256.convert(File(video.assetPath).readAsBytesSync()).toString(),
          video.sha256,
          reason: video.assetPath,
        );
      }
    }
  });

  test('Terk edilmiş eşleme işi video kopyalamaz', () async {
    final root = await Directory.systemTemp.createTemp('catalog-cancel-');
    addTearDown(() => root.delete(recursive: true));
    final data = generatedCatalogPlan();
    final store = ClipVideoStore(documentsDirectory: () async => root);
    final report = await matcher.match(
      graph: data.graph,
      plan: data.plan,
      catalog: bundle.catalog,
      bundle: bundle,
      store: store,
      isCancelled: () => true,
    );
    expect(report.matched, 0);
    expect(bundle.reads, isEmpty);
    expect(await store.loadPlan(data.plan.planId), isEmpty);
  });

  test('Kaynak anlatı -> converter -> plan: üç dalın yedi klibi doğru kategori ve sırada', () async {
    final data = await const CatalogScenarioService().load(bundle);
    final selected = matcher.resolve(data.graph, data.plan, bundle.catalog);
    expect(data.graph.scenes, hasLength(7));
    expect(selected, hasLength(7));
    expect(
      selected['catalog-alternative_1']!.video.assetPath,
      endsWith('20261024200833.mp4'),
    );
    expect(
      selected['catalog-ending_1']!.video.assetPath,
      endsWith('20261024204922.mp4'),
    );
    expect(
      selected['catalog-alternative_2']!.video.assetPath,
      endsWith('20261024201633.mp4'),
    );
    expect(
      selected['catalog-ending_2']!.video.assetPath,
      endsWith('20261024202154.mp4'),
    );
    expect(selected['catalog-alternative_3']!.category.id, 'other_direction');
    expect(
      (data.sourceContext['scenarioInput'] as Map)['source'],
      'manual_example',
    );
  });

  test('Yeni üretilmiş grafın tipik/atipik kategorileri ekip onayıyla eşlenir; dal sırası belirleyici değildir', () {
    final data = generatedCatalogPlan(first: 'ATİPİK', second: 'Tipik');
    final selected = matcher.resolve(data.graph, data.plan, bundle.catalog);
    expect(selected, hasLength(5));
    expect(selected['fresh-alternative_1']!.category.id, 'continue_playing');
    expect(selected['fresh-alternative_2']!.category.id, 'toward_mother');
    expect(
      selected['fresh-ending_1']!.video.assetPath,
      endsWith('20261024202154.mp4'),
    );
    expect(
      selected['fresh-ending_2']!.video.assetPath,
      endsWith('20261024204922.mp4'),
    );
  });

  test('Bilinmeyen ve çelişkili kategori, başka davranış ve fazla klip sessizce doldurulmaz', () {
    final unknown = generatedCatalogPlan(
      first: 'Yeni bilinmeyen dal',
      second: 'Başka bir dal',
    );
    expect(
      matcher.resolve(unknown.graph, unknown.plan, bundle.catalog),
      isEmpty,
    );
    final data = generatedCatalogPlan();
    final conflicting = data.graph.toJson();
    (conflicting['scenes'] as List).firstWhere(
      (s) => s['id'] == 'alternative_1',
    )['title'] = 'atypical';
    final conflictGraph = ScenarioGraph.fromJson(conflicting);
    expect(
      matcher.resolve(conflictGraph, data.plan, bundle.catalog),
      isNot(contains('fresh-alternative_1')),
    );
    final other = data.graph.toJson()..['behaviorId'] = 'D02';
    final otherPlan = data.plan.toJson()..remove('d01CallTiming');
    expect(
      matcher.resolve(
        ScenarioGraph.fromJson(other),
        ScenarioClipPlan.fromJson(otherPlan),
        bundle.catalog,
      ),
      isEmpty,
    );
    final planJson = data.plan.toJson();
    final extra =
        Map<String, dynamic>.from((planJson['clips'] as List)[1] as Map)
          ..['id'] = 'extra'
          ..['orderInScene'] = 2;
    (planJson['clips'] as List).add(extra);
    final selected = matcher.resolve(
      data.graph,
      ScenarioClipPlan.fromJson(planJson),
      bundle.catalog,
    );
    expect(selected, isNot(contains('fresh-alternative_1')));
    expect(selected, isNot(contains('extra')));
  });

  test('Katalog tekrarlı kategori/alias, yol kaçışı ve geçersiz dosya özeti kabul etmez', () {
    final original = bundle.sources[VideoCatalog.assetPath]!;
    for (final change in <void Function(Map<String, dynamic>)>[
      (j) => (j['categories'] as List).add((j['categories'] as List).first),
      (j) => j['categories'][2]['aliases'].add('typical'),
      (j) => j['categories'][0]['videos'][0]['assetPath'] =
          'assets/videos/../secret.mp4',
      (j) => j['categories'][0]['videos'][0]['sha256'] = 'bad',
    ]) {
      final json = jsonDecode(original) as Map<String, dynamic>;
      change(json);
      expect(
        () => VideoCatalog.fromJsonString(jsonEncode(json)),
        throwsFormatException,
      );
    }
  });

  test('Gerçek depo: kalıcı eşleme yeniden açılır, ikinci koşu ve elle seçilmiş video korunur', () async {
    final root = await Directory.systemTemp.createTemp('catalog-store-');
    addTearDown(() => root.delete(recursive: true));
    final data = generatedCatalogPlan();
    final store = ClipVideoStore(documentsDirectory: () async => root);
    final manual = File('${root.path}/manual.mp4');
    await manual.writeAsBytes([4, 5, 6]);
    await store.attach(
      planId: data.plan.planId,
      clipId: 'fresh-alternative_1',
      source: manual,
      fileName: 'manual.mp4',
    );
    final report = await matcher.match(
      graph: data.graph,
      plan: data.plan,
      catalog: bundle.catalog,
      bundle: bundle,
      store: store,
    );
    expect(report.matched, 4);
    expect(report.preserved, 1);
    expect(report.issues, isEmpty);
    final reopened = ClipVideoStore(documentsDirectory: () async => root);
    final bindings = await reopened.loadPlan(data.plan.planId);
    expect(bindings, hasLength(5));
    expect(bindings['fresh-alternative_1']!.fileName, 'manual.mp4');
    expect(
      await (await reopened.fileFor(bindings['fresh-ending_2']!)).readAsBytes(),
      bundle.videos.values.singleWhere(
        (bytes) => utf8.decode(bytes).endsWith('20261024202154.mp4'),
      ),
    );
    final again = await matcher.match(
      graph: data.graph,
      plan: data.plan,
      catalog: bundle.catalog,
      bundle: bundle,
      store: reopened,
    );
    expect(again.matched, 0);
    expect(again.preserved, 5);
    expect((await reopened.loadPlan('different-plan')), isEmpty);
    final stored = bindings['fresh-ending_1']!;
    await (await reopened.fileFor(stored)).delete();
    final missing = await matcher.match(
      graph: data.graph,
      plan: data.plan,
      catalog: bundle.catalog,
      bundle: bundle,
      store: reopened,
    );
    expect(missing.issues['fresh-ending_1'], contains('bulunamadı'));
    expect(
      (await reopened.loadPlan(
        data.plan.planId,
      ))['fresh-ending_1']!.relativePath,
      stored.relativePath,
    );
  });

  test('Eksik veya değiştirilmiş asset yanlış videoyla tamamlanmaz; kalan eşlemeler kaydedilir', () async {
    final root = await Directory.systemTemp.createTemp('catalog-missing-');
    addTearDown(() => root.delete(recursive: true));
    final data = generatedCatalogPlan();
    final catalog = bundle.catalog;
    bundle.missing.add(catalog.categories[1].videos[0].assetPath);
    bundle.videos[catalog.categories[2].videos[0].assetPath] =
        Uint8List.fromList([0]);
    final store = ClipVideoStore(documentsDirectory: () async => root);
    final report = await matcher.match(
      graph: data.graph,
      plan: data.plan,
      catalog: catalog,
      bundle: bundle,
      store: store,
    );
    expect(report.matched, 3);
    expect(
      report.issues['fresh-alternative_1'],
      contains('pakette bulunamadı'),
    );
    expect(report.issues['fresh-alternative_2'], contains('uyuşmuyor'));
    expect(await store.loadPlan(data.plan.planId), hasLength(3));
  });
}
