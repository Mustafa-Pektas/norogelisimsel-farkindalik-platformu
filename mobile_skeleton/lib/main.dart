import 'package:flutter/material.dart';
import 'screens/home_screen.dart';
import 'screens/synthetic_video_studio_screen.dart';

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
      theme: ThemeData(
        colorScheme: ColorScheme.fromSeed(
          seedColor: Colors.indigo,
          primary: Colors.indigo.shade700,
          secondary: Colors.teal.shade700,
        ),
        useMaterial3: true,
        scaffoldBackgroundColor: const Color(0xFFF8F9FA),
        fontFamily: 'Roboto',
      ),
      home: HomeScreen(studio: studio),
    );
  }
}
