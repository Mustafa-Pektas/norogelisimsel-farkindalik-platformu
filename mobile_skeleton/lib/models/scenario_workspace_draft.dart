import 'dart:convert';

import 'behavior_cards.dart';
import 'scenario_graph.dart';
import 'scenario_clip_plan.dart';
import 'scenario_generation_request.dart';
import 'scenario_generation_result.dart';
import 'scenario_age_group.dart';

/// Düzenlenebilir içerik ve varsa doğrulanmış graf/klip planı; iş durumu saklanmaz.
class ScenarioWorkspaceDraft {
  ScenarioWorkspaceDraft({required this.inputType, required this.scenarioJson,
    required this.graphJson, required this.ageText, required this.contextText,
    required this.instructionsText, this.behaviorId, this.cardVersion,
    this.generationRaw, this.responseRequest, this.responseScenarioId,
    this.ageGroup, this.savedPlan, this.acceptWeeklyRange,
    this.editorRequest, this.editorScenarioId, this.demoRaw = '',
    this.responseResult, this.editorResult, this.pendingResult,
    this.demoDraft = false, this.demoEdited = false, this.generationEdited = false}) {
    if (inputType != 'scenario' && inputType != 'graph') {
      throw const FormatException('Taslak girdi türü desteklenmiyor.');
    }
    if (behaviorId != null) {
      final cards = BehaviorCards.all.where((card) => card.id == behaviorId);
      if (cards.isEmpty || cards.single.cardVersion != cardVersion) {
        throw const FormatException('Taslağın davranış/kart sürümü güncel değil.');
      }
    } else if (cardVersion != null) {
      throw const FormatException('Taslağın kart kimliği eksik.');
    }
    if ((generationRaw != null) != (responseRequest != null) ||
        (responseRequest != null) != (responseScenarioId != null) ||
        (editorRequest != null) != (editorScenarioId != null) ||
        (demoDraft && editorRequest != null) ||
        responseScenarioId?.trim().isEmpty == true || editorScenarioId?.trim().isEmpty == true) {
      throw const FormatException('Taslağın ham cevap/kaynak ilişkisi geçersiz.');
    }
    if ((responseResult != null && (responseResult!.scenarioId != responseScenarioId ||
        responseResult!.rawResponse != generationRaw ||
        jsonEncode(responseResult!.request.toJson()) != jsonEncode(responseRequest?.toJson()))) ||
        (editorResult != null && (editorResult!.scenarioId != editorScenarioId ||
        jsonEncode(editorResult!.request.toJson()) != jsonEncode(editorRequest?.toJson())))) {
      throw const FormatException('Taslağın üretim kimliği/kaynağı uyuşmuyor.');
    }
  }

  final SavedClipWorkspace? savedPlan;
  /// Plan settings selected independently of immutable scenario provenance.
  /// Null means a historical record; restore its existing request/plan defaults.
  final bool? acceptWeeklyRange;
  final String inputType;
  final String scenarioJson;
  final String graphJson;
  final String ageText;
  final String contextText;
  final String instructionsText;
  final String? behaviorId;
  final String? cardVersion;
  final String? generationRaw;
  /// New age contract selected for future generation; absent on old drafts.
  final ScenarioAgeGroup? ageGroup;
  final String? responseScenarioId;
  final String? editorScenarioId;
  final ScenarioGenerationRequest? responseRequest;
  final ScenarioGenerationRequest? editorRequest;
  final String demoRaw;
  final bool demoDraft;
  final bool demoEdited;
  final bool generationEdited;
  final ScenarioGenerationResult? responseResult, editorResult, pendingResult;

  String toJsonString() => jsonEncode({
    'savedPlan': savedPlan?.toJson(),
    if (acceptWeeklyRange != null) 'acceptWeeklyRange': acceptWeeklyRange,
    'version': 1, 'inputType': inputType, 'scenarioJson': scenarioJson, 'graphJson': graphJson,
    'ageText': ageText, 'contextText': contextText, 'instructionsText': instructionsText,
    'behaviorId': behaviorId, 'cardVersion': cardVersion,
    'generationRaw': generationRaw, 'responseRequest': _requestJson(responseRequest),
    'ageGroup': ageGroup?.toJson(),
    'responseScenarioId': responseScenarioId, 'editorRequest': _requestJson(editorRequest),
    'editorScenarioId': editorScenarioId, 'generationEdited': generationEdited,
    'responseResult': responseResult?.toJson(), 'editorResult': editorResult?.toJson(),
    'pendingResult': pendingResult?.toJson(),
    'demoRaw': demoRaw, 'demoSource': 'local_d01_demo',
    'demoDraft': demoDraft, 'demoEdited': demoEdited,
  });

  factory ScenarioWorkspaceDraft.fromJsonString(String text) {
    final value = jsonDecode(text);
    if (value is! Map<String, dynamic> || value['version'] != 1 ||
        value['demoSource'] != 'local_d01_demo') {
      throw const FormatException('Kayıtlı taslak biçimi/sürümü desteklenmiyor.');
    }
    if (value.containsKey('acceptWeeklyRange') && value['acceptWeeklyRange'] is! bool) {
      throw const FormatException('Kayıtlı kabul aralığı seçimi geçersiz.');
    }
    String string(String key) {
      if (value[key] is! String) throw FormatException('Taslak alanı geçersiz: $key.');
      return value[key] as String;
    }
    String? optional(String key) {
      if (!value.containsKey(key) || (value[key] != null && value[key] is! String)) {
        throw FormatException('Taslak alanı geçersiz: $key.');
      }
      return value[key] as String?;
    }
    bool flag(String key) {
      if (value[key] is! bool) throw FormatException('Taslak alanı geçersiz: $key.');
      return value[key] as bool;
    }
    return ScenarioWorkspaceDraft(acceptWeeklyRange: value['acceptWeeklyRange'] as bool?, savedPlan: value['savedPlan'] == null ? null :
      SavedClipWorkspace.fromJson(value['savedPlan'] as Map<String, dynamic>), inputType: string('inputType'), scenarioJson: string('scenarioJson'),
      graphJson: string('graphJson'), ageText: string('ageText'), contextText: string('contextText'),
      instructionsText: string('instructionsText'), behaviorId: optional('behaviorId'),
      cardVersion: optional('cardVersion'), generationRaw: optional('generationRaw'),
      ageGroup: value['ageGroup'] == null ? null : ScenarioAgeGroup.fromJson(value['ageGroup']),
      responseRequest: _readRequest(value['responseRequest']), responseScenarioId: optional('responseScenarioId'),
      editorRequest: _readRequest(value['editorRequest']), editorScenarioId: optional('editorScenarioId'),
      generationEdited: flag('generationEdited'), demoRaw: string('demoRaw'),
      responseResult: _result(value['responseResult']), editorResult: _result(value['editorResult']),
      pendingResult: _result(value['pendingResult']),
      demoDraft: flag('demoDraft'), demoEdited: flag('demoEdited'));
  }
}

ScenarioGenerationResult? _result(Object? value) => value == null ? null :
    ScenarioGenerationResult.fromJson(Map<String, dynamic>.from(value as Map));

Map<String, Object?>? _requestJson(ScenarioGenerationRequest? request) => request?.toJson();

ScenarioGenerationRequest? _readRequest(dynamic value) {
  if (value == null) return null;
  if (value is Map<String,dynamic> && ['2.0', '3.0'].contains(value['requestVersion'])) {
    return ScenarioGenerationRequest.fromJson(value);
  }
  if (value is! Map<String, dynamic> || value['behaviorId'] is! String ||
      value['cardVersion'] is! String || value['ageMonths'] is! int ||
      value['sceneContext'] is! String ||
      (value['additionalInstructions'] != null && value['additionalInstructions'] is! String)) {
    throw const FormatException('Taslağın üretim isteği geçersiz.');
  }
  return ScenarioGenerationRequest(behaviorId: value['behaviorId'] as String,
    cardVersion: value['cardVersion'] as String, ageMonths: value['ageMonths'] as int,
    sceneContext: value['sceneContext'] as String,
    additionalInstructions: value['additionalInstructions'] as String?);
}


class SavedClipWorkspace {
  SavedClipWorkspace({required this.graph, required this.plan, required this.request,
    this.sourcePlanRaw, this.revision = 0}) {
    graph.validate();
    plan.validateAgainst(graph);
    plan.validateProduction(graph, request.production);
    plan.d01ObservationDurations(graph, requireTiming: true);
    plan.validateResponseTiming(graph);
    if (revision < 0 || (revision > 0 && sourcePlanRaw == null)) {
      throw const FormatException('Düzenlenmiş planın özgün kaynağı eksik.');
    }
    if (sourcePlanRaw != null) {
      final original = ScenarioClipPlan.fromJsonString(sourcePlanRaw!);
      original.validateAgainst(graph);
      original.validateProduction(graph, request.production);
      original.d01ObservationDurations(graph, requireTiming:true);
      original.validateResponseTiming(graph);
      _sameSchedule(original, plan);
      if (revision == 0 && jsonEncode(original.toJson()) != jsonEncode(plan.toJson())) {
        throw const FormatException('Kaynak plan değişikliği düzenlenmiş revizyon olarak işaretlenmeli.');
      }
    }
    if (graph.behaviorId != request.behaviorId || graph.cardVersion != request.cardVersion ||
        graph.ageGroup != request.ageGroup || graph.ageMonths != request.ageMonths ||
        jsonEncode(graph.behaviors.map((b) => b.toJson()).toList()) !=
          jsonEncode(request.behaviors.map((b) => b.toJson()).toList())) {
      throw const FormatException('Kayıtlı planın kaynak isteği uyuşmuyor.');
    }
  }
  final ScenarioGraph graph;
  final ScenarioClipPlan plan;
  final ScenarioGenerationRequest request;
  final String? sourcePlanRaw;
  final int revision;
  static void _sameSchedule(ScenarioClipPlan source, ScenarioClipPlan edited) {
    Map<String,dynamic> schedule(ScenarioClipPlan p) {
      final value = p.toJson();
      for (final field in ['authoringNote','continuityNotes','visualSuggestions']) { value.remove(field); }
      for (final clip in value['clips'] as List) {
        for (final field in ['plannedAction','initialState','finalState','productionPrompt','voiceoverInstructions']) {
          (clip as Map).remove(field);
        }
      }
      return value;
    }
    if (jsonEncode(schedule(source)) != jsonEncode(schedule(edited))) {
      throw const FormatException('Yalnız üretim metinleri düzenlenebilir; kimlik, sıra, süre, yaş ve D01 zamanlaması korunmalıdır.');
    }
  }
  SavedClipWorkspace editProduction(String json) {
    if (sourcePlanRaw == null) throw const FormatException('Özgün ham plan kaynağı yok; kaynaklı çalışma alanını içe aktarın.');
    final edited = ScenarioClipPlan.fromJsonString(json);
    _sameSchedule(plan, edited);
    return SavedClipWorkspace(graph:graph,plan:edited,request:request,
      sourcePlanRaw:sourcePlanRaw,revision:revision+1);
  }
  Map<String, dynamic> toJson() => {'graph': graph.toJson(), 'plan': jsonDecode(plan.toJsonString()), 'request': request.toJson(),
    if (sourcePlanRaw != null) 'sourcePlanRaw':sourcePlanRaw, if (revision > 0) 'revision':revision};
  factory SavedClipWorkspace.fromJson(Map<String, dynamic> value) => SavedClipWorkspace(
    sourcePlanRaw:value['sourcePlanRaw'] as String?, revision:(value['revision'] as int?) ?? 0,
    graph: ScenarioGraph.fromJsonString(jsonEncode(value['graph'])),
    plan: ScenarioClipPlan.fromJsonString(jsonEncode(value['plan'])),
    request: _readRequest(value['request'])!);
}
