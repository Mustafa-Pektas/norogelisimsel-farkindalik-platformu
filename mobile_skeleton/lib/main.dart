import 'package:flutter/material.dart';
import 'screens/home_screen.dart';
import 'screens/synthetic_video_studio_screen.dart';
import 'theme/app_theme.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized();

  // Framework hatalarının uygulamayı aniden kapatmasını engelle
  FlutterError.onError = (FlutterErrorDetails details) {
    FlutterError.presentError(details);
    debugPrint('Yakalanamayan Flutter Hatası: ${details.exception}');
  };

  runApp(const NeuroAwarenessApp());
}

class NeuroAwarenessApp extends StatelessWidget {
  const NeuroAwarenessApp({super.key, this.studio = const SyntheticVideoStudioScreen()});
  final SyntheticVideoStudioScreen studio;

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Nörogelişimsel Farkındalık Platformu',
      debugShowCheckedModeBanner: false,
      theme: AppTheme.light,
      home: HomeScreen(studio: studio),
    );
  }
}
