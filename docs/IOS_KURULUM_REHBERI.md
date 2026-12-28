# Nörogelişimsel Farkındalık Platformu — iPhone (iOS) Kurulum Rehberi

**Bursa Uludağ Üniversitesi · Bilgisayar Mühendisliği · Tasarım Projesi**  
**Minimum iOS Sürümü:** iOS 15.0+ · **Paket Dosyası:** `Norogelisim-iOS-unsigned.ipa`

> **Önemli Bilgi (Neden Doğrudan Telefondan Kurulmaz?):**  
> Apple’ın iOS güvenlik politikası gereği Android’deki `.apk` dosyaları gibi Google Drive üzerinden indirilip iPhone’da dokunarak doğrudan kurulum yapılamaz. Mağaza dışındaki bir `.ipa` uygulamasının fiziksel iPhone’a kurulabilmesi için bir bilgisayar (Windows veya Mac) üzerinden ücretsiz bir Apple ID ile imzalanarak telefona aktarılması veya kurumsal Apple TestFlight kullanılması gerekir.

---

## Yöntem 1 — Windows veya Mac Bilgisayardan Fiziksel iPhone’a Ücretsiz Kurulum (Sideloadly · ~3 Dakika)

Bu yöntem için **Apple Developer (\$99) hesabı veya Mac bilgisayar gerekmez**; standart bir Windows bilgisayarda ücretsiz Apple ID ile kurulabilir.

### 1. Gerekli Ücretsiz Araçları İndirin
1. **Sideloadly (Windows / macOS):** https://sideloadly.io adresinden işletim sisteminize uygun sürümü indirip kurun.
2. **Yalnızca Windows kullanıcıları için (Apple USB sürücüsü):** Bilgisayarınızda henüz yoksa Apple’ın resmî **iTunes** (Microsoft Store dışından resmî web kurucusu önerilir) veya **Apple Devices** sürücüsünü kurun:
   - iTunes 64-bit (Apple resmî): https://www.apple.com/itunes/download/win64
   - iCloud (Apple resmî): https://updates.cdn-apple.com/2020/windows/001-39935-20200911-1A70AA56-F448-11EA-8CC0-99D41950005E/iCloudSetup.exe *(yalnız Sideloadly uyarı verirse gerekir)*

### 2. `Norogelisim-iOS-unsigned.ipa` Dosyasını iPhone’a Yükleyin
1. iPhone’unuzu **USB kablo** ile bilgisayara bağlayın; iPhone ekranında *"Bu Bilgisayara Güvenilsin mi?"* uyarısı çıkarsa **Güven**’e dokunup telefon parolanızı girin.
2. Bilgisayarda **Sideloadly** programını açın.
3. Üstteki **iDevice** kutusunda iPhone’unuzun adının göründüğünü doğrulayın.
4. Sol taraftaki **IPA** kutusuna **`Norogelisim-iOS-unsigned.ipa`** dosyasını sürükleyip bırakın (veya tıklayıp seçin).
5. **Apple Account** alanına ücretsiz bir Apple ID e-posta adresinizi yazın *(Apple sunucularından 7 günlük kişisel geliştirici imzası almak için kullanılır)*.
6. **Start** düğmesine basın; gerekirse Apple ID parolanızı ve iPhone ekranınıza gelen 6 haneli doğrulama kodunu girin.
7. Alt kısımda **`Done`** yazdığında **Nörogelişim** uygulaması (Safir logolu) iPhone ana ekranınıza kurulmuş olur.

### 3. iPhone’da Geliştirici Profiline Güvenin ve Geliştirici Modunu Açın
Uygulamaya ilk kez dokunduğunuzda iOS *"Güvenilmeyen Geliştirici"* veya *"Geliştirici Modu Gerekli"* uyarısı verir — bu tamamen normaldir:

1. **Geliştirici Profiline Güvenme:**
   - iPhone’da **Ayarlar → Genel → VPN ve Aygıt Yönetimi** yolunu açın.
   - **Geliştirici Uygulaması** altında kendi Apple ID’nize dokunun → **“Güven”** → **Güven**’e basın.
2. **Geliştirici Modunu Açma (iOS 16 ve üzeri):**
   - **Ayarlar → Gizlilik ve Güvenlik** sayfasının en altına inin → **Geliştirici Modu (Developer Mode)** anahtarını açın.
   - Telefon yeniden başlayacaktır; açıldıktan sonra çıkan onay penceresinde **Aç** deyip parolanızı girin.

### 4. Uygulamayı Açın ve Uzak Sunucuya Bağlanın
1. Ana ekrandaki **Nörogelişim** uygulamasına dokunun.
2. Alt menüden **Video Analizi** sekmesine geçin → sağ üstteki **Sunucu** simgesine dokunun.
3. **Sunucu Adresi** kutusunda uzak HTTPS adresinizin göründüğünü doğrulayın *(gerekirse güncel `https://...` sunucu adresini yazın)*.
4. **Ekip Erişim Anahtarı** kutusuna proje ekibinin paylaştığı erişim anahtarını yapıştırın.
5. **Test Et** düğmesine dokunun → yeşil **“Bağlantı ve erişim anahtarı doğrulandı”** mesajını görün → **Kaydet**.
6. Artık iPhone galerisinden video seçerek canlı **D01–D10 otonom analiz**, **İşaretli Analiz (PaGE 3B bakış)**, **Sentetik Video Stüdyosu** ve **81 İl Sağlık Kurumları** rehberini kullanabilirsiniz.

> **7 Günlük İmza Notu:** Ücretsiz kişisel Apple ID ile yapılan imzalama Apple politikası gereği **7 gün** geçerlidir. 7 gün sonra uygulama açılmazsa iPhone’u kabloyla bağlayıp Sideloadly’den aynı işlemi 30 saniyede yenileyebilirsiniz (uygulama içi verileriniz silinmez).

---

## Yöntem 2 — Mac Bilgisayar ve Xcode ile Kurulum (Geliştiriciler İçin)

Mac ve Xcode mevcutsa depoyu indirip doğrudan fiziksel iPhone’a derleyebilirsiniz:

```bash
git clone https://github.com/Mustafa-Pektas/norogelisimsel-farkindalik-platformu.git
cd norogelisimsel-farkindalik-platformu/mobile_skeleton
flutter pub get
cd ios && pod install && cd ..
open ios/Runner.xcworkspace
```

1. Xcode’da **Runner → Signing & Capabilities** sekmesinden kendi **Team** (Apple ID) seçiminizi yapın.
2. iPhone’u USB ile bağlayın, üst çubuktan cihazınızı seçin ve **Run (▶)** düğmesine basın.

---

## Yöntem 3 — Kurulumsuz Canlı iOS Simülatör İncelemesi (Appetize.io)

iPhone’a hiç kurulum yapmadan uygulamayı gerçek iOS ortamında incelemek için:
1. Drive klasöründeki **`Runner.app.zip`** (iOS Simülatör derlemesi) dosyasını https://appetize.io adresine yükleyin (veya proje ekibinin paylaştığı canlı Appetize linkini doğrudan tarayıcıda açın).
2. Cihaz olarak **iPhone 14 Pro / iPhone 15 (iOS 17+)** seçip **Tap to Play**’e basın; tarayıcı içinde canlı iPhone ekranında tüm arayüzü test edebilirsiniz.

---

## Yöntem 4 — Tek Tıkla Resmi Dağıtım (Apple TestFlight)

Üniversite veya proje ekibinin resmî **Apple Developer Program (\$99/yıl)** hesabı mevcutsa, Xcode **Product → Archive → Distribute App → TestFlight & App Store** adımıyla uygulama TestFlight’a yüklenebilir; bu durumda iPhone kullanıcıları kablo veya bilgisayar olmadan tek bir davet bağlantısıyla 90 gün boyunca kurulum yapabilir.
