import 'dart:convert';
import 'dart:io';
import 'package:flutter_test/flutter_test.dart';
import 'package:neuro_awareness_app/models/scenario_clip_plan.dart';
import 'package:neuro_awareness_app/services/catalog_video_matching_service.dart';
import 'package:neuro_awareness_app/services/clip_video_store.dart';
import 'support/catalog_fixtures.dart';

void main() {
  late Directory root;
  late ClipVideoStore store;
  late CatalogFixtureBundle bundle;
  const matcher = CatalogVideoMatchingService();
  setUp(() async {
    root = await Directory.systemTemp.createTemp('reusable-video-');
    store = ClipVideoStore(documentsDirectory: () async => root);
    bundle = CatalogFixtureBundle();
  });
  tearDown(() => root.delete(recursive: true));

  Future<ClipVideoAttachResult> import({String name = 'external.mp4'}) async {
    final data = generatedCatalogPlan();
    final selection = matcher.resolve(data.graph, data.plan, bundle.catalog)['fresh-alternative_1']!;
    final source = await File('${root.path}/$name').writeAsBytes([1, 4, 9]);
    return store.attachReusable(planId: data.plan.planId, clipId: 'fresh-alternative_1',
      source: source, fileName: name, scope: matcher.scopeFor(bundle.catalog, selection));
  }

  Future<void> matchOther({bool renameClips = false, bool incompatible = false}) async {
    final data = generatedCatalogPlan(first: incompatible ? 'Unrelated category' : 'typical');
    final json = jsonDecode(data.plan.toJsonString()) as Map<String, dynamic>;
    json['planId'] = 'another-plan';
    if (renameClips) {
      for (final clip in json['clips'] as List) { clip['id'] = 'other-${clip['id']}'; }
      for (final call in json['d01CallTiming'] as List) { call['clipId'] = 'other-${call['clipId']}'; }
    }
    final report = await matcher.match(graph: data.graph, plan: ScenarioClipPlan.fromJsonString(jsonEncode(json)),
      catalog: bundle.catalog, bundle: bundle, store: store);
    if (incompatible) expect(report.issues['fresh-alternative_1'], contains('kategorisi'));
  }

  test('Confirmed video survives store reopen and is reused with different plan and clip identities', () async {
    final attached = await import();
    store = ClipVideoStore(documentsDirectory: () async => root);
    expect((await store.loadPlan('fresh-server-plan'))['fresh-alternative_1']!.relativePath, attached.binding.relativePath);
    expect(await store.loadLibrary(), hasLength(1));
    await matchOther(renameClips: true);
    final next = (await store.loadPlan('another-plan'))['other-fresh-alternative_1']!;
    expect(next.fileName, 'external.mp4');
    expect(next.relativePath, isNot(attached.binding.relativePath));
    expect(await (await store.fileFor(next)).readAsBytes(), [1, 4, 9]);
  });
  test('Same clip name does not bypass incompatible category', () async {
    await import();
    await matchOther(incompatible: true);
    expect((await store.loadPlan('another-plan'))['fresh-alternative_1'], isNull);
  });
  test('Clip-only import is private and manual bindings retain priority', () async {
    final source = await File('${root.path}/private.mp4').writeAsBytes([2]);
    await store.attach(planId: 'fresh-server-plan', clipId: 'fresh-alternative_1', source: source, fileName: 'private.mp4');
    expect(await store.loadLibrary(), isEmpty);
    await matchOther();
    expect((await store.loadPlan('another-plan'))['fresh-alternative_1']!.fileName, '20261024200833.mp4');
    await import();
    await matchOther();
    expect((await store.loadPlan('another-plan'))['fresh-alternative_1']!.fileName, '20261024200833.mp4');
  });
  test('Removing original binding retains catalogue media and later plan can reuse it', () async {
    final attached = await import();
    await store.remove(planId: 'fresh-server-plan', clipId: 'fresh-alternative_1');
    expect(await store.fileExists(attached.binding), isTrue);
    await matchOther();
    expect((await store.loadPlan('another-plan'))['fresh-alternative_1']!.fileName, 'external.mp4');
  });
  test('Publication failure preserves old binding and library; retry publishes exactly once', () async {
    final old = await import(name: 'old.mp4');
    final index = File('${root.path}/${ClipVideoStore.indexFileName}');
    final before = await index.readAsString();
    store = ClipVideoStore(documentsDirectory: () async => root,
      publishIndex: (_, _) async => throw const FileSystemException('controlled publish failure'));
    await expectLater(import(), throwsA(isA<FileSystemException>()));
    expect(await index.readAsString(), before);
    expect(await store.fileExists(old.binding), isTrue);
    store = ClipVideoStore(documentsDirectory: () async => root);
    await import();
    expect(await store.loadLibrary(), hasLength(2));
    await matchOther();
    expect((await store.loadPlan('another-plan'))['fresh-alternative_1']!.fileName, 'external.mp4');
  });
  test('Missing or modified approved file is reported without silently selecting a bundle video', () async {
    final attached = await import();
    final file = await store.fileFor(attached.binding);
    await file.delete();
    final data = generatedCatalogPlan();
    final json = jsonDecode(data.plan.toJsonString()) as Map<String, dynamic>..['planId'] = 'another-plan';
    var report = await matcher.match(graph: data.graph, plan: ScenarioClipPlan.fromJsonString(jsonEncode(json)), catalog: bundle.catalog, bundle: bundle, store: store);
    expect(report.issues['fresh-alternative_1'], contains('bulunamadı'));
    expect((await store.loadPlan('another-plan'))['fresh-alternative_1'], isNull);
    await file.writeAsBytes([7]);
    report = await matcher.match(graph: data.graph, plan: ScenarioClipPlan.fromJsonString(jsonEncode(json)), catalog: bundle.catalog, bundle: bundle, store: store);
    expect(report.issues['fresh-alternative_1'], contains('uyuşmuyor'));
  });
  test('Legacy binding index without library opens and survives subsequent save', () async {
    final source = await File('${root.path}/private.mp4').writeAsBytes([2]);
    await store.attach(planId: 'legacy', clipId: 'clip', source: source, fileName: 'private.mp4');
    final index = File('${root.path}/${ClipVideoStore.indexFileName}');
    final json = jsonDecode(await index.readAsString()) as Map<String, dynamic>..remove('userVideos');
    await index.writeAsString(jsonEncode(json));
    expect(await store.loadLibrary(), isEmpty);
    await import();
    expect((await store.loadPlan('legacy'))['clip']!.fileName, 'private.mp4');
  });
}
