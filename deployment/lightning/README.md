# Lightning AI ile GPU'lu video analizi

Video analizinin 10 davranış kartının tamamını (`D01–D10`) değerlendirebilmesi için GPU gerekir. GPU'lu sunucu kiralamak pahalı olduğundan analiz, yalnızca gerektiğinde açılan bir Lightning AI Studio üzerinde çalıştırılır.

## İki kullanım biçimi

| | Doğrudan Lightning | VDS + Lightning |
|---|---|---|
| Uygulamaya girilen adres | ngrok adresi | VDS'in alan adı |
| VDS'in görevi | Yok | Senaryo, video üretimi, arşiv; analizi Lightning'e iletir |
| Lightning'in görevi | Backend, video analizi ve istenirse video üretimi | Yalnızca video analizi |
| Durum | **27 Aralık 2026'da telefondan denendi** | **Hazırlandı, gerçek VDS'te henüz denenmedi** |

```
Doğrudan:   Telefon ──► ngrok ──► Lightning (T4)

VDS ile:    Telefon ──► VDS (Caddy)
                          ├─ /api/analysis/* ──► ngrok ──► Lightning (T4)
                          └─ diğer istekler  ──► VDS'teki backend
```

VDS'li düzende uygulama ngrok'a doğrudan bağlanmaz. Bazı kurum ağları ngrok'u engellediği için bu ayrıca işe yarar.

## 1. Lightning kurulumu (bir kez)

Kurulumu ücretsiz CPU makinesinde yapın; GPU'ya yalnızca analiz için geçin. Studio terminalinde:

```bash
git clone --depth 1 --branch main https://github.com/Mustafa-Pektas/norogelisimsel-farkindalik-platformu.git ~/norogelisim/app
cp ~/norogelisim/app/deployment/lightning/{ac.sh,lightning_kur.sh} ~/
bash ~/lightning_kur.sh kur     # sistem paketleri, Node.js, Python paketleri, modeller, .env
bash ~/lightning_kur.sh vlm     # Ollama ve qwen2.5vl:3b (D04 için şart, D06–D10 için ek kontrol)
bash ~/ac.sh kur                # ngrok token'ını ve sabit adresi sorar
```

- ngrok için ücretsiz hesap açın. Token **Your Authtoken**, sabit adres **Domains** sayfasındadır.
- `kur`, rastgele bir `TEAM_ACCESS_KEY` üretir. Değer `~/norogelisim/app/backend/.env` içindedir; uygulamaya bu anahtar girilir.
- 6DRepNet360 indirilemezse (kaynak site zaman zaman HTTP 503 döndürüyor) kurulum onsuz devam eder. Dosyayı sonradan `~/norogelisim/models/` içine `6DRepNet360_Full-Rotation_300W_LP+Panoptic.pth` adıyla koyun.

## 2. Her kullanımda

1. Studio'yu açın, **Switch to GPU** bölümünden **1 × T4** seçin. Sıra beklemek gerekebilir.
2. `bash ~/ac.sh` çalıştırın ve `HAZIR: https://...` satırını bekleyin.
3. İş bitince Studio'yu kapatın. T4 açık kaldığı sürece ücret yazar (Aralık 2026'da yaklaşık 0,55 $/saat).

GPU'yu ilk kez denerken `bash ~/lightning_kur.sh gpu-test` çalıştırın. Modeller 8/9 hazır görünmelidir; eksik olan RTMW-x isteğe bağlıdır.

### Video üretimini de burada çalıştırmak

Kurulumda video üretimi kapalıdır. Açmak için bir kez:

```bash
cp ~/norogelisim/app/deployment/lightning/uretim.sh ~/
bash ~/uretim.sh ac        # Fal ve Gemini anahtarlarını, harcama tavanını sorar
```

Betik anahtarları ücretsiz bir sorguyla dener, üretimi açıp sunucuyu yeniden başlatır. Açılamazsa önceki ayarlara döner. Analiz ve üretim aynı adresi ve aynı ekip anahtarını kullanır.

- `bash ~/uretim.sh yenile`: Fal fiyat bilgisini yeniler. Bilgi 24 saat geçerlidir, süresi dolunca yeni üretim başlatılamaz.
- `bash ~/uretim.sh kapat`: üretimden önceki ayarlara döner, üretilen videoları silmez.
- Videoyu Fal.ai ürettiği için üretimde CPU makinesi yeterlidir. On kartlık analiz için T4 gerekir.
- Üretim sürerken Studio'yu kapatmayın ve makine değiştirmeyin; sonuç ancak sunucu yeniden açılınca alınır.
- Ekip anahtarını bilen herkes tavana kadar harcama yapabilir. Tavanı düşük tutun, anahtarı paylaşmayın.
- Gemini anahtarı girilmezse hazır şablon ve elle yüklenen başlangıç görseli kullanılır.

## 3. VDS bağlantısı

1. VDS'i ana kılavuzdaki gibi kurun: `install_ubuntu.sh --cpu` ([kılavuz, Bölüm 4](../../docs/GENEL_DEVREYE_ALMA_VE_SUNUCU_KILAVUZU.md)).
2. VDS'teki `/opt/norogelisim/app/backend/.env` dosyasında `TEAM_ACCESS_KEY` değerini Lightning'dekiyle **aynı** yapın.
3. `unified-server/Caddyfile` yerine bu klasördeki [`Caddyfile`](Caddyfile) dosyasını kullanın; alan adını ve ngrok adresini kendinize göre değiştirin.
4. Uygulamaya yalnızca VDS adresini girin ve bir videoyu baştan sona analiz ederek deneyin.

Lightning kapalıyken video analizi çalışmaz, uygulamanın kalanı VDS üzerinden çalışmaya devam eder.

## Sorun giderme

| Görünen | Çözüm |
|---|---|
| `TÜNEL AÇILMADI` | `pkill -x ngrok; sleep 2; bash ~/ac.sh` |
| `SUNUCU AÇILMADI` veya analiz hatası | `tail -20 ~/sunucu.log` |
| `libGLESv2.so.2: cannot open shared object file` | `sudo apt-get install -y libgles2 libegl1` |
| `uretim.sh` anahtarı kabul etmiyor | Anahtarı yeniden kopyalayın, Ctrl+V yerine Ctrl+Shift+V veya sağ tık ile yapıştırın |
| Üretimde `price_expired` | `bash ~/uretim.sh yenile` |
| Tarayıcıda `ERR_NGROK_3200` | Studio veya ngrok kapalı ya da adres yanlış yazılmış |
| D04 ve bazı davranışlar çıkmıyor | T4'te olduğunuzu ve `vlm` adımını yaptığınızı kontrol edin; CPU'da bakış, nesne ve Ollama modelleri kapalıdır |
| Kurum ağından bağlanılamıyor | Ağ ngrok'u engelliyor olabilir; mobil veriyle deneyin |

## Sınırlar

- Ücretsiz planda Studio 10 dakika boş kalınca uyur; uyuyunca sunucu ve bağlantı kapanır.
- Sunucu aynı anda tek video analiz eder.
- ngrok'un ücretsiz planında aylık 1 GB veri çıkışı sınırı vardır.
- Whisper CPU'da çalıştırılır; Studio'daki PyTorch CUDA 13 ile geldiği için Whisper'ın CUDA 12 bekleyen altyapısıyla uyumsuz olabilir.
- Gerçek çocuk videosu yüklemeden önce verinin üçüncü taraf sunuculardan (Lightning, ngrok) geçtiğini ve gerekli izinleri dikkate alın.
