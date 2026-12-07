import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../models/scenario_generation_request.dart';
import '../models/staged_scenario_workspace.dart';
import 'scenario_graph_screen.dart';
import 'clip_production_plan_screen.dart';
import '../services/clip_video_store.dart';

class StagedScenarioScreen extends StatefulWidget {
  const StagedScenarioScreen({
    super.key,
    required this.request,
    required this.send,
    this.preferences = SharedPreferences.getInstance,
    this.videoStore,
  });
  final ScenarioGenerationRequest request;
  final StageTransport send;
  final Future<SharedPreferences> Function() preferences;
  final ClipVideoStore? videoStore;
  @override
  State<StagedScenarioScreen> createState() => _StagedScenarioScreenState();
}

class _StagedScenarioScreenState extends State<StagedScenarioScreen> {
  late final StagedScenarioWorkspace flow;
  bool loading = true;
  String? uiError;
  @override
  void initState() {
    super.initState();
    flow = StagedScenarioWorkspace(
      request: widget.request,
      send: widget.send,
      preferences: widget.preferences,
    );
    flow.addListener(refresh);
    flow
        .restore()
        .catchError((Object e) {
          uiError = e.toString();
        })
        .whenComplete(() {
          if (mounted) setState(() => loading = false);
        });
  }

  void refresh() {
    if (mounted) setState(() {});
  }

  @override
  void dispose() {
    flow.removeListener(refresh);
    flow.dispose();
    super.dispose();
  }

  Future<void> act(Future<void> Function() action) async {
    try {
      await action();
    } catch (e) {
      if (mounted) setState(() => uiError = e.toString());
    }
  }

  Widget button(String label, Future<void> Function()? action) => Padding(
    padding: const EdgeInsets.symmetric(vertical: 4),
    child: FilledButton(
      onPressed: flow.busy || loading || action == null
          ? null
          : () => act(action),
      child: Text(label),
    ),
  );
  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Aşamalı senaryo ve üretim planı')),
    body: loading
        ? const Center(child: CircularProgressIndicator())
        : ListView(
            padding: const EdgeInsets.all(16),
            children: [
              Text(
                '${widget.request.ageDescription} · ${widget.request.production!.targetDurationS} sn hedef · ${widget.request.production!.maxClipDurationS} sn klip sınırı',
              ),
              const Text(
                'İki üretim çağrısı; plan kodla hazırlanır. Yapısal kontroller içerik ve gerçek video kabulü değildir.',
              ),
              if (flow.busy)
                Text('${flow.pending}: yanıt bekleniyor; otomatik tekrar yok.'),
              if (flow.error != null) SelectableText(flow.error!),
              if (uiError != null) SelectableText(uiError!),
              const Text(
                '1. Olaylar ve eylem bütçesi',
                style: TextStyle(fontSize: 20),
              ),
              button(
                'Olayları ve bütçeyi üret',
                flow.outlineAttempted ? null : flow.generateOutline,
              ),
              if (flow.outline != null) ...[
                if ((flow.outline!['closingEvents'] as List).isNotEmpty &&
                    (flow.outline!['alternatives'] as List).length > 1)
                  button('Ortak kapanışı dallara ayır', () async {
                    final reason = await showDialog<String>(
                      context: context, builder: (_) => const _ClosureRevisionDialog());
                    if (reason != null) await flow.separateClosures(reason);
                  }),
                for (final revision in flow.history.where((entry) => entry.containsKey('revision')))
                  Text('Revizyon · ${revision['reason']} · ${revision['events'] ?? revision['eventId']}'),
                Text(
                  flow.budgetValid
                      ? 'Bütçe kontrolü geçti. Eylem çeşitliliğini, süre gerçekçiliğini ve kapanışı inceleyin.'
                      : 'İlk aşama değişti; sonraki aşamalar geçersiz. Bütçeyi yeniden doğrulayın.',
                ),
                if (flow.budgetValid && flow.budget != null)
                  for (final p in flow.budget!['paths'])
                    Text(
                      'Hesaplanan yol: ${p['targetDurationS']} sn · ${p['clipCount']} klip',
                    ),
                for (final e in [
                  ...flow.outline!['commonEvents'],
                  for (final a in flow.outline!['alternatives']) ...a['events'],
                  ...flow.outline!['closingEvents'],
                ])
                  ExpansionTile(
                    title: Text('${e['id']} · ${e['title']}'),
                    children: [
                      Text(
                        '${e['eventPhase']} · ${jsonEncode(e['production'])}',
                      ),
                      TextFormField(
                        key: ValueKey('staged-event-${e['id']}'),
                        initialValue: e['description'] as String,
                        maxLines: null,
                        decoration: const InputDecoration(
                          labelText: 'Eylem açıklaması',
                        ),
                        enabled: !flow.busy,
                        onChanged: (value) => act(
                          () => flow.editDescription(e['id'] as String, value),
                        ),
                      ),
                    ],
                  ),
                if (!flow.budgetValid)
                  button('Bütçeyi yeniden doğrula', flow.reviewBudget),
                button(
                  flow.reviewed
                      ? 'Olay incelemesi kaydedildi'
                      : 'Olayları inceledim; devam et',
                  flow.budgetValid && !flow.reviewed
                      ? flow.approveOutline
                      : null,
                ),
              ],
              const Text(
                '2. Başlangıç durumları ve geçişler',
                style: TextStyle(fontSize: 20),
              ),
              button(
                'Durumları ve geçişleri üret',
                flow.reviewed && flow.budgetValid && !flow.statesAttempted
                    ? flow.generateStates
                    : null,
              ),
              if (flow.canRetryStates)
                button('Aynı taslakla durumları yeniden dene', flow.retryStates),
              if (flow.states != null) ...[
                const Text(
                  'Yapı ve durum bağlantıları geçerli. Açıklamaların etkilerle aynı eylemi anlatmasını, görünümü ve sahne sürekliliğini inceleyin.',
                ),
                ExpansionTile(
                  title: const Text('Durum ve geçiş ayrıntıları'),
                  children: [
                    SelectableText(
                      const JsonEncoder.withIndent('  ').convert(flow.states),
                    ),
                  ],
                ),
                button(
                  'Olay grafını göster',
                  () => Navigator.of(context).push<void>(
                    MaterialPageRoute(
                      builder: (_) => ScenarioGraphScreen(
                        graph: flow.graph,
                        sourceLabel: 'Aşamalı model çıktısından doğrulandı',
                      ),
                    ),
                  ),
                ),
                button(
                  flow.statesReviewed
                      ? 'Durum incelemesi kaydedildi'
                      : 'Durumları inceledim; planı aç',
                  flow.statesReviewed ? null : flow.approveStates,
                ),
              ],
              const Text('3. Kodla klip planı', style: TextStyle(fontSize: 20)),
              button(
                'Klip planını kodla hazırla',
                flow.statesReviewed && flow.plan == null
                    ? flow.buildPlan
                    : null,
              ),
              if (flow.plan != null)
                button(
                  'Planı ve birleşik promptları aç',
                  () => Navigator.of(context).push<void>(
                    MaterialPageRoute(
                      builder: (_) => ClipProductionPlanScreen(
                        providedPlan: (graph: flow.graph!, plan: flow.plan!),
                        rawPlanJson: jsonEncode(flow.plan!.toJson()),
                        videoStore: widget.videoStore,
                        sourceContext: {
                          'source': 'code_from_validated_events',
                          'outlineRaw': flow.outlineRaw,
                          'statesRaw': flow.statesRaw,
                          'request': flow.request.toJson(),
                          'stageHistory': flow.history,
                        },
                      ),
                    ),
                  ),
                ),
              button('Aşamaları kaydet', flow.save),
              ExpansionTile(
                title: const Text('Ham yanıtlar ve aşama geçmişi'),
                children: [
                  SelectableText(
                    const JsonEncoder.withIndent('  ').convert(flow.history),
                  ),
                ],
              ),
              button(
                'Önceki çalışmayı koru ve yeni çalışma başlat',
                flow.newRun,
              ),
            ],
          ),
  );
}

class _ClosureRevisionDialog extends StatefulWidget {
  const _ClosureRevisionDialog();
  @override
  State<_ClosureRevisionDialog> createState() => _ClosureRevisionDialogState();
}

class _ClosureRevisionDialogState extends State<_ClosureRevisionDialog> {
  String reason = '';
  @override
  Widget build(BuildContext context) => AlertDialog(
    title: const Text('Dala özgü kapanış revizyonu'),
    content: TextField(
      decoration: const InputDecoration(labelText: 'Ayrı kapanış gerekçesi',
        helperText: 'Her dal aynı eylem ve süre bütçesiyle kendi kapanışını alır.'),
      onChanged: (value) => setState(() => reason = value.trim()),
    ),
    actions: [
      TextButton(onPressed: () => Navigator.pop(context), child: const Text('İptal')),
      FilledButton(onPressed: reason.isEmpty ? null : () => Navigator.pop(context, reason),
        child: const Text('Revizyonu kaydet')),
    ],
  );
}
