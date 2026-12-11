import 'dart:convert';
import 'dart:async';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:http/http.dart' as http;
import 'package:shared_preferences/shared_preferences.dart';
import 'package:image_picker/image_picker.dart';

import '../models/scenario_clip_plan.dart';
import '../models/scenario_graph.dart';
import '../services/server_api_service.dart';
import 'video_production_review.dart';
import 'video_prompt_preparation.dart';
import '../services/clip_video_store.dart';

/// Planning does not submit. Authentication stays in memory; project IDs persist.
class VideoProductionPanel extends StatefulWidget {
  const VideoProductionPanel({super.key, required this.graph, required this.plan, this.client, this.resolveServerUrl,
    this.videoStore, this.onImported, this.pickReferenceImage});
  final ScenarioGraph graph;
  final ScenarioClipPlan plan;
  final http.Client? client;
  final Future<String> Function()? resolveServerUrl;
  final ClipVideoStore? videoStore;
  final VoidCallback? onImported;
  final Future<XFile?> Function()? pickReferenceImage;
  @override
  State<VideoProductionPanel> createState() => _VideoProductionPanelState();
}

class _VideoProductionPanelState extends State<VideoProductionPanel> {
  final _key = TextEditingController();
  final _characters = TextEditingController();
  final _environment = TextEditingController();
  final _budget = TextEditingController(text: '0');
  Map<String, dynamic>? _project;
  Map<String, dynamic>? _readiness;
  String? _error;
  bool _busy = false;
  int _pathIndex = 0;
  Timer? _pollTimer;
  Uint8List? _referenceBytes;
  String? _referenceName;

  PlannedClip get _firstClip => widget.plan.clipsForScene(widget.graph.startSceneId).first;

  double get _selectedPathSeconds => _paths.isEmpty ? 0 : _paths[_pathIndex]
    .expand(widget.plan.clipsForScene).fold<double>(0, (total, clip) => total + clip.targetDurationS);

  List<List<String>> get _paths {
    final paths = <List<String>>[];
    void walk(String id, List<String> prefix) {
      if (prefix.contains(id) || paths.length >= 100) return;
      final current = [...prefix, id];
      if (widget.graph.endSceneIds.contains(id)) {
        paths.add(current);
      } else {
        for (final edge in widget.graph.transitions.where((e) => e.fromSceneId == id)) {
          walk(edge.toSceneId, current);
        }
      }
    }
    walk(widget.graph.startSceneId, []);
    return paths;
  }

  String get _storageKey => 'video-production:${widget.plan.planId}:$_pathIndex';
  Future<Map<String, dynamic>> _request(String route, {Map<String, dynamic>? body}) async {
    final base = Uri.parse(await (widget.resolveServerUrl ?? ServerApiService.getBaseUrl)());
    if (base.scheme != 'https' && !(base.scheme == 'http' &&
        ['localhost', '127.0.0.1', '10.0.2.2'].contains(base.host))) {
      throw const FormatException('Video üretim onayı için HTTPS sunucu adresi gerekli.');
    }
    final uri = base.resolve('/api/video-production$route');
    final headers = {'Content-Type': 'application/json', 'Authorization': 'Bearer ${_key.text.trim()}'};
    final client = widget.client ?? http.Client();
    late final http.Response response;
    try {
      response = await (body == null ? client.get(uri, headers: headers) :
        client.post(uri, headers: headers, body: jsonEncode(body))).timeout(const Duration(seconds: 45));
    } finally { if (widget.client == null) { client.close(); } }
    final value = jsonDecode(utf8.decode(response.bodyBytes)) as Map<String, dynamic>;
    if (response.statusCode != 200) throw FormatException('İşlem yapılamadı: ${value['code']}');
    return value;
  }

  Future<void> _act(Future<void> Function() action) async {
    setState(() { _busy = true; _error = null; });
    try { await action(); }
    catch (e) { if (mounted) { setState(() => _error = e is FormatException ? e.message.toString() :
      'Sunucu yanıtı alınamadı. Gönderimi tekrarlamadan kayıtlı durumu yenileyin.'); } }
    finally { if (mounted) setState(() => _busy = false); }
  }

  Future<void> _refresh() async {
    final prefs = await SharedPreferences.getInstance();
    final id = _project?['id'] as String? ?? prefs.getString(_storageKey);
    if (id == null) { return; }
    final p = await _request('/projects/$id');
    if (mounted) { setState(() => _project = p); _schedulePoll(); }
  }

  void _schedulePoll() {
    _pollTimer?.cancel();
    final ops = _project?['operations'] as List? ?? [];
    if (!mounted || ops.isEmpty || _project?['cancelled'] == true) return;
    final op = ops.last as Map;
    if (!['RUNNING', 'CHECKING'].contains(op['state'])) return;
    _pollTimer = Timer(const Duration(seconds: 2), () {
      if (!mounted) return;
      if (_busy) { _schedulePoll(); return; }
      _act(() async {
        await _request('/operations/${op['id']}/poll', body: {});
        await _refresh();
      });
    });
  }

  Future<void> _plan() async {
    final prefs = await SharedPreferences.getInstance();
    if (prefs.getString(_storageKey) != null) {
      await _refresh();
      return;
    }
    if (_characters.text.trim().isEmpty || _environment.text.trim().isEmpty) {
      throw const FormatException('Senaryodaki karakter ve ortam tanımını girin.');
    }
    if (_referenceBytes == null) throw const FormatException('İlk video için ürettiğiniz başlangıç görselini seçin.');
    final path = _paths[_pathIndex];
    final clips = [for (final id in path)
      ...(widget.plan.clips.where((c) => c.sceneId == id).toList()
        ..sort((a, b) => a.orderInScene.compareTo(b.orderInScene)))];
    final p = await _request('/projects', body: {
      'context': {'scenarioId': widget.graph.scenarioId, 'planId': widget.plan.planId,
        'behaviorId': widget.graph.behaviorId, 'cardVersion': widget.graph.cardVersion,
        'ageGroup': widget.graph.toJson()['ageGroup'] ?? {'ageMonths': widget.graph.toJson()['ageMonths']},
        'characters': _characters.text.trim(), 'environment': _environment.text.trim(),
        'graph': widget.graph.toJson(), 'plan': widget.plan.toJson(), 'path': path},
      'events': [for (final c in clips) {'id': c.id, 'clipId': c.id, 'sceneId': c.sceneId,
        'action': c.plannedAction, 'productionPrompt': c.productionPrompt,
        'targetDurationS': c.targetDurationS,
        'voiceoverInstructions': c.voiceoverInstructions}],
      // Project limits are not reusable spending approval.
      'budgetMinor': int.tryParse(_budget.text) ?? 0, 'maxAttempts': 12,
      'targetSeconds': clips.fold<double>(0, (total, clip) => total + clip.targetDurationS),
    });
    await prefs.setString(_storageKey, p['id'] as String);
    if (mounted) setState(() => _project = p);
    await _uploadReference(p['id'] as String);
    await _request('/projects/${p['id']}/quotes', body: {'seconds': clips.first.targetDurationS});
    await _refresh();
  }

  Future<void> _chooseReference() async {
    final file = await (widget.pickReferenceImage?.call() ?? ImagePicker().pickImage(source: ImageSource.gallery));
    if (file == null) return;
    final bytes = await file.readAsBytes();
    if (bytes.isEmpty || bytes.length > 8 * 1024 * 1024) throw const FormatException('Başlangıç görseli en fazla 8 MB olabilir.');
    if (!mounted) return;
    setState(() { _referenceBytes = bytes; _referenceName = file.name; });
    if (_project != null) { await _uploadReference(_project!['id'] as String); await _refresh(); }
  }

  Future<void> _uploadReference(String projectId) async {
    final base = Uri.parse(await (widget.resolveServerUrl ?? ServerApiService.getBaseUrl)());
    if (base.scheme != 'https' && !(base.scheme == 'http' && ['localhost', '127.0.0.1', '10.0.2.2'].contains(base.host))) {
      throw const FormatException('Başlangıç görselini yüklemek için güvenli sunucu adresi gerekli.');
    }
    final request = http.MultipartRequest('POST', base.resolve('/api/video-production/projects/$projectId/reference-image'))
      ..headers['Authorization'] = 'Bearer ${_key.text.trim()}'
      ..files.add(http.MultipartFile.fromBytes('image', _referenceBytes!, filename: _referenceName ?? 'initial.png'));
    final client = widget.client ?? http.Client();
    try {
      final response = await http.Response.fromStream(await client.send(request).timeout(const Duration(seconds: 45)));
      if (response.statusCode != 200) throw const FormatException('Başlangıç görseli yüklenemedi veya geçerli bir PNG/JPEG/WebP değil.');
    } finally { if (widget.client == null) { client.close(); } }
  }

  Future<void> _importAccepted() async {
    final p = _project!;
    final base = Uri.parse(await ServerApiService.getBaseUrl());
    if (base.scheme != 'https' && !['localhost', '127.0.0.1', '10.0.2.2'].contains(base.host)) {
      throw const FormatException('Video aktarımı için güvenli sunucu adresi gerekli.');
    }
    final existing = await widget.videoStore!.loadPlan(widget.plan.planId);
    for (final v in p['versions'] as List) {
      final clipId = v['eventId'] as String;
      if (existing.containsKey(clipId)) continue;
      final uri = base.resolve('/api/video-production/projects/${p['id']}/clips/$clipId');
      final response = await http.get(uri, headers: {'Authorization': 'Bearer ${_key.text.trim()}'})
        .timeout(const Duration(seconds: 150));
      if (response.statusCode != 200) throw const FormatException('Kabul edilmiş klip aktarılamadı. Önceki eşlemeler korundu.');
      await widget.videoStore!.attachBytes(planId: widget.plan.planId, clipId: clipId,
        bytes: response.bodyBytes, fileName: '$clipId.mp4');
    }
    widget.onImported?.call();
  }

  @override
  void dispose() {
    _pollTimer?.cancel();
    _key.dispose(); _characters.dispose(); _environment.dispose(); _budget.dispose(); super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final ops = (_project?['operations'] as List?) ?? [];
    final op = ops.isEmpty ? null : ops.last as Map<String, dynamic>;
    final quote = op?['quote'] as Map<String, dynamic>?;
    final state = op?['state'];
    const statusLabels = {'DRAFT': 'Taslak', 'AWAITING_APPROVAL': 'İşlem onayı bekleniyor',
      'APPROVED': 'Gönderim onaylandı', 'SUBMITTING': 'Kuyruğa gönderiliyor', 'SUBMISSION_UNKNOWN': 'Gönderim sonucu belirsiz',
      'RUNNING': 'Video üretiliyor', 'CHECKING': 'Video denetleniyor', 'REVIEW_REQUIRED': 'İnceleme ve kabul bekleniyor',
      'ACCEPTED': 'Son video kabul edildi', 'FAILED': 'İşlem veya çıktı reddedildi', 'CANCELLED': 'İptal edildi', 'COMPLETED': 'Tamamlandı'};
    final inspection = op?['data']?['inspection'] as Map?;
    final disabled = _busy || _key.text.trim().isEmpty;
    return Card(child: Padding(padding: const EdgeInsets.all(12), child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        const Text('Kontrollü video üretimi', style: TextStyle(fontWeight: FontWeight.bold)),
        Text('Hedef: ${_selectedPathSeconds.toStringAsFixed(0)} sn planlanan içerik. Varsayılan sağlayıcı ücretsiz simülasyondur. Her yeni ücretli işlem ayrı teklif ve onay bekler.'),
        const Text('İlk video → denetim → inceleme ve kabul → yeni onay → video üzerinden extend → yeniden denetim. Her sonuç incelenmeden devam durur.'),
        const Text('Başlangıç görselini siz üretip yüklersiniz. Fal üzerinden görsel üretimi yapılmaz.'),
        VideoPromptPreparation(plan: widget.plan, clip: _firstClip, english: widget.graph.language == 'en'),
        TextField(controller: _key, obscureText: true, onChanged: (_) => setState(() {}),
          decoration: const InputDecoration(labelText: 'Video üretimi oturum anahtarı')),
        if (_referenceBytes != null) Image.memory(_referenceBytes!, height: 120, fit: BoxFit.contain,
          errorBuilder: (_, _, _) => const Text('Görsel önizlemesi açılamadı. Dosyayı kontrol edin.')),
        if (_referenceName != null) Text('Seçilen görsel: $_referenceName'),
        if (_project?['referenceImage'] != null) Text('Sunucuda başlangıç görseli kayıtlı: ${_project!['referenceImage']['width']} × ${_project!['referenceImage']['height']}'),
        if (_project?['accepted'] == null && !['SUBMITTING', 'SUBMISSION_UNKNOWN', 'RUNNING', 'CHECKING', 'REVIEW_REQUIRED'].contains(_project?['state']))
          OutlinedButton(onPressed: _busy || _project?['cancelled'] == true ? null : () => _act(_chooseReference),
            child: const Text('Başlangıç görselini seç')),
        if (_project == null) ...[
          DropdownButton<int>(value: _pathIndex, isExpanded: true,
            items: [for (var i = 0; i < _paths.length; i++) DropdownMenuItem(value: i,
              child: Text('Yol ${i + 1}: ${_paths[i].join(' → ')}', overflow: TextOverflow.ellipsis))],
            onChanged: _busy ? null : (v) => setState(() => _pathIndex = v!)),
          TextField(controller: _characters, decoration: const InputDecoration(labelText: 'Senaryodaki karakter tanımı')),
          TextField(controller: _environment, decoration: const InputDecoration(labelText: 'Senaryodaki ortam tanımı')),
          TextField(controller: _budget, keyboardType: TextInputType.number,
            decoration: const InputDecoration(labelText: 'Proje maliyet sınırı (sent USD; işlem onayı değildir)')),
        ],
        Wrap(spacing: 8, children: [
          TextButton(onPressed: disabled ? null : () => _act(() async {
            final value = await _request('/readiness');
            if (mounted) setState(() => _readiness = value);
          }), child: const Text('Sunucu hazırlığını kontrol et')),
          OutlinedButton(onPressed: disabled ? null : () => _act(_plan), child: const Text('Planla / kayıtlı işe dön')),
          TextButton(onPressed: disabled ? null : () => _act(_refresh), child: const Text('Durumu yenile')),
        ]),
        if (_readiness != null) ...[
          Text(_readiness!['simulated'] == true ? 'Sunucu ücretsiz deneme modunda.' : 'Sunucu canlı sağlayıcı için yapılandırılmış.'),
          for (final capability in (_readiness!['capabilities'] as Map? ?? {}).values) ...[
            Text('Model: ${capability['endpoint']}'),
            for (final blocker in capability['blockers'] as List? ?? [])
              Text(switch (blocker) {
                'reference_price_unbounded' => 'Extend kaynak videosunun üst maliyeti doğrulanmadı; ücretli gönderim kapalı.',
                'model_fallback_unverified' => 'Modelin otomatik başka modele geçmeyeceği doğrulanmadı; ücretli gönderim kapalı.',
                'price_expired' => 'Fiyat kaydı eskidi; sunucuda yenilenmeli.',
                _ => 'Hazırlık kontrolü gerekli: $blocker',
              }),
          ],
        ],
        if (_project != null) ...[
          Text('Durum: ${statusLabels[_project!['state']] ?? _project!['state']} · kabul edilmiş süre: ${(_project!['accepted'] as Map?)?['seconds'] ?? 0} sn'),
          Text(_project!['simulated'] == true ? 'Ücretsiz simülasyon; gerçek video üretilmez.' : 'Canlı sağlayıcı; her ücretli işlem ayrı onay gerektirir.'),
          if (_project!['simulated'] != true && (_project!['versions'] as List?)?.isNotEmpty == true && widget.videoStore != null)
            OutlinedButton(onPressed: disabled ? null : () => _act(_importAccepted),
              child: const Text('Kabul edilmiş klipleri graf eşlemelerine aktar')),
          Text('Tahmini: ${_project!['estimatedMinor']} · rezerve: ${_project!['reservedMinor']} · doğrulanan: ${_project!['confirmedMinor']} sent USD'),
          if (quote == null && _project!['referenceImage'] != null && _project!['cancelled'] != true)
            OutlinedButton(onPressed: disabled ? null : () => _act(() async {
              await _request('/projects/${_project!['id']}/quotes', body: {'seconds': _firstClip.targetDurationS});
              await _refresh();
            }), child: const Text('İlk video teklifini hazırla')),
          if (quote != null) ...[
            Text('İşlem: ${quote['type']} · model: ${quote['endpoint']} · ek süre: ${quote['requestedSeconds']} sn'),
            Text('Kaynak sürüm: ${quote['sourceVersion'] ?? 'İlk klip'}'),
            Text('Tahmini: ${quote['estimateMinor']} · üst sınır: ${quote['ceilingMinor']} sent ${quote['currency']}'),
            Text('Üretilecek: ${quote['promptSummary']}'),
            if (quote['fallbackControl']?['verification'] == 'documented-request-headers')
              const Text('Otomatik tekrar ve farklı modele geçiş kapalı talebi gönderilir. Model içi davranış henüz canlı denemede doğrulanmadı.'),
            if (state == 'AWAITING_APPROVAL') FilledButton(onPressed: disabled ? null : () => _act(() async {
              await _request('/operations/${op!['id']}/approve', body: {'fingerprint': op['fingerprint']});
              await _refresh();
            }), child: const Text('Yalnız bu teklifi onayla')),
            if (state == 'APPROVED') FilledButton(onPressed: disabled ? null : () => _act(() async {
              await _request('/operations/${op!['id']}/submit', body: {}); await _refresh();
            }), child: const Text('Onaylanan işlemi gönder')),
            if (state == 'RUNNING') TextButton(onPressed: disabled ? null : () => _act(() async {
              await _request('/operations/${op!['id']}/poll', body: {}); await _refresh();
            }), child: const Text('Kuyruk sonucunu kontrol et')),
            if (op?['data']?['result']?['findings'] case final List findings)
              for (final finding in findings) Text('$finding'),
            if (state == 'CHECKING') const Text('Video denetleniyor. Sonuç tamamlanmadan extend yapılamaz.'),
            if (inspection != null) ...[
              if (inspection['expectedAction'] != null) Text('Videoda doğrulanacak eylem: ${inspection['expectedAction']}'),
              Text(inspection['technicalPassed'] == true ? 'Otomatik teknik kontroller geçti; davranış ve geçiş incelemesi gerekli.' :
                'Teknik denetim başarısız; kabul ve devam engellendi.'),
              for (final check in inspection['checks'] as List? ?? [])
                Text('${check['status'] == 'PASS' ? '✓' : check['status'] == 'FAIL' ? '✗' : 'İnceleme'} ${check['message']}'),
            ],
            if (state == 'REVIEW_REQUIRED') const Text('Denetim ve kabul bekleniyor. Yeni extend teklifi oluşturulamaz.'),
            if (op?['data']?['review']?['note'] case final String note)
              Text('Son inceleme notu: $note'),
            if (state == 'REVIEW_REQUIRED' && _project!['simulated'] == true)
              const Text('İnceleme bekliyor. Simülasyon çıktısı oynatılabilir video olarak kabul edilemez.'),
            if (state == 'REVIEW_REQUIRED' && _project!['simulated'] != true)
              OutlinedButton(onPressed: disabled ? null : () => _act(() async {
                final base = Uri.parse(await (widget.resolveServerUrl ?? ServerApiService.getBaseUrl)());
                if (!context.mounted) return;
                final accepted = _project!['accepted'] as Map?;
                final review = await showDialog<Map<String, dynamic>>(context: context, builder: (_) => VideoProductionReview(
                  url: base.resolve('/api/video-production/operations/${op!['id']}/media'), token: _key.text.trim(),
                  eventId: quote['eventId'] as String,
                  inspectionId: inspection?['id'] as String? ?? '',
                  technicalPassed: inspection?['technicalPassed'] == true,
                  expectedAction: inspection?['expectedAction'] as String?,
                  sourceSeconds: (accepted?['seconds'] as num?)?.toDouble() ?? 0,
                  initialReview: op['data']?['review'] as Map<String, dynamic>?,
                  completed: List<String>.from(accepted?['observed']?['completedEvents'] ?? []),
                  previousTimes: List<dynamic>.from(accepted?['timestamps'] ?? [])));
                if (review != null) { await _request('/operations/${op!['id']}/review', body: review); await _refresh(); }
              }), child: const Text('Önizle ve kanıtla incele')),
            if (['ACCEPTED', 'FAILED'].contains(state) && _project!['state'] != 'COMPLETED' &&
                (_project!['accepted'] != null || _project!['referenceImage'] != null))
              OutlinedButton(onPressed: disabled ? null : () => _act(() async {
                await _request('/projects/${_project!['id']}/quotes', body: {'seconds': _project!['accepted'] == null ? _firstClip.targetDurationS : 8}); await _refresh();
              }), child: const Text('Sıradaki işlem için yeni teklif hazırla')),
          ],
          TextButton(onPressed: disabled || _project!['cancelled'] == true ? null : () => _act(() async {
            await _request('/projects/${_project!['id']}/cancel', body: {}); await _refresh();
          }), child: const Text('Sonraki gönderimleri iptal et')),
        ],
        if (_error != null) Text(_error!, style: const TextStyle(color: Colors.red)),
        if (_busy) const LinearProgressIndicator(),
      ],
    )));
  }
}
