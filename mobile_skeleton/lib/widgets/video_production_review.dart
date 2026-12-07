import 'package:flutter/material.dart';
import 'package:video_player/video_player.dart';

/// Observations are explicit human evidence, never inferred from a prompt.
class VideoProductionReview extends StatefulWidget {
  const VideoProductionReview({super.key, required this.url, required this.token,
    required this.eventId, required this.completed, required this.previousTimes,
    required this.inspectionId, this.sourceSeconds = 0, this.technicalPassed = false, this.initialReview, this.expectedAction});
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
  @override
  State<VideoProductionReview> createState() => _VideoProductionReviewState();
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
  bool _sourcePreserved = false;
  String? _validationError;
  final _checks = <String, bool>{
    'behaviorMatches': false, 'orderMatches': false, 'charactersMatch': false,
    'environmentMatches': false, 'audioRelationMatches': false,
    'noRepetition': false, 'continuousTimeline': false, 'transitionMatches': false,
  };
  static const labels = {
    'behaviorMatches': 'Hedef davranış görünüyor', 'orderMatches': 'Olay sırası doğru',
    'charactersMatch': 'Karakterler tutarlı', 'environmentMatches': 'Ortam tutarlı',
    'audioRelationMatches': 'Ses ve tepki ilişkisi uygun (veya bu olay için gerekmiyor)',
    'noRepetition': 'Tekrar veya süre doldurma yok', 'continuousTimeline': 'Zaman çizelgesi kesintisiz',
    'transitionMatches': 'Önceki kabul edilmiş videodan geçiş tutarlı',
  };
  double _confidence = 0.5;
  @override
  void initState() {
    super.initState();
    final draft = widget.initialReview;
    if (draft != null) {
      _positions.text = '${draft['observed']?['positions']?['description'] ?? ''}';
      _continuity.text = '${draft['observed']?['continuity'] ?? ''}';
      _finding.text = '${draft['note'] ?? ''}';
      _confidence = ((draft['confidence'] as num?)?.toDouble() ?? 0.5).clamp(0, 1);
      _sourcePreserved = draft['technicalReview']?['sourcePreserved'] == true;
      _transitionFinding.text = '${draft['transitionEvidence']?['finding'] ?? ''}';
      for (final key in _checks.keys) {
        _checks[key] = (draft[key] ?? draft['technicalReview']?[key]) == true;
      }
      for (final time in draft['timestamps'] as List? ?? []) {
        if (time['eventId'] == widget.eventId) {
          _start.text = '${time['start']}'; _end.text = '${time['end']}';
        }
      }
    }
    _player = VideoPlayerController.networkUrl(widget.url, httpHeaders: {'Authorization': 'Bearer ${widget.token}'});
    _ready = _player.initialize();
  }
  @override
  void dispose() {
    _player.dispose();
    for (final c in [_positions, _continuity, _finding, _start, _end, _transitionFinding]) { c.dispose(); }
    super.dispose();
  }
  Map<String, dynamic> _evidence() {
    final duration = _player.value.duration.inMilliseconds / 1000;
    return {'inspectionId': widget.inspectionId,
      'note': _finding.text.trim().isEmpty ? 'İnceleme tamamlanmadı.' : _finding.text.trim(), 'confidence': _confidence,
      for (final key in ['behaviorMatches', 'orderMatches', 'charactersMatch', 'environmentMatches', 'audioRelationMatches']) key: _checks[key],
      'technicalReview': {for (final key in ['noRepetition', 'continuousTimeline', 'transitionMatches']) key: _checks[key],
        'sourcePreserved': _sourcePreserved},
      'observed': {'positions': {'description': _positions.text}, 'continuity': _continuity.text,
        'completedEvents': [...widget.completed, widget.eventId]},
      'timestamps': [...widget.previousTimes, if (double.tryParse(_start.text) != null && double.tryParse(_end.text) != null)
        {'eventId': widget.eventId, 'start': double.parse(_start.text), 'end': double.parse(_end.text), 'finding': _finding.text}],
      if (widget.sourceSeconds > 0) 'transitionEvidence': {
        'start': (widget.sourceSeconds - 1).clamp(0, widget.sourceSeconds),
        'end': (widget.sourceSeconds + 1).clamp(0, duration), 'finding': _transitionFinding.text.trim()},
    };
  }
  @override
  Widget build(BuildContext context) => AlertDialog(
    title: const Text('Videoyu ve davranış kanıtını incele'),
    content: SizedBox(width: 600, child: SingleChildScrollView(child: Column(children: [
      FutureBuilder<void>(future: _ready, builder: (context, snapshot) {
        if (snapshot.hasError) return const Text('Video önizlemesi açılamadı. Kabul etmeyin; dosyayı kontrol edin.');
        if (snapshot.connectionState != ConnectionState.done) return const CircularProgressIndicator();
        return Column(children: [AspectRatio(aspectRatio: _player.value.aspectRatio, child: VideoPlayer(_player)),
          VideoProgressIndicator(_player, allowScrubbing: true),
          TextButton(onPressed: () => setState(() { _player.value.isPlaying ? _player.pause() : _player.play(); }),
            child: const Text('Oynat / duraklat'))]);
      }),
      Text('Doğrulanacak sıradaki olay: ${widget.eventId}'),
      if (widget.expectedAction != null) Text('Beklenen eylem: ${widget.expectedAction}'),
      if (!widget.technicalPassed) const Text('Teknik denetim başarısız. Bu çıktı kabul edilemez; bulguları inceleyip reddedebilirsiniz.'),
      if (widget.sourceSeconds > 0) ...[
        Text('Extend geçişi: ${widget.sourceSeconds} sn. Geçişin öncesini ve sonrasını izleyin.'),
        TextButton(onPressed: () async {
          await _ready;
          await _player.seekTo(Duration(milliseconds: ((widget.sourceSeconds - 1).clamp(0, widget.sourceSeconds) * 1000).round()));
          await _player.play();
        }, child: const Text('Extend geçişini izle')),
        CheckboxListTile(value: _sourcePreserved, title: const Text('Önceki kabul edilmiş bölüm korunmuş'),
          onChanged: (v) => setState(() => _sourcePreserved = v ?? false)),
        TextField(controller: _transitionFinding, decoration: const InputDecoration(labelText: 'Geçişte hareket, nesne ve ses sürekliliği kanıtı')),
      ],
      TextField(controller: _positions, decoration: const InputDecoration(labelText: 'Gözlenen karakter ve nesne konumları')),
      TextField(controller: _continuity, decoration: const InputDecoration(labelText: 'Videonun sonundaki gözlenen durum ve süreklilik')),
      TextField(controller: _finding, decoration: const InputDecoration(labelText: 'Gözlenen davranış / sapma ve inceleme notu')),
      TextField(controller: _start, decoration: const InputDecoration(labelText: 'Kanıt başlangıcı (sn)'), keyboardType: TextInputType.number),
      TextField(controller: _end, decoration: const InputDecoration(labelText: 'Kanıt bitişi (sn)'), keyboardType: TextInputType.number),
      for (final key in _checks.keys) CheckboxListTile(value: _checks[key], title: Text(labels[key]!),
        onChanged: (value) => setState(() => _checks[key] = value ?? false)),
      Text('İnceleme güveni: ${(_confidence * 100).round()}%'),
      Slider(value: _confidence, onChanged: (value) => setState(() => _confidence = value)),
      const Text('Düşük güvende kabul etmeyin; uzman incelemesi için bekleyin. Otomatik kontroller doğruluk garantisi vermez.'),
      if (_validationError != null) Text(_validationError!, style: const TextStyle(color: Colors.red)),
    ]))),
    actions: [
      TextButton(onPressed: () => Navigator.pop(context, {..._evidence(), 'decision': 'defer'}),
        child: const Text('Notları kaydet / incelemede tut')),
      TextButton(onPressed: () => Navigator.pop(context, {'accept': false,
        'note': _finding.text.isEmpty ? 'İnsan incelemesinde reddedildi.' : _finding.text}), child: const Text('Reddet')),
      FilledButton(onPressed: !widget.technicalPassed ? null : () {
        final start = double.tryParse(_start.text); final end = double.tryParse(_end.text);
        if (_checks.values.any((v) => !v) || _confidence < 0.8 || _positions.text.isEmpty ||
            _continuity.text.isEmpty || _finding.text.isEmpty || start == null || end == null || _player.value.hasError ||
            !_player.value.isInitialized || !start.isFinite || !end.isFinite ||
            start < (widget.sourceSeconds - 0.25).clamp(0, widget.sourceSeconds) || end <= widget.sourceSeconds ||
            end < start || end > _player.value.duration.inMilliseconds / 1000 ||
            (widget.sourceSeconds > 0 && (!_sourcePreserved || _transitionFinding.text.trim().isEmpty))) {
          setState(() => _validationError = 'Tüm kontrolleri tamamlayın, geçerli kanıt zamanlarını girin ve güveni en az %80 olarak belirtin. Kararsızsanız notları kaydedip incelemede tutun.');
          return;
        }
        Navigator.pop(context, {..._evidence(), 'accept': true});
      }, child: const Text('Kanıtla kabul et')),
    ],
  );
}
