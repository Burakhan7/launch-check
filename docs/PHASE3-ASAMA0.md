# PHASE3-ASAMA0.md — Faz 3 Aşama 0: Ortak Temel (güvenli aktif test altyapısı)

Bu dosya Codex için Faz 3'ün ilk aşamasının tam tanımıdır. Kod yazmadan önce `AGENTS.md`, `docs/PHASE2.md`, `docs/PRE_PHASE3.md` ve `docs/decisions.md`'yi oku. Faz 1 ve Faz 2 tamamlandı ve canlıda; Faz 3 onların üstüne kurulur, ikisinin davranışını da bozmaz.

**Aşama 0'ın tek işi:** Aktif (gerçek istek atan) testleri güvenle çalıştıracak altyapıyı kurmak. **Bu aşamada hiçbir açık testi (zafiyet kontrolü) yazılmaz.** Testler Aşama 1 (Seviye A) ve Aşama 2 (Seviye B)'de gelir. Aşama 0, o testlerin üstünde koşacağı şasidir ve kendi başına hedefe zarar veremeyecek, kapsam dışına çıkamayacak şekilde kanıtlanır.

---

## 0. Yol haritası (bu dosyanın bağlamı)

Faz 3, kullanıcının **sahipliğini doğruladığı** sitede, **açık izniyle**, gerçek istekler atarak zafiyet arayan **ücretli** aşamadır. İki seviye vardır:

| Seviye | Erişim | Ne test eder | Gereksinim |
|---|---|---|---|
| **A** | Kimlik doğrulamasız | RLS/açık DB, kimliksiz API, webhook imzası, CORS, injection, bilgi sızıntısı, açık bucket | Sadece sahiplik doğrulaması (DNS TXT) |
| **B** | Giriş yapmış kullanıcı | IDOR, yetki yükseltme, mass assignment, paywall baypas, oturum geçersizleşme | Sahiplik + kullanıcının verdiği oturum erişimi |

**İnşa sırası (kesin, sırayla — bir arada değil):**
1. **Aşama 0 — Ortak temel** *(bu dosya)*: sahiplik kapısı, kapsam kilidi, güvenli istek motoru, zarar vermeyen yazma/geri alma, kanıt, orkestratör iskeleti. Hiç test yok.
2. **Aşama 1 — Seviye A**: tespit→paket eşleme, jenerik paket (~20 test, vendor bağımsız), Supabase paketi, Firebase paketi, sonra diğer vendor paketleri aşamalı. A tek başına satılabilir.
3. **Aşama 2 — Seviye B**: 3 seçenekli oturum erişim akışı (önerilen en başta), şifreli kimlik bilgisi kasası, iki-hesap diff mantığı, B testleri. A'nın motorunu aynen kullanır.
4. **Aşama 3 — Rapor, ödeme, yasal**: Faz 3 raporu, ödeme entegrasyonu (Aşama 1'e paralel yürüyebilir), yasal metinler + hukukçu kontrolü.

**Neden bu sıra:** A, B'nin kimlik bilgisi saklama/kasa yükünü gerektirmez; motoru (tespit → paket → istek → kanıt → rapor) daha az riskli zeminde kanıtlarsın. B, A'nın kurduğu her şeyi kullanır, üstüne sadece oturum bağlamını ekler. Kimlik bilgisi kasası Faz 3'ün en hassas kodu; motor kanıtlandıktan sonra en sona yazılır.

**Bağımlılık:** `docs/PRE_PHASE3.md`'deki operasyon işleri (izleme, uyarı, yedek, CX23 kapasite ölçümü, sunucu kararı) **Aşama 0 bitmeden tamamlanmalı.** Aktif test yapan bir sistemin izlemesiz/yedeksiz çalışması kabul edilemez.

---

## 1. Faz 3'ün değişmez ilkeleri (hiçbiri ihlal edilemez)

Bunlar Aşama 0'da koda gömülür ve testle kanıtlanır. Aşama 1-2'deki her test bunlara uymak zorundadır.

1. **Sahiplik şart.** Hiçbir aktif istek, sahipliği doğrulanmamış bir origin'e gitmez. Doğrulama her taramanın **başında yeniden** yapılır.
2. **Kapsam kilidi.** Aktif istekler yalnızca doğrulanmış origin'lere gider. Kapsam dışı bir host'a istek, isteğin **kendisi** tarafından (sözleşmeyle değil, kodun zorunlu kıldığı bir engelle) reddedilir. Faz 3, Faz 2'nin rakip/referans site tarama kodunu **asla** çağırmaz.
3. **Zarar verme.** Hiçbir test mevcut veriyi değiştirmez veya silmez. Yazma testleri yalnızca kendi oluşturdukları, işaretli test kaydı üzerinde çalışır ve işlem sonunda onu garantili temizler.
4. **Kanıt, yağma değil.** Bir test açığı **asgari güvenli probla** kanıtlar ve durur. Tüm veriyi çekmez, daha derine inmez, başka sisteme sıçramaz. Örneğin RLS açıksa "bir satır döndü" yeter; tüm tabloyu indirmez.
5. **Kendini tanıt.** Her aktif istek, sabit bir User-Agent ve `X-LaunchCheck-Scan: <scan_id>` başlığı taşır; müşteri kendi loglarında trafiğimizi görüp ayırt edebilsin.
6. **Hedefi koru.** Hız sınırlı, kademeli; hedef yavaşlar veya hata vermeye başlarsa geri çekilir, gerekirse durur. Müşterinin canlı sitesini çökertmek yasak.
7. **Durdurulabilir.** Kullanıcı taramayı her an iptal edebilir; sistem de hedef sıkıntıya girerse veya bütçe aşılırsa kendiliğinden durur.
8. **Her şey loglanır.** Her istek (metot, ID'leri maskelenmiş URL şablonu, durum kodu) denetim loguna yazılır. Secret ve kişisel veri kanıtlarda maskelenir.
9. **İzinle.** Tarama öncesi kullanıcının açık onayı (kapsam + ne yapılacağı) alınır ve değiştirilemez bir kayıt olarak saklanır.
10. **Minimum veri.** Faz 1/2 kuralları geçerli: kanıtlar ve loglar 7 gün sonra silinir (Faz 3 raporunun daha uzun saklanması gerekip gerekmediği Aşama 3'te karara bağlanır; `docs/decisions.md`'ye açık soru olarak yaz).

---

## 2. Kod yerleşimi

Faz 3, Faz 2'nin `deep/` dünyasından ayrı, yeni bir üst klasörde yaşar: `active/`. Faz 2'nin egress/SSRF proxy'si yeniden kullanılır, kopyalanmaz.

```
src/launchcheck/
├── active/
│   ├── orchestrator.py       # paket seçimi (applies_when), test yürütme — Aşama 0'da SIFIR test
│   ├── model.py              # ActiveCheck taban sınıfı (Check'i genişletir)
│   ├── context.py            # ActiveContext: kapsam, Faz 2 parmak izi, istek motoru, mutation guard
│   ├── ownership/
│   │   ├── challenge.py       # DNS TXT meydan okuması üretimi
│   │   ├── verify.py          # DNS TXT doğrulama + tarama başında yeniden doğrulama
│   │   └── scope.py           # kapsam kilidi: in-scope origin guard
│   ├── consent.py            # onay metni sürümü + değiştirilemez kayıt
│   ├── engine/
│   │   ├── client.py          # hız sınırlı, proxy'li, kendini tanıtan istek istemcisi + kapsam guard
│   │   ├── budget.py          # istek/süre/bayt bütçeleri
│   │   ├── health.py          # hedef sıkıntı tespiti (gecikme, 5xx), geri çekilme/durma
│   │   └── killswitch.py      # kullanıcı iptali + otomatik iptal
│   ├── mutation/
│   │   ├── guard.py           # tek yazma kapısı; her yazma buradan geçer
│   │   ├── sentinel.py        # test kayıtlarını benzersiz işaretle
│   │   ├── cleanup.py         # telafi işlemi kaydı, çalıştırma, doğrulama, yetim raporu
│   │   └── dryrun.py          # kuru mod: hiçbir şey yazmadan planı çıkar
│   ├── evidence.py           # istek/yanıt yakalama, maskeleme, tekrarlanabilir kanıt
│   ├── audit.py              # her isteğin denetim logu
│   └── packs/                # Aşama 0'da BOŞ. Aşama 1: generic/, supabase/, firebase/...
├── checks/                   # Faz 1/2 (değişmez)
└── deep/                     # Faz 2 (değişmez; egress proxy buradan tekrar kullanılır)
```

Faz 3 için ayrı bir worker kuyruğu (`active`) ve gerekiyorsa ayrı worker süreci; Faz 1/2 kuyrukları Faz 3 yüzünden beklemez. `docker-compose`'a `worker-active` servisi (kaynak limitli, read-only root, egress proxy ile). Kaynak kararı `docs/PRE_PHASE3.md` B3 ölçümüne göre; ölçüm yetersizse `docs/decisions.md`'ye yaz ve en düşük eşzamanlılıkla (1) başla.

---

## 3. Sahiplik kapısı (`active/ownership/`)

Senin kararın: **DNS TXT'yi her türlü yaptırıyoruz.** Aşama 0 sadece DNS TXT yöntemini uygular; dosya/meta yöntemleri gerekirse sonra eklenir.

### 3.1 Meydan okuma (`challenge.py`)
- `POST /api/phase3/verify/start { origin }` → sunucu rastgele, tahmin edilemez bir `token` üretir (`lc_verify_<32+ karakter>`), bir `verification` kaydı açar (`status=pending`, `expires_at=+24 saat`, `LC_PHASE3_VERIFY_TTL_H`; ilk taslaktaki "+24s" yazım hatasıydı).
- Kullanıcıya gösterilecek kayıt: `_launchcheck.<kayıtlı-alan-adı>` host'una `TXT` değeri `launchcheck-verify=<token>`. (Kök TXT yerine `_launchcheck` alt kaydı; kök TXT'de SPF vb. ile karışmasın.)
- Origin normalize edilir (şema+host+port), kayıtlı alan adı `tldextract` ile çıkarılır (offline liste). SSRF/geçersiz host kontrolü burada da yapılır.

### 3.2 Doğrulama (`verify.py`)
- `POST /api/phase3/verify/check { verification_id }` → DNS'te `_launchcheck.<domain>` TXT kayıtları çözülür (dnspython, mevcut SSRF/DNS kurallarıyla, timeout 20 sn). Beklenen token birebir eşleşirse `status=verified`, `verified_at` yazılır.
- Doğrulama, taramanın değil **o origin'in** sahipliğini kanıtlar; bir doğrulama, saklama süresi içinde (`LC_PHASE3_OWNERSHIP_TTL_H`) birden fazla tarama için kullanılabilir. Ama (3.4) her tarama başında yeniden kontrol edilir.
- Hatalar: `txt_not_found`, `token_mismatch`, `dns_timeout`, `expired`.

### 3.3 Kapsam kilidi (`scope.py`) — Faz 3'ün en kritik güvenlik parçalarından
- Bir tarama bir **kapsam** taşır: doğrulanmış origin(ler)in kümesi.
- **Alt alan adları:** Varsayılan olarak sadece doğrulanan tam origin kapsamdadır. Alt alan adları ancak kullanıcı onları da ayrıca doğrularsa (her biri için ayrı TXT) veya kayıtlı alan adının tamamı için bir "wildcard sahiplik" kanıtı verirse kapsama girer. Faz 2'nin bulduğu alt alan adları **otomatik kapsama girmez.**
- `scope.is_in_scope(url) -> bool`: şema, host ve portu kapsam kümesiyle karşılaştırır. Host eşleşmesi tam eşleşme veya açıkça doğrulanmış alt alan adıdır; soneki aynı diye geçmez (`evil-siten.com`, `siten.com` değildir).
- Bu guard **istek istemcisinin içine** gömülür (bkz. 5.1), yani bir test kapsam dışına istek atmaya çalışırsa istek hiç gönderilmez, exception atılır. Sözleşmeye değil, koda güvenilir.

### 3.4 Tarama başında yeniden doğrulama
- Aktif taramanın ilk adımı her zaman sahipliği **yeniden** kontrol etmektir. TXT kaydı artık yoksa veya değiştiyse tarama `ownership_revoked` ile reddedilir.
- Neden: kullanıcı bir alan adını doğrular, sonra bırakır/başkası alır; eski doğrulama geçerli kalırsa başkasının sitesine aktif test atarız.
- Uzun taramalarda (`> LC_PHASE3_REVERIFY_INTERVAL_S`) periyodik olarak da tekrar kontrol edilir; değişmişse tarama durur.

---

## 4. Onay (`consent.py`)
- Tarama başlatılmadan kullanıcı, kapsamı ve ne yapılacağını açıkça onaylar (checkbox değil, metni gösteren ve "Bu origin'in sahibiyim ve aktif güvenlik testi yapılmasına izin veriyorum" onayı).
- Onay metninin bir **sürümü** vardır; hangi sürümün onaylandığı kaydedilir.
- `consent_records` değiştirilemez (append-only): origin kapsamı, seviye (A / A+B), onay metni sürümü, zaman, IP hash. Bu kayıt olmadan tarama başlamaz.
- Metinde: kapsam sınırı, zarar vermeme taahhüdü, testin kötüye kullanım amaçlı istenemeyeceği, raporun tavsiye niteliği, sorumluluk sınırı. **Taslak repoda; Aşama 3'te hukukçu kontrolünden geçmeden Faz 3 ücretli olarak açılmaz** (`docs/decisions.md`'ye not).

---

## 5. Güvenli istek motoru (`active/engine/`)

### 5.1 İstemci (`client.py`)
Tüm aktif istekler sadece bu istemciden geçer. Kurallar:
- **Kapsam guard:** Her istekte `scope.is_in_scope(url)`; değilse `OutOfScopeError`, istek gönderilmez.
- **Proxy:** Faz 2'nin egress/SSRF proxy'si üzerinden (iç ağ, metadata IP, özel IP erişimi engellenir). Kapsam guard proxy'ye ek bir kattır, ikisi birden.
- **Kendini tanıtma:** `User-Agent: LaunchCheckBot/1.0 (+https://<domain>/bot)` ve `X-LaunchCheck-Scan: <scan_id>` her istekte.
- **Timeout:** bağlantı 5 sn, toplam istek 15 sn.
- **Kayıt:** her istek `audit.py`'ye düşer (metot, maskeli URL, durum, süre, bayt).
- **İdempotent/güvenli varsayılan:** GET dışı metotlar yalnızca mutation guard üzerinden (6. bölüm) çağrılabilir; doğrudan POST/PUT/DELETE çağrısı yasak (testle kanıtla).

### 5.2 Bütçe (`budget.py`)
- Tarama başına: toplam istek sayısı (`LC_PHASE3_MAX_REQUESTS`), toplam süre (`LC_PHASE3_SCAN_TIMEOUT_S`), toplam indirilen bayt.
- Hedef başına saniyedeki istek (`LC_PHASE3_RPS`, varsayılan düşük, ör. 2) ve eşzamanlı bağlantı sınırı.
- Bütçe aşılırsa tarama `budget_exceeded` ile durur (kısmi sonuç raporlanır).

### 5.3 Hedef sağlığı (`health.py`)
- Yanıt sürelerini ve hata oranını kayan pencerede izler.
- Ardışık N 5xx, belirgin gecikme artışı veya bağlantı hatası → kademeli geri çekilme (RPS düşür), devam ederse `target_unhealthy` ile durur.
- Amaç: müşterinin canlı prod sitesini bizim yüzümüzden çökertmemek. Bu, satılabilirliğin de şartı.

### 5.4 Acil durdurma (`killswitch.py`)
- **Kullanıcı iptali:** `POST /api/phase3/scans/{id}/abort` → tarama ilk güvenli noktada durur, mutation guard açık kalan her yazmayı temizler.
- **Otomatik iptal:** sağlık bozulması, bütçe aşımı, sahiplik iptali, beklenmedik hata sayısı eşiği.
- İptal her durumda `mutation/cleanup` çalıştırır; yarım kalan test kaydı bırakmaz.

---

## 6. Zarar vermeyen yazma/geri alma çerçevesi (`active/mutation/`) — en çok mühendislik isteyen parça

Bazı testler (örneğin "anon key ile insert yapılabiliyor mu") yazma gerektirir. Bu çerçeve, yazmanın müşterinin verisine asla zarar vermemesini garanti eder.

### 6.1 Kurallar
- **Tek kapı:** Her yazma (`POST/PUT/PATCH/DELETE` ve DB insert/update) yalnızca `mutation.guard` üzerinden yapılır. Guard dışı yazma koda gömülü olarak imkânsız (testle kanıtla).
- **Sadece kendi oluşturduğunu değiştir:** Guard yalnızca **yeni, işaretli (sentinel)** kayıt oluşturmaya izin verir. Mevcut bir kaydı update/delete etmek yasaktır. (Yetki testleri için "mevcut kaydı değiştirebiliyor mu" sorusu Seviye B'de, kullanıcının kendi test hesabının kendi kaydı üzerinde ve kullanıcı onayıyla ele alınır; Aşama 2'de tanımlanacak. Aşama 0 çerçevesi "mevcut veriye dokunma"yı varsayılan ve zorunlu kılar.)
- **Sentinel:** Oluşturulan her test kaydı benzersiz, tanınabilir bir imza taşır (`sentinel.py`): ör. bir alanda `launchcheck-test-<scan_id>-<nonce>`. Böylece hem temizlikte bulunur hem de müşteri loglarında ayırt edilir.
- **Telafi kaydı:** Guard bir kayıt oluşturur oluşturmaz, onu geri alacak işlemi (sil/iptal et) bir **telafi kuyruğuna** yazar. Oluşturma başarılı ama telafi kaydı yazılamadıysa işlem başarısız sayılır.
- **Garantili temizlik:** Tarama bitişinde (başarı, hata, iptal — hepsinde, `finally`) telafi kuyruğu çalıştırılır ve **doğrulanır** (kayıt gerçekten silindi mi diye tekrar kontrol).
- **Yetim raporu:** Temizlik başarısız olursa (ör. silme yetkimiz yok), kullanıcıya tam tanımlayıcılarla bildirilir: "Şu test kayıtlarını biz oluşturduk ama silemedik, lütfen elle sil: <liste>". Sessizce bırakılmaz.
- **Kuru mod (`dryrun.py`):** Varsayılan çalıştırma, önce kuru modda planı çıkarır (hangi yazma yapılacak); yazma testleri yalnızca kullanıcı yazma testlerine de onay verdiyse gerçek modda çalışır. Onay yoksa yazma testleri atlanır, rapora "yazma testleri için ayrı onay verilmedi" yazılır.

### 6.2 Aşama 0'da ne yazılır
- Guard, sentinel, cleanup, dryrun ve yetim raporu altyapısı tam yazılır.
- Ama **gerçek bir zafiyet testi yazılmaz.** Bunun yerine çerçeveyi kanıtlayan **sahte bir test** ve **sahte bir backend** (test fixture'ı) kullanılır: sahte backend'e sentinel kayıt oluşturulur, temizlik çalışır ve doğrulanır; temizlik başarısızlığı simüle edilir ve yetim raporu üretilir; mevcut (sentinel olmayan) kayda dokunulmadığı kanıtlanır.

---

## 7. Kanıt ve denetim (`evidence.py`, `audit.py`)
- **Kanıt:** Bir bulgunun kanıtı = isteğin ve yanıtın maskeli özeti + tekrarlanabilir güvenli bir `curl` eşdeğeri (secret/PII maskeli). Tam yanıt gövdesi saklanmaz; sadece açığı kanıtlayan asgari kısım.
- **Maskeleme:** Mevcut `mask_secret` ve PII kuralları; kanıtta ve logda asla tam secret, tam token, tam kişisel veri.
- **Denetim logu:** Her aktif istek audit'e düşer. Bu log hem güven (müşteriye "ne yaptık" raporu) hem de hata ayıklama içindir. 7 günde silinir.

---

## 8. Test modeli ve orkestratör (`active/model.py`, `active/orchestrator.py`)

### 8.1 ActiveCheck modeli
Mevcut `Check` sınıfını genişletir:
```python
class ActiveCheck(Check):
    phase: int = 3
    pack: str                      # "generic" | "supabase" | "firebase" | ...
    level: Literal["A", "B"]       # A: kimlik doğrulamasız, B: oturum gerekli
    mutates: bool = False          # yazma yapıyor mu (ek onay gerektirir)
    def applies_when(self, ctx: ActiveContext) -> bool: ...   # tespit koşulu
    async def run(self, ctx: ActiveContext) -> list[Finding]: ...
```
- `applies_when`: Faz 2 parmak izine bakar (ör. Supabase paketi sadece Supabase tespit edilmişse). Jenerik paket testleri `return True`.
- `level="B"` testleri yalnızca oturum erişimi verildiyse çalışır (Aşama 2).
- `mutates=True` testleri yalnızca yazma onayı verildiyse çalışır.

### 8.2 Orkestratör — Aşama 0'da atıl (inert)
- Tespit → uygulanabilir paketleri ve testleri seç → sırayla, bütçe ve sağlık kontrolü altında çalıştır → bulguları yaz.
- **Aşama 0'da kayıtlı Faz 3 testi SIFIRDIR.** Orkestratör, sahiplik yeniden doğrulaması dışında hedefe hiçbir aktif istek atmadan "done" ile biter. Bu, denetim loguyla kanıtlanır (log sadece sahiplik DNS kontrolünü içerir, hedefe HTTP isteği yok).
- Bu atıl hâl, Aşama 1'e geçiş kapısıdır: makine güvenli, kapsamlı, durdurulabilir ve zarar vermeyen biçimde çalışıyor; sadece içine konacak testler eksik.

---

## 9. Veri modeli (Alembic migration)

```
scans (ek kolonlar — phase=3 için)
  scope              jsonb null    # {"origins": ["https://siten.com"]}
  ownership_id       UUID null FK -> ownership_verifications
  consent_id         UUID null FK -> consent_records
  level              text null     # "A" | "A+B"
  abort_reason       text null     # user_abort | budget_exceeded | target_unhealthy | ownership_revoked | error

ownership_verifications (yeni)
  id            UUID PK
  origin        text
  registrable_domain text
  method        text          # "dns_txt" (şimdilik tek)
  token         text          # tahmin edilemez
  status        text          # pending | verified | expired
  created_at, verified_at, expires_at timestamptz

consent_records (yeni, append-only)
  id            UUID PK
  scope         jsonb
  level         text
  consent_text_version text
  ip_hash       text
  created_at    timestamptz

mutation_log (yeni)
  id            UUID PK
  scan_id       UUID FK -> scans ON DELETE CASCADE
  sentinel      text          # oluşturulan kaydın imzası
  target_ref    text          # nerede oluşturuldu (maskeli)
  cleanup_status text         # pending | done | failed
  created_at, cleaned_at timestamptz

active_audit (yeni)
  id            bigserial PK
  scan_id       UUID FK -> scans ON DELETE CASCADE
  method        text
  url_template  text          # ID'ler {id} ile maskeli
  status        int
  duration_ms   int
  created_at    timestamptz
```
- Faz 1/2 `scans`/`findings` yapısı korunur; `findings`'e Faz 3 bulguları `source_phase=3`, `module=pack adı` ile yazılır.
- 7 günlük silme cron'u bu tabloları da kapsar; `mutation_log`'da `cleanup_status=failed` olan kayıt varsa silme öncesi uyarı (yetim veri hâlâ müşteride olabilir).
- **Kimlik bilgisi kasası Aşama 0'da YOK** (Seviye B, Aşama 2). Sadece tasarımda yeri ayrılır.

---

## 10. API

```
POST /api/phase3/verify/start      { origin } -> { verification_id, dns_record: {host, type:"TXT", value} }
POST /api/phase3/verify/check      { verification_id } -> { status, error? }
POST /api/phase3/scans             { verification_id, consent:true, level:"A", allow_mutations:false }
                                   -> 202 { scan_id }   (Aşama 0: orkestratör atıl çalışır)
GET  /api/phase3/scans/{id}        -> { status, progress, scope, abort_reason?, audit_summary }
GET  /api/phase3/scans/{id}/events -> canlı olay akışı (Faz 2'nin events altyapısını kullan)
POST /api/phase3/scans/{id}/abort  -> kill-switch
```
- `scans` ön koşulları: `verification.status=verified`, `consent=true`, sahiplik TTL içinde. Değilse `ownership_required` / `consent_required` / `ownership_expired`.
- `level:"A+B"` ve oturum erişimi Aşama 2'de eklenir; Aşama 0'da sadece `level:"A"` kabul (ileriye dönük alan olarak dursa da B yolu kapalı).
- Rate limit (Redis, IP hash): Faz 3 ücretli olduğundan kuyruk ve limit Aşama 3'te ödeme kimliğine bağlanacak; Aşama 0'da IP başına günlük düşük bir sınır ve `LC_PHASE3_QUEUE_MAX`.

---

## 11. Config (yeni `LC_` anahtarları, `.env.example`'da yorumlu)
```
PHASE3_OWNERSHIP_TTL_H=168          # doğrulanmış sahipliğin geçerlilik süresi
PHASE3_REVERIFY_INTERVAL_S=300      # uzun taramada periyodik yeniden doğrulama
PHASE3_MAX_REQUESTS=1500            # tarama başına toplam aktif istek
PHASE3_SCAN_TIMEOUT_S=1800          # sert süre sınırı
PHASE3_RPS=2                        # hedef başına saniyedeki istek (düşük başla)
PHASE3_MAX_CONCURRENT=1             # eşzamanlı Faz 3 taraması (B3 ölçümüne göre)
PHASE3_QUEUE_MAX=10
PHASE3_UNHEALTHY_5XX_STREAK=5       # ardışık 5xx eşiği
PHASE3_CONSENT_TEXT_VERSION=1
```

---

## 12. Milestone'lar (Aşama 0)
Her milestone sonunda: ruff + pytest temiz, `docker compose up` çalışıyor, `docs/decisions.md` güncel.

- **S0.1 — Veri ve iskelet:** Migration (§9), config (§11), `active/` paket iskeleti, `worker-active` servisi, boş orkestratör.
- **S0.2 — Sahiplik + kapsam:** `ownership/` (challenge, verify, scope), tarama başında yeniden doğrulama, API verify uçları. **Bölüm 14'teki kapsam testleri geçmeden ilerleme.**
- **S0.3 — Onay:** `consent.py`, append-only kayıt, onay metni taslağı, API.
- **S0.4 — Güvenli istek motoru:** `engine/` (client+kapsam guard, budget, health, killswitch), egress proxy entegrasyonu, audit log.
- **S0.5 — Zarar vermeyen çerçeve:** `mutation/` (guard, sentinel, cleanup, dryrun, yetim raporu) + sahte backend/sahte test fixture'ı.
- **S0.6 — Kanıt:** `evidence.py`, maskeleme.
- **S0.7 — Orkestratör (atıl) + model:** `ActiveCheck`, `applies_when`, paket seçimi, sıfır testle uçtan uca atıl tarama.
- **S0.8 — API + olaylar + iptal:** tüm uçlar, canlı olay akışı, kill-switch.
- **S0.9 — Güvenlik test paketi (geçiş kapısı):** Bölüm 14'ün tamamı. Bu geçmeden Aşama 1'e başlanmaz.

---

## 13. Güvenlik (aktif test altyapısı — zorunlu)
Bölüm 1'deki ilkeler burada koda bağlanır:
- **Kapsam guard istemcinin içinde**, sözleşme değil zorunluluk olarak (testli).
- **Egress proxy** Faz 2'den; kapsam guard ikinci kat.
- **Sahiplik yeniden doğrulama** her taramanın ilk adımı.
- **Mutation guard** dışında yazma imkânsız (testli).
- **Kill-switch** her yolda `cleanup` çalıştırır.
- **Loglama:** tam secret/PII/token hiçbir yere yazılmaz; audit sadece maskeli.
- **Faz ayrımı:** Faz 3 orkestratörü Faz 1/2'nin rakip/referans tarama kodunu çağırmaz; Faz 3 testleri Faz 1/2 taramalarında çalışmaz (faz kapılama testi).
- **Yasal:** Türkiye'de izinsiz erişim TCK 243 kapsamındadır; burada erişim site sahibinin açık izniyle **yetkilendirilmiştir**. Onay metni ve kapsam bu yetkilendirmenin kaydıdır. Aşama 3'te hukukçu kontrolü şart.

---

## 14. Aşama 0 güvenlik test paketi (Aşama 1'e geçiş kapısı)
Hepsi geçmeden Aşama 1'e başlanmaz. Tarayıcı/ağ gerektiren testler yerel test sunucusu + kayıtlı yanıtlarla (respx), dış ağa çıkmadan.

**Sahiplik ve kapsam**
- [x] Doğru TXT ile doğrulama başarılı; yanlış/eksik token reddediliyor; süresi dolmuş doğrulama reddediliyor. — tests/active/test_ownership_scope.py (verify), test_phase3_api.py
- [x] Doğrulanmamış origin'e tarama reddediliyor (`ownership_required`). — tests/active/test_phase3_api.py::test_unverified_origin_scan_rejected
- [x] Tarama başında TXT kaldırılmışsa tarama `ownership_revoked` ile duruyor. — tests/active/test_orchestrator.py::test_removed_txt_stops_scan_before_any_request; ayrıca gerçek worker container'ında
- [x] Kapsam dışı host'a istek `OutOfScopeError` atıyor ve **ağ isteği gönderilmiyor** (sahte istemciyle doğrula). — tests/active/test_ownership_scope.py::test_out_of_scope_request_is_never_sent
- [x] Sonek benzerliği kapsam saymıyor (`evil-siten.com` ≠ `siten.com`); açıkça doğrulanmamış alt alan adı kapsam dışı. — tests/active/test_ownership_scope.py::test_out_of_scope

**Güvenli istek motoru**
- [x] Her aktif istek egress proxy'den geçiyor; iç/özel/metadata IP engelleniyor (Faz 2 testlerini yeniden kullan). — tests/active/test_engine.py (gerçek yerel proxy; 10.x, 169.254.169.254, ::1; proxy kapsam filtresi)
- [x] Hız sınırı ve bütçe uygulanıyor; aşınca `budget_exceeded`. — tests/active/test_engine.py, test_orchestrator.py::test_budget_exceeded_stops_with_partial_result
- [x] Simüle 5xx akışında geri çekilme, devam ederse `target_unhealthy` ile durma. — tests/active/test_engine.py::test_5xx_stream_backs_off_then_stops, test_orchestrator.py::test_unhealthy_target_stops_scan
- [x] Kill-switch tarama ortasında durduruyor ve `cleanup` çalıştırıyor. — tests/active/test_orchestrator.py::test_killswitch_mid_scan_runs_cleanup
- [x] Her istek `X-LaunchCheck-Scan` ve bot UA taşıyor; audit log'a düşüyor. — tests/active/test_engine.py::test_every_request_identifies_itself_and_is_audited
- [x] GET dışı metot yalnızca mutation guard üzerinden gidebiliyor; doğrudan yazma imkânsız. — tests/active/test_engine.py::test_non_get_methods_cannot_be_sent_directly, test_write_requires_the_single_issued_permit

**Zarar vermeyen çerçeve (sahte backend ile)**
- [x] Kuru mod hiçbir şey yazmıyor, sadece plan çıkarıyor. — tests/active/test_mutation.py::test_dry_run_writes_nothing_and_returns_plan, test_orchestrator.py::test_dry_run_plans_but_does_not_write
- [x] Gerçek mod sentinel kayıt oluşturuyor; `finally`'de temizlik çalışıyor ve silindiği doğrulanıyor. — tests/active/test_mutation.py::test_real_mode_creates_sentinel_record_and_cleanup_verifies_deletion
- [x] Temizlik başarısızlığı simüle edildiğinde yetim raporu tam tanımlayıcılarla üretiliyor ve `mutation_log.cleanup_status=failed`. — tests/active/test_mutation.py::test_cleanup_failure_produces_orphan_report, test_orchestrator.py::test_orphans_reported_when_cleanup_fails
- [x] Mevcut (sentinel olmayan) kayda hiçbir koşulda dokunulmuyor. — tests/active/test_mutation.py::test_existing_record_is_never_touched, test_undo_must_reference_created_id_exactly
- [x] Yazma onayı verilmediyse `mutates=True` testler atlanıyor (Aşama 0'da sahte test ile). — tests/active/test_orchestrator.py::test_mutating_and_level_b_checks_skipped_without_permission

**Orkestratör atıl**
- [x] Sıfır Faz 3 testiyle tarama tamamlanıyor ve audit log'da hedefe **sahiplik DNS kontrolü dışında hiçbir istek yok.** — tests/active/test_orchestrator.py::test_inert_scan_sends_only_the_ownership_dns_check; Postgres + gerçek worker'da da
- [x] `applies_when` false dönen sahte test hiç çalışmıyor; true dönen sahte test çalışıyor (seçim mantığı doğru). — tests/active/test_orchestrator.py::test_applies_when_selects_checks

**Faz ayrımı ve onay**
- [x] Onaysız tarama reddediliyor (`consent_required`). — tests/active/test_phase3_api.py::test_scan_without_consent_rejected
- [x] Faz 3 testi (sahte) Faz 1/2 taramasında çalışmıyor; Faz 3 orkestratörü rakip/referans tarama kodunu çağırmıyor. — tests/active/test_phase_separation.py

---

## 15. Aşama 0 "bitti" tanımı
- [x] Doğrulanmış bir origin + onay ile, orkestratör atıl bir Faz 3 taraması çalıştırıyor; sahiplik yeniden doğrulaması dışında hedefe aktif istek yok (audit log ile kanıtlı). — test_orchestrator.py + gerçek worker container'ında duman testi (decisions.md)
- [x] Kapsam guard, güvenli istek motoru, kill-switch, bütçe, hedef sağlığı ve zarar vermeyen çerçeve çalışıyor ve Bölüm 14'ün tamamı geçiyor. — §14'ün tamamı geçiyor (tests/active, 144 test)
- [x] Hiç zafiyet testi (gerçek açık kontrolü) yazılmadı; `active/packs/` boş. — tests/active/test_phase_separation.py::test_stage0_has_no_vulnerability_tests
- [x] `docs/decisions.md` ve `docs/checks.md` güncel; açık kararlar (parola seçeneği menüde mi, Faz 3 rapor saklama süresi, soft-launch sadece A mı) yazılı. — decisions.md (Faz 3 Aşama 0), checks.md (Faz 3 bölümü)
- [ ] `docs/PRE_PHASE3.md`'deki operasyon işleri (izleme, yedek, kapasite) bitti; aktif test altyapısı izlemeli ve yedekli bir sistemde çalışıyor.

---

## 16. Sonraki aşama
Aşama 0 bitince son durumu Claude'a ileteceğiz; güncel bilgiyle Aşama 1 (Seviye A: tespit→paket, jenerik paket, Supabase, Firebase...) için ayrı bir md hazırlanacak. Aşama 0'da `active/packs/` kasıtlı olarak boştur; ilk test oraya Aşama 1'de yazılır.

## 17. Açık kararlar (Aşama 0'ı bloklamaz, ilerleyen aşamalarda netleşir)
- Seviye B oturum menüsünde **parola seçeneği** tutulacak mı, yoksa sadece token + "kendi açtığın hesap" mı? (Aşama 2)
- Faz 3 **soft-launch** sadece Seviye A ile mi açılacak, yoksa A+B birlikte mi? (Aşama 1 sonu / Aşama 3)
- Faz 3 **rapor saklama süresi** 7 gün mü, yoksa ücretli olduğu için daha uzun mu? (Aşama 3)
- Ödeme sağlayıcısı ve fatura akışı. (Aşama 3)
