# Tasarım kararları

AGENTS.md'nin açık bıraktığı noktalarda verilen kararlar. En basit güvenli seçenek uygulanır.

## 2026-11-05 — M0

- **Repo kökü:** AGENTS.md'deki `launch-check/` yerine mevcut klasör (`viber/`) repo kökü olarak kullanıldı. Yapı birebir aynı.
- **Next.js 16:** `middleware.ts` artık `proxy.ts`. Locale, next-intl'in önerdiği gibi `next/root-params` ile okunuyor (`requestLocale` deprecated). `cacheComponents` scaffold varsayılanı olarak açık bırakıldı.
- **Migration'ları kim uygular:** `api` container'ı açılışta `alembic upgrade head` çalıştırır; `worker` api sağlıklı olana kadar bekler. Ayrı migrate servisi M7'de gerekirse eklenir.
- **Ortam değişkenleri:** Backend ayarları `LC_` önekli (pydantic-settings). Postgres/Caddy kendi değişken adlarını kullanır.
- **PLAY_MIN_TARGET_SDK = 36:** developer.android.com/google/play/requirements/target-sdk (2026-11-05 doğrulandı). Değer `LC_PLAY_MIN_TARGET_SDK` ile config'ten gelir.
- **Worker ağ kısıtı:** Compose tek başına "sadece dış web'e çıkış" kuralını uygulayamaz (worker'ın Redis/Postgres'e de erişmesi gerekiyor). SSRF koruması uygulama katmanında (M2). Prod'da host firewall/egress kuralı ile private aralıklara çıkış ayrıca engellenecek (M7).
- **Caddy logları:** IP alanları log filtresiyle siliniyor (veri minimizasyonu).
- **Ruff RUF001-003 kapalı:** Türkçe karakterler yorum/metinlerde bilinçli kullanılıyor.
- **JDK 21:** `python:3.12-slim` artık Debian trixie tabanlı ve orada openjdk-17 paketi yok. AGENTS.md "JDK 17+" dediği için 21 kullanılıyor. apktool 3.0.3, jadx 1.5.6 (2026-11-05 itibarıyla en son sürümler). apktool 3.x'in CLI farkları M4'te doğrulanacak.
- **`strings` aracı yok:** Flutter `libapp.so` string çıkarımı Python'da yapılacak (binutils bağımlılığı gereksiz).
- **Dev'de Caddy düz HTTP:** `DOMAIN=http://localhost` (dev compose). Prod'da gerçek alan adı ile otomatik HTTPS.

## 2026-11-05 — M1

- **Kısa secret maskeleme:** AGENTS.md "ilk 6 + son 4" diyor. 20 karakterden kısa değerlerde bu, secret'ın yarısından fazlasını açığa çıkarır; bu yüzden kısa değerlerde sadece ilk 2 karakter gösterilir (`ab…`).
- **Taranan URL vs. saklanan:** DB'ye sadece normalize origin (`target_label`) yazılır. Taranacak tam URL (origin + path; query ve fragment atılır) sadece arq job argümanı olarak Redis'e gider. arq job argümanlarını loglar; URL'de query olmadığı için kişisel veri/token loglanmaz.
- **Takılı kalan taramalar:** Worker çökerse tarama `running`'de kalır ve frontend sonsuza dek bekler. 5 dakikada bir çalışan cron, `stale_scan_after_s` (15 dk) süresini aşan queued/running taramaları `failed / scan_stale` yapar. Job'lar tekrar denenmez (`max_tries=1`); kullanıcı yeniden tarar.
- **"Geçti" listesi:** GET yanıtındaki `passed`, hedefe uygulanan ve bulgu üretmeyen check'lerdir. Hata veren check'ler (`meta.checks_failed`) geçti sayılmaz; bu iç alan yanıtta gizlenir.
- **Ağırlıksız kategoriler:** `score_weights`'te olmayan bir kategoride bulgu çıkarsa kategori skoru gösterilir ama genel skoru etkilemez. Faz 1 check'leri security/prod_readiness kategorilerine atanmalı.
- **Yuvarlama:** Skorlar yarım yukarı yuvarlanır (98.5 → 99). Python'un `round()` fonksiyonu kullanılmaz.
- **APK endpoint'i:** `POST /api/scans/apk` upload güvenliğiyle birlikte M4'te eklenecek.
- **Testler SQLite (aiosqlite) üzerinde** çalışır (CI'da Postgres gerekmez). Model ile migration uyumu `alembic check` ile gerçek Postgres'te doğrulandı.

## 2026-11-05 — M2

- **SSRF, bağlantı katmanında:** httpx 0.28 `network_backend` parametresi sunmadığı için `GuardedTransport`, httpx transport'unun iç `_pool`'unu `GuardedNetworkBackend` kullanan bir `httpcore.AsyncConnectionPool` ile değiştirir. Bu backend her TCP bağlantısında host'u yeniden çözer, tüm IP'leri doğrular, doğrulanan IP'ye bağlanır ve bağlandıktan sonra peer IP'yi tekrar kontrol eder. TLS SNI/sertifika doğrulaması orijinal host adıyla yapılır. `test_transport_uses_guarded_backend` bu iç yapı varsayımını doğrular; httpx yükseltilirse bu test kırılır.
- **Eski IPv4 yazımları** (`2130706433`, `0x7f000001`, `127.1`, `0177.0.0.1`) işletim sistemine bırakılmaz; `inet_aton` kurallarıyla IP'ye çevrilip literal IP gibi kontrol edilir. Windows bunları hiç çözmüyor, Linux 127.0.0.1'e çeviriyor; davranış platformdan bağımsız olmalı.
- **NAT64 (`64:ff9b::/96`) engelli:** Python bu aralığı reserved sayıyor. Sunucu DNS64 kullanmadığı için normal bir sitede karşılaşılmaz.
- **API'de DNS ön kontrolü:** `POST /api/scans/web` özel/çözülemeyen adresleri kuyruğa almadan reddeder (hızlı geri bildirim). Asıl koruma worker'daki bağlantı katmanıdır.
- **Accept header'ı tarayıcı benzeri:** `*/*` gönderildiğinde bazı siteler (ör. nextjs.org) HTML yerine markdown döndürüyor. Kullanıcının gördüğü sayfayı taramak için `text/html,...;q=0.9,*/*;q=0.8` gönderilir.
- **Sadece aynı origin JS (AGENTS.md §10):** Script'lerini alt alan adı CDN'inden yükleyen siteler (ör. supabase.com → `frontend-assets.supabase.com`) için JS taraması 0 dosya bulur. Lovable/Bolt/Vite uygulamalarında script'ler aynı origin'den gelir. *Açık soru:* "aynı site" (aynı kayıtlı alan adının alt alan adları) kapsama alınsın mı? Doğru yapmak için Public Suffix List gerekir.
- **Rate limit Redis'e erişemezse açık kalır (fail-open):** Redis yoksa kuyruk da çalışmaz ve istek zaten 503 ile döner; bu durumda kullanıcıyı ayrıca engellemenin anlamı yok.
- **İstemci IP'si:** Caddy arkasında uvicorn `--proxy-headers` ile `X-Forwarded-For`'dan okunur. Prod'da api portu dışarı açık değil, sadece Caddy erişir. Dev compose'da 8000 portu açık olduğu için header taklit edilebilir; bu sadece dev'de geçerli.
- **selectolax 1.0:** Eski `modest` motoru kaldırıldı, `lexbor` (`LexborHTMLParser`) kullanılıyor.

## 2026-11-05 — M3

- **`web.secrets.google_api_key` ayrı check:** AGENTS.md google_api_key için özel bir başlık istiyor ("kısıtlamalarını kontrol et"). Başlıklar check_id başına tanımlandığı için Google anahtarları `web.secrets.leaked_key` yerine kendi check'inde (medium) raporlanır. APK tarafında da `apk.secrets.google_api_key` aynı mantıkla eklenecek.
- **Supabase anon key bulgu değildir:** `role=anon` JWT'ler normaldir ve raporlanmaz. Sadece `service_role` raporlanır (critical).
- **OpenAI deseni ek filtre:** `sk-` öneki genel olduğu için tireli kelimeler (ör. `sk-modal-overlay-container`) entropi eşiğini geçebiliyor. OpenAI eşleşmelerinde büyük harf + küçük harf + rakam karışımı zorunlu.
- **Ana sayfa taranamıyorsa rapor yok:** Ana sayfa 4xx/5xx dönerse (`site_http_error`) veya bot doğrulama sayfası gelirse (`site_blocked_bot`: Cloudflare, Vercel Security Checkpoint, DataDome, Imperva) tarama başarısız sayılır. Gerçek denemede lovable.dev Cloudflare doğrulama sayfası döndürdü, nextjs.org ise art arda taramalardan sonra Vercel checkpoint'i gösterdi; doğrulama sayfasını taramak yanıltıcı bir rapor üretir (ör. sahte noindex bulgusu).
- **Localhost check'i:** Çıplak `http://localhost` sayılmaz (kütüphanelerde sık geçer); port veya yol olmalı. OpenTelemetry OTLP varsayılanları (`localhost:4317/4318`) yok sayılır (nextjs.org'da gerçek yanlış alarm).
- **Staging check'i:** İlk etiket kuralı (`dev.`, `staging.`) sadece en az 3 parçalı host'lara uygulanır (`staging.com` alan adının kendisidir). `.test/.local/.internal` uzantıları da geliştirme adresi sayılır.
- **Yasal sayfalar (SPA):** Ham HTML'de link yoksa JS bundle'larında rota string'i aranır (`"/privacy"`, `"/kvkk"`). Bu yaklaşım yanlış alarmdan kaçınmak için hoşgörülüdür; Faz 2'de tarayıcıda render edilip kesinleştirilecek.
- **Source map:** Map dosyaları genelde probe limitinden (1 MB) büyük olduğu için tam JSON yerine başlangıç imzasına bakılır.
- **`.env` kanıtı:** Sadece değişken adları (en fazla 10) saklanır, değerler asla saklanmaz.
- **i18n dosya düzeni:** Bulgu metinleri `i18n/checks/<grup>.<dil>.yaml` dosyalarında; loader hepsini birleştirir ve aynı check_id iki dosyada tanımlıysa hata verir.

## 2026-11-05 — M4

- **İmza sertifikası saf Python ile okunur, keytool kullanılmaz:** `keytool -printcert -jarfile` sadece v1 (JAR) imzasını okur. minSdk >= 24 olan modern uygulamalar genelde sadece v2/v3 ile imzalanır. Bu yüzden v1 (META-INF/*.RSA) ve APK Signing Block (v2/v3/v3.1) doğrudan okunur ve DER içinde CN (OID 2.5.4.3) aranır. Amaç sadece `CN=Android Debug` tespiti olduğu için tam X.509 ayrıştırması gerekmez.
- **Assets apktool'a açtırılmaz (`--no-assets`):** RN bundle, flutter_assets ve paketlenmiş `.env` gibi dosyalar doğrudan ZIP'ten, dosya başına boyut limitiyle (`apk_max_asset_bytes`) okunur. Daha hızlı ve diske daha az yazar.
- **jadx kullanılmayan sabitleri siler:** Fixture'da görüldü. Bu yüzden secret taramasında asıl kaynak smali `const-string` satırları (satır numaraları korunarak); jadx çıktısı ek kaynak olarak ve loglama sezgisi için kullanılır. jadx hata veya zaman aşımıyla biterse onsuz devam edilir.
- **jadx `HOME` değil Java `user.home`'u kullanır:** Salt okunur container'da `/home/app` yazılamadığı için jadx çöküyordu (sadece prod ayarlarıyla görülen bir hata). Araçlar `-Duser.home`, `JADX_CONFIG_DIR` ve `JADX_CACHE_DIR` ile geçici çalışma klasörüne yönlendirilir.
- **Ortak yükleme volume'u:** API ve worker ayrı container'lar; APK `uploads` volume'u üzerinden aktarılır. Worker'a job argümanı olarak sadece rastgele dosya ADI (`<32 hex>.apk`) gider ve worker bu adı kendi yükleme klasörü içinde doğrular (yol enjeksiyonu yok). İki container aynı uid (10001) ile çalışır.
- **Silme garantisi, dört katman:** (1) collect hata/zaman aşımı/iptalde kendi temizliğini yapar, (2) başarıda `ApkContext.aclose()`, (3) `run_scan` finally bloğu (collector'a hiç ulaşılmasa bile), (4) cron 1 saatten eski yetim yüklemeleri ve geçici klasörleri siler. API tarafında doğrulama veya kuyruk hatasında dosya hemen silinir.
- **Zip bomb:** Bildirilen (central directory) boyutlar, girdi sayısı ve 1 MB üstü girdilerde sıkıştırma oranı (>200) kontrol edilir. Bildirilen boyutlar yalan olabilir; son savunma hattı worker'daki 2 GB'lık tmpfs ve araç zaman aşımlarıdır.
- **Test fixture'ları:** Android SDK olmadan `apktool b` (aapt2 + smali) ile derlenip JDK `jarsigner` ile imzalanır (`tests/fixtures/apk/build_fixtures.py`). Sahte anahtarlar betikte üretilir, repoya düz metin olarak girmez. apktool/jadx gerektiren testler `@pytest.mark.tools` ile işaretlidir ve CI'da worker imajında çalışır.
- **Framework önceliği:** flutterflow > flutter > expo > react_native > native. FlutterFlow tespiti `libapp.so` içindeki `flutter_flow/` Dart paket yollarına dayanır.
- **Firebase değerleri meta'ya maskeli girer:** `google_api_key` maskelenir; `project_id` ve `firebase_database_url` olduğu gibi tutulur (Faz 3 hazırlığı, Faz 1'de bunlara istek atılmaz).

## 2026-11-06 — M5

- **`apk.secrets.google_api_key` ayrı check (medium):** Web'deki gibi. Firebase kullanan her uygulamada `google-services.json` anahtarı bulunur; bu yüzden metin "kısıtlamalarını kontrol et" diyor, kritik demiyor.
- **Kategori ataması (Faz 1 ağırlıkları sadece security/prod_readiness):** Play'in reddetme sebepleri (debug sertifikası, düşük target SDK, hassas izinler) ve debug build'ler `prod_readiness`'ta. Debuggable, cleartext, allowBackup, exported bileşenler, loglama ve secret'lar `security`'de. `store_compliance` kategorisi Faz 2'de ağırlık alınca bu check'lerin bir kısmı oraya taşınabilir.
- **RN dev mode Metro adreslerine bakmaz:** RN'nin kendi kodu release build'de de `localhost:8081` / `10.0.2.2` içerir. Sinyaller: APK'da `assets/index.android.bundle` yoksa veya Expo dev client paketleri (`expo/modules/devlauncher`, `devmenu`) varsa. Aynı sebeple RN/Expo uygulamalarında localhost check'i 8081/8097/19000-19002 portlarını yok sayar; native uygulamalarda bu portlar yine raporlanır.
- **LAN IP'leri (192.168/10/172.16-31) APK localhost check'ine dahil:** Mobil geliştiriciler telefondan bilgisayarlarına bu adreslerle bağlanır. Web check'inde LAN IP'leri yok (web'de nadiren ve farklı anlamda görülür).
- **Cleartext:** Manifest `usesCleartextTraffic="true"`, targetSdk < 28 ve hiçbir ayar yoksa varsayılan (açık), network security config'de `base-config` veya localhost olmayan `domain-config` izinleri. Kütüphanelerde çok sayıda `http://` namespace URI'si (`schemas.android.com`, `w3.org`) olduğu için http URL'leri sadece API'ye benziyorsa (`api.` host'u veya `/api`, `/v1`, `/graphql`, `/rest` yolu) sayılır.
- **allowBackup:** `dataExtractionRules` veya `fullBackupContent` tanımlıysa bulgu üretilmez (geliştirici yedeklemeyi bilinçli olarak yapılandırmış).
- **Exported bileşenler:** `android:permission` ile korunanlar hariç tutulur.
- **Hassas izinler listesi:** SMS/MMS/WAP, arama kaydı, rehber, arka planda konum, `MANAGE_EXTERNAL_STORAGE`, `QUERY_ALL_PACKAGES`, `REQUEST_INSTALL_PACKAGES`, `READ_MEDIA_IMAGES/VIDEO`, `USE_FULL_SCREEN_INTENT`. Liste `checks/apk/manifest.py` içinde ve Play politikaları değiştikçe güncellenmeli.
- **Loglama sezgisi sadece uygulamanın kendi paketinde:** jadx çıktısında sadece manifest `package` yolundaki dosyalara bakılır. Üçüncü taraf SDK'lar ("Token refresh" gibi mesajlar) yanlış alarm üretir. Dart/Hermes kodunda çağrı bilgisi olmadığı için Flutter/RN uygulamalarında bu check pratikte sadece native kodu kapsar.
- **Fixture matrisi:** `tests/checks/test_apk_fixture_matrix.py` her fixture'da çıkan bulgu kümesinin TAM olarak beklenenle eşleşmesini ister (eksik = kaçırılan sorun, fazla = yanlış alarm).

## 2026-11-06 — M6

- **Tema:** Mor + beyaz (kullanıcı isteği). Renkler `globals.css` içinde CSS değişkeni olarak tanımlı (`--brand`, `--surface`, `--line`, önem ve skor renkleri). Karanlık mod işletim sistemi tercihini izler (koyu mor zemin, açık mor vurgu). Önem dereceleri ve skor etiketleri anlamlarını korumak için kırmızı/turuncu/amber/yeşil kalır; "low" (düşük) önem markaya uyumlu olarak mor.
- **Rapor sayfası istemcide yüklenir:** `cacheComponents` ile sayfa kabuğu önceden üretilir; rapor `useParams` + 2 sn'lik polling ile istemcide gelir (`<Suspense>` içinde). Sayfa gizlenince (Next 16 `<Activity>`) effect temizlenir ve polling durur. Rapor sayfası `noindex, nofollow` ve `referrer: no-referrer` (rapor linki dış sitelere Referer ile sızmasın).
- **İlerleme adımları tahminidir:** API gerçek adım bilgisi vermediği için adımlar tipik süreye göre ilerler (web ~35 sn, APK ~60 sn) ve son adım tarama bitene kadar bekler. Faz 2'de worker'dan gerçek ilerleme alınabilir.
- **APK yükleme `XMLHttpRequest` ile:** fetch yükleme ilerlemesi vermiyor; ilerleme çubuğu için XHR kullanılır.
- **Dil değiştirici:** Dinamik sayfalarda (rapor) mevcut adres önceden üretilemediği için `<Suspense>` içindedir; yedek hâli diğer dilin ana sayfasına gider.
- **`/api` rewrite'ı:** Geliştirmede Next.js `/api/*` isteklerini `API_INTERNAL_URL`'e (varsayılan localhost:8000) yönlendirir. Prod'da Caddy `/api/*`'yi doğrudan API'ye gönderir; rewrite'a ulaşılmaz.
- **İletişim adresi yer tutucu:** `NEXT_PUBLIC_CONTACT_URL` (varsayılan `mailto:merhaba@launchcheck.example`). Alan adı belli olunca (M7) güncellenecek.
- **Frontend testleri:** Vitest ile saf yardımcılar (kanıt biçimlendirme, API hata ayrıştırma). Vitest 5, `@types/node` >= 22 istediği için tipler Node 22'ye çekildi (çalışma ortamı zaten Node 22).

## 2026-11-06 — İç sayfa taraması, origin_exposed, empty_server_html, og_missing v2

- **İç sayfa taraması:** Ana sayfadaki aynı origin linklerden en fazla `LC_WEB_MAX_INTERNAL_PAGES` (10) sayfa çekilir. Öncelik nav > header > footer > diğer linkler. Query/fragment atılır, dosya uzantılı ve mailto/tel/javascript linkleri elenir, `/x` ve `/x/` tekilleştirilir. 200 olmayan, `text/html` olmayan veya başka origin'e yönlenen sayfalar atlanır. Sayfa JS'leri ayrıca çekilmez (bundle'lar genelde ortaktır; limitler korunur).
- **Süre:** Pipeline'ın 90 sn timeout'u dolarsa tüm tarama başarısız olur. Bu yüzden iç sayfalar kendi süre sınırıyla (`LC_WEB_INTERNAL_PAGES_TIMEOUT_S`, 30 sn) çekilir; dolunca bekleyen istekler iptal edilir ve elde olanlarla devam edilir.
- **Dinamik bulgu metinleri:** `Check.text_params(evidence, fragment)` kanıttan metin parametreleri üretir; i18n metinlerindeki `{yer_tutucu}`lar rapor üretilirken doldurulur. Dile özgü parçalar check'in i18n `fragments` alanındadır. Şablonlu başlıklar "geçti" listesinde anlamsız olacağı için bu check'ler `passed_title` tanımlar (testle zorunlu). Parametre üretimi hata verirse rapor bozulmaz, şablon olduğu gibi kalır.
- **og:url eksik sayılmaz:** Spec og:url'in de kontrol edilmesini istiyor, ama aynı spec "hiç OG yok → üçü de raporlanıyor" ve metalgym senaryosunda "sadece og:image" diyor. og:url yoksa paylaşım platformları sayfanın adresini kullanır; bu yüzden eksik listesine girmez.
- **og: etiketleri `name` ile de okunur:** Eski check sadece `property="og:..."` okuyordu; `name="og:..."` yazan siteler için mevcut etiketler yok sayılıp "üçü de eksik" raporlanabiliyordu.
- **og önem kuralı:** Ana sayfada og:image eksikken diğer etiketlerden en az biri varsa → medium. Diğer her durum (iç sayfalar, tüm etiketlerin eksik olması, göreli görsel, en-boy oranı notu) → low (mevcut önem).
- **origin_exposed:** Platform listesi `LC_WEB_PLATFORM_DEFAULT_DOMAINS` (config). Sadece alt alan adları eşleşir (`*.vercel.app`); çıplak `vercel.app` linkleri ("Hosted on Vercel") sayılmaz. JS bundle'larındaki mutlak adresler ana sayfaya ait sayılır. Kaynaklara istek atılmaz (pasif). CDN tespiti: `cf-ray`, `x-vercel-cache`, `x-served-by`, `via`, `x-amz-cf-id`, `cf-cache-status` header'ları veya `server: cloudflare/cloudfront/akamai/fastly`.
- **empty_server_html:** Ana içerik = body'den script/style/noscript/template/svg ile header/nav/footer/aside ve navigation/banner/contentinfo rolleri çıkarıldıktan sonra kalan metin. Eşik kontrolü `<h1>` dışındaki kelimelerle yapılır (`LC_WEB_MIN_MAIN_CONTENT_WORDS`, 40). Boş SPA kabuğu → high. `reference_median_words` sadece en az 3 sağlıklı sayfa varsa hesaplanır, yoksa 0. Atlanan yollar (`LC_WEB_RENDER_SKIP_PATHS`) yol parçası olarak eşleşir (`/tr/login` da atlanır).
- **Gerçek doğrulama (www.metalgymturkey.com/tr):** origin_exposed high (railway, CDN arkasında), og_missing medium "Ana sayfanda ve 6 sayfada daha og:image eksik" (kategori sayfaları listede yok), empty_server_html `/tr/shop` (1 kelime) ve `/tr/studio` (sunucu HTML'inde sadece "Ekipmanlar hazırlanıyor…"). İkincisi spec'te geçmiyordu ama gerçek bir bulgu.

## 2026-11-07 — İçerik, gizlilik ve link check'leri (6 yeni)

- **Kayıtlı alan adı:** `tldextract` paketle gelen Public Suffix List snapshot'ıyla, ağa çıkmadan (`suffix_list_urls=()`) ve diske önbellek yazmadan (`cache_dir=None`, salt okunur FS) çalışır. `.org.tr`, `.com.tr` gibi iki parçalı uzantılar doğru ayrılır.
- **Tekrar eden öğeler bir kez sayılır:** Her sayfada tekrarlanan logo (img_missing_alt) `src`'ye göre, footer bülten formu (form_without_consent) action + alan türleri + sorunlara göre tekilleştirilir; aksi hâlde 11 sayfadaki aynı öğe 11 sorun sayılırdı.
- **duplicate_title_description:** noindex sayfalar atlanır (aramada görünmezler). "Çoğunluk" mesajı için `majority_same_title` kanıta eklendi. Başlık ve metin dinamiktir (`passed_title` var).
- **form_without_consent – alan tespiti:** Alan adı, id, placeholder, aria-label, autocomplete ve label metni Türkçe karakterler sadeleştirilerek kelimelere bölünür ("Adınız" → "adiniz"). Kısa anahtarlar (ad, tc, tel) sadece tam kelime eşleşir. İç içe arama ("adsoyad", "eposta") sadece 5+ harfli anahtarlarda yapılır; böylece "username" alanı "ad soyad" sayılmaz.
- **form_without_consent – giriş formu atlanır:** Şifre alanı olup kişisel alan olarak sadece e-posta içeren formlar (login) yeni kişisel veri toplamadığı için kontrol edilmez. Arama formları spec'teki gibi atlanır.
- **form_without_consent – kanıt:** Spec'teki alanlara ek olarak `issues` listesi (`insecure_action`, `no_consent`, `no_spam_protection`) var; metinler bu listeden dinamik üretilir. Alan değerleri ve CSRF token'ları hiçbir zaman yazılmaz (testle doğrulanır). Honeypot: website/url/hp/honeypot/_gotcha adlı veya satır içi CSS ile gizlenmiş, hidden olmayan input.
- **third_party_form_embed:** Kanıtta `url_host` = host + yolun ilk parçası; ilk parça sadece harflerden oluşuyorsa ve 20 karakteri geçmiyorsa saklanır (ör. `/forms`, `/r`). Rakam veya kod içeren parçalar form kimliği olabileceği için atılır (jotform.com/2312... gibi). Sayfa bazlı onay bilgisi `page_has_consent` olarak eklenir. Sadece `<a>` linki olan bulgular `info` (puanı etkilemez).
- **insecure_http_links:** Site hiç HTTPS değilse kendi alan adına giden http linkleri raporlanmaz (web.https.missing zaten raporlar). header da nav sayılır. Örnek alan adları (example.*, .test, .local, .invalid) ve localhost hariç.
- **malformed_youtube:** Video kimliği ham (decode edilmemiş) URL'den okunur; `%3F`, `%26`, `%3D`, `?`, `&`, `=` → encoded_query_in_id. Kimlik 11 karakter değilse veya geçersiz karakter içeriyorsa → invalid_length. `/embed/videoseries` (oynatma listesi), kanal ve `@handle` linkleri video sayılmaz.
- **img_missing_alt:** `data-src`/`data-lazy-src` (lazy loading) da kaynak sayılır. width/height 0 veya 1 olan pikseller ve 1 KB'tan kısa data: URI'ler atlanır.
- **Gerçek doğrulama (ulkuocaklari.org.tr):** Altı check'in hepsi spec'teki örneklerle uyumlu bulgu üretti. `/iletisim` 10 sayfa limitine girmediği için doğrudan taranarak doğrulandı (ad/e-posta/telefon, onay yok, CAPTCHA yok → medium).

## 2026-11-07 — UGC ve hassas platform check'leri (7 yeni)

- **İçerik bayrakları (`collectors/web_signals.py`):** Collector taranan sayfalardan `is_ugc`, `has_live_media`, `is_emotional_support`, `has_anonymous_posting`, `has_media_upload` bayraklarını hesaplayıp `meta`'ya yazar; ayrıntılar (sayfa metinleri, sinyaller) sadece bellekte, `ctx.cache` içinde tutulur. Rapor sayfası `true` olan bayrakları platform rozetlerinin yanında gösterir.
- **UGC formu:** Metin alanı (textarea) + "paylaş/yayınla/gönder/post/publish/yorum" düğmesi. E-posta/telefon alanı olan formlar iletişim formu sayılır ve UGC değildir; aksi hâlde her kurumsal sitenin iletişim formu UGC sayılırdı. Çok sayıda makale sayfası = og:type=article + article:author olan en az 2 sayfa.
- **Duygusal destek:** En az 2 farklı KAVRAM gerekir (yalnız/yalnızlık/loneliness tek kavramdır), Türkçe ekler serbesttir. "dert" için "derd" de aranır ("derdini"). "agora" İspanyolca'da yaygın bir kelime olduğu için sadece SDK adlarıyla (`AgoraRTC`, `agora-rtc`, `agora.io`) eşleşir.
- **Canlı medya sinyali:** Ana sayfanın JS bundle'larına ek olarak her taranan sayfanın inline script'lerine de bakılır (canlı oda sayfası ayrı olabilir).
- **İçerik linklerine yer ayrılır:** 10 sayfalık limit tamamen menü linkleriyle doluyordu; gönderi/ürün detayı gibi sayfalar hiç taranmıyordu (icinidok'ta gönderi sayfası taranmadığı için sensitive_ugc_indexed çıkmıyordu). Limit aynı kaldı; en az `LC_WEB_INTERNAL_CONTENT_LINK_SLOTS` (3) yer sayfa içi linklere ayrılır, içerik linki azsa yer menü linkleriyle dolar. Bu tüm taramaları etkiler.
- **Ek bilgi sayfaları:** Yaş ve kriz bilgisi aranırken taranan sayfaların footer'ındaki hakkında/şartlar/kurallar/yardım/SSS/güvenlik linklerinden taranmamış olanlardan en fazla `LC_WEB_EXTRA_INFO_PAGES` (3) sayfa SSRF korumalı olarak çekilir; iki check aynı sonucu paylaşır (tek istek).
- **live_chat_without_age_gate:** "Onay kutusu" = metninde yaş veya kullanım şartı/kural geçen checkbox, ya da yaş/doğum tarihi girdisi. Çerez onayı gibi genel "kabul ediyorum" kutuları sayılmaz. Yaş ifadesi + onay kutusu ikisi birden varsa bulgu yok. Başlık önem derecesine göre değişir.
- **guest_account_per_request:** Collector ana sayfayı çerez göndermeden 2 kez daha çeker (`LC_WEB_COOKIELESS_EXTRA_SAMPLES`); toplam 3 yanıt. Profil linki metni parçalara bölünerek okunur (avatar harfi ayrı öğede: "A Anonim9371"). XSRF-TOKEN gibi CSRF çerezleri oturum çerezi sayılmaz. Çerez DEĞERLERİ kanıta yazılmaz, sadece adları. Sadece çerez sinyali (meta veya değişen kimlik olmadan) bulgu üretmez. Kanıttaki yanıt sayısı `sample_count` (a11y'deki `samples` alanıyla çakışmasın diye).
- **sensitive_ugc_indexed:** Gönderi sayfası = og:type=article veya article:author, ya da `/<kategori>/<slug>` + yorum bölümü. `full_text_in_meta`: açıklamanın (sondaki "..." atılarak) ilk 60 karakteri sayfanın görünen metninde geçiyorsa; 30 karakterden kısa açıklamalar karşılaştırılmaz. Kanıtta gönderi metni yok, sadece URL ve `section:<değer>`/`url:<kelime>` sinyalleri.
- **crisis_resources_missing:** "acil" ve "kriz" sadece tam kelime eşleşir (sadeleştirilmiş metinde "açılır" → "acilir", "kalp krizi" → "krizi" yanlış pozitif veriyordu). 112/988/116 123 ancak 40 karakter yakınında arama/çağrı/hat/yardım bağlamı varsa sayılır ("112 görüntüleme" bir sayaç). "Gönderi/sohbet sayfaları" = makale, yorum bölümü, UGC formu veya canlı medya içeren sayfalar; hiçbiri yoksa taranan tüm sayfalar. Metinlerde sadece 112 örnek olarak geçer, diğer numaralar yazılmaz (testle doğrulanır).
- **exif_in_uploads:** Pillow eklendi (EXIF okuma; pikseller çözülmez). HEIC'i Pillow açamadığı için gömülü `Exif\0\0` bloğu doğrudan okunur. Görseller önbelleğe alınmadan (`fetch_uncached`) çekilir, bellekte incelenip atılır; diske yazılmaz. Uzantısız görsel adresleri de denenir, tür sihirli baytlardan belirlenir. Kendi CDN alt alan adı = aynı kayıtlı alan adı (tldextract). og:image da aday sayılır. Yükleme var ama görsel yoksa (veya hiçbiri okunamadıysa) info.
- **test_data_in_production:** Her öğenin sadece KENDİ metnine bakılır (`li > a > span` iç içe yapısında başlık bir kez sayılır, "Şifreli" gibi rozetler başlığa karışmaz). Menü ve footer hariç. Anahtar kelimeler, sadece-tam-başlık kelimeleri (foo, bar) ve istisnalar config'te.
- **sequential_public_ids:** Segment/parametre adları Türkçe karakterler sadeleştirilerek karşılaştırılır; tekil ve çoğul hâlleri config listesinde. "Aynı liste" = linkin 2 üst kapsayıcısı; içinde şifreli/özel/private/locked/kilitli veya 🔒 geçerse `private_items_listed`.
- **Gerçek doğrulama (icinidok.com.tr):** live_chat_without_age_gate critical (getUserMedia + "üye olmaya gerek yok", yaş ifadesi yok), guest_account_per_request medium (3 yanıtta Anonim9786/7875/8618, meta auth=1), sensitive_ugc_indexed medium (`/iliski/alti-yillik-...`, section İlişki, full_text_in_meta), crisis_resources_missing medium (+ Bildir'de zarar riski seçeneği), test_data_in_production low ("Test", "Test Ozel Oda"), sequential_public_ids medium (`/canli/{id}`, şifreli odalar listede), exif_in_uploads info (taranan sayfalarda kullanıcı görseli yok).

## 2026-11-07 — Özel nitelikli veri, eşleşme platformları ve yasal metin check'leri (5 check)

- **Anahtar kelimeler ayrı dosyalarda:** Bu spec'in listeleri `keywords/tr.yaml` ve `keywords/en.yaml`'da (dil başına ayrı, aynı yapı; dengesi testle kontrol edilir). Hangi dillerin yükleneceği `LC_KEYWORD_LANGUAGES`. `*` ile biten kelime ön ektir, diğerleri tam kelime. Önceki spec'lerin kod içindeki listeleri taşınmadı (kapsam dışı).
- **Özel nitelikli veri tespiti:** "Form alanı metni" = name/id/placeholder/aria-label, `label[for]`, sarmalayan label, fieldset legend, select seçenekleri ve alanın 1 üst kapsayıcısının metni (soru metni çoğu zaman oradadır). 2 seviye çıkmak tüm anketin metnini her soruya taşıyordu. "kimlik" kelimesi T.C. kimlik no alanlarıyla karışmaması için sadece "etnik kimlik" olarak aranır; "din" tam kelime (dinle, dinamik ≠ din).
- **Eşleşme platformu:** Konu sinyali tek başına yetmez; form sorularında flört/eşleşme ifadesi ya da giriş sistemi + başlık/düğmelerde eşleşme mekaniği gerekir. Yorum formu olan evlilik blogu bu yüzden sayılmaz.
- **Canlı medya için yabancı bağlamı:** Yaş check'i canlı medyada artık "rastgele/yabancı/eşleşme/anonim" bağlamı da arar (`live_with_strangers`); canlı ders/webinar platformları (Jitsi vb.) kapsam dışı. `has_live_media` meta bayrağı değişmedi.
- **live_chat_without_age_gate → age_gate_missing:** Eski check_id kaldırıldı. Saklama süresindeki (7 gün) eski raporlar `api/report.py`'deki eşleme ile yeni metinle gösterilir. Doğum yılı/tarihi alanı artık tek başına "yaş ifadesi" sayılmaz; sadece 18 yaş altını DIŞLIYORSA onay sayılır, son 18 yılın yıllarını seçtiriyorsa onay geçersiz (`allows_under_18_birth_year`). Yıl, taramanın yapıldığı yıla göre hesaplanır.
- **Önem yükseltme ve çift sayım:** Spec'teki bazı kurallar özel veriyi zaten önem hesabına katıyor (template_placeholders critical, kvkk_transfer_basis medium, special_category_without_consent'in kendisi). Bunlar `considers_special_data = True` ile işaretlendi ve skorlamada ayrıca yükseltilmez. Yükseltme pipeline'da skordan ÖNCE uygulanır; DB'ye yükseltilmiş önem yazılır, kanıtta `original_severity` tutulur.
- **template_placeholders iki bulgu üretebilir:** Yasal sayfalardaki eşleşmeler security, diğerleri prod_readiness kategorisinde ayrı bulgular (spec iki ayrı kategori istiyor). Bağlam kuralları: kod blokları (code/pre/kbd/samp/textarea) ve input placeholder'ları çıkarılır; `[metin](url)` markdown linki sayılmaz; `{{ }}` istemci tarafı şablon motoru izi (v-*, ng-*, x-data, :attr, @event) olan sayfalarda sayılmaz; undefined/null/NaN sadece 60 karakterden kısa öğe metinlerinde sayılır ("null and void" gibi hukuki ifadeler hariç).
- **special_category_without_consent:** "Kabul ediyorum" tek başına açık rıza sayılmaz (kullanım koşulu kutuları da böyle yazılır); rıza/consent/onaylıyorum gerekir. Çok adımlı form = adım göstergesi ("Adım 1/5") veya Devam/İleri düğmesi. Önceki adım olarak ana sayfadaki CTA hedefleri (en fazla 3, SSRF korumalı) kontrol edilir; CTA doğrudan hassas sorulara gidiyorsa önceki adım yoktur.
- **platform_default_domain:** Platform adı, eşleşen platform alan adının kayıtlı alan adının ilk parçası (vercel.app → vercel, up.railway.app → railway). Ödeme sinyali: Stripe/iyzico/PayTR script'i, sepet/ödeme yolu linki veya düğme/başlıklarda sepet/checkout ifadesi; blog metninde geçen "sepet" sayılmaz.
- **kvkk_transfer_basis:** "Rızanın hizmet şartına bağlanması" = "rıza" kelimesinin 160 karakter yakınında hizmetin sunulamayacağını söyleyen bir ifade (sunulamaz, verilemez, yararlanamaz...). "Açık rızanız olmadan verileriniz işlenmez" gibi standart cümleler bu yüzden sayılmaz. Türkçe sayfa = `<html lang="tr...">`, lang yoksa Türkçe karakter yoğunluğu.
- **Ek sayfalar türe göre:** Footer'dan ek sayfa çekme artık tür bazlı (`info`: hakkında/şartlar/yardım, `legal`: gizlilik/KVKK/aydınlatma/açık rıza/koşullar/çerez); her tür için en fazla `LC_WEB_EXTRA_INFO_PAGES` (3), istekler URL bazında önbellekli.
- **Düğmeli seçenekler soru sayılır:** Örnek sitedeki sorular `<input>` değil, label + `type=button` seçenek düğmeleriyle yazılmıştı (React'te yaygın "chip" deseni). Aynı kapsayıcıda 2-30 seçenek düğmesi olan yapılar seçenekli soru sayılır; nav/header/footer ve toolbar/tablist/menü rollerindeki düğmeler hariç. Düğüm gruplaması selectolax'in kararlı `mem_id`'siyle yapılır (`id()` her erişimde değişir).
- **Gerçek doğrulama (eslesme.vercel.app):** template_placeholders critical (gizlilikte [Veri sorumlusu...], [Adres], [kvkk@alanadiniz.com]), special_category_without_consent high (anket: religion + politics, onay yok, multi_step_unverified), platform_default_domain medium (vercel, special_category_data + has_login), kvkk_transfer_basis medium (sadece açık rıza + rıza hizmet şartına bağlı; İrlanda, Almanya, ABD, Avrupa Birliği). age_gate_missing bulgu üretmedi: kullanım koşullarında "18 yaşını doldurmuş olmak" var ve doğum yılı alanı `max="2008"` ile 18 yaş altını kabul etmiyor (spec yazıldıktan sonra düzeltilmiş görünüyor). Yaş onay kutusu yok ama şart + doğrulama birlikte yeterli sayıldı.

## 2026-11-07 — Conversion kategorisi, canlı medya/topluluk ve 7 yeni check

- **Skor ağırlıkları:** security 0.5, prod_readiness 0.25, conversion 0.25 (`LC_SCORE_WEIGHTS`). Conversion bulgusu olmayan sitelerde bu kategori 100 sayıldığı için genel skorlar bir miktar yükselebilir; "critical varsa en fazla 49" kuralı değişmedi. Rapor sayfasında conversion bulguları "Satışı/büyümeyi etkileyenler" başlıklı ayrı bölümde.
- **has_live_media yakınlık kuralı:** Birebir ifade yerine medya + iletişim token'ı aynı cümlede ve en fazla `LC_WEB_LIVE_MEDIA_WINDOW_WORDS` (8) kelime arayla. "arama" iletişim token'ı değil ("sesli arama" = voice search). Dar "rastgele ... sohbet" kalıbı ek sinyal olarak kaldı.
- **has_public_community:** İfade ("topluluk kur", "public server") tek başına yeter; dizin yolu/başlığı sinyali ise 2 farklı tane veya giriş sistemiyle birlikte gerekir (tek "/members" linkli dernek siteleri sayılmasın). Yaş check'ine `public_community_live` türü eklendi (high).
- **Tekilleştirme check'ler arasında:** route_serves_root_shell tespiti `_shell.root_shell_pages` ile bir kez hesaplanır (önbellekli); empty_server_html, duplicate_title_description, og_missing ve ayrıca keyword_stuffing bu sayfaları baştan atlar ve kanıta `covered_by` + `covered_pages` yazar. Sonradan bulgu ayıklamak yerine bu yol seçildi: her check kendi kanıt yapısını bilir. Ana sayfayla birebir aynı kategori sayfaları kullanan eski bir render testi bu yüzden sayfa bazlı başlıkla güncellendi.
- **route_serves_root_shell:** "title ve h1 aynı" sinyali iki sayfada da h1 yoksa da sağlanır. Benzerlik 20 kelimeden kısa içeriklerde ölçülmez (boş SPA kabukları empty_server_html'in işi). Fiyat/ürün sayfası: URL'de veya ana sayfadaki linkin metninde fiyat/plan/premium/yükselt/upgrade... ("Turbo'ya yükselt" → /turbo); "turbo" kelimesinin kendisi listede yok.
- **Hero tespiti ortak:** İlk h1'in hero/banner/jumbotron/intro class'lı en yakın üst öğesi (en fazla 2 seviye); yoksa doğrudan ebeveyni, ama main/article/body gibi sayfa sarmalayıcısıysa hero yok (WordPress'te h1'in ebeveyni article; tüm sayfa hero sayılıyordu).
- **non_release_build:** "Birincil CTA" = ana sayfada hero içindeki veya sıradaki ilk `LC_WEB_PRIMARY_DOWNLOAD_LINKS` (2) indirme linki. Token'lar dosya yolunda tam token (`- _ . /` ile bölünmüş): "contest" ≠ "test", "rc.1" → "rc". Dosyalar indirilmez, HEAD dahil hiçbir istek atılmaz.
- **internal_role_exposed:** Görünür rozet = öğenin kendi metni TEK bir büyük harf enum token'ı ("SYSTEM REQUIREMENTS" başlığı ve menüdeki "ADMIN" linki sayılmaz). JSON'da rol alanı + hassas alan (e-posta, telefon, hash, token...) aynı nesnedeyse high; alan adları kaydedilir, değerler asla. ld+json (SEO verisi) taranmaz.
- **dead_or_inconsistent_nav:** Açılır menü/modal tetikleyicisi sayılanlar: aria-expanded/haspopup/controls, data-toggle/data-bs-toggle, onclick, role=button. Link grubunun ilk öğesi ve title/heading/label class'lı öğeler sütun başlığı sayılır. Ana sayfada ölü öğe olarak zaten raporlanan kategori (ör. düz metin "İletişim") eksik linkler listesinde tekrarlanmaz.
- **cta_targets_login:** Kayıt formu = 2 şifre alanlı form, şifre + en az 2 başka alanlı form ya da URL'si kayıt hedefi olan sayfa. Birden fazla koşul tek bulgu, önem medium; kayıt yolu hiç yoksa info.
- **empty_public_listing:** noindex liste sayfaları (genelde giriş gerektiren) vitrin sayılmaz, atlanır. 0 öğe + boş durum metni yoksa (liste JS ile yükleniyor olabilir) bulgu yok. Sayaçlar öğe öğe aranır (komşu öğeler "Üye 0 Üye 1" gibi sahte sayaç oluşturmasın); kanıttaki etiket özgün yazımla ("1 üye").
- **keyword_stuffing:** Sayfa en az `LC_WEB_STUFFING_MIN_WORDS` (100) kelime olmalı; daha kısa sayfalarda (fiyat kartları) tekrar doğal. Meta keywords istatistikleri sadece doldurma bulunduğunda ek bilgi olarak yazılır (spec "ek sinyal" diyor). Marka: og:site_name + kayıtlı alan adının ilk parçası.
- **value_proposition (Faz 2):** `checks/conversion/llm/` altında; registry'ye `launchcheck.checks.conversion` paketi eklendi. Check `phase = 2` ve LLM istemcisi bağlı değilken bulgu üretmez. Girdi çıkarımı, prompt, şema doğrulaması ve "girdide geçmeyen kanıt metnini at" kuralı şimdiden testli.
- **Öbekler sadece uzun bloklarda:** keyword_stuffing öbekleri en az `LC_WEB_STUFFING_MIN_BLOCK_WORDS` (12) kelimelik paragraf/liste/hücre bloklarında sayar; bloklar arası öbek oluşmaz. Canlı örnekte dizin kartlarının şablon açıklaması ("… üzerinde sesli ve yazılı iletişim sağlayan topluluk sunucusu") ve görsel altyazıları ("Gerçek arayüz · Örnek içerik") doldurma sayılıyordu.
- **Footer içindeki nav'lar footer sayılır:** `location_of` önce nav'ı bulduğu için `<footer><nav>…</nav></footer>` yapısındaki linkler footer karşılaştırmasına girmiyordu. Link grubundaki, metni sayfa linki gibi duran (iletişim/destek/gizlilik/şartlar/kurallar/iade) ama link olmayan düğmeler ölü öğe sayılır; çerez tercihleri düğmesi meşrudur (ayar penceresi açar).
- **Gerçek doğrulama (fling.com.tr):**
  - Çıkanlar: non_release_build high (`fling-test-setup.exe`, birincil CTA), age_gate_missing high (`public_community_live`), internal_role_exposed medium (profil dizininde SUPER_ADMIN rozeti; JSON'da kullanıcı alanı yok), dead_or_inconsistent_nav medium (footer'da düğme olarak "İletişim"; ana sayfada eksik "Topluluk Kuralları", "Çerez Politikası"), cta_targets_login medium (menüde sadece giriş, son CTA "Fling'i Aç" → /login), empty_public_listing medium (/directory/profiles 1 öğe, sunucu kartlarında küçük üye sayaçları), route_serves_root_shell medium.
  - route_serves_root_shell'in kapsadığı sayfalar: /turbo, /privacy, /terms, /support, /login, /register, /security; hepsi ana sayfanın HTML'ini dönüyor. /turbo fiyat sayfası olarak tanınmadı: ana sayfada fiyat bildiren genel bir sinyal yok (link metni sadece "Turbo"/"Turbo'yu keşfet", sayfa ana sayfa kopyası). Bu yüzden önem high değil medium; siteye özgü "turbo" kuralı bilinçli olarak eklenmedi.
  - keyword_stuffing bulgu üretmedi: "Türkiye'nin yeni sohbet uygulaması" HTML'de 13 kez geçiyor ama görünür metinde sadece 2 kez; kalanı meta etiketleri ve gömülü veri. Meta keywords (19 giriş, 14 varyant) spec'e göre tek başına bulgu değil, ek sinyal.

## 2026-11-18 — Faz 1 Ek Paket 1 (7 yeni check, 11 secret deseni, birleşik prompt)

- **Fixture paket adları:** APK fixture'ları `com.example.*` yerine `app.lcfixture.<ad>` (nativeapp, debugapp, flutterdebug, ffapp, rnapp, expodev); smali yolları da taşındı ve APK'lar README'deki Docker komutuyla yeniden üretildi. Fixture matrisinde (`pytest -m tools`, worker imajı) diğer bulgu kümeleri değişmedi; yeni `apk.manifest.example_package` hiçbir fixture'da çıkmıyor.
- **example_package:** Önek tam segment eşleşir (`com.examplecorp` sayılmaz). Düşük önemli (`placeholder_namespace`) durumda "neden önemli" metni `fragments` ile "Play kabul eder ama ad kalıcıdır" vurgusuna geçer.
- **Dinamik fix_steps:** Tamamı tek yer tutucudan oluşan bir adım (`"{npm_token_step}"`, `"{payment_step}"`) boş render edilirse listeden düşer (`i18n/loader.py`). Böylece `.npmrc` bulunduğunda ilk adım "npm token'ını iptal et", iyzico/PayTR anahtarlarında ilk adım ödeme sağlayıcısında yenileme olur; yeni check_id açılmadı.
- **viewport_missing:** Kanıtta spec'teki alanlara ek olarak issue bazında sayfa listesi (`by_issue`) tutulur; tek düz `pages` listesi, birden fazla sorun türünde hangi sayfanın hangi sorunu taşıdığını kaybediyordu. `site_wide` = taranan (kök kabuğu dönmeyen) sayfaların hepsinde sorun var. Ana sayfada etiket yoksa `pages` sadece `/` olur, `page_count` tüm etkilenen sayfaları sayar. Sabit genişlik `1024` veya `1024px` biçiminde sayılır.
- **Yeni istek sayısı:** api_docs_exposed 11 yol + en fazla 1 bağlı spec, dev_files_exposed 9 yol: en fazla 21 yeni istek (sınır 22, testle doğrulanır). framework_leftovers ayrıca favicon hash'i için en fazla 2 dosya çeker (`/favicon.ico` zaten favicon_missing ile önbellekte olabilir; ikon linki `/favicon.svg` ise o da). Hepsi `ctx.real_file` ile, SSRF korumalı ve önbellekli.
- **api_docs_exposed:** JSON/HTML ayrımı yola göre değil yanıta göre yapılır (`/v3/api-docs`, `/api-docs` ikisini de döndürebilir). Endpoint sayısı = HTTP metodu sayısı (yol sayısı değil). Kanıta yol şablonları dışında hiçbir şey yazılmaz (örnekler, parametreler, `servers` yok). Swagger 2 `securityDefinitions` da güvenlik şeması sayılır.
- **dev_files_exposed:** Tek bulgu, önem dosyaların en yükseği. phpinfo sadece HTML yanıtta sayılır (çalışmayan PHP kaynağı düz metin döner; o başka bir sorun). Token içermeyen `.npmrc` raporlanmaz. docker-compose'dan sadece servis adları (en fazla 10).
- **Secret desenleri:** Yer tutucu kontrolü artık entropisi kapalı desenlerde de çalışır (Slack dokümanlarındaki `T00000000/B00000000/XXXX...` örneği; private_key başlığı etkilenmez). Bağlamlı desenlerde bağlam penceresi `CONTEXT_WINDOW_CHARS` = 2000 karakter ve aynı kaynak dosyası; bağlam yoksa eşleşme diğer desenleri de bloklamaz. Cloudinary URL kanıtında API secret hiç yoktur: `cloudinary://<maskeli api key>:…@<cloud adı>`.
- **db_connection_string, örnek değer kuralı:** Spec "kullanıcı ve şifre aynı ve 6 karakterden kısaysa" diyor ama örnekleri (`u:p`, `user:user`) iki ayrı koşulu gösteriyor. Uygulanan: şifre 6 karakterden kısa VEYA kullanıcı adıyla aynı ise örnek sayılır. Yerel host listesine `.localhost`, `.invalid`, `.example` uzantıları ve `example.com/org/net` alan adları eklendi (dokümantasyon örnekleri). Yer tutucu şifreli adresler `local_db_strings` sayacına da girmez. `.rds.amazonaws.com` sonekinde `provider_domain` = `rds.amazonaws.com` (kayıtlı alan adı amazonaws.com tüm AWS'yi kapsadığı için). Bağlantı adresleri `leaked_key` olarak ayrıca raporlanmaz.
- **framework_leftovers, doğrulanan şablonlar (2026-11-18):**
  - `create-vite@9.3.4` (npm): 16 şablonun başlıkları ("Vite + React + TS", "Vite + JS"...; hepsi listede). Bu sürüm artık `/vite.svg` değil `/favicon.svg` kullanıyor ve sayfa metni "Get started / Edit `src/App.tsx` and save to test `HMR` / Count is"; `/vite.svg` kuralı eski sürümler ve Bolt için kalıyor.
  - `create-next-app@16.4.6`: başlık "Create Next App", açıklama "Generated by create next app", sayfa "To get started, edit the `page.tsx` file." (eski sürümlerdeki "Get started by editing" de listede).
  - `cra-template@1.3.0`: "Edit `src/App.js` and save to reload.", "Learn React", "React App".
  - Lovable (GitHub kod araması + Hugging Face'teki iki dışa aktarılmış proje): `description`/`og:description` "Lovable Generated Project", `author` "Lovable", `twitter:site` "@lovable_dev", og:image `lovable.dev/opengraph-image-*.png`, başlık "vite_react_shadcn_ts", boş proje sayfası "Welcome to Your Blank App" + "Start building your amazing project here!". "Welcome to your Lovable project" esasen README başlığı; bir projenin sayfasında da görüldüğü için listede kaldı.
  - Bolt (`stackblitz/starters/bolt-vite-react-ts`): "Start prompting (or editing) to see magic happen :)", `/vite.svg`, "Vite + React + TS", og:image `bolt.new/static/og_default.png`. Listeye eklendi.
  - **Çıkarılanlar:** `meta author = bolt / v0` hiçbir gerçek şablonda bulunamadı; `tool_branding_meta` sadece Lovable ile çalışır. Canlı yeni bir Lovable/Bolt projesi açılamadı (hesap gerekiyor); doğrulama yayımlanmış şablon kaynakları ve dışa aktarılmış projeler üzerinden yapıldı.
- **framework_leftovers, favicon hash kaynakları:** `create-next-app@16.4.6` (`app/favicon.ico`, tüm şablon varyantlarında aynı), `cra-template@1.3.0` (`public/favicon.ico`), `create-vite@9.3.4` `public/favicon.svg` (15 şablonda aynı, vanilla'da farklı; ikisi de listede). Spec sadece `/favicon.ico` diyor; Vite 9 ikonu `/favicon.svg` olduğu için ikon linki `/favicon.svg` ise o da hash'lenir.
- **framework_leftovers, SPA:** Vite gibi SPA'larda sunucu HTML'i boş kabuktur ve şablon metni sadece JS bundle'ındadır. Ana içerik `LC_WEB_MIN_MAIN_CONTENT_WORDS`'ün altındaysa aynı origin JS'lerinde, derlenmiş JSX'te bölünmeyen parçalar aranır (" and save to test ", "Start building your amazing project here"...); bulunursa item `source: "js"` taşır. Aksi hâlde spec'teki "Vite şablonu → high" beklentisi güncel Vite'ta karşılanamazdı.
- **framework_leftovers, kod blokları:** `pre` tamamen, `code/kbd/samp` ise şablon cümlesini tek başına taşıyorsa çıkarılır. Vite şablonunda cümle düz metin + satır içi `<code>` karışımı olduğu için tüm `code` öğelerini atmak şablonun kendisini de kaçırırdı. Aynı sayfada eşleşen cümleler tek `template_page` item'ında birleşir (spec örneği 3 item bekliyor). "count is" ve "Learn React" sadece Vite/React logosu veya linki varken sayılır. Site `*.lovable.app` üzerindeyse kendi host'undaki og:image aracın görseli sayılmaz.
- **Birleşik prompt (frontend):** `buildCombinedPrompt` spec'teki imzaya ek olarak isteğe bağlı `severityLabel` alır (önem etiketleri mevcut `Severity` çevirilerinden). İlk bulgu `maxChars`'tan uzun olsa da eklenir (aksi hâlde buton boş metin kopyalardı). Konumlar `lib/evidence.ts`'teki yeni `evidenceLocations` ile (locations, path, files, pages, items...) en fazla 3 tane; `masked` ve diğer değerler yazılmaz.
- **Frontend testleri yerelde (Windows) çalışmıyor:** `vitest@5.1.0` yerel `node_modules` ile, mevcut testler dahil, "Cannot read properties of undefined (reading 'config')" veriyor (değişikliklerden önce de). CI ile aynı şekilde `node:22` container'ında `npm ci` sonrası lint, format, test ve build temiz geçti.
- **Gerçek doğrulama (Vercel'e Vite + React deploy):** Bu oturumda yapılamadı: deploy dış servise yayın ve hesap gerektiriyor, şablonun yerelde derlenmesi için npm kurulumuna da izin verilmedi. Yerine güncel `create-vite@9.3.4` react-ts şablonunun `index.html`'i ve derlenmiş JSX biçimi testte simüle edildi (`test_vite9_template_simulation`: framework_leftovers high, viewport_missing bulgusuz). Canlı deploy sonucu buraya eklenecek.

## 2026-11-19 — Faz 2 / P0: bağlam

- **Sıra:** Prod'a çıkış (M7) Faz 2 tamamlandıktan sonra yapılır (kullanıcı kararı). Faz 2 tanımı `docs/PHASE2.md`; AGENTS.md yol haritası, pasiflik ilkesi, skor ağırlıkları ve genelleme kuralları (§17a) güncellendi. AGENTS.md'deki eski "Faz 1: security 0.7, prod_readiness 0.3" ağırlıkları koddaki gerçek değerle (0.5 / 0.25 / 0.25) eşitlendi.
- **APK Faz 2:** Ayrı task, web Faz 2 sonrası. Bu fazda APK tarafında kod değişikliği yok.
- **Ortam:** LLM eval'i (P8), süre ölçümleri (P11) ve worker-deep kaynak testleri Hetzner sunucusunda yapılır (8 vCPU / 16 GB hedefi); yerel geliştirme makinesinde sadece birim/tarayıcı testleri.
- **Google API:** PageSpeed Insights ve CrUX API'leri ücretsizdir; faturalandırma hesabı olmayan bir Google Cloud projesinde oluşturulan API anahtarı yeterli. Kota aşılırsa istek reddedilir, ücret oluşmaz. Anahtar P4'te `LC_GOOGLE_API_KEY` olarak eklenecek; boşken modül saha verisiz çalışır.
- **Lisans kararları (2026-11-19'da kaynaklardan doğrulandı).** Faz 3 ücretli olacağı için "ticari olmayan" (NC) lisanslı veri kullanılmaz:

  | İhtiyaç | Spec'in önerisi | Lisans | Karar |
  |---|---|---|---|
  | Takipçi listesi | DuckDuckGo Tracker Radar | CC BY-NC-SA 4.0 | **Kullanılmaz** |
  | Takipçi listesi | disconnect.me | CC BY-NC-SA 4.0 | **Kullanılmaz** |
  | Takipçi listesi | (alternatif) Ghostery TrackerDB | CC BY-NC-SA 4.0 | **Kullanılmaz** |
  | Takipçi listesi | (alternatif) **EasyPrivacy** | GPLv3+ veya CC BY-SA 3.0 (çift lisans) | **Kullanılır**, CC BY-SA 3.0 seçilir. Liste sadece eşleştirme verisi olarak okunur, değiştirilmiş hâli dağıtılmaz; atıf gizlilik ve `/bot` sayfasında. Ağ kuralı (`||alanadi^`) olan satırlardan sadece alan adları çıkarılır. Yaygın takipçiler (GA/GTM, Meta Pixel, TikTok, Hotjar, Clarity, Yandex Metrica, LinkedIn Insight) ayrıca elle, kategori adıyla tutulur. |
  | Ele geçirme parmak izleri | can-i-take-over-xyz | CC BY 4.0 | **Kullanılır**, atıfla. Çapraz kontrol için nuclei-templates `takeovers/` (MIT). |
  | Açıklı JS kütüphaneleri | retire.js `jsrepository.json` | Apache-2.0 | **Kullanılır**, imaja gömülür. |
  | Popülerlik | Tranco | Varsayılan liste Cloudflare Radar (CC BY-NC 4.0) verisini de içeriyor | **Kullanılmaz** (NC bileşen). Yerine CrUX'ta yer alma (API, ücretsiz) + **Majestic Million** (CC BY 3.0, atıfla) sıralaması. |
  | Tarayıcı / ölçüm | Playwright, Lighthouse | Apache-2.0 | Kullanılır |
  | Erişilebilirlik | axe-core | MPL-2.0 | Kullanılır (değiştirilmeden; değiştirilirse değişen dosyalar açık kaynak kalır) |
  | LLM çalıştırıcı | Ollama | MIT | Kullanılır |
  | LLM modeli | Qwen / Gemma / Llama ailesi | Qwen 2.5 7B: Apache-2.0; Gemma: özel kullanım şartları; Llama: özel topluluk lisansı | P8 eval adayları öncelikle Apache-2.0 modeller (Qwen 2.5 7B Instruct, Mistral 7B Instruct v0.3, IBM Granite 8B). Gemma/Llama sadece belirgin kalite farkı varsa ve şartları ayrıca incelenip onaylanırsa. |

  Atıflar (EasyPrivacy, can-i-take-over-xyz, Majestic, retire.js) P10'da gizlilik ve `/bot` sayfalarına eklenecek.

## 2026-11-19 — Faz 2 / P1: veri, API, orkestratör

- **Migration 0002:** Spec'teki kolon/tablolara ek olarak `scans.started_at`. Kuyruk beklemesi Faz 2'de uzun olabildiği için hem ETA hem "takılı tarama" tespiti başlama anına göre yapılır. `alembic check` gerçek Postgres'te temiz.
- **Ayrı kuyruk:** Faz 2 job'ları `arq:deep` kuyruğuna gider ve sadece `worker-deep` dinler (`max_jobs = LC_DEEP_MAX_CONCURRENT`). Faz 1 worker'ı ve kuyruğu değişmedi. P1'de `worker-deep` Faz 1 imajını kullanır; Chromium/Lighthouse'lu `Dockerfile.worker-deep` P2'de.
- **Taranacak adres:** Faz 1 tam URL'yi DB'ye yazmadığı için (minimum veri) Faz 2 normalize origin'den başlar (`https://site.com`). Kullanıcı Faz 1'de `/tr` gibi bir yol taradıysa Faz 2 kökten başlar; render modülü (P3) iç sayfaları zaten gezer.
- **ETA DB'den:** Spec "Redis'te" diyor. ETA, son 20 tamamlanan Faz 2'nin `finished_at − started_at` ortalaması × kuyruk sırası olarak DB'den hesaplanır; ikisi de kişisel veri içermez, ayrı bir sayaç tutmaya gerek yok. Veri yoksa `LC_DEEP_DEFAULT_DURATION_S` (840 sn). Çalışan taramada ETA = ortalama − geçen süre.
- **Ön koşullar ve hata kodları:** Faz 1 değil, web değil veya `done` değilse `parent_not_ready` (APK ve Faz 2 üstüne Faz 2 dahil). Spec listesine `invalid_compare_to` eklendi: önceki tarama yoksa, Faz 2 değilse, bitmemişse veya başka origin'e aitse. Rakip URL'leri Faz 1'in normalizasyon + DNS/IP ön kontrolünden geçer; kayıtlı alan adı kullanıcınınkiyle aynıysa (alt alan adları dahil) `competitor_same_origin`. Rakipler origin olarak `options`'a yazılır.
- **Günlük kota (`LC_RATE_LIMIT_DEEP_PER_DAY`):** Bütün doğrulamalardan ve kuyruk-doluluk kontrolünden SONRA sayılır. Böylece eski rapor veya geçersiz rakip gibi reddedilen istekler kullanıcının 3 hakkını harcamaz. Pencere 24 saat (ilk istekten itibaren), IP tuzlanmış hash.
- **Orkestratör:** Şeritler paralel, şerit içi modüller sıralı. Modül bütçesi = min(`LC_DEEP_BUDGET_MODULE_S`, şeritte kalan süre). Modüller bulgularını çalıştıkça `ModuleOutput`'a ekler; zaman aşımında eklenmiş olanlar yazılır (`partial`), hata verirse `failed` (sadece istisna tipi loglanır). Sert sınır (`LC_DEEP_SCAN_TIMEOUT_S`) dolarsa tarama başarısız değil, elindekiyle `done` olur. Faz 2 bulgularına özel nitelikli veri yükseltmesi Faz 1 meta'sına göre uygulanır; kopyalanan Faz 1 bulguları zaten yükseltilmiş olduğu için tekrar yükseltilmez.
- **Faz 1 kopyaları:** Tarama başında tüm Faz 1 bulguları `source_phase=1, verification=not_verifiable` olarak kopyalanır. Doğrulama kuralları (`verification_rules`, §8.5) modüller bittikten sonra uygulanır; P1'de kural yok. `refuted` bulgular skora girmez. Faz 2 meta'sı = Faz 1 meta'sı (`checks_failed` dahil) + `meta.deep`.
- **"Geçti" listesi:** Faz 2 check'leri `Check.module` alanını taşır ve sadece o modül `done` ise geçti sayılır. Çalışmamış, zaman aşımına uğramış veya hata veren modülün check'i "kontrol edildi" diye gösterilmez.
- **Saklama:** Faz 2 raporu dayandığı Faz 1 raporuyla birlikte silinir (FK CASCADE davranışı; cron da açıkça uygular). Faz 2 en fazla 24 saatlik Faz 1'den başlatılabildiği için en fazla 1 gün erken silinir; raporun `expires_at` değeri buna göre hesaplanır. Asset dosyaları DB kayıtlarından önce diskten silinir. Faz 1 worker'ı asset volume'unu bu yüzden yazılabilir bağlar; API sadece okur. `worker-deep`'te saatlik süpürücü DB'de karşılığı olmayan, 1 saatten eski asset dosya/klasörlerini siler.
- **Takılı Faz 2:** Kuyrukta `LC_DEEP_QUEUED_STALE_AFTER_S`'den (6 saat) uzun bekleyen veya sert sınır + 5 dk'dan uzun `running` kalan Faz 2 `scan_stale` olur. Faz 1'in 15 dk kuralı Faz 2'ye uygulanmaz (sıradaki derin taramaları öldürürdü).
- **Asset uç noktası:** Sadece WebP kaydedilir (sihirli bayt kontrolü, `LC_DEEP_MAX_ASSET_BYTES`). DB'deki göreli yol klasör dışına çıkıyorsa (`..`) veya asset başka taramaya aitse 404.
- **Gerçek deneme (Docker, Postgres + Redis):** example.com Faz 1 (11 bulgu) → `POST /deep` 202 (sıra 1, ETA 840 sn) → olaylar: başladı / 11 bulgu alındı / tamamlandı → Faz 2 raporu 11 kopya bulgu, Faz 2 ağırlıklarıyla skor. Faz 2 üstüne Faz 2 açma denemesi `parent_not_ready` ile reddedildi.

## 2026-11-19 — Faz 2 / P2: güvenli tarayıcı

- **Egress proxy (`deep/browser/egress_proxy.py`):** asyncio ile yazılmış, sadece `127.0.0.1`'de dinleyen HTTP + CONNECT proxy; ek bağımlılık yok. Her istekte host bir kez çözülür (`UrlGuard.resolve`), **tüm** IP'ler `is_public_ip` ile kontrol edilir ve doğrulanan IP'ye bağlanılır; bağlantı sonrası peer IP tekrar kontrol edilir. Sadece 80/443. WebSocket (`ws://`, `wss://`) Chromium tarafından CONNECT ile gönderildiği için aynı kontrolden geçer; mutlak `ws://` isteği gelirse Upgrade başlığı korunur. Düz HTTP isteklerinde `Connection: close` zorunlu: aynı proxy bağlantısında başka host'a istek taşınamaz. Toplam yanıt baytı `LC_DEEP_PROXY_MAX_TOTAL_BYTES` (200 MB); dolunca bağlantılar kesilir, yeni istekler reddedilir. Reddedilenler sadece host/port/neden olarak tutulur (yol, sorgu, gövde yok).
- **Test allowlist'i:** `EgressProxy(allow=…)` (IP, port) çiftleri alır ve sadece testlerde verilir (127.0.0.1 + yerel test sunucusunun portu). Aynı IP'nin başka portu (ör. yerel Redis) yine engellenir (testli).
- **Chromium bayrakları:** `--proxy-server` + `--proxy-bypass-list=<-loopback>` (localhost istisnası da kaldırılır), `--disable-quic`, iki WebRTC `disable_non_proxied_udp` bayrağı. Spec'e ek olarak `--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1`: Chromium kendisi hiçbir adı çözemez, proxy'yi atlayan bir yol bulunsa bile DNS çözümlemesi başarısız olur. Proxy'nin literal adresi kuraldan hariç; ilk denemede hariç tutulmadığı için Chromium proxy'ye bağlanamadı (`ERR_PROXY_CONNECTION_FAILED`). Ayrıca arka plan ağ trafiği, DNS prefetch, DoH ve bileşen güncellemeleri kapalı.
- **Sandbox kararı:** Chromium `--no-sandbox` ile çalışır. Chromium'un kendi sandbox'ı container'da ya user namespace (çoğu Docker kurulumunda kapalı, `cap_drop: ALL` ile uyumsuz) ya da özel bir seccomp profili ister; seccomp profili Chromium sürümleriyle birlikte bakım gerektirir ve hatalı profil tarayıcıyı sessizce bozabilir. Bunun yerine izolasyon container katmanında: root olmayan kullanıcı (uid 10001), `cap_drop: ALL`, `no-new-privileges`, salt okunur kök, sadece `/tmp` tmpfs, 4 CPU / 6 GB sınırı ve ağ çıkışı sadece egress proxy'den. Prod'da (M7) host firewall'u worker-deep'in private aralıklara çıkışını ayrıca engelleyecek. Tarayıcı testleri bu kısıtlarla (`--read-only --cap-drop ALL --security-opt no-new-privileges`) çalıştırılıyor.
- **Context kuralları:** Her tarama yeni context; `accept_downloads=False`, `service_workers="block"`, izin verilmez (konum testte `denied`), dialoglar otomatik kapatılır, ana sekme dışındaki sayfalar (pop-up/yeni sekme) kapatılır, varsayılan sayfa zaman aşımı `LC_DEEP_PAGE_TIMEOUT_S` (20 sn). Kapanış sırası `finally` ile: context → tarayıcı → Playwright → proxy.
- **İmaj (`Dockerfile.worker-deep`):** python:3.12-slim (trixie) + Playwright 1.65.2 Chromium (`playwright install --with-deps`; Playwright'ın Node sürücüsü için `libatomic1`) + Node 22 (resmi imajdan kopya) + Lighthouse 13.6.0 + Noto fontları (Türkçe karakterler ve emoji ekran görüntülerinde doğru çıksın). Boyut yaklaşık 3 GB. Playwright opsiyonel `deep` bağımlılığı: Faz 1 imajları ve CI'daki api işi onu kurmaz; tarayıcı testleri `importorskip` ile atlanır.
- **CI:** Yeni `browser` işi worker-deep imajını derleyip `pytest -m browser`'ı prod kısıtlarıyla çalıştırır. Proxy birim testleri (22 test, tarayıcısız) normal api işinde çalışır.
- **Doğrulanan senaryolar (gerçek Chromium):** sayfa JS'inden `fetch('http://169.254.169.254/…')`, `<img src="http://10.0.0.1">`, metadata iframe'i, `ws://redis:6379`, `http://127.0.0.1:<port>` ve `http://localhost:<port>` (kanarya dinleyici 0 bağlantı aldı), iç IP'ye çözülen ad (DNS rebinding) → hepsi engellendi, hiçbir WebSocket açılmadı. Proxy birim testlerinde ayrıca: IPv6 loopback, `::ffff:127.0.0.1`, ondalık IPv4 (`2130706433`), cevaplardan biri private olan çok IP'li ad, ikinci çözümlemede iç IP dönen rebinding (çözümleyici tek kez çağrılıyor), bütçe aşımı, bozuk istekler.

## 2026-11-19 — Faz 2 / P3: render modülü

- **Toplama / check ayrımı:** Tarayıcı `RenderData`'yı doldurur (`deep/render_data.py`); 15 check sadece bu yapıyı okur. Check mantığı tarayıcısız birim testleriyle (43 test), toplama doğruluğu gerçek Chromium testleriyle (`-m browser`) doğrulanır. Ölçüm betikleri `deep/browser/js/*.js` dosyalarında; sayfa içinde çalışır ve storage/çerez DEĞERLERİNİ sayfadan çıkarmaz (sadece anahtar adı, uzunluk, JWT kalan gün; çerezlerde ad ve bayraklar).
- **Faz 1 bağlamı yeniden toplanır:** Faz 1 HTML'i/bundle'ları DB'de tutulmadığı için (minimum veri) render modülü önce Faz 1 toplayıcısını tekrar çalıştırır (`ctx.base`). Gerçek denemede Vercel, Faz 1'den saniyeler sonraki ikinci toplamaya "Security Checkpoint" gösterdi. Bu yüzden Faz 1 bağlamı opsiyonel: toplanamazsa render tarayıcıyla devam eder (`meta.deep_base_error`), admin rota adayları tarayıcının zaten yüklediği aynı origin JS'lerden sayfa içinde çıkarılır (sadece eşleşen yol şablonları döner).
- **Bot doğrulama sayfası:** Ana sayfa render'ında Cloudflare/Vercel/DataDome doğrulama sayfası tanınırsa render modülü `failed` olur, `meta.deep_blocked = site_blocked_bot` yazılır ve olay akışına açıklama düşer. Doğrulama sayfasını taramak sahte bulgular ve yanlış bir "geçti" listesi üretirdi. Aynı sitenin art arda taranmasıyla tetiklenebilir; kullanıcıya gösterim P10'da.
- **Bekleme:** `load` + 2 sn ağ sessizliği veya en fazla 10 sn (`LC_DEEP_RENDER_QUIET_S`, `LC_DEEP_RENDER_MAX_WAIT_S`); `networkidle` kullanılmaz (uzun yoklama/WebSocket yapan sayfalarda hiç gelmez).
- **Mobil ölçüm `clientWidth` ile:** Mobil emülasyonda Chromium taşan sayfayı sığdırmak için uzaklaştırır ve `window.innerWidth` görsel viewport'u (taşan genişliği) döndürür. İlk sürüm bu yüzden taşmayı hiç bulamadı (tarayıcı testi yakaladı). Layout viewport `documentElement.clientWidth` ile ölçülür; viewport etiketi olmayan sayfada bu değer 980 olur ve taşma check'i o sayfayı viewport_missing'e bırakır.
- **Çevrimdışı yoklaması:** Bazı SPA rotaları ağ isteği atmadan çizildiği için en fazla 2 menü linki denenir, en kötü sonuç alınır. Tarayıcının kendi hata sayfası (`chrome-error://`) klasik sitelerin normal davranışıdır, raporlanmaz.
- **Başarısız istekler:** Proxy'nin reddettiği yanıtlar `X-LaunchCheck-Blocked` başlığı taşır ve render bunları site hatası saymaz (iç adresler localhost doğrulamasında kullanılır). `ERR_ABORTED` ve tünel hataları sayılmaz. Görseller broken_images'a, belge 404'leri spa_deep_link_404'e bırakılır; `/favicon.ico` Faz 1'in konusu. Ölçüm/reklam alan adları `LC_DEEP_FAILED_REQUEST_IGNORE_DOMAINS`'te. Giriş gerektiren API'lerin 401'leri yanlış pozitif olabilir (checks.md'de not).
- **Ertelenenler:** JS/CSS coverage ve long task'lar spec'te render toplamasında geçiyor ama sadece P4 check'leri (`unused_js`) kullanıyor. Python Playwright'ta coverage API'si yok (CDP gerekir), Lighthouse da aynı ölçümü veriyor. Bu yüzden P4'te Lighthouse'tan alınacak.
- **Ekran görüntüleri:** Ana sayfa + kilit sayfalar için mobil, masaüstü ve JS kapalı (sadece görünen alan, en fazla 1440 px, WebP q70, Pillow). Kayıt modül çıktısıyla (`ModuleOutput.assets`) bulgularla birlikte DB'ye yazılır.
- **Kullanıcı ajanı:** Tarayıcı UA'sı + bot kimliği (`... Chrome Safari/537.36 LaunchCheckBot/1.0 (+…)`): siteler mobil/masaüstü içeriği doğru sunar, biz yine de kendimizi tanıtırız.
- **Zaman sınırı:** Render, tarayıcı şeridi bütçesinin %70'i dolunca yeni sayfa açmaz ve ek yoklamaları (404, çevrimdışı, admin) atlar; check'ler eldeki veriyle çalışır.
- **ETA:** 3'ten az tamamlanmış Faz 2 varsa varsayılan süre kullanılır. İlk denemede 0 saniyelik bir test taraması ETA'yı 0'a çekmişti.
- **Tarayıcı testleri (3 yapı):** Vite benzeri SPA (15 check'in hepsi bulgu üretti, değerler kanıtta yok), sorunsuz düz HTML site (sıfır bulgu: yanlış pozitif kontrolü), WordPress benzeri sunucu HTML'i (tablo taşması, küçük footer ikonları, nginx 404); ayrıca bot doğrulama sayfası.
- **Gerçek deneme (oli-frost-uk-life-quiz.lovable.app):** Render 19 sn, 1 sayfa (tek sayfalık quiz), 3 ekran görüntüsü (JS kapalı görüntü 3 KB: botlar boş kabuğu görüyor). Faz 1 `empty_server_html` → `confirmed`. Yeni bulgu `overlapping_elements`: 320 px'te "[about]" düğmesi başlığın üstüne biniyor; ekran görüntüsünde de görülüyor, doğru bulgu. Sabit "Edit with Lovable" rozeti sabit katman kuralı gereği sayılmadı. the-agri-market.vercel.app ise aynı gün art arda taranınca Vercel checkpoint'i gösterdi (yukarıdaki karar).

## 2026-11-22 — Faz 2 / P4: hız modülü

- **Chromium'u biz başlatırız, Lighthouse bağlanır (`--port`):** Lighthouse'un kendi başlatıcısına `--chrome-flags` ile bayrak vermek, boşluk içeren `--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1` değerini parçalardı ve "Chromium hiçbir adı çözemez" savunması sessizce düşerdi. Bu yüzden Chromium'u render modülündeki `chromium_args` ile birebir aynı biçimde biz başlatırız (`--remote-debugging-port=0`, port `DevToolsActivePort` dosyasından), Lighthouse sadece bağlanır. Her ölçüm yeni profil ve geçici klasörde çalışır. Süreç grupları `finally` içinde öldürülür, klasör silinir. Alt süreçlere sadece PATH/HOME/TMPDIR geçer; `LC_*` gizli ayarları geçmez. Tarayıcı testi, sayfanın doğrudan IP'ye, metadata adresine ve iç ağa attığı isteklerin proxy'ye takıldığını kanarya dinleyiciyle doğrular.
- **Geçici klasör yolu kısa olmalı:** Chromium profil klasöründe Unix soketi açar (yol sınırı 108 karakter). pytest'in uzun `tmp_path`'inde Chromium hemen kapandı. Çalıştırıcı 48 karakterden uzun çalışma klasörünü reddeder (`tmp_dir_too_long`); prod'da `/tmp/launchcheck`.
- **Lighthouse 13 denetimleri:** Eski denetimlerin çoğu "insight"lara taşındı. Kullanılanlar: `image-delivery-insight`, `cache-insight`, `third-parties-insight`, `unused-javascript`, `unsized-images`, `screenshot-thumbnails`, `network-requests`, `resource-summary`. Lighthouse 13'te metin sıkıştırma denetimi yalnız ana belgeyi kapsıyor (`document-latency-insight`). Bu yüzden sıkıştırma `network-requests`'ten hesaplanır: aktarılan boyut ≥ %90 × gerçek boyut olan metin dosyaları. Lighthouse sürümü değişince `python -m tests.deep.record_lighthouse` ile fixture'lar yeniden kaydedilir; ayrıştırma testleri farkı yakalar.
- **Boş ekran süresi:** Simüle metrikler hesaplanmış zamanlardır, filmstrip kareleri ise kısıtlamasız gözlenen zamanlardır. İlk denemede iki zaman çizelgesini parça parça doğrusal eşledik. Bu iki durumda bozuldu: simülasyon zamanlayıcıları görmediği için zamanlayıcıyla gelen içerikte simüle FCP 0,6 sn çıktı (ekran gerçekte 4 sn boştu); hızlı sayfalarda da kareler 30 kat şişti. Eşleme kaldırıldı. Boş ekran artık iki alt sınırın büyüğü: max(simüle FCP, gözlenen ilk anlamlı kareden önceki kare). Kuşkulu durumda bulgu üretmez; şeritteki kareler gözlenen zamanlarıyla gösterilir.
- **Saha verisi önceliklidir:** LCP/CLS için CrUX p75 varsa yalnız o kullanılır; laboratuvar değerleri kanıtta kalır. Yavaş 4G benzetimi gerçek kullanıcılardan sert olabilir; gerçek kullanıcılar "iyi" deneyim yaşıyorsa bulgu üretilmez. INP yalnız saha verisinden; veri yoksa check `checks_skipped` olur ve raporda "geçti" listesine girmez. Bu, verisi olmayan her Faz 2 check'i için genel kuraldır (lab ölçümü hiç alınamadıysa lab check'leri de atlanır).
- **CrUX, PageSpeed değil:** Saha verisi doğrudan CrUX API'sinden alınır (`records:queryRecord`; sayfa/telefon → origin/telefon → origin/tüm cihazlar). PageSpeed Insights API Google'ın sunucusundan siteye ayrıca bir Lighthouse ölçümü yaptırırdı. Laboratuvar ölçümünü zaten kendimiz yapıyoruz; bu, siteye gereksiz ek trafik olurdu. Anahtar `X-Goog-Api-Key` başlığında gider: httpx istek URL'lerini logladığı için `?key=` kullanılmaz. Google'a sadece sitenin adresi gönderilir (gizlilik sayfası P10).
- **Kilit sayfa şeritler arası:** Render modülü kilit sayfaları bulunca `ctx.set_key_urls` ile hız şeridine bildirir ve bitince (başarısız olsa bile) olayı işaretler. Hız şeridi önce ana sayfayı 3× mobil + 1× masaüstü ölçer, sonra kilit sayfayı en fazla `LC_DEEP_KEY_PAGE_WAIT_S` bekler.
- **Bütçe:** Yeni ölçüm, kalan süre şimdiye kadarki en uzun ölçümden (ilk ölçümde 35 sn tahmin) kısaysa başlatılmaz; check'ler ve kapanış için 10 sn ayrılır. Aynı adres 2 kez başarısız olursa tekrar denenmez. Ana belge 4xx/5xx dönerse (bot doğrulaması dahil) ölçüm atılır (`perf_errors`).
- **LCP önerileri:** Kanıta Lighthouse'un `metricSavings.LCP` değerleri yazılır. `cache-insight` hariç tutulur: Lighthouse ona ilk ziyaret LCP'si için de kazanç yazıyor (ölçümde 26 sn), ama önbellek sadece tekrar gelen ziyaretçiye yarar.
- **Fixture'lar (3 yapı):** Yoğun SPA (8 check'ten 6'sı bulgu verdi; INP saha verisi ister, CLS 0), sorunsuz düz HTML (gzip + uzun önbellek; sıfır bulgu), WordPress benzeri (sıkıştırılmamış tema CSS'i/eklenti JS'i, 4 boyutsuz görsel). Raporlar gerçek Lighthouse ölçümüdür; kırpılmış hâlleri repoda.

## 2026-11-23 — Faz 2 / P5: dış görünürlük modülü

- **Parçalar bağımsız:** Alt alan adları, e-posta DNS'i, Wayback, RDAP ve sertifika paralel çalışır (`deep_budget_external_s` = 150 sn, check'lere 10 sn ayrılır). Bir parçanın servisi hata verirse, zaman aşımına uğrarsa veya hız sınırına takılırsa o parçanın durumu `meta.external.status`'a yazılır ve sadece onun check'leri atlanır. Hiçbir parça tamamlanamazsa modül `failed` olur.
- **Ortak barındırma:** `x.lovable.app`, `x.vercel.app` gibi hedeflerde kayıtlı alan adı (`lovable.app`) platformundur. crt.sh sorgusu başka kullanıcıların uygulamalarını listeler ve onları taramak kabul edilemez. MX/SPF/RDAP ve sertifika da platformun sorumluluğundadır. Tespit: Public Suffix List'in private bölümü (tldextract, paketle gelen snapshot) + config listesi (`deep_shared_host_suffixes`; lovable.app PSL'de olmayabilir). Bu hedeflerde sadece Wayback (kendi host'u) çalışır.
- **dnspython eklendi** (CNAME/MX/TXT için; sistem çözücüsü bunları vermiyor). Zaman aşımı 5 sn. NXDOMAIN hata değildir ("kayıt yok"); SERVFAIL/zaman aşımı parçayı "alınamadı" yapar.
- **Ele geçirme parmak izleri:** Kaynak can-i-take-over-xyz `fingerprints.json` (EdOverflow). Lisansı **CC BY 4.0** (GitHub API ile 2026-11-23'te doğrulandı); atıf YAML dosyasının başında. P10'da README Credits ve gizlilik/`/bot` sayfasına da eklenecek. Sadece CNAME son eki bilinen servisler alındı. Kaynakta "Not vulnerable" olanlar (Fly.io, Fastly, Zendesk...) alınmadı. Spec'teki `pages.dev` ve `onrender.com` için kaynakta doğrulanmış parmak izi yok; yanlış pozitif üretmemek için eklenmedi. "Edge case" servisler (GitHub Pages, Heroku, Netlify, Vercel, Shopify, Webflow, Tumblr) spec'teki high yerine **medium**: bu servisler çoğunlukla alan adı doğrulaması ister, ama kırık kayıt yine de temizlenmeli. Tespit için iki sinyal birlikte aranır: servise giden CNAME + parmak izi sayfası veya NXDOMAIN. Sadece CNAME'in servise gitmesi bulgu değildir.
- **Alt alan adı taraması:** crt.sh `deduplicate=Y` ile sorgulanır (yanıt en fazla 8 MB; kesilirse "alınamadı"). Expired sertifikalar dahil tutulur: kırık (ele geçirilebilir) kayıtların sertifikası genelde süresi dolmuş olanlardır. En fazla 60 adın DNS'i çözülür (öncelikli adlar önce). Canlı sayılmak için tüm IP'lerin herkese açık olması gerekir (iç ağa çözülenler taranmaz). Taranan alt alan adı başına hafif ayar kullanılır: iç sayfa yok, en fazla 20 JS, 15 MB, 45 sn. Faz 1 check'leri config'teki `deep_subdomain_check_ids` listesinden seçilir. Ana sayfası 4xx/5xx dönen alt alan adlarında (API'ler) yalın bağlamla dosya ve HTTPS check'leri yine çalışır. Hedefin kendisi ve www/yalın ikizi alt alan adı sayılmaz.
- **Wayback ve pasiflik:** Arşivdeki adresler **sorgu dizesi olmadan** denenir: arşivlenmiş URL'lerde token olabilir, bulunan token'ları kullanmak yasak. Spec'teki `/admin`, `/wp-admin` ve `/api/` desenleri alınmadı. `/api/` yollarına istek atmak "hedefin API'lerine kendi isteğimizi atmak" yasağına girer. Admin sayfalarının yanıt vermesi de normaldir (giriş sayfası), "hâlâ açık → high" demek yanlış olur; istemci tarafı admin kontrolü render modülünde (`client_only_admin_route`). Her tür kendi içerik doğrulamasından geçer (Faz 1 fonksiyonları): .env için KEY=VALUE satırları, .git için `[core]`/HEAD, SQL için dump işaretleri, arşivler için dosya imzası, yapılandırma dosyaları için hassas anahtar adı. Denenmeyen yollar rapora girmez, çünkü şu anki durumları bilinmiyor.
- **Global hız sınırı:** Servis başına sayaç, tüm taramalar için ortak (Redis, mevcut `RateLimiter`, sabit anahtar `global`): crt.sh 10/dk, Cert Spotter 10/saat, Wayback 15/dk, RDAP 30/dk. Redis yoksa engellemez (servis hatası yine yakalanır). Servis 429 dönerse parça `rate_limited` olur.
- **crt.sh yedeği: Cert Spotter:** Gerçek denemede (2026-11-23) crt.sh art arda 502 döndü; bu bilinen bir durum. crt.sh başarısız olursa SSLMate'in ücretsiz Cert Spotter API'si (`/v1/issuances?include_subdomains=true&expand=dns_names`, kimliksiz, saatte 10 sorgu; ilk sayfa) kullanılır. Sıfır marjinal maliyet ilkesine uyar. Kaynak `meta.external.subdomain_source`'a yazılır. İkisi de başarısızsa crt.sh'ın hatası parçanın durumu olur.
- **Servis başına süre:** Wayback CDX, example.com gibi büyük arşivlerde 62 sn sürdü (200, 478 KB). Sunucu tarafı regex filtresi (`filter=original:...`) denendi ve daha yavaş çıktı (504). Süreler servis başına config'te: crt.sh 30, Cert Spotter 20, Wayback 60, RDAP 15 sn. Modül bütçesi (150 sn) parçalar paralel olduğu için yeterli.
- **E-posta önemleri:** Spec'te "high (MX yoksa low)". Ek olarak sadece birden fazla SPF kaydı veya 10 sorgu sınırını aşan SPF (ikisi de RFC 7208'e göre SPF'i geçersiz kılar) DMARC sıkıyken medium. `?all`/`~all` tek başına sorun sayılmaz: DMARC quarantine/reject zaten koruma sağlar. DKIM kontrol edilmez, çünkü seçici adı bilinmeden sorgulanamaz.
- **Sertifika eşikleri ömürle sınırlı:** Let's Encrypt 45 ve 6 günlük sertifikalara geçiyor; sabit 14/30 gün eşiği 6 günlük sertifikada her zaman alarm verirdi. Eşik min(14 gün, ömrün %20'si) / min(30 gün, ömrün %30'u). ACME istemcileri ömrün ~1/3'ü kala yeniler; eşik bunun biraz altında, yani yenileme gecikmişse alarm verir. Sertifika, guard'dan geçmiş IP'ye doğrudan TLS bağlantısıyla (SNI ile) alınır; doğrulanamayan sertifika "veri yok" sayılır (Faz 1 HTTPS konusu).
- **RDAP:** `rdap.org/domain/<kayıtlı alan adı>` kayıt kuruluşunun sunucusuna yönlendirir (yönlendirmeler SSRF korumalı). 404 → "veri yok" (ör. .tr RDAP sunmuyor), check atlanır.
- **Testler:** Dış servisler kayıtlı yanıt fixture'larıyla (crt.sh, CDX, RDAP), her servis için 503 / zaman aşımı / bozuk JSON / 429 senaryoları. Alt alan adları 5 farklı yapıda: Next.js SPA (.env), yalnız HTTP WordPress (yedek), ana sayfası 404 dönen API (.git), temiz düz HTML, noindex önizleme. Son ikisi yanlış alarm kontrolü. E-posta için 7 yapılandırma (Google Workspace, Microsoft 365, kilitli park alan adı, Yandex redirect...).

## 2026-11-25 — Faz 2 / P6: linkler, gizlilik, tedarik zinciri, erişilebilirlik

- **İki modül, iki şerit:** `links` ağ şeridinde dış görünürlükten sonra, `privacy` tarayıcı şeridinde render'dan sonra çalışır. Şerit bütçeleri buna göre ayarlandı: ağ şeridi 180 → **300 sn** (dış görünürlük 150 + linkler 120; spec'teki 180 iki modüle yetmiyordu). Tarayıcı şeridi 420 sn olarak kaldı ama render artık şeridin tamamını değil kendi payını alır (`LC_DEEP_BUDGET_RENDER_S` = 270; toplama payı bunun %70'i). Kalan 150 sn'nin 120'si gizlilik modülüne, kalanı P7 huniye kalır. P7/P9 eklenince ve P11 ölçümlerinde yeniden dengelenecek.
- **Link modülü render'ı bekler:** Render modülü bitince (başarısız olsa bile) `ctx.render_ready` işaretlenir. Link modülü en fazla `LC_DEEP_LINKS_RENDER_WAIT_S` (90 sn) bekler. Render verisi yoksa Faz 1'in sunucu HTML'iyle (`ctx.base`) devam eder (`meta.links.source = phase1`). Bu durumda yapılandırılmış veri fırsatı check'i atlanır, çünkü fırsat sinyalleri (fiyat, soru başlıkları, harita) render ister.
- **Render toplaması genişledi (`measure.js`):** JSON-LD ham metni (render sonrası DOM, en fazla 10 × 50 KB), microdata türleri, YouTube adresleri (gömülü mü, link mi), dış linkler (sorgu dizesiz, menü/footer veya içerik) ve yapılandırılmış veri sinyalleri. Sinyaller: görünür fiyat metni sayısı, menü dışı düğme etiketleri, soru başlıkları, akordeon, `tel:`, `<address>`, harita iframe'i. Karar Python'da, dile özgü kelime listeleriyle verilir (`keywords/*.yaml` → `structured_data`).
- **Link yoklama:** Önce HEAD atılır; 405/403/404/5xx gibi "HEAD'i desteklemiyor olabilir" yanıtlarında 16 KB'lık GET ile tekrar denenir. Sorgu dizesi hiç gönderilmez (UTM, oturum token'ı olabilir). Aynı host'a saniyede en fazla 1 istek gider, hedefin kendisine 4. Kırık sayılanlar: 404, 410, 5xx, alan adı çözülmüyor, bağlantı reddi, TLS hatası. 401/403/407/429/451/999 ve bot doğrulaması **bilinmiyor** sayılır, bulgu olmaz. Durum değiştirebilecek yollar (logout, sepete-ekle, unsubscribe, delete...) ve indirilebilir dosyalar istenmez. `SafeFetcher`'a sadece GET/HEAD kabul eden `method` parametresi ve `FetchError.detail` (tls/connect/timeout) eklendi; Faz 1 davranışı değişmedi.
- **Doğrulanamayan dış siteler:** LinkedIn, Instagram, Facebook, X, TikTok, Threads, Pinterest, WhatsApp, Telegram linkleri hiç kontrol edilmez. Bu siteler otomatik ziyaretçiye 999/429/giriş duvarı döndürür, sonuç anlamsız olur (`LC_DEEP_LINKS_UNVERIFIABLE_DOMAINS`).
- **SPA 404'leri tek yerde:** Render'ın derin link yoklaması "doğrudan açınca 404, tıklayınca açılıyor" bulduysa iç link 404'leri kırık link sayılmaz. Hepsi aynı kök nedendir ve `spa_deep_link_404` olarak raporlanır. 5xx'ler yine sayılır.
- **`http_target_no_https`:** Önem `info`. Faz 1'in `insecure_http_links` bulgusu zaten skora giriyor; bu check hedef başına "sadece linki düzelt / hedefte SSL yok" ayrımını verir ve Faz 1 bulgusunun doğrulama etiketini belirler. Hepsi destekliyorsa `confirmed`, en az birinde SSL yoksa `escalated`.
- **YouTube oEmbed:** Ücretsiz, anahtarsız uç nokta (`/oembed?url=…`). Global hız sınırı mevcut servis sınırlayıcısıyla (120/dk) uygulanır. 404 silinmiş/gizli video, 401/403 gömme kapalı demektir. Gömme kapalı olması sadece video sayfada iframe/lite-youtube ile oynatılıyorsa sorun sayılır. Oynatma listesi gömmesi (`/embed/videoseries`) de 11 karakter olduğu için video kimliği sanılıyordu; testte yakalandı ve hariç tutuldu.
- **og:image:** Paylaşım botları JS çalıştırmadığı için önce sunucu HTML'indeki etiket kullanılır, yoksa render'daki. Spec'teki 5 MB eşiği korundu (`LC_DEEP_OG_IMAGE_MAX_BYTES`). WhatsApp'ın gerçek sınırı belgelenmiş değil, düzeltme adımında "mümkünse 1 MB altı" öneriliyor. Oran 1.0–2.2 dışı low: kare görseller WhatsApp'ta iyi görünür, uzun dikey görseller kötü kırpılır.
- **JSON-LD zorunlu alanları:** Google zengin sonuç belgelerindeki "required" alanların sadeleştirilmiş hâli, sadece yaygın türler için. Bilinmeyen türler hata sayılmaz. Organization için sadece `name` aranır, çünkü Google'da zorunlu alanı yok.
- **Fırsat sinyalleri iki bağımsız sinyal ister:** Ürün için görünür fiyat + sepete ekle/satın al düğmesi. SaaS fiyat sayfası tek başına yetmez. SSS için ≥3 soru başlığı + SSS başlığı veya ≥3 akordeon. Yerel işletme için harita gömmesi şart + telefon veya adres. Footer'da telefon+adres SaaS şirketlerinde de var; Organization verisi olan siteye LocalBusiness önerilmez. Metinler Google'ın 2023'ten beri SSS zengin sonucunu çoğu siteye göstermediğini açıkça yazar (abartı yok ilkesi).
- **Takipçi listesi (P0 lisans kararının uygulaması):** EasyPrivacy (CC BY-SA 3.0) imaj derlenirken `/app/data/easyprivacy.txt`'ye indirilir ve değiştirilmeden okunur. Sadece `||alanadi^` ve seçenekleri yalnızca kaynak türü/`third-party` olan satırlar alınır; yol içeren, `domain=` ile sınırlı, istisna ve `~third-party` kurallar alınmaz (2026-11-25'te ~47 bin alan adı). Ek olarak elle tutulan liste var (`deep/supply/trackers.yaml`: 24 yaygın takipçi, okunur ad, kategori ve çerez kalıpları). Bu liste EasyPrivacy'den önce gelir.
- **Takip sayılmayanlar (yanlış alarmı önlemek için):** Birinci taraf istekleri; tag manager yükleyicisi (GTM, Consent Mode ile onay sonrası etiket çalıştırabilir); Google Consent Mode "reddedildi" ping'leri (`gcs=G1<reklam><analitik>`, ilgili bit 0). Bunlar kanıtta sayı olarak görünür, değer saklanmaz. Çerezsiz ölçüm/hata izleme araçları da sayılmaz: Plausible, Fathom, Simple Analytics, Umami, Vercel ve Cloudflare Web Analytics, Sentry, Bugsnag. Bu araçlar kalıcı tanımlayıcı yazmaz. EasyPrivacy bazılarını içerdiği için elle tutulan listede `exempt` olarak işaretlendi. Sunucu taraflı takip (first-party proxy, sGTM) görülemez; checks.md'de not var.
- **Onay akışı:** 5 sn onaysız gözlem penceresi ölçüm penceresidir, yapay bekleme değildir (spec §6.5). Banner tespiti iki yoldan yapılır: bilinen CMP'ler (`deep/browser/cmps.yaml`, 19 araç; script adresi ve banner/reddet seçicileri) ve genel kural. Genel kural: sabit/diyalog katman veya çerez/consent adlı kapsayıcı + çerez/KVKK/consent kelimesi + kabul/reddet/ayarlar etiketli düğme. Açık shadow DOM ve iframe'ler (en fazla 10 çerçeve) de taranır. Önce reddet düğmesi aranır; yoksa "Ayarlar" açılıp tekrar aranır (ikinci katman). Kabul düğmesine ve form alanı içeren kapsayıcılara hiç dokunulmaz (pasiflik). Düğmeye sayfa betiği tıklamaz: betik düğmeyi `data-lc-consent` ile işaretler, Playwright gerçek tıklamayı yapar.
- **"Reddet"ten sonra çerez ölçümü:** Tıklamadan sonra sadece takipçi çerezleri silinir; onay tercihini saklayan çerez kalır. Sayfa yenilenince yeniden yazılan takipçi çerezi gerçekten yazılmıştır, öncekinden kalan değildir. Reddetme düğmesi bulunamazsa veya banner yoksa `trackers_after_reject` atlanır ("geçti" sayılmaz).
- **retire.js:** Veritabanı (Apache-2.0) imaj derlenirken `/app/data/jsrepository.json`'a gömülür. worker-deep başlangıçta ve haftada bir (pazartesi 04:10 UTC) SSRF korumalı istemciyle günceller. Güncel kopya `/tmp/launchcheck-data`'ya (tmpfs) atomik yazılır. Ayrıştırılamayan veya 30'dan az kütüphane içeren yanıt yazılmaz. Asset klasörü bilinçli olarak kullanılmadı, çünkü yetim dosya süpürücüsü DB'de karşılığı olmayan dosyaları siler. Kullanılan çıkarıcılar: `uri`, `filename`, `filecontent`, `hashes`. `func` (sayfada veritabanından gelen JS ifadesini çalıştırır) ve `filecontentreplace` kullanılmaz. Hız için her gövde deseninden "eşleşmede mutlaka geçen" en uzun düz metin parçası çıkarılır ve gövdede yoksa desen çalıştırılmaz. Üst düzey `|` içeren desenlerde ön filtre yok. Gerçek veritabanıyla 3 MB'lık dosyada tarama 0,18 sn sürdü; CPU işi `asyncio.to_thread` ile olay döngüsünün dışında yapılır. Sürüm deseni açgözlü olduğu için (`jquery-1.8.3.min.js` → `1.8.3.min`) dosya adı ekleri (`.min`, `.slim`, `.js`...) atılır. Önem retire'ın en yüksek açık önemidir, ama critical → **high** ile sınırlı. Tarayıcıdaki bir kütüphane açığı AGENTS.md'deki "herkes tüm veriyi okuyabilir" critical tanımına girmez.
- **Riskli CDN listesi** config'te, her giriş kaynaklı (`LC_DEEP_RISKY_SCRIPT_DOMAINS`): polyfill.io, aynı operatörün alan adları (bootcdn.net, bootcss.com, staticfile.net/.org, polyfill.com, polyfillcache.com; Sansec/Censys/Cloudflare 2024-06 raporları) ve kapatılmış RawGit. Eşleşme alan adı veya alt alan adıyla yapılır. Benzer adlar (`mypolyfill.io`, `polyfill.io.example.com`) ve güvenilir aynalar (cdnjs) eşleşmez (testli). Önem spec'teki gibi critical.
- **axe-core 4.14.1 (MPL-2.0, değiştirilmeden):** npm ile imaja kurulur. Kaynağı `page.evaluate` ile çalıştırılır (@axe-core/playwright ile aynı yöntem); sayfanın CSP'si `<script>` eklemeyi engellese bile çalışır. Sadece WCAG 2.0–2.2 A/AA etiketli kurallar çalışır, "best-practice" gürültüsü alınmaz. `serious`/`critical` raporlanır, kural bazında tek bulgu. Ölçülen sayfalar: ana sayfa (masaüstü "Reddet" sonrası hâliyle; mobil ayrı) + kilit sayfalar + 404 vermeyen menü linkleri, en fazla 5 sayfa × 2 görünüm. Faz 1'in aynı konudaki bulgusu varsa ilgili axe kuralı sayılmaz (çift ceza olmasın): `image-alt` ↔ `img_missing_alt`, `meta-viewport` ↔ `viewport_missing`.
- **İmaj:** `ADD --chmod=644` ile indirilen veri dosyaları root olmayan kullanıcı tarafından okunabilir. Bunlar Playwright kurulumundan sonraki katmanlara eklendi, böylece sürüm güncellemesi Chromium katmanını yeniden derlemez. Veri dosyası yoksa (yerel geliştirme) takipçiler sadece elle tutulan listeyle tanınır; açıklı kütüphane ve axe check'leri atlanır (`checks_skipped`).
- **Testler:** Birim + respx (gerçek ağ yok). Link modülünde 3 yapı var: Next.js benzeri hatalı SPA (7 check'in hepsi bulgu üretti), temiz düz HTML (sıfır bulgu), render'sız WordPress (Faz 1 HTML'iyle geri düşüş). Ayrıca YouTube servis hatası/zaman aşımı/hız sınırı, SPA 404 ayrımı ve sorgu dizesinin hiç gönderilmediği test edildi. Gizlilik testlerinde takipçi sınıflandırması, Consent Mode, retire sürüm karşılaştırması ve tespiti (gerçek veritabanından 5 kütüphanelik alt küme), güncelleme (başarı, eksik, bozuk, 503, zaman aşımı), riskli CDN ve axe gruplaması var. Tarayıcı testleri (`-m browser`, worker-deep imajında) 3 yapı kullanır: onaysız ve reddettikten sonra izleyen hatalı SPA, CookieYes benzeri doğru davranan site (sıfır takip bulgusu), iki katmanlı WordPress banner'ı. Ayrıca banner'sız takipçi ve yeni render alanları test edildi.
- **Atıflar** (EasyPrivacy, retire.js, axe-core) P10'da gizlilik ve `/bot` sayfalarına ve README Credits bölümüne eklenecek (P0 kararı).

## 2026-11-25 — Faz 2 / P7: huni yürüyüşü

- **Yer ve bütçe:** Tarayıcı şeridinde render → gizlilik → huni. Şerit 420 sn olarak kaldı ama paylar yeniden dağıtıldı: render 270 → 240, gizlilik 120 → 90, huni 75 (toplam 405). Yerel testlerde gizlilik toplaması (5+5 sn gözlem + axe 10 koşu) 90 sn'ye sığıyor. P9 (kıyas: 3 × 6 sayfa) de bu şeride gelecek ve şerit bütçesinin artırılması gerekecek. Karar P9'da ve P11 ölçümleriyle verilecek.
- **Mobil yürüyüş:** Spec mobil ekran görüntüsü istiyor ve dönüşüm sorunları en çok telefonda görülüyor. Bu yüzden yürüyüş yeni bir mobil context'te yapılır. Her adımda mobil ekran görüntüsü `funnel_step` türünde asset olarak kaydedilir; id'si huni haritasında.
- **CTA tıklaması ve pasiflik:** Sadece birincil CTA'ya gerçek tıklama yapılır (spec §6.6 adım 1). Tıklanmayanlar: menü/footer içindekiler, form içindekiler, `submit` düğmeleri ve durum değiştirebilecek etiketler (sepete ekle, satın al, sipariş, ödeme, çıkış, sil, iptal; TR/EN `funnel.skip_cta`). Tıklama banner gibi bir katman yüzünden olmazsa ve CTA bir linkse adresi açılır. Diğer adımlar (giriş sayfasındaki kayıt linki, fiyat sayfası) link adresini açmaktır. Formların hiçbir alanına yazılmaz, hiçbir form gönderilmez. Tarayıcı testleri sunucuya POST veya form `action` isteği gitmediğini doğrular.
- **Tık sayısı:** Kayıt adayları için render modülünün topladığı iç link grafiğinde BFS kullanılır. Gerçek yürüyüşte de CTA (1) → giriş sayfası → kayıt linki (2) sayılır. Mobilde hamburger menünün arkasındaki linkler ek tık sayılmaz, çünkü linkler DOM'da var ve masaüstünde görünür. Spec'in "2+ tık uzakta fiyat" kuralı her mobil siteyi işaretlemesin diye böyle karar verildi.
- **Yüklenme süresi:** Tam sayfa geçişinde Navigation Timing (`loadEventEnd − startTime`), SPA geçişinde tıklamadan `load` durumuna kadar geçen süre kullanılır. Ağ sessizliği beklemesi (en fazla 2 sn) ölçüme dahil değildir. Ölçüm kısıtlamasız ağda yapılır; yavaş ağ benzetimi hız modülünün (Lighthouse) işidir.
- **Kayıt formu tanıma:** Alan yapısı + düğme etiketi/adres birlikte aranır, tek kelime yetmez. Kayıt formu sayılanlar: iki şifre alanı; şifre + en az 2 başka alan; şifre + kayıt düğmesi ama giriş düğmesi yok; şifresiz (e-posta bağlantısı) kayıtta e-posta + kayıt düğmesi veya kayıt adresi. Giriş, arama ve bülten formları elenir (testli). `<form>` kullanmayan SPA'lar için şifre alanının ortak kapsayıcısı da form sayılır. Alan türleri `type` → `autocomplete` → ad/etiket kelimeleri sırasıyla çıkarılır. "ad" öneki "adres"i ad saymasın diye kısa kelimeler tam eşleşir.
- **Önemler:** `signup_friction` spec'te medium. Sadece "sosyal giriş yok" sorunu varsa **low**: birçok ürün bilerek e-postayla kayıt ister ve bu tek başına alan/kart sürtünmesi kadar güçlü bir sinyal değil. `price_hidden` "teklif alın / satış ekibiyle görüşün" diyen sayfalarda **low**: fiyatı bilerek kişiye özel tutmak bir tercihtir, yine de başlangıç fiyatı önerilir.
- **KDV ifadesi fiyatın kartında aranır:** İlk sürüm, fiyat metninden en fazla 4 üst öğeye uzunluk sınırıyla çıkıyordu. Kısa sayfalarda bu body'ye kadar çıkıp SSS'teki "KDV ayrıca" cümlesini de yakalayabiliyordu; tarayıcı fixture'ı yazılırken fark edildi. Şimdi en fazla 3 üst öğeye çıkılır ve üst öğe başka bir fiyat içeriyorsa (kartlar birleşir) veya 250 karakterden uzunsa durulur. "+kdv", "/ay" gibi rakamdan hemen sonra gelen ifadeler kelime sınırı olmadan aranır (`99+kdv`, `₺99/ay`). Yasal dayanak (Fiyat Etiketi Yönetmeliği, AB tüketici fiyatı kuralı) metinde genel olarak anılır. Sadece şirketlere satışta KDV hariç göstermenin olağan olduğu açıkça yazılır.
- **Sayfa metni:** Sayfa içi betik ücretli plan / teklif kelimeleri için en fazla 6000 karakter görünür metin döndürür. Bu metin sadece bellekte anahtar kelime için kullanılır, DB'ye veya loga yazılmaz. Form alanlarının değerleri hiç okunmaz.
- **Testler:** Birim testlerinde alan türleri (12 durum), form seçimi (giriş/bülten/arama elenir; şifresiz, SPA ve Stripe iframe'li kayıt), KDV (TR/EN, 2 yanlış alarm: "KDV dahil" ve SSS'teki ifade), dönem/ücretsiz/teklif, BFS mesafesi, adaylar, modül (SaaS, temiz, uzak fiyat, teklif, sinyalsiz, başarısız yürüyüş, bot engeli) ve iki dilde metinler var. Tarayıcı testleri (`-m browser`) 3 yapıda: hatalı Vite benzeri SaaS (CTA'dan önceki "Sepete ekle" tıklanmadı), doğru yapılmış düz HTML (sıfır bulgu), giriş sayfası 3,5 sn gecikmeli WordPress benzeri site (2 tıkla kayıt, teklif sayfası).

## 2026-11-25 — Faz 2 / P9: kıyas

- **P8 (yerel LLM) ertelendi (kullanıcı kararı):** P9, LLM olmadan tamamlandı. Spec'teki iki LLM noktası şöyle ele alınıyor. (1) Kategori belirsizse LLM'e enum seçtirmek yerine kategori boş kalır ve referans örnek kullanılmaz; kullanıcı Faz 2'yi başlatırken kategoriyi seçebilir (`options.category`). Geçersiz değer `invalid_category` ile reddedilir. (2) 6.7'nin 4. çağrısı (kıyas sentezi) P8'e kaldı. Karşılaştırmanın kendisi deterministik ve rapor verisi (`meta.benchmark`: fark matrisi, ortak desenler, önde olunan yerler, eksik sayfalar, hız, ortak bölüm sırası) LLM'siz hazır. "Landing'ini yeniden kur" prompt'u P10'da bu veriden i18n şablonuyla üretilecek.
- **Bütçe:** Tarayıcı şeridi 420 → **540 sn** (render 240 + gizlilik 90 + huni 75 + kıyas 120). Sert sınır (1200 sn) değişmedi. Kullanıcının sitesi ve rakipler aynı tarayıcı oturumunda, en fazla 2 site paralel taranır.
- **Aynı yöntem:** Kullanıcının sitesi de örneklerle aynı tarayıcıyla taranır (mobil ana sayfa + masaüstü ekran görüntüsü + fiyat + kayıt sayfası). Render/huni verisi yeniden kullanılmadı. Amaç, LCP dahil her alanın aynı yöntemle ölçülmesi: Lighthouse'un kısıtlanmış LCP'si ile örneklerin ölçümü karşılaştırılamazdı. Hız kıyası saha verisini (CrUX origin) sadece kullanıcıda ve en az 2 örnekte varsa kullanır; yoksa bu taramadaki laboratuvar LCP'sini kullanır, iki yöntem karıştırılmaz.
- **Anatomi şeması içerik taşımaz:** Spec şemasındaki `seo.title`, `seo.h1`, `seo.h2`, `hero.primary_cta_text` ve `target_phrases` yerine uzunluk/sayı/varlık tutuluyor (`title_length`, `h1_words`, `h2_count`, `has_primary_cta`). "Desen kopyalanır, içerik kopyalanmaz" kuralı böylece veri katmanında da garanti. Örnek sitelerin metni DB'ye, önbelleğe ve rapora girmez (testli). `value_prop_type` (fayda/özellik/kitle) metin yorumu gerektirdiği için P8'e kaldı. `media_type` görselin ekran görüntüsü mü fotoğraf mı olduğunu ayırt edemez: `image | illustration | video | none`.
- **Bölüm türleri:** Kural tabanlı; sınıflandırma `classify_section`'da. Sinyaller: başlık metni (TR/EN `benchmark.sections`), sınıf adları, yapı (≥4 küçük görsel → logo bandı; ≥2 alıntı veya ≥3 yıldız → yorumlar; ≥2 fiyat → fiyat; ≥3 `<details>`/soru → SSS) ve konum (son CTA sadece son bölümde). Belirsiz bölümler `unknown` sayılır ve karşılaştırmaya girmez.
- **Desenler:** 22 boolean desen (`compare.FEATURES`). Ortak desen için şartlar: örneklerin ≥ %60'ında olmalı ve değeri bilinen en az 2 örnek olmalı. ≥ %80 ise medium. Fiyat sayfası özellikleri (ücretsiz plan, yıllık indirim, öne çıkan plan) sadece fiyatı olan örneklerde sayılır. "Önde olduğun yerler": örneklerin %40'ından azında olan ama sende olan desenler + ortancadan daha az kayıt alanı + %20'den fazla hızlı LCP.
- **Önbellek:** Rakip anatomisi Redis'te 24 saat tutulur, anahtar normalize origin'in SHA-256'sı. Rakip ekran görüntüleri asset volume'unda `_benchmark/<hash>/` altında 24 saat, referans görüntüleri `_benchmark/reference/<hash>/` altında 8 gün durur. Saatlik `sweep_benchmark_cache` bunları temizler. Yetim asset süpürücüsü `_` ile başlayan klasörleri atlar; aksi hâlde DB'de karşılığı olmadığı için önbelleği silerdi. Rapora giren görüntüler taramanın kendi asset'i olarak kopyalanır (`benchmark_self_*`, `benchmark_example_*`, en fazla 3 örnek) ve raporla birlikte 7 günde silinir. Önbellekten okunan yol klasör dışına çıkamaz (testli).
- **robots.txt:** RFC 9309'a göre: robots.txt yoksa (4xx) izinli; 5xx veya erişilemezse hepsi yasak. Belirteç `LaunchCheckBot`. Her sayfa açılmadan önce kontrol edilir; ana sayfa yasaksa siteye hiç istek gitmez (testli). Kullanıcının kendi sitesine robots.txt uygulanmaz, çünkü taramayı kendisi başlattı.
- **Referans kütüphanesi:** Liste `deep/benchmark/reference_sites.yaml`'da (spec'teki `launchcheck/benchmark/` yerine, kodun yanında). worker-deep başlarken DB'ye senkronize edilir; listeden çıkarılan siteler silinir. Spec "haftalık cron" diyor. Arq cron işleri derin taramalarla aynı `max_jobs` sırasını paylaştığı için 36 siteyi tek seferde (aralarında 30 sn ile ~20 dk) taramak derin taramaları bekletirdi. Bu yüzden saatlik bir iş her seferinde en eski 1 siteyi yeniler (`LC_DEEP_REFERENCE_SITES_PER_RUN`; birden fazlaysa aralarında 30 sn). Her site 7 günde bir yenilenir. Durumlar: robots yasak → `robots_blocked`; taranamadı → `failed`; anahtar varken CrUX'ta yok → `no_field_data` (listede kalır, raporda "popülerlik doğrulanamadı"). `active` ve `no_field_data` örnek olarak kullanılır.
- **Popülerlik:** Tranco kullanılmaz (P0: NC bileşen). Majestic Million (CC BY 3.0) haftada bir SSRF korumalı istemciyle **akış hâlinde** okunur; tüm alan adları bulununca durur, en fazla 200 MB. Sıralama `popularity.majestic_rank`'a yazılır. CrUX origin varlığı `popularity.crux`'a yazılır (anahtar yoksa `null` = bilinmiyor). Atıf P10'da gizlilik ve `/bot` sayfalarına eklenecek.
- **Başlangıç listesi doğrulaması (2026-11-25, bu makineden, sadece robots.txt isteği):** 8 kategorideki 36 tekil sitenin hepsi erişilebilir ve hepsinin robots.txt'si `LaunchCheckBot` için ana sayfaya izin veriyor. Kategori başına en az 3 aktif site şartı şu an karşılanıyor. CrUX kontrolü API anahtarı gerektirdiği için sunucuda ilk yenileme turunda yapılacak. Bot doğrulaması gösteren siteler (`bot_challenge`) de o turda `failed` olarak işaretlenecek. Sonuçlar P11'de bu başlık altına eklenecek; bir kategoride 3'ten az aktif site kalırsa yeni öneriler kullanıcıya sorulacak.
- **Kategori tespiti:** Puanlı kurallar. Faz 1 meta bayrakları (eşleşme platformu 3, duygusal destek 3, herkese açık topluluk 2), uygulama mağazası linkleri, fiyat + sepete ekle, e-ticaret platformu, giriş + fiyat sayfası, TR/EN kelimeler (kategori başına en fazla 2 puan). En yüksek puan en az 2 olmalı ve ikinciden en az 1 fark etmeli; aksi hâlde kategori belirsiz kalır.
- **Testler:** Birim testlerinde kategori (9 durum, 2 belirsiz), bölüm sınıflandırma (11 + son CTA konumu), TR/EN sayfa envanteri, tam anatomi ve içerik sızmaması, karşılaştırma (desen, bilinmeyen değerler, <%60 yanlış alarmı, yetersiz örnek, saha/lab karışmaması, öndelikler, bölüm sırası), robots.txt (5 durum), önbellek (gidiş-dönüş, klasör dışı yol, temizlik, Redis hatası, süpürücü istisnası), modül (uçtan uca, önbellekten rakip, yetersiz örnek, kategorisiz, bot engeli, iki dilde metinler), kütüphane (senkron, kademeli yenileme ve durumlar, Majestic akışı) ve API (kategoriler, geçersiz kategori) var. Tarayıcı testleri (`-m browser`) 3 yapıda: Next.js benzeri örnek SaaS (tam anatomi), fiyat sayfası robots.txt ile kapalı WordPress benzeri site (o sayfaya istek gitmedi) ve robots.txt'si her şeyi kapatan site (hiç istek gitmedi). Sunucuya POST gitmediği de doğrulandı.

## 2026-11-25 — Faz 2 / P10a: rapor verisi (backend)

- **Etki kartları:** Metinler `i18n/impact/*.{tr,en}.yaml` dosyalarında, check metinlerinden ayrı (spec §3.3'teki `impact/*.yaml`). Kapsam: 51 Faz 2 check'i ve Faz 1'in varsayılan önemi critical/high olan 14 web check'i. Faz 1 kopyaları Faz 2 raporunda gösterildiği için onlar da dahil. APK check'leri dahil değil, çünkü Faz 2 sadece web. Zaman çizelgesi spec'teki `[{when, text}]` listesi yerine `{today, week, month}` sözlüğü olarak yazılıyor; böylece tam 3 madde yapısal olarak zorunlu. API yine liste döner. i18n testleri her iki dilde zorunlu alanları, `ease` değerini, pozitif `fix_minutes`'ı, iki dilin aynı anahtar setini taşımasını ve metinlerde hiç rakam olmamasını (uydurma istatistik yok) doğrular. Etki kartı sadece Faz 2 raporunda ve önemi medium ve üstü bulgularda döner (§8.4).
- **Öncelik planı (§8.8):** Bugün: critical/high ve ≤ 30 dk. Bu hafta: kalan critical/high ve ≤ 120 dk medium. Bu ay: geri kalanlar. Süre etki kartındaki `fix_minutes`'tan gelir; kartı olmayan bulgu için önemden kaba bir tahmin kullanılır. Yanlış alarm (`refuted`) ve bilgi bulguları plana girmez. Plan bulgu kimliklerini döner; birleşik prompt frontend'de mevcut `buildCombinedPrompt` ile grup başına üretilir.
- **Fark paneli (§8.1):** Faz 1 bulgu sayısı ve skoru (Faz 1 taramasının kendi skoru); Faz 2'de doğrulama dağılımı, yeni bulgu sayısı (bilgi hariç), unutulmuş alt alan adı sayısı, test edilmemiş kapı sayısı ve skor. `score_dropped`, "Daha derine baktıkça daha çok şey bulduk" metninin gösterilmesi içindir.
- **Test edilmemiş kapılar (§8.9):** Orkestratöre modüller bittikten sonra çalışan `finalizers` eklendi (`deep/gates.py`). Bir finalizer'ın hatası taramayı durdurmaz. Kapılar şunlardan oluşuyor:
  - Render'ın kaydettiği, sayfanın kendi attığı fetch/XHR istekleri: yöntem + yol şablonu, kimlikler `{id}`, sorgu dizesi yok. Kendi API'si önce, sonra Supabase/Firebase, en fazla 30.
  - Bundle'da adı geçen Supabase tablo/bucket adları; sadece Supabase kullanılıyorsa çıkarılır, `Array.from` gibi yanlış alarmlar böylece elenir.
  - Firebase projeleri.
  - Kimlik doğrulama ve webhook yolları.
  - Kişisel veri toplayan formlar (Faz 1 form bulguları + huni kayıt sayfası).
  - Doğrulanamamış yönetim rotaları.
  Bu adreslere Faz 2'de hiçbir istek atılmaz (pasiflik).
- **Önizleme verisi (§8.3):** `meta.preview`: önce sunucu HTML'i (Google ve paylaşım botları JS'siz ilk hâli görür), yoksa render. og:image rapor sayfasında hedef siteden **yüklenmez**: raporu açanın IP'si hedef siteye gitmesin ve rapor sayfası dış içerik çekmesin diye kart üzerinde görselin yeri ve adresi gösterilir (P10b).
- **Yeniden tarama farkı (§8.10):** `Check.fingerprint(evidence)` varsayılanı check_id + kanıttaki host/sayfa/url/yol. Birden fazla bulgu üreten check'ler (ör. alt alan adı başına) böylece ayrışır. Kapanan, yeni ve devam eden bulgular parmak iziyle eşleştirilir; yanlış alarm ve bilgi bulguları sayılmaz.
- **Asset listesi:** Rapor Faz 2'de ekran görüntülerinin türünü, sayfasını ve boyutunu döner. Disk yolu dönmez; dosya mevcut `/assets/{id}` uç noktasından gelir.

## 2026-11-26 — Faz 2 / P10b-c: arayüz, gizlilik ve /bot sayfaları

- **Başlatma:** Faz 1 web raporunda, tarama bittiyse ve 24 saatten yeniyse "Daha derine bakalım mı?" paneli çıkar. Panelde en fazla 3 rakip, kategori seçimi (`GET /api/benchmark/categories`; boşsa otomatik) ve referans örnek seçeneği var. API'nin ön koşullarıyla aynı kural frontend'de de var (`canStartDeep`), böylece kullanıcı başlatılamayacak bir düğme görmez.
- **Canlı ilerleme:** Modül kartları `progress.modules`'tan, olay akışı `/events` uç noktasından (2 sn'de bir, son olay kimliğinden sonrası) gelir. Sırada beklerken sıra numarası ve tahmini süre gösterilir; bulgular modül bittikçe aşağıda belirir. Bekleme yapay değildir; gösterilen ilerleme sunucudaki gerçek durumdur. Tarayıcı bildirimi sadece kullanıcı düğmeye basıp izin verirse çalışır. Bildirim tamamen tarayıcıda kalır, sunucuya hiçbir şey gitmez.
- **"Gördüğün vs. gördükleri":** Ekran görüntüleri kendi `/assets` uç noktamızdan, `loading="lazy"` ile ve en fazla 1440 px genişlikte gelir. WhatsApp/Google kartları, gerçek title/description/og verisiyle çizilmiş **temsili** önizlemelerdir: platform arayüzünün kopyası değildir, marka logosu içermez, "temsili" etiketi taşır. og:image hedef siteden yüklenmez; kartta görselin adresi yazılır (P10a kararı).
- **Ölçüm/Yorum etiketi:** Her rapor bölümü ve her etki kartı "Ölçüm" etiketi taşır. "Yorum" etiketi LLM bölümleri için hazır, P8 açılınca kullanılacak. Tüm metinler React'in kaçışlı metni olarak basılır; HTML/Markdown yorumlanmaz.
- **Kıyas bölümü:** Fark matrisi mobilde yatay kaydırma olmasın diye kart görünümündedir. "Landing'ini yeniden kur" prompt'u LLM'siz, i18n şablonundan üretilir: ortak bölüm sırası + kullanıcının kendi adresi/başlığı + "başka sitenin metnini kullanma, elinde olmayanı uydurma" kuralları. Örnek sitelerin metni prompt'a hiç girmez.
- **Yeniden tarama:** Faz 2 raporundaki "Düzelttin mi?" düğmesi aynı Faz 1 raporundan `compare_to` ile yeni bir derin tarama başlatır. Faz 1 raporu 24 saatten eskiyse API reddeder ve kullanıcıya önce hızlı taramayı yenilemesi söylenir.
- **Gizlilik sayfası:** Derin tarama bölümü eklendi: ekran görüntüleri 7 gün tutulur; ziyaretçi gibi gezinme ve sadece "Reddet" tıklaması; rakip/örnek siteler (robots.txt'e uyularak, 24 saat ortak önbellek); Google'a (CrUX) ve dış servislere sadece adres/alan adı/video kimliği gider; sayfa içeriği üçüncü taraf yapay zekâya gönderilmez; çerez/depolama değerleri okunmaz. IP hash süresi düzeltildi: hızlı tarama için 1 saat, derin tarama için 24 saat.
- **/bot sayfası:** Botun kendini nasıl tanıttığını, ne yapıp ne yapmadığını, robots.txt ile nasıl engelleneceğini (`User-agent: LaunchCheckBot` / `Disallow: /`) ve sahibin kendi taramasında robots.txt'e bakılmadığını anlatır. Footer'a link eklendi.
- **Atıflar:** EasyPrivacy, retire.js, axe-core, can-i-take-over-xyz, Majestic Million, Playwright/Lighthouse gizlilik sayfasında ve README'nin "Credits" bölümünde. Rare UI atfı P10d'de eklenecek.
- **Görsel kontrol (2026-11-26):** Docker'da Postgres + Redis + API ve yerelde prod build (`next start`) çalıştırıldı. Örnek bir Faz 1 + Faz 2 kaydıyla TR masaüstü, EN mobil, Faz 1 başlatma paneli, gizlilik ve /bot sayfaları worker-deep imajındaki Chromium ile ekran görüntüsü alınarak incelendi. İki hata bulundu ve düzeltildi:
  - `Deep.rescan` anahtarı hem düğme metni hem bölüm nesnesi olarak tanımlanmıştı. JSON'da sonraki tanım öncekini ezdiği için sayfa `INSUFFICIENT_PATH` hatasıyla yüklenemiyordu; düğme anahtarı `rescanButton` oldu.
  - Huni haritası, raporda karşılığı olmayan check'i ham kimliğiyle gösteriyordu; artık sadece başlığı bilinen bulgular gösteriliyor.
  Telefonda ekran görüntülerinin yüksekliği de sınırlandı. Örnek kayıtlar ve dosyalar kontrolden sonra silindi.

## 2026-11-26 — Faz 2 / P10d: Rare UI bileşenleri

- **Kaynak ve lisans:** Rare UI (rareui.com, Swami Malode), `github.com/swamimalode07/rare-ui` @ `0e9f0ef86bd690b16175fb81950ce38a5e689cd4`. Lisans MIT + Commons Clause + Attribution. Commons Clause yazılımın kendisini satmayı yasaklar; ücretsiz bir ürünün parçası olarak kullanmak serbesttir. Faz 3 ücretli olsa bile satılan şey bileşenler değil hizmettir. Lisans metni `apps/web/components/rare/LICENSE`'ta. Her kopyalanan dosyanın başında telif satırı, lisans işaretçisi, kaynak yol + SHA ve "Launch Check uyarlaması" notu var. Alt bilgide görünür "UI: Rare UI" bağlantısı, README Credits'te ve gizlilik sayfasındaki atıf listesinde kayıt var.
- **Kullanılan bileşenler:**
  - **AI Status:** derin tarama modül kartları. Bekleyen modül için etkin olmayan `waiting` durumu kullanılıyor, süre sayacı kapalı.
  - **Fluid Orb:** kuyrukta bekleme ekranı, `aria-hidden`.
  - **Animated counter:** fark panelinde hızlı → derin skor. Sayaçlar `aria-hidden`; ekran okuyucu tek bir `aria-label` cümlesi duyar.
  - **Rail TOC:** masaüstünde bölüm gezinmesi.
  - **Scroll progress:** telefonda bölüm gezinmesi.
  - **Task list:** öncelik planı maddeleri. İşaretler sadece localStorage'da (`lc-plan-<scan_id>`) tutulur.
  - **Theme selector:** alt bilgide açık/koyu seçimi, yanında "Sistem" düğmesi.

  Gezinmeye sadece raporda gerçekten görünen bölümler girer.
- **Alınmayanlar:**
  - **Toast, Step player, Code block:** ek bağımlılık istiyorlar (yasak) ve yerine geçecekleri yerde zaten bir çözümümüz var.
  - **Streaming response:** Markdown işleyici bağımlılığı istiyor, ayrıca LLM metni düz metin basılmalı. P8 (yerel LLM) askıda olduğu için ertelendi. Spec'teki "Streaming Response HTML kaçışı" testi de P8'e taşındı; LLM metni bugün olduğu gibi React'in kaçışlı metni olarak basılacak.
- **Uyarlamalar:**
  - **ai-status:** `react-use-measure` yerine ResizeObserver ile yerel bir `useMeasure`. Metin grisi `#868593`, beyaz zeminde yaklaşık 3,6:1 kontrastla AA'nın altında kaldığı için sitenin `--muted` rengine çevrildi; ikonlarda kaldı (grafik için 3:1 yeterli).
  - **fluid-orb:** sekme arka plandayken `visibilitychange` ile çizim duruyor.
  - **scroll-progress:** render sırasında ref okuyan etiket sayacı (`react-hooks/refs` hatası) kaldırıldı, anahtar olarak etiketin kendisi kullanılıyor. Düğme etiketi prop olarak geliyor (i18n).
  - **task-list ve theme-selector:** renkler site token'larına bağlandı; grup etiketi prop olarak geliyor.
- **Bağımlılıklar:**
  - `motion` 14.14.0, sürüm sabitlenmiş.
  - Test için (dev): `jsdom` 31.0.1, `@testing-library/react` 16.3.3, `@testing-library/dom` 10.4.2.
  - Rare UI'nin `cn`'i `clsx` + `tailwind-merge` kullanıyor. Bunlar başta eklendi, sonra kaldırıldı: tema seçici her sayfada yüklendiği için tailwind-merge (~29 KB) her sayfanın JS'ine giriyordu. `lib/utils.ts`'teki `cn` artık bağımlılıksız bir birleştirici ve çakışma birleştirmesi yapmıyor. Taban sınıfı ezmek gereken üç yerde Tailwind `!` önceliği kullanılıyor: tema seçicide `gap-2!` ve `w-14!`, plan listesinde `w-full!`.
- **Yükleme:**
  - `DeepProgress` ve `DeepReport` (motion ve animasyonlu bileşenlerin hepsi) `ReportView` içinde `next/dynamic` ile yükleniyor. Sadece Faz 2 raporu açılınca iniyorlar.
  - Tema seçici animasyonlu değil. Alt bilgi ekrana 200 px yaklaşınca `React.lazy` ile yükleniyor. `next/dynamic` kullanılmadı, çünkü loadable çalışma zamanı her sayfanın ilk yüküne ~5 KB ekliyordu. Yer tutucunun yüksekliği sabit, yüklenince düzen kaymaz.
- **Tema altyapısı:**
  - `<head>`'deki satır içi betik ilk boyamadan önce `data-theme`'i yazar, yanıp sönme olmaz. Tailwind `dark:` varyantı `data-theme="dark"`'a bağlı.
  - Seçim yoksa sistem tercihi (`prefers-color-scheme`) geçerli.
  - Tercih sadece localStorage'da (`lc-theme`) tutulur. Gizlilik sayfasına "tema ve plan işaretleri sadece bu tarayıcıda" maddesi eklendi.
  - localStorage'a erişim tek yerden geçiyor (`lib/storage.ts`). Safari'de çerezler kapalıyken `window.localStorage`'ı okumak bile SecurityError attığı için bu erişim de korunuyor. Depolama yoksa liste işaretsiz başlar ve işaretler sadece o sayfada kalır.
- **Hareket azaltma:** `prefers-reduced-motion` açıkken:
  - motion animasyonları anında olur.
  - AI Status parıltısı yerine düz metin gösterilir.
  - Fluid Orb tek kare çizer, döngü başlatmaz.
- **Testler** (Vitest + jsdom, `tests/*.test.tsx`):
  - planStorage: bozuk JSON, hata atan ve erişimi engellenmiş depolama.
  - PlanChecklist: diğer grupların işaretleri korunuyor; depolama hata atarken de çalışıyor.
  - Tema: okuma/yazma/silme ve `data-theme` çözümü.
  - Reduced motion: AI Status düz metin gösteriyor; Fluid Orb'da `requestAnimationFrame` çağrılmıyor.
  - Fluid Orb: sekme gizlenince duruyor, görünür olunca devam ediyor.

  Toplam 37 test.
- **Ölçüm (2026-11-26, yerel, worker-deep imajındaki Chromium + Lighthouse):**
  - Karşılaştırma: P10c commit'i (`63e968f`) ayrı bir worktree'de derlendi, bu değişiklikle aynı koşulda karşılaştırıldı.
  - P10c'de kaydedilen JS bayt rakamları (229 318 / 59 011) güvenilir değil: ölçüm betiği yanıt gövdelerini sayfa yüklendikten sonra da okuyordu, sonuç koşudan koşuya oynuyordu. Bu yüzden yerine tarayıcının Resource Timing kaydı (`decodedBodySize`) kullanıldı; 3 koşuda da aynı sonucu veriyor.
  - Bugün tüm sayfalar ilk yükte aynı paylaşılan chunk'ları yüklüyor.

  | Ölçüm | Önce (63e968f) | Sonra |
  |---|---|---|
  | İlk yük JS (/tr, /tr/privacy, /tr/bot) | 521 062 B | 521 741 B (+679 B, +%0,13) |
  | Lighthouse /tr (perf / a11y, 3 koşu medyanı) | 94 / 100 | 95 / 100 |
  | Lighthouse /tr/privacy | 94 / 96 | 96 / 96 |
  | Lighthouse /en | 95 / 100 | 96 / 100 |

  Kalan +679 B, alt bilgideki yer tutucu ile atıf bağlantısı. Tema seçicinin kendi chunk'ı (6,3 KB) alt bilgi ekrana yaklaşınca yükleniyor. motion ve Rare UI bileşenleri hiçbir Faz 1 sayfasının JS'inde yok.
- **Görsel kontrol:** Örnek bir Faz 1 + Faz 2 kaydıyla TR masaüstü (1440 px) ve EN mobil (390 px) ekran görüntüsü alındı. Kontrol edilenler: yan ray, mobil ilerleme hapı, skor sayaçları, plan listesi, modül kartları ve alt bilgideki tema seçici. Örnek kayıtlar kontrolden sonra silindi.

## 2026-11-26 — Faz 2 / P11: süre bütçesinin gerçek sitelerde ölçülmesi

- **Ortam:** Bu ölçüm geliştirme bilgisayarında yapıldı (Docker Desktop: 12 CPU, 8 GB). worker-deep, prod compose'taki limitlerle çalıştı (4 CPU / 6 GB); `LC_GOOGLE_API_KEY` yerel `.env`'de tanımlıydı, yani CrUX saha verisi sorguları dahil (düzeltme: ilk yazımda yanlışlıkla "boştu" denmişti; CrUX çağrıları kısa ve ücretsiz, süreye etkisi saniyeler düzeyinde). Aynı anda 1 derin tarama vardı. Prod sunucusu (8 vCPU / 16 GB) farklı olduğu için rakamlar o ortamda tekrar doğrulanmalı. Aynı araç orada da aynı komutla çalışır (aşağıda).
- **Siteler:** Kullanıcının onayıyla, kamuya açık 8 farklı yapı seçildi. Sahibi olmadığımız siteler oldukları için tarama tasarımı gereği pasifti: normal ziyaretçi davranışı, form gönderimi yok.

  | Yapı | Site |
  |---|---|
  | Next.js | nextjs.org |
  | Vite SPA | hoppscotch.io |
  | WordPress | wordpress.org |
  | Wix | wix.com |
  | Düz HTML | paulgraham.com |
  | E-ticaret (Shopify) | allbirds.com |
  | Topluluk (Discourse) | meta.discourse.org |
  | Kurumsal | siemens.com |

  İlk seçimdeki Vite SPA excalidraw.com, bot kimliğimizle gelen tarayıcıya gerçek bir *Vercel Security Checkpoint* gösterdi ("Kod 21"). Render bunu doğru tespit edip modülü `site_blocked_bot` ile durdurdu. Bu tasarım gereği, ölçüm için siteyi değiştirdik. gnu.org bu ağdan erişilemedi, info.cern.ch ise HTTPS sunmuyor; ikisi de listeden çıkarıldı.
- **Referans kütüphanesi:** Kıyas modülünün gerçek maliyetini ölçmek için 36 örnek siteli kütüphane bir kez önceden dolduruldu. Prod'da bu iş saatte 1 site hızıyla cron tarafından yapılıyor. Doldurma ~35 dk ve ~515 MB indirme tuttu (sayfa içeriği saklanmaz). Kalıcı olarak kalan: site başına ~65 KB ekran görüntüsü ve ~1,3 KB anatomi özeti. 34 site işlendi, 2 site erişilemedi.
- **Sonuç** (son koşu, ayarlanmış bütçelerle; Faz 2 süresi `meta.deep.duration_s`):

  | Site | Faz 1 | Faz 2 | Render sayfası | Bellek tepe |
  |---|---|---|---|---|
  | nextjs | 10 sn | 2,4 dk | 22/22 | 1,57 GiB |
  | vite_spa | 12 sn | 3,2 dk | 4/4 | 2,53 GiB |
  | wordpress | 9 sn | 2,2 dk | 25/25 | 1,68 GiB |
  | wix | 9 sn | 5,5 dk | 25/25 | 3,05 GiB |
  | html | 6 sn | 39 sn | 3/3 | 1,09 GiB |
  | ecommerce | 18 sn | 7,3 dk | 22/25 | 4,00 GiB |
  | community | 9 sn | 2,1 dk | 25/25 | 1,48 GiB |
  | corporate | 6 sn | 3,2 dk | 25/25 | 2,45 GiB |

  - **Süre:** p50 2,4 dk, p90 7,3 dk, en uzun 7,3 dk. Hedef (p90 ≤ 15 dk) tuttu; 20 dk sert sınıra yaklaşan tarama yok. 8 örnekte p90 en yakın sıra yöntemiyle en uzun taramaya eşit.
  - **Hatalar:** Başarısız veya bütçe aşan modül yok.
  - **Kaynak:** CPU tepe değeri ~%430 (4 çekirdek limitine dayanıyor). Bellek tepe değeri 4,00 GiB, 6 GB limitin %67'si.
  - **Modül p50 / p90:**

    | Modül | p50 | p90 |
    |---|---|---|
    | render | 1,9 dk | 5,4 dk |
    | perf (Lighthouse) | 2,0 dk | 4,6 dk |
    | links (render beklemesi dahil) | 1,5 dk | 5,3 dk |
    | external | 49 sn | 73 sn |
    | privacy | 22 sn | 56 sn |
    | benchmark | 8 sn | 30 sn |
    | funnel | 5 sn | 25 sn |
- **Ölçümün bulduğu sorunlar ve ayarlanan bütçeler:**
  - **Links render'a yetişemiyordu.** Links, ağ şeridinde external'dan sonra başlıyor ve render'ı en fazla 90 sn bekliyordu. Render ağır sitelerde 216 sn sürdü. Bekleme dolunca links Faz 1 sayfalarına düşüyordu. allbirds.com'da Faz 1 bağlamı art arda isteklere bot engeli yediği için bu yedek de boştu ve modül tamamen başarısız oldu.

    Bekleme render bütçesine eşitlendi: `deep_links_render_wait_s` 90 → 420. Render bittikten sonra link kontrolü ölçümde en fazla ~52 sn sürdü; pay ile 90 sn eklendi: `deep_budget_links_s` 120 → 510, ağ şeridi 300 → 660.
  - **Render ağır sitelerde kapsamı kaybediyordu.** Yeni `meta.render` kaydı (`pages`, `planned`, `skipped_for_time`, `probes_skipped`) şunu gösterdi: 240 sn bütçeyle wix.com'da 25 sayfanın 16'sı, allbirds.com'da 10'u açılabiliyor; ek yoklamalar (404, derin link, çevrimdışı, yönetim) da atlanıyordu.

    Hedefe pay olduğu için `deep_budget_render_s` 240 → 420, tarayıcı şeridi 540 → 720 oldu. Sonuç: wix 25/25, allbirds 22/25. allbirds'te hâlâ 3 sayfa ve ek yoklamalar süreye takılıyor. Kabul edildi, çünkü kapsam `meta.render`'da görünür ve bulgu üretmeyen check'ler "geçti" sayılmaz.
  - **Lighthouse:** en uzun ölçüm 212 sn idi, bütçenin %88'i. Şerit 240 → 300 sn.
  - **En kötü durum:** En uzun şerit 720 sn (12 dk). Hedef aşılmadığı için LLM girdilerini veya sayfa sayısını kısmak gerekmedi. Bu artık test edilen bir değişmez: en uzun şerit ≤ 15 dk < sert sınır. links beklemesi ≥ render bütçesi.
- **Yeni ölçüm alanları:**
  - `meta.deep.module_durations` ve ilerleme kaydında modül başına `duration_s`.
  - `meta.render` kapsamı.
- **Ölçüm aracı:** `python -m launchcheck.tools.deep_measure --container <worker-deep container> --out p11.jsonl etiket=https://... ...`. Normal bir kullanıcı gibi API'ye istek atar, `docker stats` ile bellek ve CPU tepe değerini örnekler. Çıktı: site başına JSON + p50/p90 Markdown özeti. Ölçüm ortamında `LC_RATE_LIMIT_DEEP_PER_DAY` ve `LC_RATE_LIMIT_WEB_PER_HOUR` geçici olarak yükseltilmeli; ürün varsayılanları değişmedi. Testleri respx ile, ağ kullanmadan.
- **Geliştirme ortamı hatası:** `arq --watch`, worker'ı aynı Python sürecinde yeniden başlatıyor. İçe aktarılmış modüller yenilenmediği için kod değişiklikleri sessizce devreye girmiyordu: ikinci ölçüm koşusu yeni bütçeler yerine eskileriyle çalıştı ve atıldı. `docker-compose.dev.yml` artık `watchfiles` ile süreci baştan başlatıyor. Prod'u etkilemiyor.
- **Temizlik:** Ölçüm taramaları (69 kayıt) veritabanından silindi. Ekran görüntüsü dosyalarını mevcut orphan süpürücüsü siliyor.

## 2026-11-26 — Prod hazırlığı: küçük sunucu profili (P11b) ve dağıtım

- **Sunucu:** Kullanıcının sunucusu Hetzner CX23 (2 vCPU paylaşımlı, 4 GB RAM, 40 GB disk). Faz 1 + Faz 2 bu sunucuda, LLM'siz açılacak; kullanıcı ölçüm beklemeden yayına çıkmayı seçti. LLM (P8) bu sunucuda mümkün değil: 7-8B model tek başına ~5 GB RAM ister.
- **`docker-compose.small.yml`:**
  - Servis başına bellek/CPU limitleri: worker-deep 2 CPU / 2,5 GB + 1,5 GB swap, worker 1 CPU / 1,5 GB + 1 GB swap, diğerleri 96-384 MB.
  - Tarayıcıda tek sekme (`LC_DEEP_RENDER_CONCURRENCY=1`, kıyasta da 1). P11'deki 4 GB'lık tepe 3 sekmeyle ölçülmüştü.
  - APK tarafında jadx tek iş parçacığı / 1 GB heap, aynı anda en fazla 2 Faz 1 taraması.
  - Postgres ve Redis küçük bellek ayarlarıyla.
  - Zaman bütçeleri değişmedi: tarama yavaşlarsa kapsam daralır (`meta.render`), süre sınırı korunur.
- **Swap:** `deploy/setup-swap.sh` 4 GB swap dosyası açar, swappiness 10, kalıcı (fstab + sysctl). Taşmada OOM yerine yavaşlama.
- **Duman testi** (bu bilgisayarda, prod compose + küçük profil, Caddy üzerinden):
  - Hızlı tarama + derin tarama (nextjs.org): Faz 2 3,9 dk (büyük profilde 2,4 dk).
  - Başarısız modül yok. worker-deep bellek tepe 1,8 GB, swap kullanımı 0, OOM 0.
  - Sınırlama sadece worker-deep container'ında taklit edildi; gerçek sunucuda 2 vCPU tüm servislerce paylaşılacağı için daha yavaş olabilir.
  - 8 sitelik ölçüm yapılmadı (kullanıcı kararı). İlk günlerde `free -h`, `docker stats` ve `dmesg | grep -i oom` ile izlenmeli (README → Dağıtım).
- **Prod sertleştirmesi:**
  - Tüm servislerde log rotasyonu (json-file, 3 × 10 MB).
  - Rapordaki iletişim linki (`NEXT_PUBLIC_CONTACT_URL`) web imajına derleme argümanı olarak gömülüyor. Önceden derlemede değiştirilemiyor ve yer tutucu adrese düşüyordu.
  - `deploy/check-env.sh` şunları kontrol eder:
    - `LC_ENV=prod`
    - alan adı
    - `LC_PUBLIC_BASE_URL`
    - Postgres şifresi (varsayılan/kısa olmamalı ve `LC_DATABASE_URL` ile tutarlı olmalı)
    - IP hash tuzu
    - bot User-Agent adresi
    - iletişim adresi
    - küçük sunucuda swap

    Yer tutucu kalmışsa dağıtımı durdurur. Yerel `docker compose up` varsayılanlarla çalışmaya devam eder (AGENTS.md §16 M0).
- **Ölçüm aracı:** container'ın swap tepe değerini de (`memory.swap.current`) raporluyor.

## 2026-11-28 — PRE_PHASE3 / R: güvenlik

- **R1, Google API anahtarı:**
  - Kodda yalnızca CrUX kullanılıyor.
  - API açılışında anahtar varsa CrUX'a tek bir deneme isteği atılıyor. Sonuç `/api/health` → `crux` alanında görünüyor: `ok | unauthorized | quota | error | disabled | pending`.
  - Açılışı bekletmiyor (arka plan görevi).
  - Anahtar sadece `X-Goog-Api-Key` başlığında gidiyor. Ne URL'de ne logda ne yanıtta yer alıyor; bunu test doğruluyor.
  - Google geçersiz anahtara 400, kısıta takılan anahtara 403 döndürüyor. İkisi de `unauthorized` sayılıyor, çünkü yapılacak iş aynı: anahtarı ya da kısıtını düzeltmek.
  - Deneme isteği CrUX'ta her zaman verisi olan `https://www.google.com` origin'i için atılıyor. Kullanıcıya ait hiçbir adres gönderilmiyor.
  - Panel adımları (eski anahtarı silme, API + IP kısıtı, bütçe uyarısı): `docs/ops.md`. Bu kısım Burakhan'da.
- **R2, sızıntı taraması:**
  - gitleaks v8.30.1 ile tüm git geçmişi tarandı (34 commit, ~3,6 MB): **hiç bulgu yok**.
  - `.env` hiçbir commit'te yok.
  - Açıkta görülen Google anahtarı repoya değil, bir komut çıktısına (bu çalışma oturumunun kaydına) düşmüştü. Geçmiş yeniden yazımı gerekmiyor; anahtarın iptali R1'de.
  - CI'a `secrets` işi eklendi: her push'ta yalnızca yeni commit'ler (`before..after`), PR'larda PR aralığı taranıyor. Yeni dalda yalnızca son commit taranıyor. Sürüm sabit, değerler maskeli (`--redact`).
  - İş yerelde sahte bir AWS anahtarıyla denendi: yeni commit'i yakaladı (çıkış 1), temiz aralıkta geçti.
  - `scripts/scan_logs_for_secrets.sh` sunucuda bir kez çalıştırılacak. Docker loglarında (döndürülmüş ve sıkıştırılmış eski dosyalar dahil) ve `/var/log` altında iki şey arıyor: `.env`'deki gizli değerlerin kendisi ve bilinen secret biçimleri. Değeri asla yazdırmıyor. Temiz ve kirli örnek loglarla denendi.
- **R3, bot sayfası ve engelleme listesi:**
  - Bot sayfasındaki "site sahibinin başlattığı tarama" ifadesi "bir kullanıcının doğrudan o site için başlattığı tarama" oldu, çünkü Faz 1/2'de sahiplik doğrulaması yok.
  - Aynı sayfada robots.txt'e neden bakılmadığı (yalnızca herkese açık sayfalar, sınırlı istek, yazma yok) ve engelleme talebinin nasıl yapılacağı yazıldı.
  - `LC_BLOCKED_ORIGINS`: virgülle ayrılmış alan adları, alt alan adları dahil. Etiket sınırına dikkat ediliyor: `notexample.org` engellenmez.
  - Kontrol `UrlGuard.resolve` içinde, yani DNS'ten önce her bağlantıda uygulanıyor:
    - API ön kontrolü: 403 `origin_blocked`
    - hızlı taramadaki yönlendirmeler
    - derin taramadaki tarayıcı proxy'si (`Reason.ORIGIN_BLOCKED`)
    - rakip girişi
    - Faz 1'den sonra eklenen engel için derin tarama başlatma
  - Testler: eşleşme kuralları, env ayrıştırma, DNS'e gitmeme, API, yönlendirme, proxy, rakip ve derin tarama.

## 2026-11-28 — PRE_PHASE3 / A: kendi sitemiz

- **A1, iki aşamalı tarama:** Ana sayfada hızlı ve derin tarama yan yana iki kart, altında Faz 3 için tek cümle. Bekleme listesi ve e-posta toplama yok. Eski "Neleri kontrol ediyoruz?" listesi hızlı tarama kartının içine girdi.
  - Süre: spec "~5-15 dk" diyordu; ölçüme göre "~3-10 dk" yazıldı. P11'de p50 2,4 dk ve p90 7,3 dk ölçüldü; CX23'te daha yavaş, büyük sitelerde 10 dakikaya yaklaşabiliyor.
- **A2, örnek rapor:**
  - Sayfa `/tr/ornek-rapor` ve `/en/sample-report`. İki dilde de iki adres çalışıyor; canonical her zaman dilin kendi adresini gösteriyor.
  - Rapor bileşenleri "örnek kip"te çalışıyor (`lib/reportMode.tsx`): paylaş, yeniden tara ve derin tarama başlat düğmeleri ile silinme tarihi gizli. Ekran görüntüleri API yerine `public/sample-report/` altından geliyor.
  - Veri `content/sample-report/data.json` dosyasından statik import ile okunuyor; standalone derlemeye giriyor ve 7 günlük silmeye tabi değil. Veri yoksa sayfa 404 veriyor ve ana sayfadaki "Örnek raporu gör" linki görünmüyor.
  - Demo site: `deploy/demo-site`, "Pusula Notlar (demo)". Caddy `DEMO_DOMAIN` adresinden sunuyor; güvenlik header'ı bilerek yok. Kasıtlı hatalar ve sahte anahtarlar README'de listeli.
  - Sahte anahtarlar, GitHub push korumasının yüksek güvenle tanıdığı biçimlerden (AWS, Stripe live, Google, Groq…) bilerek kaçınıyor: OpenAI benzeri `sk-proj-` (işaretçisiz) ve Supabase JWT. Kendi kurallarımızın bunları critical yakaladığı doğrulandı.
  - `.gitleaks.toml` yalnızca `deploy/demo-site/` yolunu istisna tutuyor; CI'daki git kipinde denendi. Demo `.env`'si `.gitignore`'da açık istisna olarak izleniyor.
  - Veri `scripts/export_sample_report.py` ile canlı taramadan üretiliyor. Kıyastaki gerçek örnek ve rakip sitelerin ekran görüntüleri alınmıyor: örnek rapor kalıcı ve herkese açık bir sayfa, normal raporlar ise 7 günde siliniyor.
- **A3, paylaşım ve meta:**
  - `lib/seo.ts` her sayfaya canonical, hreflang (tr, en, x-default=tr), Open Graph ve `twitter:card=summary_large_image` veriyor. Mutlak adresler için layout'ta `metadataBase` = `NEXT_PUBLIC_SITE_URL`; compose bunu `LC_PUBLIC_BASE_URL`'den derleme argümanı olarak geçiriyor.
  - Paylaşım görselleri 1200×630 PNG, TR ve EN ayrı (`public/og/`). `apps/web/scripts/og/generate.py` mesajlardaki başlıklardan Chromium ile üretiyor.
  - "Nasıl çalışır" adımlarında numara CSS `::before` ile çiziliyor, yani DOM metninde yok. Ekran okuyucu "Adım 2: 1-2 dakika" duyuyor; dış araçlar artık "21-2 dakika" okumuyor.
  - `apps/web/scripts/seo/check.py` derlenmiş siteye karşı her sayfa ve dil için şunları doğruluyor: `<html lang>`, tekrarsız başlık/açıklama, canonical, hreflang, og/twitter etiketleri, görselin 200 dönüp 1200×630 olması, adım metni. Yerel prod derlemesinde 0 hata.
  - Boş `<meta name="next-size-adjust" content="">` Next.js'in kendi `next/font` çıktısı; dokunulmadı.
- **A4, yasal sayfalar:**
  - Tek kaynak `apps/web/content/legal.json`. Veri sorumlusu (şahıs) Burakhan Gültoplar, Yunusemre/Manisa. Sunucu Hetzner Online GmbH, Almanya. Güncelleme tarihi ve aktarım dayanağı da bu dosyada. YAML yerine JSON seçildi: yeni bağımlılık gerekmiyor.
  - Aktarım dayanağı kullanıcı kararıyla "KVKK m.9 standart sözleşme". Sözleşmenin imzalanıp Kurul'a bildirilmesi Burakhan'da; yapılmadan bu ifade doğru değil.
  - Kişisel e-posta sitede ve repoda yer almıyor. KVKK başvuruları da tek iletişim adresine yönlendiriliyor.
  - `scripts/check-legal.mjs` prebuild'de çalışıyor. Boş alan, köşeli parantezli yer tutucu, TODO/XXX/lorem ve `.example` adresleri derlemeyi durduruyor. Prod derlemesinde (`NEXT_PUBLIC_SITE_URL` https ile başlıyorsa) iletişim e-postası da zorunlu. Yerel ve dev derlemeler e-postasız da geçiyor (`docker compose up` bozulmasın diye).
  - Gizlilik sayfasına eklenenler: veri sorumlusu, KVKK m.11 hakları ve başvuru yolu (30 gün, ücretsiz), sunucu konumu ve aktarım, CrUX'a yalnızca adres gönderildiği.
  - Yeni `/terms` sayfası: kapsam, sadece sahip olunan/izinli siteler, kötüye kullanım, raporların tavsiye niteliği, sorumluluk sınırı, değişiklikler, uygulanacak hukuk.
  - Footer: Gizlilik, Kullanım şartları, Bot, İletişim.
  - Metinler taslak: hukukçu kontrolünden geçmeden Faz 3'te ödeme açılmayacak (`legal.json` → `_note`).
- **A5, iletişim e-postası:**
  - Tek değer `NEXT_PUBLIC_CONTACT_EMAIL`; eski `NEXT_PUBLIC_CONTACT_URL` kaldırıldı, `check-env.sh` eskisini görürse uyarıyor.
  - Kullanıcı alan adı e-postası yerine `launchcheckdestek@gmail.com` adresini seçti. Spec'in DMARC/SPF maddesi bu yüzden açık kalıyor; alan adı e-postasına geçmek tek satırlık bir değişiklik.
  - Test: web kaynağında `.example` dışında sabit e-posta adresi yok.
- **A6, kendi sitemizi tarama:** `scripts/self_scan.py` yalnızca standart kütüphane kullanıyor, sunucuda da çalışıyor. API üzerinden hızlı ve derin taramayı başlatıyor; rapor linkini ve önem bazında sayıları yazıyor, yanlış alarmları saymıyor. Critical/high bulgu varsa çıkış kodu 1. Canlı tarama ve sonuçlar dağıtımdan sonra `docs/self-scan.md`'de olacak.

## 2026-11-28 — PRE_PHASE3 / B, C, D: operasyon, söz verilen test, belge düzeni

- **B1, izleme ve uyarı:** Üç katman var, hepsinin uyarısı Telegram'a gidiyor. Kurulum adımları `docs/ops.md` → İzleme.
  - **Dışarıdan erişilebilirlik:** UptimeRobot (ücretsiz, 5 dk). `/api/health`'e anahtar kelime kontrolüyle bakıyor: `"status":"ok"` yoksa uyarı.
  - **Cron heartbeat:** Healthchecks.io (ücretsiz). Ping gelmezse uyarı.
  - **Sunucu içi:** `scripts/healthwatch.sh`, cron ile 5 dakikada bir.
  - **`/api/health` yeni alanları:** `db`, `redis`, `queues.{scan,deep}.{worker,waiting}`, `last_success.{quick,deep}`, `crux`. Kişisel veri ve taranan site adı yok (test).
    - db veya redis yoksa yanıt 503 ve `down`.
    - Bir worker yoksa yanıt 200 ve `degraded`. 200 seçildi, çünkü Docker healthcheck API'yi worker yüzünden "sağlıksız" saymasın; uptime servisi zaten anahtar kelimeyle yakalıyor.
    - Worker'ın ayakta olduğu arq'ın `<kuyruk>:health-check` anahtarından anlaşılıyor. Bunun için worker'ların `health_check_interval` değeri 3600 sn'den 60 sn'ye indirildi.
  - **Heartbeat:** 7 günlük silme ve referans kütüphanesi cron'ları başarıyla bitince ping atıyor; yedek betiği de aynısını yapıyor.
    - Ping adresi bir sır olduğu için asla loglanmıyor. Test bu sırada gerçek bir sızıntı yakaladı: httpx her isteğin URL'sini INFO seviyesinde logluyordu. Ping bu yüzden httpcore ile atılıyor.
    - Ping'in başarısız olması cron işini bozmuyor (test).
  - **healthwatch neleri kontrol ediyor:** disk doluluğu %80'in üstünde mi, yeni OOM olayı var mı (`/proc/vmstat oom_kill` sayacı), container durmuş, sağlıksız ya da yeniden başlamış mı (OOMKilled bilgisiyle), `/api/health` durumu.
    - Sorun ilk görüldüğünde uyarı, sürerse 6 saatte bir hatırlatma, düzelince "düzeldi".
    - Telegram token'ı `ps` çıktısında görünmesin diye curl'e stdin'den (`-K -`) veriliyor. Token yoksa yalnızca ekrana yazıyor.
    - Sahte docker ve `/proc/vmstat` ile dört adımlık senaryoda denendi: temiz, üç sorun, tekrar uyarı yok, düzeldi.
- **B2, yedek:**
  - `scripts/backup.sh` → `pg_dump -Fc | age -r <genel anahtar>`. Şifresiz döküm diske hiç yazılmıyor.
  - Yükleme R2'ye, `rclone/rclone:1.69` imajıyla; sunucuya ek kurulum gerekmiyor. Kimlik bilgileri komut satırında değil ortamda.
  - Saklama `LC_BACKUP_KEEP_DAYS`, en fazla 7 gün; kodda zorunlu. Asset'ler yedeğe girmiyor. Başarıda heartbeat ping atılıyor.
  - Gizli anahtar (age identity) sunucuda durmuyor; geri yükleme `scripts/restore.sh` ile anahtarın olduğu makinede yapılıyor.
  - **Deneme (yerel, Docker):** A veritabanında uygulamanın migration'ları (`0002`) çalıştırıldı ve 5 kayıt eklendi. Ardından:
    - Yedek alındı; şifreli olduğu doğrulandı (PGDMP imzası görünmüyor).
    - 8 günlük sahte eski yedek silindi.
    - Bomboş B veritabanına geri yükleme sonrası 5 kayıt ve `alembic_version=0002` geldi.
  - Faz 3'te kalıcı tutulması gereken veriler (ödeme kayıtları, sahiplik doğrulamaları) ayrı tablolara gelecek. O zaman saklama politikası tablo bazında yeniden yazılacak; 7 günlük üst sınır yalnızca bugünkü veriler için.
- **B3, kapasite:** `scripts/capacity_probe.py` yazıldı. Spec `.sh` diyordu; JSON ve CSV işi için yalnızca standart kütüphaneli Python seçildi.
  - Hızlı + derin tarama sırasında 5 sn'de bir tüm launch-check container'larının CPU/belleğini, sunucu swap'ini ve OOM sayacını CSV'ye yazıyor.
  - Sonunda özet basıyor: süre, tepe bellek/CPU, swap, OOM, başarısız modüller, render kapsamı.
  - Canlıda 3 sitelik ölçümü Burakhan çalıştıracak; tablo sonra eklenecek.
  - P8 için bellek tahmini: 7-8B bir model Q4 nicemlemeyle ~5 GB RAM ister; CX23'te toplam RAM 4 GB. **Mevcut sunucuda çalışmaz** (D3).
- **B4, canlı APK:** Kontrol listesi ve geçici dosya komutları `docs/ops.md`'de; taramayı Burakhan yapacak.
- **C1, rakip/örnek sitelerde güvenlik check'i yok (test):**
  - `test_competitors_never_get_security_checks`: kıyas modülünün çağırdığı her check kaydediliyor. Hepsi kullanıcının kendi sitesi bağlamında çalışıyor, hiçbiri SECURITY kategorisinde değil, hepsi `web.benchmark.*`.
  - `test_competitor_crawl_sends_only_visitor_requests` (tarayıcı): sahte rakip sunucu 14 hassas yolu (`/.env`, `/.git/config`, yedekler, swagger, `/admin`, source map…) tuzak olarak sunuyor ve gelen her isteği kaydediyor. Sonuç: tüm istekler GET, her yol bir sayfa ya da statik dosya, hassas yollardan hiçbiri istenmedi.
  - robots.txt tarafı mevcut `test_robots_disallow_all_sends_no_page_requests` ve `test_wordpress_robots_closes_pricing` ile zaten kapsanıyordu.
- **D1:** `faz1-ek-paket-1.md` → `docs/faz1-ek-paket-1.md`.
- **D2:** AGENTS §18'de 6/7, PHASE2 §16'da 7/9 madde kanıtıyla işaretlendi. Karşılanmayanlar PRE_PHASE3'e yazıldı: canlı APK → B4; persona check'i ve LLM injection → D3.
- **D3:** P8 (yerel LLM) **sunucu büyütülene kadar askıda**. CX23'ün 4 GB RAM'i modele yetmiyor; en az 16 GB ve tercihen ayrılmış vCPU gerekiyor (P11 notu ve B3).
- **D4:** APK için Faz 2'ye bu dosyada dokunulmadı.

## 2026-11-28 — PRE_PHASE3 / A2, A6: canlı örnek rapor ve ilk self-scan

- **A2:** demo.sonoyun.space canlı API'den tarandı (hızlı 36, derin 42; 3 critical, 7 high). Kasıtlı hataların hepsi yakalandı. `export_sample_report.py` ile TR/EN veri ve demo sitenin 21 ekran görüntüsü alındı.
  - Kıyas bölümündeki referans sitelerin (Linear, Framer, cal.com, Vercel, Notion) sadece adı ve adresi var; görüntüleri bilinçli olarak alınmadı.
  - Veride tam anahtar/JWT yok; gitleaks temiz.
  - `tests/legal.test.ts`'deki "sabit e-posta yok" testi `content/sample-report/` klasörünü atlıyor: oradaki adresler düzeltme prompt'larındaki örneklerdir.
- **A6:** İlk self-scan: hızlı 87, derin 85; 0 critical, 1 high. Ayrıntılı tablo `docs/self-scan.md`'de.
  - **Gerçek hata:** `[locale]` segmenti doğrulanmıyordu. Uzantılı yollar ara katmana uğramadığı için `/swagger-ui.html` 200 ve `lang="swagger-ui.html"` dönüyordu. Layout artık `hasLocale` ile kontrol ediyor ve geçersiz dilde 404 veriyor.
  - **Üç yanlış alarm, üç kural genelleştirildi** (testleriyle, `docs/checks.md` notlarıyla):
    - Yer tutucu: örnek işaretinden ("ör.", "e.g." …; `placeholders.example_markers`, TR/EN ayrı) sonra gelen örnek alan adı açıklamadır.
    - API dokümanı: istenen yolu sayfaya yansıtan "bulunamadı" sayfalarında yansıma çıkarılıp işaret aranır.
    - Form KVKK: `type/autocomplete="url"` alanı posta adresi değildir.
  - **Bilinçli kalanlar:** fiyat sayfası (Faz 3'le), CSP (nonce'lu CSP ayrı iş), yapılandırılmış veri. SPF/DMARC Burakhan'ın DNS işi (`docs/ops.md`).

## 2026-11-28 — Faz 3 Aşama 0: güvenli aktif test altyapısı (docs/PHASE3-ASAMA0.md)

Aşama 0 kodu ve §14 güvenlik test paketi tamam. Kayıtlı Faz 3 testi yok (`active/packs/` boş). Orkestratör atıl: hedefe yalnızca sahiplik DNS sorgusu gidiyor (testli, Postgres'te ve gerçek worker container'ında da denendi).

**Burakhan'ın kararları (2026-11-28)**
- **Doğrulama süresi:** Spec'teki `expires_at=+24s` yazım hatasıydı. `LC_PHASE3_VERIFY_TTL_H=24` (TXT'yi eklemek için süre) ve `LC_PHASE3_OWNERSHIP_TTL_H=168` (doğruladıktan sonra yeniden doğrulamadan tarama süresi) ayrı anahtarlar.
- **`consent_records.ip_hash` bilinçli bir istisna:**
  - AGENTS.md §6'daki "IP yazılmaz" ilkesi ücretsiz, anonim Faz 1/2 taramaları için.
  - Faz 3'te aktif güvenlik testi için yasal bir onay kaydı tutuluyor; bu kaydın ispat gücü olmalı. Onayı veren tarafı hiçbir şeye bağlamazsak, kötüye kullanımda "bu origin'e test iznini kim verdi" sorusu yanıtsız kalır.
  - Özet HMAC-SHA256 ile ve **sistem geneli sabit tuzla** (`LC_PHASE3_CONSENT_IP_SALT`, `.env`'de, repoda değil) üretiliyor. Ham IP hiçbir yerde saklanmıyor.
  - Aynı IP hep aynı özete düşer. Böylece onayı veren ile tarama isteğini atan korelasyonla eşleştirilebilir, ama değer tuz olmadan geri çözülemez.
  - Kayıt başına rastgele tuz kullanılsaydı eşleştirme yapılamaz ve ispat değeri kalmazdı.
  - Tuz Faz 1 rate-limit tuzundan ayrı olmalı (`check-env.sh` denetliyor). Tuz değişirse eski kayıtlarla eşleştirme kopar.
  - Onay metni KVKK aydınlatması açısından açık: "Kayıtla birlikte bağlantı bilginin (IP adresinin) geri çözülemeyen bir özeti tutulur."
  - **Aşama 3:** ödeme kimliği geldiğinde onay kaydı ona da bağlanacak; `ip_hash` ikincil kanıt olacak.
- **Bağımlılık:** Kod PRE_PHASE3 operasyon işleriyle paralel yazıldı. "Bitti" demek için izleme, R2 yedeği ve 3 sitelik kapasite ölçümü şart. Ölçüm, Aşama 1 bütçelerini (`PHASE3_RPS`, `MAX_REQUESTS`) gerçek sunucuya göre ayarlamak için gerekli.
- **Sunucu:** `worker-active` Faz 1/2 worker'larından bağımsız ayrı bir servis.
  - API imajını kullanıyor; tarayıcı yok. Varsayılan limit 512 MB; CX23'te 256 MB ve 0,5 CPU; `LC_PHASE3_MAX_CONCURRENT=1`. Duman testinde boşta 71 MiB kullandı.
  - Aşama 1'de yalnızca limitler büyütülür, mimari değişmez.
- **Bağımlılıklar sabitlendi:** `tldextract==5.4.0`, `dnspython==2.9.2`. tldextract Faz 2'deki yapılandırmayla kullanılıyor: `suffix_list_urls=()` (ağdan liste indirmez), `cache_dir=None` (salt okunur FS).
- **DNS ve SSRF:** TXT sorgusu bağlantı kurmaz. Yine de origin, doğrulama başlarken Faz 1'in SSRF kuralından geçer (iç IP'ye çözülen alan adı reddedilir). Her aktif istek de egress proxy'de yeniden çözülüp doğrulanan IP'ye bağlanır: sahipliği doğrulanmış bir alan adı sonradan iç IP'ye dönerse (rebinding) istek gitmez. Testli: `10.x`, `169.254.169.254`, `::1`.

**Uygularken verdiğim kararlar**
- **Sahiplik:**
  - TXT her zaman `_launchcheck.<kayıtlı-alan-adı>` adına yazılıyor. `api.siten.com` için de kayıt aynı ada ikinci bir TXT değeri olarak ekleniyor; her doğrulama yalnızca kendi origin'ini kapsama alıyor.
  - IP adresleri (`ownership_ip_not_supported`) ve ortak barındırma alan adları (x.vercel.app, x.lovable.app: `ownership_shared_hosting`; DNS kullanıcıya ait değil) reddediliyor.
  - Alan adının tamamı için "wildcard sahiplik" bu aşamada yok.
- **Kapsam kilidi üç katman:**
  1. İstemci, kontrolü gönderilecek `httpx.Request`'in kendi URL'si üzerinden yapıyor; böylece ayrıştırıcı farkı oluşmuyor. `user@host` içeren URL reddediliyor; yönlendirmeler takip edilmiyor.
  2. Egress proxy'ye opsiyonel `host_filter` eklendi. Faz 2 bunu vermiyor, davranışı değişmedi.
  3. Mutation guard kapsam dışı yazmayı plana bile almıyor.

  Ayrıca kapsam, doğrulanan origin'den farklıysa tarama başlamıyor.
- **Yazma yolu:**
  - `ActiveClient.request()` yalnızca GET/HEAD/OPTIONS kabul ediyor. Diğer metotlar için istemcinin bir kez verdiği `WritePermit` gerekiyor ve onu mutation guard alıyor; ikinci izin verilmiyor.
  - Guard yalnızca sentinel'li POST ile yeni kayıt oluşturuyor.
  - Telafinin kimliği oluşturma yanıtındaki bir JSON değeriyle **birebir** eşleşmeli. Silme isteği bu kimliği tam yol parçası, sorgu değeri (`eq.<id>`) ya da gövde değeri olarak göstermeli.
    - Test burada bir zayıflık yakaladı: alt dizi eşleşmesinde "1" kimliği sentinel'in içinde geçtiği için kabul ediliyordu. Düzeltildi.
  - Telafi kaydı (`pending`) istek gönderilmeden önce yazılıyor; yazılamazsa yazma yapılmıyor.
  - Temizlik istekleri iptal, bütçe ve sağlık engellerine takılmıyor. Kapsam, proxy ve denetim yine geçerli.
- **`consent_records.allow_mutations`:** Spec'te yoktu, eklendi. Yazma testlerine ayrı izin de onay kaydının parçası.
- **Onay akışı:**
  - Onay metni sürümü istekte gönderilebiliyor; eski sürüme verilen onay `consent_outdated` ile reddediliyor.
  - Metni göstermek için `GET /api/phase3/consent` eklendi.
  - Onay kaydı ORM'de ve Postgres tetikleyicisiyle değiştirilemez; Postgres 16'da denendi.
- **Hedef sağlığı:**
  - 429 da sıkıntı sayılıyor. Eşiğin yarısında hız yarıya iniyor ve zaten planlanmış sıradaki istek de erteleniyor (test bulgusu, düzeltildi). Eşikte tarama duruyor.
  - Proxy'nin kendi reddi hedefin sağlığına sayılmıyor.
- **Durma nedenleri:** Spec'tekilere `ownership_unconfirmed` (DNS yanıt vermedi; emin olunamadığı için durulur), `ownership_expired`, `too_many_errors` ve `timeout` eklendi.
  - İptal edilen tarama `done` ve `abort_reason` ile biter; o ana kadarki sonuç kısmi sonuçtur. Hata durumunda `failed` olur.
  - Kullanıcı iptali Redis'teki `lc:p3:abort:<id>` anahtarıyla iletiliyor. Kuyruktaki tarama doğrudan bitiyor; hedefe hiçbir istek gitmiyor.
- **Denetim:**
  - Kayıt yazılamazsa tarama duruyor (fail-closed). DNS sorguları da kaydediliyor (`DNS`, HTTP benzeri kodlar: 200/404/409/504).
  - Test bir sızıntı yakaladı: httpx her isteğin tam URL'sini INFO seviyesinde logluyordu. Faz 3 URL'leri anahtar taşıyabileceği için httpx logu WARNING'e çekildi.
- **Kanıt:** Gövdenin en fazla 300 karakteri saklanıyor. Secret desenleri, JWT, e-posta, telefon ve uzun token benzeri değerler maskeleniyor, hassas başlıklar da maskeleniyor. Sorgu değerlerinden yalnızca hassas adlılar ve token gibi görünenler maskeleniyor; `select=*` gibi değerler kalıyor ki kanıt tekrar üretilebilsin. Bizim `X-LaunchCheck-Scan` başlığımız maskelenmiyor.
- **Parmak izi:** Aynı origin'in en son tamamlanmış Faz 2 (yoksa Faz 1) taramasının meta verisinden geliyor; yoksa boş kalıyor.
- **Faz ayrımı:**
  - Faz 1/2 kayıt defteri `phase >= 3` olan check'i reddediyor; Faz 3'ün kendi kayıt defteri yalnızca `phase == 3` kabul ediyor.
  - AST testi: `active/` yalnızca egress proxy, DNS istemcisi ve olay akışını import ediyor; Faz 1/2 kodu da `active`'i import etmiyor.
- **Açma anahtarı:** `LC_PHASE3_ENABLED=false` varsayılan; kapalıyken `/api/phase3/*` 404 dönüyor ve health `worker-active`'i beklemiyor. `worker-active` compose'da `phase3` profilinde, yani `docker compose up` onu başlatmıyor.
- **Saklama:** `mutation_log` ve `active_audit` tarama ile birlikte siliniyor. Onay ve sahiplik kayıtları 7 günü geçtiğinde ve hiçbir tarama onları göstermediğinde siliniyor. Temizlenemeyen test kaydı olan bir tarama silinirken sayı uyarı olarak loglanıyor (tanımlayıcı olmadan). Takılı kalan Faz 3 taraması `failed` yapılıyor ve bekleyen telafi kayıtları yetim olarak gösteriliyor.

**Faz 3'ü prod'da açmadan önce (hiçbiri Aşama 0'ı bloklamaz)**
- Onay metni ve gizlilik sayfası hukukçu kontrolünden geçmeli. Gizlilik sayfasına Faz 3 onay kaydı ve IP özeti bölümü eklenecek; onay metni "Ayrıntılar gizlilik sayfasında" diyor.
- `LC_PHASE3_CONSENT_IP_SALT` üretilmeli.
- PRE_PHASE3 operasyon işleri (izleme, yedek, kapasite) bitmeli.

**Açık kararlar** (`PHASE3-ASAMA0.md` §17)
- Seviye B oturum menüsünde parola seçeneği olacak mı? (Aşama 2)
- Soft-launch yalnızca Seviye A ile mi yapılacak? (Aşama 1 sonu / Aşama 3)
- Faz 3 rapor saklama süresi 7 gün mü, ücretli olduğu için daha uzun mu? (Aşama 3) Buna bağlı bir soru daha: onay kaydı ispat için 7 günden uzun tutulmalı mı?
- Ödeme sağlayıcısı ve fatura akışı. (Aşama 3)

## 2026-11-29 — Faz 3 Aşama 1: düzeltmeler (docs/PHASE3-ASAMA1.md'yi EZER)

Burakhan'ın düzeltmeleri. Çelişkide bunlar geçerlidir; spec'in başına not düşüldü.

1. **Kapsam: sahipliği kanıtlanmış backend'ler katmanı.**
   - Aşama 0 kilidi aynen kalır. İstek ya doğrulanmış origin'e ya da sahipliği **ayrıca** kanıtlanmış bir backend host'una gider.
   - Vendor/opak backend'e (`abc.supabase.co`, `firestore.googleapis.com`, x.vercel.app fonksiyonları...) **okuma dahil** her test o backend için kanıt ister.
   - "Sitenin kodunda geçiyor" yetmez. Gerekçe: saldırgan kendi doğruladığı siteye kurbanın backend adresini ve anon key'ini koyabilir; okuma bile yetkisiz erişim ve veri sızıntısıdır.
   - **Supabase kanıtı:** Kullanıcı verdiğimiz token'ı döndüren bir fonksiyonu tek SQL ile oluşturur; biz onu GET ile (salt okunur) çağırırız. Fonksiyon oluşturmak DDL / servis rolü yetkisi ister; anon key'li saldırgan RLS açık olsa bile yapamaz.
   - **Firebase kanıtı:** Veri katmanından **bağımsız**, yalnızca proje sahibinin yapabildiği bir kanaldan alınır: Hosting'de token dosyası, Remote Config parametresi ya da deploy edilmiş Cloud Function. RTDB/Firestore'a token yazdırılmaz. Açık DB'yi test ediyoruz; saldırgan açık DB'ye yazıp sahte kanıt üretebilir, yani bu dairesel olur.
   - Kanıt tarama kurulumunda bir kez alınır; ortada ek onay sorulmaz.
   - Kanıtı olmayan backend'in testleri "atlandı — backend sahipliği kanıtlanmadı" olur. Kod: `ActiveCheck.requires_backend` → `SkipReason.BACKEND_OWNERSHIP_MISSING`, A1.1'de testli. Kanıt akışı A1.6 (Supabase) ve A1.7'de (Firebase) yazılacak.
2. **Supabase auth:**
   - `signup_open` artık hesap oluşturmuyor. Herkese açık `/auth/v1/settings` salt okunur: `disable_signup`, `mailer_autoconfirm`; `mutates=hayır`.
   - `weak_password` Aşama 1'den tamamen çıktı. Hesap oluşturur, yetim hesap ve e-posta geri sekmesi riski taşır.
3. **`supabase.rpc.unauth` yalnızca GET.** PostgREST yazabilen (VOLATILE) fonksiyonlara GET'i reddeder; salt okunurlar zaten yazamaz. Volatile RPC'ler raporda "güvenlik gereği test edilmedi" (`untested: volatile_rpc`) olarak görünür.
4. **`firebase.apikey.unrestricted`** yalnızca ücretsiz ve yan etkisiz bir Identity Toolkit çağrısı yapar (ör. getProjectConfig). Ücretli API (Maps) ve signup yok.
5. **Injection varsayılanı GET parametreleri.**
   - POST gövdesine injection ve NoSQL login atlatma (`{"$ne":null}`) yalnızca "uygulama API'sine yazma" onayıyla çalışır. Başarılı atlatma, birinin (çoğu zaman admin'in) hesabına girmek ve "yeni cihaz" bildirimi tetiklemek demektir.
   - Dönen oturum/token hiç kullanılmaz, saklanmaz.
   - Onay yoksa raporda `untested: post_injection` görünür.
6. **SMS OTP varsayılan olarak atlanır.**
   - Rate-limit e-posta OTP ile, `@test.invalid` adresiyle test edilir; bu adres hiçbir zaman teslim edilmez.
   - SMS yalnızca kanıtlanabilir biçimde yönlendirilemez bir numara kabul edilirse test edilir; emin değilsek atlanır (`untested: sms_otp`). Sahte numara gerçek birinin numarası olabilir.
7. **Anon key'in kaynağı bellek.** Tarama başında doğrulanmış siteden, kapsam içinden yeniden çekilir (`active/discovery.py`). DB'ye, loga ve kanıta yazılmaz; `repr`'de görünmez (testli: meta, bulgu, denetim ve keşif özetinde anahtar yok).
8. **Demo site gerçek açık barındırmaz.**
   - Sunucumuzdaki demo açıkları **taklit eder**: gerçek DB ya da gerçek komut yok, yanıtlar açık varmış gibi davranır. Herkese açık sunucuda gerçek açık, bize saldırı kapısı olur.
   - Gerçek açık/kapalı RLS ve Firebase kural senaryoları yalnızca bizim, değerli veri içermeyen, atılabilir test projelerimizde tutulur.
9. **Test kimliği üç parçalı:** `active.<paket>.<ad>`. Örnekler: `generic.inj.sql` → `active.generic.inj_sql`, `supabase.rls.read_open` → `active.supabase.rls_read_open`.

**Config:** `LC_PHASE3_WEAK_PASSWORD_*` yok. Backend kanıt anahtarları (token, Supabase fonksiyon adı, Firebase kanıt yolu) A1.6/A1.7'de kullanıldıkları yerde eklenecek; ölü ayar bırakılmıyor.

## 2026-11-29 — Faz 3 Aşama 1 / A1.1: orkestratör canlanıyor

- **Sonuç durumları** (`active/results.py`):
  - Durumlar: `safe`, `vulnerable`, `not_applicable`, `skipped`, `error`. "Tamamlanamadı" "güvenli" sayılmaz. Spec "üç durum" diyordu, listede dört durum vardı; beşinci olarak `error` eklendi, çünkü yarıda kalan test ne güvenli ne açıktır.
  - Seçim sırası: teknoloji yoksa önce "uygulanamaz", varsa ama onay ya da backend kanıtı eksikse "atlandı".
  - Testler çalışırken `NotApplicable(reason)` / `Skipped(reason)` bildirebilir ve `ctx.untested("volatile_rpc")` gibi "güvenlik gereği denenmedi" notu düşebilir.
  - Durdurulan taramada sırası gelmemiş testler `skipped: scan_stopped` olur.
- **Yazma onayı ikiye ayrıldı:**
  - `ActiveCheck.write_kind` ("baas" / "api"), `CreateSpec.kind`, guard'da `allowed_kinds`.
  - Onay kaydında `allow_baas_writes` ve `allow_api_writes` (migration 0004: yeniden adlandırma + yeni sütun; Faz 3 hiç açılmadığı için taşınacak veri yok; Postgres'te denendi, append-only tetikleyicisi korunuyor).
  - API'de `write_baas` (varsayılan `LC_PHASE3_WRITE_BAAS_DEFAULT=true`) ve `write_api` (varsayılan false).
- **Keşif:**
  - Kayıtlı test varsa, seviye eleğinden sonra tarama başında ana sayfa ve aynı origin script'leri kapsam içinden çekilir. Bundan sitenin kendi uçları, GraphQL ipuçları, Supabase (ref + anon/publishable key) ve Firebase yapılandırması çıkarılır.
  - Başka origin'deki script'ler istenmez. Atıl taramada (test yok) keşif de yok; hedefe yalnızca DNS gider (Aşama 0 testi korunuyor).
  - Faz 1'deki backend regex'leri `checks/shared/backends.py`'ye taşındı; Faz 3 collector'ları import etmesin diye (faz ayrımı testi).
- **Skor** (`active/scoring.py`):
  - Bulgu başına ceza `LC_PHASE3_SCORE_PENALTIES`: critical 40, high 20, medium 8, low 3. En az bir critical varsa skor ≤ 20 (`LC_PHASE3_SCORE_CRITICAL_CAP`).
  - Raporun başlığı sayıdır (`summary.findings`, `by_severity`).
  - Skor Faz 3 tarama satırının `score`'una yazılır; `category_scores` boş kalır. Faz 1/2 skoruna dokunulmaz (testli).
- **escalation:**
  - `FindingText.escalation`. Eksik-metin testi `active.*` check'lerinde `escalation`'ı zorunlu tutuyor; eksikse yakalandığı ayrıca testli.
  - Durum, neden ve "test edilmedi" metinleri TR/EN (`phase3_status`, `phase3_reasons`, `phase3_untested`), tamlık testli.
- **API:** `GET /api/phase3/scans/{id}?lang=` artık `results`, `checks` (gruplar), `summary` ve önem sıralı `findings` (escalation dahil) döner.

## 2026-11-29 — Faz 3 Aşama 1 / A1.2: jenerik paket, yazmayan testler

- **10 test, `active/packs/generic/`:** `api_unauth_data`, `idor_unauth_object_read`, `paths_sensitive`, `dir_listing`, `graphql_introspection`, `cors_reflect_credentials`, `redirect_open`, `host_header_injection`, `verbose_errors`, `jwt_weaknesses`.
- **Yalnızca güvenli metotlar:** Hepsi GET/HEAD/OPTIONS kullanıyor; testlerde her isteğin metodu kontrol ediliyor. AST testi, paket kodunun istemcinin yazma kapısına (`write`, izin) dokunmadığını doğruluyor.
- **Kanıt asgari:** Alan **adları**, kayıt sayısı (üst sınır 100), yol. Değerler kanıta girmiyor (testli). IDOR'da yalnızca **bir** komşu kayıt okunuyor.
- **Hassas alan kuralı:**
  - Güçlü alanlar (parola, token, T.C. kimlik, IBAN, kart, sağlık) tek başına yetiyor; zayıflar (e-posta, telefon, adres, rol) en az iki farklı alan birlikteyse sayılıyor. Böylece yazar e-postası içeren herkese açık bir blog API'si tek başına bulgu üretmiyor (yanlış-pozitif testi).
  - Listeler `keywords/{tr,en}.yaml`'da (`phase3.sensitive_fields[_strong]`).
- **Sahte adresler `.invalid` (RFC 2606):** Hiçbir zaman çözülmüyor, yönlendirme takip edilmiyor. Bu testler SSRF kanaryasına ihtiyaç duymuyor; kanarya yalnızca sunucunun dışarıya istek attığını kanıtlamak için (A1.3).
- **Verimlilik:**
  - Açık yönlendirme ilk yazımda 6 yol × 15 parametre × 2 değer = 180 istek atıyordu; 2 istek/sn'de bu tek test için 90 sn demek. Artık yol başına tüm parametreler tek istekte gidiyor; temiz sitede 12 istek (testli).
  - Paketin temiz bir sitede toplam isteği yaklaşık 150; varsayılan 2 istek/sn ile yaklaşık 75 sn.
- **Testler:** Her check için en az 3 farklı yapıda pozitif ve en az 2 yanlış-pozitif senaryosu var; yapılar Express, Next.js, Laravel, Django, PHP, Spring, Apache, nginx, S3, Apollo, Hasura (63 test). Notlar `docs/checks.md`'de.
- **İşaret edilmesi gereken sınırlar:**
  - GraphQL introspection yalnızca GET ile deneniyor; sadece POST kabul eden uç raporda `untested: graphql_post` olarak görünüyor.
  - JWT testi yalnızca ziyaretçiye verilen token'lara bakıyor; giriş sonrası token'lar Seviye B'de test edilecek.

## 2026-11-29 — Faz 3 Aşama 1 / A1.3: SSRF kanaryası

- **Dinleyici** (`launchcheck/canary/app.py`): Bilerek en küçük hâliyle bir ASGI uygulaması.
  - API imajıyla ayrı `canary` servisi olarak çalışıyor (`phase3` profili, 128 MB, salt okunur FS).
  - Caddy'de `http://*.{$CANARY_DOMAIN}` bloğu var: yalnızca HTTP, ana uygulamadan ayrı origin ve port.
  - Yalnızca `<scan_uuid>-<12 hex>.<alan>` biçimindeki adların isabetini kaydediyor: kaynak IP, metot, 120 karaktere kısaltılmış yol, zaman. Gövde ve başlıklar saklanmıyor.
  - Her isteğe aynı `200 ok` yanıtını veriyor; Redis hatasında da aynı yanıt. Hedef sunucu bir şey öğrenemiyor.
  - **Dışarıya istek atmıyor:** AST testiyle doğrulanıyor (HTTP istemcisi ya da socket import etmiyor).
  - Hız sınırı: dakikada `LC_PHASE3_CANARY_RATE_PER_MIN` (300) kayıt; ad başına en fazla 20 isabet.
  - Kayıtlar Redis'te 7 gün TTL ile tutuluyor; tarama verisiyle aynı saklama süresi.
  - Gerçek uvicorn ve Redis ile denendi: `--proxy-headers` ile kaynak IP doğru okunuyor.
- **Kaynak IP:** Kaydedilen IP, adresi çeken **hedef sunucunun** IP'si; ziyaretçi ya da kişi değil. Spec'in istediği kanıt bu. Caddy'nin kendi erişim logunda IP yine silinmeye devam ediyor.
- **`active.generic.ssrf`:**
  - Yol başına **tek** GET atılıyor. URL kabul eden 21 yaygın parametrenin hepsine aynı kanarya adının farklı alt yolları veriliyor (`/p0`, `/p1`...); isabet yolu parametreyi belirliyor. Temiz sitede en fazla yaklaşık 20 istek.
  - Next.js `/_next/image` için zorunlu `w` ve `q` parametreleri ekleniyor.
  - Sonra `LC_PHASE3_CANARY_WAIT_S` (10 sn) boyunca saniyede bir isabete bakılıyor. Beklerken iptal ediliyor (testli).
  - Kanaryaya biz hiçbir zaman istek atmıyoruz (testli). Başka taramanın etiketine düşen isabet sayılmıyor (testli).
  - Kanarya yapılandırılmamışsa (alan adı ya da Redis yok) test `skipped: canary_not_configured` oluyor; "güvenli" sayılmıyor.
  - İç adreslere (metadata vb.) **asla** yönlendirilmiyor. "Dışarıyı çeken içeriyi de çeker" çevirisi `escalation` metninde.
- **Testler:** Next.js görsel optimizasyonu, Express link önizleme ve keşfedilmiş PHP içe aktarma ucu için pozitif senaryolar var. Yanlış pozitif senaryoları: adresi sayfaya yazıp çekmeyen sunucu, hiç çekmeyen sunucu, başka taramanın isabeti.
- **Gelecek (spec §19):** DNS düzeyi kanarya (HTTP çıkışı kapalı ama DNS çözen sunucular) ve HTTPS wildcard sertifika (DNS-01). `checks.md`'ye yazıldı.
- **Burakhan:** DNS'e `*.oob` A kaydı ekleyecek (`docs/ops.md`). Kod ve testler kayıt olmadan tamam; kayıt canlı doğrulama (A1.10) için gerekli.

## 2026-11-29 — Faz 3 Aşama 1 / A1.4: injection paketi

- **Testler:** `active.generic.inj_sql`, `inj_nosql`, `inj_command`, `inj_ssti`. Hepsi critical, hepsi yalnızca GET.
- **Hedefler:**
  - Keşif artık koddaki uç adreslerinin sorgu parametresi ADLARINI da topluyor (`Discovery.params`).
  - Önce bu parametreler kullanılıyor; yoksa yaygın adlar (`id`, `q`) ve ana sayfadaki `q`.
  - En fazla `LC_PHASE3_INJECTION_MAX_TARGETS` (8) çift. Taban yanıtı 5xx olanlar eleniyor.
  - Hedefler dört test arasında paylaşılıyor, taban istekleri tekrar atılmıyor.
- **Zararsızlık, koda gömülü ve testli:**
  - Payload'larda yalnızca koşul (`AND 7=7/7=8`), gecikme (`SLEEP`, `pg_sleep`, `WAITFOR`, `sleep`) ve aritmetik var. Her payload'da ve testlerde giden her isteğin sorgusunda `FORBIDDEN_TOKENS` (`union`, `insert`, `update`, `delete`, `drop`, `from`, `into`, `rm`, `cat`) ve tablo adı benzeri kelimelerin olmadığı doğrulanıyor.
  - Gerçek satır okunmuyor.
- **SQL'de "zararsız metadata"** (spec §9) = veritabanının **türü**. Yerleşik ifadeler doğru/yanlış olarak deneniyor: `version() LIKE 'PostgreSQL%'`, `@@version_comment`, `@@SERVERNAME`, `sqlite_version()`; en fazla 4 istek.
  - Sürümü, veritabanı adını ya da kullanıcıyı kör yöntemle çıkarmak karakter karakter yüzlerce istek ister; hedefi yorar, "asgari prob" ilkesine de aykırı. Yapılmıyor.
  - "Okuyabiliyoruz" kanıtı tür bilgisiyle sağlanıyor. `LC_PHASE3_INJECTION_READ_METADATA=false` ise bu adım da atlanıyor.
- **Zaman temelli doğrulama:**
  - Gecikme ≥ taban + %80 × `LC_PHASE3_INJECTION_SLEEP_S` (3 sn) olmalı.
  - İki kez görülmeli ve gecikmesiz kontrol (`SLEEP(0)`) hızlı dönmeli. Her yanıtı yavaş olan sunucu yanlış pozitif üretmiyor (testli).
- **POST gövdesi ve login atlatma:**
  - Bu sürümde **hiç** denenmiyor. Her injection sonucunda `untested: post_injection` görünüyor.
  - Düzeltme 5 bunlara "uygulama API'sine yazma onayıyla" izin veriyor. Ama mevcut mutation guard yalnızca sentinel'li **oluşturma** yazmalarına izin veriyor; injection POST'u bir "oluşturma" değil.
  - Bunu açmak guard'a yeni, ayrıca kısıtlı bir "API probu" yolu eklemeyi gerektiriyor; yazma onay modeliyle birlikte A1.8'de ele alınacak. Şimdilik en güvenli seçenek: denememek ve bunu raporda açıkça söylemek.
- **Yaklaşık istek sayısı** (temiz site, 8 hedef): SQL ~80, komut ~32, SSTI ~32, NoSQL ~16, taban 8 → ~170.
  - Jenerik paket (~150) ve SSRF (~20) ile birlikte ~340 istek ediyor; 2 istek/sn ile ~3 dk. Tarama başına 1500 istek bütçesinin içinde.
- **Testler** (23): Her test için 3 farklı yapı (Express+MySQL tırnaklı, PHP+Postgres sayısal, Laravel+MSSQL kör zaman; Mongo operatörü 3 uç; PHP/Python/Node komut ayırıcıları; Jinja2/FreeMarker/ERB). Yanlış pozitif senaryoları: arama sayfası yansıması, her şeyi yavaş sunucu, değişken içerikli sayfa, girdiyi olduğu gibi gösteren sayfa, sayfada doğal olarak 49 ve 56 geçmesi.

## 2026-11-29 — Faz 3 Aşama 1 / A1.5: rate-limit

- **Guard'a dar bir "kimlik denemesi probu" yolu eklendi** (`mutation/probe.py`, `MutationGuard.probe`).
  - Gerekçe: Login ve OTP uçları POST ister; istemci POST'u yalnızca guard üzerinden gönderiyor, `create` yolu ise kayıt oluşturmayan bu istekler için uygun değil.
  - Kurallar koda gömülü ve testli:
    - yalnızca POST ve kapsam içi;
    - gövde guard'ın ürettiği sahte kimliği (`nonexistent-<nonce>@test.invalid`, rastgele parola) taşımak **zorunda**;
    - sahte kimlik dışında bir e-posta ya da telefon numarasına benzeyen değer varsa istek **gönderilmez** (gerçek hesap kilitlenemez, gerçek kişiye e-posta/SMS gidemez);
    - amaç başına uç başına tavan guard'da: `auth_attempt` ≤ 20, `otp_request` ≤ 5;
    - kuru modda istek gitmez, plana yazılır.
  - Probun yazma onayı gerektirmemesi bilinçli: kayıt oluşturmuyor, kimlik sahte ve spec rate-limit testlerini `mutates=hayır` sayıyor.
- **Yanlış pozitif yakalandı:** Telefon kontrolü, sahte kullanıcı adındaki rastgele hex'in içindeki rakam dizisini telefon sandı. Kontrol artık sahte kimliğin tüm parçaları çıkarıldıktan sonra yapılıyor.
- **`ratelimit_login`:** Keşfedilen ve yaygın login uçlarından ilk "gerçek kimlik ucu" seçiliyor: sahte kimliğe JSON ya da 4xx dönen uç. SPA'nın HTML'i, 404/405 ve 5xx sayılmıyor. Sonra 20 deneme yapılıyor.
- **Durma koşulu:** 429, `RateLimit-*` / `Retry-After` başlığı ya da kilit/captcha mesajı görülünce **hemen** durulur ("sınır var", güvenli).
- **`ratelimit_otp_reset`:**
  - Yalnızca e-posta ile, 5 deneme.
  - SMS/telefon kalıbına uyan uçlar aday listesinde görünüyor ama **hiç çağrılmıyor** (testli) ve raporda `untested: sms_otp` olarak çıkıyor. Yalnızca SMS ucu varsa test "atlandı: güvenlik" oluyor.
  - Önem spec'teki gibi high. Kanıtta deneme penceresi (5) yazıyor; daha yüksek eşikli bir sınır varsa bu bilinemiyor ve eşik tüketilmiyor (spec §8).
- **Testler** (20): Prob kuralları; login için Express, Laravel ve Django REST yapıları; OTP için üç farklı uç. Yanlış pozitif senaryoları: 429, RateLimit başlığı, kilit mesajı, SPA sayfası. Ayrıca SMS ucuna sıfır istek gittiği ve her POST'un yalnızca `@test.invalid` taşıdığı doğrulanıyor.

## 2026-11-29 — Faz 3 Aşama 1 / A1.6: Supabase paketi + backend sahiplik kanıtı

- **Backend sahiplik kanıtı (düzeltme 1)** — `active/backends.py`, `backend_verifications` tablosu (migration 0005, Postgres'te denendi).
  - **API:** `POST /api/phase3/backends/start` (önce site doğrulanmış olmalı) → kullanıcıya tek SQL veriliyor:
    - `create or replace function public.launchcheck_verify() returns text language sql stable security invoker as $$ select '<token>'::text $$; grant execute ... to anon;`
    - Token yalnızca `[A-Za-z0-9_-]` içeriyor; SQL literali güvenli (testli). Fonksiyon veri okumuyor.
  - **Kontrol:** `POST /api/phase3/backends/check` fonksiyonu GET ile çağırıyor; SSRF korumalı taşıma, yönlendirmesiz, yanıtın en fazla 4 KB'ı okunuyor.
    - Anon/publishable anahtar istekte kullanıcıdan alınıyor (herkese açık bir değer; Supabase panelinde SQL'i çalıştırdığı sayfada duruyor). Yalnızca bu kontrolde bellekte kullanılıyor; saklanmıyor, loglanmıyor.
    - API sürecinde siteyi yeniden keşfetmek (proxy, bütçe, denetim) bu adım için ağır.
  - **Kapsam:** Tarama oluşturulurken site doğrulamasına bağlı, geçerli backend kanıtları kapsama ve onay kaydının kapsamına ekleniyor (`options.backends`).
  - **Tarama başı:**
    - Kapsam yalnızca site + onay anındaki backend'ler olabilir; başka bir origin varsa tarama `ownership_revoked` ile duruyor (testli).
    - Kanıtı o an artık geçerli olmayan backend kapsamdan **çıkarılıyor**; ona istek hiç gidemez.
    - Keşiften sonra kanıt, bellekteki anahtarla **yeniden** kontrol ediliyor. Tutmazsa vendor testleri `skipped` oluyor; nedenler ayrı ayrı: `backend_ownership_missing` (kanıt yok), `backend_proof_failed` (fonksiyon kaldırılmış/değişmiş), `backend_key_not_found` (sitede anahtar yok).
- **Testin yakaladığı gerçek bir hata:**
  - Kapsamda artık iki origin vardı. Keşif ve jenerik paketin `root()`'u "kapsamdaki ilk origin"i site sayıyordu; sıralamada `https://abc….supabase.co` siteden önce geldiği için site istekleri Supabase'e gidecekti.
  - `ActiveContext.site_origin` eklendi; orkestratör doğrulanmış site origin'ini veriyor (regresyon testi var).
- **Testler:** `rls_read_open`, `column_exposure`, `rpc_unauth`, `storage_listable`, `storage_public_bucket`, `auth_signup_open`, `rls_write_open`. Ayrıntılı "yakalar / kaçırabilir" notları `checks.md`'de.
- **Spec'ten bilinçli sapmalar:**
  - **`storage.listable`:** Supabase'te nesne listeleme POST. Bu yüzden "bucket listesi açık" olarak uygulandı; nesne listeleme `untested: storage_list_post`.
  - **`storage.public_bucket`:** Bucket'ların çoğunun (avatar, logo) herkese açık olması tasarım gereği. Yalnızca adı hassas içerik çağrıştıranlar bulgu oluyor; yoksa her Lovable sitesi yanlış pozitif verirdi.
  - **`rls.read_open`:** Herkese açık katalog tabloları (ürünler, yazılar) bulgu değil. Bulgu yalnızca hassas adlı tablolar ya da hassas alan taşıyan satırlar için.
  - **`rls.write_open`:**
    - Yalnızca şeması anon'a açık projelerde ve birincil anahtarı varsayılanlı, zorunlu sütunları metin olan tablolarda deneniyor. Değer uydurmak veri kirletir; birincil anahtarı biz üretemeyiz.
    - İletişim/bülten tablolarına dokunulmuyor: herkesin yazabilmesi orada tasarım gereği ve silme izni olmadığı için yetim satır bırakırdı.
    - Ekleme var ama silme yoksa (insert-only) bulgu yine critical; yetim satır, tam tanımlayıcısıyla raporda.
  - **`auth.signup_open`:** Bulgu ancak kayıt açık **ve** e-posta onayı kapalıysa. Yalnızca "kayıt açık" tüketici uygulamalarında normal.
- **Kelime listeleri:** Hassas ve "başvuru" tablo adları TR/EN olarak `keywords/{tr,en}.yaml`'da (`phase3.sensitive_tables`, `phase3.submission_tables`).

## 2026-11-29 — Faz 3 Aşama 1 / A1.7: Firebase paketi + yol önekli kapsam

- **Kapsam yol önekiyle genişledi** (`Scope.paths`):
  - Firebase API'leri ortak host'larda (`firestore.googleapis.com`). Kapsam girdisi artık "origin + yol öneki" de olabiliyor.
  - Önek her zaman "/" ile bitiyor: `/projects/abc/` öneki `/projects/abc-kurban/`'ı kapsamıyor.
  - `..`, `%2e`, `%2f`, `%5c` ve ters bölü içeren yollar reddediliyor (testli). İstemci kontrolü, gönderilecek isteğin **ham** yolu üzerinden yapıyor.
  - Proxy CONNECT'te yolu göremediği için host düzeyinde kalıyor; bu ikinci katmanın bilinen sınırı.
  - Firebase Storage nesne adlarında `%2F` kodlaması gerekir; bu yüzden tekil nesne indirme bu kapsamla yapılamıyor. Aşama 1'de yalnızca listeleme var, buna gerek yok.
- **Firebase sahiplik kanıtı (düzeltme 1):**
  - Kanıt kanalı Firebase Hosting: `https://<proje>.web.app` (yoksa `firebaseapp.com`) `/.well-known/launchcheck-verify.txt`, içeriği tam olarak token. SPA yönlendirmesinin her yola döndürdüğü `index.html` kanıt sayılmıyor (testli).
  - Remote Config ve Cloud Function kanalları eklenmedi; Hosting, kullanıcı için en kısa yol (tek dosya, tek deploy). Hosting kullanmayan proje kanıt için minimal bir Hosting deploy'u yapmalı.
  - API: `POST /backends/start` firebase için `proof_url` ve `proof_value` döndürüyor. Tarama başında kanıt yeniden okunuyor.
- **Kapsam proje kimliğine bağlı ve deterministik** (`backend_scope`):
  - Hosting alan adları; RTDB `<id>-default-rtdb` (firebaseio.com, europe-west1, asia-southeast1) ve `<id>.firebaseio.com`.
  - Firestore `/v1/projects/<id>/`; Storage `/v0/b/<id>.appspot.com/` ve `/v0/b/<id>.firebasestorage.app/`; Identity Toolkit'te yalnızca `getProjectConfig`.
  - Yapılandırmadaki adı proje kimliğiyle başlamayan RTDB/bucket **hiç** denenmiyor (`untested: rtdb_other_instance`). Saldırgan kendi kanıtlı projesinin yanına kurbanın DB adresini koysa bile istek gitmiyor (testli).
  - Onay kaydının kapsamı da yol girdilerini içeriyor. Tarama başı bütünlük kontrolü origin'lere ek olarak yol girdilerini de karşılaştırıyor.
- **Testin yakaladığı hata:** Scope önekleri "/" ile normalize ediyordu, `backend_scope` ise Identity Toolkit önekini "/"sız veriyordu; bütünlük kontrolü taramayı durduruyordu. Önek kaynağında düzeltildi, karşılaştırma da normalize ediyor.
- **Testler** (6): `rtdb_read_unauth` (yalnızca `?shallow=true`: anahtar adları), `rtdb_write_unauth`, `firestore_read_unauth` (`pageSize=1`, alan adları), `firestore_write_unauth`, `storage_rules_open` (yalnızca sayı; dosya adları kişisel bilgi içerebilir), `apikey_unrestricted` (yalnızca ücretsiz, yan etkisiz `getProjectConfig`; yanıttaki proje kimliği eşleşmeli; düzeltme 4).
- **Yazma testleri yalnızca kendi açtığımız `launchcheck_tests` yoluna/koleksiyonuna yazıyor:**
  - Gerçek bir koleksiyona belge eklemek `onCreate` Cloud Function tetikleyicilerini (e-posta, ödeme) çalıştırabilir; bu geri alınamaz bir yan etki.
  - Bedeli: yalnızca belirli koleksiyonlara yazmaya izin veren kurallar kaçabilir (`checks.md`).
- **Guard'ın silme isteği kuralı genişletildi:** RTDB'nin `/<id>.json` biçimi ve Firestore'un tam kaynak adı (`.../documents/<kol>/<id>`, en az 3 eğik çizgi ve yol sonu eşleşmesi). Birebir eşleşme ilkesi korunuyor.
- **Testler** (40): Yol önekli kapsamdan kaçma denemeleri, Hosting kanıtı, sahte Firebase üzerinde 3 RTDB yapısı, Firestore ve Storage senaryoları. Başka projeye sıfır istek gittiği doğrulanıyor; API akışı ve tarama başı yeniden doğrulama da testli.

## 2026-11-29 — Faz 3 Aşama 1 / A1.8: yazma onay modeli + webhook + koşullu yazma testleri

- **Onay modeli (§10.2):**
  - `GET /api/phase3/consent` artık onay metniyle birlikte tek kurulum ekranının yazma seçeneklerini de döndürüyor: `write_baas` (varsayılan açık, "önerilen") ve `write_api` (varsayılan kapalı, "geri alınamaz yan etki riskini kabul ediyorum"). TR/EN, testli.
  - Varsayılanlar `LC_PHASE3_WRITE_*_DEFAULT`'tan geliyor. `POST /scans` aynı alanları alıyor (A1.1).
  - Tarama ortasında ek onay yok. Onaysız `mutates` test "atlandı — <tür> yazma onayı verilmedi" oluyor (A1.1'den beri).
- **Webhook (§10.3):**
  - Guard'a `webhook_unsigned` prob amacı eklendi. Gövde yalnızca `id/type/object/data` taşıyabiliyor, `type` `launchcheck.` ile başlamalı.
  - `paid`, `succeed`, `amount`, `status`, `invoice`, `checkout`, `subscription`, `plan`, `upgrade`... gibi tek bir kelime varsa istek **gönderilmiyor**. Sahte "ödeme başarılı" göndermek koda gömülü olarak imkânsız (testli).
  - Uç başına en fazla 2 deneme (`LC_PHASE3_WEBHOOK_ATTEMPTS`).
- **Koşullu yazma testleri** (`write_kind="api"`): `mass_assignment_unauth`, `upload_abuse`. Hesap, kayıt, ödeme, sipariş, e-posta, mesaj, bildirim, davet, iletişim ve admin uçlarına **hiç** yazılmıyor (testli: yalnızca yan etkisiz uca POST gitti).
  - **Upload:** Dosya betik içermiyor (yalnızca sentinel metinli `<p>`). Yol gezinme denenmiyor (`untested: upload_path_traversal`).
  - Silme isteğinin "oluşturulan kaydı gösteriyor" kuralı, yanıtın döndürdüğü tam dosya adresine de genişletildi (birebir eşleşme).
- **POST gövdesine injection (A1.4'ten ertelenen):** Aşama 1'de **uygulanmadı**. Gerekçe:
  - Gövde şeması bilinmeden genel POST injection düşük isabetli. Her deneme de, onay olsa bile, iş mantığını tetikleyebilir.
  - Düzeltme 5 bunu yalnızca **izin veriyor**, zorunlu tutmuyor. Raporda `untested: post_injection` görünmeye devam ediyor.
  - Seviye B'de (oturum, iki hesap) uçların gövde şeması gözlemlenebildiğinde yeniden değerlendirilecek.
- **Onay ekranının arayüzü:** API hazır; ekran A1.9'da (rapor) frontend ile birlikte gelecek.

## 2026-11-29 — Faz 3 Aşama 1 / A1.9: rapor ve kurulum arayüzü

- **Sayfalar:** `/[locale]/phase3` (kurulum) ve `/[locale]/phase3/report/[id]` (rapor). İkisi de `noindex`, site haritasında yok, ana sayfadan link verilmiyor.
  - Faz 3 kapalıyken (`LC_PHASE3_ENABLED=false`) API 404 dönüyor ve sayfalar "henüz açık değil" yazıyor. Ayrı bir frontend anahtarı yok: tek gerçek kaynak API.
- **Kurulum (§10.2, tek akış):**
  1. Site adresi → DNS TXT kaydı (kopyalanabilir ad/tür/değer) → kontrol.
  2. İsteğe bağlı backend kanıtı: Supabase (SQL + anon key ile kontrol) ya da Firebase (Hosting dosya adresi + değer). Atlanabilir.
  3. Onay ekranı: sürümlü metin, iki yazma seçeneği varsayılanlarıyla ve "onaylıyorum" kutusu.

  Tarama ortasında hiçbir şey sorulmuyor.
- **Rapor (§13):**
  - **Başlık:** "N sömürülebilir açık" (ICU çoğullaması TR/EN) ve sıfır olmayan önem dağılımı.
  - **Durum:** Durdurma/hata nedeni okunur metinle. Sürerken durdurma düğmesi; yoklama `ReportView` ile aynı kalıpta (iptalli `setTimeout` zinciri).
  - **Bulgu kartları:** Mevcut `FindingCard`'a "Neden zararsız değil" (escalation) bölümü eklendi; yalnızca Faz 3 bulgularında görünüyor.
  - **Gruplar:** "Tamamlanamayan / Atlanan / Uygulanamaz / Test edildi, güvenli" ayrı bölümler. Her satırda testin başlığı, nedeni ve "güvenlik gereği denenmedi" notları var. Açık bulunan testlerin notları (ör. POST injection) bulguların altında ayrıca listeleniyor.
  - **Seviye B köprüsü:** IDOR, yetki yükseltme ve paywall için giriş erişimi verilmediği, bunların test edilmediği yazıyor.
  - **"Ne yaptık?":** İstek sayısı, isteklerin gittiği adreslerin tam listesi (yol önekli girdiler dahil), oluşturulan/silinen test kaydı sayısı ve silinemeyen kayıtların tam tanımlayıcıları (sentinel, yer, kayıt kimliği).
- **API:** Rapor yanıtında her sonuç başlığını ve durum/neden/"denenmedi" metinlerini seçilen dilde taşıyor; frontend metin kopyası tutmuyor. Yeni alanlar: `target_label`, `mutations` (created/cleaned/failed), `abort_reason_text`.
- **Doğrulama:** Web lint, tip kontrolü ve testler (52) temiz, derleme başarılı. Rapor ve kurulum sayfaları sahte bir Faz 3 API'siyle gerçek tarayıcıda (Playwright) açılıp ekran görüntüsüyle kontrol edildi.
- **Henüz olmayan:** Canlı olay akışı (`/events`) raporda gösterilmiyor; sürerken yalnızca durum yazıyor. Tarama birkaç dakika sürdüğü için yeterli; A1.10 canlı doğrulamasında gerekirse eklenecek.

## 2026-11-30 — Faz 3 Aşama 1 / A1.10 (hazırlık): taklit demo site ve ön doğrulama

- **Burakhan'ın kararları:**
  - Doğrulama yerel stack'ten yapılacak. Faz 3 sunucuda yalnızca kapasite ölçümü süresince açılacak.
  - Demo site `vuln.sonoyun.space` ve `secure.sonoyun.space` adreslerinde olacak.
- **`deploy/vuln-site/app.py`:** Bağımlılıksız ASGI uygulaması. Tek servis, Host'a göre iki yüz (`vuln.` açıkları taklit eder, `secure.` doğru hâli).
  - Gerçek açık yok (düzeltme 8):
    - "SQL" metin eşleştirmesi, "komut" en fazla 5 sn'lik `asyncio.sleep`, "SSTI" yalnızca sayısal çarpma regex'i.
    - SSRF taklidi yalnızca bizim kanarya alan adımıza istek atıyor.
    - Bellek deposu sayı (200) ve süre (10 dk) sınırlı.
    - Yüklenen "dosyalar" yalnızca sentinel'li ve betiksiz; `default-src 'none'` CSP'siyle sunuluyor.
    - Bütün site `noindex`.
  - Compose `vulnlab` profili, salt okunur, 128 MB. `.env`'nin tamamı verilmiyor, yalnızca herkese açık `VULN_*` değerleri.
- **Ön doğrulama** (`tests/active/test_vulnlab.py`): Jenerik paketin tamamı iki yüze karşı süreç içinde çalışıyor. `vuln` yüzünde taklit edilen her açık bulunmalı, `secure` yüzünde sıfır bulgu olmalı ve yetim kayıt kalmamalı. Bu test **üç gerçek hata** yakaladı, üçü de düzeltildi:
  1. **Sahte yetim (mass assignment):** Bir eylem ucunun `200 {"ok":true}` yanıtı "kayıt oluşturuldu" sayılıyordu. Kimlik bulunamayınca da kullanıcıya olmayan bir kaydı silmesi söylenecekti. `CreateSpec.created` ölçütü eklendi: API yazmalarında oluşturma = 2xx **ve** yanıtta kaydın kimliği/adresi.
  2. **NoSQL yanlış pozitifi:** Bilinmeyen `q[$ne]` parametresini yok sayıp varsayılan listeyi döndüren arama ucu (çok yaygın) "operatör sorguyu değiştirdi" sayılıyordu. Artık operatörlü yanıt, "parametre hiç yokmuş gibi" bir kontrol isteğinden de büyük olmalı.
  3. **Mass assignment hedeflemesi:** İlk 3 uç arasında eylem uçları vardı, gerçek oluşturma ucuna sıra gelmiyordu. Keşif artık kodda POST ile çağrılan uçları (`axios.post`, `fetch(..., {method: "POST"})`) ayrıca topluyor; test önce onları deniyor.
- **Bilinen sınır:** Host başlığı testi Caddy arkasındaki demo sitede doğrulanamıyor. Caddy sahte Host'u yönlendiriyor ve `X-Forwarded-Host`'u eziyor; bu, doğru bir proxy davranışı. Birim testleri bu testi kapsamaya devam ediyor.
- **Test projeleri için dosyalar:** `supabase-setup.sql` (açık/kapalı RLS, stable/volatile RPC, public bucket; tüm satırlar sahte) ve Firebase `open/`, `locked/` kural setleri. Firebase kuralları proje geneli olduğu için açık ve kapalı senaryolar iki turda.

## 2026-11-30 — Faz 3 Aşama 1 / A1.10: canlı tur 1 (vuln yüzü, açık kurallar)

Yerel stack'ten `vuln.sonoyun.space` hedeflendi. Site sahipliği (DNS TXT), Supabase kanıtı (`launchcheck_verify` GET) ve Firebase kanıtı (Hosting dosyası) gerçek ortamda doğrulandı. İlk deneme **canlı ortama özgü iki hata** buldu:

1. **NUL baytı taramayı durdurdu.** `%00` içeren bir yük, `url_template`'te `parse_qsl` ile gerçek NUL'a decode edildi. Postgres `text` NUL'u, `jsonb` ise ` `'ı reddeder. Denetim kaydı yazılamayınca tarama fail-closed durdu (koruma doğru çalıştı). Testler SQLite kullandığı için yakalanmamıştı.
   - Düzeltme: `active/pgsafe.py` (`pg_text`, `pg_json`). Denetim şablonu, bulgu kanıtı, `meta.phase3` ve `mutation_log.target_ref` DB'ye bu temizleyiciden geçerek yazılıyor. NUL görünür ` ` olur, eşleşmemiş vekil karakterler U+FFFD olur.
2. **Boş ama açık Firebase "güvenli" sayılıyordu.** Test modu kurallarıyla açılmış ama henüz boş RTDB/Firestore 200 döner; kapalı kurallar 401/403 döner. Check'ler yalnızca veri döndüğünde bulgu üretiyordu. Bu bir yanlış negatifti: ilk kullanıcı kaydı herkese açık olacak.
   - Düzeltme: 200 + boş → **high** (veri varsa critical kalır). Kanıtta `empty: true`. Firestore'da yalnızca adı hassas koleksiyonlar (boşken içerikten hassasiyet çıkarılamaz).
3. **Supabase şeması anon'a kapalı.** Yeni Supabase projeleri OpenAPI şemasını anon'a göstermeyebiliyor (`supabase_schema_hidden`). Bu durumda tablolar ve bucket'lar yalnızca koddan bulunuyor. Taklit site kodunda yalnızca `profiles` geçtiği için `notes`, `posts` ve `invoices` test edilmemişti. Bu bir check hatası değil; gerçek siteler kullandıkları tabloları kodda anar. Taklit sitenin koduna bu tablolar eklendi.

4. **Supabase'te iki test şema gizliyken hiç çalışmıyordu** (taklit site güncellendikten sonraki üçüncü deneme):
   - `rls_write_open` sütunları yalnızca şemadan alıyordu. Artık koddaki `.insert({...})` anahtarlarını kullanıyor. Birincil anahtar `id`'nin varlığı önce `select=id&limit=0` ile (satır dönmez, yoksa 400) doğrulanıyor; doğrulanmazsa ekleme yapılmıyor (silinemeyecek kayıt riski). Tip bilinmiyor; metin olmayan sütuna sentinel yazılamaz, PostgREST 400 ile reddeder, kayıt oluşmaz.
   - `storage_public_bucket`: bucket bilgisi anon'a kapalı (RLS), kodda sabit public URL yok (`getPublicUrl` çalışma anında üretir). Herkese açık nesne yolundan rastgele adlı olmayan bir dosya isteniyor: açık bucket `NoSuchKey`, özel ya da olmayan bucket `NoSuchBucket` döner. Gerçek projede doğrulandı. Salt okuma, dosya içeriği okunmaz.

Düzeltmeden sonraki ikinci denemede tarama tamamlandı: 179 istek, 5 test kaydı oluşturuldu ve 5'i temizlendi, yetim kayıt yok, hata yok, jenerik paketteki taklit açıkların hepsi bulundu.

Dördüncü deneme (bütün düzeltmelerle): 188 istek, 28 bulgu, 6 test kaydı oluşturuldu ve 6'sı temizlendi (backend'de doğrudan kontrol edildi: `notes`, RTDB ve Firestore `launchcheck_tests` boş), yetim yok. `ssrf` dışında, ki yalnızca sunucuda doğrulanabilir, taklit edilen ya da kurulan her açık bulundu. Doğru olarak `safe` çıkanlar: `apikey_unrestricted`, `auth_signup_open` (e-posta onayı açık), `storage_listable`, `host_header_injection` (Caddy).

### A1.10 canlı tur 2 (secure yüzü, kapalı kurallar)

Firebase `locked/` kurallarıyla deploy edildi, Supabase kanıt fonksiyonu yeni token'la değiştirildi. Sonuç: 345 istek, 29 test güvenli, 7 test kaydı oluşturuldu ve 7'si temizlendi, yetim yok. Tek bulgu bir **yanlış pozitif** çıkardı:

5. **`rpc_unauth` veri döndüren her fonksiyonu high sayıyordu.** `get_stats` yalnızca `{"profiles": 2}` sayacı döndürüyor. Herkese açık istatistik ve katalog arama fonksiyonları kasıtlıdır ve yaygındır.
   - Düzeltme: tablo testleriyle aynı ölçüt. Fonksiyonun adı hassas veri çağrıştırmalı (`sensitive_tables` anahtar kelimeleri) ya da yanıt hassas alan taşımalı (`sensitive_fields`).
   - Taklit projeye hassas veri döndüren `get_users()` eklendi (yalnızca vuln yüzünün kodunda).

Son düzeltmeden sonra iki yüz tekrar tarandı:
- `secure`: 0 bulgu, puan 100. 30 test güvenli, 7 test kaydı oluşturuldu ve 7'si temizlendi.
- `vuln`: 28 bulgu, `rpc_unauth` yalnızca `get_users`. 6 test kaydı oluşturuldu ve 6'sı temizlendi; backend'de doğrudan kontrol edildi.

### A1.10 sunucu ölçümü (CX23, Faz 3 herkese açılmadan)

Herkese açık `api` kapalı kaldı (`/api/phase3` 404). Faz 3 yalnızca `127.0.0.1:18000`'de dinleyen `api-p3` kopyasında açıldı (`deploy/phase3-probe.yml`, `scripts/phase3_probe.py`). Hedef `vuln.sonoyun.space`, jenerik paket; backend kanıtı verilmedi, bu yüzden Supabase/Firebase testleri "atlandı" oldu (bunlar yerelde doğrulandı).

- **Sonuç:** 101 sn, 179 istek, 19 bulgu. 2 test kaydı oluşturuldu ve 2'si temizlendi, yetim yok, hata yok.
- **SSRF kanaryası canlıda doğrulandı:** `active.generic.ssrf` → vulnerable. Kör SSRF, `*.oob.sonoyun.space` isabetiyle kanıtlandı; yerelde doğrulanamayan tek parça buydu.
- **Kapasite (tepe değerler):**
  - `worker-active` 77 MiB (sınır 256 MiB), CPU %19.
  - `api-p3` 98 MiB.
  - `canary` 35 MiB.
  - Swap 66 MiB, OOM 0.
  - Faz 3 taraması `LC_PHASE3_MAX_CONCURRENT=1` ile CX23'te rahat çalışıyor; tarayıcı (worker-deep) kullanmadığı için Faz 2'den çok hafif.
- Ölçümden sonra `phase3_probe.py down` ile kapatıldı.

**A1.10 geçiş kapısı tamamlandı.** Canlı turlar 5 hata buldu, hepsi düzeltildi:
- 2 yanlış negatif: boş-açık Firebase, şema gizli Supabase.
- 1 yanlış pozitif: sayaç döndüren RPC.
- 1 çökme: NUL baytı.
- 1 hedefleme eksiği: bucket açıklığı.

## 2026-11-30 — Faz 3 Aşama 2 / B2.1: oturum kasası + Seviye B modeli

- **Kasa (`active/auth/vault.py`):**
  - Zarf şifreleme, AES-256-GCM: her tarama için rastgele bir veri anahtarı (DEK); DEK, `.env`'deki ana anahtarla (KEK, `LC_PHASE3_SESSION_VAULT_KEY`, 32 baytın base64'ü) şifreleniyor.
  - İkisi de tarama kimliğine bağlı (AAD): bir taramanın kasası başka taramada açılamaz.
  - Saklama yeri Redis, TTL'li (`LC_PHASE3_SESSION_MAX_TTL_S`). Gerekçe: oturum kurulum (API) ile tarama (worker) arasında taşınmalı, kendiliğinden düşmeli ve DB'de iz bırakmamalı. Redis dökümü KEK olmadan işe yaramaz.
  - Hata mesajlarında ve zincirlerinde (`from None`) kasa içeriği yok.
- **Bağımlılık `cryptography>=45`** (kilit: 50.0.2): AEAD için standart, bakımı süren kütüphane. Kendi şifrelememizi yazmıyoruz. Alt sınır sabitlenmedi; güvenlik düzeltmeleri kilit yenilemesiyle gelsin.
- **İmha:**
  - Orkestratör `run()`'ın `finally`'sinde, başarı/hata/iptal/worker iptali dahil her yolda, kasayı siler ve silindiğini okuyarak doğrular.
  - Sonuç `meta.phase3.vault` alanında: `destroyed` / `destroy_failed` / `none`. Doğrulanamazsa anahtar yine TTL ile düşer.
  - A taramasında da çalışır (artık kasa kalmasın).
- **Kanıtta oturum "maskeli bile" yok:**
  - `redact` bulgu kanıtından ve `meta.phase3`'ten oturum değerlerini (bütün başlık değeri, içindeki token) ve bunların `mask_secret` hâllerini `[oturum gizlendi]` ile değiştiriyor.
  - Denetim logu zaten yalnızca URL şablonu yazıyor.
  - 8 karakterden kısa değerler aranmıyor (yanlış eşleşme).
- **Kapsam kilidi token'a da uygulanır (`active/auth/client.py`):**
  - Her oturum parçası tek bir origin'e bağlı. Başka origin'e oturumlu istek istenirse istek hiç gönderilmiyor; oturumsuz da gönderilmiyor, böylece test sessizce yanlış sonuç vermiyor.
  - Kapsam dışı origin'e bağlı oturum, tarama başında geçersiz sayılıyor.
  - Testin verdiği `Authorization`/`Cookie` oturumunkini ezemiyor.
- **Çerez kavanozu kapatıldı (önceden var olan risk):**
  - httpx varsayılan olarak `Set-Cookie`'yi saklayıp sonraki isteklere ekliyordu. Seviye B'de bu, yenilenmiş bir oturum çerezinin sonraki oturumsuz (A) isteklere sızması demek.
  - Çözüm: `no_cookie_jar()` hiçbir çerezi kabul etmiyor. Yalnızca temizlemek yetmezdi; eşzamanlı isteklerde arada bir boşluk kalırdı.
- **Model:**
  - `ActiveCheck.accounts`: A=0, B=1 ya da 2 (2 = çapraz/IDOR).
  - A taramasında B testleri sonuçta hiç yer almıyor (§10 "hiç kayıtlı değil"); önceki "level_b_not_allowed" atlaması kalktı.
  - A+B'de her test için oturum koşulu (`session_skip`) sırası: kullanıcı atladı → yeterli geçerli oturum var mı → süre doldu → iki oturum gerekli → oturum doğrulanamadı.
  - Tarama ortasında `ctx.session_expired(hesap)` hesabı düşürüyor; kalan B testleri çalışmadan "atlandı — oturum süresi doldu" oluyor, A testleri sürüyor, kullanıcıya yeniden sorulmuyor.
- **API henüz A+B kabul etmiyor** (`level_not_available`). Oturum girişi ve kurulum el sıkışması B2.2'de.

## 2026-11-30 — Faz 3 Aşama 2 / B2.2a: kurulum el sıkışması + token yapıştırma

- **Burakhan'ın kararları:**
  1. Oturum doğrulama: kullanıcının verdiği, giriş yapmışken açılan adrese oturumlu ve oturumsuz birer GET.
  2. E-posta + parola her sitede başlıksız tarayıcıyla yapılır; Supabase/Firebase için ayrı API kısayolu yok.
  3. Yalnızca bookmarklet (konsol snippet'i yok, spec'teki tercih).
- **Doğrulama kuralı (`active/auth/setup.py: validate_session`):**
  - Geçerli: oturumlu istek 2xx **ve** oturumsuz istek 401/403/3xx.
  - Oturumsuz istek de 2xx dönüyorsa (her yola index.html dönen SPA) oturum kanıtlanamaz (`check_url_not_protected`). Kullanıcıdan `/api/me` gibi bir API adresi istenir.
  - Oturumlu istek 401/403/3xx → `session_rejected`. Diğer durumlar → `check_url_unreachable`.
  - İstekler API sürecinden, Faz 1'in SSRF korumalı, yönlendirme izlemeyen getter'ıyla (backend kanıtıyla aynı yol) gidiyor.
- **Kapsam kilidi:**
  - Doğrulama adresinin origin'i doğrulanmış site ya da sahipliği kanıtlı bir backend olmalı, şeması https.
  - Oturum yalnızca bu origin'e bağlanıyor. Böylece Supabase kullanan bir uygulama, backend'i kanıtlıysa `…supabase.co/auth/v1/user` ile doğrulanabiliyor.
- **Yapıştırma ayrıştırması:**
  - Şemasız JWT `Bearer` sayılıyor. `Authorization:` / `Cookie:` önekleri atılıyor. Çerez satırı parçalanıyor.
  - Ek başlık (ör. `apikey`) kabul ediliyor. Taşıma/kimlik başlıkları (Host, User-Agent, X-LaunchCheck-Scan…) reddediliyor; CR/LF/NUL (başlık enjeksiyonu) reddediliyor; en fazla 10 parça, her biri en fazla 8 KB.
- **Kurulum durumu:**
  - Redis meta yalnızca durumları tutuyor (`pending/valid/invalid`, yöntem, hata kodu).
  - Oturumlar ayrı, şifreli kasa girdisinde (`setup-<id>`). Kurulum kimliği UUID4; TTL kasayla aynı.
- **Akış:**
  - Hesap başına tekrar denenebiliyor (eski oturumun yerine geçer).
  - Geçerli oturum yokken A+B taraması açılmıyor (409 `sessions_not_ready`): kullanıcı tekrar dener, başka yöntem seçer ya da açıkça "atla" der.
  - "Atla" toplanan oturumları hemen imha ediyor, tarama B'yi `b_skipped_by_user` ile atlıyor.
- **Tek kullanımlık devir:** Tarama açılırken kurulum alınıyor; oturumlar tarama kasasına (tarama kimliğine bağlı) taşınıyor, kurulum kasası ve metası siliniyor. Aynı kurulumla ikinci tarama açılamıyor.
- **A seviyesi:** Oturum hiç istenmiyor; kasaya/kuruluma hiçbir şey yazılmıyor.
- **Bilinen sınır:** Kurulumdaki iki doğrulama isteği tarama öncesi olduğu için `active_audit`'e yazılmıyor (tarama yok). Backend kanıtı istekleriyle aynı durum. Tarama sırasındaki her oturumlu istek denetim logunda.

## 2026-11-30 — Faz 3 Aşama 2 / B2.2b: yardımcı kod (bookmarklet) + kurulum arayüzü

- **Taşıma, `fetch` değil yeni sekme:**
  - Bookmarklet hedef sitenin sayfasında çalışıyor. Sitenin CSP `connect-src` kuralı başka origin'e `fetch`'i engelleyebilir; sayfa açmak (gezinme) engellenmez.
  - Bookmarklet adayları URL'nin `#` kısmına koyup bizim `/[locale]/phase3/helper` sayfamızı açıyor. `#` sunucuya hiç gitmiyor.
  - Sayfa onu okur okumaz `history.replaceState` ile adres çubuğundan ve geçmişten siliyor, aynı origin'deki API'ye gönderiyor. Sayfa `noindex` ve `no-referrer`.
- **Asgari veri:**
  - Kod yalnızca token adaylarını alıyor: JWT biçimli değerler; JSON içindeki `access_token/accessToken/idToken/id_token/token/jwt`; Firebase'in IndexedDB'sindeki `stsTokenManager.accessToken`. En fazla 8 aday.
  - Bunlara JS'in okuyabildiği çerezler ekleniyor.
  - Refresh token, kullanıcı nesnesi, diğer depolar alınmıyor (web testi bunu kanıtlıyor).
- **Doğrulama:**
  - Sunucu adayları sırayla deniyor: oturumsuz istek bir kez, sonra her aday `Bearer` olarak, en sonda çerez seti. İlk geçerli aday kasaya giriyor.
  - Aday yoksa `helper_no_token`. Bu httpOnly çerez demek; kullanıcı token yapıştırma ya da e-posta + parolaya yönlendiriliyor (§2 teknik sınır).
- **Kimin gönderebileceği:**
  - `/sessions/<id>/helper` yalnızca bizim yardımcı sayfamızın origin'inden kabul ediliyor (`Origin` başlığı ∈ `LC_PHASE3_HELPER_ALLOWED_ORIGINS`, boşsa `LC_PUBLIC_BASE_URL`).
  - Bookmarklet'in çalıştığı sayfa doğrulanmış site olmalı; değilse `helper_wrong_site`.
- **Kaynak tek yerde:** `active/auth/bookmarklet.js`. Python bunu `javascript:` bağlantısına çeviriyor (URL JSON ile kaçışlanıyor). Web testi (`tests/bookmarklet.test.ts`) aynı dosyayı sahte `localStorage`/`sessionStorage`/IndexedDB ile çalıştırıyor.
- **React 19** `href`'teki `javascript:` adreslerini engelliyor; bağlantı DOM'a ref ile yazılıyor. Kullanıcı "ne yaptığını gör" ile kodu okuyabiliyor.
- **Son deneme kazanır:** Bir hesabın başarısız denemesi önceki oturumunu da düşürüyor. Ekrandaki durum ile kasa hep aynı; kullanıcı gördüğüyle taranır.
- **Arayüz:** kurulumda yeni "Test kapsamı" adımı.
  - A / A+B seçimi ve A+B'den önce sade özet (§1).
  - Doğrulama adresi; hesap başına "Token yapıştır (önerilen, en güvenli)" / "Yardımcı kod".
  - Durum, tekrar ipucu, "Giriş testlerini atla".
  - Yapıştırılan değer gönderildikten sonra ekrandan temizleniyor.
  - Yardımcı kod başka sekmede çalıştığı için durum 3 sn'de bir yoklanıyor.

## 2026-11-30 — Faz 3 Aşama 2 / B2.2c: e-posta + parolayla giriş (başlıksız tarayıcı)

- **Burakhan'ın kararı:** her sitede başlıksız tarayıcı; Supabase/Firebase için API kısayolu yok.
- **Parola asla kalıcı değil:**
  - API giriş bilgisini (giriş sayfası, e-posta, parola, tarayıcı kapsamı) kasaya 300 sn ömürlü, zarf şifreli bir girdi olarak yazıyor.
  - Kuyruk işi yalnızca kurulum kimliği + hesabı taşıyor; arq argümanları Redis'te açık durduğu için parola oraya girmiyor.
  - İş girdiyi okur okumaz siliyor (hata dahil her yolda). Parola yalnızca o işin belleğinde, tek giriş süresince yaşıyor.
  - API şemasında parola `SecretStr`; doğrulama hataları girdiyi yansıtmıyor.
  - Web formu gönderince parola alanını temizliyor (`autocomplete=new-password`).
- **Nerede koşuyor:** worker-deep (Playwright orada), deep kuyruğu.
  - Bir derin tarama sürerken giriş onun arkasında bekleyebilir; `LC_PHASE3_LOGIN_TIMEOUT_S` (240 sn) dolarsa kullanıcıya zaman aşımı gösteriliyor ve tekrar deneyebiliyor.
  - worker-active'e Chromium eklemek (bellek 256 MB) yerine bu tercih edildi.
- **Faz ayrımı:**
  - İş `worker/active_login.py`'de duruyor. `deep_settings.py` yalnızca onu kaydediyor; faz ayrımı testi bu tek bağlantıyı açıkça biliyor.
  - Faz 3, Faz 2'nin güvenli Chromium oturumunu (`deep.browser.launcher`, altyapı) kullanabiliyor; izinli listeye eklendi.
- **Tarayıcı kapsamı:**
  - Faz 2 tarayıcısının bütün kısıtları geçerli (egress proxy, Chromium ad çözemez, pop-up/indirme/izin yok).
  - Proxy'ye Faz 3 `host_filter`'ı ekleniyor: yalnızca doğrulanmış site + sahipliği kanıtlı backend host'ları (443) + kanıtlı Firebase varsa `identitytoolkit`/`securetoken.googleapis.com` (Firebase Auth SDK'sının giriş uçları).
  - Kapsam dışı CDN'lerden yüklenen giriş sayfası betikleri çalışmayabilir; o durumda `password_login_failed` + token yapıştırma önerisi.
  - Faz 2'nin "forma yazma" yasağı burada geçerli değil: yalnızca doğrulanmış site, kullanıcının kendi test hesabı, onun isteği.
- **Form bulma (genel sinyaller):** görünür parola alanı; aynı formda e-posta/`autocomplete=username`/ad-kimlik özniteliğinde mail, user, login, kullanici, eposta; gönder düğmesi ya da Enter.
- **Oturum toplama:**
  - Girişten sonra bookmarklet'in aynı kodu sayfada çalıştırılıyor (`window.open` yakalanıyor) → token adayları.
  - Tarayıcı çerezleri context'ten alınıyor (httpOnly dahil; yalnızca doğrulama origin'inin domain'i).
  - Hepsi B2.2a'nın doğrulamasından geçiyor.
- **Yarış düzeltmesi (tarayıcı testi buldu):** SPA token'ı yazıp formu aynı anda kaldırınca bekleme döngüsü eski boş okumayla çıkıyordu. Artık önce formun durumu, sonra token'lar okunuyor.
- **Kötüye kullanım sınırı:** hesap başına `LC_PHASE3_PASSWORD_MAX_ATTEMPTS` (3) deneme. Araç doğrulanmış sitede bile parola tahmini için kullanılamıyor.
- **Testler:**
  - Gerçek Chromium (`-m browser`, worker-deep imajı) ile 3 yapı: düz HTML formu + httpOnly çerez; SPA + localStorage (Supabase benzeri); Türkçe alanlar + tipsiz düğme + sessionStorage.
  - 2 yanlış pozitif: parola alanı olmayan sayfa, yanlış parola. Kapsam dışı betik isteği engelleniyor.
  - Faz 2'nin 28 tarayıcı testi değişiklikten sonra da geçiyor.

## 2026-11-30 — Faz 3 Aşama 2 / B2.3: kimlik doğrulamalı keşif + iki hesap

- **Nerede:** worker-active (tarayıcı yok), HTTP ile. Oturum siteye bağlıysa ana sayfa + scriptler giriş yapmış hâlde yeniden keşfediliyor; giriş sonrası açılan uçlar da bulunuyor. Oturum Supabase'e bağlıysa koddaki tablolar `apikey` (publishable) + kullanıcı JWT'siyle listeleniyor.
- **Canlılık (§2.3'ün tarama başı karşılığı):** Kurulumdaki doğrulama adresi (`options.check_url`) taramanın başında her oturumla yeniden isteniyor. Artık giriş yapılmamış gibi dönüyorsa hesap "süresi doldu" oluyor; o hesaba bağlı testler çalışmadan atlanıyor. Ağ hatası oturumun düştüğü sayılmıyor.
- **Hesabın kimliği:** token'ın `sub`/`user_id`/`uid` alanı (imza doğrulanmadan, yalnızca okunarak) ya da doğrulama adresinin JSON yanıtı (`id`; kökte ya da `user`/`data`/`profile` altında).
- **Kayıtlar:**
  - JSON liste dönen GET uçlarındaki kimlikli nesneler (`[...]` ya da `{data|items|results|rows|records: [...]}`).
  - Tekil adres REST'te `<koleksiyon>/<id>`, Supabase'te `?<id>=eq.<id>&select=*`.
  - Her tekil adres aynı oturumla doğrulanıyor (sarılı tekil nesne `{data: {...}}` dahil). Doğrulanamayan kayıt testlerde kullanılmıyor.
- **"Kendi kaydı" kuralı (§6.1, gerçek müşteri verisine dokunmamak):**
  - Sahip alanı (`LC_PHASE3_OWNER_FIELDS`; `_` ve büyük/küçük harf yok sayılarak) hesabın kimliğine eşit; ya da
  - sahip alanı yoksa: iki hesap da listeledi ve kayıt yalnızca bu hesabın listesinde; ya da kaydın kimliği hesabın kendi kimliği (profil).
  - İki hesabın da gördüğü kayıt ortak sayılıyor, hiç kullanılmıyor. Liste herkesin verisini döndürüyorsa sahipsiz kayıtlar iki hesapta da görüneceği için hiçbiri seçilmiyor; sahipli olanlardan yalnızca hesabın kendi kayıtları seçiliyor.
  - Tek geçerli hesapta sahipsiz listeler karşılaştırılamadığı için kullanılmıyor.
- **Asla çağrılmayan GET yolları:** `LC_PHASE3_AUTH_UNSAFE_PATH_WORDS` (logout, signout, cikis, delete, revoke…). GET ile çıkış yapan uygulamalar var; çağrılsaydı oturum düşerdi.
- **Sınırlar:** hesap başına 15 uç, koleksiyon başına 5 kayıt (`LC_PHASE3_AUTH_DISCOVERY_MAX_*`).
- **Saklanan:** kayıt kimliği, alan ADLARI ve adresler yalnızca bellekte (`ctx.account_views`). Rapora/meta'ya yalnızca sayılar giriyor (`discovery.accounts`). Değerler hiçbir yere yazılmıyor.
- **Bilinen sınırlar:**
  - Tekil adres REST'te yalnızca `<koleksiyon>/<id>` biçiminde deneniyor (`?id=` sorgu biçimi denenmiyor).
  - Sayfalanmış listelerde yalnızca ilk sayfa görülüyor.
  - GraphQL kayıtları bu adımda keşfedilmiyor.

## 2026-11-30 — Faz 3 Aşama 2 / B2.4: authz okuma testleri

- **`idor_read`:**
  - Yalnızca keşfin bulduğu iki test hesabının KENDİ kayıtları üzerinde, iki yönde (A→B, B→A).
  - Açık sayılması için dönen yanıtta AYNI kimlikli kayıt olmalı. Kimliği yok sayıp çağıranın kendi kaydını döndüren API açık sayılmıyor.
  - Kanıtta değer yok; yalnızca kim kimin kaydına erişti, koleksiyon yolu ve alan adları.
  - Kendi kaydı yoksa "uygulanamaz + test edilmedi: no_owned_resources". Hiçbir kimlik tahmin edilmiyor.
- **`paywall_bypass`:**
  - Hesabın ücretsiz olduğu `/api/me` yanıtındaki plan alanından açıkça okunmalı (`LC_PHASE3_PLAN_FIELDS`/`FREE_PLAN_VALUES`). Okunamazsa test edilmiyor; ücretli hesabın premium veriye erişmesi açık değildir.
  - Uç adı ücretli özellik çağrıştırmalı (`LC_PHASE3_PREMIUM_PATH_WORDS`, TR+EN).
  - Yanıt 2xx, boş değil ve "yükselt/upgrade" işareti (`LC_PHASE3_PAYWALL_MARKERS`) taşımıyor olmalı.
  - Yalnızca GET; yazan premium eylemler B2.5'te.
- **`session_not_invalidated`:**
  - Çıkış, test hesabının kendi oturumunu kapatır; guard'da dar bir yol (`end_session`): yalnızca çıkış anlamlı yollar, gövdesiz, uç başına bir kez, kapsam içi, kuru modda plana.
  - Veri değiştirmediği için yazma onayı istemiyor (spec: mutates=hayır).
  - Test en son çalışıyor (`ActiveCheck.order`). İki hesap varsa B kullanılıyor; sonrasında o hesap "süresi doldu".
  - Supabase/JWT gerçeği: erişim token'ı çıkıştan sonra süresi dolana kadar geçerli kalabilir. Bu bir açık, ama kısa ömürlü JWT'de (≤ 1 saat) pencere sınırlı → düşük önem; uzun ömürlü ya da opak oturum → orta.
- **`jwt.tampered_identity`:**
  - Kimlik yalnızca iki test hesabı arasında değiştiriliyor (§6.1); iki çeşit: eski imza ve `alg: none`.
  - Açık sayılması için doğrulama adresi B'nin kimliğini döndürmeli. Authorization'ı yok sayıp çerezle A'yı döndüren uygulama açık değil.
  - Değiştirilmiş token yalnızca o istekte bellekte; kanıta girmiyor.
- **Paket adları:** `authz` ve `jwt` (id biçimi `active.<paket>.<ad>`). Metinler `i18n/checks/active_authz.*.yaml`.

## 2026-12-01 — Faz 3 Aşama 2 / B2.5: authz yazma testleri

- **guard.modify (yeni dar yol):**
  - Var olan kayıtta yalnızca PATCH; yalnızca hedef kaydın adresi; en fazla 5 alan; değişen alanlar ile geri yüklenecek alanlar birebir aynı.
  - Sıra: önce `mutation_log`, sonra değişiklik, sonra kaydın SAHİBİNİN oturumuyla geri okuyup kanıt. Ardından hemen sahibin oturumuyla eski değerler yazılıyor ve geri okunarak doğrulanıyor.
  - Geri yükleme tutmazsa kayıt `run_cleanup`'a bırakılıyor (tarama sonunda tekrar deneniyor); orada da tutmazsa yetim olarak kimliğiyle raporlanıyor.
  - Değişiklik reddedilirse (4xx) geri alınacak bir şey yok.
  - Geri okuma ve geri yükleme iptal/bütçe engellerine takılmıyor (`cleanup=True`), kapsam ve denetim logu geçerli.
  - Kuru modda yalnızca plan.
- **Onay:** üç test de `write_kind="api"`. "Uygulama API'ne yazma" onayı yoksa hiç çalışmıyor ("atlandı"). Spec §6.3: yetki yükseltme yan etki taşıyabilir.
- **Alan seçimi (asla dokunulmayanlar):** kimlik, e-posta, parola/token/secret, rol/admin/plan (yalnızca yetki testinde), durum, zaman damgası, sahip, telefon.
  - `idor_write` önce başlık/not/içerik gibi alanları seçiyor; değer `launchcheck-test-<tarama>`.
  - `privilege_escalation` yalnızca kayıtta ZATEN olan yetki alanlarını uyumlu türde yükseltiyor (rol → admin, bayrak → true, plan → enterprise, kredi → +1.000.000).
  - `mass_assignment` kayıtta OLMAYAN `is_admin` (varsa `role`) alanını ekliyor; geri alma null'a çekmek (yok/null eşdeğer).
- **Elde edilen yetki kullanılmıyor:** değişiklikten sonra yalnızca kanıt okuması ve geri yükleme yapılıyor; başka hiçbir istek atılmıyor (§6.3).
- **Kanıt:** değişen alan adları, geri alındı mı, kim kimin kaydında. Değerler yok.

## 2026-12-01 — Faz 3 Aşama 2 / B2.6: A testlerini giriş yapmış hâlde tekrar koşma

- **Hangi testler (`ActiveCheck.authed_rerun`):** yalnızca uçları/parametreleri yoklayan ve sonucu "kimin verisi" yorumuna bağlı olmayan, yazmayan A testleri:
  - injection ailesi (SQL, NoSQL, komut, SSTI),
  - ayrıntılı hata mesajları,
  - açık yönlendirme.
  - Model bu işareti B testlerinde ve yazan testlerde kayıt anında reddediyor.
- **Neden hepsi değil:**
  - "Giriş yapmadan veri" (`api_unauth_data`, `idor_unauth_object_read`) ve Supabase/Firebase okuma testleri oturumla koşarsa kullanıcının KENDİ verisini açık sanar (yanlış pozitif).
  - Yazan A testleri (mass assignment, upload, webhook) Seviye B'nin kendi yazma testleriyle zaten kapsanıyor.
- **Nasıl:**
  - Bağlam kopyalanıyor. İstemci, oturumun bağlı olduğu origin'lere giden okuma isteklerine oturumu ekleyen bir sarmalayıcıyla değiştiriliyor (`SessionInjectingClient`; başka origin'lere oturumsuz). Uç listesi giriş yapınca bulunan uçlarla genişletiliyor.
  - Test kodu değişmiyor.
  - Yalnızca oturumsuz turda SAFE/VULNERABLE olan testler tekrar koşuyor; "uygulanamaz/atlandı/hata" olanlar koşmuyor.
- **Bulgular:**
  - Yalnızca oturumsuz turda OLMAYAN bulgular ekleniyor (anahtar: yol/parametre/yöntem/tür). Kanıtta `as_account`, sonuçta `authed_findings`.
  - Tekrar turundaki hata ya da "uygulanamaz" ilk turun sonucunu değiştirmiyor.
- **Hesap:** ilk geçerli hesap. Uç listesi tüm geçerli hesapların uçlarının birleşimi.

## 2026-12-01 — Faz 3 Aşama 2 / B2.7: rapor B bölümü + 7 gün ücretsiz tekrar

- **Rapor (`level_b`):** üç durum: `ran` / `user_skipped` / `not_run`. Hiçbiri "güvenli" gibi okunmuyor.
  - Çalışmadıysa: "çalıştırılmadı — şu yüzden" (nedenler metinli), "bu açık olmadığı anlamına gelmez" notu ve üç giriş yönteminin hatırlatması.
  - Kısmen çalıştıysa (bazı B testleri oturum yüzünden atlandıysa) nedenler gösteriliyor ve tekrar hakkı veriliyor.
  - B testleri ana gruplardan çıkarılıp ayrı bölümde listeleniyor (sonuçlarda `level: "B"`).
- **Ücretsiz tekrar (`POST /phase3/scans/<id>/retry-b`):**
  - Koşul: B hiç çalışmadı ya da oturum nedenleriyle yarım kaldı; tarama `done`; bitişten itibaren `LC_PHASE3_B_FREE_RETRY_DAYS` (7) gün; tarama başına BİR kez.
  - Tekrar taramasının kendisi yeniden tekrarlanmıyor.
  - Yeni tarama aynı onay kaydını, kapsamı ve yazma onaylarını kullanıyor; yeni oturumlar yeni kurulumdan geliyor.
  - Yalnızca B testleri koşuyor (`options.b_only`); A tekrar koşmuyor, A'nın oturumlu tekrarı da yok.
  - Sahiplik hâlâ geçerli olmalı.
  - Ödeme kapısı yok (Aşama 3); günlük tarama sınırına da tabi değil (ücretsiz hak). Kötüye kullanım sınırı: tek hak.
- **Pencere ile saklama aynı:** Faz 3 kayıtları 7 günde siliniyor; tekrar penceresi de 7 gün. Saklama süresi Aşama 3'te uzarsa pencere ayrıca ayarlanabilir.
- **Web:** raporda B bölümü; tekrar düğmesi kurulumdaki giriş erişimi adımını "yalnızca A+B" kipinde açıyor (kapsam seçimi ve "atla" yok). Rapor yanıtına `verification_id` eklendi (yeni oturum kurulumu için; rapor bağlantısına sahip olan zaten görüyor).

## 2026-12-01 — Faz 3 Aşama 2 / B2.8 (hazırlık): Seviye B demo uygulaması ve ön doğrulama

- **Burakhan'ın kararı:** A1.10'un Supabase/Firebase test projeleri silindi; bu turda o senaryolar atlanıyor. Yalnızca kendi taklit sitemizle doğrulanıyor. Seviye B'nin vendor backend tarafı sahte backend testleriyle kapsanmaya devam ediyor.
- **`deploy/vuln-site/demo_app.py` (`/app/...`):** giriş yapılan bir uygulama taklidi.
  - İki yerleşik demo hesap; gerçek kullanıcı ve veritabanı yok.
  - Yazılabilen alan sayısı/türü/uzunluğu sınırlı (herkese açık sunucuda kötüye kullanılamasın); `/app/api/reset` ile demo veri ilk hâline dönüyor.
  - `vuln` yüzü 7 B açığını taklit ediyor; `secure` yüzü HMAC imza doğrulama, sahip kontrolü, izinli alan listesi, 402, çıkışta iptal ile doğru davranıyor.
  - Giriş JSON API (token + httpOnly çerez) ve SPA giriş sayfası (localStorage) ile; üç giriş yöntemi de denenebiliyor.
- **Ön doğrulama (`tests/active/test_vulnlab_b.py`, ağsız):**
  - Akış: kurulumdaki oturum doğrulaması → kimlik doğrulamalı keşif → yedi B testi ("API yazma" onaylı) → temizlik.
  - `vuln` yüzünde 7/7 açık; `secure` yüzünde 0 açık (testler atlanmadan çalıştı); iki yüzde yetim yok, demo veri ilk hâlinde.
  - İlk denemede geçti. Bir test düzeneği hatası çıktı: testin httpx istemcisi girişin httpOnly çerezini saklayıp oturumsuz isteğe ekliyordu. Üretim istemcileri çerez saklamadığı için (B2.1) testte de aynı kavanoz kullanıldı.

## 2026-12-01 — Faz 3 Aşama 2 / B2.8: canlı doğrulama (geçiş kapısı)

Yerel stack (Faz 3 + Seviye B açık, kasa anahtarı, worker-active + worker-deep), hedef sunucudaki taklit demo uygulama (`vuln.`/`secure.sonoyun.space/app`). Sahiplik DNS TXT ile yeniden doğrulandı. Supabase/Firebase test projeleri silindiği için o senaryolar bu turda atlandı (Burakhan'ın kararı); vendor backend tarafı sahte backend testleriyle kapsanıyor.

| Senaryo | Sonuç |
|---|---|
| `vuln` tam A+B, token yapıştırma (iki hesap) | 7/7 B açık; 18 A açık; 6 değişiklik yapıldı, 6'sı geri alındı; yetim yok; kasa silindi; demo veri ilk hâlinde |
| `secure` tam A+B | 7/7 B testi çalıştı, hepsi güvenli; 0 A açık; 15 yazma denemesi kapandı (reddedilen her deneme de kayda girer); yetim yok; kasa silindi |
| E-posta + parola (worker-deep, gerçek Chromium, `/app/login` SPA) | 5,5 sn'de geçerli oturum; iş argümanında yalnızca kurulum kimliği + hesap; kasadaki giriş girdisi silindi; parola log'larda ve Redis'te açık metin olarak yok |
| "Giriş testlerini atla" | B testleri `b_skipped_by_user`; A testleri koştu; raporda `user_skipped` + 7 gün tekrar hakkı |
| B'nin oturumu kurulumdan sonra düştü (`secure` çıkışta iptal) | tarama başında yakalandı; iki hesap isteyen 3 test `session_expired`; tek hesap testleri A ile koştu (tek geçerli hesap yolu); yarım kaldığı için tekrar hakkı |
| Ücretsiz B tekrarı (atla taramasına) | yalnızca B testleri (A yok), 7/7 açık, yetim yok; ikinci tekrar 409 `retry_not_available` |

- **Tarama sonu kontroller:** iki yüzde demo verinin (notlar, rol, plan, kredi) ilk hâlinde olduğu siteden doğrudan okunarak doğrulandı.
- **Canlıda denenmeyen:** yardımcı kod (bookmarklet). Kullanıcının tarayıcısında, Faz 3'ü açık bir yardımcı sayfanın yayında olmasını gerektiriyor; Faz 3 yayında kapalı. Kapsam:
  - bookmarklet'in kaynağı Vitest'te sahte `localStorage`/`sessionStorage`/IndexedDB ile gerçekten çalıştırılıyor;
  - aynı kod parolalı girişte gerçek Chromium'da çalıştı (token adayları bu kodla toplanıyor);
  - sunucu ucu API testleriyle kapsanıyor.
  - Faz 3 yayına açılırken (Aşama 3) bookmarklet ilk canlı kontrol listesinde.
- **Aşama 2 tamamlandı.** Faz 3 hâlâ `LC_PHASE3_ENABLED` ile kapalı; açılış Aşama 3'teki ödeme/yasal kapısına bağlı.

### B2.8 ek: yardımcı kod (bookmarklet) canlıda

- Yerel stack + yerel web (`http://localhost:3300`, Faz 3 ve Seviye B açık). Burakhan kendi Chrome'unda kurulum arayüzünün tamamını izledi:
  1. site sahipliği (DNS TXT),
  2. backend'siz devam,
  3. "Seviye A + B",
  4. doğrulama adresi,
  5. "Yardımcı kod" sekmesi, bağlantıyı yer imlerine sürükleme,
  6. gerçek HTTPS demo uygulamada (`vuln.sonoyun.space/app/login`) A ve B ile giriş,
  7. yer imine tıklama.
- Sonuç: yardımcı sekme açıldı ve "doğrulandı" dedi; kurulum ekranı kendiliğinden güncellendi. Kurulum kayıtlarında iki hesap `valid / helper`. Bu, bookmarklet'in localStorage'dan token'ı bulduğunu, `#` ile taşıdığını, yardımcı sayfanın aynı origin'den gönderdiğini ve sunucunun gerçek siteye karşı doğruladığını kanıtlıyor.
- Yol üstünde düzeltilen: `apps/web/Dockerfile`, `next.config` rewrites'ı derlemede sabitliyordu ve varsayılan `localhost:8000` kapsayıcı içinde yanlıştı. Derleme aşamasına `API_INTERNAL_URL=http://api:8000` eklendi. Prod'da Caddy `/api`'yi doğrudan api'ye verdiği için davranış değişmiyor; bu yalnızca Caddy'siz çalışmada doğru yedek.

## 2026-12-01 — Uyum temeli: iletişim + KVKK (PHASE3-UYUM-ILETISIM-KVKK, U1–U6)

- **Burakhan'ın kararları:**
  1. Yurt dışı aktarım cümlesi temkinli ifadeye çevrildi. Eski metin "Hetzner ile imzalanan ve Kurul'a bildirilen standart sözleşme" diyordu; böyle bir sözleşme/bildirim yok, yanlış taahhüttü. Yeni metin: "hizmeti kullanırken yaptığın açık talep ve verdiğin onay kapsamında; hukuki değerlendirme kendi durumuna göre değişebilir".
  2. Tek kaynak mevcut `apps/web/content/legal.json` (iki dil tek dosyada), spec'teki `legal.{tr,en}.yaml` yerine. Backend bu dosyayı okumuyor: API ve web ayrı imajlarda derleniyor; açık rıza metni veri sorumlusunu tekrar etmek yerine gizlilik sayfasına yönlendiriyor.
  3. Onay kaydı + IP özeti en fazla 7 gün (mevcut cron davranışı; ayrı süre yok).
  4. Barındırma: Hetzner, Finlandiya.
  5. İletişim ve KVKK başvuru adresi Burakhan'ın kişisel e-postası (`legal.json`'da). Spec'in "kaynakta @gmail.com kalmaz" kuralı, adresin kaynak koda sabit yazılmaması olarak uygulandı: adres yalnızca tek kaynakta; test diğer bütün dosyalarda e-posta arıyor.
  6. İletişim formu yok, yalnızca e-posta.
  7. Çerez metni koddan doğrulandı.
- **U1 — `legal.json` genişledi:**
  - Veri sorumlusu türü/adı/markası/adresi/e-postası/KVKK e-postası/telefon (opsiyonel); barındırma; aktarım dayanağı; üçüncü taraflar; saklama süreleri; VERBİS; yanıt süresi.
  - `NEXT_PUBLIC_CONTACT_EMAIL` ortam değişkeni kaldırıldı (compose, Dockerfile, `.env.example`; `check-env.sh` artık yalnızca "satırı sil" uyarısı veriyor).
  - Doğrulama artık her derlemede (yalnızca prod değil): boş alan, e-posta biçimi, tür, saklama değerleri, yanıt süresi ≤ 30, VERBİS numarası.
  - Yer tutucu kalıpları genişledi: `[...]`, `{{...}}`, TODO, `.example`, `alanadiniz`. Yasal sayfaların mesajları da taranıyor.
- **Üçüncü taraf listesi koddan çıkarıldı:**
  - spec yalnızca CrUX'u sayıyordu; derin tarama alan adını ayrıca crt.sh (Sectigo), Cert Spotter (SSLMate), Internet Archive (Wayback) ve rdap.org'a, video kimliğini YouTube oEmbed'e gönderiyor.
  - Retire.js veritabanı ve Majestic listesi yalnızca indiriliyor (veri gönderilmiyor).
  - LLM yerel.
- **U2:** `/[dil]/contact` (veri sorumlusu, e-posta, KVKK başvurusu, varsa telefon). Footer: Gizlilik, Kullanım Şartları, Çerezler, Bot, İletişim (artık `mailto` değil sayfa). Sayfa adresleri mevcut düzende İngilizce (`/tr/privacy` gibi); spec'teki `/gizlilik`, `/iletisim` gibi TR adresler eklenmedi.
- **U3:** gizlilik sayfası KVKK m.10 bölümlerine göre yeniden kuruldu (veri sorumlusu, işlenen veriler ve amaçlar, hukuki sebep, saklama, aktarım, haklar, başvuru).
  - Ücretsiz tarama ve aktif test ayrı.
  - Eski "arka uca yazma veya okuma denemesi yapmayız" cümlesi Faz 3 açısından yanlıştı; düzeltildi.
  - Süreler `legal.json`'dan; `apps/api/tests/test_legal_retention.py` bunları backend sabitleriyle eşleştiriyor (rapor/onay 7 gün, oturum 30 dk, parola 300 sn).
- **U4:** `/[dil]/cookies`.
  - Tek çerez `NEXT_LOCALE` (next-intl, dil tercihi); localStorage `lc-theme` ve plan işaretleri. Analitik/takip yok.
  - Test: tarayıcıya yazan tek dosyalar `lib/theme.ts` ve `lib/planStorage.ts`; yeni bir yazıcı eklenirse test düşer ve çerez sayfasının güncellenmesi gerekir.
- **U5 — açık rıza v2** (`LC_PHASE3_CONSENT_TEXT_VERSION=2`):
  - v1'deki "mevcut verilerin değiştirilmez" cümlesi Seviye B (B2.5) ile yanlış olmuştu.
  - v2 şunları kapsıyor: kapsam (backend dahil), yazma türleri ve geri alma, geri alınamayan kayıtların raporlanması, Seviye B test hesabı uyarısı, oturum/parola işleme, çıkış testi, zarar vermeme, yetki, tavsiye niteliği ("tespit edebildiğimiz kadarıyla"), IP özeti ve en fazla 7 gün.
  - v1 metni silinmedi (eski onay kayıtları o sürümü gösteriyor); v1'i onaylayan istek 409.
- **U6:** başvuru kanalı gizlilik ve iletişim sayfalarında (KVKK e-postası, en geç 30 gün). VERBİS kayıtlıysa numara gösteriliyor; şu an `registered: false`, hiçbir şey gösterilmiyor (muafiyet iddiası da yok).
- **Paylaşım görselleri** yeniden üretildi (gizlilik başlığı değişti; iletişim/çerez eklendi).
- **Açık:**
  - Açık adres: şu an "Yunusemre, Manisa" (ilçe/il); tam adres verilirse yalnızca `legal.json` değişir.
  - U7 (kendi sitemizi tarama) yayına aldıktan sonra.

## 2026-12-02 — Yedek yalnızca sunucuda (PRE_PHASE3 B2)

- **Burakhan'ın kararı:** Cloudflare R2 kart istediği için yedekler şimdilik yalnızca sunucuda. Hetzner Backups da önerildi; istenmedi.
- **`backup.sh`:**
  - `LC_BACKUP_LOCAL_DIR` doluysa yerel mod: klasör 700, dosyalar 600 (`umask 077`), 7 günden eskiler silinir.
  - Şifreleme yerel modda isteğe bağlı. Gerekçe: veritabanı aynı diskte şifresiz; yerel yedeği şifrelemek koruma eklemez, yalnızca anahtar yönetimi yükü getirirdi.
  - R2 modunda age zorunlu olarak kaldı.
- **`restore.sh`:** arayüz `restore.sh [yedek]`; şifreli yedek için `AGE_IDENTITY=` ortam değişkeni. Düz `.dump` doğrudan `pg_restore`'a veriliyor.
- **Risk (bilinçli):** sunucunun kendisi giderse yedek de gider. Veri uzun ömürlü değil (raporlar 7 gün, hesap yok), bu yüzden kabul edildi.
- **Gizlilik metni:** "günlük yedekler en fazla 7 gün; silinen kayıt yedeklerde en fazla 7 gün daha kalabilir" eklendi. `legal.json` `retention.backupDays` testte `backup.sh` `MAX_KEEP_DAYS` ile eşleşiyor.
- **Deneme:** yerel stack'te yedek alındı, 9 günlük sahte eski yedek silindi, `scans` boşaltılıp geri yüklendi, kayıt geri geldi.

## 2026-12-02 — CX23 kapasite ölçümü (PRE_PHASE3 B3)

`scripts/capacity_probe.py` ile canlı sunucuda (Hetzner CX23: 2 vCPU, 4 GB RAM + 4 GB swap, `docker-compose.small.yml`; Faz 3 kapalı), her site için bir hızlı ve bir derin tarama.

| Site | Yapı | Derin tarama | Sayfa | worker-deep bellek tepe | worker-deep CPU tepe | worker (Faz 1) bellek | api bellek | Swap tepe | OOM |
|---|---|---|---|---|---|---|---|---|---|
| nextjs.org | Next.js | 349 sn | 22 | 1,56 GiB | %197 | 0,19 GiB | 0,11 GiB | 0,10 GiB | 0 |
| wordpress.org | WordPress | 180 sn | 25 | 1,33 GiB | %180 | 0,18 GiB | 0,10 GiB | 0,10 GiB | 0 |
| hoppscotch.io | SPA | 378 sn | 4 | 2,12 GiB | %198 | 0,22 GiB | 0,11 GiB | 0,32 GiB | 0 |

- **Sonuç:** sunucu büyütme gerekmiyor; OOM yok, swap düşük. Ayar değişikliği yapılmadı.
- **En sıkı nokta SPA:** worker-deep tepe değeri sınırın (2560m) %83'ü. Daha ağır SPA'larda sınıra dayanabilir; `memswap_limit: 4g` olduğu için önce yavaşlar, ölmez. İzlenecek.
- **CPU:** derin tarama sırasında 2 vCPU doluyor. `LC_DEEP_MAX_CONCURRENT=1` doğru; aynı anda gelen hızlı taramalar yavaşlar.
- **Faz 3 eklenince:** A1.10 ölçümünde worker-active tepe 77 MiB, api-p3 98 MiB idi; toplam bütçeye etkisi küçük.
- **Bulgu (`docs/known-issues.md` C5):** üç sitede de `links` modülü süre bütçesine sığmadı (kısmi).
- Ölçüm verileri sunucuda `capacity-2026120*.csv`.

## 2026-12-02 — İzleme: yalnızca Healthchecks.io (PRE_PHASE3 B1)

- **Burakhan:** "izleme yok olmasın"; UptimeRobot ücretli bulundu, Telegram şimdilik kurulmadı.
- **Çözüm:** dış izleme servisi yerine ters yön (dead man's switch). Sunucudaki `healthwatch.sh` (cron, 5 dk) sitenin herkese açık adresinden `/api/health`'i ve ana sayfayı (Caddy dahil) açıp diski, OOM'u ve container'ları kontrol ediyor, sonucu Healthchecks'e ping'liyor.
  - Sorun yoksa düz ping.
  - Sorun varsa sorun listesiyle `/fail` ping'i (anında uyarı).
  - Sunucu çökerse ping hiç gelmiyor ve Healthchecks süre dolunca uyarıyor.
- **Uyarı kanalı:** e-posta (ücretsiz plan, kart yok). Telegram isteğe bağlı ek kanal olarak kaldı.
- **Sınır:** sunucunun kendi ağından kendi alan adına yapılan kontrol, dışarıdan erişimi bozan bazı durumları (ör. yalnızca belirli bölgelerden DNS sorunu) göremeyebilir. Sunucu tamamen erişilemezse ping gelmediği için yakalanıyor.
- **Test:** Linux kapsayıcısında sahte sunucuyla üç senaryo (iyi → bozuk → düzeldi): ping, `/fail` + açıklama, yeniden ping.

## 2026-12-02 — Faz 3 yayında açıldı (ücretsiz)

- **Burakhan'ın kararı:** ödeme ertelendi, Faz 3 ücretsiz açılıyor. Önce izleme (Healthchecks.io), yedek (sunucuda), kapasite ölçümü ve uyum temeli (iletişim, KVKK, açık rıza v2) tamamlandı.
- **Açılış:**
  - `.env`: `LC_PHASE3_ENABLED=true`, tuz ve kasa anahtarı sunucuda `openssl` ile üretildi (ekrana basılmadan), `LC_PHASE3_CANARY_DOMAIN=oob.sonoyun.space`.
  - `check-env.sh` temiz; `--profile phase3` ile worker-active ve canary başlatıldı.
  - Health: `active` kuyruğu up. `/api/phase3/consent` 200. Kanarya `ok`. healthwatch temiz.
- **Canlı duman testi** (Burakhan'ın tarayıcısı, yayındaki arayüz, hedef taklit demo `vuln.sonoyun.space`, A+B, bookmarklet, API yazma onaylı):
  - Tarama `done`, hata yok, 298 istek.
  - 7/7 B açığı; jenerik 19/20 açık, SSRF dahil (canlı kanarya); host başlığı doğru olarak güvenli.
  - 6 test kaydı oluşturuldu, 6'sı temizlendi, yetim yok.
  - 13 Supabase/Firebase testi "backend sahipliği kanıtlanmadı" ile atlandı (beklenen).
  - Yardımcı kod (bookmarklet) prod origin'de ilk kez doğrulandı (B2.8'den kalan madde).
  - Rapor: `043e564e-0f42-4172-8d0c-63f7fda51f37`.
- **Henüz yapılmayan:** Faz 3'e ana sayfadan/menüden bağlantı. Şu an yalnızca adresi bilen ulaşıyor (`/[dil]/phase3`).

## 2026-12-03 — Sahiplik TXT'si yetkili DNS sunucularına sorulur; "Kontrol et" 30 sn bekler

- **Gözlem (Burakhan, arkadaşının denemesi):** TXT kaydını ekleyip hemen "Kontrol et"e basan kullanıcı doğrulanamıyor; sonra beklese de doğrulanmıyor. Kaydı ekleyip bir süre bekledikten sonra ilk kez basan ise sorunsuz geçiyor.
- **Kök neden:** Sistem çözücüsü (Hetzner'in DNS'i) erken sorguda aldığı "kayıt yok" yanıtını negatif önbellekte tutuyor; süre SOA'daki negatif TTL kadar, Cloudflare'de 30 dakikaya kadar. Bu süre boyunca kayıt yayılmış olsa da hep `txt_not_found` dönüyor. Kodda kalıcı bir başarısız durumu yok.
- **Düzeltme:** `active/ownership/authdns.py` → `AuthoritativeDns`.
  - TXT sorgusu alan adının NS'lerine doğrudan, özyinelemesiz gider; yalnızca herkese açık IP'lere ve yalnızca `AA` bayraklı yanıtlara güvenilir.
  - Hiçbir yetkili sunucu yanıt vermezse sistem çözücüsüne düşülür.
  - API (`/verify/check`) ve worker-active (tarama başı/süresince yeniden doğrulama) kullanır; diğer DNS tipleri sistem çözücüsünde kalır.
  - Sunucu başı bekleme: `LC_PHASE3_DNS_AUTHORITATIVE_TIMEOUT_S` (3 sn).
- **Arayüz (Burakhan'ın isteği):** Kayıt gösterildikten sonra "Kontrol et" 30 sn kapalı kalır ve geri sayım gösterir. Asıl düzeltme backend'de; bekleme ek güvence.

## 2026-12-03 — Seviye B girişi: e-posta + parola varsayılan, doğrulama adresi otomatik, kod desteği, alt alan adı kapsamı

- **Gözlem (ilk dış kullanıcı, Burakhan'ın arkadaşı):** Üç yöntem de bağlanamadı.
  - Site girişte e-postaya doğrulama kodu gönderiyordu; parolalı giriş kod ekranında kaldı.
  - "Giriş yapmışken açılan adres" olarak verilen `/hesap/siparisler` giriş yapmadan da 200 dönüyordu (yönlendirme JS'te). `check_url_not_protected` hatası verdi.
  - Token yapıştırma ve yardımcı kod sıradan kullanıcıya fazla teknik.
  - Arkadaşın yapısı Railway + Vercel (ayrı API host'u); kapsam yalnızca birebir doğrulanmış origin'di.
- **Burakhan'ın kararı:** tek mantıklı yol e-posta + parola; o çalışmalı.
- **Değişiklikler:**
  1. **Doğrulama adresi sorulmaz.**
     - Giriş tarayıcısı, girişten sonra sayfanın oturumla attığı istekleri kaydeder: fetch/xhr/sayfa; yalnızca Authorization, Cookie ve adında token/auth/session/apikey/csrf geçen başlıklar.
     - Oturum bu başlıklardan origin'e bağlı olarak kurulur.
     - Doğrulama adresi bu isteklerden seçilir: başarılı, kapsam içi, https GET'ler arasından oturumsuz istekte kapalı (401/403/3xx) olan ilki. Önce kimlik/hesap yolu olan JSON'lar denenir, en fazla `LC_PHASE3_LOGIN_CHECK_CANDIDATES` (6).
     - Çıkış/silme yolları (`phase3_auth_unsafe_path_words`) hiç denenmez.
     - İlk hesabın bulduğu adres kurulumun adresi olur; diğer hesap ve tarama onu kullanır.
  2. **Doğrulama kodu.**
     - Girişten sonra token yoksa kod alanı aranır: `autocomplete=one-time-code`, ya da adı/kimliği otp/code/kod/verif içeren ve kupon/posta/telefon kodu olmayan alan + sayfada kod/doğrulama/2FA metni, ya da ≥4 tek haneli kutu.
     - Kurulum durumu `code_required` olur, arayüz kodu ister. Kod kasaya kısa ömürlü yazılır, iş okur ve siler.
     - Tarayıcı en fazla `LC_PHASE3_LOGIN_CODE_WAIT_S` (180 sn) açık bekler. Kod, parola deneme hakkından düşmez.
  3. **İki adımlı form:** parola alanı yoksa önce e-posta yazılıp ilerlenir.
  4. **Tarayıcı kapsamı:**
     - GET/HEAD/OPTIONS her herkese açık adrese gider (normal ziyaretçi gibi; CDN betikleri yüklenmezse giriş sayfası hiç çalışmayabilir). SSRF proxy'si yine her isteği denetler.
     - Veri gönderen istekler yalnızca doğrulanmış alan adı ve alt alan adlarına, kanıtlı backend'lere ve kanıtlı Firebase'in kimlik uçlarına gider.
     - Engellenen host kullanıcıya gösterilir (`login_host_not_verified` + `detail`), örneğin "abc.supabase.co → backend sahipliğini doğrula".
  5. **Alt alan adı kapsamı:**
     - Doğrulama adresi ve giriş sayfası doğrulanmış alan adının https/443 alt alan adında olabilir.
     - Taramada yalnızca oturumun gerçekten gittiği alt alan adları onay anında kapsama yazılır; orchestrator bunları DNS doğrulamasına bağlı olarak kabul eder.
     - Sonek benzerliği, başka port ve http kapsam dışıdır (testli).
     - Başka bir alan adındaki API (`*.up.railway.app`) hâlâ desteklenmiyor: known-issues C7(b).
  6. **Anlaşılır hatalar:** captcha (`login_captcha`), yanlış bilgi/kod (`password_login_rejected`), kod zamanında girilmedi (`login_code_timeout`), oturumu kanıtlayan adres yok (`login_no_check_url`).
  7. **Arayüz:**
     - E-posta + parola varsayılan; giriş sayfası adresi iki hesap için ortak.
     - Token ve yardımcı kod "Gelişmiş seçenekler" altında; doğrulama adresi de gelişmiş alanda ve yalnızca bu yöntemler için gerekli.
     - Bir hesap giriş yaparken ya da kod beklerken "Devam" kapalı.
- **Testler:**
  - Gerçek Chromium (13): httpOnly çerez, SPA + `/api/me`, Türkçe alanlar, iki adımlı form, kod (tek alan ve kutular), kod gelmedi, yanlış kod, kupon kodu yanlış pozitifi, form yok, yanlış parola, captcha, kapsam dışı POST engeli.
  - Sahte sürücüyle akış: adres bulma, alt alan adı API, kod kasası, zaman aşımı.
  - API: kod ucu, isteğe bağlı adres, tarama kapsamı.
  - Orchestrator: alt alan adı kabul, 4 yanlış kapsam reddi.

## 2026-12-10 — Arka yüz haritası (İş 1)

- Harita yeni istek atmaz. Faz 3'te `build_surface`, tarama bitince keşif, bulgular, denetim şablonları ve atlanan testlerden kurulur; `phase3.surface` olarak saklanır. Faz 2'de aynı kurucu `mode=observed` ile `meta.gates` ve mevcut bulgulardan kurulur, rapora `sections.surface` olarak eklenir.
- "Ne yaptık" üç cümleyle sınırlı: girişsiz liste (`api_unauth_data` ve açık okuma bulguları), 500 + SQL hatası (`verbose_errors`), aynı host'ta 401/403 ile listelenen 200'ün yan yana gelmesi. Denetimdeki çıplak 200, liste kanıtı yoksa bu cümleleri üretmez (tek sayfa uygulamasının her yola 200 dönmesi).
- Sahipliği kanıtlanmamış Supabase/Firebase satırı `names_only`. Oturum verilmeden kalan site satırı `session_not_given`. Faz 2'nin her satırı `seen_only`. Bu üçü `safe: false` taşır; arayüz "güvenli" yazmaz.
- `client_only_admin_route` haritada iki satırdır: sayfa herkese açılıyor, asıl kilit eşleşen API yolu (yolun son parçası uçta geçiyorsa). Uydurma `/api/admin/users` yazılmaz. Check'in kendisi değişmedi.
- Eski "test edilmemiş kapılar" bölümü kalktı. `gates` verisi skor özetindeki sayı için duruyor; ekranda harita var. Örnek rapordaki eski JSON, kapılardan salt görünüş haritasına çevrilir.
- İş 2 (kaynak haritası, manifesto), İş 3 (`alive`) ve İş 4 (`clients`) alanları boş. Başka alan adındaki API hâlâ known-issues C7(b).

## 2026-12-10 — Zengin route keşfi (İş 2)

- Haritaya üç kaynak eklendi: aynı origin kaynak haritası (`source_map`), çatı manifestosu (`manifest`), istemci çağrısı (`client_calls`). Hepsi Faz 2 toplayıcısında, mevcut SSRF'li istemci ve boyut sınırıyla okunur. Başka host'a bu iş yeni istek atmaz.
- İsim çıkarma muhafazakâr: yalnızca yapısal çapa (literal `.from` / `.rpc`, `trpc.*.useQuery|useMutation`, manifestodaki server action anahtarı). Çıplak `isAdmin` ve `Array.from` sayılmaz. Çıkan her öğe yüksek güven taşır; düşük güven başlığa ve haritaya girmez. Böyle seçildi çünkü minify bundle'da çapasız eşleşme rastgele dizeleri adres sanıyor; kapsamı büyütmek "olası" satırı ister, bu işte yok.
- Başlık yalnızca menüde ve sayfanın kendi isteğinde olmayan yüksek güvenli adresleri sayar. Hassas kelimeler yolun parçası olarak aranır: admin, seed, webhook, cron, export, delete.
- Bu adresler Faz 2 haritasında `names_only` (güvenli değil). Sayfanın gördüğü istek `seen_only` kalır. Yeni test koşulmaz. Kaynak gövdesi ve secret meta'ya yazılmaz.
- `*.up.railway.app` yalnızca sinyal (`offsite` host + yol). Ayrı host, ayakta mı, ve C7(b) sahipliği İş 3 ve sonrası.

## 2026-12-10 — Platformun ikinci adresi (İş 3)

- İkinci adres yeni bir tarama motoru değil. Üç hazır sinyal birleşir: sayfanın kendi başarılı yüklemesi, İş 2'nin bundle/kaynak haritası/manifesto adresleri, mevcut crt.sh (veya Cert Spotter) yanıtında müşteri alan adıyla aynı kayıtta geçen platform adı. Sonek listesi `web.infra.origin_exposed` ile aynıdır (`LC_WEB_PLATFORM_DEFAULT_DOMAINS`); yeniden tanımlanmaz.
- Canlılık pasif. O host'a HEAD/GET atılmaz: bu, "kapsam dışı host'a istek yok" kuralını deler ve Faz 3'ün kapsam kilidini bozar. Sayfa crawl sırasında o host'tan bir kaynağı başarıyla yüklediyse (sitenin kendi trafiği) ya da sertifika kaydı `LC_SECOND_HOST_CERT_RECENT_DAYS` (90) içindeyse adres "ayakta"dır. Yalnızca kaynak haritasında görülen adres "görüldü, canlılığı doğrulanamadı" kalır. `alive` True ya da boştur; False yazılmaz.
- Tek orta bulgu (`web.infra.second_host`) ve haritada ayrı host satırı. "Ne yaptık": sahiplik yok, test edilmedi. Davet: bunu da doğrula, aynı test orada da çalışsın. Satır güvenli okunmaz. Sitenin kendisi platform alt alan adındaysa bulgu çıkmaz (mevcut `origin_exposed` ile aynı). Supabase, Firebase ve CDN listede olmadığı için ikinci adres sayılmaz.
- Faz 3 bu host'u kapsama yazmaz ve ona istek atmaz. Harita satırı, varsa son Faz 2 taramasının meta'sından okunur. Test yarısı known-issues C7(b) olarak açık kalır: ikinci sahiplik kanıtı yok.

## 2026-12-10 — Web + APK tek harita (İş 4)

- Birleştirme rapor okunurken yapılır. Web taraması APK'ya, APK taraması siteye istek atmaz. Yeni veri üretilmez; iki taramanın kendi meta ve bulguları yan yana konur. `build_surface` `clients` listesini boş bırakır; boş liste "henüz birleşmemiş harita" demektir ve rozet gösterilmez.
- Otomatik eşleşme yalnızca güçlü kimliktedir: aynı Supabase proje ref'i, aynı Firebase proje id'si, ya da APK host'unun web origin'inin alt alan adı olması (`api.siten.com` ile `siten.com`). Paket adı ve marka benzerliğiyle birleşilmez. Yanlış birleşme başka bir taramanın verisini bu raporda gösterir; bu yüzden muhafazakâr kalındı.
- Güçlü kimlik yoksa kullanıcı APK formuna web raporunun bağlantısını yapıştırır. Bağ `options.linked_scan_id` olarak iki taramaya da yazılır; yeni kolon yok. Faz 2 raporu, Faz 1 ebeveynindeki bağı da görür.
- Otomatik arama son `LC_SURFACE_JOIN_LOOKBACK` (40) bitmiş taramayla sınırlıdır. Açık bağ bu pencerenin dışını da bulur.
- Ortam uyuşmazlığı (sitede çalışan adres, APK'da `10.0.2.2` / yerel ağ / `staging-api`) haritanın en üstünde durur. Ortak backend tek satırda "ikisinde"dir. Yalnızca APK'da görülen anahtar türü maskesiz ve tam secret olmadan, tür + taraf olarak yazılır. APK satırı "statik analiz" der; APK üzerinde Faz 3 testi yoktur.
- C7(b) açık kalır: başka alan adındaki API'ye hâlâ test gitmez.


## 2026-12-27 — Faz 3 sahiplik: dosya ve meta etiketi

- DNS TXT'nin yanına iki yol geldi: `https://<host>/.well-known/launchcheck.txt` dosyası (gövde, boşluklar kırpılınca, tam olarak token; 512 bayttan uzun ya da HTML gövde dosya sayılmaz) ve ana sayfanın sunucudan gelen ham HTML'inde `<head>` içindeki `<meta name="launchcheck-verification">`. Üçü aynı token'ı kullanır; "Kontrol et" önce HTTP yollarına, sonra DNS'e bakar ve tutan yöntem `ownership_verifications.method`'a yazılır. Migration yok; sütun vardı.
- Neden: rakiplerin neredeyse hepsi (Detectify, Snyk API & Web/Probely, Invicti, Astra, Aikido, ZeroThreat, AWS Security Agent) dosya ve/veya meta etiketi sunuyor. Vibe coder için DNS paneli en ağır adımdı; dosya/etiket AI aracına tek prompt'la eklenir.
- Ortak barındırma (x.vercel.app, x.lovable.app; PSL private) artık reddedilmez. DNS'i platforma ait olduğu için orada DNS hiç denenmez ve sunulmaz; `registrable_domain` host'un kendisidir.
- HTTP ile kanıtlanan sahiplik yalnızca o host'u kapsar. 2026-12-03'teki "DNS sahibi alt alan adlarının da sahibidir" istisnası yalnızca `dns_txt` yönteminde geçerlidir: bütün alt alan adı kararları `OwnershipVerification.subdomain_root` üzerinden geçer, HTTP yöntemlerinde boştur. Bir host'a içerik koyabilmek aynı alan adındaki başka host'ların sahibi olmak demek değildir (ortak barındırmada başka müşterilerin host'ları).
- Yönlendirme yalnızca aynı origin içinde (en fazla 3) izlenir. Başka host'a yönlendiren adres doğrulanmaz: başkasının sitesine yönlendiren bir site kanıt üretemesin.
- Yeniden doğrulama (tarama başı ve `phase3_reverify_interval_s`) tutan yöntemle yapılır. HTTP yönteminde istek taramanın egress proxy'sinden (kapsam = yalnız doğrulanmış origin) gider ve denetim kaydına yazılır. Dosya/etiket kaldırılırsa ya da değişirse tarama `ownership_revoked` ile durur; siteye ulaşılamazsa `ownership_unconfirmed`.
- Arayüz: sahiplik adımı yöntem kartları (AI aracına yapıştır önerilen, dosya, meta etiketi, DNS), adım adım talimat ve otomatik kontrolle yeniden yazıldı. Otomatik kontrol 20 sn sonra başlar, 15 sn arayla en fazla 20 kez dener (saatlik 30 kontrol sınırının altında). Rapordaki "doğrula" linki adresi `?site=` ile taşır.

## 2026-12-28 — Faz 3: sahiplik token'ı aynı adres + aynı ağda bir hafta aynı

- **Karar (Burakhan):** Doğrulama değeri her denemede ya da her tarayıcıda değişmesin; e-posta ya da dönüş bağlantısı gibi ek adım olmasın.
- Yalnızca adrese bağlı tek token reddedildi: token sitede herkese açık durduğundan, adresi giren herkes aynı token'ı alıp başkasının sitesini kanıtsız doğrulatabilirdi. Sıklık sınırı ya da IP kaydı bunu engellemez, yalnızca sonradan gösterir.
- Kayıt önce tarayıcıdaki doğrulama kimliğiyle (PR #31), yoksa aynı origin + aynı ağ özetiyle (`ownership_verifications.network_hash`, son 7 günde başlatılmış, doğrulanmışı önce) bulunur. Başka ağdan gelen yeni token alır.
- Ağ özeti: `HMAC(LC_PHASE3_CONSENT_IP_SALT, "ownership-network:" + ağ)`; ağ IPv4'te adresin kendisi, IPv6'da /64. Ön ek sayesinde onay kaydındaki IP özetiyle eşleşmez. Tuz yoksa ağ özeti yazılmaz, yalnızca tarayıcı kimliği çalışır.
- Bilinen sınır: aynı NAT'ı paylaşanlar (aynı ofis, bazı mobil operatörler) aynı adres için aynı kaydı görür. Aktif test yine onay kaydı (IP özeti), tarama başı ve periyodik yeniden doğrulama ile korunur.
- Doğrulanmış sahiplik `phase3_ownership_ttl_h` (168 sa) boyunca geçerli; bu sürede aynı ağdan aynı adres girilince adım sorulmaz. Dosya kaldırılırsa tarama başındaki yeniden doğrulama durdurur. Kayıtlar `report_retention_days` (7) sonunda silinir.
- Gizlilik metni bağlantı özetini ve saklama süresini söyler (legal.json `updated` 2026-12-28).


## 2026-12-28 — Faz 3: sahiplik kontrolü sınırı doğrulama başına

- Açık doğrulama sayfası 15 sn'de bir kendisi kontrol ediyor (sayfa başına en fazla 20 kez); IP başına saatte 30 sınırı birkaç sayfa yenilemesiyle doluyordu.
- Asıl sınır artık doğrulama başına: saatte 90 (`rate_limit_phase3_check_per_verification_per_hour`). IP başına sınır üst sınır olarak 240'a çıktı (çok sayıda doğrulamayı birden yoklamaya karşı; doğrulama başlatma IP başına günde 10 olarak kaldı).
- Sekme arka plandayken otomatik kontrol bekler.
- Tarama durma ve sahiplik mesajları yalnızca DNS'ten söz etmiyor; dosya, meta etiketi ya da DNS kaydı diyor.

## 2026-12-28 — Faz 3: web sitesinin API uçları derin taramadan aktif teste

- Aktif test web sitesinde yalnızca ana sayfa ve script'lerdeki sabit yolları buluyordu; sonoyun.space gibi şablon string'le (`` `/api/scans/web?lang=${lang}` ``) çağrı yapan sitelerde hiç uç çıkmıyordu.
- Keşif artık şablon string'lerin sabit kısmını da alır (sorgu ya da değişken öncesi). Yol değişkenle bitiyorsa (`/api/items/${id}`) alınmaz.
- Aynı origin'in en son Faz 2 taramasının gördüğü uçlar (`gates.api_endpoints`: tarayıcının attığı istekler, `routes.endpoints`/`routes.offsite`: menüde olmayan adresler) APK uçlarındaki gibi aktif teste eklenir. Yalnızca kapsamdaki (doğrulanmış origin, `Scope.is_in_scope`) GET uçları; POST, şablonlu (`{id}`) ve çıkış/silme adlı yollar eklenmez.
- Kapsam gevşetilmedi: aynı alan adının doğrulanmamış host'ları (ör. `api.siten.com`) istek atılmadan `summary.offsite_hosts` ile raporda "kapsam dışı, ayrıca doğrula" diye gösterilir. Başka şirketlerin host'ları listelenmez. Ortak barındırmada alan adı host'un kendisidir.
