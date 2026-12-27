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

/// Tüm ekran geçişleri için akıcı paylaşımlı eksen (hafif yatay kayma + derinlik ölçeği + saydamlık).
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
    final primary = CurvedAnimation(
      parent: animation,
      curve: AppMotion.arrive,
      reverseCurve: AppMotion.exit,
    );
    final secondary = CurvedAnimation(
      parent: secondaryAnimation,
      curve: AppMotion.arrive,
      reverseCurve: AppMotion.exit,
    );

    final incomingSlide = Tween<Offset>(
      begin: const Offset(0.055, 0),
      end: Offset.zero,
    ).animate(primary);
    final incomingScale = Tween<double>(begin: 0.985, end: 1.0).animate(primary);
    final outgoingSlide = Tween<Offset>(
      begin: Offset.zero,
      end: const Offset(-0.025, 0),
    ).animate(secondary);
    final outgoingScale = Tween<double>(begin: 1.0, end: 0.985).animate(secondary);

    return SlideTransition(
      position: outgoingSlide,
      child: ScaleTransition(
        scale: outgoingScale,
        child: FadeTransition(
          opacity: primary,
          child: SlideTransition(
            position: incomingSlide,
            child: ScaleTransition(
              scale: incomingScale,
              child: child,
            ),
          ),
        ),
      ),
    );
  }
}

/// Alt ekranlar (Detay, Kurumlar, Analiz akışı) için tek seferlik, test-dostu giriş koreografisi.
class ClinicalEntryMotion extends StatelessWidget {
  const ClinicalEntryMotion({
    super.key,
    required this.child,
    this.duration = const Duration(milliseconds: 360),
    this.offsetY = 12.0,
    this.delayFraction = 0.0,
  });

  final Widget child;
  final Duration duration;
  final double offsetY;
  final double delayFraction;

  @override
  Widget build(BuildContext context) {
    if (MediaQuery.disableAnimationsOf(context)) {
      return child;
    }
    return TweenAnimationBuilder<double>(
      tween: Tween(begin: 0.0, end: 1.0),
      duration: duration,
      curve: AppMotion.arrive,
      child: child,
      builder: (context, raw, inner) {
        final t = delayFraction <= 0
            ? raw
            : ((raw - delayFraction) / (1.0 - delayFraction)).clamp(0.0, 1.0);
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

              // 1) Dış altın-adaçayı yörünge yaylarının çizilişi (0.04 -> 0.48)
              final arcT = AppMotion.arrive.transform(
                ((v - 0.04) / 0.44).clamp(0.0, 1.0),
              );
              // 2) Amblemin hafif nefes ölçeği + parlak ışık geçişi (0.0 -> 0.56)
              final emblemT = AppMotion.arrive.transform(
                (v / 0.42).clamp(0.0, 1.0),
              );
              // 3) Dış organik dalga halkası (0.12 -> 0.68)
              final rippleT = AppMotion.arrive.transform(
                ((v - 0.12) / 0.56).clamp(0.0, 1.0),
              );
              // 4) "Nörogelişim" Spectral başlığının belirmesi (0.24 -> 0.56)
              final textT = AppMotion.arrive.transform(
                ((v - 0.24) / 0.32).clamp(0.0, 1.0),
              );
              // 5) Açılış katmanının yukarı zarifçe süzülerek Ana Panel'i açması (0.76 -> 1.00)
              final exitT = AppMotion.exit.transform(
                ((v - 0.76) / 0.24).clamp(0.0, 1.0),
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
                              width: 158,
                              height: 158,
                              child: Stack(
                                alignment: Alignment.center,
                                children: [
                                  Positioned.fill(
                                    child: CustomPaint(
                                      painter: _BrandOrbitPainter(
                                        arcProgress: arcT,
                                        rippleProgress: rippleT,
                                      ),
                                    ),
                                  ),
                                  Transform.scale(
                                    scale: 0.94 + 0.06 * emblemT,
                                    child: Container(
                                      width: 98,
                                      height: 98,
                                      decoration: BoxDecoration(
                                        shape: BoxShape.circle,
                                        color: AppColors.forestDeep,
                                        boxShadow: [
                                          BoxShadow(
                                            color: AppColors.forestDeep
                                                .withValues(alpha: 0.18),
                                            blurRadius: 24,
                                            offset: const Offset(0, 10),
                                          ),
                                        ],
                                      ),
                                      clipBehavior: Clip.antiAlias,
                                      child: Image.asset(
                                        'assets/branding/app_mark.png',
                                        width: 98,
                                        height: 98,
                                        fit: BoxFit.cover,
                                        errorBuilder: (_, _, _) => const Icon(
                                          Icons.eco_rounded,
                                          color: Color(0xFFF8FBFA),
                                          size: 42,
                                        ),
                                      ),
                                    ),
                                  ),
                                ],
                              ),
                            ),
                            const SizedBox(height: 20),
                            Opacity(
                              opacity: textT,
                              child: Transform.translate(
                                offset: Offset(0, 14 * (1.0 - textT)),
                                child: Column(
                                  children: [
                                    Text(
                                      'Nörogelişim',
                                      style: AppTheme.display(
                                        fontSize: 33,
                                        color: AppColors.forestDeep,
                                        fontWeight: FontWeight.w600,
                                        letterSpacing: -0.55,
                                      ),
                                    ),
                                    const SizedBox(height: 6),
                                    Text(
                                      '12–36 AY · D01–D10 KLİNİK GÖZLEM',
                                      style: TextStyle(
                                        fontFamily: AppTheme.fontFamily,
                                        fontSize: 10.5,
                                        fontWeight: FontWeight.w800,
                                        letterSpacing: 1.45,
                                        color: AppColors.sky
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

class _BrandOrbitPainter extends CustomPainter {
  const _BrandOrbitPainter({
    required this.arcProgress,
    required this.rippleProgress,
  });

  final double arcProgress;
  final double rippleProgress;

  @override
  void paint(Canvas canvas, Size size) {
    final center = Offset(size.width * 0.5, size.height * 0.5);
    final baseR = size.width * 0.36;

    // 0. İnce hassas klinik koordinat kılavuz halkası
    final reticlePaint = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = 0.85
      ..color = AppColors.sapphireDeep.withValues(alpha: 0.11 * arcProgress);
    canvas.drawCircle(center, baseR * 1.24, reticlePaint);

    // 1. Dışarı genişleyen zarif safir-buz telemetri halkası
    if (rippleProgress > 0.01 && rippleProgress < 0.99) {
      final r = baseR * (1.04 + 0.40 * rippleProgress);
      final ripple = Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = 1.4
        ..color = AppColors.sky
            .withValues(alpha: 0.28 * (1.0 - rippleProgress));
      canvas.drawCircle(center, r, ripple);
    }

    // 2. Birincil derin safir yörünge yayı
    if (arcProgress > 0.01) {
      final primaryArc = Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = 2.2
        ..strokeCap = StrokeCap.round
        ..color = AppColors.sapphireDeep.withValues(alpha: 0.45);
      canvas.drawArc(
        Rect.fromCircle(center: center, radius: baseR * 1.07),
        -math.pi * 0.72,
        math.pi * 1.35 * arcProgress,
        false,
        primaryArc,
      );

      // 3. Karşıt buz-mavisi klinik telemetri vurgu yayı
      final accentArc = Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = 2.1
        ..strokeCap = StrokeCap.round
        ..color = AppColors.sky.withValues(alpha: 0.86);
      canvas.drawArc(
        Rect.fromCircle(center: center, radius: baseR * 1.16),
        math.pi * 0.22,
        -math.pi * 0.72 * arcProgress,
        false,
        accentArc,
      );
    }
  }

  @override
  bool shouldRepaint(covariant _BrandOrbitPainter oldDelegate) =>
      oldDelegate.arcProgress != arcProgress ||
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
          Color(0x000B1F3A),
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
