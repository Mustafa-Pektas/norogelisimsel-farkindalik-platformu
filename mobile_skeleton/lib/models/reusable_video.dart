/// Kullanıcının açıkça onayladığı katalog kategorisi ve dal içindeki sahne yeri.
/// Klip veya plan adı eşleme ölçütü değildir.
class VideoReuseScope {
  VideoReuseScope({required this.behaviorId, required this.cardVersion,
    required this.categoryId, required this.slot, required this.clipCount}) {
    if ([behaviorId, cardVersion, categoryId].any((s) => s.trim().isEmpty) ||
        slot < 0 || clipCount <= slot) {
      throw const FormatException('Yeniden kullanım kategorisi veya sahne sırası geçersiz.');
    }
  }
  final String behaviorId, cardVersion, categoryId;
  final int slot, clipCount;
  Map<String, dynamic> toJson() => {'behaviorId': behaviorId, 'cardVersion': cardVersion,
    'categoryId': categoryId, 'slot': slot, 'clipCount': clipCount};
  factory VideoReuseScope.fromJson(Map<String, dynamic> json) => VideoReuseScope(
    behaviorId: json['behaviorId'] as String, cardVersion: json['cardVersion'] as String,
    categoryId: json['categoryId'] as String, slot: json['slot'] as int, clipCount: json['clipCount'] as int);
  bool matches(VideoReuseScope other) => behaviorId == other.behaviorId &&
    cardVersion == other.cardVersion && categoryId == other.categoryId &&
    slot == other.slot && clipCount == other.clipCount;
}

class ReusableVideo {
  ReusableVideo({required this.scope, required this.relativePath, required this.fileName, required this.sha256}) {
    if (!RegExp(r'^clip_videos/import_[a-zA-Z0-9_-]+/video\.[a-zA-Z0-9]{1,8}$').hasMatch(relativePath) ||
        !RegExp(r'^[a-f0-9]{64}$').hasMatch(sha256) || fileName.trim().isEmpty || fileName.contains(RegExp(r'[/\\]'))) {
      throw const FormatException('Kullanıcı katalog kaydı geçersiz.');
    }
  }
  final VideoReuseScope scope;
  final String relativePath, fileName, sha256;
  Map<String, dynamic> toJson() => {'scope': scope.toJson(), 'relativePath': relativePath, 'fileName': fileName, 'sha256': sha256};
  factory ReusableVideo.fromJson(Map<String, dynamic> json) => ReusableVideo(
    scope: VideoReuseScope.fromJson(json['scope'] as Map<String, dynamic>),
    relativePath: json['relativePath'] as String, fileName: json['fileName'] as String, sha256: json['sha256'] as String);
}
