import 'scenario_action_contract.dart' as actions;
import 'dart:convert';

import 'scenario_graph.dart';
import 'scenario_behavior_ref.dart';
import 'scenario_age_group.dart';

/// Kaynak beyanıdır; modelin çalıştığını veya olayın gözlendiğini doğrulamaz.
enum ScenarioInputSource { manualExample, modelOutput, editedModelOutput }

/// Alternatif anlatısı; çoklu aşamada outcomeKey tam yolun bitiş ilişkisini taşır.
class ScenarioInputAlternative {
  ScenarioInputAlternative({
    required this.title,
    required this.continuation,
    required this.ending,
    this.outcomeKey, this.events,
    List<String>? behaviorIds,
  }) : behaviorIds = behaviorIds == null ? null : List.unmodifiable(behaviorIds) {
    _text(title, 'Alternatif başlığı');
    _text(continuation, 'Alternatif devam metni');
    _text(ending, 'Alternatif bitiş metni');
  }

  factory ScenarioInputAlternative.fromJson(Map<String, dynamic> json) {
    _onlyFields(json, const {'title', 'continuation', 'ending', 'behaviorIds', 'outcomeKey', 'events'}, 'Alternatif');
    return ScenarioInputAlternative(
      title: _readText(json, 'title'),
      continuation: _readText(json, 'continuation'),
      ending: _readText(json, 'ending'),
      events: readEvents(json['events']),
      outcomeKey: json['outcomeKey'] == null ? null : _readText(json, 'outcomeKey'),
      behaviorIds: readScenarioBehaviorIds(json['behaviorIds'], optional: true),
    );
  }

  final String title;
  final String continuation;
  final String ending;
  final String? outcomeKey;
  final List<ScenarioScene>? events;
  final List<String>? behaviorIds;
}

class ScenarioStageBranch {
  ScenarioStageBranch({
    required this.branchType,
    required this.title,
    required this.continuation,
    this.ending,
  }) {
    _text(branchType, 'branchType');
    if (!['typical', 'atypical'].contains(branchType)) {
      throw const FormatException('branchType typical veya atypical olmalıdır.');
    }
    _text(title, 'title');
    _text(continuation, 'continuation');
    if (ending != null) _text(ending!, 'Aşama bitişi');
  }

  factory ScenarioStageBranch.fromJson(Map<String, dynamic> json) {
    _onlyFields(json, const {'branchType', 'title', 'continuation', 'ending'}, 'Aşama dalı');
    return ScenarioStageBranch(
      branchType: _readText(json, 'branchType'),
      title: _readText(json, 'title'),
      continuation: _readText(json, 'continuation'),
      ending: json['ending'] == null ? null : _readText(json, 'ending'),
    );
  }

  final String branchType;
  final String title;
  final String continuation;
  final String? ending;

  Map<String, dynamic> toJson() => {
    'branchType': branchType,
    'title': title,
    'continuation': continuation,
    if (ending != null) 'ending': ending,
  };
}

class ScenarioStage {
  ScenarioStage({
    required this.stageIndex,
    required this.behaviorId,
    required this.title,
    required this.prompt,
    required List<ScenarioStageBranch> branches,
  }) : branches = List.unmodifiable(branches) {
    _text(behaviorId, 'behaviorId');
    _text(title, 'title');
    _text(prompt, 'prompt');
    if (stageIndex < 1 || branches.length != 2 || branches.map((b) => b.branchType).toSet().length != 2) {
      throw const FormatException('Aşama pozitif stageIndex ve iki farklı dal içermelidir.');
    }
  }

  factory ScenarioStage.fromJson(Map<String, dynamic> json) {
    _onlyFields(json, const {'stageIndex', 'behaviorId', 'title', 'prompt', 'branches'}, 'Aşama');
    final rawBranches = json['branches'];
    if (rawBranches is! List) {
      throw const FormatException('branches bir liste olmalıdır.');
    }
    return ScenarioStage(
      stageIndex: _stageIndex(json['stageIndex']),
      behaviorId: _readText(json, 'behaviorId'),
      title: _readText(json, 'title'),
      prompt: _readText(json, 'prompt'),
      branches: [for (final b in rawBranches) ScenarioStageBranch.fromJson(_object(b, 'Aşama dalı'))],
    );
  }

  final int stageIndex;
  final String behaviorId;
  final String title;
  final String prompt;
  final List<ScenarioStageBranch> branches;

  static int _stageIndex(Object? value) {
    if (value is! int) throw const FormatException('stageIndex tam sayı olmalıdır.');
    return value;
  }

  Map<String, dynamic> toJson() => {
    'stageIndex': stageIndex,
    'behaviorId': behaviorId,
    'title': title,
    'prompt': prompt,
    'branches': [for (final b in branches) b.toJson()],
  };
}

class ScenarioNarrativeScene {
  ScenarioNarrativeScene({required this.title, required this.description, required List<String> behaviorIds})
      : behaviorIds = List.unmodifiable(behaviorIds) {
    _text(title, 'Sahne başlığı'); _text(description, 'Sahne anlatısı');
  }
  final String title, description;
  final List<String> behaviorIds;
  factory ScenarioNarrativeScene.fromJson(Map<String,dynamic> value) {
    _onlyFields(value, const {'title','description','behaviorIds'}, 'Anlatı sahnesi');
    return ScenarioNarrativeScene(title: _readText(value,'title'), description: _readText(value,'description'),
      behaviorIds: readScenarioBehaviorIds(value['behaviorIds'])!);
  }
}

/// Tek dallanma veya doğrusal 26 sahne anlatısı; serbest LLM cevabını ayrıştırmaz.
///
/// Bütün anlatı metinleri boşlukları dahil olduğu gibi saklanır. Kontroller
/// yapısaldır; olayların anlamsal doğruluğunu veya D01 uygunluğunu onaylamaz.
class ScenarioInput {
  ScenarioInput({
    required this.schemaVersion,
    required this.scenarioId,
    required this.title,
    required this.language,
    this.ageMonths,
    this.ageGroup,
    required this.behaviorId,
    required this.cardVersion,
    required this.source,
    required this.commonStart,
    required List<ScenarioInputAlternative> alternatives,
    List<ScenarioBehaviorRef>? behaviors, this.structure = 'branched', List<String>? commonBehaviorIds,
    List<ScenarioNarrativeScene> linearScenes = const [],
    List<ScenarioStage>? stages, this.eventStructureVersion, this.commonEvents, this.closingEvents, this.continuity, this.clipProfile,
  }) : alternatives = List.unmodifiable(alternatives), linearScenes = List.unmodifiable(linearScenes),
       commonBehaviorIds = commonBehaviorIds == null ? null : List.unmodifiable(commonBehaviorIds),
       stages = stages == null ? null : List.unmodifiable(stages),
       behaviors = List.unmodifiable(behaviors ?? [ScenarioBehaviorRef(behaviorId: behaviorId, cardVersion: cardVersion)]) {
    _text(schemaVersion, 'schemaVersion');
    if (schemaVersion != ScenarioGraph.currentSchemaVersion && schemaVersion != '1.1' && schemaVersion != '1.2') {
      throw FormatException('Desteklenmeyen şema sürümü: $schemaVersion.');
    }
    _text(scenarioId, 'scenarioId');
    _text(title, 'title');
    _text(language, 'language');
    _text(behaviorId, 'behaviorId');
    _text(cardVersion, 'cardVersion');
    for (final ref in this.behaviors) {
      _text(ref.behaviorId, 'Davranış referansı'); _text(ref.cardVersion, 'Kart sürümü');
    }
    _text(commonStart, 'commonStart');
    if (schemaVersion == '1.2') {
      if (ageGroup == null || ageMonths != null) {
        throw const FormatException('1.2 senaryosu yalnız sürümlü ageGroup taşımalıdır.');
      }
    } else if (ageMonths == null || ageMonths! <= 0 || ageGroup != null) {
      throw const FormatException('Eski şema pozitif ageMonths taşımalıdır.');
    }
    if (structure == 'branched' && this.alternatives.isEmpty) {
      throw const FormatException(
        'alternatives en az bir alternatif içermelidir.',
      );
    }
    if (!['branched','linear','linear26'].contains(structure) ||
        (structure == 'linear26' && (!['1.1', '1.2'].contains(schemaVersion) || this.linearScenes.length != 26 || this.alternatives.isNotEmpty)) ||
        (structure == 'linear' && (!['1.1', '1.2'].contains(schemaVersion) || this.linearScenes.length < 2 || this.alternatives.isNotEmpty)) ||
        (structure == 'branched' && this.linearScenes.isNotEmpty)) {
      throw const FormatException('Anlatı düzeni/sahne sayısı uyuşmuyor; dal uydurulmadı.');
    }
    if (schemaVersion == '1.1' || schemaVersion == '1.2') {
      final selected = this.behaviors.map((ref) => ref.behaviorId).toSet();
      if (selected.length != this.behaviors.length || selected.isEmpty ||
          this.behaviors.first.behaviorId != behaviorId || this.behaviors.first.cardVersion != cardVersion) {
        throw const FormatException('Anlatı davranış listesi uyuşmuyor.');
      }
      final bindings = (structure == 'linear' || structure == 'linear26') ? this.linearScenes.map((s) => s.behaviorIds).toList()
        : [commonBehaviorIds, ...this.alternatives.map((a) => a.behaviorIds)];
      final covered = <String>{};
      for (final ids in bindings) {
        if (ids == null || ids.isEmpty || ids.toSet().length != ids.length || !selected.containsAll(ids)) {
          throw const FormatException('Anlatı sahnesinin davranışları eksik/geçersiz.');
        }
        covered.addAll(ids);
      }
      if (!covered.containsAll(selected)) throw const FormatException('Anlatı bütün seçilen davranışları kapsamıyor.');
    } else if (this.behaviors.length != 1 || structure != 'branched') {
      throw const FormatException('Çoklu/doğrusal içerik 1.1 şeması gerektirir.');
    }
    if (eventStructureVersion == null && structure == 'branched' && this.behaviors.length > 1) {
      if (this.stages == null || this.stages!.length != this.behaviors.length) {
        throw const FormatException('Çoklu davranış için stages zorunlu ve eksiksiz olmalıdır.');
      }
      for (var i = 0; i < this.stages!.length; i++) {
        if (this.stages![i].stageIndex != i + 1 || this.stages![i].behaviorId != this.behaviors[i].behaviorId) {
          throw const FormatException('stages davranış sırası veya stageIndex uyuşmuyor.');
        }
      }
      var paths = <String>[''];
      for (final ref in this.behaviors) {
        paths = [for (final key in paths) ...['$key+${ref.behaviorId}', '$key-${ref.behaviorId}']];
      }
      final expected = paths.toSet();
      if (this.alternatives.length != expected.length) {
        throw const FormatException('outcomeKey: her tam yol için bir bitiş gerekir.');
      }
      for (final alternative in this.alternatives) {
        if (!expected.remove(alternative.outcomeKey) || alternative.behaviorIds?.length != this.behaviors.length) {
          throw const FormatException('outcomeKey eksik, yinelenmiş veya geçersiz.');
        }
      }
    } else if (this.stages != null) {
      throw const FormatException('stages yalnız çoklu dallı anlatıda kullanılabilir.');
    }
    if (eventStructureVersion != null) {
      eventGraph();
    } else if (commonEvents != null || closingEvents != null || continuity != null || this.alternatives.any((a) => a.events != null)) {
      throw const FormatException('Olay listeleri sürüm gerektirir.');
    }
  }

  ScenarioGraph eventGraph() {
    final scenes = <ScenarioScene>[];
    final transitions = <ScenarioTransition>[];
    final endIds = <String>[];
      final common = commonEvents, closing = closingEvents;
      if (!['1.0','2.0'].contains(eventStructureVersion) || structure != 'branched' || common == null || common.isEmpty || closing == null ||
          alternatives.any((a) => a.events == null || a.events!.isEmpty) || closing.any((e) => e.eventPhase != 'closure')) {
        throw const FormatException('Olay sözleşmesi eksik/geçersiz; anlatı otomatik bölünmedi.');
      }
      void link(ScenarioScene a, ScenarioScene b, [String? label]) {
        transitions.add(ScenarioTransition(fromSceneId:a.id,toSceneId:b.id,description:label ?? b.title ?? b.description,label:label));
      }
      void chain(List<ScenarioScene> events) {
        scenes.addAll(events);
        for (var i=1;i<events.length;i++) { link(events[i-1],events[i]); }
      }
      if (common.take(common.length-1).any((e) => e.eventPhase == 'name_call') || alternatives.any((a) => a.events!.skip(1).any((e) => e.eventPhase == 'name_call'))) throw const FormatException('Çağrı ortak olayların sonunda veya alternatifin başında olmalı.');
      chain(common);
      for (final a in alternatives) {
        chain(a.events!); link(common.last,a.events!.first,a.title);
        if (closing.isNotEmpty) { link(a.events!.last,closing.first); }
        else { endIds.add(a.events!.last.id); }
      }
      chain(closing);
      if (closing.isNotEmpty) endIds.add(closing.last.id);

    return ScenarioGraph(schemaVersion:schemaVersion,scenarioId:scenarioId,title:title,language:language,
      ageMonths:ageMonths,ageGroup:ageGroup,behaviorId:behaviorId,cardVersion:cardVersion,behaviors:behaviors,
      eventStructureVersion:eventStructureVersion,continuity:continuity,clipProfile:clipProfile,startSceneId:commonEvents!.first.id,scenes:scenes,
      transitions:transitions,endSceneIds:endIds,
      authoringNote:'Kaynak: ${source.name}; açık olay sıralarından dönüştürülen üretim taslağı. Gözlenmiş video değildir.');
  }

  factory ScenarioInput.fromJson(Map<String, dynamic> json) {
    final schemaVersion = json['schemaVersion'];
    if (['1.1', '1.2'].contains(schemaVersion) && json['behaviors'] == null) {
      throw FormatException('$schemaVersion senaryo girdisinde davranış referansları zorunludur.');
    }
    _onlyFields(json, const {
      'schemaVersion',
      'scenarioId',
      'title',
      'language',
      'ageMonths',
      'ageGroup',
      'behaviorId',
      'cardVersion',
      'source',
      'commonStart',
      'alternatives',
      'behaviors', 'structure', 'commonBehaviorIds', 'linearScenes',
      'stages', 'eventStructureVersion', 'commonEvents', 'closingEvents', 'continuity', 'clipProfile',
    }, 'Senaryo girdisi');
    final age = json['ageMonths'];
    final ageGroup = schemaVersion == '1.2' ? ScenarioAgeGroup.fromJson(json['ageGroup']) : null;
    if (schemaVersion == '1.2' && json.containsKey('ageMonths')) {
      throw const FormatException('1.2 şemasında ageMonths kullanılamaz; sürümlü ageGroup gereklidir.');
    }
    if (schemaVersion != '1.2' && age is! int) {
      throw const FormatException('Eski şemada ageMonths eksik veya tam sayı değil.');
    }
    if (schemaVersion != '1.2' && json.containsKey('ageGroup')) {
      throw const FormatException('Eski şemada ageGroup kullanılamaz; ageMonths gereklidir.');
    }
    final sourceText = _readText(json, 'source');
    final source = switch (sourceText) {
      'manual_example' => ScenarioInputSource.manualExample,
      'model_output' => ScenarioInputSource.modelOutput,
      'model_output_edited' => ScenarioInputSource.editedModelOutput,
      _ => throw const FormatException(
        'source manual_example, model_output veya model_output_edited olmalıdır.',
      ),
    };
    final rawAlternatives = json['alternatives'];
    if (rawAlternatives is! List) {
      throw const FormatException('alternatives bir liste olmalıdır.');
    }
    final alternatives = <ScenarioInputAlternative>[];
    for (var i = 0; i < rawAlternatives.length; i++) {
      final entry = _object(rawAlternatives[i], 'alternatives[$i]');
      try {
        alternatives.add(ScenarioInputAlternative.fromJson(entry));
      } on FormatException catch (error) {
        throw FormatException('alternatives[$i]: ${error.message}');
      }
    }
    final rawStages = json['stages'];
    if (rawStages != null && rawStages is! List) {
      throw const FormatException('stages liste olmalıdır.');
    }
    final stages = rawStages is List
        ? [for (final s in rawStages) ScenarioStage.fromJson(_object(s, 'Aşama'))]
        : null;
    return ScenarioInput(
      schemaVersion: _readText(json, 'schemaVersion'),
      scenarioId: _readText(json, 'scenarioId'),
      title: _readText(json, 'title'),
      language: _readText(json, 'language'),
      ageMonths: age as int?,
      ageGroup: ageGroup,
      behaviorId: _readText(json, 'behaviorId'),
      cardVersion: _readText(json, 'cardVersion'),
      source: source,
      commonStart: _readText(json, 'commonStart'),
      alternatives: alternatives,
      behaviors: readScenarioBehaviors(json['behaviors']),
      structure: json['structure'] as String? ?? 'branched',
      commonBehaviorIds: readScenarioBehaviorIds(json['commonBehaviorIds'], optional: true),
      linearScenes: [for (final entry in json['linearScenes'] as List? ?? [])
        ScenarioNarrativeScene.fromJson(_object(entry, 'Anlatı sahnesi'))],
      stages: stages, eventStructureVersion: json['eventStructureVersion'] as String?,continuity:actions.freezeActionMap(json['continuity']),
      clipProfile: json['clipProfile'] == null ? null : _readText(json, 'clipProfile'),
      commonEvents: readEvents(json['commonEvents']), closingEvents: readEvents(json['closingEvents']),
    );
  }

  factory ScenarioInput.fromJsonString(String value) {
    dynamic decoded;
    try {
      decoded = jsonDecode(value);
    } on FormatException catch (error) {
      throw FormatException('Senaryo JSON okunamadı: ${error.message}');
    }
    return ScenarioInput.fromJson(_object(decoded, 'Senaryo JSON kökü'));
  }

  final String schemaVersion;
  final String scenarioId;
  final String title;
  final String language;
  final int? ageMonths;
  final ScenarioAgeGroup? ageGroup;
  final String behaviorId;
  final String cardVersion;
  final ScenarioInputSource source;
  final String commonStart;
  final List<ScenarioInputAlternative> alternatives;
  final List<ScenarioBehaviorRef> behaviors;
  final String structure;
  final List<String>? commonBehaviorIds;
  final List<ScenarioNarrativeScene> linearScenes;
  final List<ScenarioStage>? stages;
  final String? eventStructureVersion;
  final Map<String,dynamic>? continuity;
  final String? clipProfile;
  final List<ScenarioScene>? commonEvents, closingEvents;
}

void _text(String value, String field) {
  if (value.trim().isEmpty) {
    throw FormatException('$field boş olamaz.');
  }
}

String _readText(Map<String, dynamic> json, String field) {
  final value = json[field];
  if (value is! String) {
    throw FormatException('$field metin olmalıdır ve eksik bırakılamaz.');
  }
  _text(value, field);
  return value;
}

Map<String, dynamic> _object(dynamic value, String field) {
  if (value is! Map<String, dynamic>) {
    throw FormatException('$field bir JSON nesnesi olmalıdır.');
  }
  return value;
}

void _onlyFields(
  Map<String, dynamic> json,
  Set<String> allowed,
  String context,
) {
  final unknown = json.keys.where((key) => !allowed.contains(key)).toList();
  if (unknown.isNotEmpty) {
    throw FormatException(
      '$context desteklenmeyen alan içeriyor: ${unknown.join(', ')}.',
    );
  }
}

List<ScenarioScene>? readEvents(Object? raw) {
  if (raw == null) return null;
  if (raw is! List) throw const FormatException('Olay listesi gerekli.');
  return List.unmodifiable(raw.map((e) {
    final value = _object(e,'Olay');
    _onlyFields(value, {'id','title','description','behaviorIds','eventPhase','production'}, 'Olay');
    if (value['eventPhase'] is! String || value['title'] is! String || value['behaviorIds'] is! List) {
      throw const FormatException('Olay fazı, başlığı ve davranış ilişkisi gerekli.');
    }
    return ScenarioScene.fromJson(value);
  }));
}
