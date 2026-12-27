import '../models/behavior_cards.dart';
import '../models/scenario_age_group.dart';
import '../models/scenario_behavior_ref.dart';
import '../models/scenario_generation_request.dart';
import '../models/scenario_graph.dart';
import '../screens/scenario_graph_screen.dart';

/// Video üretim planından (`guided.plan.cues`) adım adım dallanan graf çıktısı.
class GuidedScenarioGraphBundle {
  const GuidedScenarioGraphBundle({
    required this.graph,
    required this.highlight,
    required this.sourceLabel,
  });

  final ScenarioGraph graph;
  final ScenarioGraphHighlight highlight;
  final String sourceLabel;
}

/// Guided video planındaki (`cues[]`) sıralı ontolojileri adım adım Evet/Hayır
/// dallarına ayırır; her adımda yalnız videoda gerçekleşen kol sonraki ontolojiye
/// devam eder, diğer kol durur. Ek LLM veya ağ çağrısı yapmaz.
class GuidedPlanGraphConverter {
  const GuidedPlanGraphConverter();

  static const _fallbackCardTitles = <String, String>{
    'D01': 'İsme tepki',
    'D02': 'İşarete yönelme',
    'D03': 'İstemek için işaret',
    'D04': 'Hayali oyun',
    'D05': 'Nesne gösterme',
    'D06': 'Motor taklit',
    'D07': 'Gülümsemeye karşılık',
    'D08': 'Jestsiz sözel yönerge',
    'D09': 'Kaba yerleştirme',
    'D10': 'Karalama',
  };

  static String _cardTitle(String behaviorId) {
    for (final card in BehaviorCards.all) {
      if (card.id == behaviorId) return card.title;
    }
    return _fallbackCardTitles[behaviorId] ?? behaviorId;
  }

  static String _cardVersion(String behaviorId, List<dynamic>? requestBehaviors) {
    if (requestBehaviors != null) {
      for (final item in requestBehaviors) {
        if (item is Map &&
            item['behaviorId'] == behaviorId &&
            item['cardVersion'] is String &&
            (item['cardVersion'] as String).trim().isNotEmpty) {
          return item['cardVersion'] as String;
        }
      }
    }
    for (final card in BehaviorCards.all) {
      if (card.id == behaviorId) return card.cardVersion;
    }
    return '0.2';
  }

  static String _fmtSec(Object? raw) {
    if (raw is! num || !raw.isFinite) return '?';
    final rounded1 = (raw * 10).round() / 10;
    if (rounded1 == rounded1.roundToDouble()) return rounded1.round().toString();
    return rounded1.toStringAsFixed(1);
  }

  static const _targetTranslations = <String, String>{
    'mother': 'Anne',
    'mom': 'Anne',
    'father': 'Baba',
    'dad': 'Baba',
    'aunt': 'Teyze',
    'uncle': 'Amca',
    'grandmother': 'Anneanne',
    'grandma': 'Anneanne',
    'grandfather': 'Dede',
    'grandpa': 'Dede',
    'teacher': 'Öğretmen',
    'caregiver': 'Bakım veren',
    'parent': 'Ebeveyn',
    'adult': 'Yetişkin',
    'adult face': 'Yetişkin yüzü',
    'mother face': 'Annenin yüzü',
    'father face': 'Babanın yüzü',
    'aunt face': 'Teyzenin yüzü',
    'child': 'Çocuk',
    'toy': 'Oyuncak',
    'blocks': 'Bloklar',
    'wooden blocks': 'Ahşap bloklar',
    'cup': 'Bardak',
    'doll': 'Oyuncak bebek',
    'ball': 'Top',
    'car': 'Oyuncak araba',
    'paper': 'Kâğıt',
    'crayon': 'Boya kalemi',
    'bucket': 'Kova',
    'box': 'Kutu',
    'basket': 'Sepet',
  };

  static String _localizeTarget(String raw) {
    final trimmed = raw.trim();
    if (trimmed.isEmpty) return '';
    return _targetTranslations[trimmed.toLowerCase()] ?? trimmed;
  }

  static String _resolveProfile(
    Map<String, dynamic> cue,
    Map<String, String> fallbackProfiles,
  ) {
    final direct = cue['profile']?.toString().trim().toLowerCase();
    if (direct == 'tipik' || direct == 'atipik' || direct == 'belirsiz') {
      return direct!;
    }
    final behaviorId = cue['behaviorId']?.toString();
    if (behaviorId != null && fallbackProfiles.containsKey(behaviorId)) {
      return fallbackProfiles[behaviorId]!;
    }
    final response = cue['response']?.toString().trim().toLowerCase() ?? '';
    if (response == 'remain' ||
        response == 'atipik' ||
        response == 'no' ||
        response == 'hayır' ||
        response == 'hayir' ||
        RegExp(
          r'\b(does not|do not|did not|no response|not observed|ignores|without|continues playing|no smile|no turn|fails to)\b|gözlenmedi|gozlenmedi|gülümsemez|gulumsemez|dönmez|donmez|bakmaz|tepkisiz|tepki vermez|karşılık vermez|karsilik vermez|ilgilenmez',
        ).hasMatch(response)) {
      return 'atipik';
    }
    if (response == 'unclear' ||
        response == 'belirsiz' ||
        RegExp(r'\b(unclear|delayed|partial|hesitant|ambiguous|brief)\b|belirsiz|gecikmeli|kısmi|kismi').hasMatch(response)) {
      return 'belirsiz';
    }
    return 'tipik';
  }

  static Map<String, String> _collectFallbackProfiles(Map<String, dynamic> guided) {
    final out = <String, String>{};
    final direct = guided['behaviorProfiles'];
    if (direct is Map) {
      for (final entry in direct.entries) {
        final v = entry.value?.toString().trim().toLowerCase();
        if (v == 'tipik' || v == 'atipik' || v == 'belirsiz') {
          out[entry.key.toString()] = v!;
        }
      }
    }
    final template = guided['template'];
    if (template is Map && template['cards'] is List) {
      for (final pair in template['cards'] as List) {
        if (pair is List && pair.length >= 2) {
          final id = pair[0]?.toString();
          final v = pair[1]?.toString().trim().toLowerCase();
          if (id != null && (v == 'tipik' || v == 'atipik' || v == 'belirsiz')) {
            out.putIfAbsent(id, () => v!);
          }
        }
      }
    }
    return out;
  }

  static ScenarioAgeGroup _resolveAgeGroup(Map<String, dynamic>? request) {
    final raw = request?['ageGroup'];
    if (raw is Map) {
      try {
        return ScenarioAgeGroup.fromJson(Map<String, dynamic>.from(raw));
      } catch (_) {
        // Eksik veya eski kayıtta varsayılan 24–36 ay grubuna düş.
      }
    }
    return ScenarioAgeGroup.months24To36;
  }

  /// Geçerli en az bir sınanan davranış (`cues`) yoksa `null` döner.
  static GuidedScenarioGraphBundle? convert(
    Map<String, dynamic> guided, {
    String? projectId,
  }) {
    final rawPlan = guided['plan'];
    if (rawPlan is! Map) return null;
    final plan = Map<String, dynamic>.from(rawPlan);
    final rawCues = plan['cues'];
    if (rawCues is! List || rawCues.isEmpty) return null;

    final indexedCues = <({int index, Map<String, dynamic> cue})>[];
    for (var i = 0; i < rawCues.length; i++) {
      final entry = rawCues[i];
      if (entry is! Map) continue;
      final map = Map<String, dynamic>.from(entry);
      final id = map['behaviorId']?.toString().trim() ?? '';
      if (id.isEmpty) continue;
      indexedCues.add((index: i, cue: map));
    }
    if (indexedCues.isEmpty) return null;

    indexedCues.sort((a, b) {
      final sa = a.cue['start'] is num ? (a.cue['start'] as num).toDouble() : double.infinity;
      final sb = b.cue['start'] is num ? (b.cue['start'] as num).toDouble() : double.infinity;
      final cmp = sa.compareTo(sb);
      return cmp != 0 ? cmp : a.index.compareTo(b.index);
    });

    final request = guided['request'] is Map
        ? Map<String, dynamic>.from(guided['request'] as Map)
        : null;
    final requestBehaviors = request?['behaviors'] as List?;
    final fallbackProfiles = _collectFallbackProfiles(guided);

    final uniqueBehaviorIds = <String>[];
    for (final item in indexedCues) {
      final id = item.cue['behaviorId']!.toString().trim();
      if (!uniqueBehaviorIds.contains(id)) uniqueBehaviorIds.add(id);
    }
    final behaviorRefs = [
      for (final id in uniqueBehaviorIds)
        ScenarioBehaviorRef(
          behaviorId: id,
          cardVersion: _cardVersion(id, requestBehaviors),
        ),
    ];

    final sceneContext = (request?['sceneContext'] as String?)?.trim() ?? '';
    final characters = (plan['characters'] as String?)?.trim() ?? '';
    final environment = (plan['environment'] as String?)?.trim() ?? '';
    final opening = (plan['opening'] as String?)?.trim() ?? '';
    final durationNum = plan['duration'] is num ? plan['duration'] as num : null;
    final segmentsList = plan['segments'] is List ? plan['segments'] as List : const [];
    final segmentCount = segmentsList.isNotEmpty
        ? segmentsList.length
        : (guided['autoChain'] is Map && (guided['autoChain'] as Map)['totalSegments'] is int
            ? (guided['autoChain'] as Map)['totalSegments'] as int
            : 1);

    final scenes = <ScenarioScene>[];
    final transitions = <ScenarioTransition>[];
    final endSceneIds = <String>[];
    final activeSceneIds = <String>{'start'};
    final stoppedSceneIds = <String>{};
    final stepGroups = <List<String>>[
      ['start'],
    ];
    final pathSummaryParts = <String>[];

    final startSummary = sceneContext.isNotEmpty
        ? sceneContext
        : (opening.isNotEmpty ? opening : 'Video sahne planı başlangıcı');
    final startDescriptionLines = <String>[
      if (sceneContext.isNotEmpty) 'Ortam ve sahne:\n$sceneContext',
      if (characters.isNotEmpty) 'Karakterler:\n$characters',
      if (environment.isNotEmpty) 'Mekân ve nesneler:\n$environment',
      if (opening.isNotEmpty) 'Açılış durumu:\n$opening',
      if (durationNum != null)
        'Planlanan süre: ${_fmtSec(durationNum)} sn · $segmentCount parça · ${indexedCues.length} ontoloji adımı.',
    ];
    scenes.add(ScenarioScene(
      id: 'start',
      title: 'Başlangıç · Ortam',
      summary: startSummary,
      description: startDescriptionLines.isEmpty
          ? 'Video senaryosu başlangıcı.'
          : startDescriptionLines.join('\n\n'),
      behaviorIds: uniqueBehaviorIds,
    ));

    var previousActiveId = 'start';

    for (var i = 0; i < indexedCues.length; i++) {
      final stepNumber = i + 1;
      final isLast = i == indexedCues.length - 1;
      final cue = indexedCues[i].cue;
      final behaviorId = cue['behaviorId']!.toString().trim();
      final cardTitle = _cardTitle(behaviorId);
      final profile = _resolveProfile(cue, fallbackProfiles);
      final startS = _fmtSec(cue['start']);
      final endS = _fmtSec(cue['end']);
      final observeUntilS = _fmtSec(cue['observeUntil']);
      final dialogue = (cue['dialogue'] as String?)?.trim() ?? '';
      final target = _localizeTarget((cue['target'] as String?) ?? '');
      final action = (cue['action'] as String?)?.trim() ?? '';
      final response = (cue['response'] as String?)?.trim() ?? '';

      final cueId = 'cue_$stepNumber';
      final cueSummary = [
        '$startS–$observeUntilS sn',
        if (dialogue.isNotEmpty) '“$dialogue”' else if (target.isNotEmpty) target,
      ].join(' · ');
      final cueDescription = <String>[
        '$stepNumber. Sınanan davranış: $behaviorId — $cardTitle',
        'Zaman aralığı: $startS–$endS sn (gözlem penceresi $observeUntilS sn’ye kadar).',
        if (dialogue.isNotEmpty) 'Sözel uyaran: “$dialogue”',
        if (target.isNotEmpty) 'Hedef: $target',
        if (action.isNotEmpty) 'Planlanan uyaran / eylem:\n$action',
      ].join('\n\n');

      scenes.add(ScenarioScene(
        id: cueId,
        title: '$stepNumber. $behaviorId · $cardTitle',
        summary: cueSummary,
        description: cueDescription,
        behaviorIds: [behaviorId],
      ));
      transitions.add(ScenarioTransition(
        fromSceneId: previousActiveId,
        toSceneId: cueId,
        label: stepNumber == 1 ? '1. Adım: $behaviorId' : 'Sonraki: $behaviorId',
        description: '$behaviorId ($cardTitle) $startS. saniyede sınanır.',
      ));
      activeSceneIds.add(cueId);

      final realizedKey = switch (profile) {
        'atipik' => 'no',
        'belirsiz' => 'uncertain',
        _ => 'yes',
      };
      final realizedLabel = switch (realizedKey) {
        'no' => 'Hayır',
        'uncertain' => 'Belirsiz',
        _ => 'Evet',
      };
      pathSummaryParts.add('$stepNumber. $behaviorId: $realizedLabel');

      final yesId = 'step_${stepNumber}_yes';
      final noId = 'step_${stepNumber}_no';
      final uncertainId = 'step_${stepNumber}_uncertain';

      final yesRealized = realizedKey == 'yes';
      final noRealized = realizedKey == 'no';
      final uncertainRealized = realizedKey == 'uncertain';

      scenes.add(ScenarioScene(
        id: yesId,
        title: '$behaviorId · Evet',
        summary: yesRealized
            ? (isLast ? 'Planda seçilen kol · Son adım' : 'Planda seçilen kol · Devam eder')
            : 'Dallanma durdu',
        description: yesRealized
            ? 'Senaryo planında bu adım “Evet (Gözlendi)” olarak kurgulandı (planlanan hedef; otomatik analiz veya klinik doğrulama değildir).\n\n'
              '${response.isNotEmpty ? 'Planlanan yanıt:\n$response\n\n' : ''}'
              '${isLast ? 'Son ontoloji adımı tamamlandı.' : 'Sonraki ontolojiye bu koldan devam edilir.'}'
            : 'Bu senaryo planında $behaviorId adımı “$realizedLabel” olarak kurgulandığı için “Evet” kolunda dallanma durduruldu.',
        behaviorIds: [behaviorId],
      ));
      transitions.add(ScenarioTransition(
        fromSceneId: cueId,
        toSceneId: yesId,
        label: 'Evet',
        description: '$behaviorId planlanan tipik yanıt kolu.',
      ));

      scenes.add(ScenarioScene(
        id: noId,
        title: '$behaviorId · Hayır',
        summary: noRealized
            ? (isLast ? 'Planda seçilen kol · Son adım' : 'Planda seçilen kol · Devam eder')
            : 'Dallanma durdu',
        description: noRealized
            ? 'Senaryo planında bu adım “Hayır (Gözlenmedi)” olarak kurgulandı (planlanan hedef; otomatik analiz veya klinik doğrulama değildir).\n\n'
              '${response.isNotEmpty ? 'Planlanan yanıt:\n$response\n\n' : ''}'
              '${isLast ? 'Son ontoloji adımı tamamlandı.' : 'Sonraki ontolojiye bu koldan devam edilir.'}'
            : 'Bu senaryo planında $behaviorId adımı “$realizedLabel” olarak kurgulandığı için “Hayır” kolunda dallanma durduruldu.',
        behaviorIds: [behaviorId],
      ));
      transitions.add(ScenarioTransition(
        fromSceneId: cueId,
        toSceneId: noId,
        label: 'Hayır',
        description: '$behaviorId planlanan atipik yanıt kolu.',
      ));

      final groupIds = <String>[cueId, yesId, noId];
      if (uncertainRealized) {
        scenes.add(ScenarioScene(
          id: uncertainId,
          title: '$behaviorId · Belirsiz',
          summary: isLast ? 'Planda belirsiz · Son adım' : 'Planda belirsiz · Devam eder',
          description: 'Senaryo planında bu adım “Belirsiz” olarak kurgulandı (planlanan hedef; otomatik analiz değildir).\n\n'
              '${response.isNotEmpty ? 'Planlanan yanıt:\n$response\n\n' : ''}'
              '${isLast ? 'Son ontoloji adımı tamamlandı.' : 'Sonraki ontolojiye bu koldan devam edilir.'}',
          behaviorIds: [behaviorId],
        ));
        transitions.add(ScenarioTransition(
          fromSceneId: cueId,
          toSceneId: uncertainId,
          label: 'Belirsiz',
          description: '$behaviorId için gecikmeli/kısmi belirsiz yanıt.',
        ));
        groupIds.add(uncertainId);
      }

      final realizedNodeId = switch (realizedKey) {
        'no' => noId,
        'uncertain' => uncertainId,
        _ => yesId,
      };
      activeSceneIds.add(realizedNodeId);

      for (final branchId in [yesId, noId, if (uncertainRealized) uncertainId]) {
        if (branchId != realizedNodeId) {
          stoppedSceneIds.add(branchId);
          endSceneIds.add(branchId);
        }
      }

      stepGroups.add(groupIds);
      previousActiveId = realizedNodeId;
    }

    const completedId = 'completed';
    scenes.add(ScenarioScene(
      id: completedId,
      title: 'Dallanma Tamamlandı',
      summary: '${indexedCues.length} ontoloji adımı bitti · İzlenen yol yeşil',
      description: 'Video senaryosundaki tüm ontoloji adımları sırayla tamamlandı.\n\n'
          'İzlenen yol:\n${pathSummaryParts.join(' → ')}\n\n'
          'Not: Bu akış planlanan video senaryosunu gösterir; otomatik tanı veya klinik değerlendirme değildir.',
      behaviorIds: uniqueBehaviorIds,
    ));
    transitions.add(ScenarioTransition(
      fromSceneId: previousActiveId,
      toSceneId: completedId,
      label: 'Tamamlandı',
      description: 'Tüm ontoloji dallanmaları tamamlandı.',
    ));
    activeSceneIds.add(completedId);
    endSceneIds.add(completedId);
    stepGroups.add([completedId]);

    final clipProfile = (durationNum != null && durationNum > 8)
        ? ScenarioProductionSettings.segment45sClipProfile
        : null;
    final graph = ScenarioGraph(
      schemaVersion: ScenarioGraph.ageGroupSchemaVersion,
      scenarioId: (projectId?.trim().isNotEmpty == true)
          ? 'guided-$projectId'
          : 'guided-scenario-graph',
      title: 'Video Senaryo Grafı (${uniqueBehaviorIds.join(', ')})',
      language: 'tr',
      ageGroup: _resolveAgeGroup(request),
      behaviorId: behaviorRefs.first.behaviorId,
      cardVersion: behaviorRefs.first.cardVersion,
      behaviors: behaviorRefs,
      clipProfile: clipProfile,
      startSceneId: 'start',
      scenes: scenes,
      transitions: transitions,
      endSceneIds: endSceneIds,
      authoringNote:
          'Video üretim planındaki (plan.cues) sıralı ontoloji adımlarından oluşturuldu. '
          'Her adımda videoda gerçekleşen kol devam eder, diğer kol durur.',
    );

    final durationLabel = durationNum != null ? '${_fmtSec(durationNum)} sn' : 'süre belirtilmedi';
    final sourceLabel =
        'Video senaryo planından oluşturuldu · $durationLabel · ${indexedCues.length} adım';

    return GuidedScenarioGraphBundle(
      graph: graph,
      sourceLabel: sourceLabel,
      highlight: ScenarioGraphHighlight(
        activeSceneIds: activeSceneIds,
        stoppedSceneIds: stoppedSceneIds,
        completed: true,
        stepGroups: stepGroups,
        badgeText: 'Tüm dallanmalar tamamlandı · İzlenen yol yeşil',
      ),
    );
  }
}
