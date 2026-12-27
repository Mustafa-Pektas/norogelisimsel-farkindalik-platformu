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
        if (_lastBackPressTime == null || now.difference(_lastBackPressTime!) > const Duration(seconds: 2)) {
          _lastBackPressTime = now;
          ScaffoldMessenger.of(context).showSnackBar(
            SnackBar(
              content: const Row(
                children: [
                  Icon(Icons.info_outline, color: Colors.white, size: 18),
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
              shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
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
                titleSpacing: 12,
                title: Row(
                  children: [
                    ClipRRect(
                      borderRadius: BorderRadius.circular(7),
                      child: Image.asset(
                        'assets/branding/app_mark.png',
                        width: 24,
                        height: 24,
                        fit: BoxFit.cover,
                        errorBuilder: (_, _, _) => const SizedBox.shrink(),
                      ),
                    ),
                    const SizedBox(width: 8),
                    const Flexible(
                      child: Text(
                        'Nörogelişimsel Farkındalık Platformu',
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(
                          fontSize: 14.5,
                          fontWeight: FontWeight.w700,
                          letterSpacing: -0.4,
                        ),
                      ),
                    ),
                  ],
                ),
                actions: [
                  IconButton(
                    key: const ValueKey('home-open-video-archive'),
                    visualDensity: VisualDensity.compact,
                    icon: const Icon(Icons.video_library_outlined, size: 20),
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
                  IconButton(
                    key: const ValueKey('home-server-settings'),
                    visualDensity: VisualDensity.compact,
                    icon: const Icon(Icons.dns_outlined, size: 20),
                    tooltip: 'Sunucu Bağlantı Ayarları',
                    onPressed: () => ServerSettingsDialog.show(context),
                  ),
                  const SizedBox(width: 4),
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
        bottomNavigationBar: Container(
          decoration: const BoxDecoration(
            color: AppColors.surfaceSubtle,
            border: Border(top: BorderSide(color: AppColors.border)),
          ),
          child: NavigationBarTheme(
            data: NavigationBarThemeData(
              labelTextStyle: WidgetStateProperty.resolveWith((states) {
                final isSelected = states.contains(WidgetState.selected);
                return TextStyle(
                  fontSize: 11,
                  fontWeight: isSelected ? FontWeight.w700 : FontWeight.w500,
                  color: isSelected ? AppColors.primaryInk : AppColors.inkMuted,
                  letterSpacing: -0.2,
                );
              }),
            ),
            child: NavigationBar(
              height: 66,
              selectedIndex: _currentTabIndex,
              onDestinationSelected: _selectTab,
              backgroundColor: AppColors.surfaceSubtle,
              indicatorColor: AppColors.primarySoft,
              elevation: 0,
              labelBehavior: NavigationDestinationLabelBehavior.alwaysShow,
              destinations: const [
                NavigationDestination(
                  icon: Icon(Icons.dashboard_outlined, color: AppColors.inkMuted),
                  selectedIcon: Icon(Icons.dashboard_rounded, color: AppColors.primary),
                  label: 'Ana\u00A0Panel',
                ),
                NavigationDestination(
                  icon: Icon(Icons.analytics_outlined, color: AppColors.inkMuted),
                  selectedIcon: Icon(Icons.analytics_rounded, color: AppColors.primary),
                  label: 'Video Analizi',
                ),
                NavigationDestination(
                  icon: Icon(Icons.movie_creation_outlined, color: AppColors.inkMuted),
                  selectedIcon: Icon(Icons.movie_creation_rounded, color: AppColors.primary),
                  label: 'Simülasyon ve Eğitim',
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }

  // 1. SEKME: ANA PANEL (DASHBOARD)
  Widget _buildDashboardTab() {
    const videoReadyCards = {'D01', 'D02'};
    return SingleChildScrollView(
      padding: const EdgeInsets.fromLTRB(16, 16, 16, 24),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const AppHeroBanner(
            eyebrow: '12–36 Ay · D01–D10 Çerçevesi',
            title: 'Erken Gelişim Gözlem & Eğitim',
            subtitle:
                'D01–D10 otonom video davranış analizi, sentetik gözlem videosu üretimi ve etkileşimli eğitim kartları.',
            chips: [
              AppHeroChip(icon: Icons.menu_book_outlined, label: '10 Davranış Kartı'),
              AppHeroChip(icon: Icons.analytics_outlined, label: 'D01–D10 Otonom Analiz'),
              AppHeroChip(icon: Icons.movie_creation_outlined, label: 'Sentetik Video Stüdyosu'),
            ],
          ),
          const SizedBox(height: 12),

          // BİLİMSEL VE ETİK SORUMLULUK REDDİ
          const AppNoticeBanner(
            icon: Icons.shield_outlined,
            text:
                'Bu platform tıbbi tanı koymaz; gelişimsel takip ve bilgilendirme amaçlıdır.',
          ),
          const SizedBox(height: 22),

          // PLATFORM MODLARI VE HIZLI ERİŞİM
          const AppSectionHeader(
            title: 'Temel Çalışma Modları',
            subtitle: 'Analiz veya eğitim/üretim akışına doğrudan geçin.',
          ),

          _buildModeCard(
            title: 'Video Analizi',
            subtitle: 'Gözlem videosunu yükleyin ve otomatik analiz edin.',
            icon: Icons.analytics_outlined,
            accentColor: AppColors.primary,
            accentSoft: AppColors.primarySoft,
            badgeLabel: 'D01–D10 Analiz',
            onTap: () => _selectTab(1),
          ),
          const SizedBox(height: 10),

          _buildModeCard(
            title: 'Simülasyon ve Eğitim Stüdyosu',
            subtitle: 'Gözlem senaryosu ve sentetik video üretin.',
            icon: Icons.movie_creation_outlined,
            accentColor: AppColors.amber,
            accentSoft: AppColors.amberSoft,
            badgeLabel: 'Eğitim & Üretim',
            onTap: () => _selectTab(2),
          ),
          const SizedBox(height: 24),

          // DAVRANIŞ KATALOĞU (D01–D10 — tek birleşik liste yüzeyi, kart kalabalığı yok)
          const AppSectionHeader(
            title: 'Davranış Kataloğu (D01–D10)',
            subtitle: '12–36 ay erken sosyal iletişim referans kartları.',
            badge: AppStatusBadge(
              label: '10 Kart',
              background: AppColors.surfaceMuted,
              foreground: AppColors.inkSecondary,
            ),
          ),

          Card(
            clipBehavior: Clip.antiAlias,
            child: Column(
              children: [
                for (var i = 0; i < BehaviorCards.all.length; i++) ...[
                  if (i > 0) const Divider(height: 1, indent: 68, endIndent: 14),
                  _buildCatalogRow(
                    context,
                    BehaviorCards.all[i],
                    hasVideo: videoReadyCards.contains(BehaviorCards.all[i].id),
                  ),
                ],
              ],
            ),
          ),
          const SizedBox(height: 18),

          // SAĞLIK KURUMLARI BİLGİ LİSTESİ BUTONU
          OutlinedButton.icon(
            style: OutlinedButton.styleFrom(
              minimumSize: const Size(double.infinity, 50),
              backgroundColor: AppColors.surface,
              side: const BorderSide(color: AppColors.borderStrong),
              shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14)),
            ),
            onPressed: () {
              Navigator.push(
                context,
                MaterialPageRoute(builder: (context) => const InstitutionsScreen()),
              );
            },
            icon: const Icon(Icons.local_hospital_outlined, color: AppColors.primary, size: 19),
            label: const Text(
              'Kurum bilgileri',
              style: TextStyle(color: AppColors.ink, fontWeight: FontWeight.w700),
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
      dense: true,
      key: ValueKey('behavior-card:${card.id}'),
      contentPadding: const EdgeInsets.symmetric(horizontal: 14, vertical: 4),
      leading: Container(
        width: 44,
        height: 32,
        alignment: Alignment.center,
        decoration: BoxDecoration(
          color: hasVideo ? AppColors.tealSoft : AppColors.surfaceMuted,
          borderRadius: BorderRadius.circular(8),
          border: Border.all(
            color: hasVideo
                ? AppColors.teal.withValues(alpha: 0.22)
                : AppColors.border,
          ),
        ),
        child: Text(
          card.id,
          style: TextStyle(
            fontWeight: FontWeight.w800,
            color: hasVideo ? AppColors.teal : AppColors.ink,
            fontSize: 12,
            letterSpacing: -0.2,
          ),
        ),
      ),
      title: Text(
        card.title,
        style: const TextStyle(
          fontWeight: FontWeight.w600,
          fontSize: 13.5,
          color: AppColors.ink,
        ),
      ),
      subtitle: hasVideo
          ? const Padding(
              padding: EdgeInsets.only(top: 4),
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
      trailing: const Icon(
        Icons.chevron_right_rounded,
        size: 18,
        color: AppColors.inkMuted,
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

  Widget _buildModeCard({
    required String title,
    required String subtitle,
    required IconData icon,
    required Color accentColor,
    required Color accentSoft,
    required String badgeLabel,
    required VoidCallback onTap,
  }) {
    return Card(
      child: InkWell(
        borderRadius: BorderRadius.circular(16),
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.all(15),
          child: Row(
            children: [
              Container(
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(
                  color: accentSoft,
                  borderRadius: BorderRadius.circular(13),
                ),
                child: Icon(icon, color: accentColor, size: 24),
              ),
              const SizedBox(width: 14),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Wrap(
                      spacing: 8,
                      runSpacing: 4,
                      crossAxisAlignment: WrapCrossAlignment.center,
                      children: [
                        Text(
                          title,
                          style: const TextStyle(
                            fontWeight: FontWeight.w700,
                            fontSize: 14.5,
                            color: AppColors.ink,
                            letterSpacing: -0.2,
                          ),
                        ),
                        AppStatusBadge(
                          label: badgeLabel,
                          background: accentSoft,
                          foreground: accentColor,
                        ),
                      ],
                    ),
                    const SizedBox(height: 4),
                    Text(
                      subtitle,
                      style: const TextStyle(
                        fontSize: 12,
                        color: AppColors.inkMuted,
                        height: 1.35,
                      ),
                    ),
                  ],
                ),
              ),
              const SizedBox(width: 6),
              const Icon(Icons.arrow_forward_ios_rounded, size: 14, color: AppColors.inkMuted),
            ],
          ),
        ),
      ),
    );
  }
}
