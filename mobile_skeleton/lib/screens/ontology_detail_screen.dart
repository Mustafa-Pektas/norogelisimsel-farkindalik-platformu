import 'package:flutter/foundation.dart' show kDebugMode;
import 'package:flutter/material.dart';

import '../models/behavior_cards.dart';
import '../theme/app_theme.dart';
import '../widgets/app_ui_kit.dart';
import '../widgets/editorial_motion.dart';

/// Mevcut ayrıntı ekranı; güncel kart okur, eski ONT şablonlarına yönlendirmez.
class OntologyDetailScreen extends StatelessWidget {
  const OntologyDetailScreen({
    super.key,
    required this.card,
    this.showDeveloperTools,
  });

  final BehaviorCard card;
  final bool? showDeveloperTools;

  Widget _editorialBlock({
    required IconData icon,
    required String title,
    required Widget child,
  }) => Padding(
    padding: const EdgeInsets.all(16),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Padding(
              padding: const EdgeInsets.only(top: 2),
              child: Icon(icon, size: 17, color: AppColors.teal),
            ),
            const SizedBox(width: 8),
            Expanded(
              child: Text(
                title,
                style: const TextStyle(
                  fontWeight: FontWeight.w700,
                  fontSize: 14.5,
                  color: AppColors.ink,
                  letterSpacing: -0.2,
                ),
              ),
            ),
          ],
        ),
        const SizedBox(height: 8),
        DefaultTextStyle.merge(
          style: const TextStyle(
            fontSize: 13.5,
            color: AppColors.inkSecondary,
            height: 1.5,
          ),
          child: child,
        ),
      ],
    ),
  );

  @override
  Widget build(BuildContext context) => Scaffold(
    backgroundColor: AppColors.canvas,
    appBar: AppBar(
      title: Text(
        card.title,
        maxLines: 1,
        overflow: TextOverflow.ellipsis,
      ),
    ),
    body: SingleChildScrollView(
      key: ValueKey('behavior-detail:${card.id}'),
      padding: const EdgeInsets.fromLTRB(16, 16, 16, 28),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Wrap(
            spacing: 8,
            runSpacing: 6,
            children: [
              Hero(
                tag: 'behavior-id-${card.id}',
                child: Material(
                  color: Colors.transparent,
                  child: AppStatusBadge(
                    label: card.id,
                    background: AppColors.tealSoft,
                    foreground: AppColors.teal,
                  ),
                ),
              ),
              AppStatusBadge(
                label: 'Gözlem Penceresi: ${card.pilotWindowSeconds} sn',
                background: AppColors.surfaceMuted,
                foreground: AppColors.inkSecondary,
                icon: Icons.timer_outlined,
              ),
            ],
          ),
          const SizedBox(height: 10),
          Text(
            card.title,
            key: const ValueKey('behavior-detail-title'),
            style: AppTheme.display(
              fontSize: 22,
              color: AppColors.ink,
              letterSpacing: -0.35,
              height: 1.22,
            ),
          ),
          const SizedBox(height: 12),
          const AppNoticeBanner(
            icon: Icons.shield_outlined,
            text:
                'Bu bilgiler davranışları tanımak içindir; tanı veya '
                'yaşa göre gelişim değerlendirmesi değildir.',
          ),
          const SizedBox(height: 16),
          ClinicalEntryMotion(
            offsetY: 14,
            duration: const Duration(milliseconds: 380),
            child: Card(
              clipBehavior: Clip.antiAlias,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  _editorialBlock(
                    icon: Icons.flag_outlined,
                    title: 'Amaç',
                    child: Text(
                      card.purpose,
                      key: const ValueKey('behavior-purpose'),
                    ),
                  ),
                  const Divider(height: 1, indent: 16, endIndent: 16),
                  _editorialBlock(
                    icon: Icons.checklist_outlined,
                    title: 'Hazırlık',
                    child: Text(
                      card.preparation,
                      key: const ValueKey('behavior-preparation'),
                    ),
                  ),
                  const Divider(height: 1, indent: 16, endIndent: 16),
                  _editorialBlock(
                    icon: Icons.play_lesson_outlined,
                    title: 'Yapılacak işlem',
                    child: Text(
                      card.instruction,
                      key: const ValueKey('behavior-instruction'),
                    ),
                  ),
                ],
              ),
            ),
          ),
          if (showDeveloperTools ?? kDebugMode) ...[
            const SizedBox(height: 16),
            Card(
              clipBehavior: Clip.antiAlias,
              child: ExpansionTile(
                key: ValueKey('behavior-team-details:${card.id}'),
                title: const Text(
                  'Ekip için gözlem ayrıntıları',
                  style: TextStyle(fontWeight: FontWeight.w700, fontSize: 13.5),
                ),
                subtitle: const Text(
                  'Yalnız debug derlemede görünür; yetkilendirme değildir.',
                  style: TextStyle(fontSize: 11.5, color: AppColors.inkMuted),
                ),
                initiallyExpanded: false,
                maintainState: true,
                expandedCrossAxisAlignment: CrossAxisAlignment.stretch,
                childrenPadding: const EdgeInsets.fromLTRB(16, 4, 16, 16),
                children: [
                  const Text(
                    'Bunlar gözlem kurallarıdır; bu ekranda bir sonuç hesaplanmaz.',
                    style: TextStyle(fontSize: 12.5, color: AppColors.inkSecondary),
                  ),
                  for (var i = 0; i < card.conditions.length; i++)
                    Padding(
                      padding: const EdgeInsets.only(top: 12),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          Text(
                            BehaviorCards.conditionLabels[i],
                            style: const TextStyle(
                              fontWeight: FontWeight.w700,
                              fontSize: 12.5,
                              color: AppColors.ink,
                            ),
                          ),
                          const SizedBox(height: 4),
                          Text(
                            card.conditions[i],
                            key: ValueKey('behavior-condition:${card.id}:$i'),
                            style: const TextStyle(
                              fontSize: 13,
                              color: AppColors.inkSecondary,
                              height: 1.45,
                            ),
                          ),
                        ],
                      ),
                    ),
                  const SizedBox(height: 14),
                  Text(
                    'Kart sürümü: ${card.cardVersion} · Kaynak: ${BehaviorCards.sourceName}',
                    style: const TextStyle(fontSize: 12, color: AppColors.inkMuted),
                  ),
                  const SizedBox(height: 10),
                  const Text(BehaviorCards.scope, style: TextStyle(fontSize: 12.5, height: 1.4)),
                  const SizedBox(height: 6),
                  const Text(BehaviorCards.ageScope, style: TextStyle(fontSize: 12.5, height: 1.4)),
                  const SizedBox(height: 14),
                  Container(
                    padding: const EdgeInsets.all(12),
                    decoration: BoxDecoration(
                      color: AppColors.surfaceSubtle,
                      borderRadius: BorderRadius.circular(10),
                      border: Border.all(color: AppColors.border),
                    ),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        const Text(
                          'Pilot gözlem penceresi',
                          style: TextStyle(fontWeight: FontWeight.w700, fontSize: 13),
                        ),
                        const SizedBox(height: 6),
                        Text(
                          card.pilotWindowSeconds == 10
                              ? 'Uyaran veya gösterilen hareket tamamlandıktan sonra 10 saniyelik '
                                  'kesintisiz gözlem planlanır. Uyaran sırasında başlayan yanıtlar da kaydedilir.'
                              : 'Koşullar hazır olduktan sonra 20 saniyelik gözlem fırsatı planlanır. '
                                  'Malzemeye ilgi ve erişim ayrıca dikkate alınır.',
                          key: const ValueKey('behavior-window'),
                          style: const TextStyle(fontSize: 12.5, height: 1.45),
                        ),
                        const SizedBox(height: 6),
                        const Text(
                          BehaviorCards.windowNotice,
                          style: TextStyle(fontSize: 12, color: AppColors.inkMuted, height: 1.4),
                        ),
                      ],
                    ),
                  ),
                ],
              ),
            ),
          ],
        ],
      ),
    ),
  );
}
