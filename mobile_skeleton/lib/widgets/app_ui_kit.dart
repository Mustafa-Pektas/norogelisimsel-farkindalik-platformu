import 'dart:math' as math;
import 'package:flutter/material.dart';
import '../theme/app_theme.dart';

/// Yumuşak renkli, yüksek okunurluklu durum / kategori rozeti.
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
        fontWeight: FontWeight.w700,
        color: foreground,
        letterSpacing: -0.1,
      ),
    );
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 9, vertical: 4),
      decoration: BoxDecoration(
        color: background,
        borderRadius: BorderRadius.circular(20),
        border: Border.all(color: foreground.withValues(alpha: 0.14)),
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

/// AppBar ve üst araç çubuğu için beyaz dairesel dokunsal simge düğmesi.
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
    return Padding(
      padding: const EdgeInsets.only(right: 6),
      child: Center(
        child: Container(
          width: 38,
          height: 38,
          decoration: BoxDecoration(
            color: AppColors.surface,
            shape: BoxShape.circle,
            border: Border.all(color: AppColors.border),
            boxShadow: [
              BoxShadow(
                color: AppColors.forestDeep.withValues(alpha: 0.05),
                blurRadius: 8,
                offset: const Offset(0, 2),
              ),
            ],
          ),
          child: IconButton(
            key: iconKey,
            padding: EdgeInsets.zero,
            constraints: const BoxConstraints(minWidth: 38, minHeight: 38),
            icon: Icon(icon, size: 19, color: AppColors.ink),
            tooltip: tooltip,
            onPressed: onPressed,
          ),
        ),
      ),
    );
  }
}

/// Ekran içi editoryal serif bölüm başlığı.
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
      padding: const EdgeInsets.only(bottom: 12),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Wrap(
            spacing: 10,
            runSpacing: 4,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              Text(
                title,
                style: AppTheme.display(
                  fontSize: 19.5,
                  color: AppColors.ink,
                  letterSpacing: -0.3,
                ),
              ),
              ?badge,
            ],
          ),
          if (subtitle != null) ...[
            const SizedBox(height: 3),
            Text(
              subtitle!,
              style: const TextStyle(
                fontSize: 12.5,
                color: AppColors.inkMuted,
                height: 1.42,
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
          fontWeight: FontWeight.w800,
          color: accentColor,
          letterSpacing: 0.9,
        ),
      ),
    );
  }
}

/// Ana panel ve stüdyo üstü için derin botanik orman mimari vitrin yüzeyi.
/// Uygulama logosundaki koruyucu kavis ve güneş ışığı tohumunu özel çizimle taşır.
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
        gradient: const LinearGradient(
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
          colors: [
            Color(0xFF10281F),
            Color(0xFF1A4032),
            Color(0xFF214E3D),
          ],
          stops: [0.0, 0.58, 1.0],
        ),
        borderRadius: BorderRadius.circular(24),
        boxShadow: AppShadows.hero,
      ),
      child: Stack(
        children: [
          Positioned.fill(
            child: IgnorePointer(
              child: CustomPaint(painter: _BotanicalHeroPainter()),
            ),
          ),
          Padding(
            padding: const EdgeInsets.fromLTRB(20, 22, 20, 20),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                if (eyebrow != null && eyebrow!.isNotEmpty) ...[
                  Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Container(
                        width: 7,
                        height: 7,
                        decoration: const BoxDecoration(
                          color: AppColors.amberGlow,
                          shape: BoxShape.circle,
                        ),
                      ),
                      const SizedBox(width: 7),
                      Flexible(
                        child: Text(
                          eyebrow!.toUpperCase(),
                          style: const TextStyle(
                            color: AppColors.amberGlow,
                            fontSize: 10.5,
                            fontWeight: FontWeight.w800,
                            letterSpacing: 1.15,
                          ),
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 10),
                ],
                Text(
                  title,
                  style: AppTheme.display(
                    fontSize: 25,
                    color: const Color(0xFFFAF7F0),
                    height: 1.16,
                    letterSpacing: -0.4,
                  ),
                ),
                const SizedBox(height: 8),
                Text(
                  subtitle,
                  style: TextStyle(
                    color: const Color(0xFFFAF7F0).withValues(alpha: 0.80),
                    fontSize: 13,
                    height: 1.48,
                  ),
                ),
                if (chips.isNotEmpty) ...[
                  const SizedBox(height: 16),
                  Wrap(spacing: 8, runSpacing: 7, children: chips),
                ],
                if (action != null) ...[
                  const SizedBox(height: 16),
                  action!,
                ],
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _BotanicalHeroPainter extends CustomPainter {
  @override
  void paint(Canvas canvas, Size size) {
    // 1. Yumuşak sıcak kehribar gün ışığı parıltısı (sağ üst)
    final sunCenter = Offset(size.width * 0.92, size.height * 0.14);
    final sunGlow = Paint()
      ..shader = RadialGradient(
        colors: [
          AppColors.amberGlow.withValues(alpha: 0.28),
          AppColors.amberGlow.withValues(alpha: 0.0),
        ],
      ).createShader(Rect.fromCircle(center: sunCenter, radius: size.width * 0.42));
    canvas.drawCircle(sunCenter, size.width * 0.42, sunGlow);

    // 2. İnce organik koruyucu kavis halkaları (uygulama ambleminin mimari yansıması)
    final arcPaint = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = 1.4
      ..color = const Color(0xFFFAF7F0).withValues(alpha: 0.10);

    final arcCenter = Offset(size.width * 0.96, size.height * 0.86);
    for (final r in [size.width * 0.24, size.width * 0.36, size.width * 0.48]) {
      canvas.drawArc(
        Rect.fromCircle(center: arcCenter, radius: r),
        math.pi * 0.95,
        math.pi * 0.72,
        false,
        arcPaint,
      );
    }

    // 3. Zarif kehribar vurgulu organik yaprak/tohum eğrisi
    final accentArc = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = 2.0
      ..strokeCap = StrokeCap.round
      ..color = AppColors.amberGlow.withValues(alpha: 0.36);
    canvas.drawArc(
      Rect.fromCircle(center: sunCenter, radius: 52),
      math.pi * 0.45,
      math.pi * 0.65,
      false,
      accentArc,
    );
  }

  @override
  bool shouldRepaint(covariant CustomPainter oldDelegate) => false;
}

/// Derin botanik hero üzerinde yarı saydam cam kapsül etiketi.
class AppHeroChip extends StatelessWidget {
  const AppHeroChip({super.key, required this.icon, required this.label});

  final IconData icon;
  final String label;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10.5, vertical: 6),
      decoration: BoxDecoration(
        color: Colors.white.withValues(alpha: 0.10),
        borderRadius: BorderRadius.circular(20),
        border: Border.all(color: Colors.white.withValues(alpha: 0.16)),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(icon, size: 13.5, color: AppColors.amberGlow),
          const SizedBox(width: 6),
          Flexible(
            child: Text(
              label,
              softWrap: true,
              style: const TextStyle(
                color: Color(0xFFFAF7F0),
                fontSize: 11.5,
                fontWeight: FontWeight.w600,
                letterSpacing: -0.1,
              ),
            ),
          ),
        ],
      ),
    );
  }
}

/// Bento kartları için köşe organik doku boyayıcısı.
class BentoCornerArtPainter extends CustomPainter {
  const BentoCornerArtPainter({required this.color, this.style = 0});

  final Color color;
  final int style;

  @override
  void paint(Canvas canvas, Size size) {
    final p = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = 1.4
      ..color = color.withValues(alpha: 0.14);

    if (style == 0) {
      // Odak / bakış halkaları (Video Analizi)
      final c = Offset(size.width * 0.88, size.height * 0.18);
      for (final r in [24.0, 44.0, 64.0]) {
        canvas.drawCircle(c, r, p);
      }
    } else {
      // Organik dallanma kavisleri (Simülasyon Stüdyosu)
      final c = Offset(size.width * 0.92, size.height * 0.84);
      for (final r in [28.0, 50.0, 72.0]) {
        canvas.drawArc(
          Rect.fromCircle(center: c, radius: r),
          math.pi * 0.92,
          math.pi * 0.72,
          false,
          p,
        );
      }
    }
  }

  @override
  bool shouldRepaint(covariant BentoCornerArtPainter oldDelegate) =>
      oldDelegate.color != color || oldDelegate.style != style;
}

/// Sakin, kutusuz görünümlü etik bilgilendirme ve sorumluluk reddi kapsülü.
class AppNoticeBanner extends StatelessWidget {
  const AppNoticeBanner({
    super.key,
    required this.text,
    this.title,
    this.icon = Icons.info_outline_rounded,
    this.accentColor = AppColors.amber,
    this.backgroundColor = AppColors.amberSoft,
    this.borderColor = AppColors.amberBorder,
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
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 11),
      decoration: BoxDecoration(
        color: backgroundColor,
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: borderColor.withValues(alpha: 0.8)),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Container(
            width: 28,
            height: 28,
            decoration: BoxDecoration(
              color: accentColor.withValues(alpha: 0.12),
              shape: BoxShape.circle,
            ),
            child: Icon(icon, color: accentColor, size: 15.5),
          ),
          const SizedBox(width: 10),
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
                    height: 1.42,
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
