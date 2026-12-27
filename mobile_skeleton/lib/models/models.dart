enum AwarenessLevel {
  green,
  yellow,
  red,
  inconclusive;

  String get label {
    switch (this) {
      case AwarenessLevel.green:
        return 'Belirgin Gösterge Gözlenmedi';
      case AwarenessLevel.yellow:
        return 'Belirsiz veya İzlem Gerektiren Bulgular';
      case AwarenessLevel.red:
        return 'Uzman Değerlendirmesi Düşünülmeli';
      case AwarenessLevel.inconclusive:
        return 'Değerlendirilemedi (Görünürlük / Kalite)';
    }
  }

  String get shortTag {
    switch (this) {
      case AwarenessLevel.green:
        return 'Gözlendi';
      case AwarenessLevel.yellow:
        return 'Belirsiz';
      case AwarenessLevel.red:
        return 'Gözlenmedi';
      case AwarenessLevel.inconclusive:
        return 'Değerlendirilemedi';
    }
  }
}

class BehaviorFinding {
  final String code;
  final String name;
  final bool detected;
  final double? latencySec;
  final double? startSeconds;
  final double? endSeconds;
  final String evidenceTimeframe;
  final AwarenessLevel level;
  final String explanation;
  final Map<String, dynamic> metrics;

  const BehaviorFinding({
    required this.code,
    required this.name,
    required this.detected,
    this.latencySec,
    this.startSeconds,
    this.endSeconds,
    required this.evidenceTimeframe,
    required this.level,
    required this.explanation,
    this.metrics = const {},
  });

  int get startSec {
    if (startSeconds != null && startSeconds!.isFinite && startSeconds! >= 0) {
      return startSeconds!.floor();
    }
    try {
      final parts = evidenceTimeframe.split('–');
      final timeParts = parts[0].trim().split(':');
      return (int.tryParse(timeParts[0]) ?? 0) * 60 + (int.tryParse(timeParts[1]) ?? 0);
    } catch (_) {
      return 0;
    }
  }

  int get endSec {
    if (endSeconds != null && endSeconds!.isFinite && endSeconds! >= 0) {
      return endSeconds!.ceil();
    }
    try {
      final parts = evidenceTimeframe.split('–');
      if (parts.length > 1) {
        final timeParts = parts[1].trim().split(':');
        return (int.tryParse(timeParts[0]) ?? 0) * 60 + (int.tryParse(timeParts[1]) ?? 0);
      }
    } catch (_) {}
    return startSec + 4;
  }

  Duration get startDuration {
    if (startSeconds != null && startSeconds!.isFinite && startSeconds! >= 0) {
      return Duration(milliseconds: (startSeconds! * 1000).round());
    }
    return Duration(seconds: startSec);
  }
}

class AnalysisReport {
  final String videoTitle;
  final AwarenessLevel overallLevel;
  final List<BehaviorFinding> findings;
  final String plainLanguageSummary;
  final DateTime analyzedAt;

  const AnalysisReport({
    required this.videoTitle,
    required this.overallLevel,
    required this.findings,
    required this.plainLanguageSummary,
    required this.analyzedAt,
  });
}

class HealthCenter {
  final String name;
  final String department;
  final String city;
  final String phone;
  final String address;

  const HealthCenter({
    required this.name,
    required this.department,
    required this.city,
    required this.phone,
    required this.address,
  });
}
