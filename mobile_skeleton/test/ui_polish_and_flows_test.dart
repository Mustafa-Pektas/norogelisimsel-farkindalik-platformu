import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:neuro_awareness_app/main.dart';
import 'package:neuro_awareness_app/models/models.dart';
import 'package:neuro_awareness_app/screens/institutions_screen.dart';
import 'package:neuro_awareness_app/screens/ontology_detail_screen.dart';
import 'package:neuro_awareness_app/screens/synthetic_video_studio_screen.dart';
import 'package:neuro_awareness_app/screens/video_analysis_screen.dart';
import 'package:neuro_awareness_app/services/server_api_service.dart';
import 'package:neuro_awareness_app/theme/app_theme.dart';
import 'package:neuro_awareness_app/widgets/expandable_finding_card.dart';
import 'package:neuro_awareness_app/widgets/server_settings_dialog.dart';

void main() {
  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
  });

  testWidgets('Ana Panel güncel D01–D10 metinlerini gösterir ve eski D01 GPU / Klinik senaryo metinlerini taşımaz', (tester) async {
    await tester.pumpWidget(const NeuroAwarenessApp());
    await tester.pumpAndSettle();

    expect(find.text('D01–D10 Otonom Analiz'), findsOneWidget);
    expect(find.text('D01–D10 Analiz'), findsOneWidget);
    expect(find.text('Gözlem senaryosu ve sentetik video üretin.'), findsOneWidget);
    expect(find.text('D01 GPU'), findsNothing);
    expect(find.text('D01 GPU Analizi'), findsNothing);
    expect(find.textContaining('Klinik senaryo'), findsNothing);
    expect(find.byKey(const ValueKey('home-open-video-archive')), findsOneWidget);
    expect(find.byKey(const ValueKey('home-server-settings')), findsOneWidget);
    expect(find.byTooltip('Gemini API Anahtarı'), findsNothing);

    await tester.tap(find.byKey(const ValueKey('home-server-settings')));
    await tester.pumpAndSettle();
    expect(find.text('Sunucu Bağlantı Ayarları'), findsOneWidget);
    expect(find.text('Ekip Erişim Anahtarı (opsiyonel)'), findsOneWidget);
    await tester.tap(find.text('Kapat'));
    await tester.pumpAndSettle();
  });

  for (final viewport in [
    const Size(320, 640),
    const Size(390, 844),
    const Size(430, 932),
  ]) {
    testWidgets('Dar/standart/geniş ekranda (${viewport.width.toInt()}px) Ana Panel, Detay, Kurum ve Stüdyo taşma olmadan çizilir', (tester) async {
      tester.view.physicalSize = viewport;
      tester.view.devicePixelRatio = 1.0;
      addTearDown(() {
        tester.view.resetPhysicalSize();
        tester.view.resetDevicePixelRatio();
      });

      await tester.pumpWidget(const NeuroAwarenessApp());
      await tester.pumpAndSettle();

      // D01 detay ekranına geçiş ve geri dönüş
      final d01Tile = find.byKey(const ValueKey('behavior-card:D01'));
      await tester.ensureVisible(d01Tile);
      await tester.tap(d01Tile);
      await tester.pumpAndSettle();
      expect(find.byType(OntologyDetailScreen), findsOneWidget);
      expect(find.byKey(const ValueKey('behavior-purpose')), findsOneWidget);
      expect(find.byKey(const ValueKey('behavior-preparation')), findsOneWidget);
      expect(find.byKey(const ValueKey('behavior-instruction')), findsOneWidget);
      await tester.pageBack();
      await tester.pumpAndSettle();

      // Kurum bilgileri ekranına geçiş ve geri dönüş
      final instBtn = find.widgetWithText(OutlinedButton, 'Kurum bilgileri');
      await tester.ensureVisible(instBtn);
      await tester.tap(instBtn);
      await tester.pumpAndSettle();
      expect(find.byType(InstitutionsScreen), findsOneWidget);
      expect(find.text('Referans Sağlık Kurumları'), findsOneWidget);
      expect(find.text('Ankara'), findsNWidgets(2));
      await tester.pageBack();
      await tester.pumpAndSettle();

      // Simülasyon ve Eğitim sekmesi
      await tester.tap(find.text('Simülasyon ve Eğitim'));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('studio-guided-video')), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  }

  testWidgets('ExpandableFindingCard tüm farkındalık seviyelerini çizer, açılır ve oynatma geri çağrısını tetikler', (tester) async {
    var played = false;
    final items = [
      BehaviorFinding(
        code: 'D01',
        name: 'İsme Tepki Verme',
        detected: false,
        latencySec: null,
        startSeconds: 12.0,
        endSeconds: 22.0,
        evidenceTimeframe: '00:12 – 00:22',
        level: AwarenessLevel.red,
        explanation: 'Seslenmeyi izleyen pencerede baş yönelimi gözlenmedi.',
        metrics: const {'peak_yaw_delta_deg': 4.2},
      ),
      BehaviorFinding(
        code: 'D02',
        name: 'İşaret Edilen Hedefe Yönelme',
        detected: true,
        latencySec: 1.4,
        startSeconds: 30.0,
        endSeconds: 36.0,
        evidenceTimeframe: '00:30 – 00:36',
        level: AwarenessLevel.green,
        explanation: 'İşaret doğrultusuna bakış yönelimi gözlendi.',
      ),
      BehaviorFinding(
        code: 'D04',
        name: 'Hayali Oyun',
        detected: false,
        latencySec: null,
        startSeconds: 45.0,
        endSeconds: 55.0,
        evidenceTimeframe: '00:45 – 00:55',
        level: AwarenessLevel.yellow,
        explanation: 'Kısmi etkileşim gözlendi; sonuç belirsiz.',
      ),
      BehaviorFinding(
        code: 'D08',
        name: 'Sözel Yönerge',
        detected: false,
        latencySec: null,
        startSeconds: null,
        endSeconds: null,
        evidenceTimeframe: 'Zaman bilgisi yok',
        level: AwarenessLevel.inconclusive,
        explanation: 'Yeterli gözlem koşulu oluşmadığı için değerlendirilemedi.',
      ),
    ];

    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.light,
        home: Scaffold(
          body: ListView(
            padding: const EdgeInsets.all(16),
            children: [
              ExpandableFindingCard(
                finding: items[0],
                onPlayEvidence: () => played = true,
              ),
              ExpandableFindingCard(finding: items[1]),
              ExpandableFindingCard(finding: items[2]),
              ExpandableFindingCard(finding: items[3]),
            ],
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();

    // Kırmızı kartı aç ve Oynat düğmesine bas
    await tester.tap(find.text('İsme Tepki Verme'));
    await tester.pumpAndSettle();
    expect(find.textContaining('baş yönelimi gözlenmedi'), findsOneWidget);
    await tester.tap(find.textContaining('Oynat (00:12)'));
    await tester.pumpAndSettle();
    expect(played, isTrue);
  });

  testWidgets('ServerSettingsDialog stüdyo modunda erişim anahtarı ve güncel kol adlarını gösterir', (tester) async {
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: Builder(
            builder: (ctx) => ElevatedButton(
              onPressed: () => ServerSettingsDialog.show(ctx, showArmSelector: true),
              child: const Text('Ayarları Aç'),
            ),
          ),
        ),
      ),
    );
    await tester.tap(find.text('Ayarları Aç'));
    await tester.pumpAndSettle();

    expect(find.text('Sunucu Bağlantı Ayarları'), findsOneWidget);
    expect(find.text('Ekip Erişim Anahtarı (opsiyonel)'), findsOneWidget);
    expect(find.text('Kol D: JSON RAG (Yapısal)'), findsOneWidget);
    expect(find.textContaining('Klinik'), findsNothing);
    expect(find.text('Örnek yerel adres'), findsNothing);
    await tester.tap(find.text('Kapat'));
    await tester.pumpAndSettle();
  });

  testWidgets('Release modunda (showDeveloperTools=false) geliştirici ve deney araçları gizlenir', (tester) async {
    await tester.pumpWidget(
      const MaterialApp(
        home: SyntheticVideoStudioScreen(showDeveloperTools: false),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('open-catalog-scenario')), findsOneWidget);
    expect(find.byKey(const ValueKey('open-d01-name-turning-playback')), findsOneWidget);
    expect(find.byKey(const ValueKey('open-d02-pointing-playback')), findsOneWidget);
    expect(find.byKey(const ValueKey('studio-guided-video')), findsOneWidget);
    expect(find.byKey(const ValueKey('studio-generate-scenario')), findsOneWidget);
    expect(find.byKey(const ValueKey('studio-appbar-server-settings')), findsOneWidget);
    expect(find.byKey(const ValueKey('open-scenario-content')), findsNothing);
    expect(find.byKey(const ValueKey('scenario-request-validate')), findsNothing);
    expect(find.byKey(const ValueKey('studio-open-video-archive')), findsNothing);
    expect(find.text('Aşamalı çalışmaya devam et'), findsNothing);
    expect(find.textContaining('aktif fal.ai planını açın'), findsNothing);
    expect(find.byKey(const ValueKey('open-codex-rag-en8-plan')), findsNothing);
    expect(find.textContaining('Codex tarafından yazıldı'), findsNothing);
    expect(find.byKey(const ValueKey('open-d01-playback')), findsNothing);
    expect(find.byKey(const ValueKey('open-clip-production-plan')), findsNothing);
    expect(find.byKey(const ValueKey('open-scenario-graph')), findsNothing);
    expect(find.byKey(const ValueKey('studio-advanced-research-card')), findsNothing);

    await tester.pumpWidget(
      const MaterialApp(
        home: VideoAnalysisScreen(showDeveloperTools: false),
      ),
    );
    await tester.pump();
    expect(find.byKey(const ValueKey('open-d01-pilot-analysis')), findsNothing);
    expect(find.textContaining('Geliştirici Aracı'), findsNothing);
  });

  testWidgets('NeuroAwarenessApp varsayılan uygulama açılışında (kShowDeveloperToolsOnLaunch=false) tüm sekmelerde geliştirici araçlarını gizler', (tester) async {
    expect(kShowDeveloperToolsOnLaunch, isFalse);
    await tester.pumpWidget(
      const NeuroAwarenessApp(showDeveloperTools: kShowDeveloperToolsOnLaunch),
    );
    await tester.pumpAndSettle();

    // D01 kart detayında ekip/debug kutusu gizli
    final d01Tile = find.byKey(const ValueKey('behavior-card:D01'));
    await tester.ensureVisible(d01Tile);
    await tester.tap(d01Tile);
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('behavior-team-details:D01')), findsNothing);
    await tester.pageBack();
    await tester.pumpAndSettle();

    // Simülasyon ve Eğitim sekmesinde eski araştırma/Codex/Admin araçları gizli
    await tester.tap(find.text('Simülasyon ve Eğitim'));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('open-codex-rag-en8-plan')), findsNothing);
    expect(find.byKey(const ValueKey('studio-advanced-research-card')), findsNothing);
    expect(find.byKey(const ValueKey('open-scenario-content')), findsNothing);
    expect(find.byKey(const ValueKey('scenario-request-validate')), findsNothing);
    expect(find.byTooltip('Sunucu ham cevabını kopyala'), findsNothing);
    expect(find.byKey(const ValueKey('studio-guided-video')), findsOneWidget);
  });

  testWidgets('ServerSettingsDialog HTTPS olmayan uzak adresi Kaydet sırasında yakalayıp diyalog içinde uyarır', (tester) async {
    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.light,
        home: Scaffold(
          body: Builder(
            builder: (ctx) => ElevatedButton(
              onPressed: () => ServerSettingsDialog.show(ctx),
              child: const Text('Ayarları Aç'),
            ),
          ),
        ),
      ),
    );
    await tester.tap(find.text('Ayarları Aç'));
    await tester.pumpAndSettle();

    await tester.enterText(find.byType(TextField).first, 'http://uzak-sunucu.ornek.com');
    await tester.tap(find.text('Kaydet'));
    await tester.pumpAndSettle();

    expect(tester.takeException(), isNull);
    expect(find.text('Sunucu Bağlantı Ayarları'), findsOneWidget);
    expect(find.textContaining('HTTPS'), findsWidgets);
    await tester.tap(find.text('Kapat'));
    await tester.pumpAndSettle();
  });

  testWidgets('K4: ServerSettingsDialog sunucu adresi değişince eski erişim anahtarını yeni adrese taşımaz', (tester) async {
    SharedPreferences.setMockInitialValues(<String, Object>{
      'custom_server_base_url': 'https://eski-sunucu.ornek.com',
      'custom_server_access_key': 'eski-gizli-anahtar-1234567890123456',
    });
    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.light,
        home: Scaffold(
          body: Builder(
            builder: (ctx) => ElevatedButton(
              onPressed: () => ServerSettingsDialog.show(ctx),
              child: const Text('Ayarları Aç'),
            ),
          ),
        ),
      ),
    );
    await tester.tap(find.text('Ayarları Aç'));
    await tester.pumpAndSettle();

    // Eski anahtar başlangıçta yüklüdür; farklı bir HTTPS adresine geçildiğinde otomatik temizlenmelidir.
    expect(
      tester.widget<TextField>(find.byType(TextField).last).controller?.text,
      'eski-gizli-anahtar-1234567890123456',
    );
    await tester.enterText(find.byType(TextField).first, 'https://yeni-sunucu.ornek.com');
    await tester.pumpAndSettle();

    expect(tester.widget<TextField>(find.byType(TextField).last).controller?.text, isEmpty);
    expect(find.textContaining('güvenlik nedeniyle temizlendi'), findsOneWidget);

    await tester.tap(find.text('Kaydet'));
    await tester.pumpAndSettle();
    expect(await ServerApiService.getBaseUrl(), 'https://yeni-sunucu.ornek.com');
    expect(await ServerApiService.getAccessKey(), isEmpty);
  });

  testWidgets('Açılış marka animasyonu (BrandLaunchReveal) çizilip taşmasız Ana Paneli açar', (tester) async {
    await tester.pumpWidget(
      const NeuroAwarenessApp(
        showDeveloperTools: false,
        enableLaunchIntro: true,
      ),
    );
    await tester.pump(const Duration(milliseconds: 550));
    expect(find.text('Nörogelişim'), findsOneWidget);
    await tester.pumpAndSettle(const Duration(seconds: 3));
    expect(tester.takeException(), isNull);
    expect(find.text('Nörogelişim'), findsNothing);
    expect(find.text('Erken Gelişim Gözlem & Eğitim'), findsOneWidget);
  });

  testWidgets('Ana Panel etkileşimli D01–D10 spektrum şeridi önizlemeyi günceller ve kart detayını açar', (tester) async {
    await tester.pumpWidget(
      const NeuroAwarenessApp(
        showDeveloperTools: false,
        enableLaunchIntro: false,
      ),
    );
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('spectrum-preview:D01')), findsOneWidget);

    await tester.tap(find.byKey(const ValueKey('spectrum-bar:D04')));
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('spectrum-preview:D04')), findsOneWidget);
    expect(find.textContaining('D04 ·'), findsOneWidget);

    await tester.tap(find.byKey(const ValueKey('spectrum-open-selected')));
    await tester.pumpAndSettle();

    expect(tester.takeException(), isNull);
    expect(find.byKey(const ValueKey('behavior-detail:D04')), findsOneWidget);
  });
}
