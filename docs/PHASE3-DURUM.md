# Faz 3 — Aşama 2 sonu durum raporu (Aşama 3 md'sini yazmak için)

Tarih: 2026-12-01 · Son commit: `62028bb` (main, push'lu) · Hazırlayan: Claude Code (uygulayan)

Bu dosya, Aşama 3'ün tanımını (`PHASE3-ASAMA3.md`) yazacak olan için hazırlandı. Amacı, neyin
yapıldığını, hangi kararların verildiğini ve Aşama 3'ün hangi girdilere ihtiyaç duyduğunu tek
yerde vermek. Ayrıntılı gerekçeler `docs/decisions.md`'de (tarih başlıklı bölümler). Test başına
"yakalar / kaçırabilir" notları `docs/checks.md`'de.

---

## 1. Kısa özet

- **Faz 1 ve Faz 2** prod'da çalışıyor (`sonoyun.space`, Hetzner CX23, Docker Compose + Caddy).
- **Faz 3 Aşama 0, 1 ve 2 tamamlandı.** Aşama 0 ortak temel, Aşama 1 Seviye A, Aşama 2 Seviye B.
  Her aşamanın geçiş kapısı (canlı doğrulama) geçti.
- **Faz 3 hâlâ kapalı:** `LC_PHASE3_ENABLED=false`. Kapalıyken `/api/phase3/*` 404 döner.
  Açılış Aşama 3'teki ödeme ve yasal kapısına bağlı.
- **Testler:** backend 1799 geçiyor (26 atlanan, tarayıcı/araç gerektirenler). Gerçek Chromium ile
  28 + 5 tarayıcı testi geçiyor. Web'de 60 Vitest geçiyor. ruff, eslint, tsc temiz.
- **Prod imajları:** sunucuda `git pull` yapıldı ama ana servisler (`api`, `web`, `worker*`)
  PRE_PHASE3 dağıtımından beri yeniden derlenmedi; yani Faz 3 kodunu çalıştırmıyorlar. Doğrulama
  sırasında yalnızca `vuln-site` ve ölçüm için `api-p3` / `worker-active` güncel kodla derlendi.
  Açılıştan önce tam yeniden derleme ve dağıtım gerekiyor.

---

## 2. Ürün olarak Faz 3

Ücretli iki katman tasarlandı (fiyat ve ödeme yok, Aşama 3):

| Katman | Ne test eder | Kullanıcıdan istenen |
|---|---|---|
| Seviye A | Giriş gerektirmeyen aktif testler | Site sahipliği (DNS TXT); isteğe bağlı Supabase/Firebase sahiplik kanıtı; tek ekranda onay + yazma seçenekleri |
| Seviye A + B | Üstüne giriş yapmış kullanıcı testleri | Yukarıdakiler + iki test hesabı için giriş erişimi (3 yöntem) + "uygulama API'ne yazma" onayı (yazma testleri için) |

Rapor başlığı "N sömürülebilir açık". Faz 3 skoru Faz 1/2 ile harmanlanmaz; en az bir critical
varsa skor en fazla 20.

---

## 3. Test kataloğu (40 test)

| Paket | Seviye | Sayı | Notlar |
|---|---|---|---|
| `generic` | A | 20 | exposure, başlıklar/CORS/yönlendirme, hata/JWT, injection (SQL/NoSQL/komut/SSTI), SSRF (kanarya), rate-limit, yazma (webhook, mass assignment, upload) |
| `supabase` | A | 7 | RLS okuma/yazma, sütun sızıntısı, RPC, storage, kayıt ayarları. Backend sahiplik kanıtı ister |
| `firebase` | A | 6 | RTDB/Firestore okuma/yazma, storage kuralları, API anahtarı. Kanıt ister |
| `authz` | B | 6 | idor_read, idor_write, privilege_escalation, mass_assignment, paywall_bypass, session_not_invalidated |
| `jwt` | B | 1 | tampered_identity |

- **Yazan testler (8):** `authz.idor_write`, `authz.privilege_escalation`, `authz.mass_assignment`,
  `generic.mass_assignment_unauth`, `generic.upload_abuse`, `supabase.rls_write_open`,
  `firebase.rtdb_write_unauth`, `firebase.firestore_write_unauth`. Hepsi mutation guard'dan geçer.
  Yazma türü ve onayı şöyle ayrılır: BaaS yazmaları varsayılan açık onay, uygulama API'sine yazma
  varsayılan kapalı onay.
- **Seviye A testlerinin oturumla tekrarı (B2.6):** injection ailesi, ayrıntılı hata ve açık
  yönlendirme A+B taramasında giriş yapmış hâlde de koşar. Yalnızca yeni bulgular eklenir.

---

## 4. Akış ve API (`/api/phase3`)

1. `POST /verify/start` → `POST /verify/check`: DNS TXT `_launchcheck.<kayıtlı alan>`, `/.well-known/launchcheck.txt` dosyası ya da ana sayfada `launchcheck-verification` meta etiketi ile sahiplik (2026-12-27; HTTP yöntemleri yalnız o host'u kapsar, ortak barındırma da doğrulanabilir).
   Kanıt 24 saat bekler, doğrulanan sahiplik 168 saat geçerli.
2. `POST /backends/start` → `/backends/check`: isteğe bağlı. Supabase'te GET ile çağrılan
   `launchcheck_verify` SQL fonksiyonu, Firebase'te Hosting'deki bir dosya. Okuma testleri için
   bile şart.
3. `POST /sessions/start` (yalnızca A+B): doğrulama adresi verilir, örneğin `/api/me`. Her hesap
   için giriş erişimi verilir:
   - `POST /sessions/{id}/token`: token yapıştırma (önerilen).
   - `POST /sessions/{id}/helper`: bookmarklet. Yalnızca bizim yardımcı sayfamızdan kabul edilir.
   - `POST /sessions/{id}/password`: e-posta + parola. İş worker-deep'te, başlıksız tarayıcıyla.
   - `POST /sessions/{id}/skip`: giriş testlerini atla.
   - Oturum doğrulaması: aynı adrese oturumlu ve oturumsuz birer GET atılır.
4. `GET /consent` → `POST /scans`: onay kaydı değiştirilemez ve taramadan önce yazılır. A+B'de
   kurulum tek kullanımlık olarak taramaya devredilir.
5. `GET /scans/{id}` (rapor, `level_b` bölümü dahil), `GET /scans/{id}/events`,
   `POST /scans/{id}/abort`.
6. `POST /scans/{id}/retry-b`: B çalışmadıysa ya da oturum yüzünden yarım kaldıysa, 7 gün içinde
   bir kez ve ücretsiz, yalnızca B testleriyle.

**Web:**
- `/[locale]/phase3`: kurulum. Adımlar: site → backend'ler → test kapsamı ve giriş erişimi → onay.
- `/[locale]/phase3/report/[id]`: rapor; B bölümü ve tekrar daveti.
- `/[locale]/phase3/helper`: bookmarklet'in açtığı sekme.
- Hepsi `noindex`.

---

## 5. Güvenlik garantileri (testlerle kanıtlı)

- **Kapsam kilidi:** istemci URL'yi kontrol eder, egress proxy `host_filter` uygular, guard ayrıca
  kontrol eder. Kapsam yalnızca doğrulanmış site ve kanıtlı backend'ler. Oturum yalnızca bağlı
  olduğu origin'e gider.
- **Yazma:** yalnızca guard üzerinden; tek seferlik yazma izni.
  - `create`: sentinel ile oluştur, sonra sil ve silindiğini doğrula.
  - `modify` (B2.5): PATCH ile değiştir, sahibinin oturumuyla kanıtla, hemen geri yükle ve doğrula.
  - `probe` (sahte kimlik, deneme tavanlı) ve `end_session` (yalnızca çıkış uçları) dar yollardır.
  - Geri alınamayan kayıt yetim olarak raporlanır. Bütün canlı turlarda yetim çıkmadı.
- **Oturum kasası:**
  - AES-256-GCM zarf şifreleme. Ana anahtar `.env`'de, Redis'te TTL ile tutulur.
  - Tarama nasıl biterse bitsin `finally`'de imha edilir ve imha doğrulanır.
  - Kanıt ve raporda oturum ne ham ne maskeli hâlde bulunur.
  - Parola kasada en fazla 300 sn şifreli tutulur. İş argümanında, DB'de ve log'da yer almaz;
    hesap başına en fazla 3 deneme.
- **Gerçek müşteri verisine dokunulmaz:** B testleri yalnızca iki test hesabının kendi kayıtlarında
  çalışır. Kayıt, sahip alanı ya da "yalnızca bu hesabın listesinde" kuralıyla seçilir. İki hesabın
  da gördüğü kayıtlar kullanılmaz ve hiçbir kimlik tahmin edilmez.
- **Denetim:** her aktif istek `active_audit`'e yalnızca maskeli URL şablonuyla yazılır. Yazılamazsa
  tarama durur (fail-closed). DB'ye giden metin NUL'dan temizlenir.
- **Durdurma ve koruma:** kill switch, bütçe, hedef sağlığı (geri çekilme/durma), sahipliğin
  periyodik yeniden doğrulanması.
- **Faz ayrımı:** Faz 1/2 kayıt defteri Faz 3 testini kabul etmez; testlerle zorlanır. Tek istisna
  açıkça bilinir: worker-deep parolalı giriş işini kaydeder.

---

## 6. Canlı doğrulama özeti

| Geçiş kapısı | Hedef | Sonuç |
|---|---|---|
| A1.10 | `vuln`/`secure` taklit site + gerçek Supabase/Firebase test projeleri | Canlı turlar 5 hata buldu, hepsi düzeltildi: NUL baytı taramayı durduruyordu; boş-açık Firebase ve şeması gizli Supabase atlanıyordu (yanlış negatif); sayaç döndüren RPC açık sayılıyordu (yanlış pozitif); bucket açıklığı anlaşılamıyordu. Kapalı kurallarla 0 bulgu, puan 100. Sunucu ölçümü: worker-active tepe 77 MiB, OOM 0, SSRF kanaryası canlıda doğrulandı |
| B2.8 | `vuln`/`secure` + `/app` demo uygulaması (iki demo hesap) | `vuln` 7/7 B açığı, `secure` 0 açık. Canlıda çalışan yollar: token yapıştırma, e-posta + parola (gerçek Chromium), bookmarklet (Burakhan'ın Chrome'u), atla, düşen oturum, tek hesap, ücretsiz B tekrarı. Yetim yok, kasa boş, demo veri geri alınmış |

Supabase/Firebase test projeleri silindi. Bu yüzden B2.8'de vendor backend'li Seviye B
senaryoları canlıda denenmedi; sahte backend testleriyle kapsanıyorlar.

---

## 7. Bilinen sınırlar (bilinçli, `decisions.md`'de gerekçeli)

- Kurulumdaki oturum doğrulama ve backend kanıtı istekleri `active_audit`'e yazılmaz (henüz tarama
  yok).
- Parolalı giriş deep kuyruğunda koşar. Bir derin tarama sürerken bekleyebilir; 240 sn'de zaman
  aşımı olur.
- Kapsam dışı CDN'den betik yükleyen giriş sayfaları başlıksız tarayıcıda çalışmayabilir. O durumda
  token yapıştırma önerilir.
- Bookmarklet yalnızca JavaScript'in okuyabildiği oturumlarda çalışır. httpOnly çerez varsa
  kullanıcı diğer yöntemlere yönlendirilir.
- Kayıt keşfi şunlarla sınırlı: REST `<koleksiyon>/<id>`, Supabase `?id=eq.`, ilk sayfa. GraphQL
  kaydı keşfedilmez. Yazma testleri yalnızca PATCH kullanır.
- `paywall_bypass` yalnızca `/api/me` benzeri yanıtta plan açıkça "ücretsiz" okunursa çalışır.
- `session_not_invalidated`: kısa ömürlü JWT'de (≤ 1 saat) önem "düşük".
- Ücretsiz B tekrarı penceresi (7 gün) Faz 3 kayıtlarının saklama süresiyle aynı.

---

## 8. Aşama 3 için girdiler ve açık kararlar

### 8.1 Ödeme
- İki katmanın (A ve A+B) fiyatı ve sağlayıcısı (iyzico / PayTR / Stripe): karar Burakhan'da.
- Kod şu anda ödeme kontrolü yapmıyor. Ödemenin bağlanacağı noktalar:
  - `POST /phase3/scans` (katman: `level`),
  - `retry-b` (ücretsiz olmalı ama yalnızca ödenmiş bir A+B taraması için),
  - `LC_PHASE3_TIER_AB_ENABLED` (A+B'yi kapatma anahtarı).
- Rate limit ve onay kaydı: Aşama 0 kararı gereği onay kaydındaki IP özeti (HMAC, sistem geneli
  tuz) Aşama 3'te ödeme kimliğine bağlanacak. Günlük sınırlar (`LC_RATE_LIMIT_PHASE3_*`) ödeme
  kimliğine taşınmalı.

### 8.2 Yasal (hukukçu kontrolü şart)
- Onay metni (`i18n/*.yaml` `phase3_consent`, sürüm 1) yeniden yazılmalı. Kapsaması gerekenler:
  - aktif test ve yazma türleri (BaaS / uygulama API'si; geri alma; yetim olasılığı),
  - IP özeti saklama (Aşama 0 kararı: metin bunu açıkça söylemeli),
  - Seviye B: test hesapları, oturum/parola işleme (şifreli, kısa ömür, imha), "gerçek müşteri
    hesabı kullanma" uyarısı,
  - çıkış testinin test oturumunu kapatması.
- Kullanım şartları ve gizlilik politikasına Faz 3 bölümü eklenmeli: ne saklanıyor, ne kadar,
  kimler.
- Metin sürümü değişince `LC_PHASE3_CONSENT_TEXT_VERSION` artırılmalı. Eski sürümü onaylayan istek
  409 alır; bu mekanizma hazır.

### 8.3 Saklama
- Faz 3 rapor saklama süresi şu an 7 gün (Faz 1/2 ile aynı cron). Ücretli olduğu için daha uzun mu
  olacak? Uzarsa ücretsiz B tekrar penceresi (`LC_PHASE3_B_FREE_RETRY_DAYS`) ayrıca ayarlanabilir.

### 8.4 Açılış kontrol listesi (öneri)
- [ ] Prod `.env`:
  - `LC_PHASE3_ENABLED=true`,
  - `LC_PHASE3_CONSENT_IP_SALT` (≥ 32 karakter, rate-limit tuzundan farklı),
  - `LC_PHASE3_SESSION_VAULT_KEY` (`openssl rand -base64 32`),
  - `LC_PHASE3_CANARY_DOMAIN=oob.sonoyun.space`,
  - `LC_PHASE3_HELPER_ALLOWED_ORIGINS` (prod origin).
  - `deploy/check-env.sh` bunları doğruluyor.
- [ ] Tam yeniden derleme ve dağıtım (api, web, worker, worker-deep, worker-active, canary);
  `docker compose --profile phase3 up -d`.
- [ ] Bookmarklet'in prod origin'de bir kez denenmesi. Yerelde doğrulandı; prod'da yardımcı sayfa
  `https://sonoyun.space/<dil>/phase3/helper`.
- [ ] Parolalı giriş ile derin taramaların aynı worker-deep'i paylaşmasının CX23'te izlenmesi.
- [ ] Onay metni sürüm 2 + hukukçu onayı.
- [ ] Ödeme akışı ve ödeme kimliğine bağlı sınırlar.

### 8.5 Rapor cilası için gözlemler
- Kurulum ve rapor arayüzleri işlevsel ama sade. Seviye B'nin "neden atlandı / nasıl çalıştırırım"
  akışı var; görsel cila yapılmadı.
- `level_b.reasons` metinleri i18n'de. Rapor PDF/paylaşım yok.
- Olay (event) akışındaki Seviye B adımlarının metinleri genel (`check_started`).

### 8.6 Faz 3 dışı açık işler (Burakhan'ın listesinde)
- PRE_PHASE3'ten kalan ops işleri: izleme, R2 yedeği, Google anahtar rotasyonu, hukuk incelemesi.
  SPF/DMARC kayıtları DNS'te mevcut. Güncel durumu Burakhan'a sor.
- Sunucuda `vuln-site` (profil `vulnlab`) doğrulama bitince kapatılmalı. `vuln`/`secure` A
  kayıtları ve `_launchcheck` TXT kayıtları da temizlenebilir.

---

## 9. Kod haritası (önemli dosyalar)

| Konu | Yer |
|---|---|
| Orkestratör, test seçimi, oturumlu tekrar, bitiş | `apps/api/src/launchcheck/active/orchestrator.py` |
| Model / kayıt defteri (`level`, `accounts`, `order`, `authed_rerun`) | `active/model.py` |
| Bağlam | `active/context.py` |
| İstemci, bütçe, sağlık, kill switch, kanarya | `active/engine/` |
| Mutation guard (`create`, `modify`, `probe`, `end_session`), temizlik | `active/mutation/` |
| Sahiplik ve kapsam | `active/ownership/` |
| Oturum kasası, kurulum, bookmarklet, parolalı giriş, oturumlu keşif, B raporu | `active/auth/` |
| Paketler | `active/packs/{generic,supabase,firebase,authz,jwt}/` |
| API uçları | `api/routes/phase3.py` |
| Metinler (TR/EN) | `i18n/{tr,en}.yaml`, `i18n/checks/active_*.yaml` |
| Web | `apps/web/components/phase3/`, `apps/web/app/[locale]/phase3/` |
| Taklit demo (doğrulama) | `deploy/vuln-site/` (`app.py`, `demo_app.py`, README) |
| Spec'ler | `docs/PHASE3-ASAMA0.md`, `PHASE3-ASAMA1.md`, `PHASE3-ASAMA2.md` (kontrol listeleri işaretli) |
