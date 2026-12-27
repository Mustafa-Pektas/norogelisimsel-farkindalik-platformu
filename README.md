# Nörogelişimsel Farkındalık Platformu

Bursa Uludağ Üniversitesi Bilgisayar Mühendisliği tasarım projesi.

Bu proje 12–36 aylık çocukların sosyal iletişim davranışlarıyla ilgileniyor: adı söylenince dönüp bakıyor mu, gösterilen yere bakıyor mu, oyuncağını göstermek için uzatıyor mu? Telefondan yüklenen bir videoda bu davranışları arayan bir analiz sistemi, aynı davranışları canlandıran sentetik videolar üreten bir stüdyo ve bunlarla çalışan dallanmalı bir eğitim simülasyonu geliştirdik. Hepsi tek bir Android uygulamasından kullanılıyor.

> Bu platform tıbbi tanı aracı değildir. Verdiği renkler "otizm vardır" ya da "otizm yoktur" anlamına gelmez, yalnızca o videoda ne görüldüğünü özetler. Kullandığımız saniye eşikleri uzman görüşüyle belirlenmiş tasarım değerleridir ve henüz kalibre edilmemiştir.

| Ana Panel | Video Analizi | Simülasyon ve Eğitim |
|:---:|:---:|:---:|
| <img src="docs/gorseller/ana_panel.png" width="240" alt="Ana Panel ekranı"> | <img src="docs/gorseller/video_analizi.png" width="240" alt="Video Analizi ekranı"> | <img src="docs/gorseller/simulasyon_egitim.png" width="240" alt="Simülasyon ve Eğitim ekranı"> |

[Davranışlar](#hangi-davranışlara-bakıyoruz) · [Mimari](#parçalar-nasıl-birleşiyor) · [Video analizi](#video-analizi) · [Senaryo](#senaryo-üretimi) · [Sentetik video](#sentetik-video) · [Kararlarımız](#neden-böyle-yaptık) · [Kurulum](#kurulum) · [API](#backend-api) · [Testler](#testler) · [Eksikler](#eksikler-ve-dikkat-edilecekler) · [Klasörler ve belgeler](#klasörler-ve-belgeler) · [Kaynaklar](#kaynaklar)

## Hangi davranışlara bakıyoruz?

Projenin her yerinde aynı on davranış kartı kullanılıyor. Analiz bu kartlara göre sonuç veriyor, senaryolar ve videolar da bu kartlardan üretiliyor.

| Kod | Davranış | İlişkili klinik ölçek |
|---|---|---|
| D01 | İsme tepki verme | ADOS-2 B6 |
| D02 | Yetişkinin işaret ettiği hedefe yönelme | ADOS-2 B11 |
| D03 | İstemek için işaret etme | ADOS-2 B7/A7 |
| D04 | Hayali oyun, mış gibi yapma | ADOS-2 C1/C2 |
| D05 | Paylaşmak için elindeki nesneyi gösterme | ADOS-2 B9 |
| D06 | Basit motor hareketi taklit etme | STAT 9–12 |
| D07 | Gülümsemeye karşılık verme | ADOS-2 B2 |
| D08 | Jest desteği olmadan tek basamaklı sözel yönergeyi yerine getirme | Bayley-4 alıcı dil |
| D09 | Nesneyi bir kaba yerleştirme | Bayley-4 bilişsel / ince motor |
| D10 | Kalemle kendiliğinden karalama yapma | Bayley-4 ince motor |

Son sütun, davranışın klinikte hangi maddeye karşılık geldiğini gösteriyor. Bu ölçekleri uygulamıyor ve puanlamıyoruz.

D01, D02, D07 ve D08'de tepkinin ne kadar sürede geldiği de önemli. Senaryo üretiminde 12–18 ay için 2 saniyeye kadar olan tepki tipik, 3 saniyeyi aşan atipik sayılıyor. Bu sınırlar 18–24 ayda 1,8 ve 2,5 saniye, 24–36 ayda 1,5 ve 2,5 saniye. İkisinin arasında kalan süreler "sınırda" kabul ediliyor.

Kartların tam metni [Davranış Kartları v0.2](backend/resources/Davranis_Kartlari_v02.md) dosyasında, klinik dayanakları [Klinik Kaynaklar ve Ontoloji Haritası](KLINIK_KAYNAKLAR_VE_ONTOLOJI_HARITASI.md) belgesinde.

## Parçalar nasıl birleşiyor?

```
Android uygulaması (Flutter)
        │  HTTPS + erişim anahtarı
        ▼
Caddy (HTTPS)
        │
        ▼
Node.js API (backend/server.js, port 18088)
   ├─► Python video analizi (research/analysis)
   │       └─► Ollama görüntü-dil modeli
   ├─► Google Gemini    senaryo, sahne planı, isteğe bağlı Türkçe özet
   ├─► Fal.ai           başlangıç görseli (FLUX.2 Pro) ve video (HappyWan)
   └─► SQLite + disk    üretilen videolar ve iş kayıtları
```

Uygulama yalnızca Node.js sunucusuyla konuşuyor. Sunucu erişim anahtarını kontrol ediyor, analiz için Python sürecini başlatıyor, senaryo ve video üretimi için dış servislere bağlanıyor. API anahtarlarının hepsi sunucuda duruyor.

Mobil uygulamada üç ana bölüm var. Ana Panel'de davranış kataloğu ve sağlık kurumları rehberi bulunuyor. Rehberde 81 il seçilebiliyor; 15 ilde toplam 19 kurum kayıtlı, diğer illerde genel yönlendirme veriliyor ve konum izni istenmiyor. Video Analizi bölümünde video yükleniyor, sonuçta bir zaman damgasına dokununca video o ana gidiyor. Simülasyon ve Eğitim bölümünde ise senaryo ve video hazırlanıyor, dallanmalı örnekler oynatılıyor. Ekranların ayrıntısı [Kullanım Rehberi](mobile_skeleton/docs/KULLANIM_REHBERI.md)'nde.

## Video analizi

Kullanıcı sabit kamerayla çekilmiş, en fazla 10 dakika ve 350 MiB boyutunda bir MP4 seçiyor. Çocuğun yüzünü göstermesi ya da çağrı anını işaretlemesi gerekmiyor.

Sunucu önce videonun süresine, ışığına, kameranın sabit olup olmadığına ve görüntünün gözlem kaydına benzeyip benzemediğine bakıyor. Uygunsa MediaPipe ile yüzleri buluyor, hangisinin çocuk hangisinin yetişkin olduğunu ayırıyor ve video boyunca takip ediyor. Çocuk başını yana çevirip yüzü kaybolduğunda 6DRepNet360 devreye giriyor.

Faster-Whisper konuşmaları yazıya döküyor. İsim çağrılarının ve sözlü yönergelerin zamanı buradan çıkıyor. İşaret etme, gösterme, taklit ve yerleştirme hareketleri iskelet ve el noktalarından izleniyor. PaGE çocuğun nereye baktığını tahmin ediyor, Grounding DINO da söz konusu nesnenin görüntüde gerçekten olup olmadığını kontrol ediyor.

Hayali oyunu (D04) nokta takibiyle anlamak mümkün olmadığı için bu kartı Ollama üzerinde çalışan bir görüntü-dil modeli değerlendiriyor. Aynı model D06–D10'da ek kontrol için de kullanılıyor.

![İşaretli analiz videosundan bir kare](docs/gorseller/isaretli_analiz.jpg)

*Analiz sonunda üretilen işaretli videodan bir kare. Pembe çizgi çocuğun tahmini bakış noktasını, sarı ok baş yönünü gösteriyor; alttaki şerit bulguların zamanı. Bu video yapay zekâ ile üretildi, görüntüdeki kişiler gerçek değil.*

### Sonuç nasıl belirleniyor?

Her kart için dört sonuçtan biri çıkıyor: tespit edildi, tespit edilmedi, belirsiz ya da değerlendirilemedi. Videoda hiç denenmemiş bir davranış "tespit edilmedi" sayılmıyor.

Genel renk şu kurallara göre seçiliyor:

- Beklenen tepkinin gözlenmediği en az bir kart varsa kırmızı. Uygulama bu durumda uzman görüşü öneriyor.
- Belirsiz veya değerlendirilemeyen kart varsa ya da analizin bir parçası çalışmadıysa sarı.
- Değerlendirilen kartların hepsinde davranış görüldüyse ve eksik kanıt yoksa yeşil.
- Hiçbir kart için kanıt bulunamadıysa "değerlendirilemedi".

Rengi yapay zekâ seçmiyor; kurallar [`backend/awareness_decision.js`](backend/awareness_decision.js) dosyasında açıkça yazılı.

### Modeller

| Model | Ne için? | GPU |
|---|---|---|
| MediaPipe Face / Pose / Hand | Yüz, iskelet ve el takibi | Gerekmez |
| Faster-Whisper Small | Konuşma dökümü | Gerekmez |
| 6DRepNet360 | Yandan görünen yüzde baş yönü | Gerekmez, CPU'da yavaş |
| PaGE (`Octopus1/page-vitb`) | Bakış noktası | Gerekir, yoksa atlanır |
| Grounding DINO Tiny | Nesne kontrolü | Gerekir, yoksa atlanır |
| `qwen2.5vl:3b` veya `qwen3-vl:4b` (Ollama) | D04 ve ek kontroller | CPU'da çok yavaş |
| RTMW-x | Daha ayrıntılı iskelet, isteğe bağlı | Önerilir |

Hepsi tek komutla iniyor: `python research/analysis/setup_local_models.py --download all`

## Senaryo üretimi

Kullanıcı yaş grubunu, davranışları, ortamı ve oyuncakları seçiyor. Gemini ortak bir başlangıç ve çocuğun verebileceği farklı tepkilere göre ayrılan dallar yazıyor. Kullanıcı metni düzeltip onayladıktan sonra senaryo bir dallanma grafına, ardından klip planına dönüşüyor. Kliplere video eşlenince senaryo uygulamada oynatılabiliyor.

Gemini'ye kart belgelerinin tamamını vermiyoruz. [`retriever.js`](backend/rag/retriever.js), [`clinical_knowledge_base.json`](backend/rag/clinical_knowledge_base.json) dosyasından yalnızca seçilen kartın ve yaşın kurallarını alıp isteme ekliyor. Bunun nedeni aşağıda.

Geliştirme modunda 26 sahnelik uzun senaryolar da üretilebiliyor: 6 hazırlık, 11 uyaran ve 9 kapanış sahnesi, her biri 8 saniye. Sunucu bu senaryolarda sahnelerin birbirini tutup tutmadığını da kontrol ediyor.

## Sentetik video

Gerçek çocuk videosu bulmak hem zor hem de etik açıdan hassas. Bu yüzden eğitim ve deneme videolarını kendimiz üretiyoruz. Her davranış için ayrı ayrı "gözlendi", "gözlenmedi" veya "belirsiz" seçilebiliyor.

Gemini sahne planını yazıyor, başlangıç görseli FLUX.2 Pro ile üretiliyor ya da kullanıcı kendi görselini yüklüyor. HappyWan videoyu parça parça oluşturuyor; her parça bir öncekinin son karesinden devam ediyor. FFmpeg parçaları birleştiriyor. Toplam süre 45 ile 180 saniye arasında olabiliyor.

Üretim ücretli. Aralık 2026 fiyatlarıyla 90 saniyelik 480p video yaklaşık 4,50 dolar tutuyor. Uygulama ücreti önceden gösteriyor ve onay almadan istek göndermiyor. Sunucuda ayrıca toplam ve proje başına harcama tavanı var.

Çok sayıda videoyu komut satırından üretmek ve konuşma, ses tutarlılığı, ekranda istenmeyen yazı gibi sorunları denetlemek için [`uretim_hatti/`](uretim_hatti/BENIOKU.md) klasöründeki araçları kullanıyoruz.

## Neden böyle yaptık?

**Modele bütün kartları vermek işe yaramadı.** 15 Kasım 2026'da dört yöntemi 96 istekle karşılaştırdık ve istenen tepki profilinin (tipik, atipik, sınırda) senaryoda tutturulup tutturulmadığına baktık. Kural vermeden oran %66,7'ydi. Tek kart metni de bütün kart metinleri de %62,5'te kaldı. Yalnızca ilgili kartın yaşa göre seçilmiş kurallarını verince 22 çıktının 22'si istenen profildeydi. Diğer yöntemler neredeyse hep "sınırda" isteklerinde hata yaptı, çünkü model saniye sınırlarını görmüyordu. Ayrıntılar [deney raporunda](Deney%20Raporlar%C4%B1/2026-11-15/).

**Baş dönüşünde tek yöntem yetmedi.** Optik akış çok hızlıydı ama başın yer değiştirmesini dönmeden ayıramadı. 6DRepNet360 yandan görünen yüzde iyi çalıştı, fakat denediğimiz GPU'suz sunucuda kare başına bir saniyeden uzun sürdü. Şimdi hızlı olan MediaPipe sürekli çalışıyor, 6DRepNet360 yalnızca yüz kaybolduğunda kullanılıyor. Karşılaştırmanın tamamı [`headpose_benchmark/`](headpose_benchmark/README.md) klasöründe.

**GPU'yu ayrı düşündük.** GPU'lu sunucuyu sürekli açık tutmak pahalı. Lightning AI'da saatlik ücretli bir T4 denedik. GPU ve Ollama olmadan yedi davranış için sonuç alabilirken, T4 ve Ollama ile on davranışın hepsi için sonuç aldık. Bu yüzden VDS'i sürekli açık tutup yalnızca analizi Lightning'e gönderecek bir düzen hazırladık.

## Kurulum

Her şeyin tek makinede çalışması için NVIDIA GPU'lu bir Ubuntu 24.04 sunucu en kolay yol:

```bash
git clone https://github.com/Mustafa-Pektas/norogelisimsel-farkindalik-platformu.git /tmp/norogelisim-setup
sudo bash /tmp/norogelisim-setup/deployment/unified-server/install_ubuntu.sh --gpu
```

Betik bitince `/opt/norogelisim/app/backend/.env` dosyasına erişim anahtarı ve API anahtarları yazılıyor. Kurulumun eksiği olup olmadığını şu komut söylüyor:

```bash
sudo -u norogelisim bash -lc "cd /opt/norogelisim/app/backend && npm run server:check"
```

Alan adı, HTTPS, güvenlik duvarı ve servis ayarları dahil bütün adımlar [Genel Devreye Alma Kılavuzu](docs/GENEL_DEVREYE_ALMA_VE_SUNUCU_KILAVUZU.md)'nda ([Word sürümü](docs/GENEL_DEVREYE_ALMA_VE_SUNUCU_KILAVUZU.docx)).

### GPU'suz VDS ve Lightning AI

Sunucuda GPU yoksa betik `--cpu` ile çalıştırılıyor. Bu durumda D04, bakış ve nesne kontrolü kapalı kalıyor. On kartın tamamı için analiz Lightning AI'daki GPU'ya yönlendirilebiliyor; adımlar ve betikler [`deployment/lightning/`](deployment/lightning/README.md) klasöründe.

Telefondan doğrudan Lightning'e bağlanarak analiz yapmayı 27 Aralık 2026'da denedik ve çalıştı. Aynı gün video üretimini de oradaki sunucuda açtık; ikisi aynı adres ve aynı erişim anahtarıyla kullanılıyor. Videoyu Fal.ai ürettiği için üretim sırasında GPU gerekmiyor. İsteklerin VDS üzerinden Lightning'e gitmesi için gereken ayarı hazırladık ama henüz gerçek bir VDS'te denemedik.

### Windows'ta geliştirme

Node.js 24, Python 3.11, FFmpeg ve Flutter 3.47.5 gerekiyor.

```powershell
git clone https://github.com/Mustafa-Pektas/norogelisimsel-farkindalik-platformu.git
cd norogelisimsel-farkindalik-platformu

# Python analiz ortamı (GPU yoksa cu124 yerine cpu yazın)
python -m venv .venv_analysis
.\.venv_analysis\Scripts\Activate.ps1
pip install torch torchvision --index-url https://download.pytorch.org/whl/cu124
pip install -r research\analysis\requirements.txt
python research\analysis\setup_local_models.py --download all --models-dir .\local_models --print-env

# Backend
cd backend
npm ci
copy .env.example .env
# Devam etmeden .env dosyasını açın: BACKEND_MODE=development yapın,
# yukarıda ekrana yazdırılan model yollarını ekleyin
npm run server:check
npm start
```

### Uygulamayı çalıştırma

```bash
cd mobile_skeleton
flutter pub get
flutter run

# Telefona kurulacak APK
flutter build apk --release --dart-define=SCENARIO_SERVER_URL=https://api.alanadiniz.com
```

APK `mobile_skeleton/build/app/outputs/flutter-apk/app-release.apk` konumunda oluşuyor. Sunucu adresi ve erişim anahtarı uygulamanın içinden giriliyor ve uygulamanın ayarlarında, şimdilik şifrelenmeden saklanıyor. Anahtarı APK'ya gömmeyin, başkasının telefonuna girdiyseniz işiniz bitince silin.

## Backend API

| Uç nokta | Görev |
|---|---|
| `GET /health` | Sunucu açık mı? |
| `GET /api/auth/verify` | Erişim anahtarı geçerli mi? |
| `POST /api/analysis/jobs` | Video yükler, analizi başlatır |
| `GET /api/analysis/jobs/:id` | Analizin durumu |
| `GET /api/analysis/jobs/:id/result` | Sonuç |
| `GET /api/analysis/jobs/:id/annotated-video` | İşaretli video |
| `DELETE /api/analysis/jobs/:id` | Analizi iptal eder |
| `POST /api/generate-scenario-input` | Senaryo üretir |
| `POST /api/generate-clip-plan` | Senaryodan klip planı çıkarır |
| `POST /api/compare-scenario` | Bilgi verme yöntemlerini karşılaştırır |
| `/api/video-production/*` | Video projesi, fiyat, onay, üretim ve arşiv |

`BACKEND_MODE=deployment` iken `/health` dışındaki her istek kimlik doğrulaması istiyor ve bu listede olmayan yollar kapanıyor. Geliştirme modunda `POST /api/generate-scenario` ve `POST /api/analyze-video` da açık. Ayarların hepsi açıklamalarıyla [`backend/.env.example`](backend/.env.example) dosyasında.

## Testler

`main` ve `entegrasyon` dallarına gelen her değişiklikte GitHub Actions testleri çalıştırıyor. 27 Aralık 2026 itibarıyla backend'de 294, Python analizinde 140, mobil uygulamada 543 test var. Yerelde çalıştırmak için:

```bash
cd backend && npm test
python -m unittest research.analysis.test_autonomous_analysis      # depo kökünde
cd mobile_skeleton && flutter analyze && flutter test
```

Bu testler yazılımın doğru çalıştığını kontrol ediyor. Analizin klinik doğruluğu hakkında bir şey söylemiyorlar.

## Eksikler ve dikkat edilecekler

Sistemi klinik olarak doğrulamadık. Bunun için uzmanların etiketlediği gerçek videolar ve eşiklerin kalibrasyonu gerekiyor.

Yüz görünmüyorsa, ışık kötüyse, kamera hareket ediyorsa ya da ses anlaşılmıyorsa bazı kartlar değerlendirilemiyor. Sunucu aynı anda tek video analiz ediyor ve 10 dakikayı aşan analizi durduruyor. Sentetik videolarda planlanan davranış her zaman istendiği gibi çıkmıyor; kullanmadan önce izlemek gerekiyor. Gemini ve Fal.ai'daki yoğunluk veya kota da üretimi aksatabiliyor.

Gerçek çocuk videosu kullanılacaksa önce veli izni ve gerekli kurum onayları alınmalı. Analiz kendi sunucunuzdaki modellerle yapılıyor, ancak Lightning AI ve ngrok kullanıldığında video bu şirketlerin altyapısından geçiyor. Çocuk videoları, `.env` dosyaları, API anahtarları ve `backend/data/` klasörü depoya eklenmemeli.

## Klasörler ve belgeler

| Klasör | İçerik |
|---|---|
| `backend/` | Node.js API, karar kuralları, senaryo ve video üretimi |
| `research/analysis/` | Uygulamanın kullandığı video analizi |
| `research/d01/` | İsme tepki için önceki araştırma ve değerlendirme araçları |
| `headpose_benchmark/` | Baş yönü, bakış ve davranış yöntemlerinin karşılaştırması |
| `mobile_skeleton/` | Flutter uygulaması ([README](mobile_skeleton/README.md)) |
| `uretim_hatti/` | Toplu video üretimi ve kalite kontrol |
| `deployment/` | Sunucu kurulumu (`unified-server/`) ve Lightning (`lightning/`) |
| `docs/` | Kurulum kılavuzu ve teknik belgeler |

`deployment/` altındaki D01 klasörleri eski denemelerden kalma, güncel kurulumda kullanılmıyor.

Projenin gelişimi [Haftalık Raporlar](Haftal%C4%B1k%20Raporlar/) klasöründe, tasarım belgeleri `tasarım/` altında. Avrupa'daki benzer 58 projeyi [CORDIS araştırmasında](CORDIS%20Ara%C5%9Ft%C4%B1rmas%C4%B1/) inceledik. Kartların kaynakları için [RAG Kaynak ve Klinik Dayanaklar](RAG_KAYNAK_VE_KLINIK_DAYANAKLAR.md), senaryo sözleşmesi ve deney ayrıntıları için [backend belgesi](backend/README.md) okunabilir.

## Kaynaklar

Tam kaynakça [literatur/README.md](literatur/README.md) dosyasında. En çok yararlandıklarımız:

- İsme tepki ve bilgisayarlı görü: [Campbell ve ark., 2019](https://pubmed.ncbi.nlm.nih.gov/29595333/), [Miller ve ark., 2017](https://pubmed.ncbi.nlm.nih.gov/28162768/), [Nadig ve ark., 2007](https://pubmed.ncbi.nlm.nih.gov/17404135/)
- Bakışın hedefi: [Deng ve ark., AAAI 2026](https://ojs.aaai.org/index.php/AAAI/article/view/41177)
- Ev videosundan analiz: [Kim ve ark., 2025](https://www.nature.com/articles/s41746-025-01993-5)
- Ortak dikkat ve iletişim: [Mundy ve ark., 2007](https://pubmed.ncbi.nlm.nih.gov/17517014/), [CSBS DP](https://brookespublishing.com/wp-content/uploads/2012/06/csbs-dp-itc.pdf)
- Gelişim basamakları ve tarama: [CDC](https://www.cdc.gov/act-early/milestones/index.html), [M-CHAT-R/F](https://www.mchatscreen.com/), [Robins ve ark., 2014](https://pmc.ncbi.nlm.nih.gov/articles/PMC3876182/)
- Sentetik insan hareketi videosu: [Knapp ve Bohacek, 2025](https://arxiv.org/abs/2506.09411)
- LLM ile dallanmalı anlatı: [GENEVA, 2024 sürümü](https://arxiv.org/abs/2311.09213)
