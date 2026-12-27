# D01-20261122-R3

APK ve backend paketinin ortak teslim kimliği **D01-20261122-R3**. Telefon ve sunucu için başlangıç sürümü R2'dir. Bu paket sunucuya uygulanmamıştır.

APK: `outputs/D01-20261122-R3/APK-D01-20261122-R3.apk`; Android sürümü `1.0.1-D01-20261122-R3`, code `4`. Aynı imzayla güncelleyin; uygulamayı kaldırmayın. Senaryo adresi `http://31.77.69.171`, D01 adresi `https://31.77.69.171:18486`; mevcut özel adres/oturum seçimi korunur. APK'ya anahtar veya kayıtlı ham sağlayıcı yanıtı gömülmez.

Normal kullanım: Ana panel → Simülasyon ve Eğitim → Dallı senaryo/graf içerik ekranı → **Kayıtlı graf/planı panodan aç**. Ayrı çalışma alanı JSON kaydını panoya kopyalayın ve Aç deyin. **Üretim metinlerini düzenle** yalnız metinleri değiştirir; süre/kimlik/yaş/sıra/çağrı zamanlaması korunur. Uygulanan revizyon açıkça **Düzenlenmiş** olarak görünür; kaynak ham yanıt ayrı saklanır. Plan otomatik kaydedilir; kayıt hatasında Taslağı kaydet ile yeniden deneyin. Yeni sağlayıcı çağrısı gerekmez. Video eşlemeleri silinmez. Kaynak, düzenlenmiş üretim içeriği ve Android kanıtları `outputs/local_stimulus_contract_acceptance_20261122/` altında yerel kalır; ham kayıt Git'e eklenmez.

Uzun plan: yol başına 150 sn/21, toplam 33 klip. Mevcut kısa katalog common=1 ve kategori başına 2 kliptir; uzun plan common=9 ve dal başına 12 olduğundan otomatik eşleme yapılmaz. Katalog kategori/sırası aynı olsa bile süre, görünüm ve olay sürekliliği doğrulanmış değildir. Eksik klipler açık gösterilir, mevcut elle eşlemeler korunur. Denemedeki manuel video yalnız eşleme koruma kontrolüdür; gerçek üretim video kabulü değildir.

## Hedefli backend güncellemesi

Yalnız `scenario_clip_generation.js` değişir ve yeni `scenario_duration_draft.js` eklenir. `scenario_input_generation.js` R2 ile aynı olduğundan bağımlılık olarak hash ile korunur, yeniden yazılmaz. R2 arşivi SHA256 `6c90e3886ef5984b9026ffadf2860f870801c7388626cec1329583f7e57f2f4c` başlangıçtır; R2 öncesi `63462e4`/ilk paket tabanı kullanılmaz. `manifest.json` canlı eski/yeni modül hash'lerini ve değişmeyecek bağımlılıkları kaydeder. Yeni duration modülü canlıda zaten varsa ön kontrol durur. Dosya biçiminde CRLF/LF farkı eski kaynak kontrolünde normalize edilir; payload LF'dir.

`server.js`, `.env`, model/sağlayıcı seçimi, RAG kaynak/getirme, karşılaştırma, systemd tanımı ve GPU/worker dosyaları değiştirilmez. Sunucuya arşiv hook'u eklenmez. Kartlar yalnız kontrollü testler için okunur. Parola/anahtarlar komutlara veya belgelere yazılmaz.

Windows'tan aktarım (henüz çalıştırılmadı):

```powershell
scp outputs/D01-20261122-R3/backend-D01-20261122-R3.tar.gz outputs/D01-20261122-R3/backend-D01-20261122-R3.sha256 mertcan@31.77.69.171:/home/mertcan/
ssh mertcan@31.77.69.171
```

Sunucuda ön kontrol:

```bash
set -eu
cd /home/mertcan
sha256sum -c backend-D01-20261122-R3.sha256
test ! -e /home/mertcan/D01-20261122-R3
tar -xzf backend-D01-20261122-R3.tar.gz
cd /home/mertcan/D01-20261122-R3
cat DELIVERY_ID
sha256sum -c PACKAGE_SHA256SUMS
sudo /usr/bin/node deploy.cjs preflight
```

Ön kontrol başarısızsa durun; dosyaları zorla kopyalamayın. Servis `norogelisim.service`, WorkingDirectory `/opt/norogelisim/app/backend`, servis kullanıcısı root, doğrudan Node/server.js başlangıcı ve Node >=20 doğrulanır. Canlı R2 hash'leri/bağımlılıklar adayın beklentisiyle eşleşmelidir. Node/bağımlılık kurulumu yapılmaz. 66 kontrollü test gerçek sağlayıcı çağrısı yapmaz.

Kullanıcının daha sonra uygulayacağı geçiş:

```bash
cd /home/mertcan/D01-20261122-R3
BACKUP=/var/backups/norogelisim-scenario-D01-20261122-R3-$(date -u +%Y%m%dT%H%M%SZ)
printf 'Geri alma dizini: %s\n' "$BACKUP"
sudo /usr/bin/node deploy.cjs apply "$BACKUP"
sudo /usr/bin/node deploy.cjs verify "$BACKUP"
```

Yalnız senaryo servisi durdurulur/başlatılır. Root-only yedek eski modülün hash/izin/sahiplik bilgilerini ve yeni modülün önceden yokluğunu kaydeder. Health ve geçersiz süre aralığı için HTTP 400 / `providerStarted=false` denetlenir. Gerçek üretim isteği yoktur. Hata halinde aynı yedekten otomatik geri alma denenir.

Elle geri alma:

```bash
sudo /usr/bin/node deploy.cjs rollback "$BACKUP"
```

Eski dosya eski izin/sahiplikle geri gelir; yalnız bu paketle eklenen duration modülü, hâlâ paketin hash'indeyse kaldırılır. Korunan dosyalar değişmişse otomatik geri alma durur ve hata verir. Ekip değişikliklerinin üzerine yazılmaz. Uzak çalışma/geri alma yerelde uygulanmış sayılmaz.

## Tekrar üretme ve doğrulama

```powershell
node deployment/D01-20261122-R3/build.cjs
.\deployment\D01-20261122-R3\build_apk.ps1
```

Builder tekrar çalıştırılırken mevcut stage'i değiştirmez; yeni çıktı dizinini ilk argüman, doğrulanmış R2 arşivini ikinci argüman verin. Paket `SOURCE.json` kaynak commit/hash bilgisi, `PACKAGE_SHA256SUMS`, kontrollü testler ve bağımlılık referanslarını içerir. Kaynak/test/fixture Git'tedir; APK, video/model ve ham yanıt değildir.

APK başlatıcısı çevrimdışı mevcut paketleri kullanır. Flutter'ın üretilmiş/ignore edilen Android kayıt dosyasında dev-only integration_test kaydı kalırsa yalnız o kayıt bloğunu kaldırır; başka plugin veya kaynak/bağımlılık değiştirmez. Bu, R2 derlemesinde de görülen derleme engelidir. İlk kayıt çıktı dizinine yedeklenir; debug test derlemesi plugin kaydını yeniden üretir. APK temiz teslim worktree'sinden oluşturulmalıdır; `-OutputDirectory` ile ana çıktı dizini seçilebilir.

Android kaydedilmiş yanıt kabulü: debug uygulamasının belge dizinine yalnız test girdisi olarak `recorded_workspace_input.json` ve `recorded_revision_input.json` verilir. `flutter test --no-pub --no-uninstall integration_test/recorded_plan_revision_test.dart -d emulator-5554`; ardından `adb shell am force-stop com.neuroapp.neuro_awareness_app` ve aynı komuta `--dart-define=D01_REVISION_RESUME=true` eklenir. Girdiler Git'e/release APK'ya katılmaz. Mevcut çalışma alanı test öncesi ayrı dosyaya yedeklenir; eşleme indeksi korunur.
