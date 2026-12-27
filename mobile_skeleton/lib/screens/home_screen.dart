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
                  Icon(Icons.info_outline, color: Color(0xFFFAF8F4), size: 18),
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
                titleSpacing: 16,
                toolbarHeight: 56,
                title: Row(
                  children: [
                    ClipRRect(
                      borderRadius: BorderRadius.circular(8),
                      child: Image.asset(
                        'assets/branding/app_mark.png',
                        width: 26,
                        height: 26,
                        fit: BoxFit.cover,
                        errorBuilder: (_, _, _) => const SizedBox.shrink(),
                      ),
                    ),
                    const SizedBox(width: 10),
                    const Flexible(
                      child: Text(
                        'Nörogelişimsel Farkındalık Platformu',
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(
                          fontFamily: AppTheme.fontFamily,
                          fontSize: 14,
                          fontWeight: FontWeight.w700,
                          color: AppColors.ink,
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
                    onPressed: () => ServerSettingsDialog.show(context),
                  ),
                  const SizedBox(width: 6),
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
                          color: Color(0xFFFAF8F4),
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
                          color: Color(0xFFFAF8F4),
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
                          color: Color(0xFFFAF8F4),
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

  // 1. SEKME: ANA PANEL — KUTUSUZ EDİTORYAL BAŞLIK + İMZA D01–D10 SPEKTRUMU + NET HİYERARŞİ
  Widget _buildDashboardTab() {
    const videoReadyCards = {'D01', 'D02'};

    return SingleChildScrollView(
      padding: const EdgeInsets.fromLTRB(18, 10, 18, 28),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          // KUTUSUZ EDİTORYAL ÜST BAŞLIK (Doğrudan sıcak kâğıt üzerinde — sıralı giriş)
          EditorialReveal(
            animation: _entranceController,
            interval: const Interval(0.0, 0.55, curve: AppMotion.arrive),
            offsetY: 14,
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Text(
                  '12–36 AY · D01–D10 ÇERÇEVESİ',
                  style: TextStyle(
                    color: AppColors.amber,
                    fontSize: 10.5,
                    fontWeight: FontWeight.w800,
                    letterSpacing: 1.15,
                  ),
                ),
                const SizedBox(height: 6),
                Text(
                  'Erken Gelişim Gözlem & Eğitim',
                  style: AppTheme.display(
                    fontSize: 28,
                    color: AppColors.ink,
                    fontWeight: FontWeight.w600,
                    height: 1.12,
                    letterSpacing: -0.55,
                  ),
                ),
                const SizedBox(height: 8),
                const Wrap(
                  spacing: 6,
                  runSpacing: 4,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    Text(
                      'D01–D10 Otonom Analiz',
                      style: TextStyle(
                        fontSize: 13,
                        fontWeight: FontWeight.w600,
                        color: AppColors.inkSecondary,
                      ),
                    ),
                    Text('·', style: TextStyle(color: AppColors.inkMuted)),
                    Text(
                      'Sentetik gözlem videosu ve referans kartları',
                      style: TextStyle(
                        fontSize: 13,
                        color: AppColors.inkMuted,
                      ),
                    ),
                  ],
                ),
              ],
            ),
          ),
          const SizedBox(height: 16),

          // İMZA BİLEŞEN: 10 DÜĞÜMLÜ DALGA GİBİ YÜKSELEN D01–D10 SPEKTRUM ŞERİDİ
          EditorialReveal(
            animation: _entranceController,
            interval: const Interval(0.08, 0.58, curve: AppMotion.arrive),
            offsetY: 10,
            child: DevelopmentalSpectrumStrip(
              cards: BehaviorCards.all,
              videoReadyIds: videoReadyCards,
              onSelectCard: _openBehaviorCard,
              entranceProgress: _entranceController,
            ),
          ),
          const SizedBox(height: 22),

          // BİRİNCİL & İKİNCİL ÇALIŞMA MODLARI (Koreografili giriş)
          EditorialReveal(
            animation: _entranceController,
            interval: const Interval(0.18, 0.78, curve: AppMotion.arrive),
            offsetY: 18,
            child: Column(
              children: [
                TactileScaleTap(
                  borderRadius: BorderRadius.circular(20),
                  onTap: () => _selectTab(1),
                  child: Ink(
                    decoration: BoxDecoration(
                      color: AppColors.forestDeep,
                      borderRadius: BorderRadius.circular(20),
                    ),
                    child: Padding(
                      padding: const EdgeInsets.fromLTRB(20, 18, 18, 18),
                      child: Row(
                        crossAxisAlignment: CrossAxisAlignment.center,
                        children: [
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                const Text(
                                  'D01–D10 Analiz',
                                  style: TextStyle(
                                    fontSize: 11,
                                    fontWeight: FontWeight.w700,
                                    color: AppColors.amberGlow,
                                    letterSpacing: 0.4,
                                  ),
                                ),
                                const SizedBox(height: 4),
                                const Text(
                                  'Video Analizi',
                                  style: TextStyle(
                                    fontSize: 18.5,
                                    fontWeight: FontWeight.w700,
                                    color: Color(0xFFFAF8F4),
                                    letterSpacing: -0.3,
                                  ),
                                ),
                                const SizedBox(height: 4),
                                Text(
                                  'Gözlem videosunu yükleyin ve otomatik analiz edin.',
                                  style: TextStyle(
                                    fontSize: 12.8,
                                    color: const Color(0xFFFAF8F4).withValues(alpha: 0.78),
                                    height: 1.4,
                                  ),
                                ),
                              ],
                            ),
                          ),
                          const SizedBox(width: 14),
                          Container(
                            width: 42,
                            height: 42,
                            decoration: const BoxDecoration(
                              color: Color(0xFFFAF8F4),
                              shape: BoxShape.circle,
                            ),
                            child: const Icon(
                              Icons.arrow_forward_rounded,
                              size: 20,
                              color: AppColors.forestDeep,
                            ),
                          ),
                        ],
                      ),
                    ),
                  ),
                ),
                const SizedBox(height: 10),
                TactileScaleTap(
                  borderRadius: BorderRadius.circular(18),
                  onTap: () => _selectTab(2),
                  child: Ink(
                    decoration: BoxDecoration(
                      color: AppColors.surface,
                      borderRadius: BorderRadius.circular(18),
                      border: Border.all(color: AppColors.border),
                    ),
                    child: Padding(
                      padding: const EdgeInsets.fromLTRB(18, 16, 16, 16),
                      child: Row(
                        children: [
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                const Text(
                                  'Eğitim & Üretim',
                                  style: TextStyle(
                                    fontSize: 11,
                                    fontWeight: FontWeight.w700,
                                    color: AppColors.amber,
                                    letterSpacing: 0.3,
                                  ),
                                ),
                                const SizedBox(height: 3),
                                const Text(
                                  'Simülasyon ve Eğitim Stüdyosu',
                                  style: TextStyle(
                                    fontSize: 15.5,
                                    fontWeight: FontWeight.w700,
                                    color: AppColors.ink,
                                    letterSpacing: -0.25,
                                  ),
                                ),
                                const SizedBox(height: 3),
                                const Text(
                                  'Gözlem senaryosu ve sentetik video üretin.',
                                  style: TextStyle(
                                    fontSize: 12.5,
                                    color: AppColors.inkMuted,
                                    height: 1.38,
                                  ),
                                ),
                              ],
                            ),
                          ),
                          const SizedBox(width: 12),
                          const Icon(
                            Icons.arrow_forward_rounded,
                            size: 19,
                            color: AppColors.inkSecondary,
                          ),
                        ],
                      ),
                    ),
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(height: 30),

          // DAVRANIŞ KATALOĞU (D01–D10) — YALIN İSVİÇRE-EDİTORYAL İNDEKS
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
                ),
                Container(
                  decoration: BoxDecoration(
                    color: AppColors.surface,
                    borderRadius: BorderRadius.circular(18),
                    border: Border.all(color: AppColors.border),
                  ),
                  clipBehavior: Clip.antiAlias,
                  child: Material(
                    color: Colors.transparent,
                    child: Column(
                      children: [
                        for (var i = 0; i < BehaviorCards.all.length; i++) ...[
                          if (i > 0)
                            const Divider(height: 1, indent: 64, endIndent: 16),
                          _buildCatalogRow(
                            context,
                            BehaviorCards.all[i],
                            hasVideo:
                                videoReadyCards.contains(BehaviorCards.all[i].id),
                          ),
                        ],
                      ],
                    ),
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(height: 22),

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
              color: AppColors.forestDeep,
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

          // SAKİN ETİK SORUMLULUK NOTU (Kutu/uyarı kalabalığı olmadan alt dipnot)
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
        horizontal: 16,
        vertical: hasVideo ? 6 : 3,
      ),
      leading: Hero(
        tag: 'behavior-id-${card.id}',
        child: Material(
          color: Colors.transparent,
          child: SizedBox(
            width: 36,
            child: Text(
              card.id,
              style: TextStyle(
                fontFamily: AppTheme.displayFont,
                fontWeight: FontWeight.w600,
                fontFeatures: const [FontFeature.tabularFigures()],
                color: hasVideo ? AppColors.forestDeep : AppColors.inkMuted,
                fontSize: 15,
                letterSpacing: -0.2,
              ),
            ),
          ),
        ),
      ),
      title: Text(
        card.title,
        style: TextStyle(
          fontWeight: hasVideo ? FontWeight.w700 : FontWeight.w600,
          fontSize: 13.8,
          color: AppColors.ink,
          letterSpacing: -0.15,
        ),
      ),
      subtitle: hasVideo
          ? const Padding(
              padding: EdgeInsets.only(top: 2),
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Icon(
                    Icons.circle,
                    size: 7,
                    color: AppColors.emerald,
                  ),
                  SizedBox(width: 5),
                  Flexible(
                    child: Text(
                      'Videolu örnek hazır',
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(
                        fontSize: 11.5,
                        fontWeight: FontWeight.w600,
                        color: AppColors.emerald,
                      ),
                    ),
                  ),
                ],
              ),
            )
          : null,
      trailing: const Icon(
        Icons.chevron_right_rounded,
        size: 18,
        color: AppColors.inkMuted,
      ),
      onTap: () => _openBehaviorCard(card),
    );
  }
}
