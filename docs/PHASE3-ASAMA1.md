# PHASE3-ASAMA1.md — Faz 3 Aşama 1: Seviye A (kimlik doğrulamasız gerçek açık testleri)

Bu dosya Codex için Faz 3 Aşama 1'in tam tanımıdır. Kod yazmadan önce `AGENTS.md`, `docs/PHASE3-ASAMA0.md` ve `docs/decisions.md`'yi oku. Aşama 0 (ortak temel) tamamlandı; Aşama 1 onun motorunun üstüne **ilk gerçek zafiyet testlerini** ekler. Aşama 0'ın hiçbir güvenlik kuralı gevşetilmez.


> **Düzeltmeler (2026-11-29, Burakhan):** Bu dosyanın bazı bölümleri `docs/decisions.md` → "Faz 3 Aşama 1: düzeltmeler" kısmındaki 9 madde ile EZİLMİŞTİR (backend sahiplik kanıtı, Supabase auth/RPC, Firebase API anahtarı, injection varsayılanı, SMS OTP, anon key, demo site, test kimlik biçimi). Çelişkide düzeltmeler geçerlidir.

---

## 0. Yol haritası ve bu aşamanın yeri

Faz 3 inşa sırası: **Aşama 0 (ortak temel, bitti) → Aşama 1 (Seviye A, bu dosya) → Aşama 2 (Seviye B) → Aşama 3 (rapor, ödeme, yasal).**

Aşama 0 güvenli şasiyi kurdu (sahiplik kapısı, kapsam kilidi, güvenli istemci, bütçe, sağlık, kill-switch, mutation guard, kanıt, audit) ama `active/packs/` boştu ve orkestratör atıldı. **Aşama 1, o klasörü kimlik doğrulamasız gerçek testlerle doldurur.** Orkestratör artık tespit eder, paket seçer, test çalıştırır, bulgu üretir.

Seviye A = giriş gerektirmeyen açıklar: açık veritabanı (RLS/Firebase kuralları), kimliksiz API, injection, SSRF, CORS, webhook imzası, bilgi sızıntısı, açık bucket, rate-limit yokluğu. Giriş gerektiren açıklar (IDOR, yetki yükseltme, paywall) Seviye B'dir, Aşama 2'ye aittir.

A tek başına satılabilir; Faz 3 soft-launch sadece A ile açılabilir (karar Aşama 3'te).

**Çekirdek kapsam (kullanıcı onayladı):** jenerik paket + Supabase paketi + Firebase paketi. Diğer vendor paketleri (Pocketbase/Appwrite, GraphQL/Hasura, ödeme webhook'ları) Aşama 1 çekirdeğine girmez; katalog büyüdükçe modül olarak eklenir.

---

## 1. Aşama 0'dan taşınan değişmez ilkeler (gevşetilemez)

Hepsi Aşama 0'da koda gömülü; Aşama 1'in her testi bunlara uyar:
1. Sahiplik şart, her tarama başında yeniden doğrulanır.
2. Kapsam kilidi: istek sadece doğrulanmış origin'e; kapsam dışı istek istemci tarafından engellenir.
3. Zarar verme: mevcut veri değiştirilmez/silinmez; yazma sadece mutation guard üzerinden sentinel kayda.
4. Kanıt, yağma değil: asgari güvenli probla kanıtla ve dur.
5. Kendini tanıt: her istek bot UA + `X-LaunchCheck-Scan` taşır.
6. Hedefi koru: hız sınırı, kademeli geri çekilme, sağlık bozulursa dur.
7. Durdurulabilir: kullanıcı iptali + otomatik iptal.
8. Her şey loglanır; secret/PII maskeli.
9. Onayla.
10. Minimum veri; 7 günde silme.

## 2. Aşama 1'in yeni ilkeleri

- **Her bulgu "neden zararsız değil" çevirisi taşır** (Bölüm 11). Zararsız bir kanıt (ör. DB sürümü) müşteriye hafife aldırmamalı; o kanıtın daha hassas gerçekliğe ne anlama geldiği sade ve ikna edici dille anlatılır.
- **Onay minimalizmi** (Bölüm 10): onaylar tek kurulum adımında, küçük sabit bir sette toplanır. Tarama ortasında asla ek onay sorulmaz. Onayı olmayan test atlanır ve raporda "atlandı — şu onay yok" diye görünür.
- **Üç sonuç durumu:** her test "test edildi, güvenli" / "test edildi, açık bulundu" / "uygulanamaz (ilgili teknoloji yok)" / "atlandı (onay yok)" der. "Bakılmadı" ile "temiz" asla karışmaz.

---

## 3. Tespit → paket seçimi (`active/orchestrator.py`)

Orkestratör, Faz 2 parmak izini (ve gerekirse hafif bir yeniden tespiti) kullanarak hangi paketlerin çalışacağını `applies_when` ile seçer:
- **Jenerik paket:** her zaman çalışır (`applies_when → True`). Vendor tanınmasa bile, çünkü protokol/davranış düzeyinde.
- **Supabase paketi:** `*.supabase.co` veya PostgREST imzası (`/rest/v1/`, anon key) tespit edilirse.
- **Firebase paketi:** `firebaseio.com` / `firestore.googleapis.com` / Firebase config tespit edilirse.

Her `ActiveCheck` Aşama 0'daki modeli kullanır: `pack`, `level="A"`, `mutates: bool`, `applies_when()`, `run()`. Test yürütme Aşama 0'ın bütçe/sağlık/kill-switch denetimi altında, sırayla.

---

## 4. Jenerik paket (~20 test, her sitede çalışır)

Hepsi `level="A"`. Önem değerleri başlangıç; gerçek sömürülebilirlik kanıtlanınca Bölüm 12'deki Faz 3 skorlaması uygulanır.

| id | Ne test eder | Nasıl (güvenli prob) | Önem | mutates |
|---|---|---|---|---|
| `generic.api.unauth_data` | Bundle'dan çıkan endpoint'ler token olmadan veri dönüyor mu | GET at, kimlik yokken anlamlı veri dönüyorsa bulgu | high | hayır |
| `generic.cors.reflect_credentials` | `Origin` yansıtılıyor + credentials açık | Sahte `Origin` başlığıyla istek, yanıt header'larını incele | high | hayır |
| `generic.info.verbose_errors` | Hata mesajında stack trace/SQL/yol/sürüm | Bozuk girdiyle hatayı tetikle, yanıtı incele | medium | hayır |
| `generic.inj.sql` | SQL injection | Bölüm 9 (tespit + zararsız metadata) | critical | hayır |
| `generic.inj.nosql` | NoSQL injection | Bölüm 9 | critical | hayır |
| `generic.inj.command` | Komut injection | Bölüm 9 (zaman temelli) | critical | hayır |
| `generic.inj.ssti` | Template injection | `{{7*7}}` → `49` yansıması | critical | hayır |
| `generic.ssrf` | SSRF | Bölüm 7 (kanarya) | critical | hayır |
| `generic.idor.unauth_object_read` | Kimliksiz, ID değiştirerek nesne okuma | Sıralı/zayıf ID'li endpoint'te komşu ID'yi oku (sadece okuma) | high | hayır |
| `generic.jwt.weaknesses` | `alg=none`, imzasız kabul, aşırı uzun ömür | Gözlemlenebilen bir JWT varsa manipüle edip kabul ediliyor mu | high | hayır |
| `generic.webhook.no_signature` | Webhook imzasız isteği kabul ediyor mu | Bölüm 10.3 (güvenli: boş/imzasız → reddedilmeli) | high | hayır |
| `generic.upload.abuse` | Kimliksiz yükleme varsa: tip/uzantı/yol gezinme | Sadece kimliksiz yükleme endpoint'i varsa | high | koşullu* |
| `generic.redirect.open` | Açık yönlendirme | `?next=//kanarya` → yönlendiriyor mu | medium | hayır |
| `generic.host_header.injection` | Host header ile sıfırlama linki zehirleme sinyali | Sahte `Host` → yanıt/yönlendirme onu yansıtıyor mu | medium | hayır |
| `generic.ratelimit.login` | Login'de rate limit yok | Bölüm 8 (sahte kimlik) | high | hayır |
| `generic.ratelimit.otp_reset` | OTP/sıfırlamada rate limit yok | Bölüm 8 (para-duyarlı, az deneme) | high | hayır |
| `generic.paths.sensitive` | Admin panel, debug, swagger, `/actuator`, `/.well-known` kimliksiz erişilebilir | Bilinen yol listesi (config), gerçek yanıt doğrulaması | medium-high | hayır |
| `generic.graphql.introspection` | GraphQL endpoint varsa introspection açık | introspection sorgusu dönüyor mu | medium | hayır |
| `generic.dir_listing` | Dizin listeleme açık | Statik dizinlerde listeleme yanıtı | low | hayır |
| `generic.mass_assignment.unauth` | Kimliksiz oluşturmada fazladan alan kabul (`isAdmin:true`) | Sadece kimliksiz create endpoint'i varsa; sentinel + mutation guard | high | koşullu* |

\* `mutates` olanlar yalnızca ilgili yazma onayı varsa çalışır (Bölüm 10). Yoksa atlanır.

Jenerik paket, Faz 1/2'nin pasif bulgularını da **aktif olarak kanıtlar** (ör. Faz 1 "localhost URL var" demişti; burada o adrese gerçekten istek gidiyor mu görülür). Çakışan bulgular tekilleştirilir, Faz 3 bulgusu Faz 1/2 bulgusunu "kanıtlandı/escalated" işaretler.

---

## 5. Supabase paketi (~8)

`applies_when`: Supabase tespit edildi. Anon key bundle'dan çıkarılır (Faz 2 parmak izinden gelir).

| id | Ne test eder | Nasıl | Önem | mutates |
|---|---|---|---|---|
| `supabase.rls.read_open` | Tablolar anon ile okunuyor | Keşfedilen tablolarda `select` + `limit 1`; satır dönerse açık | critical | hayır |
| `supabase.rls.write_open` | Anon ile insert yapılabiliyor | Mutation guard ile sentinel satır insert, hemen sil+doğrula | critical | evet (BaaS) |
| `supabase.rls.column_exposure` | RLS satırı koruyor ama hassas sütun dönüyor | `select=*` ile parola_hash/e-posta/rol gibi sütunlar | high | hayır |
| `supabase.rpc.unauth` | RPC fonksiyonu kimliksiz çağrılabiliyor | `/rest/v1/rpc/<fn>` POST, veri/işlem dönüyor mu (yan etkisizse) | high | hayır |
| `supabase.storage.public_bucket` | Bucket herkese açık | Bilinen bucket'tan dosya okunuyor mu | high | hayır |
| `supabase.storage.listable` | Bucket listeleniyor | Liste endpoint'i dosya adlarını dönüyor mu | medium | hayır |
| `supabase.auth.signup_open` | Açık kayıt / e-posta doğrulama kapalı | Sahte adresle signup; hesap doğrulamasız aktif mi | medium | evet (BaaS) |
| `supabase.auth.weak_password` | Zayıf parola kabul ediliyor | signup `123456` ile kabul ediliyor mu | low | evet (BaaS) |

`supabase.rls.read_open` için tablo keşfi: Faz 2'nin bundle'dan çıkardığı tablo adları + PostgREST şema endpoint'i (`/rest/v1/`). Sadece okuma; "bir satır döndü" kanıt yeter, tüm tablo indirilmez (Bölüm 2, kanıt-yağma).

---

## 6. Firebase paketi (~6)

`applies_when`: Firebase tespit edildi. Proje/veritabanı adresi ve config bundle'dan çıkar.

| id | Ne test eder | Nasıl | Önem | mutates |
|---|---|---|---|---|
| `firebase.rtdb.read_unauth` | Realtime DB kimliksiz okunuyor | `<db>/<path>.json` GET | critical | hayır |
| `firebase.rtdb.write_unauth` | Kimliksiz yazılıyor | Mutation guard ile sentinel yaz, sil+doğrula | critical | evet (BaaS) |
| `firebase.firestore.read_unauth` | Firestore kimliksiz okunuyor | Keşfedilen collection'lar | critical | hayır |
| `firebase.firestore.write_unauth` | Kimliksiz yazılıyor | Mutation guard | critical | evet (BaaS) |
| `firebase.storage.rules_open` | Storage kuralları açık (oku/listele) | Bucket oku/listele | high | hayır |
| `firebase.apikey.unrestricted` | API key kısıtsız (Identity Toolkit vb. çağrılabiliyor) | Key ile izinli olmaması gereken API çağrısı | medium | hayır |

---

## 7. SSRF kanaryası (`active/engine/canary.py` + ayrı küçük servis)

Mevcut sunucuda, ayrı altyapı gerektirmeden. İki parça:

**7.1 Kanarya servisi (co-located)**
- **DNS:** `*.oob.<ana-domain>` için wildcard A kaydı, mevcut sunucunun genel IP'sine. (Burakhan ekler; `docs/ops.md`'ye adım.)
- **Caddy:** `*.oob.<ana-domain>` isteklerini ana uygulamadan **ayrı** küçük bir dinleyici servise yönlendirir (ayrı origin; ana uygulamanın çereziyle/portuyla karışmaz).
- **Dinleyici:** Gelen her isteği kaydeder: Host (hangi nonce), kaynak IP, yol, zaman. Redis'e nonce anahtarıyla yazar, minimal `200` döner. **Hiç dışarı istek atmaz** (kendisi SSRF/kötüye kullanım vektörü olmasın), hız sınırlı, kayıtlar taramayla birlikte 7 günde silinir.
- HTTP yeterli (çoğu SSRF fetcher http izler). HTTPS wildcard sertifikası (DNS-01) ileride eklenebilir; Aşama 1 için HTTP kanarya kabul.

**7.2 SSRF testi**
- Her test benzersiz bir ad üretir: `<scan_id>-<nonce>.oob.<ana-domain>`.
- Hedefin URL kabul eden parametrelerine (görsel-url, webhook-test, import-url, pdf, link-preview...) bu adresi verir.
- Kanarya loguna o nonce için **herhangi bir** istek düşerse SSRF kanıtlanmış olur (ad tahmin edilemez olduğu için her isabet hedeften gelmiştir).
- Kanıt: kanarya isabeti (kaynak IP, zaman). Biz gerçek iç adrese (metadata vb.) **yönlendirmeyiz**; sadece "bu sunucu dışarıdan verilen adresi çekiyor" diye ispatlarız, bu da iç adresleri de çekeceği anlamına gelir (Bölüm 11 çevirisi bunu anlatır).
- **Gelecek notu:** HTTP egress kapalı ama DNS çözülüyorsa yakalamak için DNS düzeyi kanarya (yetkili DNS logu) sonraki aşamada. `docs/checks.md`'ye yaz.

---

## 8. Rate-limit testi metodu

Kullanıcı izin verdi; derinlemesine tararız. Tek sınır: gerçek hesap kilitleme ve para/SMS harcatma — bunlar "kodunu bozmak" sayılır.

- **Sahte kimlik = kontrollü girdi, sahte test değil.** Login'i gerçekten yorarız ama hep var olmayan, bariz sahte adresle (`nonexistent-<nonce>@test.invalid`). Böylece hiçbir gerçek hesap kilitlenmez; limit var mı yine görülür.
- **Bilgi-teorik yeterlilik:** Bir limitin var/yok olduğunu anlamak için yüzlerce deneme gerekmez. Korumasız endpoint hepsini kabul eder; korumalı olan N'den sonra durur. Makul eşiği biraz aşacak deneme cevabı verir.
- **Para/SMS/e-posta gönderen endpoint'ler** (OTP, sıfırlama, davet): her deneme müşteriye gerçek para harcatır ve sağlayıcısının hesabını işaretletebilir. Burada deneme sayısı düşük tutulur (config `LC_PHASE3_RATELIMIT_COST_ATTEMPTS`, varsayılan düşük). Bu bile "hiç limit yok" (en yaygın, en kötü durum) tespiti için yeterlidir; limit daha yüksek bir eşikteyse "limit var (test penceremiz içinde devreye girdi)" diye raporlanır, eşik tüketilmez.
- **Para harcatmayan endpoint'lerde** (login gibi) daha serbest, yine sahte kimlikle.
- Hedef kilitlenme/429 gösterince hemen durulur (limit kanıtlanmıştır zaten).

---

## 9. Injection kanıt metodolojisi

İlke: açığın **varlığını** zararsız sinyalle kanıtla, dur. Gerçek veri okuma/değiştirme/silme yok. "Derinlemesine" = tespit + **zararsız metadata** okuma (müşteriyi ikna için).

- **SQL injection:**
  - Tespit: mantıksal (`' AND '1'='1` vs `' AND '1'='2` yanıt farkı) veya zaman temelli (`SLEEP(3)` → 3 sn gecikme).
  - Zararsız metadata (ikna için): DB sürümü, mevcut DB adı, mevcut kullanıcı (`@@version`, `current_database()`, `current_user`). Bunlar hassas değil ama "okuyabiliyoruz" kanıtı. **Gerçek tablo/satır asla okunmaz, hiçbir şey silinmez/değiştirilmez.**
- **NoSQL injection:** Operatör enjeksiyonu (`{"$ne":null}` gibi) sorguyu değiştiriyor mu — sonuç sayısı/hata farkı düzeyinde. Gerçekten giriş yapıp içeri girmeyiz.
- **Komut injection:** Zaman temelli (`; sleep 3`) gecikme. Gerçek komut çıktısı (dosya okuma vb.) alınmaz.
- **SSTI:** `{{7*7}}` → `49` yansıması. Gerçek kod çalıştırılmaz.
- **SSRF:** Kanarya (Bölüm 7).

Her injection bulgusu Bölüm 11 çevirisini taşır: "sürümü okuyabilmek, kullanıcı tablonu da okuyabilmek demektir."

---

## 10. Yazma testleri ve onay modeli

### 10.1 İki tür yazma
- **BaaS veri katmanı yazma** (Supabase tablosuna, Firebase koleksiyonuna doğrudan): Mutation guard ile kendi sentinel satırımızı oluşturur, hemen siler, silindiğini doğrular. Yan etki riski düşük. **Varsayılan: açık.**
- **Uygulama API'sine yazma** (`POST /api/...`): İş mantığı tetikleyebilir — gerçek e-posta/SMS, ödeme, bildirim, geri alınamaz yan etki. Mutation guard satırı silebilir ama yan etkiyi geri alamaz. **Varsayılan: kapalı; ayrı, açık onayla.**

### 10.2 Onay modeli (minimal, tek kurulum adımında)
Tarama kurulumunda, küçük sabit bir set, bir ekranda:
1. **Aktif test + sahiplik onayı** (Aşama 0; zaten var).
2. **Yazma onayı:** iki seçenek tek yerde — "BaaS veri katmanına yazmayı test et" (önerilen, varsayılan işaretli) ve "Uygulama API'me yazmayı test et — geri alınamaz yan etki riskini kabul ediyorum" (varsayılan işaretsiz).
3. (Seviye B onayı Aşama 2'de, yine bu kurulum ekranında.)

Tarama ortasında **asla** ek onay sorulmaz. Onayı olmayan `mutates` test atlanır, raporda "atlandı — yazma onayı verilmedi" görünür.

### 10.3 Webhook imza testi (güvenli)
Sahte "ödeme başarılı" göndermeyiz (gerçekten hesap yükseltebilir). Bunun yerine **imzasız/boş/geçersiz imzalı** bir istek gönderip endpoint'in **reddettiğini** (400/401) doğrularız. Reddetmiyor, işliyorsa imza doğrulaması yok demektir — bu kanıt yeter, gerçek bir yükseltme tetiklemeyiz.

---

## 11. Kanıt ve "neden zararsız değil" çevirisi (`evidence.py` + i18n)

Her Faz 3 bulgusunun etki kartı, Faz 2'deki alanlara ek olarak **zorunlu** bir `escalation` alanı taşır: zararsız görünen kanıtın gerçekte ne anlama geldiğini sade, ikna edici dille anlatır. Amaç: müşteri "bu önemsiz" deyip geçmesin.

i18n örneği:
```yaml
generic.inj.sql:
  title: "Veritabanına komut enjekte edilebiliyor (SQL injection)"
  why_it_matters: "..."
  escalation: "Kanıt olarak sadece veritabanının sürümünü okuduk; bu bilgi tek başına zararsız. Ama bunu okuyabilmemiz, aynı açıkla kullanıcı tablonu, parolaları ve siparişleri de okuyabileceğimiz anlamına gelir. Önemsiz bir veriyi çekebilmek, her veriyi çekebilmenin kapısıdır. Biz kasıtlı olarak hassas veriye dokunmadık; kötü niyetli biri dokunurdu."
  fix_steps: ["..."]
  fix_prompt: "..."
  impact: { who: "...", ease: "...", consequence: "...", timeline: [...], fix_minutes: N }
```
- `escalation` alanı eksikse i18n testi başarısız olur (mevcut eksik-metin testini genişlet).
- Kanıt: isteğin/yanıtın maskeli özeti + tekrarlanabilir güvenli `curl` (hassas değerler maskeli, `select=*` gibi zararsız değerler maskesiz — Aşama 0'da düzeltildi).

---

## 12. Skorlama (Faz 3'e özel)

Faz 3 bulguları doğası gereği gerçekten sömürülebilir delikler; Faz 1/2 skor mantığı yetmez.
- Faz 3 bulguları çoğunlukla critical/high. Doğrulanmış tek bir "RLS yazma açık", "kimliksiz veri okuma", "SQLi" veya "SSRF" → critical.
- **Başlık metrik puan değil, sayıdır:** "3 kritik, sömürülebilir açık bulundu." Ücretli bir sızma testinde mesaj budur, 0-100 skoru değil.
- Yine de yeniden-tarama farkı için bir skor tutulur: en az bir critical → genel ≤ 20; eşikler `docs/decisions.md`'ye.
- Faz 3 raporu kendi önem sıralı listesini gösterir; Faz 1/2 skoruyla harmanlanmaz, yan yana durur.

---

## 13. Rapor (Aşama 1 eklentileri)

Faz 2 rapor altyapısını kullanır, üstüne:
- **Başlık:** "N sömürülebilir açık" + severity dağılımı.
- **Üç durum ayrımı:** her test "güvenli / açık / uygulanamaz / atlandı (onay yok)". "Uygulanamaz" ve "atlandı" ayrı bölümde; kullanıcı neyin neden bakılmadığını görür (ve yazma/B onayı vererek daha derin tarama yapabileceğini anlar).
- **Her bulguda:** kanıt + `escalation` çevirisi + düzeltme adımları + tek prompt.
- **Test edilmemiş kapılar (Faz 3→Seviye B köprüsü):** Seviye B onayı verilmediyse, "IDOR, yetki yükseltme, paywall gibi açıklar için giriş erişimi vermedin; bunlar **test edilmedi**" + Seviye B'yi açma çağrısı.
- **Denetim özeti:** kaç istek atıldı, hangi origin'e, kaç sentinel kayıt oluşturulup silindi (müşteriye "ne yaptık" şeffaflığı).
- LLM metinleri (varsa) düz metin render; XSS yok.

---

## 14. Config (yeni `LC_` anahtarları)
```
PHASE3_CANARY_DOMAIN=oob.sonoyun.space
PHASE3_RATELIMIT_FREE_ATTEMPTS=20      # para harcatmayan endpoint (login, sahte kimlik)
PHASE3_RATELIMIT_COST_ATTEMPTS=5       # OTP/SMS/e-posta gönveren endpoint (para-duyarlı)
PHASE3_WRITE_BAAS_DEFAULT=true         # BaaS veri katmanı yazma testleri varsayılan açık
PHASE3_WRITE_API_DEFAULT=false         # uygulama API'sine yazma varsayılan kapalı
PHASE3_INJECTION_READ_METADATA=true    # zararsız metadata (sürüm vb.) okuma kanıtı
PHASE3_SCORE_WEIGHTS={...}             # Faz 3'e özel ağırlık/eşik
```

---

## 15. Milestone'lar (Aşama 1)
Her milestone sonunda: ruff + pytest temiz, `docker compose up` çalışıyor, `docs/decisions.md` ve `docs/checks.md` güncel. AGENTS.md "Genelleme kuralları" geçerli; her testin "neyi yakalar / neyi kaçırabilir" notu `docs/checks.md`'ye.

- **A1.1 — Orkestratör canlanıyor:** tespit→paket seçimi, `applies_when` akışı, üç-durum raporlama altyapısı, Faz 3 skorlaması, `escalation` i18n alanı + eksik-metin testi. (Hâlâ sıfır gerçek test; sahte testle akış doğrulanır.)
- **A1.2 — Jenerik paket, yazma gerektirmeyenler:** Bölüm 4'ün `mutates=hayır` testleri (unauth_data, cors, verbose_errors, idor_unauth_read, jwt, redirect, host_header, sensitive_paths, graphql, dir_listing).
- **A1.3 — SSRF kanaryası:** kanarya servisi + Caddy + DNS (ops.md), `generic.ssrf`, kanarya testleri.
- **A1.4 — Injection paketi:** `generic.inj.*`, Bölüm 9 metodolojisi, zararsız metadata okuma, tam test.
- **A1.5 — Rate-limit:** `generic.ratelimit.*`, Bölüm 8 (sahte kimlik, para-duyarlı sayı).
- **A1.6 — Supabase paketi:** Bölüm 5; `read_open`/`column_exposure`/`rpc`/`storage` (yazma hariç) önce, sonra `rls.write_open`/`auth` (mutation guard ile).
- **A1.7 — Firebase paketi:** Bölüm 6; okuma önce, yazma mutation guard ile.
- **A1.8 — Yazma onay modeli + webhook:** Bölüm 10 onay ekranı (tek kurulum adımı), BaaS/API yazma ayrımı, `generic.webhook.no_signature`, `mass_assignment`/`upload` (koşullu).
- **A1.9 — Rapor:** Bölüm 13 tamamı.
- **A1.10 — Canlı doğrulama (geçiş kapısı):** Kendi demo sitelerimizde (kasıtlı açıklı + temiz) uçtan uca; gerçek Supabase/Firebase projesiyle (bizim test projemiz) RLS/kurallar açık ve kapalı senaryoları. Bulgular doğru, yanlış pozitif yok, mutation guard hiç yetim bırakmıyor, kapasite CX23'te ölçüldü. Sonuç `docs/decisions.md`'ye. **Tamamlandı 2026-11-30** (`docs/decisions.md` → A1.10 canlı turlar).

---

## 16. Test paketi (Aşama 1 geçiş kapısı)
Hepsi geçmeden Aşama 2'ye geçilmez. Dış ağa çıkılmaz: sahte hedef sunucu (yerel), sahte Supabase/Firebase (kayıtlı yanıtlar/respx), sahte kanarya.

**Akış ve güvenlik**
- [x] `mutates` test, yazma onayı yokken atlanıyor ("atlandı" durumu).
- [x] Kapsam dışı/sahiplik iptali her Aşama 1 testinde de geçerli (Aşama 0 guard'ları devrede).
- [x] Hiçbir test mutation guard dışında yazmıyor; sentinel dışı kayda dokunmuyor (sahte backend ile).
- [x] Kanarya isabeti doğru nonce'a bağlanıyor; isabet yoksa SSRF "güvenli" raporlanıyor.
- [x] Rate-limit testi sahte kimlik kullanıyor; para-duyarlı endpoint'te deneme sayısı sınırı aşmıyor.
- [x] Injection testleri sadece metadata okuyor; gerçek tablo/satır okuma/yazma/silme girişimi yok (sahte backend ile kanıtla).

**Bulgu doğruluğu (her paket, AGENTS.md genelleme kuralları: en az 3 farklı yapı + en az 2 yanlış-pozitif testi)**
- [x] Jenerik: açık ve temiz senaryolar ayrışıyor.
- [x] Supabase: RLS açık → bulgu; RLS doğru → "güvenli"; Supabase yok → "uygulanamaz".
- [x] Firebase: aynı üç durum.
- [x] Webhook: imzasız reddediliyorsa "güvenli", işliyorsa bulgu; sahte başarı gönderilmiyor (testle kanıtla).

**Rapor**
- [x] Her bulguda `escalation` çevirisi var ve boş değil.
- [x] "Uygulanamaz" ve "atlandı" raporda "güvenli"den ayrı.
- [x] Faz 3 skoru Faz 1/2 ile harmanlanmıyor.

---

## 17. Aşama 1 "bitti" tanımı
- [x] Jenerik + Supabase + Firebase paketleri testleriyle mevcut; orkestratör tespit edip doğru paketi seçiyor.
- [x] SSRF kanaryası canlıda çalışıyor; kör SSRF kanıtlanabiliyor.
- [x] Yazma testleri BaaS/API ayrımıyla, tek kurulum adımındaki onayla; mutation guard hiç yetim kayıt bırakmıyor (canlı doğrulama).
- [x] Rate-limit testi gerçek hesap kilitlemeden, para harcatmadan limit var/yok tespit ediyor.
- [x] Injection testleri sadece zararsız metadata ile kanıtlıyor; her bulgu `escalation` çevirisi taşıyor.
- [x] Rapor üç durumu ayırıyor, Seviye B köprüsünü gösteriyor.
- [x] Bölüm 16'nın tamamı geçiyor; A1.10 canlı doğrulama `docs/decisions.md`'de.
- [x] Faz 3 hâlâ `LC_PHASE3_ENABLED` ile kapalı; canlıda açılış Aşama 3'teki yasal/ödeme kapısına bağlı.

---

## 18. Sonraki aşama (Aşama 2 — Seviye B önizleme)
Aşama 1 bitince son durumu Claude'a ileteceğiz; güncel bilgiyle Aşama 2 md'si yazılacak: 3 seçenekli oturum erişimi (önerilen en başta, parola seçeneği kararı §19), şifreli kimlik bilgisi kasası, iki-hesap diff mantığı, IDOR/yetki yükseltme/mass assignment/paywall/oturum testleri. Bu testler Aşama 1'in jenerik ve vendor testlerini **kimlik doğrulamalı bağlamda** da koşar.

## 19. Açık kararlar (Aşama 1'i bloklamaz)
- Seviye B oturum menüsünde parola seçeneği tutulacak mı, yoksa token + "kendi açtığın hesap" mı? (Aşama 2)
- Faz 3 soft-launch sadece A ile mi? (Aşama 3)
- Faz 3 rapor saklama süresi 7 gün mü, daha uzun mu? (Aşama 3)
- HTTPS wildcard kanarya sertifikası ve DNS düzeyi kanarya ne zaman? (Aşama 1 sonrası)
