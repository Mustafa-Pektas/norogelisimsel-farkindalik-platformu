import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import '../models/behavior_cards.dart';
import '../theme/app_theme.dart';
import 'editorial_motion.dart';

/// Ölçülü, yalnızca anlamlı durumlar için kullanılan sade rozet.
class AppStatusBadge extends StatelessWidget {
  const AppStatusBadge({
    super.key,
    required this.label,
    this.background = AppColors.primarySoft,
    this.foreground = AppColors.primary,
    this.icon,
  });

  final String label;
  final Color background;
  final Color foreground;
  final IconData? icon;

  @override
  Widget build(BuildContext context) {
    final textWidget = Text(
      label,
      softWrap: true,
      style: TextStyle(
        fontSize: 11,
        fontWeight: FontWeight.w600,
        color: foreground,
        letterSpacing: -0.05,
      ),
    );
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8.5, vertical: 3.5),
      decoration: BoxDecoration(
        color: background,
        borderRadius: BorderRadius.circular(8),
      ),
      child: icon == null
          ? textWidget
          : Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                Icon(icon, size: 12, color: foreground),
                const SizedBox(width: 4),
                Flexible(child: textWidget),
              ],
            ),
    );
  }
}

/// AppBar için sakin, 48x48 dokunma hedefli, çerçevesiz simge düğmesi.
class AppCircleIconButton extends StatelessWidget {
  const AppCircleIconButton({
    super.key,
    required this.icon,
    required this.tooltip,
    required this.onPressed,
    this.iconKey,
  });

  final IconData icon;
  final String tooltip;
  final VoidCallback? onPressed;
  final Key? iconKey;

  @override
  Widget build(BuildContext context) {
    return IconButton(
      key: iconKey,
      constraints: const BoxConstraints(minWidth: 44, minHeight: 44),
      icon: Icon(icon, size: 21, color: AppColors.ink),
      tooltip: tooltip,
      onPressed: onPressed,
    );
  }
}

/// İnce dokunsal basma geri bildirimi (90ms yumuşak ölçek + isteğe bağlı haptik).
class TactileScaleTap extends StatefulWidget {
  const TactileScaleTap({
    super.key,
    required this.child,
    required this.onTap,
    this.borderRadius = const BorderRadius.all(Radius.circular(18)),
    this.haptic = true,
  });

  final Widget child;
  final VoidCallback? onTap;
  final BorderRadius borderRadius;
  final bool haptic;

  @override
  State<TactileScaleTap> createState() => _TactileScaleTapState();
}

class _TactileScaleTapState extends State<TactileScaleTap> {
  bool _pressed = false;

  @override
  Widget build(BuildContext context) {
    return AnimatedScale(
      scale: _pressed ? 0.985 : 1.0,
      duration: const Duration(milliseconds: 90),
      curve: Curves.easeOutCubic,
      child: Material(
        color: Colors.transparent,
        borderRadius: widget.borderRadius,
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          borderRadius: widget.borderRadius,
          onTapDown: widget.onTap == null ? null : (_) => setState(() => _pressed = true),
          onTapCancel: () => setState(() => _pressed = false),
          onTapUp: (_) => setState(() => _pressed = false),
          onTap: widget.onTap == null
              ? null
              : () {
                  if (widget.haptic) {
                    HapticFeedback.lightImpact();
                  }
                  widget.onTap!();
                },
          child: widget.child,
        ),
      ),
    );
  }
}

/// Ekran içi sakin editoryal bölüm başlığı (başlık üstü boşluğu altından fazla olacak ritim).
class AppSectionHeader extends StatelessWidget {
  const AppSectionHeader({
    super.key,
    required this.title,
    this.subtitle,
    this.badge,
  });

  final String title;
  final String? subtitle;
  final Widget? badge;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 10),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            crossAxisAlignment: CrossAxisAlignment.baseline,
            textBaseline: TextBaseline.alphabetic,
            children: [
              Expanded(
                child: Text(
                  title,
                  style: AppTheme.display(
                    fontSize: 21,
                    color: AppColors.ink,
                    fontWeight: FontWeight.w600,
                    letterSpacing: -0.35,
                  ),
                ),
              ),
              if (badge != null) ...[
                const SizedBox(width: 8),
                badge!,
              ],
            ],
          ),
          if (subtitle != null) ...[
            const SizedBox(height: 3),
            Text(
              subtitle!,
              style: const TextStyle(
                fontSize: 12.8,
                color: AppColors.inkMuted,
                height: 1.44,
              ),
            ),
          ],
        ],
      ),
    );
  }
}

/// Kart içi menü grupları için ince üst kategori ayırıcısı.
class AppGroupLabel extends StatelessWidget {
  const AppGroupLabel({
    super.key,
    required this.label,
    this.accentColor = AppColors.inkMuted,
  });

  final String label;
  final Color accentColor;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.fromLTRB(16, 12, 16, 7),
      decoration: const BoxDecoration(
        color: AppColors.surfaceSubtle,
        border: Border(
          bottom: BorderSide(color: AppColors.border, width: 0.75),
        ),
      ),
      child: Text(
        label,
        style: TextStyle(
          fontSize: 10.5,
          fontWeight: FontWeight.w700,
          color: accentColor,
          letterSpacing: 0.9,
        ),
      ),
    );
  }
}

/// İMZA BİLEŞEN (Signature Move): D01–D10 Gelişimsel Gözlem Spektrum Şeridi.
/// Açılışta soldan sağa dalga gibi yükselen 10 etkileşimli davranış çubuğu;
/// dokunulduğunda yumuşak dikey tepkiyle ilgili gözlem kartını doğrudan açar.
class DevelopmentalSpectrumStrip extends StatefulWidget {
  const DevelopmentalSpectrumStrip({
    super.key,
    required this.cards,
    required this.videoReadyIds,
    required this.onSelectCard,
    this.entranceProgress,
  });

  final List<BehaviorCard> cards;
  final Set<String> videoReadyIds;
  final ValueChanged<BehaviorCard> onSelectCard;
  final Animation<double>? entranceProgress;

  @override
  State<DevelopmentalSpectrumStrip> createState() =>
      _DevelopmentalSpectrumStripState();
}

class _DevelopmentalSpectrumStripState
    extends State<DevelopmentalSpectrumStrip> {
  int? _pressedIndex;

  Color _barColor(String id) {
    if (widget.videoReadyIds.contains(id)) return AppColors.forestDeep;
    if (id == 'D03' || id == 'D05') return AppColors.teal;
    if (id == 'D04' || id == 'D07') return AppColors.amber;
    return const Color(0xFF9C9688);
  }

  @override
  Widget build(BuildContext context) {
    final reduceMotion = MediaQuery.disableAnimationsOf(context);
    final anim = widget.entranceProgress;

    Widget buildBars(double progress) {
      return Row(
        children: [
          for (var i = 0; i < widget.cards.length; i++) ...[
            if (i > 0) const SizedBox(width: 4),
            Expanded(
              child: Builder(
                builder: (context) {
                  final card = widget.cards[i];
                  final isReady = widget.videoReadyIds.contains(card.id);
                  final isPressed = _pressedIndex == i;
                  final start = (i * 0.045).clamp(0.0, 0.55);
                  final end = (start + 0.45).clamp(0.0, 1.0);
                  final localT = reduceMotion || anim == null
                      ? 1.0
                      : AppMotion.arrive.transform(
                          ((progress - start) / (end - start)).clamp(0.0, 1.0),
                        );

                  return Tooltip(
                    message: '${card.id} · ${card.title}',
                    child: GestureDetector(
                      behavior: HitTestBehavior.opaque,
                      onTapDown: (_) => setState(() => _pressedIndex = i),
                      onTapCancel: () => setState(() => _pressedIndex = null),
                      onTapUp: (_) => setState(() => _pressedIndex = null),
                      onTap: () {
                        HapticFeedback.selectionClick();
                        widget.onSelectCard(card);
                      },
                      child: Padding(
                        padding: const EdgeInsets.symmetric(vertical: 4),
                        child: Column(
                          children: [
                            AnimatedScale(
                              scale: isPressed ? 1.24 : 1.0,
                              duration: AppMotion.feedback,
                              curve: AppMotion.arrive,
                              child: Transform.scale(
                                alignment: Alignment.bottomCenter,
                                scaleY: 0.15 + 0.85 * localT,
                                child: Opacity(
                                  opacity: localT.clamp(0.0, 1.0),
                                  child: Container(
                                    height: isReady ? 11 : 6.5,
                                    margin: EdgeInsets.only(
                                      top: isReady ? 0 : 2.2,
                                      bottom: isReady ? 0 : 2.2,
                                    ),
                                    decoration: BoxDecoration(
                                      color: _barColor(card.id),
                                      borderRadius: BorderRadius.circular(4),
                                    ),
                                  ),
                                ),
                              ),
                            ),
                            const SizedBox(height: 5),
                            Text(
                              card.id.substring(1),
                              style: TextStyle(
                                fontSize: 10,
                                fontWeight:
                                    isReady ? FontWeight.w800 : FontWeight.w600,
                                fontFeatures: const [
                                  FontFeature.tabularFigures(),
                                ],
                                color: isPressed || isReady
                                    ? AppColors.forestDeep
                                    : AppColors.inkMuted,
                              ),
                            ),
                          ],
                        ),
                      ),
                    ),
                  );
                },
              ),
            ),
          ],
        ],
      );
    }

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        if (anim != null && !reduceMotion)
          AnimatedBuilder(
            animation: anim,
            builder: (context, _) => buildBars(anim.value),
          )
        else
          buildBars(1.0),
        const SizedBox(height: 4),
        const Wrap(
          spacing: 12,
          runSpacing: 4,
          children: [
            _SpectrumLegendDot(
              color: AppColors.forestDeep,
              label: 'Videolu örnek (01–02)',
            ),
            _SpectrumLegendDot(color: AppColors.teal, label: 'Ortak dikkat'),
            _SpectrumLegendDot(
              color: AppColors.amber,
              label: 'Oyun & etkileşim',
            ),
          ],
        ),
      ],
    );
  }
}

class _SpectrumLegendDot extends StatelessWidget {
  const _SpectrumLegendDot({required this.color, required this.label});

  final Color color;
  final String label;

  @override
  Widget build(BuildContext context) {
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Container(
          width: 7,
          height: 7,
          decoration: BoxDecoration(color: color, shape: BoxShape.circle),
        ),
        const SizedBox(width: 5),
        Text(
          label,
          style: const TextStyle(
            fontSize: 11,
            color: AppColors.inkMuted,
            fontWeight: FontWeight.w500,
          ),
        ),
      ],
    );
  }
}

/// Guided Video vb. alt ekranlar için sade, mat derin orman editoryal üst yüzey (parıltısız).
class AppHeroBanner extends StatelessWidget {
  const AppHeroBanner({
    super.key,
    required this.title,
    required this.subtitle,
    this.eyebrow,
    this.chips = const [],
    this.action,
  });

  final String title;
  final String subtitle;
  final String? eyebrow;
  final List<Widget> chips;
  final Widget? action;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.fromLTRB(20, 20, 20, 18),
      decoration: BoxDecoration(
        color: AppColors.forestDeep,
        borderRadius: BorderRadius.circular(20),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          if (eyebrow != null && eyebrow!.isNotEmpty) ...[
            Text(
              eyebrow!.toUpperCase(),
              style: const TextStyle(
                color: AppColors.amberGlow,
                fontSize: 10.5,
                fontWeight: FontWeight.w700,
                letterSpacing: 1.1,
              ),
            ),
            const SizedBox(height: 6),
          ],
          Text(
            title,
            style: AppTheme.display(
              fontSize: 24,
              color: const Color(0xFFFAF8F4),
              fontWeight: FontWeight.w600,
              height: 1.15,
            ),
          ),
          const SizedBox(height: 6),
          Text(
            subtitle,
            style: TextStyle(
              color: const Color(0xFFFAF8F4).withValues(alpha: 0.80),
              fontSize: 13,
              height: 1.46,
            ),
          ),
          if (chips.isNotEmpty) ...[
            const SizedBox(height: 14),
            Wrap(spacing: 8, runSpacing: 6, children: chips),
          ],
          if (action != null) ...[
            const SizedBox(height: 14),
            action!,
          ],
        ],
      ),
    );
  }
}

/// Derin orman yüzey üzerinde yalın özet etiketi.
class AppHeroChip extends StatelessWidget {
  const AppHeroChip({super.key, required this.icon, required this.label});

  final IconData icon;
  final String label;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
      decoration: BoxDecoration(
        color: Colors.white.withValues(alpha: 0.10),
        borderRadius: BorderRadius.circular(8),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(icon, size: 13, color: AppColors.amberGlow),
          const SizedBox(width: 5.5),
          Flexible(
            child: Text(
              label,
              softWrap: true,
              style: const TextStyle(
                color: Color(0xFFFAF8F4),
                fontSize: 11.5,
                fontWeight: FontWeight.w600,
              ),
            ),
          ),
        ],
      ),
    );
  }
}

/// Sakin, kutu kalabalığı yaratmayan ince çizgili bilgilendirme şeridi.
class AppNoticeBanner extends StatelessWidget {
  const AppNoticeBanner({
    super.key,
    required this.text,
    this.title,
    this.icon = Icons.info_outline_rounded,
    this.accentColor = AppColors.inkSecondary,
    this.backgroundColor = AppColors.surfaceMuted,
    this.borderColor = AppColors.border,
  });

  final String text;
  final String? title;
  final IconData icon;
  final Color accentColor;
  final Color backgroundColor;
  final Color borderColor;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.symmetric(horizontal: 13, vertical: 10),
      decoration: BoxDecoration(
        color: backgroundColor,
        borderRadius: BorderRadius.circular(12),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Padding(
            padding: const EdgeInsets.only(top: 1.5),
            child: Icon(icon, color: accentColor, size: 16),
          ),
          const SizedBox(width: 9),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                if (title != null && title!.isNotEmpty) ...[
                  Text(
                    title!,
                    style: TextStyle(
                      fontSize: 12.5,
                      color: accentColor,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                  const SizedBox(height: 2),
                ],
                Text(
                  text,
                  style: TextStyle(
                    fontSize: 12,
                    color: accentColor,
                    fontWeight: FontWeight.w500,
                    height: 1.44,
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}
