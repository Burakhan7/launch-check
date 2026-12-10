# Bilinen sorunlar ve yanlış alarmlar (sonra düzeltilecekler)

Bu dosya, fark edilen ama hemen düzeltilmeyen sorunların listesidir. Burakhan'ın kararı
(2026-12-02): böyle durumlar hemen düzeltilmez, buraya not alınır ve ileride toplu ele alınır.

**Nasıl kullanılır:** Bir check'in yanlış alarm verdiği ya da kendi sitemizde gerçek bir sorun
bulduğumuz her durumda buraya bir satır eklenir: ne görüldü, kanıt nerede, kök neden, düzeltme
fikri. Düzeltilince satır silinmez; "Düzeltildi" sütununa tarih ve commit yazılır.

Kaynak: `docs/self-scan.md` (kendi sitemizi tarama), canlı doğrulamalar, kullanıcı geri bildirimi.

---

## A. Check yanlış alarmları (müşterilerin sitesinde de aynı hatayı yapar; öncelikli)

| # | Check | Ne gördük | Kök neden | Düzeltme fikri (AGENTS §17a: genel sinyal, 3 yapı + 2 yanlış pozitif testi) | Düzeltildi |
|---|---|---|---|---|---|
| A1 | `web.content.template_placeholders` | Örnek rapordaki `meta[name=robots]` "doldurulmamış şablon" sayıldı (self-scan 2026-12-02) | Köşeli parantez kalıbı, CSS öznitelik seçicisini ve dizi erişimini (`dizi[0]`) yer tutucu sanıyor | Parantezin hemen önünde kelime karakteri varsa (`meta[`, `arr[`) ya da içinde `=` varsa yer tutucu sayma; `code/kbd/samp` içindekileri atla | – |
| A2 | `web.content.test_data_in_production` | "See a sample report →", "Herkese açık sayfalarda test verisi yok", "Kodda test/staging sunucu adresleri var", `https://staging-api…test/v1` test verisi sayıldı | "test"/"sample" kelimesi 80 karaktere kadar her başlık/bağlantıda aranıyor; konuyu anlatan cümleler ve URL'ler de yakalanıyor | Unutulmuş test verisi kısa etikettir: kelime sayısı ≤ 3 olan metinlerde ara (lorem ipsum, asdf, test123 gibi güçlü işaretler her uzunlukta); URL/alan adı biçimindeki metinleri ve `code` içindekileri atla | – |
| A3 | `web.render.empty_server_html` | `/tr/contact` (38 kelime, eşik 40) "içerik sunucu HTML'inde yok" sayıldı; içerik HTML'de var, sayfa yalnızca kısa | Boş kabuk olmayan sayfalarda yalnızca kelime sayısına bakılıyor; başlık "içerik yok" diyor ama ölçülen şey kısalık | Boş kabuk değilse yalnızca istemci tarafı işleme işareti varsa bulgu (ör. sunucu HTML'i kısa ama sayfa verisi/JS yükü içeriğin büyük kısmını taşıyor); iletişim/çerez/künye gibi doğası gereği kısa sayfa türlerini bağlamla ayır | – |
| A4 | `web.funnel.price_hidden` | Ücretsiz sitemizde "fiyatlar kolay bulunmuyor" (sinyal: `words:ucretli`) | "ücretli" kelimesi düz metinde (aydınlatma, açıklamalar, örnek rapor) geçince ücretli plan sinyali sayılıyor | Ücretli plan sinyalini nav/CTA/fiyat kartı gibi öğelerden ya da "satın al/abone ol" eylemlerinden al; uzun düz metindeki geçişleri sayma; "ücretsiz" vurgusu baskınsa sinyali zayıflat | – |
| A5 | `web.mobile.overlapping_elements` | Örnek raporda (375 px) sayı rozetleri (`span.flex.items-center`, 16×36) yanındaki etiketlerle "üst üste" sayıldı (14 çift) | Muhtemelen satır yüksekliği/dolgu nedeniyle kutular kesişiyor ama görünürde çakışma yok. **Doğrulanmadı:** ekran görüntüsüyle bakılmalı | Ekran görüntüsünde gerçek çakışma varsa sitemizde düzelt (B'ye taşı); yoksa kesişimi metin kutusu (yazı satırı) üzerinden ölç, boş dolguyu sayma | – |

## B. Kendi sitemizde (sonoyun.space) gerçek sorunlar

| # | Sorun | Kanıt | Düzeltme fikri | Düzeltildi |
|---|---|---|---|---|
| B1 | Özel 404 sayfası devreye girmiyor; Next.js'in İngilizce varsayılan sayfası çıkıyor ("This page could not be found."), TR adreste bile | `/tr/olmayan-sayfa`, `/<uuid>.txt` → 404, 7 kelime, ana sayfa bağlantısı yok | `app/[locale]/[...rest]/page.tsx` ile `notFound()` çağır (eşleşmeyen yollar yerel 404'e düşsün); kök (dilsiz) yollar için `app/not-found.tsx` | – |
| B2 | CSP başlığı yok | `web.headers.csp_missing` | Caddy ya da Next `headers()` ile CSP: `default-src 'self'`, `object-src 'none'`, `base-uri 'self'`, `frame-ancestors 'none'`; tema betiği satır içi olduğu için nonce ya da hash gerekir | – |
| B3 | Çerezler sayfasının meta açıklaması çok kısa | `web.seo.duplicate_title_description` → `/tr/cookies` | `Meta.cookiesDescription` metnini 120-160 karaktere uzat (TR/EN) | – |
| B4 | Telefonda küçük dokunma hedefleri: iletişim sayfasındaki e-posta bağlantıları (21 px), footer'daki tema düğmesi "Sistem" (16 px) | `web.mobile.tap_targets_small` → `/tr/contact` | E-posta bağlantılarına ve tema düğmelerine `min-h-8`/dolgu ver (WCAG 2.5.8: 24 px) | – |
| B5 | Bot sayfasında SSS yapısı var ama yapılandırılmış veri (FAQPage JSON-LD) yok | `web.seo.structured_data_opportunity` → `/tr/bot` | Hata değil, fırsat: bot sayfasına FAQPage JSON-LD ekle | – |
| B6 | Sunucuda 240 zombi süreç; hepsinin ana süreci bir `arq` worker'ı (pid 2081641). Kapsayıcıda PID 1 doğrudan arq, bitmiş alt süreçleri (Chromium / apktool-jadx) toplamıyor. Şimdilik zararsız (CPU/bellek harcamaz) ama süreç kimliği sınırına doğru birikir | 2026-12-02 SSH girişi + `ps` (Burakhan) | Hangi servis olduğunu doğrula (`docker inspect -f '{{.State.Pid}} {{.Name}}'`); worker, worker-deep, worker-active servislerine compose'da `init: true` (tini) ekle; Playwright tarafında tarayıcının kapandığını da kontrol et | – |
| B7 | Disk %72 dolu; Docker derleme önbelleği 14,5 GB (9,5 GB silinebilir) | 2026-12-02 `docker system df` | Hemen: `docker builder prune -f`. Kalıcı: haftalık cron (`docker builder prune -f --filter until=168h`) ya da dağıtım betiğine ekle; healthwatch disk uyarısı (B1) kurulunca izlenir | – |

## C. Diğer açık notlar

| # | Not | Kaynak |
|---|---|---|
| C1 | Veri sorumlusunun açık adresi eksik; `legal.json` → `controller.address` şu an "Yunusemre, Manisa" | PHASE3-UYUM U1 |
| C3 | ~~İzleme kurulmadı~~ — **Düzeltildi 2026-12-02:** Healthchecks.io (e-posta) + healthwatch cron | Burakhan, 2026-12-02 |
| C2 | ~~Bookmarklet yayında denenmedi~~ — **Düzeltildi 2026-12-02:** prod origin'de canlı duman testinde çalıştı | B2.8, Faz 3 açılış listesi |
| C4 | B4 (canlıda APK taraması) ertelendi | Burakhan, 2026-12-02 |
| C5 | Derin taramada `links` (kırık bağlantı/video) modülü üç farklı sitede de süre bütçesine sığmadı (kısmi); kırık bağlantı kontrolü bu sunucuda hiç tamamlanmıyor olabilir. Modül bütçesini, istek sınırını ve kontrol edilen bağlantı sayısını incele | B3 kapasite ölçümü, 2026-12-02 |
| C6 | Faz 3 B kurulumu: arkadaş e-posta+parolayla girişte "verdiğin adres giriş yapmadan da açılıyor" (`check_url_not_protected`) aldı. Tek sayfa uygulamalarında `/dashboard` gibi her yol herkese 200 + index.html döner; Supabase/Firebase sitelerinde korumalı adres backend'dedir (`…supabase.co/auth/v1/user`) ve backend doğrulanmadan kabul edilmez. Ayrıca parolayla giriş tarayıcısı da yalnızca site + doğrulanmış backend'e bağlanabildiği için doğrulanmamış Supabase/Clerk/Auth0 girişleri hiç yapılamaz. Supabase/Firebase kullanan hemen herkesi etkiler. Fikir: (1) adres alanında platforma göre öneri ve "önce backend'i doğrula" uyarısı; (2) sayfanın kendi kimlik isteklerinden korumalı adresi otomatik bulmak; (3) yalnızca giriş için sayfanın bağlandığı kimlik sağlayıcı adreslerine izin | Burakhan'ın arkadaşı, 2026-12-02. **Büyük ölçüde düzeltildi 2026-12-03:** adres artık sorulmuyor (sayfanın isteklerinden bulunuyor), kod desteği, doğrulanmamış backend'e giden giriş isteği adıyla bildiriliyor (decisions 2026-12-03). Kalan: Supabase/Firebase sitelerinde backend sahipliği yine gerekli |
| C7 | Faz 3 ayrı alan adındaki backend'i desteklemiyor: ön yüz Vercel'de (`siten.com`), API Railway'de (`api.siten.com` ya da `*.up.railway.app`) olan bir sitede B kurulumu imkânsız. Kapsam yalnızca DNS'le doğrulanan origin + Supabase/Firebase (`check_url_in_scope` birebir origin ister; parolayla giriş tarayıcısı da yalnızca bu host'lara bağlanır). Railway/Render/Fly gibi "kendi backend'i" türü için sahiplik doğrulaması yok. Fikir: (a) aynı alan adının alt alan adları (`api.siten.com`) için aynı DNS kaydı yeterli sayılsın (DNS sahibi alt alanların da sahibi); (b) başka alan adındaki API için ikinci bir sahiplik doğrulaması (o host'ta `/.well-known/launchcheck-verify.txt` dosyası ya da yanıt başlığı); (c) A testleri de bu doğrulanmış API host'larına genişlesin | Burakhan'ın arkadaşı (Railway + Vercel), 2026-12-02. **(a) düzeltildi 2026-12-03:** alt alan adındaki API kapsama giriyor. (b) başka alan adındaki API (`*.up.railway.app`) hâlâ açık. Gösterim İş 3 (2026-12-10): ikinci adres haritada ve tek orta bulguda görünür; o host'a test hâlâ yok |
