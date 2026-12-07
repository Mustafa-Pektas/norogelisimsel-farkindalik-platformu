import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../models/scenario_clip_plan.dart';

/// Prompt preparation is local and does not require a server or API key.
class VideoPromptPreparation extends StatelessWidget {
  const VideoPromptPreparation({super.key, required this.plan, required this.clip, this.english = false});

  final ScenarioClipPlan plan;
  final PlannedClip clip;
  final bool english;

  Future<void> _copy(BuildContext context, String text) async {
    try {
      await Clipboard.setData(ClipboardData(text: text));
      if (context.mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Prompt kopyalandı.')),
        );
      }
    } catch (_) {
      if (context.mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Prompt kopyalanamadı. Tekrar deneyin.')),
        );
      }
    }
  }

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      Text('İlk klip: ${clip.id} · ${clip.targetDurationS} sn'),
      const Text('Önce görsel promptunu kopyalayıp görseli dışarıda üretin. Ardından görseli seçip ilk video promptunu kullanın. Promptları görmek ve kopyalamak için anahtar gerekmez; üretim isteği gönderilmez.'),
      ExpansionTile(
        key: const ValueKey('initial-image-prompt'),
        title: const Text('1. Başlangıç görseli promptu'),
        children: [Padding(padding: const EdgeInsets.all(12),
          child: SelectableText(plan.initialImagePromptFor(clip, english: english)))],
      ),
      OutlinedButton.icon(
        key: const ValueKey('copy-initial-image-prompt'),
        onPressed: () => _copy(context, plan.initialImagePromptFor(clip, english: english)),
        icon: const Icon(Icons.copy),
        label: const Text('Başlangıç görseli promptunu kopyala'),
      ),
      ExpansionTile(
        key: const ValueKey('initial-video-prompt'),
        title: const Text('2. İlk video promptu'),
        children: [Padding(padding: const EdgeInsets.all(12),
          child: SelectableText(plan.initialVideoPromptFor(clip, english: english)))],
      ),
      OutlinedButton.icon(
        key: const ValueKey('copy-initial-video-prompt'),
        onPressed: clip.voiceoverInstructions == null ? null :
          () => _copy(context, plan.initialVideoPromptFor(clip, english: english)),
        icon: const Icon(Icons.copy),
        label: const Text('İlk video promptunu kopyala'),
      ),
      if (clip.voiceoverInstructions == null) ...[
        const Text('Bu eski planda ayrı ses yönergesi eksik. Tam video promptu için ses yönergesini tamamlayın. Mevcut görüntü yönergesini ayrıca kopyalayabilirsiniz.'),
        TextButton(
          key: const ValueKey('copy-initial-video-visual-prompt'),
          onPressed: () => _copy(context, plan.visualPromptFor(clip)),
          child: const Text('İlk videonun yalnız görüntü yönergesini kopyala'),
        ),
      ],
    ],
  );
}
