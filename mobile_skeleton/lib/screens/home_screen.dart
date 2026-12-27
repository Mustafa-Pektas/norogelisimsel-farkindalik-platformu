import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import '../models/behavior_cards.dart';
import '../theme/app_theme.dart';
import '../widgets/app_ui_kit.dart';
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
  });

  final SyntheticVideoStudioScreen studio;
  final bool? showDeveloperTools;

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  int _currentTabIndex = 0;
  final Set<int> _visitedTabs = {0};
  DateTime? _lastBackPressTime;
  final _videoTabVisibility = ValueNotifier<bool>(false);

  void _selectTab(int index) {
    _videoTabVisibility.value = index == 1;
    setState(() {
      _currentTabIndex = index;
      _visitedTabs.add(index);
    });
  }

  @override
  void dispose() {
    _videoTabVisibility.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final screenWidth = MediaQuery.sizeOf(context).width;
    final dockHorizontalMargin = screenWidth < 360 ? 10.0 : 16.0;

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
                  Icon(Icons.info_outline, color: Color(0xFFFAF7F0), size: 18),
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
                borderRadius: BorderRadius.circular(14),
              ),
              backgroundColor: AppColors.forestDeep,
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
                toolbarHeight: 62,
                title: Row(
                  children: [
                    Container(
                      decoration: BoxDecoration(
                        borderRadius: BorderRadius.circular(10),
                        boxShadow: [
                          BoxShadow(
                            color: AppColors.forestDeep.withValues(alpha: 0.14),
                            blurRadius: 8,
                            offset: const Offset(0, 2),
                          ),
                        ],
                      ),
                      child: ClipRRect(
                        borderRadius: BorderRadius.circular(10),
                        child: Image.asset(
                          'assets/branding/app_mark.png',
                          width: 30,
                          height: 30,
                          fit: BoxFit.cover,
                          errorBuilder: (_, _, _) => const SizedBox.shrink(),
                        ),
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
                          fontSize: 14.2,
                          fontWeight: FontWeight.w700,
                          color: AppColors.ink,
                          letterSpacing: -0.35,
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
                  const SizedBox(width: 10),
                ],
              )
            : null,
        body: IndexedStack(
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
        bottomNavigationBar: SafeArea(
          top: false,
          child: Padding(
            padding: EdgeInsets.fromLTRB(
              dockHorizontalMargin,
              4,
              dockHorizontalMargin,
              10,
            ),
            child: Container(
              decoration: BoxDecoration(
                color: AppColors.forestDeep,
                borderRadius: BorderRadius.circular(28),
                border: Border.all(
                  color: Colors.white.withValues(alpha: 0.08),
                ),
                boxShadow: AppShadows.dock,
              ),
              child: ClipRRect(
                borderRadius: BorderRadius.circular(28),
                child: NavigationBarTheme(
                  data: NavigationBarThemeData(
                    indicatorShape: RoundedRectangleBorder(
                      borderRadius: BorderRadius.circular(20),
                    ),
                    labelTextStyle: WidgetStateProperty.resolveWith((states) {
                      final isSelected = states.contains(WidgetState.selected);
                      return TextStyle(
                        fontFamily: AppTheme.fontFamily,
                        fontSize: screenWidth < 360 ? 10 : 11,
                        fontWeight: isSelected ? FontWeight.w700 : FontWeight.w500,
                        color: isSelected
                            ? const Color(0xFFFAF7F0)
                            : const Color(0xFF9CB2A7),
                        letterSpacing: -0.2,
                      );
                    }),
                  ),
                  child: NavigationBar(
                    height: 68,
                    selectedIndex: _currentTabIndex,
                    onDestinationSelected: _selectTab,
                    backgroundColor: AppColors.forestDeep,
                    surfaceTintColor: Colors.transparent,
                    indicatorColor: const Color(0xFF255342),
                    elevation: 0,
                    labelBehavior: NavigationDestinationLabelBehavior.alwaysShow,
                    destinations: const [
                      NavigationDestination(
                        icon: Icon(
                          Icons.grid_view_outlined,
                          color: Color(0xFF9CB2A7),
                        ),
                        selectedIcon: Icon(
                          Icons.grid_view_rounded,
                          color: AppColors.amberGlow,
                        ),
                        label: 'Ana\u00A0Panel',
                      ),
                      NavigationDestination(
                        icon: Icon(
                          Icons.insights_outlined,
                          color: Color(0xFF9CB2A7),
                        ),
                        selectedIcon: Icon(
                          Icons.insights_rounded,
                          color: AppColors.amberGlow,
                        ),
                        label: 'Video Analizi',
                      ),
                      NavigationDestination(
                        icon: Icon(
                          Icons.movie_creation_outlined,
                          color: Color(0xFF9CB2A7),
                        ),
                        selectedIcon: Icon(
                          Icons.movie_creation_rounded,
                          color: AppColors.amberGlow,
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

  // 1. SEKME: ANA PANEL (BOTANİK EDİTORYAL + BENTO MİMARİSİ)
  Widget _buildDashboardTab() {
    const videoReadyCards = {'D01', 'D02'};
    final featuredCards = BehaviorCards.all
        .where((c) => videoReadyCards.contains(c.id))
        .toList();
    final standardCards = BehaviorCards.all
        .where((c) => !videoReadyCards.contains(c.id))
        .toList();

    return SingleChildScrollView(
      padding: const EdgeInsets.fromLTRB(16, 8, 16, 26),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          AppHeroBanner(
            eyebrow: '12–36 Ay · D01–D10 Çerçevesi',
            title: 'Erken Gelişim Gözlem & Eğitim',
            subtitle:
                'D01–D10 otonom video davranış analizi, sentetik gözlem videosu üretimi ve etkileşimli eğitim kartları.',
            chips: const [
              AppHeroChip(
                icon: Icons.menu_book_outlined,
                label: '10 Davranış Kartı',
              ),
              AppHeroChip(
                icon: Icons.analytics_outlined,
                label: 'D01–D10 Otonom Analiz',
              ),
              AppHeroChip(
                icon: Icons.movie_creation_outlined,
                label: 'Sentetik Video Stüdyosu',
              ),
            ],
            action: InkWell(
              borderRadius: BorderRadius.circular(24),
              onTap: () => _selectTab(1),
              child: Container(
                padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
                decoration: BoxDecoration(
                  color: const Color(0xFFFAF7F0),
                  borderRadius: BorderRadius.circular(24),
                ),
                child: const Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Icon(
                      Icons.play_arrow_rounded,
                      size: 18,
                      color: AppColors.forestDeep,
                    ),
                    SizedBox(width: 6),
                    Flexible(
                      child: Text(
                        'Hemen Analize Başla',
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(
                          color: AppColors.forestDeep,
                          fontSize: 13,
                          fontWeight: FontWeight.w800,
                          letterSpacing: -0.15,
                        ),
                      ),
                    ),
                    SizedBox(width: 4),
                    Icon(
                      Icons.arrow_forward_rounded,
                      size: 15,
                      color: AppColors.forestDeep,
                    ),
                  ],
                ),
              ),
            ),
          ),
          const SizedBox(height: 12),

          // BİLİMSEL VE ETİK SORUMLULUK REDDİ
          const AppNoticeBanner(
            icon: Icons.shield_outlined,
            text:
                'Bu platform tıbbi tanı koymaz; gelişimsel takip ve bilgilendirme amaçlıdır.',
          ),
          const SizedBox(height: 24),

          // PLATFORM MODLARI — 2 SÜTUNLU DOKUNSAL BENTO VİTRİNİ
          const AppSectionHeader(
            title: 'Temel Çalışma Modları',
            subtitle: 'Analiz veya eğitim/üretim akışına doğrudan geçin.',
          ),

          LayoutBuilder(
            builder: (context, constraints) {
              final sideBySide = constraints.maxWidth >= 340;
              final analysisTile = _buildBentoModeTile(
                title: 'Video Analizi',
                subtitle: 'Gözlem videosunu yükleyin ve otomatik analiz edin.',
                badgeLabel: 'D01–D10 Analiz',
                icon: Icons.insights_rounded,
                artStyle: 0,
                background: AppColors.surface,
                gradientEnd: const Color(0xFFF6FAF7),
                borderColor: const Color(0xFFDCE7E0),
                accentColor: AppColors.forestDeep,
                accentSoft: AppColors.primarySoft,
                onTap: () => _selectTab(1),
              );
              final studioTile = _buildBentoModeTile(
                title: 'Simülasyon ve Eğitim Stüdyosu',
                subtitle: 'Gözlem senaryosu ve sentetik video üretin.',
                badgeLabel: 'Eğitim & Üretim',
                icon: Icons.movie_creation_rounded,
                artStyle: 1,
                background: const Color(0xFFFDF6EE),
                gradientEnd: const Color(0xFFF7E9D9),
                borderColor: const Color(0xFFECD6BE),
                accentColor: AppColors.amber,
                accentSoft: const Color(0xFFF6E2CC),
                onTap: () => _selectTab(2),
              );

              if (!sideBySide) {
                return Column(
                  children: [
                    analysisTile,
                    const SizedBox(height: 12),
                    studioTile,
                  ],
                );
              }
              return IntrinsicHeight(
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Expanded(child: analysisTile),
                    const SizedBox(width: 12),
                    Expanded(child: studioTile),
                  ],
                ),
              );
            },
          ),
          const SizedBox(height: 26),

          // DAVRANIŞ KATALOĞU (D01–D10)
          const AppSectionHeader(
            title: 'Davranış Kataloğu (D01–D10)',
            subtitle: '12–36 ay erken sosyal iletişim referans kartları.',
            badge: AppStatusBadge(
              label: '10 Kart',
              background: AppColors.surfaceMuted,
              foreground: AppColors.inkSecondary,
            ),
          ),

          // Öne çıkan videolu kartlar (D01, D02)
          for (final card in featuredCards) ...[
            Container(
              margin: const EdgeInsets.only(bottom: 10),
              decoration: BoxDecoration(
                gradient: const LinearGradient(
                  begin: Alignment.topLeft,
                  end: Alignment.bottomRight,
                  colors: [Color(0xFFFFFFFF), Color(0xFFEDF5F0)],
                ),
                borderRadius: BorderRadius.circular(18),
                border: Border.all(color: const Color(0xFFCFE0D5)),
                boxShadow: AppShadows.card,
              ),
              clipBehavior: Clip.antiAlias,
              child: Material(
                color: Colors.transparent,
                child: _buildCatalogRow(context, card, hasVideo: true),
              ),
            ),
          ],

          // Diğer referans kartları (D03–D10) — yükseltilmiş editoryal kart destesi
          Container(
            decoration: BoxDecoration(
              color: AppColors.surface,
              borderRadius: BorderRadius.circular(20),
              border: Border.all(color: AppColors.border),
              boxShadow: AppShadows.card,
            ),
            clipBehavior: Clip.antiAlias,
            child: Material(
              color: Colors.transparent,
              child: Column(
                children: [
                  for (var i = 0; i < standardCards.length; i++) ...[
                    if (i > 0) const Divider(height: 1, indent: 72, endIndent: 16),
                    _buildCatalogRow(context, standardCards[i], hasVideo: false),
                  ],
                ],
              ),
            ),
          ),
          const SizedBox(height: 20),

          // SAĞLIK KURUMLARI BİLGİ LİSTESİ BUTONU
          Container(
            decoration: BoxDecoration(
              borderRadius: BorderRadius.circular(18),
              boxShadow: AppShadows.card,
            ),
            child: OutlinedButton.icon(
              style: OutlinedButton.styleFrom(
                minimumSize: const Size(double.infinity, 56),
                backgroundColor: AppColors.surface,
                side: const BorderSide(color: AppColors.borderStrong),
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(18),
                ),
              ),
              onPressed: () {
                Navigator.push(
                  context,
                  MaterialPageRoute(
                    builder: (context) => const InstitutionsScreen(),
                  ),
                );
              },
              icon: Container(
                width: 32,
                height: 32,
                decoration: const BoxDecoration(
                  color: AppColors.primarySoft,
                  shape: BoxShape.circle,
                ),
                child: const Icon(
                  Icons.local_hospital_outlined,
                  color: AppColors.forestDeep,
                  size: 18,
                ),
              ),
              label: const Text(
                'Kurum bilgileri',
                style: TextStyle(
                  color: AppColors.ink,
                  fontWeight: FontWeight.w700,
                  fontSize: 14.5,
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildBentoModeTile({
    required String title,
    required String subtitle,
    required String badgeLabel,
    required IconData icon,
    required int artStyle,
    required Color background,
    required Color gradientEnd,
    required Color borderColor,
    required Color accentColor,
    required Color accentSoft,
    required VoidCallback onTap,
  }) {
    return Container(
      decoration: BoxDecoration(
        gradient: LinearGradient(
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
          colors: [background, gradientEnd],
        ),
        borderRadius: BorderRadius.circular(22),
        border: Border.all(color: borderColor),
        boxShadow: AppShadows.card,
      ),
      clipBehavior: Clip.antiAlias,
      child: Material(
        color: Colors.transparent,
        child: InkWell(
          onTap: onTap,
          child: Stack(
            children: [
              Positioned.fill(
                child: IgnorePointer(
                  child: CustomPaint(
                    painter: BentoCornerArtPainter(
                      color: accentColor,
                      style: artStyle,
                    ),
                  ),
                ),
              ),
              Padding(
                padding: const EdgeInsets.fromLTRB(16, 16, 16, 15),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  mainAxisAlignment: MainAxisAlignment.spaceBetween,
                  children: [
                    Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Row(
                          mainAxisAlignment: MainAxisAlignment.spaceBetween,
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Container(
                              width: 44,
                              height: 44,
                              decoration: BoxDecoration(
                                color: accentColor,
                                borderRadius: BorderRadius.circular(14),
                                boxShadow: [
                                  BoxShadow(
                                    color: accentColor.withValues(alpha: 0.24),
                                    blurRadius: 10,
                                    offset: const Offset(0, 4),
                                  ),
                                ],
                              ),
                              child: Icon(
                                icon,
                                color: const Color(0xFFFAF7F0),
                                size: 22,
                              ),
                            ),
                            Container(
                              width: 30,
                              height: 30,
                              decoration: BoxDecoration(
                                color: accentSoft,
                                shape: BoxShape.circle,
                              ),
                              child: Icon(
                                Icons.arrow_outward_rounded,
                                size: 15,
                                color: accentColor,
                              ),
                            ),
                          ],
                        ),
                        const SizedBox(height: 14),
                        Text(
                          badgeLabel,
                          style: TextStyle(
                            fontSize: 11,
                            fontWeight: FontWeight.w700,
                            color: accentColor,
                            letterSpacing: 0.1,
                          ),
                        ),
                        const SizedBox(height: 4),
                        Text(
                          title,
                          style: const TextStyle(
                            fontWeight: FontWeight.w800,
                            fontSize: 15,
                            color: AppColors.ink,
                            letterSpacing: -0.3,
                            height: 1.2,
                          ),
                        ),
                        const SizedBox(height: 6),
                        Text(
                          subtitle,
                          style: const TextStyle(
                            fontSize: 12,
                            color: AppColors.inkSecondary,
                            height: 1.38,
                          ),
                        ),
                      ],
                    ),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }

  (Color bg, Color fg) _cardDomainColors(String id, bool hasVideo) {
    if (hasVideo) {
      return (AppColors.forestDeep, const Color(0xFFFAF7F0));
    }
    if (id == 'D03' || id == 'D05') {
      return (AppColors.tealSoft, AppColors.teal);
    }
    if (id == 'D04' || id == 'D07') {
      return (AppColors.amberSoft, AppColors.amber);
    }
    return (AppColors.surfaceMuted, AppColors.inkSecondary);
  }

  Widget _buildCatalogRow(
    BuildContext context,
    BehaviorCard card, {
    required bool hasVideo,
  }) {
    final (badgeBg, badgeFg) = _cardDomainColors(card.id, hasVideo);
    return ListTile(
      dense: !hasVideo,
      key: ValueKey('behavior-card:${card.id}'),
      contentPadding: EdgeInsets.symmetric(
        horizontal: 14,
        vertical: hasVideo ? 8 : 5,
      ),
      leading: Container(
        width: 44,
        height: 40,
        alignment: Alignment.center,
        decoration: BoxDecoration(
          color: badgeBg,
          borderRadius: BorderRadius.circular(12),
        ),
        child: Text(
          card.id,
          style: TextStyle(
            fontFamily: AppTheme.displayFont,
            color: badgeFg,
            fontSize: 13.5,
            letterSpacing: -0.2,
          ),
        ),
      ),
      title: Text(
        card.title,
        style: TextStyle(
          fontWeight: hasVideo ? FontWeight.w700 : FontWeight.w600,
          fontSize: hasVideo ? 14 : 13.5,
          color: AppColors.ink,
          letterSpacing: -0.15,
        ),
      ),
      subtitle: hasVideo
          ? const Padding(
              padding: EdgeInsets.only(top: 5),
              child: Align(
                alignment: Alignment.centerLeft,
                child: AppStatusBadge(
                  label: 'Videolu örnek hazır',
                  background: AppColors.emeraldSoft,
                  foreground: AppColors.emerald,
                  icon: Icons.play_arrow_rounded,
                ),
              ),
            )
          : null,
      trailing: Container(
        width: 28,
        height: 28,
        decoration: BoxDecoration(
          color: hasVideo ? Colors.white : AppColors.surfaceSubtle,
          shape: BoxShape.circle,
          border: Border.all(color: AppColors.border),
        ),
        child: Icon(
          Icons.chevron_right_rounded,
          size: 16,
          color: hasVideo ? AppColors.forestDeep : AppColors.inkMuted,
        ),
      ),
      onTap: () => Navigator.of(context).push(
        MaterialPageRoute<void>(
          builder: (_) => OntologyDetailScreen(
            card: card,
            showDeveloperTools: widget.showDeveloperTools,
          ),
        ),
      ),
    );
  }
}
