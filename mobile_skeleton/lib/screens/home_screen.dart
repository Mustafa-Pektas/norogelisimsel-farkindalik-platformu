import 'dart:async';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import '../models/behavior_cards.dart';
import '../theme/app_theme.dart';
import '../widgets/app_ui_kit.dart';
import '../widgets/editorial_motion.dart';
import 'ontology_detail_screen.dart';
import 'video_analysis_screen.dart';
import 'institutions_screen.dart';
import 'synthetic_video_studio_screen.dart';
import 'guided_video_screen.dart';
import '../widgets/server_settings_dialog.dart';

class HomeScreen extends StatefulWidget {
  const HomeScreen({
    super.key,
    this.studio = const SyntheticVideoStudioScreen(),
    this.showDeveloperTools,
    this.entranceDelay = Duration.zero,
  });

  final SyntheticVideoStudioScreen studio;
  final bool? showDeveloperTools;
  final Duration entranceDelay;

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> with TickerProviderStateMixin {
  int _currentTabIndex = 0;
  final Set<int> _visitedTabs = {0};
  DateTime? _lastBackPressTime;
  final _videoTabVisibility = ValueNotifier<bool>(false);
  late final AnimationController _entranceController;
  late final AnimationController _tabController;
  Timer? _entranceTimer;

  @override
  void initState() {
    super.initState();
    _entranceController = AnimationController(
      vsync: this,
      duration: AppMotion.focal,
    );
    _tabController = AnimationController(
      vsync: this,
      duration: AppMotion.state,
      value: 1.0,
    );
    if (widget.entranceDelay == Duration.zero) {
      _entranceController.forward();
    } else {
      _entranceTimer = Timer(widget.entranceDelay, () {
        if (mounted) _entranceController.forward();
      });
    }
  }

  void _selectTab(int index) {
    if (index != _currentTabIndex) {
      HapticFeedback.selectionClick();
      _tabController.forward(from: 0.0);
    }
    _videoTabVisibility.value = index == 1;
    setState(() {
      _currentTabIndex = index;
      _visitedTabs.add(index);
    });
  }

  void _openBehaviorCard(BehaviorCard card) {
    Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (_) => OntologyDetailScreen(
          card: card,
          showDeveloperTools: widget.showDeveloperTools,
        ),
      ),
    );
  }

  @override
  void dispose() {
    _entranceTimer?.cancel();
    _entranceController.dispose();
    _tabController.dispose();
    _videoTabVisibility.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final screenWidth = MediaQuery.sizeOf(context).width;
    final dockMargin = screenWidth < 360 ? 10.0 : 16.0;

    return PopScope(
      canPop: false,
      onPopInvokedWithResult: (bool didPop, dynamic result) async {
        if (didPop) return;

        // 1. Eğer başka bir sekmedeyse, Ana Panel'e dön
        if (_currentTabIndex != 0) {
          _selectTab(0);
          return;
        }

        // 2. Eğer zaten Ana Panel'deyse, kazara çıkmayı önlemek için iki kez basma kuralı
        final now = DateTime.now();
        if (_lastBackPressTime == null ||
            now.difference(_lastBackPressTime!) > const Duration(seconds: 2)) {
          _lastBackPressTime = now;
          ScaffoldMessenger.of(context).showSnackBar(
            SnackBar(
              content: const Row(
                children: [
                  Icon(Icons.info_outline, color: Color(0xFFF8FBFA), size: 18),
                  SizedBox(width: 10),
                  Expanded(
                    child: Text(
                      'Uygulamadan çıkmak için tekrar geri tuşuna basın.',
                      style: TextStyle(fontSize: 13, fontWeight: FontWeight.w500),
                    ),
                  ),
                ],
              ),
              duration: const Duration(seconds: 2),
              behavior: SnackBarBehavior.floating,
              shape: RoundedRectangleBorder(
                borderRadius: BorderRadius.circular(12),
              ),
              backgroundColor: AppColors.ink,
            ),
          );
          return;
        }

        // 2 saniye içinde tekrar basıldıysa uygulamadan çık
        SystemNavigator.pop();
      },
      child: Scaffold(
        backgroundColor: AppColors.canvas,
        appBar: _currentTabIndex == 0
            ? AppBar(
                backgroundColor: AppColors.sapphireDeep,
                surfaceTintColor: Colors.transparent,
                foregroundColor: Colors.white,
                systemOverlayStyle: SystemUiOverlayStyle.light,
                titleSpacing: 14,
                toolbarHeight: 56,
                title: Row(
                  children: [
                    Container(
                      width: 30,
                      height: 30,
                      decoration: BoxDecoration(
                        borderRadius: BorderRadius.circular(9),
                        border: Border.all(
                          color: AppColors.skyGlow.withValues(alpha: 0.35),
                        ),
                      ),
                      clipBehavior: Clip.antiAlias,
                      child: Image.asset(
                        'assets/branding/app_mark.png',
                        width: 30,
                        height: 30,
                        fit: BoxFit.cover,
                        errorBuilder: (_, _, _) => const Icon(
                          Icons.monitor_heart_outlined,
                          size: 16,
                          color: AppColors.skyGlow,
                        ),
                      ),
                    ),
                    const SizedBox(width: 8),
                    const Flexible(
                      child: Text(
                        'Nörogelişimsel Farkındalık Platformu',
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(
                          fontFamily: AppTheme.fontFamily,
                          fontSize: 12.6,
                          fontWeight: FontWeight.w700,
                          color: Color(0xFFF8FAFC),
                          letterSpacing: -0.3,
                        ),
                      ),
                    ),
                  ],
                ),
                actions: [
                  AppCircleIconButton(
                    iconKey: const ValueKey('home-open-video-archive'),
                    icon: Icons.video_library_outlined,
                    tooltip: 'Üretilen Videolarım',
                    onDark: true,
                    onPressed: () => Navigator.of(context).push(
                      MaterialPageRoute<void>(
                        builder: (_) => const GuidedVideoScreen(
                          request: {
                            'requestVersion': '3.0',
                            'behaviors': [
                              {'behaviorId': 'D01', 'cardVersion': '0.2'},
                            ],
                            'ageGroup': {'contractVersion': '1.0', 'id': '24_36'},
                            'sceneContext': '',
                          },
                          accessKey: '',
                          openArchiveOnStart: true,
                        ),
                      ),
                    ),
                  ),
                  AppCircleIconButton(
                    iconKey: const ValueKey('home-server-settings'),
                    icon: Icons.dns_outlined,
                    tooltip: 'Sunucu Bağlantı Ayarları',
                    onDark: true,
                    onPressed: () => ServerSettingsDialog.show(context),
                  ),
                  const SizedBox(width: 10),
                ],
              )
            : null,
        body: AnimatedBuilder(
          animation: _tabController,
          builder: (context, child) {
            final reduceMotion = MediaQuery.disableAnimationsOf(context);
            final t = reduceMotion
                ? 1.0
                : AppMotion.arrive.transform(_tabController.value);
            return Opacity(
              opacity: (0.84 + 0.16 * t).clamp(0.0, 1.0),
              child: Transform.translate(
                offset: Offset(0, 8.0 * (1.0 - t)),
                child: child,
              ),
            );
          },
          child: IndexedStack(
            key: const ValueKey('home-tabs'),
            index: _currentTabIndex,
            children: [
              _buildDashboardTab(),
              _visitedTabs.contains(1)
                  ? VideoAnalysisScreen(
                      tabVisibility: _videoTabVisibility,
                      showDeveloperTools: widget.showDeveloperTools,
                    )
                  : const SizedBox.shrink(),
              _visitedTabs.contains(2)
                  ? widget.studio
                  : const SizedBox.shrink(),
            ],
          ),
        ),
        bottomNavigationBar: SafeArea(
          top: false,
          child: Padding(
            padding: EdgeInsets.fromLTRB(dockMargin, 4, dockMargin, 10),
            child: Container(
              decoration: BoxDecoration(
                color: AppColors.surface,
                borderRadius: BorderRadius.circular(26),
                border: Border.all(color: AppColors.border),
                boxShadow: AppShadows.floating,
              ),
              child: ClipRRect(
                borderRadius: BorderRadius.circular(26),
                child: NavigationBarTheme(
                  data: NavigationBarThemeData(
                    indicatorShape: RoundedRectangleBorder(
                      borderRadius: BorderRadius.circular(18),
                    ),
                    labelTextStyle: WidgetStateProperty.resolveWith((states) {
                      final isSelected = states.contains(WidgetState.selected);
                      return TextStyle(
                        fontFamily: AppTheme.fontFamily,
                        fontSize: screenWidth < 360 ? 10 : 11,
                        fontWeight: isSelected ? FontWeight.w700 : FontWeight.w500,
                        color: isSelected
                            ? AppColors.forestDeep
                            : AppColors.inkMuted,
                        letterSpacing: -0.2,
                      );
                    }),
                  ),
                  child: NavigationBar(
                    height: 66,
                    selectedIndex: _currentTabIndex,
                    onDestinationSelected: _selectTab,
                    backgroundColor: AppColors.surface,
                    surfaceTintColor: Colors.transparent,
                    indicatorColor: AppColors.forestDeep,
                    elevation: 0,
                    labelBehavior: NavigationDestinationLabelBehavior.alwaysShow,
                    destinations: const [
                      NavigationDestination(
                        icon: Icon(
                          Icons.grid_view_outlined,
                          color: AppColors.inkMuted,
                        ),
                        selectedIcon: Icon(
                          Icons.grid_view_rounded,
                          color: Color(0xFFF8FBFA),
                        ),
                        label: 'Ana\u00A0Panel',
                      ),
                      NavigationDestination(
                        icon: Icon(
                          Icons.insights_outlined,
                          color: AppColors.inkMuted,
                        ),
                        selectedIcon: Icon(
                          Icons.insights_rounded,
                          color: Color(0xFFF8FBFA),
                        ),
                        label: 'Video Analizi',
                      ),
                      NavigationDestination(
                        icon: Icon(
                          Icons.movie_creation_outlined,
                          color: AppColors.inkMuted,
                        ),
                        selectedIcon: Icon(
                          Icons.movie_creation_rounded,
                          color: Color(0xFFF8FBFA),
                        ),
                        label: 'Simülasyon ve Eğitim',
                      ),
                    ],
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }

  // 1. SEKME: ANA PANEL — SAFİR KLİNİK KOMUTA BAŞLIĞI + CANLI SİNYAL TELEMETRİSİ + BENTO IZGARA
  Widget _buildDashboardTab() {
    const videoReadyCards = {'D01', 'D02'};

    return SingleChildScrollView(
      padding: const EdgeInsets.only(bottom: 28),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          // TAM GENİŞLİK DERİN SAFİR-LACİVERT KOMUTA BAŞLIĞI (IZGARA + CANLI SİNYAL GRAFİĞİ)
          Container(
            width: double.infinity,
            clipBehavior: Clip.antiAlias,
            decoration: const BoxDecoration(
              gradient: AppColors.focalSurfaceGradient,
              borderRadius: BorderRadius.only(
                bottomLeft: Radius.circular(28),
                bottomRight: Radius.circular(28),
              ),
            ),
            child: CustomPaint(
              painter: const SapphireGridBackdrop(gridOpacity: 0.065),
              child: Padding(
                padding: const EdgeInsets.fromLTRB(18, 6, 18, 22),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    EditorialReveal(
                      animation: _entranceController,
                      interval: const Interval(0.0, 0.55, curve: AppMotion.arrive),
                      offsetY: 12,
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Row(
                            children: [
                              Container(
                                width: 7,
                                height: 7,
                                decoration: const BoxDecoration(
                                  color: Color(0xFF34D399),
                                  shape: BoxShape.circle,
                                ),
                              ),
                              const SizedBox(width: 7),
                              const Flexible(
                                child: Text(
                                  '12–36 AY · D01–D10 PROTOKOLÜ',
                                  maxLines: 1,
                                  overflow: TextOverflow.ellipsis,
                                  style: TextStyle(
                                    color: AppColors.skyGlow,
                                    fontSize: 10.5,
                                    fontWeight: FontWeight.w700,
                                    letterSpacing: 1.15,
                                    fontFeatures: [FontFeature.tabularFigures()],
                                  ),
                                ),
                              ),
                            ],
                          ),
                          const SizedBox(height: 8),
                          Text(
                            'Erken Gelişim Gözlem & Eğitim',
                            style: AppTheme.display(
                              fontSize: 25,
                              color: Colors.white,
                              fontWeight: FontWeight.w800,
                              height: 1.16,
                              letterSpacing: -0.5,
                            ),
                          ),
                          const SizedBox(height: 7),
                          Wrap(
                            spacing: 6,
                            runSpacing: 4,
                            crossAxisAlignment: WrapCrossAlignment.center,
                            children: [
                              const Text(
                                'D01–D10 Otonom Analiz',
                                style: TextStyle(
                                  fontSize: 12.5,
                                  fontWeight: FontWeight.w700,
                                  color: Color(0xFFBAE6FD),
                                ),
                              ),
                              Text(
                                '·',
                                style: TextStyle(
                                  color: Colors.white.withValues(alpha: 0.45),
                                ),
                              ),
                              Text(
                                'Sentetik gözlem videosu ve referans kartları',
                                style: TextStyle(
                                  fontSize: 12.5,
                                  color: Colors.white.withValues(alpha: 0.74),
                                ),
                              ),
                            ],
                          ),
                        ],
                      ),
                    ),
                    const SizedBox(height: 16),

                    // CANLI VEKTÖR SİNYAL GRAFİĞİ + ETKİLEŞİMLİ D01–D10 TELEMETRİ PANELİ
                    EditorialReveal(
                      animation: _entranceController,
                      interval: const Interval(0.08, 0.58, curve: AppMotion.arrive),
                      offsetY: 10,
                      child: DevelopmentalSpectrumStrip(
                        cards: BehaviorCards.all,
                        videoReadyIds: videoReadyCards,
                        onSelectCard: _openBehaviorCard,
                        entranceProgress: _entranceController,
                        darkMode: true,
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ),

          // ANA İÇERİK ALANI (SOĞUK CERRAHİ BEYAZ ÜZERİNDE YÜKSELTİLMİŞ KLİNİK KARTLAR)
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 16, 16, 0),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                // BİRİNCİL ODAK KARTI (VİDEO ANALİZİ) + 2 SÜTUNLU KLİNİK BENTO IZGARASI
                EditorialReveal(
                  animation: _entranceController,
                  interval: const Interval(0.18, 0.78, curve: AppMotion.arrive),
                  offsetY: 16,
                  child: Column(
                    children: [
                      Container(
                        decoration: BoxDecoration(
                          borderRadius: BorderRadius.circular(20),
                          boxShadow: AppShadows.floating,
                        ),
                        child: TactileScaleTap(
                          borderRadius: BorderRadius.circular(20),
                          onTap: () => _selectTab(1),
                          child: Ink(
                            decoration: BoxDecoration(
                              color: AppColors.surface,
                              borderRadius: BorderRadius.circular(20),
                              border: Border.all(color: AppColors.border),
                            ),
                            child: Padding(
                              padding: const EdgeInsets.fromLTRB(16, 16, 16, 16),
                              child: Row(
                                crossAxisAlignment: CrossAxisAlignment.center,
                                children: [
                                  Container(
                                    width: 48,
                                    height: 48,
                                    decoration: BoxDecoration(
                                      gradient: AppColors.focalSurfaceGradient,
                                      borderRadius: BorderRadius.circular(14),
                                    ),
                                    child: const Icon(
                                      Icons.center_focus_strong_rounded,
                                      size: 23,
                                      color: AppColors.skyGlow,
                                    ),
                                  ),
                                  const SizedBox(width: 14),
                                  const Expanded(
                                    child: Column(
                                      crossAxisAlignment: CrossAxisAlignment.start,
                                      children: [
                                        Text(
                                          'D01–D10 Analiz',
                                          style: TextStyle(
                                            fontSize: 10.5,
                                            fontWeight: FontWeight.w800,
                                            color: AppColors.sky,
                                            letterSpacing: 0.5,
                                          ),
                                        ),
                                        SizedBox(height: 2),
                                        Text(
                                          'Video Analizi',
                                          style: TextStyle(
                                            fontSize: 17,
                                            fontWeight: FontWeight.w800,
                                            color: AppColors.ink,
                                            letterSpacing: -0.35,
                                          ),
                                        ),
                                        SizedBox(height: 2),
                                        Text(
                                          'Gözlem videosunu yükleyin ve otomatik analiz edin.',
                                          style: TextStyle(
                                            fontSize: 12.2,
                                            color: AppColors.inkMuted,
                                            height: 1.38,
                                          ),
                                        ),
                                      ],
                                    ),
                                  ),
                                  const SizedBox(width: 10),
                                  Container(
                                    width: 36,
                                    height: 36,
                                    decoration: const BoxDecoration(
                                      color: AppColors.sapphireDeep,
                                      shape: BoxShape.circle,
                                    ),
                                    child: const Icon(
                                      Icons.arrow_forward_rounded,
                                      size: 18,
                                      color: Colors.white,
                                    ),
                                  ),
                                ],
                              ),
                            ),
                          ),
                        ),
                      ),
                      const SizedBox(height: 12),

                      // 2 SÜTUNLU KLİNİK ENSTRÜMAN BENTO IZGARASI
                      IntrinsicHeight(
                        child: Row(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: [
                            Expanded(
                              child: Container(
                                decoration: BoxDecoration(
                                  borderRadius: BorderRadius.circular(18),
                                  boxShadow: AppShadows.card,
                                ),
                                child: TactileScaleTap(
                                  borderRadius: BorderRadius.circular(18),
                                  onTap: () => _selectTab(2),
                                  child: Ink(
                                    decoration: BoxDecoration(
                                      color: AppColors.surface,
                                      borderRadius: BorderRadius.circular(18),
                                      border: Border.all(color: AppColors.border),
                                    ),
                                    child: Padding(
                                      padding: const EdgeInsets.all(14),
                                      child: Column(
                                        crossAxisAlignment: CrossAxisAlignment.start,
                                        children: [
                                          Row(
                                            mainAxisAlignment:
                                                MainAxisAlignment.spaceBetween,
                                            children: [
                                              Container(
                                                width: 36,
                                                height: 36,
                                                decoration: BoxDecoration(
                                                  color: AppColors.skySoft,
                                                  borderRadius:
                                                      BorderRadius.circular(10),
                                                ),
                                                child: const Icon(
                                                  Icons.movie_creation_outlined,
                                                  size: 18,
                                                  color: AppColors.sky,
                                                ),
                                              ),
                                              const Flexible(
                                                child: Text(
                                                  '45–180s',
                                                  maxLines: 1,
                                                  overflow: TextOverflow.ellipsis,
                                                  style: TextStyle(
                                                    fontSize: 10,
                                                    fontWeight: FontWeight.w700,
                                                    color: AppColors.inkMuted,
                                                    fontFeatures: [
                                                      FontFeature.tabularFigures(),
                                                    ],
                                                  ),
                                                ),
                                              ),
                                            ],
                                          ),
                                          const SizedBox(height: 12),
                                          const Text(
                                            'Simülasyon ve Eğitim Stüdyosu',
                                            maxLines: 2,
                                            overflow: TextOverflow.ellipsis,
                                            style: TextStyle(
                                              fontSize: 13.5,
                                              fontWeight: FontWeight.w800,
                                              color: AppColors.ink,
                                              height: 1.25,
                                              letterSpacing: -0.25,
                                            ),
                                          ),
                                          const SizedBox(height: 4),
                                          const Text(
                                            'Gözlem senaryosu ve sentetik video üretin.',
                                            maxLines: 2,
                                            overflow: TextOverflow.ellipsis,
                                            style: TextStyle(
                                              fontSize: 11.5,
                                              color: AppColors.inkMuted,
                                              height: 1.35,
                                            ),
                                          ),
                                        ],
                                      ),
                                    ),
                                  ),
                                ),
                              ),
                            ),
                            const SizedBox(width: 10),
                            Expanded(
                              child: Container(
                                decoration: BoxDecoration(
                                  borderRadius: BorderRadius.circular(18),
                                  boxShadow: AppShadows.card,
                                ),
                                child: TactileScaleTap(
                                  borderRadius: BorderRadius.circular(18),
                                  onTap: () {
                                    Navigator.push(
                                      context,
                                      MaterialPageRoute(
                                        builder: (context) =>
                                            const InstitutionsScreen(),
                                      ),
                                    );
                                  },
                                  child: Ink(
                                    decoration: BoxDecoration(
                                      color: AppColors.surface,
                                      borderRadius: BorderRadius.circular(18),
                                      border: Border.all(color: AppColors.border),
                                    ),
                                    child: Padding(
                                      padding: const EdgeInsets.all(14),
                                      child: Column(
                                        crossAxisAlignment: CrossAxisAlignment.start,
                                        children: [
                                          Row(
                                            mainAxisAlignment:
                                                MainAxisAlignment.spaceBetween,
                                            children: [
                                              Container(
                                                width: 36,
                                                height: 36,
                                                decoration: BoxDecoration(
                                                  color: AppColors.emeraldSoft,
                                                  borderRadius:
                                                      BorderRadius.circular(10),
                                                ),
                                                child: const Icon(
                                                  Icons.local_hospital_outlined,
                                                  size: 18,
                                                  color: AppColors.emerald,
                                                ),
                                              ),
                                              const Flexible(
                                                child: Text(
                                                  '81 İL',
                                                  maxLines: 1,
                                                  overflow: TextOverflow.ellipsis,
                                                  style: TextStyle(
                                                    fontSize: 10,
                                                    fontWeight: FontWeight.w700,
                                                    color: AppColors.inkMuted,
                                                    fontFeatures: [
                                                      FontFeature.tabularFigures(),
                                                    ],
                                                  ),
                                                ),
                                              ),
                                            ],
                                          ),
                                          const SizedBox(height: 12),
                                          const Text(
                                            'Sağlık Kurumları',
                                            maxLines: 2,
                                            overflow: TextOverflow.ellipsis,
                                            style: TextStyle(
                                              fontSize: 13.5,
                                              fontWeight: FontWeight.w800,
                                              color: AppColors.ink,
                                              height: 1.25,
                                              letterSpacing: -0.25,
                                            ),
                                          ),
                                          const SizedBox(height: 4),
                                          const Text(
                                            'MHRS, Alo 182 ve harita rehberi.',
                                            maxLines: 2,
                                            overflow: TextOverflow.ellipsis,
                                            style: TextStyle(
                                              fontSize: 11.5,
                                              color: AppColors.inkMuted,
                                              height: 1.35,
                                            ),
                                          ),
                                        ],
                                      ),
                                    ),
                                  ),
                                ),
                              ),
                            ),
                          ],
                        ),
                      ),
                    ],
                  ),
                ),
                const SizedBox(height: 24),

                // DAVRANIŞ KATALOĞU (D01–D10) — YAPILANDIRILMIŞ KLİNİK REFERANS DİZİNİ
                EditorialReveal(
                  animation: _entranceController,
                  interval: const Interval(0.32, 1.0, curve: AppMotion.arrive),
                  offsetY: 16,
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      const AppSectionHeader(
                        title: 'Davranış Kataloğu (D01–D10)',
                        subtitle: '12–36 ay erken sosyal iletişim referans kartları.',
                        badge: AppStatusBadge(
                          label: '10 MODÜL',
                          background: AppColors.skySoft,
                          foreground: AppColors.sky,
                        ),
                      ),
                      Container(
                        decoration: BoxDecoration(
                          color: AppColors.surface,
                          borderRadius: BorderRadius.circular(18),
                          border: Border.all(color: AppColors.border),
                          boxShadow: AppShadows.card,
                        ),
                        clipBehavior: Clip.antiAlias,
                        child: Material(
                          color: Colors.transparent,
                          child: Column(
                            children: [
                              for (var i = 0; i < BehaviorCards.all.length; i++) ...[
                                if (i > 0)
                                  const Divider(height: 1, indent: 68, endIndent: 16),
                                _buildCatalogRow(
                                  context,
                                  BehaviorCards.all[i],
                                  hasVideo: videoReadyCards
                                      .contains(BehaviorCards.all[i].id),
                                ),
                              ],
                            ],
                          ),
                        ),
                      ),
                    ],
                  ),
                ),
                const SizedBox(height: 20),

                // SAĞLIK KURUMLARI REHBERİ
                OutlinedButton.icon(
                  style: OutlinedButton.styleFrom(
                    minimumSize: const Size(double.infinity, 52),
                    backgroundColor: AppColors.surface,
                    side: const BorderSide(color: AppColors.borderStrong),
                    shape: RoundedRectangleBorder(
                      borderRadius: BorderRadius.circular(16),
                    ),
                  ),
                  onPressed: () {
                    HapticFeedback.lightImpact();
                    Navigator.push(
                      context,
                      MaterialPageRoute(
                        builder: (context) => const InstitutionsScreen(),
                      ),
                    );
                  },
                  icon: const Icon(
                    Icons.local_hospital_outlined,
                    color: AppColors.sapphireDeep,
                    size: 19,
                  ),
                  label: const Text(
                    'Kurum bilgileri',
                    style: TextStyle(
                      color: AppColors.ink,
                      fontWeight: FontWeight.w700,
                      fontSize: 14,
                    ),
                  ),
                ),
                const SizedBox(height: 16),

                // SAKİN ETİK SORUMLULUK NOTU
                const Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Padding(
                      padding: EdgeInsets.only(top: 1.5),
                      child: Icon(
                        Icons.shield_outlined,
                        size: 15,
                        color: AppColors.inkMuted,
                      ),
                    ),
                    SizedBox(width: 8),
                    Expanded(
                      child: Text(
                        'Bu platform tıbbi tanı koymaz; gelişimsel takip ve bilgilendirme amaçlıdır.',
                        style: TextStyle(
                          fontSize: 12,
                          color: AppColors.inkMuted,
                          height: 1.44,
                        ),
                      ),
                    ),
                  ],
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildCatalogRow(
    BuildContext context,
    BehaviorCard card, {
    required bool hasVideo,
  }) {
    return ListTile(
      dense: !hasVideo,
      key: ValueKey('behavior-card:${card.id}'),
      contentPadding: EdgeInsets.symmetric(
        horizontal: 14,
        vertical: hasVideo ? 6 : 3,
      ),
      leading: Hero(
        tag: 'behavior-id-${card.id}',
        child: Material(
          color: Colors.transparent,
          child: Container(
            width: 42,
            height: 32,
            alignment: Alignment.center,
            decoration: BoxDecoration(
              color: hasVideo ? AppColors.skySoft : AppColors.surfaceMuted,
              borderRadius: BorderRadius.circular(8),
              border: Border.all(
                color: hasVideo
                    ? AppColors.sky.withValues(alpha: 0.25)
                    : AppColors.border,
              ),
            ),
            child: Text(
              card.id,
              style: TextStyle(
                fontFamily: AppTheme.fontFamily,
                fontWeight: FontWeight.w800,
                fontFeatures: const [FontFeature.tabularFigures()],
                color: hasVideo ? AppColors.sapphireDeep : AppColors.inkSecondary,
                fontSize: 12,
                letterSpacing: 0.2,
              ),
            ),
          ),
        ),
      ),
      title: Text(
        card.title,
        style: TextStyle(
          fontWeight: hasVideo ? FontWeight.w700 : FontWeight.w600,
          fontSize: 13.5,
          color: AppColors.ink,
          letterSpacing: -0.15,
        ),
      ),
      subtitle: hasVideo
          ? Padding(
              padding: const EdgeInsets.only(top: 2),
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  const Icon(
                    Icons.circle,
                    size: 7,
                    color: AppColors.emerald,
                  ),
                  const SizedBox(width: 5),
                  Flexible(
                    child: Text(
                      'Videolu örnek hazır · ${card.pilotWindowSeconds} sn',
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(
                        fontSize: 11.2,
                        fontWeight: FontWeight.w600,
                        color: AppColors.emerald,
                      ),
                    ),
                  ),
                ],
              ),
            )
          : null,
      trailing: Container(
        width: 26,
        height: 26,
        decoration: BoxDecoration(
          color: AppColors.surfaceSubtle,
          shape: BoxShape.circle,
          border: Border.all(color: AppColors.border),
        ),
        child: const Icon(
          Icons.chevron_right_rounded,
          size: 16,
          color: AppColors.inkMuted,
        ),
      ),
      onTap: () => _openBehaviorCard(card),
    );
  }
}
