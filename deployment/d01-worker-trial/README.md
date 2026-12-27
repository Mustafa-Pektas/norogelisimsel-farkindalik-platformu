# Bağımsız HTTPS D01 worker deneme paketi

Hazırlık tarihi: 21 Kasım 2026. Bu dosyadaki sunucuya yazan komutlar henüz uygulanmadı.
Hedef: **https://31.77.69.171:18486 → 127.0.0.1:18086**. Her iki port adaydır: SSH reddedildiği için sunucuda boş oldukları henüz doğrulanmadı. `install.sh` port doluysa durur. Mevcut 80/443, 18081, eski pilotlar, kaynak/model klasörleri ve servisleri değiştirilmez.

Güncel dış kontrol: güvenilen Let's Encrypt YE1 sertifikası IP SAN `31.77.69.171`, 19 Kasım–26 Kasım 2026 04:14:15 UTC. HTTPS 443 pilot GET anahtarsız 401; worker yolu ve health 404. HTTP 80 pilot 401, panel metrics 200; HTTP'den HTTPS'e genel yönlendirme yok. Yeni port doğrudan HTTPS sunar; HTTP anahtar gönderimi kullanılmaz. Korumasız mevcut panel bu pakette yoktur. Mevcut servislere ait iç yönlendirme/port kayıtları 20 Kasım kanıtıdır, güncel sayılmaz.

## 1. Yerel paket ve salt okunur ön kontrol

```powershell
python deployment/d01-worker-trial/build.py
$sshKey = 'C:/Users/M.T/.ssh/norogelisim_mertcan'
Get-Content -Raw deployment/d01-worker-trial/preflight.sh | ssh -i $sshKey -o BatchMode=yes mertcan@31.77.69.171 sh -s
```

Mevcut anahtarla 21 Kasım kontrolü `Permission denied (publickey,password)` verdi; SSH agent yok. Devam için gereken tek erişim listesi: **mertcan@31.77.69.171 tarafından kabul edilen SSH kimliği/anahtar yolu ve hedefli sudo okuma yetkisi**. Anahtar/parolayı sohbet, log veya paket içine koymayın. Erişim sağlanınca yukarıdaki ön kontrol, mevcut HTTPS servisinin yalnız gizli olmayan yönlendirme ayarları ve sertifika dosya yolları incelenmelidir; `systemctl show Environment`, `.env`, özel anahtar içeriği veya tam süreç argv dökümü alınmamalıdır. `sudo` engeli varsa gereken komutu ve yetkiyi ayrıca belirleyin.

## 2. Dosya taşıma ve kurulum (sonradan onayla uygulanır)

Yerel arşiv `outputs/d01_worker_deploy_20261121/d01-worker-trial.tar.gz`; SHA256SUMS ve dosya manifesti aynı dizindedir. Beyaz listeyle paketlenir: gerekli backend modülleri, iki API preflight Python/protokol dosyası ve bu dağıtım dosyaları. `.env`, `panel`, `preload`, modeller, node_modules ve videolar dahil değildir. Windows worker mevcut yerel depodan çalışır, sunucuya GPU ortamı taşınmaz.

```powershell
scp -i $sshKey outputs/d01_worker_deploy_20261121/d01-worker-trial.tar.gz outputs/d01_worker_deploy_20261121/SHA256SUMS mertcan@31.77.69.171:/home/mertcan/
ssh -i $sshKey mertcan@31.77.69.171
```

Linux'ta (ilk kurulum, mevcut dizin varsa durur):

```sh
cd /home/mertcan
sha256sum -c SHA256SUMS
mkdir d01-worker-trial-20261121
tar -xzf d01-worker-trial.tar.gz -C d01-worker-trial-20261121
cd d01-worker-trial-20261121
# Ön kontrolde doğrulanan güncel .crt/.key DOSYA YOLLARINI girin; içeriklerini yazmayın.
read -r D01_CERT
read -r D01_CERT_KEY
sudo env D01_CERT="$D01_CERT" D01_CERT_KEY="$D01_CERT_KEY" sh deployment/d01-worker-trial/install.sh
sudo systemctl start norogelisim-d01-worker-trial.service
sudo systemctl start norogelisim-d01-worker-trial-tls.service
sudo ufw allow 18486/tcp comment 'D01 worker trial HTTPS'
```

`install.sh` Node ≥22, Caddy ikilisi, boş portlar, sertifika IP eşleşmesi/en az 24 saat ömrü, key eşleşmesi ve Caddy yapılandırmasını kontrol eder. Sunucudaki mevcut Node/Caddy sürümleri erişim olmadığı için doğrulanamadı; ikili eksikse kurulum yapmadan durur. Ayrı release dizinine lockfile ile `npm ci --omit=dev --ignore-scripts` uygular. Çalışma deposu `/var/lib/norogelisim-d01-worker-trial/jobs`; ayarlar `/etc/norogelisim-d01-worker-trial/api.env` (root:600). İki bağımsız rastgele anahtar sunucuda üretilir; ekrana basılmaz. Telefon ve worker'a kurumun parola yöneticisi üzerinden ayrı ayrı aktarın; root dosyasını yönetmek için `sudoedit /etc/norogelisim-d01-worker-trial/api.env` kullanın. Mobil anahtar yalnız telefona, worker anahtarı yalnız GPU makinesine verilir. Bu dosyayı veya anahtarları loglamayın.

Değişecek/yeni sunucu dosyaları: `/opt/norogelisim-d01-worker-trial/app/{backend,research}`, `/etc/norogelisim-d01-worker-trial/{api.env,Caddyfile}`, `/etc/systemd/system/norogelisim-d01-worker-trial{,-tls}.service`; systemd'ye ait iki ayrı StateDirectory. Mevcut Caddyfile, servis, `.env` ve sertifika dosyaları değiştirilmez. Firewall'da yalnız yeni 18486/tcp kuralı eklenir; sağlayıcı firewall'ında da bu port gerekebilir. API portu dışa açılmaz. Otomatik açılış ancak kabulden sonra iki deneme birimi için `systemctl enable` ile seçilir.

TLS birimi mevcut sertifikayı systemd LoadCredential ile salt okunur alır; anahtarı paketlemez/kopyalamaz. Sertifika 26 Kasım'da bittiği için mevcut yenileme işleminin çalıştığı ve yenilemeden sonra **yalnız deneme TLS biriminin** yeniden başlatıldığı doğrulanmalıdır (`sudo systemctl restart norogelisim-d01-worker-trial-tls.service`). Bu paket mevcut sertifika yenilemesini veya 443 servisini değiştirmez. Güncel sertifika yolu/ömrü uygun değilse kurulum durur; bu koşul çözülmeden telefon kabulüne geçilmez.

## 3. Windows GPU worker ve telefon

Windows'tan çıkış TCP 18486 → 31.77.69.171; giriş portu/ev router yönlendirmesi gerekmez. HTTPS sertifika doğrulaması açık kalır; `-k`, development veya sertifika atlatma değişkeni kullanılmaz. Kurum proxy/firewall'ı bu HTTPS çıkışına ve uzun video yüklemelerine izin vermelidir.

```powershell
curl.exe --fail --silent --show-error https://31.77.69.171:18486/health
# Ayrı worker anahtarı gizli istemle alınır; stdout'ta anahtar yoktur.
.\deployment\d01-worker-trial\worker.ps1 *> outputs/d01_https_trial_worker.log
```

Worker betiği mevcut doğrulanmış Windows Python/model yollarını ayarlar, `cuda/int8_float16` ses ve zorunlu CUDA Stride4 kullanır; kontrollü runner ve NODE_OPTIONS devre dışıdır. Terminali açık tutun; kapatmak için Ctrl+C. Telefon, worker'ın Windows IP'sini bilmez.

Telefonda normal **Video Analizi → D01** formundaki sunucu adresine `https://31.77.69.171:18486`, erişim anahtarına yalnız mobil anahtarı girin. Mevcut adres alanı derleme varsayılanı `D01_PILOT_SERVER_URL` değerini geçersiz kılabilir. İstenirse sonraki normal cihaz derlemesinde `flutter run -d TELEFON_ID --dart-define=D01_PILOT_SERVER_URL=https://31.77.69.171:18486` kullanılır; anahtar dart-define içine yazılmaz. Genel senaryo API adres ayarı ayrı bir ayardır.

## 4. Bağlantı kontrolü ve kablosuz fiziksel telefon kabulü

Servis açıldıktan sonra (model işi oluşturmadan):

```sh
sudo systemctl is-active norogelisim-d01-worker-trial.service norogelisim-d01-worker-trial-tls.service
ss -Hlnt | grep -E ':(18086|18486)\b'
curl --fail --silent --show-error https://31.77.69.171:18486/health
# Bunlar anahtarsızdır; iki 401 ve iki 404 beklenir.
curl -s -o /dev/null -w '%{http_code}\n' https://31.77.69.171:18486/api/pilot-d01/jobs/00000000-0000-4000-8000-000000000000
curl -s -o /dev/null -w '%{http_code}\n' -X POST https://31.77.69.171:18486/api/d01-worker/claim
curl -s -o /dev/null -w '%{http_code}\n' https://31.77.69.171:18486/__panel/metrics
curl -s -o /dev/null -w '%{http_code}\n' https://31.77.69.171:18486/api/generate-scenario-input
```

Sonraki onaylı kabul: (1) Worker'ı başlatın, fiziksel telefonda USB/tünel gerektirmeyen Wi-Fi veya mobil veri bağlantısını kullanın. (2) D01 formuna HTTPS adresi/mobil anahtarı girin. (3) Mevcut Video2, hedef yüz ve Deniz ile **tek** iş gönderin. (4) API/worker completed, yüklenen video SHA256 ve API jobId eşleşmesini, gerçek CUDA düğümleri/6D çağrılarını, ses cuda/int8_float16 kaydını kontrol edin; not_found ise zamanlar null kalmalıdır. (5) API job dosyaları ve Windows worker ham sonucu/profiliyle kanıtı kaydedin. Bu görevde bu kabul veya yeni GPU analizi çalıştırılmadı.

## 5. Geri alma

Önce telefonda yeni iş göndermeyi durdurun, etkin işi bitirin/iptal edin, Windows worker'ı Ctrl+C ile kapatın. Ardından yalnız deneme birimlerini durdurun:

```sh
sudo systemctl disable --now norogelisim-d01-worker-trial-tls.service norogelisim-d01-worker-trial.service
sudo ufw delete allow 18486/tcp
# Yalnız bu paketin eklediği iki birim kaldırılır. Veri ve sırlar inceleme için korunur.
sudo rm /etc/systemd/system/norogelisim-d01-worker-trial.service /etc/systemd/system/norogelisim-d01-worker-trial-tls.service
sudo systemctl daemon-reload
```

Firewall silme komutunu yalnız bu kurulumda yeni eklenen kural için çalıştırın; önceden var olan kuralı koruyun. Sağlayıcı firewall'ına eklenmiş deneme kuralını kaldırın; telefondaki D01 adresini eski değerine alın. `/opt`, `/etc` ve `/var/lib` altındaki deneme dosyaları ayrıca onay verilmeden silinmez. Mevcut 80/443 ve pilot servislerine geri dönüş değişikliği gerekmez.
