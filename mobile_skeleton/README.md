# Nörogelişimsel Farkındalık Platformu — Mobil Uygulama

12–36 aylık çocukların sosyal iletişim davranışlarını konu alan araştırma ve eğitim projesinin Flutter istemcisi. Video analizi, senaryo ve sentetik video üretimi sunucuda yapılır; uygulama bu sunucuya bağlanır.

> **Bu uygulama tıbbi tanı aracı değildir.** Sonuçlar Yeşil / Sarı / Kırmızı / Değerlendirilemedi farkındalık göstergeleridir ve uzman değerlendirmesinin yerine geçmez.

## Bölümler

| Bölüm | Ne yapar? |
|---|---|
| **Ana Panel** | Diğer bölümlere, davranış kataloğuna ve kurum rehberine geçiş |
| **Video Analizi** | Seçilen MP4 videosunu sunucuya gönderir; bulguları zaman damgalarıyla, orijinal ve işaretli video üzerinde gösterir |
| **Simülasyon ve Eğitim** | Davranış kartlarından senaryo, dallanmalı graf ve sentetik video hazırlama; hazır dallanmalı örnekleri oynatma |
| **Davranış Kataloğu** | D01–D10 kartlarının açıklamaları |
| **Kurum Rehberi** | Sağlık kurumları için il bazında yönlendirme |

Ekranların ayrıntılı kullanımı: [Kullanım Rehberi](docs/KULLANIM_REHBERI.md)

## Davranış kartları

| Kod | Davranış |
|---|---|
| D01 | İsme tepki verme |
| D02 | Yetişkinin işaret ettiği hedefe yönelme |
| D03 | İstemek için işaret etme |
| D04 | Hayali oyun — mış gibi yapma |
| D05 | Paylaşmak için elindeki nesneyi gösterme |
| D06 | Basit motor hareketi taklit etme |
| D07 | Gülümsemeye karşılık verme |
| D08 | Jest desteği olmadan tek basamaklı sözel yönergeyi yerine getirme |
| D09 | Nesneyi bir kaba yerleştirme |
| D10 | Kalemle kendiliğinden karalama yapma |

Tanımların kaynağı: [Davranış Kartları v0.2](../backend/resources/Davranis_Kartlari_v02.md)

## Çalıştırma

Flutter 3.47.5 (Dart 3.13.4 veya üzeri) ve Android SDK gerekir.

```bash
flutter pub get
flutter run
```

Telefona kurulacak sürüm:

```bash
flutter build apk --release --dart-define=SCENARIO_SERVER_URL=https://api.alanadiniz.com
```

APK `build/app/outputs/flutter-apk/app-release.apk` konumunda oluşur.

## Sunucuya bağlanma

1. Uygulamada **Video Analizi** bölümünü açıp sağ üstteki sunucu simgesine dokunun.
2. Sunucunun `https://` ile başlayan adresini ve ekip erişim anahtarını girip kaydedin.

Erişim anahtarını APK'ya gömmeyin. Sunucu kurulumu: [Genel Devreye Alma Kılavuzu](../docs/GENEL_DEVREYE_ALMA_VE_SUNUCU_KILAVUZU.md)

## Klasörler

| Konum | İçerik |
|---|---|
| `lib/screens/` | Ekranlar |
| `lib/services/` | Sunucu bağlantısı, senaryo ve video servisleri |
| `lib/models/` | Davranış kartları, senaryo ve analiz sonucu modelleri |
| `lib/widgets/` | Ortak arayüz bileşenleri |
| `assets/videos/` | Uygulamayla gelen örnek videolar |
| `test/` | Otomatik testler (`flutter test`) |

## Haklar

Tüm hakları saklıdır.
