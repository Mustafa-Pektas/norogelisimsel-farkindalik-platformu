import 'dart:math' as math;
import 'package:flutter/material.dart';
import '../theme/app_theme.dart';

/// impeccable.style/animate.md hareket sabitleri:
/// Sıçrama/yay aşırılığı olmadan özgüvenli üstel yavaşlama eğrisi.
abstract final class AppMotion {
  static const Curve arrive = Cubic(0.16, 1.0, 0.3, 1.0);
  static const Curve exit = Curves.easeInCubic;

  static const Duration feedback = Duration(milliseconds: 110);
  static const Duration state = Duration(milliseconds: 220);
  static const Duration transition = Duration(milliseconds: 320);
  static const Duration focal = Duration(milliseconds: 620);
}

/// Tüm ekran geçişleri için yumuşak paylaşımlı dikey kayma + saydamlık geçişi.
/// Sistemde "Animasyonları kaldır" açıksa anında sade geçişe döner.
class EditorialPageTransitionsBuilder extends PageTransitionsBuilder {
  const EditorialPageTransitionsBuilder();

  @override
  Widget buildTransitions<T>(
    PageRoute<T> route,
    BuildContext context,
    Animation<double> animation,
    Animation<double> secondaryAnimation,
    Widget child,
  ) {
    if (MediaQuery.disableAnimationsOf(context)) {
      return child;
    }
    final curved = CurvedAnimation(
      parent: animation,
      curve: AppMotion.arrive,
      reverseCurve: AppMotion.exit,
    );
    final offsetTween = Tween<Offset>(
      begin: const Offset(0, 0.035),
      end: Offset.zero,
    );
    return FadeTransition(
      opacity: curved,
      child: SlideTransition(
        position: offsetTween.animate(curved),
        child: child,
      ),
    );
  }
}

/// GPU-dostu (yalnız Transform + Opacity) sıralı sahne girişi.
class EditorialReveal extends StatelessWidget {
  const EditorialReveal({
    super.key,
    required this.animation,
    required this.interval,
    required this.child,
    this.offsetY = 16.0,
  });

  final Animation<double> animation;
  final Interval interval;
  final Widget child;
  final double offsetY;

  @override
  Widget build(BuildContext context) {
    if (MediaQuery.disableAnimationsOf(context)) {
      return child;
    }
    final curved = CurvedAnimation(parent: animation, curve: interval);
    return AnimatedBuilder(
      animation: curved,
      child: child,
      builder: (context, inner) {
        final t = curved.value;
        return Opacity(
          opacity: t.clamp(0.0, 1.0),
          child: Transform.translate(
            offset: Offset(0, offsetY * (1.0 - t)),
            child: inner,
          ),
        );
      },
    );
  }
}

/// Uygulama ilk açıldığında derin botanik zemin üzerinde özel vektör amblemi
/// çizerek (koruyucu fildişi kavis + açılan kehribar filiz + Spectral başlık)
/// akıcı biçimde Ana Panel'i ortaya çıkaran tek seferlik açılış koreografisi.
class BrandLaunchReveal extends StatefulWidget {
  const BrandLaunchReveal({
    super.key,
    required this.child,
    this.enabled = true,
  });

  final Widget child;
  final bool enabled;

  @override
  State<BrandLaunchReveal> createState() => _BrandLaunchRevealState();
}

class _BrandLaunchRevealState extends State<BrandLaunchReveal>
    with SingleTickerProviderStateMixin {
  late final AnimationController _controller;
  bool _dismissed = false;

  @override
  void initState() {
    super.initState();
    _dismissed = !widget.enabled;
    _controller = AnimationController(
      vsync: this,
      duration: const Duration(milliseconds: 1700),
    );
    if (widget.enabled) {
      _controller.addStatusListener((status) {
        if (status == AnimationStatus.completed && mounted) {
          setState(() => _dismissed = true);
        }
      });
      // İki kare bekleyerek Android açılış perdesi kalkıp ilk kare çizildikten sonra
      // koreografiyi sıfır atlama ile başlat.
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (!mounted) return;
        if (MediaQuery.disableAnimationsOf(context)) {
          setState(() => _dismissed = true);
          return;
        }
        WidgetsBinding.instance.addPostFrameCallback((_) {
          if (mounted) _controller.forward();
        });
      });
    }
  }

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    if (_dismissed) {
      return widget.child;
    }

    return Stack(
      children: [
        widget.child,
        Positioned.fill(
          child: AnimatedBuilder(
            animation: _controller,
            builder: (context, _) {
              final v = _controller.value;

              // 1) Fildişi koruyucu kavisin çizilişi (0.04 -> 0.42)
              final arcT = AppMotion.arrive.transform(
                ((v - 0.04) / 0.38).clamp(0.0, 1.0),
              );
              // 2) Toprak-kehribar filiz tohumunun açılışı (0.20 -> 0.52)
              final sproutT = AppMotion.arrive.transform(
                ((v - 0.20) / 0.32).clamp(0.0, 1.0),
              );
              // 3) Dış organik halkanın yayılışı (0.14 -> 0.68)
              final rippleT = AppMotion.arrive.transform(
                ((v - 0.14) / 0.54).clamp(0.0, 1.0),
              );
              // 4) "Nörogelişim" Spectral başlığının belirmesi (0.28 -> 0.58)
              final textT = AppMotion.arrive.transform(
                ((v - 0.28) / 0.30).clamp(0.0, 1.0),
              );
              // 5) Açılış katmanının yukarı zarifçe süzülerek Ana Panel'i açması (0.74 -> 1.00)
              final exitT = AppMotion.exit.transform(
                ((v - 0.74) / 0.26).clamp(0.0, 1.0),
              );

              return IgnorePointer(
                ignoring: exitT > 0.25,
                child: Opacity(
                  opacity: (1.0 - exitT).clamp(0.0, 1.0),
                  child: Transform.translate(
                    offset: Offset(0, -24.0 * exitT),
                    child: Material(
                      color: AppColors.canvas,
                      child: Center(
                        child: Column(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            SizedBox(
                              width: 148,
                              height: 148,
                              child: CustomPaint(
                                painter: _BrandEmblemPainter(
                                  arcProgress: arcT,
                                  sproutProgress: sproutT,
                                  rippleProgress: rippleT,
                                ),
                              ),
                            ),
                            const SizedBox(height: 18),
                            Opacity(
                              opacity: textT,
                              child: Transform.translate(
                                offset: Offset(0, 14 * (1.0 - textT)),
                                child: Column(
                                  children: [
                                    Text(
                                      'Nörogelişim',
                                      style: AppTheme.display(
                                        fontSize: 32,
                                        color: AppColors.forestDeep,
                                        fontWeight: FontWeight.w600,
                                        letterSpacing: -0.55,
                                      ),
                                    ),
                                    const SizedBox(height: 6),
                                    Text(
                                      '12–36 AY · D01–D10 GÖZLEM PLATFORMU',
                                      style: TextStyle(
                                        fontFamily: AppTheme.fontFamily,
                                        fontSize: 10.5,
                                        fontWeight: FontWeight.w800,
                                        letterSpacing: 1.45,
                                        color: AppColors.amber
                                            .withValues(alpha: 0.92),
                                      ),
                                    ),
                                  ],
                                ),
                              ),
                            ),
                          ],
                        ),
                      ),
                    ),
                  ),
                ),
              );
            },
          ),
        ),
      ],
    );
  }
}

class _BrandEmblemPainter extends CustomPainter {
  const _BrandEmblemPainter({
    required this.arcProgress,
    required this.sproutProgress,
    required this.rippleProgress,
  });

  final double arcProgress;
  final double sproutProgress;
  final double rippleProgress;

  @override
  void paint(Canvas canvas, Size size) {
    final center = Offset(size.width * 0.5, size.height * 0.5);
    final medallionRadius = size.width * 0.34;

    // 0. Dışarı yayılan zarif adaçayı organik dalga halkası
    if (rippleProgress > 0.01 && rippleProgress < 0.99) {
      final r = medallionRadius * (1.05 + 0.42 * rippleProgress);
      final ripplePaint = Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = 1.4
        ..color = AppColors.forestDeep
            .withValues(alpha: 0.22 * (1.0 - rippleProgress));
      canvas.drawCircle(center, r, ripplePaint);
    }

    // 1. Derin botanik orman madalyon zemini (Android açılış logosuyla birebir devamlılık)
    final discPaint = Paint()
      ..style = PaintingStyle.fill
      ..color = AppColors.forestDeep;
    canvas.drawCircle(center, medallionRadius, discPaint);

    // 2. Sıcak fildişi koruyucu kavis (çizilerek sarılır)
    final arcRadius = medallionRadius * 0.62;
    if (arcProgress > 0.01) {
      final arcPaint = Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = 8.2
        ..strokeCap = StrokeCap.round
        ..color = const Color(0xFFFAF8F4);
      final rect = Rect.fromCircle(center: center, radius: arcRadius);
      const startAngle = -math.pi * 0.62;
      final sweep = -math.pi * 1.24 * arcProgress;
      canvas.drawArc(rect, startAngle, sweep, false, arcPaint);
    }

    // 3. Sıcak toprak-kehribar filiz tohumu + yaprak
    if (sproutProgress > 0.01) {
      canvas.save();
      final seedCenter = Offset(center.dx + 3, center.dy + 3);
      canvas.translate(seedCenter.dx, seedCenter.dy);
      final s = 0.45 + 0.55 * sproutProgress;
      canvas.scale(s, s);

      final seedPaint = Paint()
        ..style = PaintingStyle.fill
        ..color = AppColors.amberGlow.withValues(alpha: sproutProgress);
      canvas.drawCircle(Offset.zero, 9.0, seedPaint);

      final stemPaint = Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = 2.6
        ..strokeCap = StrokeCap.round
        ..color = AppColors.amberGlow.withValues(alpha: sproutProgress);
      final stem = Path()
        ..moveTo(1.5, -7)
        ..quadraticBezierTo(4, -15, 9.5, -19.5);
      canvas.drawPath(stem, stemPaint);

      final leaf = Path()
        ..moveTo(4, -14)
        ..quadraticBezierTo(14, -25, 18.5, -18.5)
        ..quadraticBezierTo(15, -9.5, 4, -14)
        ..close();
      canvas.drawPath(leaf, seedPaint);

      canvas.restore();
    }
  }

  @override
  bool shouldRepaint(covariant _BrandEmblemPainter oldDelegate) =>
      oldDelegate.arcProgress != arcProgress ||
      oldDelegate.sproutProgress != sproutProgress ||
      oldDelegate.rippleProgress != rippleProgress;
}

/// Video Analizi çalışırken sunucu aşamalarını sakin, yaşayan bir tarama çizgisiyle gösterir.
/// Yalnız aktifken çalışır, durduğunda kendini tamamen kapatır (sıfır boşta GPU kullanımı).
class AutonomousScanIndicator extends StatefulWidget {
  const AutonomousScanIndicator({
    super.key,
    required this.stageText,
  });

  final String stageText;

  @override
  State<AutonomousScanIndicator> createState() =>
      _AutonomousScanIndicatorState();
}

class _AutonomousScanIndicatorState extends State<AutonomousScanIndicator>
    with SingleTickerProviderStateMixin {
  late final AnimationController _pulse;

  @override
  void initState() {
    super.initState();
    _pulse = AnimationController(
      vsync: this,
      duration: const Duration(milliseconds: 1450),
    )..repeat();
  }

  @override
  void dispose() {
    _pulse.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final reduceMotion = MediaQuery.disableAnimationsOf(context);
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.fromLTRB(14, 12, 14, 12),
      decoration: BoxDecoration(
        color: AppColors.surface,
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: AppColors.border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              AnimatedBuilder(
                animation: _pulse,
                builder: (context, _) {
                  final alpha = reduceMotion
                      ? 1.0
                      : 0.4 + 0.6 * math.sin(_pulse.value * math.pi);
                  return Container(
                    width: 8,
                    height: 8,
                    decoration: BoxDecoration(
                      color: AppColors.forestDeep.withValues(alpha: alpha),
                      shape: BoxShape.circle,
                    ),
                  );
                },
              ),
              const SizedBox(width: 9),
              Expanded(
                child: AnimatedSwitcher(
                  duration: AppMotion.state,
                  switchInCurve: AppMotion.arrive,
                  layoutBuilder: (currentChild, previousChildren) => Stack(
                    alignment: Alignment.centerLeft,
                    children: [
                      ...previousChildren,
                      ?currentChild,
                    ],
                  ),
                  child: Text(
                    widget.stageText,
                    key: ValueKey(widget.stageText),
                    style: const TextStyle(
                      color: AppColors.ink,
                      fontSize: 13,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 10),
          ClipRRect(
            borderRadius: BorderRadius.circular(4),
            child: SizedBox(
              height: 4,
              width: double.infinity,
              child: reduceMotion
                  ? const ColoredBox(color: AppColors.primarySoft)
                  : AnimatedBuilder(
                      animation: _pulse,
                      builder: (context, _) => CustomPaint(
                        painter: _ScanSweepPainter(progress: _pulse.value),
                      ),
                    ),
            ),
          ),
        ],
      ),
    );
  }
}

class _ScanSweepPainter extends CustomPainter {
  const _ScanSweepPainter({required this.progress});

  final double progress;

  @override
  void paint(Canvas canvas, Size size) {
    final track = Paint()..color = AppColors.surfaceMuted;
    canvas.drawRect(Offset.zero & size, track);

    final sweepWidth = size.width * 0.36;
    final startX = (size.width + sweepWidth) * progress - sweepWidth;
    final rect = Rect.fromLTWH(startX, 0, sweepWidth, size.height);
    final bar = Paint()
      ..shader = const LinearGradient(
        colors: [
          Color(0x00163D2E),
          AppColors.forestDeep,
          AppColors.amberGlow,
          Color(0x00E8A46C),
        ],
      ).createShader(rect);
    canvas.drawRect(rect, bar);
  }

  @override
  bool shouldRepaint(covariant _ScanSweepPainter oldDelegate) =>
      oldDelegate.progress != progress;
}
