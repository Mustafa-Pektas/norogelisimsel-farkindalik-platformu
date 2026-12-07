# Ekip çalışma düzeni

- Bu depo üç kişilik ekip tarafından geliştirilir. Ortak geliştirme hedefi `entegrasyon` dalıdır.
- Kullanıcının açık talimatı: commit yapma; commit en son birlikte hazırlanacak. Stage, commit, push veya canlı dağıtım yapma.
- Ana çalışma kopyası `C:\Projeler\Norogelisim\mobil_rag_223bc7d`. Mevcut yerel değişiklikleri koru; gerekçesiz yeni worktree oluşturma.
- Güncel durum, doğrulama ve kalan işler için `docs/CURRENT_STATE.md` dosyasını oku ve ilgili çalışma sonunda güncelle.
- Mobil uygulama `mobile_skeleton/`, Node API `backend/`, deneyler `research/d01/` altındadır.
- Mobil kontroller: `cd mobile_skeleton`, `flutter analyze --no-pub`, `flutter test --no-pub`. Çalıştırma: `flutter run` (Android cihaz/emülatör seç).
- Backend kontrolleri: `cd backend`, `npm test`. Çalıştırma: `npm start`. Testlerde gerçek sağlayıcı çağrısı yapma.
- Senaryo akışı: `SyntheticVideoStudioScreen` → `ScenarioGraphImportScreen` → `ScenarioGraphConverter` → `ClipProductionPlanScreen` → `GraphPlaybackScreen`.
- Mevcut `ClipVideoStore` kalıcılığını ve `GraphPlaybackController` dal/lifecycle davranışını yeniden kullan.
- Video dosya adından davranış, yaş veya klinik sınıf çıkarma. Kaynak kategori metadata'sını kullan; eksik eşleşmeyi açık göster ve elle eşlemeleri koru.
- Bir model/servis testi ile gerçek cihaz ve gerçek video doğrulamasını ayrı raporla. Önceki GPU ölçümlerini gerekçesiz tekrarlama.
- Sunucu servislerini, ekip erişimini ve kullanılan deney/model klasörlerini inceleme görevi sırasında değiştirme veya silme. Parola/anahtarları kod ve belgelere yazma.

## Teslim ve kapsam anlaşması

- İnceleme talebinin teslimi bulgular ve uygulanabilir öneridir. Kod değişikliği ayrı görevdir.
- Uygulama görevinde istenen sonucu ve gerekli doğrulamayı tamamla. Ek iyileştirmeleri kısa bir kalan işler listesine yaz.
- Önceden doğrulanmış bilgileri yeniden araştırmak için somut neden ara.
- Önce değişiklikle ilgili kontrolleri çalıştır. Kapsamı yeni bir hata veya bağımlılık gerektirirse genişlet.
- İlerleme ve teslim mesajlarını kısa tut.
