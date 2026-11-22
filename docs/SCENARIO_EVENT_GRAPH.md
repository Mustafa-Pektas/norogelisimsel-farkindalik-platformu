# Senaryoya göre olay grafı — 22 Kasım 2026

> Güncelleme: hedef süre seçilen normal üretim artık **2.0 eylem bütçesi ve
> durum defteri** kullanır. Aşağıdaki 1.0 sözleşmesi eski/hedefsiz kayıtlar
> içindir. Hedefli yeni üretimin kuralları ve kontrollü sonuçlar:
> [Eylem bütçesi ve durum defteri](SCENARIO_ACTION_CONTRACT.md).

Önceki normal dallı çıktı sözleşmesi yalnız `commonStart`, alternatif
`continuation` ve `ending` anlatılarını taşıyordu. Dönüştürücü bunları doğrudan
`start`, `alternative_N`, `ending_N` sahnelerine kopyalıyordu. Hazırlık, oyun,
çağrı ve tepkinin olay sınırları bu sözleşmeden güvenilir biçimde çıkarılamaz.

Normal dallı üretim isteği artık `eventStructureVersion: "1.0"` taşır.
Sağlayıcının aynı normal üretim yanıtında anlatı alanlarına ek olarak vermesi
gerekenler:

| Alan | İçerik |
| --- | --- |
| `commonEvents` | Ortak sıralı olaylar; bir kez saklanır |
| `alternatives[].events` | Yalnız ilgili alternatifin sıralı olayları |
| `closingEvents` | Ortak kapanış; yoksa boş liste ve her dalda kendi kapanışı |
| Her olay | Benzersiz `id`, `title`, `description`, seçili `behaviorIds`, `eventPhase` |
| `eventPhase` | `preparation`, `play`, `name_call`, `response_observation`, `continuation`, `closure` |

Bağlantılar listelerin açık sırasından kurulur: ortak olaylar → seçilen
alternatifin olayları → varsa ortak kapanış. Sabit düğüm veya alternatif
sayısı yoktur. Metin regex/noktalama ile bölünmez; eksik olay verisi eski
dönüşüme düşürülmez. Anlatı veya olay açıklamaları yeniden yazılmaz. Bu dar
uzantı mevcut alternatifli düzeni korur; yeni bir sınırsız iç içe dal dili
eklemez. Kullanıcının ayrıca seçebildiği eski `linear26` modu değiştirilmedi.

D01'de çağrı ortak listenin sonunda veya her alternatifin başında ayrı
`name_call` olayıdır. Her yolda tam bir çağrı vardır. Hemen arkasındaki bir
veya daha fazla `response_observation` olayı kesintisizdir ve yalnız D01'e
bağlıdır. Tekrarlı kimlik, eksik faz, ikinci çağrı, kopuk gözlem veya kapanış
eksikliği reddedilir. Geçmiş çağrı referansı ayrı çağrı olarak türetilmez.

Süre taslağı açık olay sınırları için zaman kısıtlarını çözer. Çağrı 2 sn
üretim dilimi (daha küçük klip üst sınırı varsa o sınır); gözlem olaylarının
toplamı kartın 10 sn penceresidir. Birden fazla gözlem olayına bu üretim
bütçesi bölüştürülür; bu dağılım ölçülmüş tepki zamanı değildir. Kapanış
olayları kısa sabit üretim dilimleridir; hedef süre için yalnız mevcut
hazırlık/oyun/devam olaylarına pay ayrılır. Sığmayan veya çelişen graf hata
verir; yeni olay, çağrı veya gözlem uydurulmaz. Her olay kendi `sceneId`'siyle
kliplere bağlanır; klip kimliği/sırası/süresi taslakla birebir doğrulanır.
Alternatif gözlem başlangıçları aynı çağrı sonrası sınıra hizalanır.

Eski sürümsüz kayıtlar mevcut dönüşümle açılır. Yeni sürüm/fazlar graf ve
istekle kaydedilir. Normal ham yanıt ve ayrı görsel/ses alanları korunur;
birleşik prompt aynı klip ve çağrı zamanlamasını kullanır. Anlatı ile açık
olayların anlamsal uyumu hâlâ içerik incelemesi gerektirir; yapısal doğrulama
gerçek video veya sağlayıcı içerik kabulü değildir.

## Eski/yeni örnekler

| Kontrollü örnek | Eski anlatı dönüşümü | Yeni olay dönüşümü |
| --- | --- | --- |
| Deniz, ortak çağrı, iki alternatif | 5 düğüm / 4 bağlantı | 10 düğüm / 9 bağlantı |
| Ada, dal başlarında çağrı, üç alternatif, ortak kapanış | 7 düğüm / 6 bağlantı | 13 düğüm / 14 bağlantı |

Eski Deniz grafı:

```mermaid
graph LR
  S[Hazırlık + oyun + çağrı] --> A[Tepki + oyuna dönüş]
  S --> B[Yönelmeme + oyun]
  A --> E1[Kapanış 1]
  B --> E2[Kapanış 2]
```

Yeni Deniz grafı:

```mermaid
graph LR
  P[prepare: hazırlık] --> O[play: blok oyunu] --> C[call: tek çağrı]
  C --> T[turn: anneye yönelme] --> W[watch: gözlem] --> R[return: oyuna dönüş] --> E1[finish_yes: kapanış]
  C --> N[no_turn: yönelmeme gözlemi] --> F[repair: parçayı düzeltme] --> E2[finish_no: kapanış]
```

Yeni Ada grafında ortak `setup → rings` sonrasında üç ayrı olay dizisi vardır:

```text
setup → rings → call_head → turn_head → continue_head ───────────────┐
             → call_stay → stay_rings → observe_stay → continue_stay ├→ shared_close
             → call_look → look_back → continue_look ────────────────┘
```

Her izlenen yolda yalnız bir çağrı vardır; üç çağrı üç alternatif üretim
işine aittir. Ortak kapanış tek sahnedir; videoyu süre doldurmak için tekrar
seçme veya mevcut elle eşlemeleri değiştirme uygulanmaz.

## Kontrollü kabul ve sınırları

`structured_events_shared_call.json` gerçek Deniz anlatısının metin alanlarını
koruyan, test için elle yazılmış açık olay uzantısıdır; gerçek yeni sağlayıcı
yanıtı değildir. `structured_events_branch_calls.json` bağımsız kontrollü
üç alternatif örneğidir. Özgün `reported_shared_call_1795342168250066.json`
değiştirilmedi.

İki örnek de boş test deposundan normal ana panel → normal senaryo isteği →
sonuç kabulü → graf → ekrandan 150 sn hedefi → normal plan isteği → birleşik
ve ayrı prompt kopyalama → kayıt → yeniden açılış yolundan geçti. Taşıma
`MockClient`, sağlayıcı callback'i kontrollüdür; gerçek backend kart,
çıktı sözleşmesi, süre taslağı ve plan doğrulayıcıları çalışır. Workspace
JSON'u içe aktarılmaz. Her yol 150 sn, tek çağrı ve 10 sn gözlem içerir.
Yeniden açılışta graf/fazlar, plan, istek ve ham cevap korunur.

Kontroller: 132 hedefli mobil test; 72 backend test; tam Flutter analizi;
10 video dosyası/eşleme deposu kontrolü. Son sözleşme/hizalama ek kontrolleri
ayrıca çalıştırıldı. Loglar `outputs/events_{mobile_final,backend_final,
analyze,store,last_contract}.log`.

Gerçek sağlayıcı, Android cihaz ve gerçek video doğrulaması yapılmadı.
APK/dağıtım/push/commit yoktur. İleride telefon teslimi hem mobil kaynakları
hem backend `scenario_input_generation.js`, `scenario_clip_generation.js`,
`scenario_duration_draft.js`, yeni `scenario_events.js` ve
`scenario_event_duration.js` bağımlılıklarını birlikte içermelidir. Mevcut R3
paketleri yeniden oluşturulmadı veya değiştirilmedi.

Değişen mobil kaynaklar: `scenario_generation_request.dart`,
`scenario_input.dart`, `scenario_graph.dart`, `scenario_graph_converter.dart`,
`scenario_clip_plan.dart`, `synthetic_video_studio_screen.dart`. İlgili
normal ekran/çoklu davranış testleri, yeni olay fixture'ları ve
`structured_scenario_events_test.dart` sözleşmeyi kapsar. RAG/getirme,
sağlayıcı seçimi ve GPU/worker hattı değişmedi.
