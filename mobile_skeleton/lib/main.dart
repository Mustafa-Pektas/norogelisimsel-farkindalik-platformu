import 'package:flutter/material.dart';
import 'screens/home_screen.dart';
import 'screens/synthetic_video_studio_screen.dart';
import 'theme/app_theme.dart';
import 'widgets/editorial_motion.dart';

/// Uygulama normal açıldığında (emülatör / `UYGULAMAYI_BASLAT.bat` / Release APK)
/// eski deney ve geliştirici araçları gizli kalır.
/// Ekip geliştirme sırasında açmak isterse: `flutter run --dart-define=SHOW_DEV_TOOLS=true`.
const bool kShowDeveloperToolsOnLaunch = bool.fromEnvironment(
  'SHOW_DEV_TOOLS',
  defaultValue: false,
);

void main() {
  WidgetsFlutterBinding.ensureInitialized();

  // Framework hatalarının uygulamayı aniden kapatmasını engelle
  FlutterError.onError = (FlutterErrorDetails details) {
    FlutterError.presentError(details);
    debugPrint('Yakalanamayan Flutter Hatası: ${details.exception}');
  };

  runApp(
    const NeuroAwarenessApp(
      showDeveloperTools: kShowDeveloperToolsOnLaunch,
      enableLaunchIntro: true,
    ),
  );
}

class NeuroAwarenessApp extends StatelessWidget {
  const NeuroAwarenessApp({
    super.key,
    this.studio,
    this.showDeveloperTools,
    this.enableLaunchIntro = false,
  });

  final SyntheticVideoStudioScreen? studio;

  /// `null` bırakıldığında (birim/widget testleri) `kDebugMode` kullanılır;
  /// `main()` normal çalıştırmada varsayılan olarak `false` geçirir.
  final bool? showDeveloperTools;

  /// Gerçek uygulama açılışında tek seferlik vektör marka giriş animasyonu.
  final bool enableLaunchIntro;

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Nörogelişimsel Farkındalık Platformu',
      debugShowCheckedModeBanner: false,
      theme: AppTheme.light,
      home: BrandLaunchReveal(
        enabled: enableLaunchIntro,
        child: HomeScreen(
          studio: studio ?? SyntheticVideoStudioScreen(showDeveloperTools: showDeveloperTools),
          showDeveloperTools: showDeveloperTools,
          entranceDelay: enableLaunchIntro
              ? const Duration(milliseconds: 1280)
              : Duration.zero,
        ),
      ),
    );
  }
}
