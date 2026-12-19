# İsme Tepki Analizi

24 FPS videolarda seslenmeye yönelme, baş hareketinin durması ve başın
başlangıç pozuna dönmesi için olay adayları çıkarır. Video raporunda baş
kutusu, baş yönü, hedef tahmini ve olay zamanları gösterilir.

Bu kılavuzdaki komutları `Isme_Tepki_GitHub/` klasöründen çalıştır.

## Kurulum

Windows ve 64 bit Python 3.9 ile PowerShell örneği:

```powershell
python -m venv .venv
& '.\.venv\Scripts\python.exe' -m pip install -r requirements.txt
```

Baş pozu modelleri CUDA destekli PyTorch ve TorchVision ile GPU’da
çalışabilir. Çalıştırma sırasında `--head-pose-device cuda` veya
`--head-pose-device cpu` seçilebilir. [PyTorch sürümleri](https://pytorch.org/get-started/previous-versions/)

## Model dosyalarını hazırlama

`optik_akis.ornek.json`, DirectMHP ve isteğe bağlı 6DRepNet360
karşılaştırmasının dosya yollarını tanımlar.

1. DirectMHP-S CMU-HPE ağırlığını ve belirtilen kaynak sürümünü indir.
   Dosyaları `third_party/` altında tutabilirsin. [Resmî DirectMHP kaynağı](https://github.com/hnuzhy/DirectMHP/tree/a51b06bc34ed4202a9e9d1aad1c1cac9b6de05d0) · [CMU-HPE ağırlığı](https://huggingface.co/HoyerChou/DirectMHP/blob/main/cmu_s_1280_e200_t40_lw010_best.pt)
2. Ağırlığı analiz biçimine aktar. Örnekte kaynak klasörünün adı `DirectMHP`.

   ```powershell
   & '.\.venv\Scripts\python.exe' -m pip install pandas==2.2.3 seaborn==0.13.2 'setuptools<81'
   & '.\.venv\Scripts\python.exe' -B scripts/export_directmhp.py --source third_party/DirectMHP --weights third_party/cmu_s_1280_e200_t40_lw010_best.pt
   ```

3. 6DRepNet360 karşılaştırması için Full Rotation ağırlığını
   `6drepnet360_denemesi/` klasörüne koy. Yalnız DirectMHP kullanacaksan ayar
   dosyasından `head_pose.repnet360` satırını çıkar. [6DRepNet360 model kaynağı](https://github.com/thohemp/6DRepNet360)

Gaze-LLE ve DINOv2 ağırlıkları ilk görüntü ölçümünde model yükleyicisi
tarafından alınır. [Model kaynakları](ses_yonelme/THIRD_PARTY.md)

## Kendi videonu analiz etme

`Isme_Tepki_GitHub/` klasörüne `video.mp4` koy. Aşağıdaki çağrı zamanlarını ve ismi kendi videona
göre düzenle. İlk komut sahne bölgelerini seçmeni ister. İkinci komut her
çalıştırmada ayrı bir rapor ve `isaretli_video.mp4` üretir.

```powershell
& '.\.venv\Scripts\python.exe' -B ses_yonelme/select_regions.py --video video.mp4 --output isme_tepki/sahne.json --call-start 1.0 --call-end 1.8 --name Deniz
& '.\.venv\Scripts\python.exe' -B isme_tepki/analiz.py --config isme_tepki/optik_akis.ornek.json
```

İsim zamanlarını Faster-Whisper ile aramak için `audio_label_tool/requirements.txt`
bağımlılıklarını kur ve analiz ayarına `"calls": []` ile birlikte
`"audio": {"name": "Deniz", "language": "tr", "model": "small"}` ekle.

## Testler

```powershell
& '.\.venv\Scripts\python.exe' -B -m unittest discover -s isme_tepki/tests -q
```

## D02 hedefe yönelme pilotu

MP4 yolunu vererek çalıştır. Pilot, sabit kameralı ve sabit kare hızlı
bir sahnede yetişkinin kadrajda çocuğun sağında oturduğu düzeni kullanır. İlk iki
saniye içinde iki yüzü otomatik arar ve yetişkinin elini kol takibiyle eşleştirir.
Belirgin bir mavi nesneyi ve kırmızı oyuncak arabayı renk ve şekilden tespit eder.
İşaret iki nesneye de uyuyorsa sonuçta belirsiz olarak görünür.
Sabit mavi nesne art arda iki gözlemle tanınır. Daha sonra görüntüdeki renk
bileşeni aynı konumda görünmeye devam ettiği sürece izlenir.

```powershell
& '.\.venv\Scripts\python.exe' -B -m hedefe_yonelme --video 'C:\Videolar\ornek.mp4'
```

Her çalıştırma `outputs/d02/` altında yeni bir klasör açar. `isaretli_video.mp4`
işareti, nesneleri ve ölçülebilen bakış hedefini görüntü üzerinde gösterir. Varsa
kaynak sesi korur. `isaretler.json` olayın başlangıç, bitiş ve doğrulama zamanını,
işaret edilen nesneyi, çocuğun ilk bakış hedefini ve varsa gecikmeyi ayrı tutar.
Gözlenemeyen zaman sınırları `null` kalır. Olumsuz yönelme sonucu için gözlem
penceresinin ve bakış ölçümünün yeterli olması gerekir.
Yetişkinin yüzü kısa süre kaybolduğunda görünür nesnelerle bakış ölçülebilir.
İşaret edilen nesnenin görünmediği kareler o nesneye yönelme kararına katılmaz.

Bakış için D01'deki Gaze-LLE modeli kullanılır. İlk çalıştırmada model yükleyicisi
ağırlıkları indirebilir. Yükleme başarısızsa `model_unavailable` durumu yazılır ve
işaret, nesne ve mevcut baş pozu ölçümleri raporda kalır. `--no-gaze` yalnızca
işaret ve nesne ölçümü yapar. Renk ve zaman eşikleri ilk pilot ayarlarıdır.

```powershell
& '.\.venv\Scripts\python.exe' -B -m unittest discover -s hedefe_yonelme/tests -q
```

## D03 istemek için işaret etme pilotu

D03, aynı el ve parmak algılayıcısıyla çocuğun işaret başlangıcını ve bitişini ölçer.
Pilot için sabit kameralı, sabit kare hızlı bir MP4 kullan. Çocuk solda, yetişkin sağda
otursun. Elin ve iki yüzün göründüğü bir kadrajda, belirgin mavi bir oyuncağı yetişkinin
tarafına, çocuğun erişemeyeceği bir yere koy. Oyuncak yüzlerden daha aşağıda ve
görüntüdeki tek belirgin mavi nesne olsun. Yetişkin beklerken çocuk oyuncağa işaret ederse, sistem parmak
doğrultusunu görünen oyuncakla eşleştirir. Başlangıcın ölçümü için klip işaret başlamadan
önce çocuğun rahat el konumunu da içersin.

```powershell
& '.\.venv\Scripts\python.exe' -B -m hedefe_yonelme --behavior d03 --video 'C:\Videolar\ornek.mp4'
```

`outputs/d03/` altında işaretli video ve `isaretler.json` kaydedilir. Olaylarda
`actor_id: child`, gözlenen zamanlar ve eşleşen hedef bulunur. Hedef görünmezse veya
eşleşme doğrulanamazsa `target_id` boş kalır. `request_context: not_assessed`, oyuncağa
ilginin, erişilebilirliğin ve isteme bağlamının insan gözlemiyle değerlendirilmesi
gerektiğini belirtir. `no_pointing_detected`, klipte algılayıcının işaret adayı
bulmadığını bildirir. Erişilemeyen oyuncağa işaret etme ve açık elle uzanma, pilot
doğrulamasında aynı kadrajla kaydedilebilecek iki karşılaştırma örneğidir.
