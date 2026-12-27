import 'scenario_action_contract.dart' as actions;
import 'dart:convert';
import 'scenario_behavior_ref.dart';
import 'scenario_age_group.dart';

/// Planlanan bir sahne; gözlenmiş bir davranış veya video etiketi değildir.
class ScenarioScene {
  ScenarioScene({
    required this.id,
    required this.description,
    this.title,
    this.summary, this.eventPhase, Map<String,dynamic>? production,
    List<String>? behaviorIds,
  }) : production = actions.freezeActionMap(production), behaviorIds = behaviorIds == null ? null : List.unmodifiable(behaviorIds) {
    _requireText(id, 'Sahne kimliği');
    _requireText(description, 'Sahne açıklaması ($id)');
  }

  factory ScenarioScene.fromJson(Map<String, dynamic> json) {
    return ScenarioScene(
      id: _readString(json, 'id'),
      description: _readString(json, 'description'),
      title: _readOptionalString(json, 'title'),
      summary: _readOptionalString(json, 'summary'), eventPhase: _readOptionalString(json, 'eventPhase'),
      production: actions.freezeActionMap(json['production']),
      behaviorIds: readScenarioBehaviorIds(json['behaviorIds'], optional: true),
    );
  }

  final String id;
  final String description;
  // Yalnızca görünüm metinleri; açıklamanın ve olayın yerini almaz.
  final String? title;
  final String? summary;
  final String? eventPhase;
  final Map<String,dynamic>? production;
  final List<String>? behaviorIds;

  Map<String, dynamic> toJson() => {
    'id': id,
    'description': description,
    if (title != null) 'title': title,
    if (summary != null) 'summary': summary,
    if (eventPhase != null) 'eventPhase': eventPhase,
    if (production != null) 'production': production,
    if (behaviorIds != null) 'behaviorIds': behaviorIds,
  };
}

/// Bir alternatif devam. Dalı kimin/nasıl seçeceğini belirlemez.
class ScenarioTransition {
  ScenarioTransition({
    required this.fromSceneId,
    required this.toSceneId,
    required this.description,
    this.label,
  }) {
    _requireText(fromSceneId, 'Geçişin kaynak sahne kimliği');
    _requireText(toSceneId, 'Geçişin hedef sahne kimliği');
    _requireText(description, 'Geçiş açıklaması ($fromSceneId → $toSceneId)');
  }

  factory ScenarioTransition.fromJson(Map<String, dynamic> json) {
    return ScenarioTransition(
      fromSceneId: _readString(json, 'fromSceneId'),
      toSceneId: _readString(json, 'toSceneId'),
      description: _readString(json, 'description'),
      label: _readOptionalString(json, 'label'),
    );
  }

  final String fromSceneId;
  final String toSceneId;
  final String description;
  final String? label;

  Map<String, dynamic> toJson() => {
    'fromSceneId': fromSceneId,
    'toSceneId': toSceneId,
    'description': description,
    if (label != null) 'label': label,
  };
}

/// Video promptlarından, analiz sonuçlarından ve Flutter'dan bağımsız taslak.
///
/// Yaş ay cinsindendir. Sahne kimlikleri graf içinde benzersizdir. Referanslar
/// bu kimliklerle birebir eşleşir. Birden fazla yol ve çıkışı olan döngüler
/// desteklenir; bütün sahneler erişilebilir ve bir bitişe ulaşabilir olmalıdır.
/// Bitiş sahneleri terminaldir: bu sahnelerden çıkış geçişi tanımlanmaz.
///
/// Kurucu ve JSON okuyucuları geçersiz veride [FormatException] üretir.
/// Listeler değiştirilemez; kurucudan sonra bağlantılar bozulamaz.
class ScenarioGraph {
  ScenarioGraph({
    required this.schemaVersion,
    required this.scenarioId,
    required this.title,
    required this.language,
    this.ageMonths,
    this.ageGroup,
    required this.behaviorId,
    required this.cardVersion,
    required this.startSceneId,
    required List<ScenarioScene> scenes,
    required List<ScenarioTransition> transitions,
    required List<String> endSceneIds,
    this.authoringNote, this.eventStructureVersion, Map<String,dynamic>? continuity,
    this.clipProfile,
    List<ScenarioBehaviorRef>? behaviors,
  }) : continuity=actions.freezeActionMap(continuity), scenes = List.unmodifiable(scenes),
       behaviors = List.unmodifiable(behaviors ?? [ScenarioBehaviorRef(behaviorId: behaviorId, cardVersion: cardVersion)]),
       transitions = List.unmodifiable(transitions),
       endSceneIds = List.unmodifiable(endSceneIds) {
    validate();
  }

  factory ScenarioGraph.fromJson(Map<String, dynamic> json) {
    if (['1.1', '1.2'].contains(json['schemaVersion']) && json['behaviors'] == null) {
      throw const FormatException('Yeni graf şemalarında davranış referansları zorunludur.');
    }
    final note = json['authoringNote'];
    if (note != null && note is! String) {
      throw const FormatException('authoringNote metin olmalıdır.');
    }
    final schema = json['schemaVersion'];
    final age = json['ageMonths'];
    final ageGroup = schema == '1.2' ? ScenarioAgeGroup.fromJson(json['ageGroup']) : null;
    if (schema == '1.2' && json.containsKey('ageMonths')) {
      throw const FormatException('1.2 grafında ageMonths kullanılamaz; sürümlü ageGroup gereklidir.');
    }
    if (schema != '1.2' && age is! int) {
      throw const FormatException('Eski graf şemasında ageMonths eksik veya tam sayı değil.');
    }
    if (schema != '1.2' && json.containsKey('ageGroup')) {
      throw const FormatException('Eski graf şemasında ageGroup kullanılamaz; ageMonths gereklidir.');
    }
    final rawScenes = _readList(json, 'scenes');
    final rawTransitions = _readList(json, 'transitions');
    final rawEnds = _readList(json, 'endSceneIds');
    return ScenarioGraph(
      schemaVersion: _readString(json, 'schemaVersion'),
      scenarioId: _readString(json, 'scenarioId'),
      title: _readString(json, 'title'),
      language: _readString(json, 'language'),
      ageMonths: age as int?,
      ageGroup: ageGroup,
      behaviorId: _readString(json, 'behaviorId'),
      cardVersion: _readString(json, 'cardVersion'),
      behaviors: readScenarioBehaviors(json['behaviors']),
      startSceneId: _readString(json, 'startSceneId'),
      scenes: [
        for (var i = 0; i < rawScenes.length; i++)
          ScenarioScene.fromJson(_readObject(rawScenes[i], 'scenes[$i]')),
      ],
      transitions: [
        for (var i = 0; i < rawTransitions.length; i++)
          ScenarioTransition.fromJson(
            _readObject(rawTransitions[i], 'transitions[$i]'),
          ),
      ],
      endSceneIds: [
        for (var i = 0; i < rawEnds.length; i++)
          _readStringValue(rawEnds[i], 'endSceneIds[$i]'),
      ],
      authoringNote: note as String?, eventStructureVersion: json['eventStructureVersion'] as String?, continuity: actions.freezeActionMap(json['continuity']),
      clipProfile: _readOptionalString(json, 'clipProfile'),
    );
  }

  factory ScenarioGraph.fromJsonString(String source) {
    dynamic decoded;
    try {
      decoded = jsonDecode(source);
    } on FormatException catch (error) {
      throw FormatException('JSON okunamadı: ${error.message}');
    }
    return ScenarioGraph.fromJson(_readObject(decoded, 'Senaryo JSON kökü'));
  }

  static const currentSchemaVersion = '1.0';
  static const ageGroupSchemaVersion = '1.2';

  final String schemaVersion;
  final String scenarioId;
  final String title;
  final String language;
  final int? ageMonths;
  final ScenarioAgeGroup? ageGroup;
  final String behaviorId;
  final String cardVersion;
  final List<ScenarioBehaviorRef> behaviors;
  bool hasBehavior(String id) => behaviors.any((ref) => ref.behaviorId == id);
  List<String> behaviorIdsFor(ScenarioScene scene) => scene.behaviorIds ?? behaviors.map((ref) => ref.behaviorId).toList();
  final String startSceneId;
  final List<ScenarioScene> scenes;
  final List<ScenarioTransition> transitions;
  final List<String> endSceneIds;

  /// Örneğin elle hazırlanmış olduğu ve olayların yalnızca planlandığı bilgisi.
  final String? authoringNote;
  final String? eventStructureVersion;
  final Map<String,dynamic>? continuity;
  final String? clipProfile;
  bool get isSegment45s => clipProfile == 'segment_45s';
  int get profileMaxClipDurationS => isSegment45s ? 45 : 8;

  /// Explicit event paths only; no prose inference. Legacy graphs retain their rules.
  List<List<String>> eventPaths({int? maxClipDurationS}) {
    const phases = ['preparation','play','name_call','response_observation','continuation','closure'];
    if (!['1.0','2.0'].contains(eventStructureVersion) || scenes.any((s) => !phases.contains(s.eventPhase))) {
      throw const FormatException('Yapılandırılmış olay sürümü/fazı geçersiz.');
    }
    final byId = {for (final s in scenes) s.id:s};
    final result = <List<String>>[];
    void walk(String id, List<String> prefix) {
      if (prefix.contains(id) || !byId.containsKey(id)) throw const FormatException('Olay döngüsü veya eksik olay.');
      final path = [...prefix,id];
      final next = transitions.where((e) => e.fromSceneId == id).map((e) => e.toSceneId).toList();
      if (endSceneIds.contains(id)) {
        if (next.isNotEmpty || byId[id]!.eventPhase != 'closure' || result.length >= 1000) {
          throw const FormatException('Olay yolu kapanışla bitmeli; en fazla 1000 yol.');
        }
        if (path.any((id) => behaviorIdsFor(byId[id]!).contains('D01'))) {
          final calls = path.where((id) => byId[id]!.eventPhase == 'name_call').toList();
          final obs = path.where((id) => byId[id]!.eventPhase == 'response_observation').toList();
          if (calls.length != 1 || obs.isEmpty) throw const FormatException('D01 yolunda tek çağrı ve gözlem gerekli.');
          final ci = path.indexOf(calls.single);
          for (var i=0;i<obs.length;i++) {
            if (ci+1+i >= path.length || path[ci+1+i] != obs[i]) throw const FormatException('Gözlem çağrıdan hemen sonra kesintisiz gelmeli.');
          }
          for (final id in [...calls,...obs]) {
            final ids = behaviorIdsFor(byId[id]!);
            if (ids.length != 1 || ids.single != 'D01') throw const FormatException('D01 çağrı/gözlem başka görevle birleştirilemez.');
          }
        } else if (path.any((id) => ['name_call','response_observation'].contains(byId[id]!.eventPhase))) {
          throw const FormatException('Çağrı/gözlem D01 ilişkisi gerektirir.');
        }
        result.add(path); return;
      }
      if (next.isEmpty || next.toSet().length != next.length) throw const FormatException('Olay bitişi eksik veya bağlantı tekrarlı.');
      for (final n in next) { walk(n,path); }
    }
    walk(startSceneId,[]);
    if (result.expand((p) => p).toSet().length != scenes.length) throw const FormatException('Erişilemeyen/tekrarlı olay.');
    if(eventStructureVersion=='2.0') actions.validateActionGraph(toJson(),result,maxClipDurationS:maxClipDurationS??profileMaxClipDurationS);
    return result;
  }

  void validate() {
    _requireText(schemaVersion, 'Şema sürümü');
    if (schemaVersion != currentSchemaVersion && schemaVersion != '1.1' && schemaVersion != ageGroupSchemaVersion) {
      throw FormatException('Desteklenmeyen şema sürümü: $schemaVersion.');
    }
    _requireText(scenarioId, 'Senaryo kimliği');
    _requireText(title, 'Başlık');
    _requireText(language, 'Dil');
    _requireText(behaviorId, 'Davranış kimliği');
    _requireText(cardVersion, 'Davranış kartı sürümü');
    if (behaviors.isEmpty || behaviors.first.behaviorId != behaviorId || behaviors.first.cardVersion != cardVersion ||
        behaviors.map((ref) => ref.behaviorId).toSet().length != behaviors.length ||
        (behaviors.length > 1 && !['1.1', ageGroupSchemaVersion].contains(schemaVersion))) {
      throw const FormatException('Grafın davranış listesi/sürümü uyuşmuyor.');
    }
    final covered = <String>{};
    for (final ref in behaviors) {
      _requireText(ref.behaviorId, 'Davranış referansı');
      _requireText(ref.cardVersion, 'Kart referansı sürümü');
    }
    for (final scene in scenes) {
      final ids = behaviorIdsFor(scene);
      if ((schemaVersion != '1.0' && scene.behaviorIds == null) || ids.isEmpty ||
          ids.toSet().length != ids.length || ids.any((id) => !hasBehavior(id))) {
        throw const FormatException('Sahnenin davranış ilişkisi geçersiz.');
      }
      covered.addAll(ids);
    }
    if (scenes.isNotEmpty && !covered.containsAll(behaviors.map((ref) => ref.behaviorId))) {
      throw const FormatException('Graf seçilen davranışların tümünü kapsamıyor.');
    }
    _requireText(startSceneId, 'Başlangıç sahnesi kimliği');
    if (authoringNote != null) _requireText(authoringNote!, 'Taslak notu');
    if (schemaVersion == ageGroupSchemaVersion) {
      if (ageGroup == null || ageMonths != null) {
        throw const FormatException('1.2 grafı yalnız sürümlü ageGroup taşımalıdır.');
      }
    } else if (ageMonths == null || ageMonths! <= 0 || ageGroup != null) {
      throw const FormatException('Eski graf şeması pozitif ageMonths taşımalıdır.');
    }
    if (scenes.isEmpty) {
      throw const FormatException('Graf en az bir sahne içermelidir.');
    }

    final ids = <String>{};
    for (final scene in scenes) {
      if (!ids.add(scene.id)) {
        throw FormatException('Tekrarlı sahne kimliği: ${scene.id}.');
      }
    }
    void requireScene(String id, String context) {
      if (!ids.contains(id)) {
        throw FormatException('$context mevcut bir sahneye bağlanmıyor: $id.');
      }
    }

    requireScene(startSceneId, 'Başlangıç');
    if (endSceneIds.isEmpty) {
      throw const FormatException('En az bir bitiş sahnesi tanımlanmalıdır.');
    }
    final ends = <String>{};
    for (final id in endSceneIds) {
      _requireText(id, 'Bitiş sahnesi kimliği');
      requireScene(id, 'Bitiş');
      if (!ends.add(id)) {
        throw FormatException('Tekrarlı bitiş sahnesi kimliği: $id.');
      }
    }

    final outgoing = {for (final id in ids) id: <String>[]};
    final incoming = {for (final id in ids) id: <String>[]};
    for (var i = 0; i < transitions.length; i++) {
      final transition = transitions[i];
      requireScene(transition.fromSceneId, 'Geçiş[$i] kaynağı');
      requireScene(transition.toSceneId, 'Geçiş[$i] hedefi');
      if (ends.contains(transition.fromSceneId)) {
        throw FormatException(
          'Bitiş sahnesinden çıkış geçişi olamaz: ${transition.fromSceneId}.',
        );
      }
      outgoing[transition.fromSceneId]!.add(transition.toSceneId);
      incoming[transition.toSceneId]!.add(transition.fromSceneId);
    }

    final reached = _reachable([startSceneId], outgoing);
    final unreachable = ids.difference(reached);
    if (unreachable.isNotEmpty) {
      throw FormatException(
        'Başlangıçtan erişilemeyen sahneler: ${unreachable.join(', ')}.',
      );
    }
    final canFinish = _reachable(endSceneIds, incoming);
    final trapped = ids.difference(canFinish);
    if (trapped.isNotEmpty) {
      throw FormatException(
        'Bir bitişe ulaşamayan sahneler: ${trapped.join(', ')}.',
      );
    }
    if (clipProfile != null && clipProfile != 'short_8s' && clipProfile != 'segment_45s') {
      throw FormatException('Desteklenmeyen klip profili: $clipProfile.');
    }
    if (eventStructureVersion != null) {
      eventPaths();
    } else if (scenes.any((s) => s.eventPhase != null)) {
      throw const FormatException('Olay fazları sürüm gerektirir.');
    }
    if(eventStructureVersion!='2.0'&&(continuity!=null||scenes.any((s)=>s.production!=null))) {
      throw const FormatException('Action metadata requires eventStructureVersion 2.0.');
    }
  }

  Map<String, dynamic> toJson() => {
    'schemaVersion': schemaVersion,
    'scenarioId': scenarioId,
    'title': title,
    'language': language,
    if (ageGroup != null) 'ageGroup': ageGroup!.toJson() else 'ageMonths': ageMonths,
    'behaviorId': behaviorId,
    'cardVersion': cardVersion,
    if (schemaVersion != '1.0') 'behaviors': behaviors.map((ref) => ref.toJson()).toList(),
    'startSceneId': startSceneId,
    'scenes': [for (final scene in scenes) scene.toJson()],
    'transitions': [for (final transition in transitions) transition.toJson()],
    'endSceneIds': endSceneIds.toList(),
    if (authoringNote != null) 'authoringNote': authoringNote,
    if (eventStructureVersion != null) 'eventStructureVersion': eventStructureVersion,
    if (continuity != null) 'continuity': continuity,
    if (clipProfile == 'segment_45s') 'clipProfile': clipProfile,
  };

  String toJsonString({bool pretty = false}) =>
      (pretty ? const JsonEncoder.withIndent('  ') : const JsonEncoder())
          .convert(toJson());
}

Set<String> _reachable(
  Iterable<String> seeds,
  Map<String, List<String>> adjacency,
) {
  final seen = <String>{};
  final pending = seeds.toList();
  while (pending.isNotEmpty) {
    final id = pending.removeLast();
    if (seen.add(id)) pending.addAll(adjacency[id]!);
  }
  return seen;
}

void _requireText(String value, String field) {
  if (value.trim().isEmpty) {
    throw FormatException('$field boş olamaz.');
  }
}

String _readStringValue(dynamic value, String field) {
  if (value is! String) {
    throw FormatException('$field metin olmalıdır.');
  }
  return value;
}

String _readString(Map<String, dynamic> json, String field) =>
    _readStringValue(json[field], field);

String? _readOptionalString(Map<String, dynamic> json, String field) =>
    json[field] == null ? null : _readStringValue(json[field], field);

List<dynamic> _readList(Map<String, dynamic> json, String field) {
  final value = json[field];
  if (value is! List) {
    throw FormatException('$field liste olmalıdır.');
  }
  return value;
}

Map<String, dynamic> _readObject(dynamic value, String field) {
  if (value is! Map<String, dynamic>) {
    throw FormatException('$field JSON nesnesi olmalıdır.');
  }
  return value;
}
