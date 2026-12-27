import 'scenario_action_contract.dart' as actions;
import 'dart:convert';

import 'scenario_graph.dart';
import 'scenario_generation_request.dart';
import 'scenario_age_group.dart';
import 'behavior_cards.dart';

/// Üretim hedefidir; süre veya eylem gerçekleşmiş video kanıtı değildir.
class PlannedClip {
  PlannedClip({
    required this.id,
    required this.sceneId,
    required this.orderInScene,
    required this.targetDurationS,
    required this.plannedAction,
    required this.initialState,
    required this.finalState,
    required this.productionPrompt,
    this.voiceoverInstructions,
    this.extraStimulusStartS,
    double maxAllowedDurationS = 8,
  }) {
    for (final entry in {
      'Klip kimliği': id,
      'Sahne kimliği': sceneId,
      'Planlanan eylem': plannedAction,
      'Başlangıç durumu': initialState,
      'Bitiş durumu': finalState,
      'Üretim promptu': productionPrompt,
    }.entries) {
      _text(entry.value, entry.key);
    }
    if (voiceoverInstructions != null) {
      _text(voiceoverInstructions!, 'Seslendirme yönergeleri');
    }
    if (extraStimulusStartS != null && (!extraStimulusStartS!.isFinite || extraStimulusStartS! < 0 || extraStimulusStartS! > targetDurationS)) throw const FormatException('Invalid extra stimulus timing.');
    if (orderInScene <= 0) {
      throw FormatException('orderInScene pozitif tam sayı olmalıdır ($id).');
    }
    if (!targetDurationS.isFinite ||
        targetDurationS <= 0 ||
        targetDurationS > maxAllowedDurationS) {
      final maxText = maxAllowedDurationS == maxAllowedDurationS.roundToDouble()
          ? maxAllowedDurationS.round().toString()
          : maxAllowedDurationS.toString();
      throw FormatException(
        'Klip süresi 0’dan büyük, en fazla $maxText saniye olmalıdır ($id).',
      );
    }
  }

  factory PlannedClip.fromJson(Map<String, dynamic> json, {double maxAllowedDurationS = 8}) {
    final order = json['orderInScene'];
    final duration = json['targetDurationS'];
    if (order is! int) {
      throw const FormatException('orderInScene tam sayı olmalıdır.');
    }
    if (duration is! num) {
      throw const FormatException('targetDurationS sayı olmalıdır.');
    }
    return PlannedClip(
      id: _string(json, 'id'),
      sceneId: _string(json, 'sceneId'),
      orderInScene: order,
      targetDurationS: duration.toDouble(),
      plannedAction: _string(json, 'plannedAction'),
      initialState: _string(json, 'initialState'),
      finalState: _string(json, 'finalState'),
      productionPrompt: _string(json, 'productionPrompt'),
      extraStimulusStartS: (json['extraStimulusStartS'] as num?)?.toDouble(),
      voiceoverInstructions: json['voiceoverInstructions'] == null ? null : _string(json, 'voiceoverInstructions'),
      maxAllowedDurationS: maxAllowedDurationS,
    );
  }

  final String id;
  final String sceneId;

  /// Sahne içinde 1’den başlayan sıra; JSON listesinin sırasına bağlı değildir.
  final int orderInScene;
  final double targetDurationS;
  final String plannedAction;
  final String initialState;
  final String finalState;
  final String productionPrompt;
  final String? voiceoverInstructions;
  final double? extraStimulusStartS;

  Map<String, dynamic> toJson() => {
    'id': id,
    'sceneId': sceneId,
    'orderInScene': orderInScene,
    'targetDurationS': targetDurationS,
    'plannedAction': plannedAction,
    'initialState': initialState,
    'finalState': finalState,
    'productionPrompt': productionPrompt,
    if (extraStimulusStartS != null) 'extraStimulusStartS': extraStimulusStartS,
    if (voiceoverInstructions != null) 'voiceoverInstructions': voiceoverInstructions,
  };
}

/// Yalnız D01 için önerilen çağrı bitişi; ölçülmüş video etiketi değildir.
class D01PlannedCall {
  D01PlannedCall({required this.clipId, required this.callEndS}) {
    _text(clipId, 'D01 çağrı klibi');
    if (!callEndS.isFinite || callEndS <= 0) {
      throw const FormatException('D01 çağrı bitişi pozitif sayısal saniye olmalıdır.');
    }
  }
  final String clipId;
  final double callEndS;
  factory D01PlannedCall.fromJson(Map<String, dynamic> json) {
    final end = json['callEndS'];
    if (end is! num || json.keys.any((key) => !['clipId', 'callEndS'].contains(key))) {
      throw const FormatException('D01 çağrı zamanlaması geçersiz.');
    }
    return D01PlannedCall(clipId: _string(json, 'clipId'), callEndS: end.toDouble());
  }
  Map<String, dynamic> toJson() => {'clipId': clipId, 'callEndS': callEndS};
}

/// Grafı değiştirmeyen ayrı klip planı. Sahne yolları ve dallar grafın işidir.
/// [validateAgainst] bütün sahnelerin kapsandığını ve referansları denetler.
/// Bu kontroller promptun uygulanabilirliğini veya gerçek video sürekliliğini
/// doğrulamaz; eylem/durum metinleri insan incelemesi gerektirir.
class ScenarioClipPlan {
  ScenarioClipPlan({
    required this.schemaVersion,
    required this.planId,
    required this.scenarioId,
    required this.authoringNote,
    required this.continuityNotes,
    this.visualSuggestions,
    this.ageGroup,
    this.clipProfile,
    List<D01PlannedCall>? d01CallTiming,
    required List<PlannedClip> clips,
  }) : d01CallTiming = d01CallTiming == null ? null : List.unmodifiable(d01CallTiming),
       clips = List.unmodifiable(clips) {
    if (schemaVersion != currentSchemaVersion && schemaVersion != ageGroupSchemaVersion) {
      throw FormatException(
        'Desteklenmeyen klip planı şema sürümü: $schemaVersion.',
      );
    }
    if (clipProfile != null && !ScenarioProductionSettings.supportedClipProfiles.contains(clipProfile)) {
      throw FormatException('Desteklenmeyen klip profili: $clipProfile.');
    }
    _text(planId, 'Plan kimliği');
    _text(scenarioId, 'Senaryo kimliği');
    if ((schemaVersion == ageGroupSchemaVersion) != (ageGroup != null)) {
      throw const FormatException('Klip planı yaş grubu şema sürümüyle uyuşmuyor.');
    }
    _text(authoringNote, 'Taslak notu');
    _text(continuityNotes, 'Süreklilik notları');
    if (visualSuggestions != null) {
      _text(visualSuggestions!, 'Üretilmiş görsel öneriler');
    }
    if (clips.isEmpty) {
      throw const FormatException('Klip planı boş olamaz.');
    }
    final ids = <String>{};
    final orders = <String, Set<int>>{};
    final maxAllowedClipS = profileMaxClipDurationS;
    for (final clip in clips) {
      if (clip.targetDurationS > maxAllowedClipS) {
        throw FormatException(
          'Klip süresi 0’dan büyük, en fazla $maxAllowedClipS saniye olmalıdır (${clip.id}).',
        );
      }
      if (!ids.add(clip.id)) {
        throw FormatException('Tekrarlı klip kimliği: ${clip.id}.');
      }
      final sceneOrders = orders.putIfAbsent(clip.sceneId, () => <int>{});
      if (!sceneOrders.add(clip.orderInScene)) {
        throw FormatException(
          'Tekrarlı klip sırası: ${clip.sceneId}/${clip.orderInScene}.',
        );
      }
    }
    for (final entry in orders.entries) {
      for (var order = 1; order <= entry.value.length; order++) {
        if (!entry.value.contains(order)) {
          throw FormatException(
            'Klip sırası 1’den başlayıp kesintisiz ilerlemeli: ${entry.key}.',
          );
        }
      }
    }
  }

  factory ScenarioClipPlan.fromJson(Map<String, dynamic> json) {
    final raw = json['clips'];
    if (raw is! List) {
      throw const FormatException('clips liste olmalıdır.');
    }
    final timing = json['d01CallTiming'];
    if (timing != null && timing is! List) {
      throw const FormatException('d01CallTiming liste olmalıdır.');
    }
    final clipProfile = json['clipProfile'] == null ? null : _string(json, 'clipProfile');
    if (clipProfile != null && !ScenarioProductionSettings.supportedClipProfiles.contains(clipProfile)) {
      throw FormatException('Desteklenmeyen klip profili: $clipProfile.');
    }
    final maxClipDurationS = clipProfile == ScenarioProductionSettings.segment45sClipProfile ? 45.0 : 8.0;
    return ScenarioClipPlan(
      d01CallTiming: timing == null ? null : [for (final call in timing as List)
        D01PlannedCall.fromJson(_object(call, 'D01 çağrı'))],
      schemaVersion: _string(json, 'schemaVersion'),
      planId: _string(json, 'planId'),
      scenarioId: _string(json, 'scenarioId'),
      authoringNote: _string(json, 'authoringNote'),
      continuityNotes: _string(json, 'continuityNotes'),
      visualSuggestions: json['visualSuggestions'] == null ? null : _string(json, 'visualSuggestions'),
      ageGroup: json['ageGroup'] == null ? null : ScenarioAgeGroup.fromJson(json['ageGroup']),
      clipProfile: clipProfile,
      clips: [
        for (var i = 0; i < raw.length; i++)
          PlannedClip.fromJson(_object(raw[i], 'clips[$i]'), maxAllowedDurationS: maxClipDurationS),
      ],
    );
  }

  factory ScenarioClipPlan.fromJsonString(String source) {
    dynamic decoded;
    try {
      decoded = jsonDecode(source);
    } on FormatException catch (error) {
      throw FormatException('Klip planı JSON okunamadı: ${error.message}');
    }
    return ScenarioClipPlan.fromJson(_object(decoded, 'Klip planı JSON kökü'));
  }

  static const currentSchemaVersion = '1.0';
  static const ageGroupSchemaVersion = '1.1';
  final String schemaVersion;
  final String planId;
  final String scenarioId;
  final String authoringNote;
  final String continuityNotes;
  final String? visualSuggestions;
  final ScenarioAgeGroup? ageGroup;
  final String? clipProfile;
  bool get isSegment45s => clipProfile == ScenarioProductionSettings.segment45sClipProfile;
  int get profileMaxClipDurationS => isSegment45s ? 45 : 8;
  final List<PlannedClip> clips;
  final List<D01PlannedCall>? d01CallTiming;

  List<PlannedClip> clipsForScene(String sceneId) => List.unmodifiable(
    clips.where((clip) => clip.sceneId == sceneId).toList()
      ..sort((a, b) => a.orderInScene.compareTo(b.orderInScene)),
  );

  /// One still at t=0, separate from the clip's motion and end-state prompt.
  String initialImagePromptFor(PlannedClip clip, {bool english = false}) => english ? [
    'INITIAL IMAGE - SINGLE STILL FRAME: ${clip.id}',
    'Create one realistic still image for the exact starting frame of the first video.',
    'CHARACTER / ENVIRONMENT / CAMERA REFERENCE\n$continuityNotes',
    if (visualSuggestions != null) 'Visual design suggestions: $visualSuggestions',
    'EXACT INITIAL STATE\n${clip.initialState}',
    'Use the shared notes only for appearance, clothing, objects, room, lighting and framing. Ignore all later action, speech and future-clip references. The initial state determines poses, gaze and object positions.',
    'Do not start the action or depict its final state. One image only: no collage, panels, captions, speech bubbles, labels or watermark.',
  ].join('\n\n') : [
    'BAŞLANGIÇ GÖRSELİ — TEK KARE: ${clip.id}',
    'İlk videonun 0. saniyesi için tek bir durağan görsel oluştur.',
    'KARAKTER / ORTAM / KADRAJ REFERANSI\n$continuityNotes',
    if (visualSuggestions != null)
      'Planın görsel önerileri (başlangıç durumuyla çelişirse başlangıç durumunu koru): $visualSuggestions',
    'KAREDE GÖRÜLECEK BAŞLANGIÇ DURUMU\n${clip.initialState}',
    'Yukarıdaki ortak notlardan yalnız karakterlerin görünümü, kıyafet, nesneler, ortam, ışık ve kamera bilgisini kullan. Zamana, konuşmaya ve sonraki kliplere ait yönergeleri bu kareye uygulama. Pozlar, bakışlar ve nesne konumlarında başlangıç durumu belirleyicidir.',
    'Hareketi henüz başlatma; sonraki eylemi veya bitiş durumunu gösterme. Kolaj, çoklu kare, yazı veya konuşma balonu ekleme.',
  ].join('\n\n');

  String initialVideoPromptFor(PlannedClip clip, {bool english = false}) => english ? [
    'INPUT: The user-provided initial image for this clip.',
    'Use the supplied image as the exact first frame. Preserve identities, clothing, objects, room, lighting and framing. If it does not match the required initial state, stop for image review before generating.',
    combinedPromptFor(clip, english: true),
  ].join('\n\n') : [
    'GİRDİ: Kullanıcının bu klibin başlangıç görseli promptuyla oluşturup yüklediği görsel.',
    'Bu görseli ilk kare olarak kullan. Karakter kimliklerini, kıyafetleri, nesneleri, ortamı, ışığı ve kadrajı koru. Görsel başlangıç durumuyla uyuşmuyorsa üretimden önce görseli düzelt.',
    combinedPromptFor(clip),
  ].join('\n\n');

  List<String> _visualPromptParts(PlannedClip clip) => [
    'Shared character/environment continuity: $continuityNotes',
    if (visualSuggestions != null) 'Visual suggestions: $visualSuggestions',
    'Clip duration: ${clip.targetDurationS} s',
    'Initial state: ${clip.initialState}',
    'Action: ${clip.plannedAction}',
    'Final state: ${clip.finalState}',
    'Visual prompt: ${clip.productionPrompt}',
  ];

  String visualPromptFor(PlannedClip clip) => [
    ..._visualPromptParts(clip),
    'Generate visuals only; audio instructions are supplied separately.',
  ].join('\n\n');

  /// A rendering of the source fields and structured timing; never changes the plan.
  String combinedPromptFor(PlannedClip clip, {bool english = false}) {
    final calls=(d01CallTiming ?? <D01PlannedCall>[]).where((call)=>call.clipId==clip.id).toList();
    if(calls.length>1) throw const FormatException('Aynı klipte tekrarlı D01 çağrı kaydı var.');
    if (english) { return [
      'VIDEO PRODUCTION - ONE CLIP: ${clip.id}',
      'VISUALS\n${_visualPromptParts(clip).join('\n\n')}',
      'Begin in the Initial state, perform only this Action and finish in the Final state. Do not execute later clips early. For an extension, continue the accepted source video without a cut, replay or state reset; if the actual source state differs, stop for review.',
      'AUDIO / SPEECH / SILENCE\n${clip.voiceoverInstructions ?? 'Audio instructions are missing. Complete them before production; do not invent speech or silence.'}',
      'LOCAL AUDIO TIMING: this clip begins at 0 seconds and ends at ${clip.targetDurationS} seconds.',
      if (calls.isNotEmpty) ...[
        'The single D01 name call must finish at local ${calls.single.callEndS} seconds. Preserve its explicit start time from the audio instructions; do not invent another start time.',
        'The visual utterance and the audio instruction describe ONE event. Do not say the name twice or add a later call.',
      ] else if (d01CallTiming?.isNotEmpty == true)
        'No new D01 name call is planned in this clip. Do not voice references to a previous call or repeat its sound.',
      if (clip.extraStimulusStartS != null)
        'Planned separate additional stimulus begins at local ${clip.extraStimulusStartS} seconds. Its audio is determined by the source instructions; do not invent another cue.',
      'Follow the source speech or silence exactly. When silence is specified, add no speech, narrator, music or sound effects. Do not invent additional audio timing.',
    ].join('\n\n'); }
    return [
      'VIDEO ÜRETİMİ — TEK KLİP: ${clip.id}',
      'GÖRÜNTÜ\n${_visualPromptParts(clip).join('\n\n')}',
      'Başlangıç karesi yalnız Initial state durumundadır; Action ile ilerle ve Final state durumunda bitir. Sonraki kliplerin olaylarını başlangıca taşıma.',
      'SES / KONUŞMA / SESSİZLİK\n${clip.voiceoverInstructions ?? 'Ses yönergesi eksik. Üretimden önce tamamlayın; konuşma veya sessizlik uydurmayın.'}',
      'PLANLANAN SES ZAMANLAMASI — bu klibin başlangıcı 0 sn; klip aralığı 0–${clip.targetDurationS} sn.',
      if(calls.isNotEmpty) ...[
        'Planlanan D01 isim çağrısı bu klipte yalnız BİR KEZ: çağrıyı ilk ${calls.single.callEndS} sn içine sığdır ve tam ${calls.single.callEndS} sn işaretinde bitir. Başlangıç zamanı ses yönergesinde varsa koru; yoksa yeni bir kesin başlangıç saniyesi uydurma.',
        'Görüntüdeki seslenme ile ses yönergesindeki konuşma aynı tek olaydır; bunları iki çağrı olarak üretme. Çağrı bitişinden sonra yeni isim çağrısı ekleme.',
      ] else if(d01CallTiming?.isNotEmpty == true)
        'Bu klipte yeni D01 isim çağrısı planlanmadı. Geçmiş çağrıya verilen tepkiyi veya çağrı referansını tekrar seslendirme.',
      if(clip.extraStimulusStartS != null)
        'Planlanan ek uyaran başlangıcı: ${clip.extraStimulusStartS} sn. Bunun ses içerip içermediğini yukarıdaki ses yönergesi belirler; yeni ses olayı ekleme.',
      'Ses yönergesindeki konuşmayı veya sessizliği aynen uygula. Sessizlik belirtilmişse konuşma, anlatıcı, müzik veya ses efekti ekleme. Ayrıca belirtilmeyen ses başlangıç/bitiş zamanlarını uydurma.',
    ].join('\n\n');
  }

  Map<String, double> validateProduction(ScenarioGraph graph, ScenarioProductionSettings? production) {
    if (production != null && isSegment45s && !production.isSegment45s) {
      throw const FormatException('45 sn segment planı 8 sn klip profiliyle uyuşmuyor.');
    }
    if(graph.eventStructureVersion=='2.0') actions.validateActionPlan(graph.toJson(),toJson(),graph.eventPaths(),maxClipDurationS:production?.maxClipDurationS??profileMaxClipDurationS,targetDurationS:production?.targetDurationS);
    final result = <String, double>{};
    void walk(String id, List<String> prefix) {
      if (prefix.contains(id)) throw const FormatException('Cyclic production path.');
      final path = [...prefix, id];
      if (!graph.endSceneIds.contains(id)) {
        final edges = graph.transitions.where((e) => e.fromSceneId == id);
        if (edges.isEmpty) throw const FormatException('Path has no ending.');
        for (final e in edges) { walk(e.toSceneId, path); }
        return;
      }
      final seconds = path.expand(clipsForScene).fold<double>(0, (s,c) => s+c.targetDurationS);
      result[path.join(' -> ')] = seconds;
      if (production == null) return;
      final target = production.targetDurationS;
      final pad = production.maxClipDurationS;
      final bounded = target >= 120 && target <= 180;
      final rawLower = target - pad < 1 ? 1 : target - pad;
      final lower = production.acceptedDurationMinS ?? (bounded && target-pad < 120 ? 120 : rawLower);
      final upper = production.acceptedDurationMaxS ?? (bounded && target+pad > 180 ? 180 : target+pad);
      final tolerance = 2.220446049250313e-16 * (seconds.abs() > target ? seconds.abs() : target) * clips.length;
      if (seconds+tolerance < lower || seconds-tolerance > upper) {
        throw FormatException('Path duration $seconds s outside $lower-$upper s.');
      }
      if (clips.any((c) => c.targetDurationS > pad)) throw const FormatException('Clip exceeds requested limit.');
    }
    walk(graph.startSceneId, []);
    return Map.unmodifiable(result);
  }

  // Editing alignment only; no clinical response deadline is inferred.
  void validateResponseTiming(ScenarioGraph graph) {
    if (!graph.hasBehavior('D01')) return;
    if (graph.eventStructureVersion != null) {
      final calls = {for (final c in d01CallTiming ?? <D01PlannedCall>[]) c.clipId:c.callEndS};
      final required = BehaviorCards.all.firstWhere((c) => c.id == 'D01').pilotWindowSeconds;
      double? alignedCallEnd;
      final scale = clips.fold<double>(1,(n,c) => n+c.targetDurationS);
      final tolerance = 2.220446049250313e-16 * scale * clips.length;
      for (final path in graph.eventPaths()) {
        if (!path.any((id) => graph.behaviorIdsFor(graph.scenes.firstWhere((s) => s.id == id)).contains('D01'))) continue;
        var observation = 0.0;
        var time = 0.0;
        for (final id in path) {
          final scene = graph.scenes.firstWhere((s) => s.id == id), items = clipsForScene(id);
          if (scene.eventPhase == 'name_call') {
            if (items.length != 1 || calls[items.single.id] == null || (calls[items.single.id]! - items.single.targetDurationS).abs() > tolerance) {
              throw const FormatException('Çağrı açık çağrı olayının sonunda bitmeli.');
            }
            final end = time + calls[items.single.id]!;
            if (alignedCallEnd != null && (end-alignedCallEnd).abs() > tolerance) throw const FormatException('Alternatif gözlem pencereleri aynı çağrı sonrası sınırda başlamalı.');
            alignedCallEnd = end;
          } else if (items.any((c) => calls.containsKey(c.id))) { throw const FormatException('Çağrı zamanı name_call olayının dışında.'); }
          if (scene.eventPhase == 'response_observation') observation += items.fold<double>(0,(n,c) => n+c.targetDurationS);
          time += items.fold<double>(0,(n,c) => n+c.targetDurationS);
        }
        if (observation + tolerance < required || (graph.eventStructureVersion=='2.0' && (observation-required).abs()>tolerance)) throw const FormatException('Kesintisiz olay gözlem penceresi yetersiz.');
      }
      return;
    }
    final calls = {for (final c in d01CallTiming ?? <D01PlannedCall>[]) c.clipId:c.callEndS};
    bool d01(String id) => graph.behaviorIdsFor(graph.scenes.firstWhere((s) => s.id == id)).contains('D01');
    void walk(String id, List<String> ancestors, double? callEnd, double time) {
      if (ancestors.contains(id)) throw const FormatException('Cyclic response timeline.');
      for (final c in clipsForScene(id)) {
        if (calls.containsKey(c.id)) callEnd = time + calls[c.id]!;
        time += c.targetDurationS;
      }
      final edges = graph.transitions.where((e) => e.fromSceneId == id).toList();
      if (edges.length > 1 && edges.every((e) => d01(e.toSceneId))) {
        if (callEnd != null) {
          final tolerance = 2.220446049250313e-16 * (time > 1 ? time : 1) * clips.length;
          if ((time-callEnd).abs() > tolerance) { throw FormatException(
            'D01 response fork at $time s must align with call end $callEnd s; move preparation before call.'); }
        } else {
          final firstCalls = edges.map((e) => clipsForScene(e.toSceneId).first).where((c) => calls.containsKey(c.id)).toList();
          if ((firstCalls.isNotEmpty || edges.any((e) => clipsForScene(e.toSceneId).any((c) => calls.containsKey(c.id)))) && (firstCalls.length != edges.length ||
              firstCalls.any((c) => calls[c.id] != calls[firstCalls.first.id]))) {
            throw const FormatException('D01 alternatives must begin with the same call-prefix timing.');
          }
        }
      }
      if (edges.length > 1 && edges.every((e) => d01(e.toSceneId))) {
        final required = BehaviorCards.all.firstWhere((c) => c.id == 'D01').pilotWindowSeconds;
        if (required <= 0) throw const FormatException('D01 observation window missing.');
        for (final edge in edges) {
          final response = clipsForScene(edge.toSceneId);
          final ownCalls = response.where((c) => calls.containsKey(c.id));
          if (callEnd != null || ownCalls.isNotEmpty) {
            final seconds = response.fold<double>(0,(sum,c) => sum+c.targetDurationS) -
              (ownCalls.isEmpty ? 0 : calls[ownCalls.first.id]!);
            if (seconds < required) throw const FormatException('D01 response/observation branch must contain card window before closure.');
          }
        }
      }
      for (final e in edges) { walk(e.toSceneId, [...ancestors,id], callEnd,time); }
    }
    walk(graph.startSceneId, [], null, 0);
  }

  void validateAgainst(ScenarioGraph graph) {
    if(graph.eventStructureVersion=='2.0') actions.validateActionPlan(graph.toJson(),toJson(),graph.eventPaths(),maxClipDurationS:profileMaxClipDurationS);
    if (scenarioId != graph.scenarioId) {
      throw FormatException('Klip planı başka senaryoya ait: $scenarioId.');
    }
    if (graph.ageGroup != ageGroup ||
        (graph.ageGroup == null && schemaVersion != currentSchemaVersion) ||
        (graph.ageGroup != null && schemaVersion != ageGroupSchemaVersion)) {
      throw const FormatException('Klip planının yaş grubu grafla uyuşmuyor.');
    }
    if (ageGroup != null) {
      final fields = [continuityNotes, ?visualSuggestions,
        for (final c in clips) ...[c.plannedAction, c.initialState, c.finalState, c.productionPrompt]];
      final pattern = RegExp(r'(\d+)\s*(?:[-\u2013\u2014]\s*(\d+)\s*)?(ayl[\u0131i]k|ay\s+aras[\u0131i]|ay|months?(?:[- ]old)?|ya[\u015fs](?:[\u0131i]nda)?|years?(?:[- ]old)?)', caseSensitive: false, unicode: true);
      for (final field in fields) {
        for (final m in pattern.allMatches(field)) {
          final factor = RegExp(r'^(ya|year)', caseSensitive: false).hasMatch(m[3]!) ? 12 : 1;
          final lo = int.parse(m[1]!)*factor, hi = int.parse(m[2] ?? m[1]!)*factor;
          if (lo < ageGroup!.minMonths || hi < lo || hi > ageGroup!.maxMonths ||
              (m[2] == null && !ageGroup!.contains(hi))) {
            throw FormatException('Character age conflicts with selected ageGroup=${ageGroup!.id}: ${m[0]}.');
          }
        }
      }
    }
    final sceneIds = graph.scenes.map((scene) => scene.id).toSet();
    for (final clip in clips) {
      if (!sceneIds.contains(clip.sceneId)) {
        throw FormatException(
          'Klip mevcut olmayan sahneye bağlanıyor: ${clip.id} → ${clip.sceneId}.',
        );
      }
    }
    final missing = sceneIds.difference(
      clips.map((clip) => clip.sceneId).toSet(),
    );
    if (missing.isNotEmpty) {
      throw FormatException(
        'Klip planında eksik sahneler: ${missing.join(', ')}.',
      );
    }
    if (d01CallTiming != null) {
      d01ObservationDurations(graph);
    }
  }

  /// Plan aritmetiğidir; kesintisiz video/gözlem veya içerik onayı değildir.
  /// Eski elle hazırlanmış assetlerde zamanlama yokluğu geriye uyumlu kalır.
  Map<String, double> d01ObservationDurations(ScenarioGraph graph, {bool requireTiming = false}) {
    if (!graph.hasBehavior('D01')) {
      if (d01CallTiming != null) {
        throw const FormatException('D01 zamanlaması başka davranışa uygulanamaz.');
      }
      return {};
    }
    final timing = d01CallTiming;
    if (timing == null) {
      if (requireTiming) {
        throw const FormatException('D01 yapılandırılmış çağrı zamanlaması eksik.');
      }
      return {};
    }
    final card = BehaviorCards.all.firstWhere((card) => card.id == 'D01');
    if (card.cardVersion != graph.behaviors.firstWhere((ref) => ref.behaviorId == 'D01').cardVersion ||
        scenarioId != graph.scenarioId || timing.isEmpty) {
      throw const FormatException('D01 kart/senaryo/zamanlama bilgisi uyuşmuyor.');
    }
    final required = card.pilotWindowSeconds.toDouble();
    if (!required.isFinite || required <= 0) throw const FormatException('D01 observation window missing.');
    final calls = <String, double>{};
    for (final call in timing) {
      final matches = clips.where((clip) => clip.id == call.clipId);
      if (matches.isEmpty || calls.containsKey(call.clipId) || call.callEndS > matches.single.targetDurationS) {
        throw const FormatException('D01 çağrı klibi veya klip içi bitiş zamanı geçersiz.');
      }
      final extra = matches.single.extraStimulusStartS;
      if (extra != null && extra <= call.callEndS) {
        throw FormatException('D01 ek uyaran zamanlaması çelişkili: ${call.clipId}; extraStimulusStartS=$extra, callEndS=${call.callEndS}. Ek uyaran asıl isim çağrısından ayrıdır ve çağrı bitişinden sonra başlamalıdır. Ek uyaran yoksa alanı atlayın; 0 yok anlamına gelmez.');
      }
      if (!graph.behaviorIdsFor(graph.scenes.firstWhere((scene) => scene.id == matches.single.sceneId)).contains('D01')) {
        throw const FormatException('Çağrı klibi D01 ile ilişkili sahnede olmalıdır.');
      }
      if (graph.behaviorIdsFor(graph.scenes.firstWhere((s) => s.id == matches.single.sceneId)).any((id) => id != 'D01')) throw const FormatException('D01 call scene mixes tasks; separate stimulus boundary required.');
      calls[call.clipId] = call.callEndS;
    }
    final result = <String, double>{};
    void walk(String sceneId, List<String> prefix) {
      if (prefix.contains(sceneId)) {
        throw const FormatException('D01 gözlem hesabı döngülü yolları desteklemiyor.');
      }
      final path = [...prefix, sceneId];
      if (!graph.endSceneIds.contains(sceneId)) {
        for (final edge in graph.transitions.where((edge) => edge.fromSceneId == sceneId)) {
          walk(edge.toSceneId, path);
        }
        return;
      }
      if (result.length >= 1000) {
        throw const FormatException('D01 gözlem hesabı için çok fazla yol var.');
      }
      final sequence = [for (final id in path) ...clipsForScene(id)];
      final relevant = path.any((id) => graph.behaviorIdsFor(graph.scenes.firstWhere((scene) => scene.id == id)).contains('D01'));
      if (!relevant) {
        if (sequence.any((clip) => calls.containsKey(clip.id))) {
          throw const FormatException('D01 içermeyen yolda çağrı zamanlaması var.');
        }
        return;
      }
      var count = 0;
      var seconds = 0.0;
      var stopped = false;
      for (final clip in sequence) {
        final ids = graph.behaviorIdsFor(graph.scenes.firstWhere((s) => s.id == clip.sceneId));
        if (count == 1 && (ids.any((id) => id != 'D01') || !ids.contains('D01'))) stopped = true;
        final stopAt = clip.extraStimulusStartS ?? clip.targetDurationS;
        if (!stopAt.isFinite || stopAt < 0 || stopAt > clip.targetDurationS) throw const FormatException('Invalid extra stimulus timing.');
        final end = calls[clip.id];
        if (end != null) {
          count++;
          if (count > 1) {
            throw const FormatException('D01 yolunda birden fazla çağrı var.');
          }
          seconds = stopAt > end ? stopAt - end : 0;
        } else if (count == 1 && !stopped) {
          seconds += stopAt;
        }
        if (clip.extraStimulusStartS != null) stopped = true;
      }
      if (count != 1) {
        throw const FormatException('D01 yolunda çağrı zamanlaması eksik.');
      }
      final scale = seconds.abs() > required ? seconds.abs() : required;
      final tolerance = 2.220446049250313e-16 * (scale < 1 ? 1 : scale) * sequence.length;
      if (seconds + tolerance < required) {
        throw FormatException('D01 yolunda çağrı sonrası süre yetersiz: ${path.join(' → ')}; $seconds sn, gerekli $required sn (pilot gözlem).');
      }
      result[path.join(' → ')] = seconds;
    }
    walk(graph.startSceneId, []);
    if (result.isEmpty) {
      throw const FormatException('D01 gözlem yolu bulunamadı.');
    }
    return Map.unmodifiable(result);
  }

  Map<String, dynamic> toJson() => {
    'schemaVersion': schemaVersion,
    'planId': planId,
    'scenarioId': scenarioId,
    if (ageGroup != null) 'ageGroup': ageGroup!.toJson(),
    if (clipProfile == ScenarioProductionSettings.segment45sClipProfile) 'clipProfile': clipProfile,
    'authoringNote': authoringNote,
    'continuityNotes': continuityNotes,
    if (visualSuggestions != null) 'visualSuggestions': visualSuggestions,
    if (d01CallTiming != null) 'd01CallTiming': [for (final call in d01CallTiming!) call.toJson()],
    'clips': [for (final clip in clips) clip.toJson()],
  };

  String toJsonString({bool pretty = false}) =>
      (pretty ? const JsonEncoder.withIndent('  ') : const JsonEncoder())
          .convert(toJson());
}

void _text(String value, String field) {
  if (value.trim().isEmpty) throw FormatException('$field boş olamaz.');
}

String _string(Map<String, dynamic> json, String field) {
  final value = json[field];
  if (value is! String) throw FormatException('$field metin olmalıdır.');
  return value;
}

Map<String, dynamic> _object(dynamic value, String field) {
  if (value is! Map<String, dynamic>) {
    throw FormatException('$field JSON nesnesi olmalıdır.');
  }
  return value;
}
