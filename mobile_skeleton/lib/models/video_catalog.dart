import 'dart:convert';

String normalizeVideoCategory(String value) => value
    .toLowerCase()
    .replaceAll('ı', 'i')
    .replaceAll('i\u0307', 'i')
    .replaceAll('ş', 's')
    .replaceAll('ğ', 'g')
    .replaceAll('ü', 'u')
    .replaceAll('ö', 'o')
    .replaceAll('ç', 'c')
    .replaceAll(RegExp(r'[^a-z0-9]+'), ' ')
    .trim();

class CatalogVideo {
  const CatalogVideo({required this.assetPath, required this.sha256});
  final String assetPath;
  final String sha256;
}

class VideoCategory {
  const VideoCategory({
    required this.id,
    required this.label,
    required this.aliases,
    required this.videos,
  });
  final String id;
  final String label;
  final List<String> aliases;

  /// Kaynak örnekteki sıra. Dosya adına veya klip kimliğine göre sıralanmaz.
  final List<CatalogVideo> videos;
}

/// Ekip tarafından adlandırılmış kategoriler; yaş veya davranış analizi içermez.
class VideoCatalog {
  VideoCatalog._({
    required this.id,
    required this.behaviorId,
    required this.cardVersion,
    required this.sourceGraph,
    required this.sourcePlan,
    required this.mappingSource,
    required this.notice,
    required this.categories,
  });

  static const assetPath = 'assets/videos/catalog.json';
  final String id,
      behaviorId,
      cardVersion,
      sourceGraph,
      sourcePlan,
      mappingSource,
      notice;
  final List<VideoCategory> categories;

  factory VideoCatalog.fromJsonString(String source) {
    final json = jsonDecode(source);
    if (json is! Map<String, dynamic> ||
        json['schemaVersion'] != '1.0' ||
        json['categories'] is! List) {
      throw const FormatException('Video kataloğu şeması geçersiz.');
    }
    String text(Map<String, dynamic> value, String key) {
      final field = value[key];
      if (field is! String || field.trim().isEmpty) {
        throw FormatException('Video kataloğu alanı eksik: $key.');
      }
      return field;
    }

    String asset(
      Map<String, dynamic> value,
      String key,
      String prefix,
      String suffix,
    ) {
      final path = text(value, key);
      if (!path.startsWith(prefix) ||
          !path.endsWith(suffix) ||
          path.contains('..') ||
          path.contains('\\')) {
        throw const FormatException('Video kataloğu kaynak yolu geçersiz.');
      }
      return path;
    }

    final ids = <String>{}, aliases = <String>{}, paths = <String>{};
    final categories = <VideoCategory>[];
    for (final entry in json['categories'] as List) {
      if (entry is! Map<String, dynamic> ||
          entry['aliases'] is! List ||
          entry['videos'] is! List) {
        throw const FormatException('Video kategorisi geçersiz.');
      }
      final id = text(entry, 'id');
      if (!ids.add(id)) {
        throw const FormatException('Tekrarlı video kategorisi.');
      }
      final names = <String>[];
      for (final name in entry['aliases'] as List) {
        if (name is! String ||
            normalizeVideoCategory(name).isEmpty ||
            !aliases.add(normalizeVideoCategory(name))) {
          throw const FormatException(
            'Video kategori adları belirsiz veya tekrarlı.',
          );
        }
        names.add(name);
      }
      final videos = <CatalogVideo>[];
      for (final video in entry['videos'] as List) {
        if (video is! Map<String, dynamic>) {
          throw const FormatException('Katalog videosu geçersiz.');
        }
        final path = asset(video, 'assetPath', 'assets/videos/', '.mp4');
        final hash = text(video, 'sha256');
        if (!RegExp(r'^[a-f0-9]{64}$').hasMatch(hash) || !paths.add(path)) {
          throw const FormatException(
            'Katalog videosunun kimliği veya özeti geçersiz.',
          );
        }
        videos.add(CatalogVideo(assetPath: path, sha256: hash));
      }
      if (videos.isEmpty) {
        throw const FormatException('Video kategorisi boş olamaz.');
      }
      categories.add(
        VideoCategory(
          id: id,
          label: text(entry, 'label'),
          aliases: List.unmodifiable(names),
          videos: List.unmodifiable(videos),
        ),
      );
    }
    if (categories.where((category) => category.id == 'common').length != 1) {
      throw const FormatException('Ortak başlangıç video kategorisi eksik.');
    }
    return VideoCatalog._(
      id: text(json, 'catalogId'),
      behaviorId: text(json, 'behaviorId'),
      cardVersion: text(json, 'cardVersion'),
      sourceGraph: asset(json, 'sourceGraph', 'assets/scenarios/', '.json'),
      sourcePlan: asset(json, 'sourcePlan', 'assets/scenarios/', '.json'),
      mappingSource: text(json, 'mappingSource'),
      notice: text(json, 'notice'),
      categories: List.unmodifiable(categories),
    );
  }
}
