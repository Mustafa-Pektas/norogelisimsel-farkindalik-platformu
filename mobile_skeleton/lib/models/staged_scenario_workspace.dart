import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:crypto/crypto.dart';

import 'scenario_generation_request.dart';
import 'scenario_input.dart';
import 'scenario_clip_plan.dart';
import 'scenario_graph.dart';
import '../services/scenario_graph_converter.dart';

typedef StageTransport = Future<Map<String, dynamic>> Function(
  Map<String, dynamic>,
);
dynamic _canonical(dynamic v) => v is Map
    ? {
        for (final k in (v.keys.cast<String>().toList()..sort()))
          k: _canonical(v[k]),
      }
    : v is List
    ? v.map(_canonical).toList()
    : v;
Map<String, dynamic> projectStage(Map<String, dynamic> source) {
  final v = jsonDecode(jsonEncode(source)) as Map<String, dynamic>;
  v.remove('continuity');
  for (final e in [
    ...v['commonEvents'],
    for (final a in v['alternatives']) ...a['events'],
    ...v['closingEvents'],
  ]) {
    final p = e['production'];
    e['production'] = {
      for (final k in [
        'actionKind',
        'minDurationS',
        'preferredDurationS',
        'maxDurationS',
      ])
        k: p[k],
    };
  }
  return v;
}

/// Separate versioned preference key: historical workspace drafts remain intact.
class StagedScenarioWorkspace extends ChangeNotifier {
  StagedScenarioWorkspace({
    required this.request,
    required this.send,
    required this.preferences,
  });
  static const key = 'scenario_staged_workspace_v1';
  String get storageKey =>
      '$key:${sha256.convert(utf8.encode(jsonEncode(_canonical(request.toJson()))))}';
  final ScenarioGenerationRequest request;
  final StageTransport send;
  final Future<SharedPreferences> Function() preferences;
  Map<String, dynamic>? outline, states;
  Map<String, dynamic>? budget;
  bool _closed = false;
  void publish() {
    if (!_closed) notifyListeners();
  }

  @override
  void dispose() {
    _closed = true;
    super.dispose();
  }

  ScenarioGraph? graph;
  ScenarioClipPlan? plan;
  String? outlineRaw, statesRaw, error;
  String scenarioId =
      'generated-staged-${DateTime.now().microsecondsSinceEpoch}';
  final List<Map<String, dynamic>> history = [];
  bool busy = false,
      outlineAttempted = false,
      statesAttempted = false,
      budgetValid = false,
      reviewed = false,
      statesReviewed = false;
  String? pending;
  Future<void> save() async {
    final p = await preferences();
    if (!await p.setString(
      storageKey,
      jsonEncode({
        'version': 1,
        'request': request.toJson(),
        'scenarioId': scenarioId,
        'outline': outline,
        'budget': budget,
        'outlineRaw': outlineRaw,
        'statesRaw': statesRaw,
        'states': states,
        'graph': graph?.toJson(),
        'plan': plan?.toJson(),
        'history': history,
        'outlineAttempted': outlineAttempted,
        'statesAttempted': statesAttempted,
        'budgetValid': budgetValid,
        'reviewed': reviewed,
        'statesReviewed': statesReviewed,
        'pending': pending,
        'error': error,
      }),
    )) {
      throw StateError('Aşama kaydı yazılamadı; devam etmeyin.');
    }
    if (!await p.setString('$key:lastRequest', jsonEncode(request.toJson()))) {
      throw StateError('Devam bağlantısı kaydedilemedi.');
    }
  }

  Future<void> restore() async {
    final p = await preferences();
    await p.reload();
    final raw = p.getString(storageKey);
    if (raw == null) return;
    final v = jsonDecode(raw) as Map<String, dynamic>;
    if (v['version'] != 1 ||
        jsonEncode(_canonical(v['request'])) !=
            jsonEncode(_canonical(request.toJson()))) {
      return;
    }
    scenarioId = v['scenarioId'] as String;
    outline = v['outline'] as Map<String, dynamic>?;
    states = v['states'] as Map<String, dynamic>?;
    budget = v['budget'] as Map<String, dynamic>?;
    outlineRaw = v['outlineRaw'] as String?;
    statesRaw = v['statesRaw'] as String?;
    error = v['error'] as String?;
    history.addAll(
      (v['history'] as List).map((e) => Map<String, dynamic>.from(e as Map)),
    );
    outlineAttempted = v['outlineAttempted'] == true;
    statesAttempted = v['statesAttempted'] == true;
    budgetValid = v['budgetValid'] == true;
    reviewed = v['reviewed'] == true;
    statesReviewed = v['statesReviewed'] == true;
    if (v['graph'] != null) {
      graph = ScenarioGraph.fromJson(v['graph'] as Map<String, dynamic>);
    }
    if (v['plan'] != null) {
      plan = ScenarioClipPlan.fromJson(v['plan'] as Map<String, dynamic>);
      plan!.validateAgainst(graph!);
      plan!.validateProduction(graph!, request.production);
    }
    if (v['pending'] != null) {
      pending = v['pending'] as String;
      error =
          'Önceki ${v['pending']} isteğinin sonucu bilinmiyor. Otomatik tekrar yapılmadı; yeni üretim için açıkça yeni çalışma başlatın.';
    }
    publish();
  }

  static Future<ScenarioGenerationRequest?> latestRequest() async {
    final p = await SharedPreferences.getInstance();
    await p.reload();
    final raw = p.getString('$key:lastRequest');
    return raw == null
        ? null
        : ScenarioGenerationRequest.fromJson(
            jsonDecode(raw) as Map<String, dynamic>,
          );
  }

  Future<void> _call(String stage) async {
    if (busy) throw StateError('Bir aşama bekleniyor.');
    busy = true;
    pending = stage;
    error = null;
    publish();
    try {
      await save(); // persist attempted/pending BEFORE transmission
      final reply = await send({
        'request': request.toJson(),
        'stage': stage,
        if (outline != null) 'outline': outline,
        if (statesRaw != null) 'statesRaw': statesRaw,
        'scenarioId': scenarioId,
      });
      history.add({
        'stage': stage,
        'at': DateTime.now().toIso8601String(),
        'reply': reply,
      });
      if (stage == 'outline') outlineRaw = reply['rawResponse'] as String?;
      if (stage == 'states') statesRaw = reply['rawResponse'] as String?;
      await save(); // archive raw success/failure BEFORE local validation
      if (reply['success'] != true ||
          jsonEncode(_canonical(reply['request'])) !=
              jsonEncode(_canonical(request.toJson()))) {
        throw FormatException(
          reply['error'] as String? ??
              'Aşama veya kaynak isteği doğrulanamadı.',
        );
      }
      if (stage == 'outline') {
        outline = jsonDecode(outlineRaw!) as Map<String, dynamic>;
        budgetValid = true;
      }
      if (stage == 'outline' || stage == 'review') {
        budget = reply['budget'] as Map<String, dynamic>?;
      }
      if (stage == 'review') budgetValid = true;
      if (stage == 'states') {
        final value = (reply['scenarioInput'] ?? jsonDecode(statesRaw!)) as Map<String, dynamic>;
        if (jsonEncode(_canonical(projectStage(value))) !=
            jsonEncode(_canonical(outline))) {
          throw const FormatException(
            'İkinci aşama olayları veya bütçeyi değiştirdi.',
          );
        }
        final input = ScenarioInput.fromJsonString(
          request
              .prepareInput(jsonEncode(value), scenarioId: scenarioId, edited: false)
              .json,
        );
        graph = const ScenarioGraphConverter().convert(input);
        states = value;
      }
      if (stage == 'plan') {
        final result = ScenarioClipPlan.fromJson(
          reply['plan'] as Map<String, dynamic>,
        );
        result.validateAgainst(graph!);
        result.validateProduction(graph!, request.production);
        result.validateResponseTiming(graph!);
        plan = result;
      }
    } catch (e) {
      error = e.toString();
      history.add({'stage': stage, 'localError': error});
    } finally {
      busy = false;
      pending = null;
      try {
        await save();
      } catch (e) {
        error = e.toString();
      }
      publish();
    }
  }

  Future<void> generateOutline() async {
    if (outlineAttempted) {
      throw StateError('Bu çalışma için ilk çağrı yapıldı.');
    }
    outlineAttempted = true;
    await _call('outline');
  }

  Future<void> reviewBudget() => _call('review');
  Future<void> approveOutline() async {
    if (!budgetValid) throw StateError('Bütçe doğrulanmadı.');
    reviewed = true;
    try {await save();}catch(_){reviewed=false;rethrow;}
    publish();
  }

  Future<void> generateStates() async {
    if (!budgetValid || !reviewed || statesAttempted) {
      throw StateError(
        'İnceleme/bütçe kapısı kapalı veya ikinci çağrı zaten yapıldı.',
      );
    }
    statesAttempted = true;
    await _call('states');
  }

  bool get canRetryStates => !busy && pending == null && budgetValid && reviewed &&
      statesAttempted && states == null && error != null;

  Future<void> retryStates() async {
    if (!canRetryStates) throw StateError('Tamamlanmış bir durum reddi veya hatası gerekli.');
    await _call('states');
  }

  Future<void> approveStates() async {
    if (states == null) throw StateError('Durumlar doğrulanmadı.');
    statesReviewed = true;
    try {await save();}catch(_){statesReviewed=false;rethrow;}
    publish();
  }

  Future<void> buildPlan() async {
    if (!statesReviewed || states == null) {
      throw StateError('Durum incelemesi bekleniyor.');
    }
    await _call('plan');
  }

  Future<void> editDescription(String id, String text) async {
    if (busy || outline == null) throw StateError('Olaylar düzenlenemiyor.');
    for (final e in [
      ...outline!['commonEvents'],
      for (final a in outline!['alternatives']) ...a['events'],
      ...outline!['closingEvents'],
    ]) {
      if (e['id'] == id && e['description'] != text) {
        history.add({'revision': 'description', 'eventId': id,
          'reason': 'Uygulamada eylem açıklaması düzenlendi',
          'before': e['description'], 'after': text, 'at': DateTime.now().toIso8601String()});
        e['description'] = text;
        await _invalidateRevision();
        return;
      }
    }
  }

  Future<void> separateClosures(String reason) async {
    if (busy || outline == null || reason.trim().isEmpty) {
      throw StateError('Ayrı kapanış için bir taslak ve gerekçe gerekli.');
    }
    final shared = outline!['closingEvents'] as List;
    if (shared.isEmpty) return;
    final alternatives = outline!['alternatives'] as List;
    final usedIds = {
      for (final e in [...outline!['commonEvents'], ...shared,
        for (final a in alternatives) ...a['events']]) e['id'] as String,
    };
    final changes = <Map<String, Object>>[];
    for (var index = 0; index < alternatives.length; index++) {
      final branch = alternatives[index];
      for (final original in shared) {
        final clone = jsonDecode(jsonEncode(original)) as Map<String, dynamic>;
        final base = '${original['id']}_dal_${index + 1}';
        var id = base;
        var suffix = 2;
        while (!usedIds.add(id)) { id = '${base}_${suffix++}'; }
        clone['id'] = id;
        branch['events'].add(clone);
        changes.add({'from': original['id'] as String, 'to': id, 'branch': index + 1});
      }
    }
    outline!['closingEvents'] = <dynamic>[];
    history.add({'revision': 'separate_closures', 'reason': reason.trim(),
      'events': changes, 'at': DateTime.now().toIso8601String()});
    await _invalidateRevision();
  }

  Future<void> _invalidateRevision() async {
    // Original model raws/history remain. Downstream products lose validity.
    states = null;
    graph = null;
    plan = null;
    statesRaw = null;
    budget = null;
    error = null;
    budgetValid = false;
    reviewed = false;
    statesReviewed = false;
    statesAttempted = false;
    pending = null;
    await save();
    publish();
  }

  Future<void> newRun() async {
    if (busy) throw StateError('İstek bekleniyor.');
    final p = await preferences(),
        old = (await preferences()).getString(storageKey);
    if (old != null && !await p.setString('$storageKey:$scenarioId', old)) {
      throw StateError('Önceki çalışma arşivlenemedi.');
    }
    outline = null;
    states = null;
    graph = null;
    plan = null;
    budget = null;
    outlineRaw = null;
    statesRaw = null;
    error = null;
    pending = null;
    history.clear();
    outlineAttempted = false;
    statesAttempted = false;
    budgetValid = false;
    reviewed = false;
    statesReviewed = false;
    scenarioId = 'generated-staged-${DateTime.now().microsecondsSinceEpoch}';
    await save();
    publish();
  }
}
