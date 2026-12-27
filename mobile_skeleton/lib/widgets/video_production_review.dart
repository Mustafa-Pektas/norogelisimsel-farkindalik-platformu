import 'package:flutter/material.dart';
import 'package:video_player/video_player.dart';

/// Observations are explicit human evidence, never inferred from a prompt.
class VideoProductionReview extends StatefulWidget {
  const VideoProductionReview({
    super.key,
    required this.url,
    required this.token,
    required this.eventId,
    required this.completed,
    required this.previousTimes,
    required this.inspectionId,
    this.sourceSeconds = 0,
    this.technicalPassed = false,
    this.initialReview,
    this.expectedAction,
    this.behaviorTargets = const [],
    this.audioEvidence,
    this.readOnly = false,
  });
  final Uri url;
  final String token;
  final String eventId;
  final List<String> completed;
  final List<dynamic> previousTimes;
  final String inspectionId;
  final double sourceSeconds;
  final bool technicalPassed;
  final Map<String, dynamic>? initialReview;
  final String? expectedAction;
  final List<Map<String, dynamic>> behaviorTargets;
  final Map<String, dynamic>? audioEvidence;
  final bool readOnly;
  @override
  State<VideoProductionReview> createState() => _VideoProductionReviewState();
}

class _BehaviorFinding {
  _BehaviorFinding(this.target, Map? draft)
    : decision = _decisions.containsKey(draft?['decision'])
          ? draft!['decision'] as String
          : 'uncertain',
      start = TextEditingController(text: '${draft?['start'] ?? ''}'),
      end = TextEditingController(text: '${draft?['end'] ?? ''}'),
      note = TextEditingController(text: '${draft?['note'] ?? ''}');

  static const _decisions = {
    'uncertain': 'Belirsiz',
    'matches': 'Plana uygun',
    'mismatch': 'Sapma var',
  };

  final Map<String, dynamic> target;
  String decision;
  final TextEditingController start;
  final TextEditingController end;
  final TextEditingController note;

  double? get from => _parse(start.text);
  double? get to => _parse(end.text);

  static double? _parse(String value) {
    final number = double.tryParse(value.trim().replaceAll(',', '.'));
    return number?.isFinite == true ? number : null;
  }

  bool isComplete(double duration) =>
      decision == 'matches' &&
      from != null &&
      to != null &&
      from! >= 0 &&
      to! > from! &&
      to! <= duration &&
      note.text.trim().isNotEmpty &&
      to! > (target['start'] as num) &&
      from! < (target['observeUntil'] as num);

  Map<String, dynamic> toJson() => {
    'behaviorId': target['behaviorId'],
    'decision': decision,
    'start': from,
    'end': to,
    'note': note.text.trim(),
  };

  void dispose() {
    start.dispose();
    end.dispose();
    note.dispose();
  }
}

class _VideoProductionReviewState extends State<VideoProductionReview> {
  late final VideoPlayerController _player;
  late final Future<void> _ready;
  final _positions = TextEditingController();
  final _continuity = TextEditingController();
  final _finding = TextEditingController();
  final _start = TextEditingController();
  final _end = TextEditingController();
  final _transitionFinding = TextEditingController();
  late final List<_BehaviorFinding> _behaviorFindings;
  bool _sourcePreserved = false;
  String? _validationError;
  final _checks = <String, bool>{
    'behaviorMatches': false,
    'orderMatches': false,
    'charactersMatch': false,
    'environmentMatches': false,
    'audioRelationMatches': false,
    'noRepetition': false,
    'continuousTimeline': false,
    'transitionMatches': false,
  };
  static const labels = {
    'behaviorMatches': 'Hedef davranış seçilen profile uygun',
    'orderMatches': 'Olay sırası doğru',
    'charactersMatch': 'Karakterler tutarlı',
    'environmentMatches': 'Ortam tutarlı',
    'audioRelationMatches':
        'Ses ve tepki ilişkisi uygun (veya bu olay için gerekmiyor)',
    'noRepetition': 'Tekrar veya süre doldurma yok',
    'continuousTimeline': 'Zaman çizelgesi kesintisiz',
    'transitionMatches': 'Önceki kabul edilmiş videodan geçiş tutarlı',
  };
  double _confidence = 0.5;
  @override
  void initState() {
    super.initState();
    final draft = widget.initialReview;
    final savedQueues = <String, List<Map>>{};
    for (final finding in draft?['behaviorFindings'] as List? ?? []) {
      if (finding is Map && finding['behaviorId'] is String) {
        savedQueues
            .putIfAbsent(finding['behaviorId'] as String, () => [])
            .add(finding);
      }
    }
    _behaviorFindings = widget.behaviorTargets.map((target) {
      final queue = savedQueues[target['behaviorId']];
      final saved = queue != null && queue.isNotEmpty ? queue.removeAt(0) : null;
      return _BehaviorFinding(target, saved);
    }).toList();
    if (draft != null) {
      _positions.text =
          '${draft['observed']?['positions']?['description'] ?? ''}';
      _continuity.text = '${draft['observed']?['continuity'] ?? ''}';
      _finding.text = '${draft['note'] ?? ''}';
      _confidence = ((draft['confidence'] as num?)?.toDouble() ?? 0.5).clamp(
        0,
        1,
      );
      _sourcePreserved = draft['technicalReview']?['sourcePreserved'] == true;
      _transitionFinding.text =
          '${draft['transitionEvidence']?['finding'] ?? ''}';
      for (final key in _checks.keys) {
        _checks[key] = (draft[key] ?? draft['technicalReview']?[key]) == true;
      }
      for (final time in draft['timestamps'] as List? ?? []) {
        if (time['eventId'] == widget.eventId) {
          _start.text = '${time['start']}';
          _end.text = '${time['end']}';
        }
      }
    }
    _player = VideoPlayerController.networkUrl(
      widget.url,
      httpHeaders: widget.token.isEmpty
          ? const {}
          : {'Authorization': 'Bearer ${widget.token}'},
    );
    _ready = _player.initialize();
  }

  @override
  void dispose() {
    _player.dispose();
    for (final finding in _behaviorFindings) {
      finding.dispose();
    }
    for (final c in [
      _positions,
      _continuity,
      _finding,
      _start,
      _end,
      _transitionFinding,
    ]) {
      c.dispose();
    }
    super.dispose();
  }

  double? get _eventStart {
    if (_behaviorFindings.isEmpty) return _BehaviorFinding._parse(_start.text);
    final starts = _behaviorFindings
        .map((finding) => finding.from)
        .whereType<double>();
    return starts.isEmpty ? null : starts.reduce((a, b) => a < b ? a : b);
  }

  double? get _eventEnd {
    if (_behaviorFindings.isEmpty) return _BehaviorFinding._parse(_end.text);
    final ends = _behaviorFindings
        .map((finding) => finding.to)
        .whereType<double>();
    return ends.isEmpty ? null : ends.reduce((a, b) => a > b ? a : b);
  }

  bool _completeBehaviorEvidence(double duration) {
    double previousEnd = 0;
    for (final finding in _behaviorFindings) {
      if (!finding.isComplete(duration) || finding.from! < previousEnd) {
        return false;
      }
      previousEnd = finding.to!;
    }
    return true;
  }

  Map<String, dynamic> _evidence() {
    final duration = _player.value.duration.inMilliseconds / 1000;
    final start = _eventStart;
    final end = _eventEnd;
    return {
      'inspectionId': widget.inspectionId,
      'note': _finding.text.trim().isEmpty
          ? 'İnceleme tamamlanmadı.'
          : _finding.text.trim(),
      'confidence': _confidence,
      for (final key in [
        'behaviorMatches',
        'orderMatches',
        'charactersMatch',
        'environmentMatches',
        'audioRelationMatches',
      ])
        key: _checks[key],
      'technicalReview': {
        for (final key in [
          'noRepetition',
          'continuousTimeline',
          'transitionMatches',
        ])
          key: _checks[key],
        'sourcePreserved': _sourcePreserved,
      },
      'observed': {
        'positions': {'description': _positions.text},
        'continuity': _continuity.text,
        'completedEvents': [...widget.completed, widget.eventId],
      },
      'timestamps': [
        ...widget.previousTimes,
        if (start != null && end != null)
          {
            'eventId': widget.eventId,
            'start': start,
            'end': end,
            'finding': _finding.text,
          },
      ],
      if (_behaviorFindings.isNotEmpty)
        'behaviorFindings': _behaviorFindings
            .map((finding) => finding.toJson())
            .toList(),
      if (widget.sourceSeconds > 0)
        'transitionEvidence': {
          'start': (widget.sourceSeconds - 1).clamp(0, widget.sourceSeconds),
          'end': (widget.sourceSeconds + 1).clamp(0, duration),
          'finding': _transitionFinding.text.trim(),
        },
    };
  }

  static String _profileTag(Object? profile) => switch (profile?.toString()) {
        'atipik' => ' [Gözlenmedi]',
        'belirsiz' => ' [Belirsiz]',
        'tipik' => ' [Gözlendi]',
        _ => '',
      };

  Widget _behaviorFields(_BehaviorFinding finding) {
    final target = finding.target;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const Divider(),
        Text(
          '${target['behaviorId']}${_profileTag(target['profile'])} · ${target['start']}–${target['observeUntil']} sn (plan)',
        ),
        Text('${target['action']} ${target['response']}'),
        if ((target['dialogue'] as String?)?.isNotEmpty == true)
          Text('Beklenen söz “${target['dialogue']}”'),
        DropdownButton<String>(
          value: finding.decision,
          items: [
            for (final item in _BehaviorFinding._decisions.entries)
              DropdownMenuItem(value: item.key, child: Text(item.value)),
          ],
          onChanged: widget.readOnly
              ? null
              : (decision) {
                  if (decision != null) {
                    setState(() => finding.decision = decision);
                  }
                },
        ),
        Row(
          children: [
            Expanded(
              child: _timestampField(finding.start, 'Kanıt başlangıcı (sn)'),
            ),
            const SizedBox(width: 12),
            Expanded(child: _timestampField(finding.end, 'Kanıt bitişi (sn)')),
          ],
        ),
        TextField(
          controller: finding.note,
          readOnly: widget.readOnly,
          decoration: const InputDecoration(
            labelText: 'Bu davranışta görülen veya duyulan',
          ),
        ),
      ],
    );
  }

  Widget _timestampField(TextEditingController controller, String label) =>
      TextField(
        controller: controller,
        readOnly: widget.readOnly,
        keyboardType: const TextInputType.numberWithOptions(decimal: true),
        decoration: InputDecoration(labelText: label),
      );

  Widget _audioSection(Map<String, dynamic> audio) {
    final transcribed = audio['status'] == 'transcribed';
    final extra = audio['unexpectedWords'] as List? ?? [];
    return ExpansionTile(
      title: const Text('Yerel ses denetimi'),
      children: [
        if (audio['silent'] == true) const Text('Ses kanalı sessiz.'),
        if (!transcribed && audio['silent'] != true)
          const Text('Konuşma dökümü yok. Sesi oynatarak kontrol edin.'),
        if (transcribed) ...[
          SelectableText(
            (audio['transcript'] as String?)?.trim().isNotEmpty == true
                ? audio['transcript'] as String
                : 'Konuşma algılanmadı.',
          ),
          for (final cue in audio['cues'] as List? ?? [])
            Text(
              '${cue['behaviorId']} · “${cue['expected']}” · ${cue['inWindow']} planlanan aralıkta, '
              '${(cue['occurrences'] as List).length} toplam'
              '${(cue['occurrences'] as List).map((w) => ' · ${w['start']}–${w['end']} sn').join()}',
            ),
          if (extra.isNotEmpty)
            Text(
              'Beklenmeyen sözcük adayları · ${extra.map((word) {
                if (word is! Map) return word.toString();
                final start = word['start'] as num;
                final end = word['end'] as num;
                return "${word['text']} (${start.toStringAsFixed(2)}–${end.toStringAsFixed(2)} sn)";
              }).join(', ')}',
            ),
          const Text('Otomatik dökümü videoyu dinleyerek doğrulayın.'),
        ],
      ],
    );
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: const Text('Videoyu ve davranış kanıtını incele'),
    content: SizedBox(
      width: 600,
      child: SingleChildScrollView(
        child: Column(
          children: [
            FutureBuilder<void>(
              future: _ready,
              builder: (context, snapshot) {
                if (snapshot.hasError) {
                  return const Text(
                    'Video önizlemesi açılamadı. Kabul etmeyin; dosyayı kontrol edin.',
                  );
                }
                if (snapshot.connectionState != ConnectionState.done) {
                  return const CircularProgressIndicator();
                }
                return Column(
                  children: [
                    AspectRatio(
                      aspectRatio: _player.value.aspectRatio,
                      child: VideoPlayer(_player),
                    ),
                    VideoProgressIndicator(_player, allowScrubbing: true),
                    TextButton(
                      onPressed: () => setState(() {
                        _player.value.isPlaying
                            ? _player.pause()
                            : _player.play();
                      }),
                      child: const Text('Oynat / duraklat'),
                    ),
                  ],
                );
              },
            ),
            if (widget.audioEvidence case final audio?) _audioSection(audio),
            if (_behaviorFindings.isEmpty) ...[
              Text('Doğrulanacak sıradaki olay: ${widget.eventId}'),
              if (widget.expectedAction != null)
                Text('Beklenen eylem: ${widget.expectedAction}'),
            ],
            for (final finding in _behaviorFindings) _behaviorFields(finding),
            if (!widget.technicalPassed)
              const Text(
                'Teknik denetim başarısız. Bu çıktı kabul edilemez; bulguları inceleyip reddedebilirsiniz.',
              ),
            if (widget.sourceSeconds > 0) ...[
              Text(
                'Extend geçişi: ${widget.sourceSeconds} sn. Geçişin öncesini ve sonrasını izleyin.',
              ),
              TextButton(
                onPressed: () async {
                  await _ready;
                  await _player.seekTo(
                    Duration(
                      milliseconds:
                          ((widget.sourceSeconds - 1).clamp(
                                    0,
                                    widget.sourceSeconds,
                                  ) *
                                  1000)
                              .round(),
                    ),
                  );
                  await _player.play();
                },
                child: const Text('Extend geçişini izle'),
              ),
              CheckboxListTile(
                value: _sourcePreserved,
                title: const Text('Önceki kabul edilmiş bölüm korunmuş'),
                onChanged: (v) => setState(() => _sourcePreserved = v ?? false),
              ),
              TextField(
                controller: _transitionFinding,
                decoration: const InputDecoration(
                  labelText: 'Geçişte hareket, nesne ve ses sürekliliği kanıtı',
                ),
              ),
            ],
            TextField(
              controller: _positions,
              readOnly: widget.readOnly,
              decoration: const InputDecoration(
                labelText: 'Gözlenen karakter ve nesne konumları',
              ),
            ),
            TextField(
              controller: _continuity,
              readOnly: widget.readOnly,
              decoration: const InputDecoration(
                labelText: 'Videonun sonundaki gözlenen durum ve süreklilik',
              ),
            ),
            TextField(
              controller: _finding,
              readOnly: widget.readOnly,
              decoration: const InputDecoration(
                labelText: 'Gözlenen davranış / sapma ve inceleme notu',
              ),
            ),
            if (_behaviorFindings.isEmpty) ...[
              _timestampField(_start, 'Kanıt başlangıcı (sn)'),
              _timestampField(_end, 'Kanıt bitişi (sn)'),
            ],
            for (final key in _checks.keys)
              CheckboxListTile(
                value: _checks[key],
                title: Text(labels[key]!),
                onChanged: widget.readOnly
                    ? null
                    : (value) => setState(() => _checks[key] = value ?? false),
              ),
            Text('İnceleme güveni: ${(_confidence * 100).round()}%'),
            Slider(
              value: _confidence,
              onChanged: widget.readOnly
                  ? null
                  : (value) => setState(() => _confidence = value),
            ),
            const Text(
              'Düşük güvende kabul etmeyin; uzman incelemesi için bekleyin. Otomatik kontroller doğruluk garantisi vermez.',
            ),
            if (_validationError != null)
              Text(
                _validationError!,
                style: const TextStyle(color: Colors.red),
              ),
          ],
        ),
      ),
    ),
    actions: widget.readOnly
        ? [
            TextButton(
              onPressed: () => Navigator.pop(context),
              child: const Text('Kapat'),
            ),
          ]
        : [
            TextButton(
              onPressed: () =>
                  Navigator.pop(context, {..._evidence(), 'decision': 'defer'}),
              child: const Text('Notları kaydet / incelemede tut'),
            ),
            TextButton(
              onPressed: () => Navigator.pop(context, {
                ..._evidence(),
                'accept': false,
                'note': _finding.text.isEmpty
                    ? 'İnsan incelemesinde reddedildi.'
                    : _finding.text,
              }),
              child: const Text('Reddet'),
            ),
            FilledButton(
              onPressed: !widget.technicalPassed
                  ? null
                  : () {
                      final start = _eventStart;
                      final end = _eventEnd;
                      final duration =
                          _player.value.duration.inMilliseconds / 1000;
                      if (!_completeBehaviorEvidence(duration)) {
                        setState(
                          () => _validationError = 'Her davranış için gözlem penceresine denk gelen, sıralı ve çakışmayan bir kanıt aralığı girin ve bulguyu doğrulayın.',
                        );
                        return;
                      }
                      if (_checks.values.any((v) => !v) ||
                          _confidence < 0.8 ||
                          _positions.text.isEmpty ||
                          _continuity.text.isEmpty ||
                          _finding.text.isEmpty ||
                          start == null ||
                          end == null ||
                          _player.value.hasError ||
                          !_player.value.isInitialized ||
                          !start.isFinite ||
                          !end.isFinite ||
                          start <
                              (widget.sourceSeconds - 0.25).clamp(
                                0,
                                widget.sourceSeconds,
                              ) ||
                          end <= widget.sourceSeconds ||
                          end < start ||
                          end > _player.value.duration.inMilliseconds / 1000 ||
                          (widget.sourceSeconds > 0 &&
                              (!_sourcePreserved ||
                                  _transitionFinding.text.trim().isEmpty))) {
                        setState(
                          () => _validationError = 'Tüm kontrolleri tamamlayın, geçerli kanıt zamanlarını girin ve güveni en az %80 olarak belirtin. Kararsızsanız notları kaydedip incelemede tutun.',
                        );
                        return;
                      }
                      Navigator.pop(context, {..._evidence(), 'accept': true});
                    },
              child: const Text('Kanıtla kabul et'),
            ),
          ],
  );
}
