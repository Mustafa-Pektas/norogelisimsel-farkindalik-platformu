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

/// AppBar için hassas dokunma hedefli, açık/koyu yüzey uyumlu simge düğmesi.
class AppCircleIconButton extends StatelessWidget {
  const AppCircleIconButton({
    super.key,
    required this.icon,
    required this.tooltip,
    required this.onPressed,
    this.iconKey,
    this.onDark = false,
  });

  final IconData icon;
  final String tooltip;
  final VoidCallback? onPressed;
  final Key? iconKey;
  final bool onDark;

  @override
  Widget build(BuildContext context) {
    if (onDark) {
      return Padding(
        padding: const EdgeInsets.symmetric(horizontal: 3),
        child: Material(
          color: Colors.white.withValues(alpha: 0.09),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(11),
            side: BorderSide(color: Colors.white.withValues(alpha: 0.14)),
          ),
          clipBehavior: Clip.antiAlias,
          child: IconButton(
            key: iconKey,
            constraints: const BoxConstraints(minWidth: 40, minHeight: 40),
            padding: const EdgeInsets.all(8),
            icon: Icon(icon, size: 19, color: const Color(0xFFF1F5F9)),
            tooltip: tooltip,
            onPressed: onPressed,
          ),
        ),
      );
    }
    return IconButton(
      key: iconKey,
      constraints: const BoxConstraints(minWidth: 44, minHeight: 44),
      icon: Icon(icon, size: 21, color: AppColors.ink),
      tooltip: tooltip,
      onPressed: onPressed,
    );
  }
}

/// Derin safir komuta başlıkları için ince 24px mühendislik koordinat ızgarası + yumuşak buz-mavi ortam ışığı.
class SapphireGridBackdrop extends CustomPainter {
  const SapphireGridBackdrop({this.gridOpacity = 0.065});

  final double gridOpacity;

  @override
  void paint(Canvas canvas, Size size) {
    final gridPaint = Paint()
      ..color = Colors.white.withValues(alpha: gridOpacity)
      ..strokeWidth = 0.75;
    const step = 24.0;
    for (double x = step; x < size.width; x += step) {
      canvas.drawLine(Offset(x, 0), Offset(x, size.height), gridPaint);
    }
    for (double y = step; y < size.height; y += step) {
      canvas.drawLine(Offset(0, y), Offset(size.width, y), gridPaint);
    }

    // Sağ üstte ölçülü buz-mavisi klinik odak ışığı
    final glowRect = Rect.fromCircle(
      center: Offset(size.width * 0.88, size.height * 0.14),
      radius: size.width * 0.52,
    );
    final glowPaint = Paint()
      ..shader = RadialGradient(
        colors: [
          AppColors.skyGlow.withValues(alpha: 0.18),
          AppColors.skyGlow.withValues(alpha: 0.0),
        ],
      ).createShader(glowRect);
    canvas.drawCircle(
      Offset(size.width * 0.88, size.height * 0.14),
      size.width * 0.52,
      glowPaint,
    );
  }

  @override
  bool shouldRepaint(covariant SapphireGridBackdrop oldDelegate) =>
      oldDelegate.gridOpacity != gridOpacity;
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

/// İMZA BİLEŞEN (Signature Move): Etkileşimli D01–D10 Gelişimsel Gözlem Spektrumu.
/// Açılışta soldan sağa dalga gibi yükselir; herhangi bir çubuğa dokunulduğunda
/// alt satırda canlı önizleme (kart başlığı, gözlem süresi, alan) anında güncellenir,
/// ikinci dokunuşta veya "İncele →" ile kart ayrıntısına geçer.
class DevelopmentalSpectrumStrip extends StatefulWidget {
  const DevelopmentalSpectrumStrip({
    super.key,
    required this.cards,
    required this.videoReadyIds,
    required this.onSelectCard,
    this.entranceProgress,
    this.darkMode = false,
  });

  final List<BehaviorCard> cards;
  final Set<String> videoReadyIds;
  final ValueChanged<BehaviorCard> onSelectCard;
  final Animation<double>? entranceProgress;
  final bool darkMode;

  @override
  State<DevelopmentalSpectrumStrip> createState() =>
      _DevelopmentalSpectrumStripState();
}

class _DevelopmentalSpectrumStripState
    extends State<DevelopmentalSpectrumStrip> {
  int _selectedIndex = 0;

  Color _barColor(String id) {
    if (widget.darkMode) {
      if (widget.videoReadyIds.contains(id)) return const Color(0xFF34D399);
      return AppColors.skyGlow;
    }
    if (widget.videoReadyIds.contains(id)) return AppColors.emerald;
    if (id == 'D03' || id == 'D05') return AppColors.sky;
    return const Color(0xFF64748B);
  }

  String _domainLabel(String id) {
    if (widget.videoReadyIds.contains(id)) return 'Videolu örnek hazır';
    if (id == 'D03' || id == 'D05') return 'Ortak dikkat & paylaşım';
    if (id == 'D04' || id == 'D07') return 'Oyun & sosyal etkileşim';
    return 'Taklit, yönerge & motor';
  }

  void _handleBarTap(int index) {
    HapticFeedback.selectionClick();
    if (_selectedIndex == index) {
      widget.onSelectCard(widget.cards[index]);
    } else {
      setState(() => _selectedIndex = index);
    }
  }

  @override
  Widget build(BuildContext context) {
    if (widget.cards.isEmpty) return const SizedBox.shrink();
    final safeIdx = _selectedIndex.clamp(0, widget.cards.length - 1);
    final activeCard = widget.cards[safeIdx];
    final activeColor = widget.darkMode
        ? (widget.videoReadyIds.contains(activeCard.id)
            ? const Color(0xFF34D399)
            : AppColors.skyGlow)
        : _barColor(activeCard.id);
    final reduceMotion = MediaQuery.disableAnimationsOf(context);
    final anim = widget.entranceProgress;
    final dark = widget.darkMode;

    Widget buildBars(double progress) {
      return Row(
        crossAxisAlignment: CrossAxisAlignment.end,
        children: [
          for (var i = 0; i < widget.cards.length; i++) ...[
            if (i > 0) const SizedBox(width: 4),
            Expanded(
              child: Builder(
                builder: (context) {
                  final card = widget.cards[i];
                  final isReady = widget.videoReadyIds.contains(card.id);
                  final isSelected = i == safeIdx;
                  final start = (i * 0.045).clamp(0.0, 0.55);
                  final end = (start + 0.45).clamp(0.0, 1.0);
                  final localT = reduceMotion || anim == null
                      ? 1.0
                      : AppMotion.arrive.transform(
                          ((progress - start) / (end - start)).clamp(0.0, 1.0),
                        );
                  final barHeight = isSelected
                      ? 20.0
                      : isReady
                      ? 13.0
                      : 8.5;

                  return Tooltip(
                    message: '${card.id} · ${card.title}',
                    child: GestureDetector(
                      key: ValueKey('spectrum-bar:${card.id}'),
                      behavior: HitTestBehavior.opaque,
                      onTap: () => _handleBarTap(i),
                      child: Column(
                        mainAxisSize: MainAxisSize.min,
                        mainAxisAlignment: MainAxisAlignment.end,
                        children: [
                          SizedBox(
                            height: 22,
                            child: Align(
                              alignment: Alignment.bottomCenter,
                              child: Transform.scale(
                                alignment: Alignment.bottomCenter,
                                scaleY: 0.15 + 0.85 * localT,
                                child: Opacity(
                                  opacity: localT.clamp(0.0, 1.0),
                                  child: AnimatedContainer(
                                    duration: AppMotion.state,
                                    curve: AppMotion.arrive,
                                    height: barHeight,
                                    decoration: BoxDecoration(
                                      color: isSelected
                                          ? _barColor(card.id)
                                          : dark
                                          ? (isReady
                                              ? const Color(0xFF34D399)
                                                  .withValues(alpha: 0.58)
                                              : Colors.white
                                                  .withValues(alpha: 0.24))
                                          : _barColor(card.id)
                                              .withValues(alpha: 0.48),
                                      borderRadius: BorderRadius.circular(4),
                                    ),
                                  ),
                                ),
                              ),
                            ),
                          ),
                          const SizedBox(height: 5),
                          Text(
                            card.id.substring(1),
                            maxLines: 1,
                            softWrap: false,
                            overflow: TextOverflow.clip,
                            style: TextStyle(
                              fontSize: 10,
                              fontWeight: isSelected
                                  ? FontWeight.w800
                                  : FontWeight.w600,
                              fontFeatures: const [
                                FontFeature.tabularFigures(),
                              ],
                              color: isSelected
                                  ? (dark ? Colors.white : AppColors.ink)
                                  : (dark
                                      ? Colors.white.withValues(alpha: 0.56)
                                      : AppColors.inkMuted),
                            ),
                          ),
                        ],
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

    return Material(
      color: dark
          ? Colors.white.withValues(alpha: 0.07)
          : AppColors.surfaceMuted.withValues(alpha: 0.72),
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(18),
        side: BorderSide(
          color: dark
              ? AppColors.skyGlow.withValues(alpha: 0.24)
              : AppColors.border,
        ),
      ),
      clipBehavior: Clip.antiAlias,
      child: Padding(
        padding: const EdgeInsets.fromLTRB(14, 12, 14, 11),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            if (dark) ...[
              Row(
                crossAxisAlignment: CrossAxisAlignment.center,
                children: [
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          'AKTİF GÖZLEM MODÜLLERİ',
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                            fontSize: 9.5,
                            fontWeight: FontWeight.w700,
                            letterSpacing: 1.0,
                            color: Colors.white.withValues(alpha: 0.68),
                          ),
                        ),
                        const SizedBox(height: 3),
                        Row(
                          children: [
                            Text(
                              '${widget.cards.length} / ${widget.cards.length}',
                              style: const TextStyle(
                                fontSize: 15,
                                fontWeight: FontWeight.w800,
                                color: Colors.white,
                                fontFeatures: [FontFeature.tabularFigures()],
                              ),
                            ),
                            const SizedBox(width: 7),
                            Flexible(
                              child: Text(
                                '· ${widget.videoReadyIds.length} Video Örnekli',
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                                style: const TextStyle(
                                  fontSize: 11,
                                  fontWeight: FontWeight.w600,
                                  color: Color(0xFF6EE7B7),
                                ),
                              ),
                            ),
                          ],
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(width: 8),
                  TweenAnimationBuilder<double>(
                    tween: Tween(end: safeIdx.toDouble()),
                    duration: AppMotion.state,
                    curve: AppMotion.arrive,
                    builder: (context, activePos, _) {
                      Widget paintWave(double drawT) => SizedBox(
                        width: 96,
                        height: 30,
                        child: CustomPaint(
                          painter: _ClinicalWaveformPainter(
                            activeIndex: activePos,
                            totalCount: widget.cards.length,
                            accentColor: activeColor,
                            drawProgress: drawT,
                          ),
                        ),
                      );
                      if (anim != null && !reduceMotion) {
                        return AnimatedBuilder(
                          animation: anim,
                          builder: (_, _) => paintWave(
                            AppMotion.arrive.transform(
                              (anim.value / 0.78).clamp(0.0, 1.0),
                            ),
                          ),
                        );
                      }
                      return paintWave(1.0);
                    },
                  ),
                ],
              ),
              const SizedBox(height: 10),
            ],
            if (anim != null && !reduceMotion)
              AnimatedBuilder(
                animation: anim,
                builder: (context, _) => buildBars(anim.value),
              )
            else
              buildBars(1.0),
            const SizedBox(height: 9),
            Divider(
              height: 1,
              color: dark
                  ? Colors.white.withValues(alpha: 0.12)
                  : AppColors.border,
            ),
            const SizedBox(height: 8),
            InkWell(
              key: const ValueKey('spectrum-open-selected'),
              borderRadius: BorderRadius.circular(8),
              onTap: () {
                HapticFeedback.lightImpact();
                widget.onSelectCard(activeCard);
              },
              child: Padding(
                padding: const EdgeInsets.symmetric(vertical: 2),
                child: AnimatedSwitcher(
                  duration: const Duration(milliseconds: 160),
                  switchInCurve: AppMotion.arrive,
                  switchOutCurve: Curves.easeIn,
                  layoutBuilder: (current, previous) => current ?? const SizedBox.shrink(),
                  child: Row(
                    key: ValueKey('spectrum-preview:${activeCard.id}'),
                    children: [
                      Container(
                        width: 7,
                        height: 7,
                        decoration: BoxDecoration(
                          color: activeColor,
                          shape: BoxShape.circle,
                        ),
                      ),
                      const SizedBox(width: 8),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              '${activeCard.id} · ${activeCard.title}',
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: TextStyle(
                                fontSize: 12.5,
                                fontWeight: FontWeight.w700,
                                color: dark ? Colors.white : AppColors.ink,
                                letterSpacing: -0.15,
                              ),
                            ),
                            const SizedBox(height: 1),
                            Text(
                              '${_domainLabel(activeCard.id)} · ${activeCard.pilotWindowSeconds} sn pencere',
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: TextStyle(
                                fontSize: 11,
                                color: dark
                                    ? Colors.white.withValues(alpha: 0.72)
                                    : AppColors.inkMuted,
                                fontWeight: FontWeight.w500,
                              ),
                            ),
                          ],
                        ),
                      ),
                      const SizedBox(width: 8),
                      Text(
                        'İncele',
                        style: TextStyle(
                          fontSize: 11.5,
                          fontWeight: FontWeight.w700,
                          color: activeColor,
                        ),
                      ),
                      const SizedBox(width: 2),
                      Icon(
                        Icons.arrow_forward_rounded,
                        size: 13.5,
                        color: activeColor,
                      ),
                    ],
                  ),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _ClinicalWaveformPainter extends CustomPainter {
  const _ClinicalWaveformPainter({
    required this.activeIndex,
    required this.totalCount,
    required this.accentColor,
    this.drawProgress = 1.0,
  });

  final double activeIndex;
  final int totalCount;
  final Color accentColor;
  final double drawProgress;

  static const _heights = <double>[
    0.72, 0.36, 0.50, 0.24, 0.42, 0.68, 0.32, 0.54, 0.28, 0.44,
  ];

  @override
  void paint(Canvas canvas, Size size) {
    final progress = drawProgress.clamp(0.0, 1.0);
    if (progress <= 0.01) return;

    final pts = <Offset>[];
    final count = _heights.length;
    for (var i = 0; i < count; i++) {
      final x = 4 + (size.width - 8) * (i / (count - 1));
      final y = 4 + (size.height - 8) * _heights[i];
      pts.add(Offset(x, y));
    }

    final curve = Path()..moveTo(pts.first.dx, pts.first.dy);
    for (var i = 0; i < pts.length - 1; i++) {
      final midX = (pts[i].dx + pts[i + 1].dx) * 0.5;
      curve.cubicTo(
        midX,
        pts[i].dy,
        midX,
        pts[i + 1].dy,
        pts[i + 1].dx,
        pts[i + 1].dy,
      );
    }

    Path visibleCurve = curve;
    if (progress < 0.999) {
      final metrics = curve.computeMetrics().toList();
      if (metrics.isNotEmpty) {
        visibleCurve = metrics.first.extractPath(
          0.0,
          metrics.first.length * progress,
        );
      }
    }

    canvas.save();
    canvas.clipRect(
      Rect.fromLTWH(0, 0, size.width * progress, size.height),
    );
    final fill = Path.from(curve)
      ..lineTo(pts.last.dx, size.height)
      ..lineTo(pts.first.dx, size.height)
      ..close();
    final fillPaint = Paint()
      ..shader = LinearGradient(
        begin: Alignment.topCenter,
        end: Alignment.bottomCenter,
        colors: [
          AppColors.skyGlow.withValues(alpha: 0.30 * progress),
          AppColors.skyGlow.withValues(alpha: 0.0),
        ],
      ).createShader(Offset.zero & size);
    canvas.drawPath(fill, fillPaint);
    canvas.restore();

    final strokePaint = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = 1.9
      ..strokeCap = StrokeCap.round
      ..color = AppColors.skyGlow;
    canvas.drawPath(visibleCurve, strokePaint);

    // Seçili D01-D10 düğümü üzerinde kayan hassas telemetri odak noktası
    if (progress > 0.35) {
      final dotAlpha = ((progress - 0.35) / 0.65).clamp(0.0, 1.0);
      final clamped = activeIndex.clamp(0.0, (count - 1).toDouble());
      final lo = clamped.floor();
      final hi = clamped.ceil();
      final frac = clamped - lo;
      final focus = Offset.lerp(pts[lo], pts[hi], frac)!;

      canvas.drawCircle(
        focus,
        6.5 * dotAlpha,
        Paint()..color = accentColor.withValues(alpha: 0.30 * dotAlpha),
      );
      canvas.drawCircle(
        focus,
        2.8 * dotAlpha,
        Paint()..color = Colors.white.withValues(alpha: dotAlpha),
      );
    }
  }

  @override
  bool shouldRepaint(covariant _ClinicalWaveformPainter oldDelegate) =>
      oldDelegate.activeIndex != activeIndex ||
      oldDelegate.accentColor != accentColor ||
      oldDelegate.drawProgress != drawProgress;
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
      clipBehavior: Clip.antiAlias,
      decoration: BoxDecoration(
        gradient: AppColors.focalSurfaceGradient,
        borderRadius: BorderRadius.circular(20),
        boxShadow: AppShadows.card,
      ),
      child: CustomPaint(
        painter: const SapphireGridBackdrop(gridOpacity: 0.055),
        child: Padding(
          padding: const EdgeInsets.fromLTRB(20, 20, 20, 18),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              if (eyebrow != null && eyebrow!.isNotEmpty) ...[
                Text(
                  eyebrow!.toUpperCase(),
                  style: const TextStyle(
                    color: AppColors.skyGlow,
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
                  fontSize: 22,
                  color: const Color(0xFFF8FAFC),
                  fontWeight: FontWeight.w700,
                  height: 1.18,
                ),
              ),
              const SizedBox(height: 6),
              Text(
                subtitle,
                style: TextStyle(
                  color: const Color(0xFFF8FAFC).withValues(alpha: 0.80),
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
        ),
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
                color: Color(0xFFF8FBFA),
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
