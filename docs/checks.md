# Check notları: neyi yakalar, neyi kaçırabilir

Her check için iki satır: tespitin dayandığı genel sinyal ve bilinen sınırları. Anahtar kelime
listeleri `apps/api/src/launchcheck/keywords/{tr,en}.yaml` dosyalarında; hiçbiri tek başına
tespit için yeterli sayılmaz, bağlam kurallarıyla birlikte kullanılır.

## Ortak sinyaller (meta)

- **collects_special_category_data / special_categories** — Yakalar: form sorularının (label, legend, seçenek, placeholder, name/id ve sorunun hemen üstündeki kısa metin) KVKK md.6 kategorilerine ait kelimeleri; bir kategori ancak 2 farklı sinyal veya 1 sinyal + seçenek listesi (select/radio) ile sayılır.
  Input yerine düğmelerle yapılmış seçenekler (React/Vue "chip" deseni: aynı kapsayıcıda en az 2 `type=button`/`role=radio` düğmesi, menü/header/footer hariç) de soru sayılır.
  Kaçırabilir: form alanları JS ile sonradan çiziliyorsa (SSR olmayan SPA) ya da sorular görsel/ikonla soruluyorsa; tek bir serbest metin alanında geçen hassas soru da sayılmaz.
- **is_dating_or_matching** — Yakalar: metinde en az 2 farklı flört/eşleşme/evlilik sinyali (biri eşleşme mekaniği: "eşleşme", "eş adayı", "matchmaking"...) + etkileşim (form sorusunda bu ifadeler ya da giriş sistemi + başlık/düğmelerde eşleşme mekaniği).
  Kaçırabilir: kendini başka kelimelerle anlatan (ör. sadece "arkadaşlık") ve giriş sistemi olmayan siteler; evlilik konulu bloglar bilinçli olarak dışarıda bırakılır.
- **has_live_media** — Yakalar: medya token'ı (sesli, görüntülü, video, kamera, ekran paylaşımı, ses odası...) ile iletişim token'ının (sohbet, görüşme, oda, kanal, chat, call...) aynı cümlede ve en fazla 8 kelime arayla geçmesini ("sesli, görüntülü ve yazılı sohbet"), ayrıca JS'te WebRTC/LiveKit/Jitsi gibi izleri.
  Kaçırabilir: özelliği sadece görselle veya JS ile sonradan yazılan metinle anlatan siteler; "görüntülü kayıt", "sesli kitap", "sesli arama" bilinçli olarak sayılmaz.
- **has_public_community** — Yakalar: "herkese açık sunucu", "topluluk kur" gibi ifadeler; ya da en az 2 farklı dizin yolu/başlığı (keşfet, sunucular, profiller, explore, communities...) veya bir dizin sinyali + giriş sistemi.
  Kaçırabilir: dizin sayfasını farklı adlandıran topluluklar; tek bir "/members" linki olan dernek siteleri bilinçli olarak sayılmaz.
- **has_login** — Yakalar: şifre alanı, son yol parçası giriş/kayıt olan linkler (/giris, /login, /register...) veya kısa "Giriş yap / Sign in" link metinleri.
  Kaçırabilir: sadece modal/JS ile açılan ve sunucu HTML'inde iz bırakmayan giriş ekranları.
- **Önem yükseltme** — Site özel nitelikli veri topluyorsa security kategorisindeki medium bulgular high'a çıkar (`escalated_due_to`), high bulgular "hassas veri" notuyla işaretlenir. Önemi bunu zaten hesaba katan check'ler (`considers_special_data`) yükseltilmez.

## web.content.template_placeholders

Yakalar: görünür metin ve linklerde `[Adres]`, `<<firma adı>>`, `__DATE__`, işlenmemiş `{{ }}`, örnek alan adı/e-postalar (alanadiniz, example.com; önündeki 3 kelimede "ör."/"e.g."/"örneğin"/"for example" gibi bir örnek işareti varsa açıklama sayılır, raporlanmaz), Lorem ipsum, TODO/TBD/FIXME/XXX, "buraya ... yazın", kısa öğelerde ekrana düşmüş `undefined/null/NaN` (belge cümlesindeki değer adı hariç: "can be null", "returns undefined", "null or a number"); parantez içi ancak yer tutucu kelimesi (ad, adres, e-posta, company...) taşıyorsa sayılır, yasal sayfalarda iletişim bilgisi eksikse önem en yüksek.
Kaçırabilir: yer tutucu olarak gerçek görünen uydurma bilgiler (ör. "Örnek Mah. 1. Sok.") ve JS ile sonradan yazılan metinler; istemci tarafı şablon motoru (Vue/Angular/Alpine) olan sayfalarda `{{ }}` bilinçli olarak sayılmaz.

## web.privacy.special_category_without_consent

Yakalar: özel nitelikli soruların bulunduğu formda (veya 3 üst kapsayıcısında) metni açık rıza bildiren bir onay kutusu yoksa; çok adımlı akışlarda ana sayfa CTA'sının açtığı ilk adıma da bakar, bulamazsa `multi_step_unverified`; tek kutuda yurt dışı aktarım/pazarlama gibi başka amaçlar da varsa "paket rıza" (low).
Kaçırabilir: rızanın taranmayan ara bir adımda veya JS modalda alındığı akışlar (yanlış pozitif olarak çıkar, evidence'ta işaretlenir); rıza metninin hukuki yeterliliği değerlendirilmez.

## web.safety.age_gate_missing

Yakalar: yabancılarla canlı sesli/görüntülü sohbet (canlı medya + rastgele/yabancı/eşleşme bağlamı) veya flört/eşleşme platformlarında 18 yaş ifadesi ve yaş/koşul onay kutusu yoksa; doğum yılı/tarihi alanı (select seçenekleri veya date/number alanının `max` değeri; `for`'suz kardeş label da okunur) son 18 yılı seçtiriyorsa onay geçersiz sayılır ve vurgulanır, 18 yaş altını dışlıyorsa yaş doğrulaması sayılır.
Kaçırabilir: yaş doğrulaması üçüncü taraf bir servisle veya kayıttan sonra yapılıyorsa (yanlış pozitif); kendini canlı sohbet olarak tanıtmayan, sadece JS içinde WebRTC kullanan ve yabancılarla eşleşmeyi anlatmayan uygulamalar.

## web.infra.platform_default_domain

Yakalar: sitenin kendisi `*.vercel.app`, `*.onrender.com` gibi bir platform varsayılan alt alan adındaysa (origin_exposed ile aynı liste) ve giriş, kişisel veri formu, özel nitelikli veri veya ödeme sinyali (Stripe/iyzico/PayTR script'i, sepet/ödeme linkleri) varsa.
Kaçırabilir: listede olmayan platformlar ve ödeme/giriş akışı tamamen başka bir alan adında (ör. harici ödeme sayfası) olan siteler; demo/portföy siteleri bilinçli olarak raporlanmaz.

## web.privacy.kvkk_transfer_basis

Yakalar: Türkçe yasal sayfalarda (taranan + footer'dan en fazla 3 ek sayfa) yurt dışı aktarım bölümünde açık rıza geçip metnin hiçbir yerinde standart sözleşme/yeterlilik kararı/uygun güvence geçmiyorsa; "rıza" kelimesinin yakınında hizmetin sunulamayacağı söyleniyorsa; 7499 sayılı Kanun'a atıf olup olmadığı ve geçen ülkeler bilgi olarak yazılır.
Kaçırabilir: güvenceyi başka kelimelerle anlatan metinler (yanlış pozitif) ve aktarımı ayrı bir PDF'te açıklayan siteler; bu bir metin analizidir, hukuki görüş değildir.

## web.downloads.non_release_build

Yakalar: uygulama dosyalarına (.exe/.msi/.dmg/.apk/.ipa/.AppImage..., arşivler sadece link metni "indir/download" ise) giden linklerin dosya adı veya yol parçalarında tam token olarak test/dev/debug/beta/nightly/staging/rc... geçmesi; ana sayfa hero'sundaki veya ilk 2 indirme linki high, link/yakın metinde "beta/önizleme" yazıyorsa low.
Kaçırabilir: test build'ini "app-setup.exe" gibi masum bir adla dağıtanlar ve indirmeyi JS ile başlatan butonlar. Dosyalar indirilmez, HEAD isteği bile atılmaz; imza ve sürüm kontrolü Faz 2'de (Authenticode imzası / macOS notarization).

## web.render.route_serves_root_shell

Yakalar: iç sayfanın ana sayfayla karşılaştırıldığında en az 2 sinyal taşıması: canonical köke gidiyor, title+h1 birebir aynı, ana içerik (nav/header/footer hariç) kelime 3-shingle Jaccard benzerliği ≥ %90; URL veya ana sayfadaki link metni fiyat/ürün sayfası diyorsa high. Bu sayfalar empty_server_html, duplicate_title_description, og_missing ve keyword_stuffing'den çıkarılır (`covered_by`).
Kaçırabilir: kabuk HTML'i ana sayfadan farklı olan (ör. ayrı bir boş SPA kabuğu) siteler; bunları empty_server_html yakalar. 20 kelimeden kısa içeriklerde benzerlik ölçülmez.

## web.privacy.internal_role_exposed

Yakalar: kod blokları ve menü dışındaki öğelerde metni tek başına bir büyük harf rol enum'u olan rozetler (SUPER_ADMIN, ADMIN...) ve sayfaya gömülü JSON'da (__NEXT_DATA__, application/json, window.__*_STATE__) rol alanlı kullanıcı nesneleri; rol alanıyla birlikte e-posta/telefon/hash/token alanı varsa high (sadece alan ADLARI kaydedilir).
Kaçırabilir: rolleri sadece sayfa açıldıktan sonraki API yanıtında gönderen uygulamalar; "Yönetici" gibi kullanıcıya yönelik etiketler bilinçli olarak sayılmaz.

## web.links.dead_or_inconsistent_nav

Yakalar: nav/header/footer'da href'siz, "#" veya javascript: linkler (açılır menü/modal tetikleyicileri hariç) ve link listesinde kardeşleri link olan ama kendisi link olmayan 1-3 kelimelik öğeler (sütun başlıkları, telif ve lisans satırları hariç); diğer sayfaların footer'ında olup ana sayfada olmayan yasal/destek linkleri (ana sayfa SSS/iletişim bölümünü başlığıyla kendisi taşıyorsa o kategori eksik sayılmaz).
Kaçırabilir: JS ile tıklama dinleyicisi eklenmiş (HTML'de iz bırakmayan) öğeler yanlış pozitif verebilir; link hedefinin çalışıp çalışmadığı (404) Faz 1'de kontrol edilmez.

## web.conversion.cta_targets_login

Yakalar: ana sayfada link hedeflerini son yol parçası veya ?mode= değerine göre giriş/kayıt olarak sınıflandırıp menüde sadece giriş olmasını, son section'daki ilk CTA'nın girişe gitmesini veya belirgin CTA'ların (btn/cta/primary class'lı, hero ve son section linkleri) çoğunun girişe gitmesini; hiç kayıt yolu ve kayıt formu yoksa info.
Metni hem giriş hem kayıt diyen link ("Sign in/up", "Log in or sign up", "Giriş / Kayıt") kayıt yolu sayılır; ana sayfada kurulum dosyası (.dmg/.exe/.deb...) veya uygulama mağazası linki varsa (indirilen uygulama) "kayıt yolu yok" bulgusu üretilmez.
Kaçırabilir: giriş ve kaydı aynı sayfada sekme olarak sunan siteler (/auth gibi nötr yollar sınıflandırılmaz) ve CTA'ları JS ile yönlendiren butonlar.

## web.conversion.empty_public_listing

Yakalar: URL'si dizin/liste bildiren veya h1'i liste kelimesiyle açılan (ilk iki kelime: "Üyeler", "Explore servers"; "Know what users do." gibi slogan sayılmaz) (keşfet, üyeler, profiller, sunucular, ürünler, yorumlar...) indekslenebilir sayfalarda en büyük tekrarlanan kart grubunun 6'dan az olması, 20'nin altındaki "12 üye" gibi görünür sayaçlar ve "henüz hiç ... yok" boş durum metinleri.
Kaçırabilir: listeyi tamamen JS ile sonradan yükleyen sayfalar (0 öğe ve boş durum metni yoksa bulgu üretilmez) ve kart yapısı tekrarlanmayan özel tasarımlar; noindex sayfalar vitrin sayılmaz.

## web.funnel.manual_payment

Yakalar: aynı sayfada fiyat varken satın alma yolunun e-posta (metni satın alma diyen `mailto:` bağlantısı) ya da talimatla geçen elle ödeme yöntemi olması (Zelle, Venmo, banka havalesi, IBAN, EFT, Papara...); taranan sayfaların hiçbirinde Stripe, Paddle, Lemon Squeezy, Gumroad, PayPal, iyzico, PayTR gibi bir ödeme sağlayıcısı veya App Store / Google Play / Microsoft Store linki yoksa.
Kaçırabilir: ödeme bilgisini form gönderiminden sonra e-postayla yollayan siteler; ödeme sağlayıcısı yalnızca uygulamanın içinde olan ürünlerde bulgu yanlış olabilir.

## web.conversion.keyword_stuffing

Yakalar: nav/header/footer hariç en az 100 kelimelik sayfalarda 3-6 kelimelik bir öbeğin en az 4 kez ve metnin %3'ünden fazlasını oluşturacak sıklıkta geçmesi (sadece marka adından oluşan öbekler, yarısı ya da fazlası sayı olan öbekler, aynı yapıda 6+ kardeş satırdan oluşan veri listeleri ve `figure`/`role=img`/`aria-hidden` içinde çizilmiş grafik etiketleri hariç); meta keywords'te 10'dan fazla giriş veya aynı kelimeyi paylaşan 4+ varyant ek bilgi olarak yazılır.
Kaçırabilir: aynı fikri farklı kelimelerle tekrarlayan doldurma ve 100 kelimeden kısa sayfalar (fiyat kartları gibi doğal tekrarlar için bilinçli sınır).

## web.conversion.value_proposition (Faz 2, LLM)

Faz 1'de kayıtlıdır ama çalışmaz (`phase = 2`, LLM istemcisi bağlı değil). Kod: `apps/api/src/launchcheck/checks/conversion/llm/`.

**Girdi** (`ValuePropositionInput`, sadece ana sayfadan): url, title, meta description, meta keywords, h1-h3 başlıkları, ilk ekran (hero) metni, CTA metinleri ve hedefleri, nav ve footer link metinleri, meta bayrakları (is_ugc, has_login, is_dating_or_matching, collects_special_category_data, has_public_community).

**Rubrik** (her madde 0-2 puan + kısa gerekçe + somut öneri):

1. **what** — Ürünün ne yaptığı ilk ekranda 1 cümlede anlaşılıyor mu?
2. **who** — Hedef kitle belli mi?
3. **why** — Rakiplere veya mevcut alternatife göre farkı söyleniyor mu? Meta keywords/title'da rakip/alternatif sinyali ("alternatif", "alternative", "vs", rakip marka) var ama görünür metinde fark anlatılmıyorsa `positioning_hidden_in_meta`.
4. **trust** — Arkasında kim olduğu (şirket/kişi), verinin nerede tutulduğu, sosyal kanıt.
5. **single_action** — İlk ekranda tek ve net bir birincil CTA var mı?
6. **pricing** — Ücretli plan varsa fiyat ana sayfadan 1 tıkla ve sunucu HTML'inde görülebiliyor mu?
7. **consistency** — Marka/şirket bilgisi, iddialar ve sayılar sayfalar arasında çelişiyor mu?

**Çıktı** (`ValuePropositionOutput`, JSON):

```json
{
  "scores": { "what": { "score": 0, "reason": "...", "suggestion": "..." } },
  "findings": [
    {
      "rubric_item": "why",
      "severity": "high | medium | low | info",
      "evidence_text": "girdide AYNEN geçen metin",
      "suggestion": "...",
      "rewrite_example": "önerilen başlık/alt başlık",
      "needs_verification": false,
      "positioning_hidden_in_meta": false
    }
  ]
}
```

**Uydurmaya karşı kurallar:** LLM sadece verilen metne dayanır, dış bilgi kullanmaz; piyasa/rakip bağlamı gerektiren yorumlar `needs_verification: true` ("doğrulanmalı"); öneri metninde rakip marka adı varsa "(marka hukuku açısından kontrol et)" notu. Şemaya uymayan çıktı reddedilir; `evidence_text`'i girdide geçmeyen bulgular atılır.

## web.content.framework_leftovers

Yakalar: ana sayfa ana içeriğinde (nav/header/footer hariç) Vite/CRA/Next.js/Lovable/Bolt şablon cümleleri (sunucu HTML'i boş SPA'larda aynı cümleler JS bundle'ında), varsayılan `<title>` ("Vite + React + TS", "Create Next App", "vite_react_shadcn_ts"...) ve açıklamalar, Lovable `author`/`twitter:site` etiketleri, aracın alan adındaki og:image, `/vite.svg`·`/next.svg`·`/vercel.svg` ikonları ve hash'i bilinen varsayılan favicon'lar.
Kaçırabilir: hash'i listede olmayan eski şablon sürümlerinin favicon'ları, metni biraz değiştirilmiş şablon sayfaları ve listede olmayan araçlar; kod bloklarında (`pre`, cümleyi tek başına taşıyan `code`) geçen şablon metni ve aracın kendi sitesi bilinçli olarak sayılmaz.

## web.meta.viewport_missing

Yakalar: ana sayfa ve taranan iç sayfalarda `meta[name=viewport]` yokluğu, sayısal sabit `width`, `device-width` olmayan genişlik ve yakınlaştırma engeli (`user-scalable=no/0` veya `maximum-scale` < 2); anahtar/değerler büyük-küçük harf ve boşluk duyarsız okunur.
Kaçırabilir: viewport'u JS ile sonradan ekleyen sayfalar (yanlış pozitif) ve etiketi doğru olup CSS'i sabit genişlikli olan sayfalar (Faz 2'de tarayıcıyla ölçülür).

## web.secrets.db_connection_string / apk.secrets.db_connection_string

Yakalar: JS bundle/inline script (web) veya APK string kaynaklarında kullanıcı adı + şifre içeren `postgres://`, `mysql://`, `mariadb://`, `mongodb(+srv)://`, `redis(s)://`, `amqp(s)://` adresleri; yönetilen DB servisleri (Supabase, Neon, PlanetScale, MongoDB Atlas, Upstash, Railway, Render, Aiven, RDS, CockroachDB) critical, diğer herkese açık host'lar high. Kanıtta şifre, kullanıcı adı ve tam host yok; sadece tür, kayıtlı alan adı ve şifre uzunluğu.
Kaçırabilir: parçalara bölünerek birleştirilen adresler ve şifresi ayrı değişkende duran bağlantılar (o durumda şifre `leaked_key` desenlerine de uymayabilir); yer tutucu şifreler, 6 karakterden kısa veya kullanıcı adıyla aynı şifreler ve yerel host'lar (localhost, docker servis adları, .local/.internal/.test) bilinçli olarak sayılmaz (yereller `meta.local_db_strings`).

## web.secrets.leaked_key / apk.secrets.leaked_key — Ek Paket 1 desenleri

Yakalar (ek): Hugging Face, Mapbox secret (`sk.`), Slack token ve webhook, Discord webhook, Telegram bot token, Mailgun, Cloudinary URL (kanıtta API secret yok), npm token; bağlamlı olarak iyzico (aynı dosyada 2000 karakter yakınında "iyzico/iyzipay" varsa; `sandbox-` → medium) ve PayTR merchant key/salt. kind=stripe_* bir Clerk anahtarı da olabilir (Clerk aynı `sk_live_`/`sk_test_` önekini kullanır).
Kaçırabilir: bağlam kelimesi farklı dosyada olan iyzico/PayTR anahtarları ve değişken adı farklı yazılmış (`apiSecret` gibi) anahtarlar; Mapbox public token (`pk.`) bilinçli olarak sayılmaz.

## web.files.api_docs_exposed

Yakalar: `LC_WEB_API_DOC_PATHS` yollarında kökünde `openapi`/`swagger` + `paths` olan JSON (kesilmişse ilk 4 KB'ta imza) veya `swagger-ui`/`SwaggerUIBundle`/`redoc` içeren HTML; HTML sayfadaki aynı origin spec adresi 1 ek istekle okunur. İstenen yolu sayfaya yansıtan "bulunamadı" sayfalarında (`lang="swagger-ui.html"`) yansıyan yol çıkarıldıktan sonra işaret aranır. Güvenlik şeması yok + admin/internal/debug/users/delete/export/upload yolları → high.
Kaçırabilir: listede olmayan yollarda (ör. `/api/v2/docs`) veya giriş arkasında duran dokümanlar ve GraphQL introspection (Faz 3); pazarlama `/docs` sayfaları bilinçli olarak sayılmaz.

## web.files.dev_files_exposed

Yakalar: içeriği doğrulanan `.npmrc` (token varsa, critical), `phpinfo.php`/`info.php` (high), `docker-compose.yml/.yaml` (`services:` satırı, medium; sadece servis adları kaydedilir), `.DS_Store`, `.vscode/settings.json`, `.idea/workspace.xml`, `.firebaserc` (low). SPA catch-all ve rastgele yol (baseline) yanıtıyla aynı içerik elenir.
Kaçırabilir: listede olmayan geliştirme dosyaları ve sunucunun 403 ile gizleyip başka yoldan sunduğu dosyalar; token içermeyen `.npmrc` bilinçli olarak raporlanmaz.

## apk.manifest.example_package

Yakalar: `com.example` ad alanındaki paketler (Play reddeder, high) ve `com.mycompany`, `com.yourcompany`, `com.company`, `com.test`, `com.demo`, `io.flutter` şablon ad alanları (low); önek tam segment olarak eşleşir (`com.examplecorp` sayılmaz).
Kaçırabilir: listede olmayan şablon adları (ör. `com.myapp.app`); manifest okunamadıysa bulgu üretilmez.

## web.funnel.annual_discount_mismatch

Yakalar: ana sayfada veya zaten çekilmiş fiyat sayfasında, aynı plandaki aylık ve yıllık fiyatın, yazılan yüzdeyi veya "N ay bedava" iddiasını 2 puandan fazla şaşırması. Yıllık fiyat toplam da olabilir, "aylık karşılık, yıllık faturalanır" da.
Kaçırabilir: fiyatı yalnızca JS ile basan sayfalar, dönem kelimesi yazılmamış fiyatlar, bir kartta birden fazla aylık fiyat olduğu için eşleşmesi bırakılan planlar, taranmayan iç sayfalardaki fiyatlar.

## web.trust.personal_contact_only

Yakalar: ücretli üründe (fiyat, kısa öğede plan sözü veya Stripe/Paddle/Lemon script'i) görünen tek e-posta serbest posta servisindeyse; alan adı adresi, iletişim formu ve şirket adı yoksa. Kanıtta yalnızca alan adı durur.
Kaçırabilir: adresi resimde gösteren sayfalar, gövde paragrafına gömülü ve footer'da olmayan gerçek iletişim adresleri, iletişim sayfası collector'ın çekmediği bir yoldaysa oradaki form.

## Faz 2 — render modülü (gerçek tarayıcı)

Ana sayfa + Faz 1 sayfaları + render sonrası menü/iç linkler (en fazla 25), her biri mobil (375×812) ve masaüstünde (1440×900); ana sayfa ve en fazla 2 kilit sayfa (fiyat > kayıt > ürün > ilk menü linki) ayrıca 320/768/1024 genişliklerinde ölçülür. Ölçümler sayfa içinde yapılır; storage ve çerez değerleri sayfadan hiç çıkmaz. Bot doğrulama sayfası gelirse modül çalışmaz (`meta.deep_blocked`).

### web.render.js_runtime_errors
Yakalar: yakalanmamış istisnalar ve `console.error` mesajları (kaynak yükleme ve CORS mesajları hariç; onlar failed_requests'te; bot doğrulama widget'ı yükleyen sayfada `%c` ile başlayan gizli biçimli satırlar sayılmaz), sayılar/URL'ler normalize edilerek tekilleştirilir; ana sayfa veya fiyat/kayıt sayfasındaysa high.
Kaçırabilir: sadece kullanıcı etkileşiminden (tıklama, form) sonra oluşan hatalar; sadece belirli tarayıcı/cihazlarda oluşan hatalar.

### web.render.failed_requests
Yakalar: sitenin kendi alan adına giden 4xx/5xx ve ağ hataları, herhangi bir host'a giden fetch/xhr (API) hataları, CORS hataları (console mesajıyla eşleştirilir); API isteği başarısızsa high.
Oturum/kimlik uç noktalarının (`/session`, `/me`, `/auth`, `/user`...) giriş yapılmadan verdiği 401 ve üyeye özel içerik uç noktalarının (`/premium`, `/members-only`...) 401/402/403'ü sayılmaz; Cloudflare Web Analytics ve AdSense ölçüm istekleri de ölçüm servisi sayılır.
Kaçırabilir: oturum gerektiren diğer API'ler (giriş yapılmadığı için 401 normaldir ve 4xx olarak görünür; yanlış pozitif olabilir), ölçüm/reklam servisleri ve bot doğrulama servisleri (Cloudflare Turnstile, hCaptcha; bilinçli olarak hariç), görseller (broken_images'ın işi), bizim proxy'mizin engellediği iç adresler.

### web.render.spa_deep_link_404
Yakalar: ana sayfada linki olan bir iç sayfa doğrudan açılınca 404 dönüyor ama ana sayfadan tıklanınca adres değişip içerik (≥10 kelime) çiziliyorsa.
Kaçırabilir: ana sayfada linki olmayan sayfalar; tıklamayla açılması bir kullanıcı etkileşimi (menü açma vb.) gerektirenler.

### web.render.visible_junk_text
Yakalar: görünür, 60 karakterden kısa metin düğümlerinde `undefined`, `NaN`, `null`, `[object Object]`, `{{ }}`, `Invalid Date` (kod/pre/textarea ve belge cümlesindeki değer adı hariç: "can be null", "returns undefined"; büyük-küçük harf duyarlı, kelime sınırlı).
Kaçırabilir: uzun cümlelerin içine düşmüş değerler (yanlış pozitifi önlemek için bilinçli) ve sadece etkileşimden sonra görünen alanlar.

### web.render.broken_images
Yakalar: yüklenmesi biten ama `naturalWidth = 0` olan görseller (data: URI ve gizli görseller hariç); ilk ekranda ve geniş ise (hero) medium.
Kaçırabilir: lazy-load ile hiç yüklenmemiş görseller (henüz tamamlanmadığı için) ve CSS arka plan görselleri.

### web.mobile.horizontal_overflow
Yakalar: 320/375 px'te layout viewport genişliği (`clientWidth`) 4 px'ten fazla aşılıyorsa; sorumlu en dış öğeler (overflow-x hidden/auto kapsayıcı içindekiler hariç).
Kaçırabilir: sadece etkileşimle açılan öğelerin taşması; viewport etiketi olmayan sayfalar (sayfa 980 px'te çizilir, viewport_missing'in konusu).

### web.mobile.overlapping_elements
Yakalar: kendi metni olan veya metinli etkileşimli görünür öğelerden ikisinin kesişimi küçük olanın alanının yarısından fazlaysa (iç içe öğeler, fixed/sticky katmanlar, `aria-hidden`/`role=img`/`svg` içindeki metin, metni boş link/düğme, kapalı `<details>` içeriği, yüksekliği 0 olan `overflow:hidden` kutunun kestiği kapalı akordeon cevapları, ölçüm anında süren (sonlu) animasyonlardaki öğeler; tek satıra kesilen (truncate/line-clamp) metin kendi kutusuyla sınırlanır; aynı metnin aynı yerdeki iki kopyası, harf/rakam içermeyen etiketler, görünür metni ve resmi olmayan tıklama alanları ve kartının %80+'ını kaplayan mutlak konumlu "stretched link" ile kart içeriği hariç; satır içi öğede satır kutuları ayrı ayrı, etkileşimsiz öğede kendi metin satırlarının kutuları karşılaştırılır); aynı öğe çifti tüm sayfalarda bir kez sayılır.
Kaçırabilir: metni görsel olarak üst üste binen ama kutuları kesişmeyen durumlar (ör. negatif harf aralığı); bilinçli tasarlanmış üst üste rozetler yanlış pozitif olabilir.

### web.mobile.cta_below_fold
Yakalar: mobil ana sayfada menü dışındaki ilk "btn/cta/primary" sınıflı veya hero içindeki eylem öğesinin üst kenarı ilk ekranın altındaysa (ilk ekrandaki bir öğeye geri dönen `#` linkleri aday sayılmaz).
Kaçırabilir: CTA'sı bu sınıf adlarını kullanmayan ve hero dışında duran sayfalar (CTA bulunamazsa bulgu üretilmez).

### web.mobile.tap_targets_small
Yakalar: mobilde 24×24 px'ten küçük en az 3 tıklanabilir öğe olan sayfalar (cümle içindeki satır içi linkler WCAG istisnası gereği hariç; alt piksel yuvarlaması için 23,5 px ve üstü yeterli sayılır).
Kaçırabilir: yeterince büyük ama birbirine çok yakın hedefler (aralık ölçülmez).

### web.ux.custom_404_missing
Yakalar: Faz 1'in rastgele yolu render edildiğinde nginx/Apache/Express/Vercel/Netlify/IIS/Firebase Hosting/GitHub Pages varsayılan sayfası veya 15 kelimeden kısa ve ana sayfa linki olmayan sayfa.
Kaçırabilir: 200 ile ana sayfayı gösteren SPA'lar (soft 404; bu check'in konusu değil) ve varsayılan sayfası listede olmayan sunucular.

### web.ux.offline_breaks_page
Yakalar: ana sayfa yüklendikten sonra bağlantı kesilip en fazla 2 menü linkine tıklanınca boş ekran veya sonsuz yükleme göstergesi kalıyorsa (hata/çevrimdışı mesajı varsa sorun yok).
Kaçırabilir: verisini önbellekten gösteren sayfalar; klasik (her tıklamada sayfa yüklenen) sitelerde tarayıcının kendi çevrimdışı sayfası çıktığı için bilinçli olarak raporlanmaz.

### web.security.token_in_web_storage
Yakalar: localStorage/sessionStorage'da JWT içeren (JSON içinde gömülü olanlar dahil) veya adı token/auth/session/jwt/access/refresh geçen, 16 karakterden uzun değerler; JWT 30 günden uzun geçerliyse high. Sadece anahtar adı, uzunluk ve kalan gün kaydedilir.
Kaçırabilir: giriş yapılmadan oluşmayan oturumlar (Faz 1-2 giriş yapmaz; Faz 4'te test hesabıyla) ve IndexedDB'de tutulan token'lar.

### web.security.insecure_cookie_flags
Yakalar: sitenin kendi alan adındaki, adı oturum benzeri (sess/sid/auth/token/jwt/login/remember/_session) çerezlerde HttpOnly eksikliği, HTTPS sitede Secure eksikliği, Secure'suz SameSite=None (ölçüm çerezleri hariç).
Kaçırabilir: giriş yapınca oluşan çerezler ve adı oturum belli etmeyen çerezler.

### web.security.client_only_admin_route
Yakalar: Faz 1 bundle'larında ve tarayıcının yüklediği aynı origin JS'lerde geçen `/admin`, `/yonetim`, `/panel`, `/backoffice`, `/dashboard/admin`, `/cms` rotaları açılınca (tıklama yok) giriş formu ve login yönlendirmesi olmadan "admin/yönetim/dashboard" başlığı + tablo veya sil/düzenle düğmeleri görünüyorsa high; sadece başlık varsa info ("Faz 3'te doğrulanacak").
Kaçırabilir: farklı adlandırılmış yönetim rotaları; veriyi sadece giriş sonrası API'den yükleyen paneller (boş iskelet görünür, info'ya düşer).

### web.security.sourcemap_tree_exposed
Yakalar: Faz 1'in açık bulduğu map dosyalarının `sources` dizisinden kaynak dosya yolları (node_modules hariç, en fazla 50 örnek + toplam); Faz 1 bulgusunu `escalated` yapar.
Kaçırabilir: map'te `sources` alanı 1 MB'tan sonra başlıyorsa (alan genelde başta olduğu için nadir).

### web.render.privacy_missing
Yakalar: tarayıcının çizdiği sayfalarda gizlilik linki (adres, link metni, banner etiketi veya iubenda/termly) yoksa. Faz 1 aynı bulguyu verdiyse ikincisi yazılmaz. Ödeme veya hesap açma yoksa önem low, varsa medium.
Kaçırabilir: tıklanınca DOM'a sonradan eklenen banner, resmi okunamayan link, açılmayan iç sayfada duran tek link.

### web.render.terms_missing
Yakalar: çizilen sayfalarda kullanım şartları linki (adres veya metin) yoksa. Faz 1 aynı bulguyu verdiyse ikincisi yazılmaz. Önem low kalır.
Kaçırabilir: tıklanınca DOM'a eklenen metin, açılmayan sayfadaki tek link, yalnızca "legal" yazıp kullanım şartı olmayan bir menü başlığı dışında bırakılan `/legal` + "Privacy" çifti (o privacy'dir).

### web.conversion.header_cta_offsite
Yakalar: ana sayfa header'ındaki vurgulu düğmelerin hepsi topluluk veya sosyal alana gidiyorsa ve header'da kayıt, deneme, indirme veya kurulum hedefi yoksa. Discord OAuth ve `/install` kurulum sayılır, davet linki sayılmaz. Adresi olmayan JS düğmesi (tema, arama, menü) vurgu kuralına girmez; metni başlangıç sayılırsa yine bulguyu düşürür.
Kaçırabilir: vurgusu yalnızca hover renginde olan düğme, header yerine sabit bir çubukta duran ve `header`/`nav` dışında kalan düğme, ölçüm anında henüz çizilmemiş menü.

### web.trust.social_proof_missing
Yakalar: render edilen sayfada görünür fiyat var (`sd.prices` veya huni fiyat özeti) ama yorum kelimesi, yıldız, AggregateRating/Review, sayılı "kullanıcı / trusted by" kalıbı, adlı blockquote veya Trustpilot/G2/Product Hunt/YC rozeti yoksa. Logo şeridi başlığı ("Used by people at", "Trusted by agents at") sayı olmadan da kanıttır. Yıldız yalnızca üç ve fazlası yan yana ya da puanla ("4.8 ★") kanıttır; tek yıldız ikondur. Ürün ekranı taklidi (`role=img`, `aria-hidden`, `svg`) içindeki alıntı ve etiketler sayılmaz. "reviews/ratings" yalnızca başlıkta sayılır; metindeki "review" fiili kanıt değildir. Karşılaştırma sayfalarındaki (`/compare`, `/vs/...`, `x-vs-y`, `/alternatives`) rakip fiyatları sayılmaz. Ana sayfa ve yolu fiyat/ürün diyen sayfalar dışındaki fiyatlar, sitede başka ücretli sinyal yoksa (demo/örnek tutar) sayılmaz. İki ve daha fazla fiyatta medium, tek fiyatta low.
Kaçırabilir: ölçümden sonra yüklenen yorum widget'ı, yalnızca görseldeki logo şeridi, sayının yazıyla yazıldığı "binlerce kullanıcı" cümlesi.

### Faz 1 doğrulama kuralları (render)

- `web.render.empty_server_html` → render sonrası ana içerik kelime sayısı sunucu HTML'inin 3 katından fazlaysa `confirmed`.
- `web.render.route_serves_root_shell` → render sonrası title, h1 veya canonical sayfaya özgü hâle geliyorsa `confirmed`.
- `web.meta.og_missing` → ana sayfa render edildiyse `confirmed` (paylaşım botları JS çalıştırmaz; JS ile eklenen etiket sorunu çözmez).
- `web.files.sourcemap_exposed` → map'lerden kaynak ağacı okunabildiyse `escalated`.
- `web.meta.viewport_missing` (eksik / sabit / cihaz genişliği yok) → mobilde layout genişliği cihaz genişliğine eşitse (etiket JS ile ekleniyor) `refuted`, değilse `confirmed`; sadece zoom engeli varsa karar verilmez.
- `web.bundle.localhost_urls` → sayfa render sırasında localhost/LAN adresine gerçekten istek attıysa (proxy engelledi) `escalated`, atmadıysa `confirmed`.

## Faz 2 — hız modülü (Lighthouse + CrUX)

Lighthouse 13 (mobil: simüle yavaş 4G + 4× CPU) ana sayfada 3 kez mobil + 1 kez masaüstü, render modülünün bulduğu kilit sayfada (fiyat > kayıt > ürün > ilk menü linki) 3 kez mobil çalışır; ortanca alınır. Chromium'u biz başlatırız (render ile aynı güvenlik bayrakları, tüm trafik egress proxy'den); Lighthouse `--port` ile bağlanır. CrUX (Google'ın gerçek kullanıcı verisi, p75) sırasıyla sayfa/telefon → origin/telefon → origin/tüm cihazlar sorgulanır. Kanıttaki "tahmini kazanç" değerleri Lighthouse'undur. Bütçe yetmeyecekse yeni ölçüm başlatılmaz; aynı adres 2 kez başarısız olursa (zaman aşımı, NO_FCP, 4xx/5xx ana belge — bot doğrulaması dahil) tekrar denenmez.

### web.perf.lcp_slow
Yakalar: saha verisi varsa CrUX p75 LCP'si, yoksa ölçülen sayfaların en kötü laboratuvar ortancası Google sınırlarına göre (> 2,5 sn medium, > 4 sn high); kanıta LCP'ye en çok kazanç sağlayacak Lighthouse önerileri (önbellek hariç, ilk ziyarette etkisiz).
Kaçırabilir: sadece başka sayfalarda (ölçülmeyen) yavaş olan siteler; laboratuvar ölçümü tek konumdan ve sabit ağ benzetimiyle yapılır, gerçek kullanıcı dağılımını yansıtmaz (saha verisi bunun için önceliklidir).

### web.perf.cls_high
Yakalar: saha CrUX p75 CLS'si veya laboratuvar ortancası (> 0,1 medium, > 0,25 high).
Kaçırabilir: kullanıcı kaydırınca/etkileşince oluşan kaymalar laboratuvarda görülmez (saha verisi görür).

### web.perf.inp_slow
Yakalar: sadece CrUX p75 INP (> 200 ms medium, > 500 ms high).
Kaçırabilir: CrUX'ta yer almayan (az trafikli) siteler — bu durumda check "geçti" sayılmaz, `checks_skipped` olur.

### web.perf.blank_screen_long
Yakalar: max(simüle FCP, filmstrip'te ilk anlamlı kareye kadar gözlenen süre) > 3 sn; kare "boş" sayılırsa baskın renkten belirgin farklı pikseller %1,5'in altındadır (beyaz ekran, ortada küçük yükleniyor işareti). Ana sayfaysa kanıtta filmstrip asset'i.
Kaçırabilir: tek renk büyük bir arka plan + küçük logo gibi "yarı boş" ilk ekranlar (içerik sayılabilir); iki alt sınırın büyüğü kullanıldığı için gerçek mobil süre daha uzun olabilir (bilinçli: yanlış pozitif üretmemek için).

### web.perf.unused_js
Yakalar: Lighthouse coverage'ına göre açılışta çalışmayan JS > %50 ve > 200 KB (sayfaların en kötüsü); dosyalar üçüncü taraf işaretiyle.
Kaçırabilir: etkileşimde kullanılacak kod da "kullanılmayan" sayılır (Lighthouse'un sınırı); bu yüzden eşik yüksek tutuldu.

### web.perf.oversized_images
Yakalar: Lighthouse `image-delivery-insight` toplam tasarrufu ≥ 100 KB (gösterilenden büyük, eski format, sıkıştırma) veya ≥ 3 boyutsuz (width/height'sız) görsel; kanıtta gerçek ve gösterilen boyut.
Kaçırabilir: lazy-load ile ilk açılışta yüklenmeyen görseller ve CSS arka plan görsellerinin bir kısmı.

### web.perf.no_compression_or_cache
Yakalar: aktarılan boyutu gerçek boyutunun ≥ %90'ı olan ≥ 10 KB'lık metin dosyaları (JS/CSS/HTML/JSON/SVG; toplam ≥ 30 KB) ve sitenin kendi alan adındaki, önbellek süresi 1 günden kısa statik dosyalar (toplam ≥ 100 KB; üçüncü taraflar hariç).
Kaçırabilir: zaten küçültülmüş ve sıkıştırması az kazandıran dosyalar (sıkıştırılmamış olsalar da oran eşiği yakalar); CDN'in sadece bazı bölgelerde önbelleklediği dosyalar.

### web.perf.heavy_third_party
Yakalar: ana sayfanın ortanca mobil ölçümünde başka alan adlarından (Lighthouse varlık gruplaması) gelen kodun toplamı > 500 KB veya ana thread süresi > 1 sn; en ağır 5 servis.
Kaçırabilir: aynı şirketin farklı alan adındaki kendi CDN'i üçüncü taraf sayılabilir (yanlış pozitif); sadece etkileşimle yüklenen widget'lar.

## Faz 2 — dış görünürlük modülü (crt.sh, DNS, Wayback, RDAP, sertifika)

Beş parça paralel çalışır: alt alan adları (crt.sh sertifika kayıtları → DNS), e-posta DNS'i, Wayback arşivi, RDAP, TLS sertifikası. Bir parçanın servisi hata verirse, zaman aşımına uğrarsa veya global hız sınırına takılırsa sadece o parçanın check'leri atlanır (`checks_skipped`, raporda "geçti" sayılmaz). Hedef ortak barındırmadaysa (Public Suffix List'in private bölümü veya `LC_DEEP_SHARED_HOST_SUFFIXES`: x.vercel.app, x.lovable.app...) alan adı platformundur. Bu durumda sadece Wayback çalışır; başka kullanıcıların uygulamaları asla taranmaz. Hedefe ve alt alan adlarına sadece normal ziyaretçi GET'i gider.

### web.external.forgotten_subdomain
Yakalar: crt.sh'taki adlardan DNS'i herkese açık IP'ye çözülen en fazla 8 alt alan adında (staging/dev/admin/eski/yedek... önce) Faz 1'in dosya, anahtar, localhost ve HTTPS check'lerinin bulduğu sorunlar; ana sayfası 4xx/5xx dönen API alt alan adlarında da dosya/HTTPS check'leri çalışır. Önem: alt bulguların en yükseği; sadece `noindex` (staging için doğru davranış) bulgu üretmez.
Kaçırabilir: sertifikası hiç alınmamış (sadece HTTP) veya wildcard sertifikanın arkasındaki adlar (crt.sh'ta görünmez); 8'den fazla canlı alt alan adı olan sitelerde öncelik dışı kalanlar.

### web.external.subdomain_takeover_risk
Yakalar: CNAME zinciri parmak izi listesindeki bir servise (can-i-take-over-xyz, CC BY 4.0) yönelen ve servisin "proje/uygulama yok" sayfasını döndüren veya CNAME hedefi NXDOMAIN olan (Azure, Elastic Beanstalk gibi) adlar. Kaynakta "Edge case" olan servisler (GitHub Pages, Heroku, Netlify, Vercel...) medium, "Vulnerable" olanlar high.
Kaçırabilir: listede olmayan servisler (Cloudflare Pages, Render, Fly.io: doğrulanmış parmak izi yok), A kaydıyla bırakılmış eski bulut IP'leri, crt.sh'ta görünmeyen adlar.

### web.external.email_spoofing
Yakalar: MX var ve SPF yok / `+all` / DMARC yok / `p=none` → high; birden fazla SPF kaydı veya 10 DNS sorgusu sınırını aşan SPF (include zinciri sayılır) → medium; MX yoksa (null MX dahil) aynı eksikler → low. `-all`/`~all` + DMARC quarantine/reject yanlış alarm vermez.
Kaçırabilir: DKIM (seçici adı bilinmeden sorgulanamaz) ve DMARC'ın `sp=`/`pct=` ayrıntıları; e-postayı alt alan adından gönderen siteler (sadece kayıtlı alan adına bakılır).

### web.external.archived_sensitive_paths
Yakalar: Wayback CDX'te (statü 200, en fazla 5000 satır) `.env`, `.git/HEAD|config`, `.sql`, yedek arşivleri (backup/yedek/dump/db + zip/tar/gz/bak), hassas yapılandırma dosyaları, phpinfo ve API dokümanı yolları. En fazla 15 tanesi şimdi sorgu dizesi olmadan tekrar istenir ve Faz 1'in içerik doğrulamasından geçer (SPA catch-all elenir): hâlâ açık → high, artık yok → info ("o dönemki anahtarları değiştirdin mi?").
Kaçırabilir: arşivlenmemiş veya robots.txt ile arşivden çıkarılmış yollar; denenen 15 yolun dışında kalanlar (raporda gösterilmez çünkü şu anki durumları bilinmiyor). `/admin` ve `/api/` yolları bilinçli olarak alınmadı (aşağıda decisions).

### web.external.domain_expiry_soon
Yakalar: RDAP `expiration` tarihi < 30 gün → high, < 60 gün → medium; süresi dolmuşsa high.
Kaçırabilir: RDAP sunmayan uzantılar (ör. .tr: check atlanır) ve otomatik yenilemesi açık alan adları (bitişe yakın görünür ama yenilenecektir: metin bunu kontrol ettirir).

### web.external.cert_expiry_soon
Yakalar: sitenin 443 portundan alınan sertifikanın kalan süresi; eşikler min(14 gün, ömrün %20'si) → high ve min(30 gün, ömrün %30'u) → medium. Bu sayede 90/45/6 günlük otomatik sertifikalar normal yenileme penceresinde alarm vermez.
Kaçırabilir: alt alan adlarının ve CDN'in farklı bölgelerdeki sertifikaları (sadece hedef host, tek IP); geçersiz sertifika burada değil Faz 1 HTTPS check'lerinde.

## Faz 2 — link, meta ve yapılandırılmış veri modülü

Ağ şeridinde dış görünürlükten sonra çalışır. Linkler render modülünün gezdiği sayfalardan gelir; render verisi yoksa Faz 1'in sunucu HTML'inden. İstekler sorgu dizesi olmadan atılır (HEAD, desteklenmezse küçük gövdeli GET); oturum kapatma, sepete ekleme gibi durum değiştiren yollar (`LC_DEEP_LINKS_SKIP_PATH_WORDS`) ve indirilebilir dosyalar istenmez. Aynı host'a saniyede en fazla 1 istek gider. Altı parça bağımsızdır; tamamlanamayan parçanın check'i atlanır (`checks_skipped`).

### web.links.broken_internal
Yakalar: taranan sayfalardaki iç linklerden 404/410/5xx dönenler (en fazla 100; menüdekiler önce). Render'ın zaten açtığı sayfaların durumu tekrar istenmez. 401/403/429 ve bot doğrulaması "bilinmiyor" sayılır. SPA rotası doğrudan açınca 404 verip tıklayınca açılıyorsa 404'ler `web.render.spa_deep_link_404`'e bırakılır.
Kaçırabilir: her yola 200 dönen SPA'larda "yumuşak 404" (sayfa yok ama durum 200), sadece JS ile üretilen ve DOM'da `<a href>` olmayan linkler, ilk 100'ün dışında kalanlar.

### web.links.broken_external
Yakalar: dış linklerden en fazla 40'ı (menü/footer önce): 404/410, 5xx, alan adı çözülmüyor, bağlantı reddediliyor, TLS hatası.
Kaçırabilir: otomatik ziyaretçiye giriş duvarı / 999 / 429 gösteren siteler (LinkedIn, Instagram, X... `LC_DEEP_LINKS_UNVERIFIABLE_DOMAINS`, hiç kontrol edilmez) ve geçici sunucu hatası veren hedefler (yanlış pozitif olabilir).

### web.links.http_target_no_https
Yakalar: Faz 1 `insecure_http_links` hedeflerine (host başına bir tane, en fazla 20) HTTPS ile bağlanır: el sıkışma başarılıysa "sadece linki düzelt", TLS/bağlantı hatasıysa "hedefte SSL yok". Önem `info` (Faz 1 bulgusu zaten skora girer); doğrulama etiketini belirler.
Kaçırabilir: HTTPS'te farklı içerik/yönlendirme sunan hedefler (sadece bağlantı denenir) ve zaman aşımına uğrayan hedefler (karar verilmez).

### web.links.youtube_unavailable
Yakalar: sayfadaki (render sonrası DOM; iframe, link, lite-youtube) videolar için YouTube oEmbed: 404 → silinmiş/gizli, 401/403 → gömme kapalı (sadece sayfada gömülüyse sorun).
Kaçırabilir: bölge kısıtlamalı veya yaş sınırlı videolar (oEmbed 200 döner), en fazla 15 video; YouTube dışındaki oynatıcılar.

### web.meta.og_image_unreachable
Yakalar: og:image / twitter:image (önce sunucu HTML'i: paylaşım botları JS çalıştırmaz) indirilir: ulaşılamıyor, hata, görsel değil, SVG, 5 MB üstü, göreli adres → medium; 200 px altı veya oran 1.0–2.2 dışı → low.
Kaçırabilir: platforma özgü önbellek sorunları (Facebook eski önizlemeyi tutar), botlara farklı içerik sunan siteler, en fazla 5 farklı görsel.

### web.seo.structured_data_invalid
Yakalar: render sonrası DOM'daki JSON-LD blokları: ayrıştırma hatası, `@context` (schema.org) / `@type` eksik, yaygın türlerde Google'ın zorunlu alanları (Product: name + offers/review/aggregateRating; Offer: price + priceCurrency; FAQPage; BreadcrumbList; Article; Event; Recipe; JobPosting; LocalBusiness: name + address; AggregateRating). CDATA/HTML yorum sarmalayıcıları kabul edilir.
Kaçırabilir: microdata/RDFa hataları (sadece tür adları okunur), Google'ın "önerilen" alanları ve değerlerin doğruluğu (ör. sayfadaki fiyatla tutarlılık).

### web.seo.structured_data_opportunity
Yakalar: en az iki bağımsız sinyal + sitede o türde yapılandırılmış veri yokken: ürün (görünür fiyat + "sepete ekle/satın al" düğmesi), SSS (soru işaretiyle biten ≥3 başlık/summary + SSS başlığı veya ≥3 akordeon), yerel işletme (harita gömmesi + telefon/adres). Kelime listeleri `keywords/{tr,en}.yaml` → `structured_data`.
Kaçırabilir: fiyatı görsel içinde veya düğmesi farklı etiketli mağazalar; harita gömmeyen yerel işletmeler (footer'daki telefon+adres SaaS'ta da olduğu için tek başına yeterli sayılmaz). Organization verisi olan sitelere yerel işletme önerilmez.

### Faz 1 doğrulama kuralı (linkler)
- `web.links.insecure_http_links`: hedeflerin hepsi HTTPS destekliyorsa `confirmed` ("sadece linki düzelt"), en az birinde SSL yoksa `escalated`; hiçbir hedefe karar verilemediyse `not_verifiable`.

## Faz 2 — gizlilik, tedarik zinciri ve erişilebilirlik modülü

Tarayıcı şeridinde render'dan sonra, yeni ve boş bir context'te çalışır. Ana sayfa açılır, hiçbir şeye tıklamadan `LC_DEEP_PRIVACY_OBSERVE_S` (5 sn) ağ istekleri ve çerez ADLARI kaydedilir. Banner varsa "Reddet / Sadece gerekli"ye (yoksa önce "Ayarlar"a) tıklanır, takipçi çerezleri silinir (tercih çerezi kalır), sayfa yenilenip kayıt tekrarlanır. Takipçi: elle tutulan liste (`deep/supply/trackers.yaml`: ad, kategori, çerez kalıpları) + EasyPrivacy alan adları. Birinci taraf istekleri, tag manager yükleyicileri (GTM), Google Consent Mode "reddedildi" ping'leri (`gcs=G1x0`) ve çerezsiz ölçüm/hata izleme araçları (Plausible, Fathom, Cloudflare/Vercel Analytics, Sentry...) takip sayılmaz. Site bot doğrulaması gösterdiyse modül çalışmaz.

### web.privacy.trackers_before_consent
Yakalar: onay mekanizması (görünür banner veya bilinen CMP script'i) VARKEN, ziyaretçi seçim yapmadan takip isteği gönderen veya takipçi çerezi yazan araçlar. Mekanizma yoksa aynı durum `consent_banner_missing`'tir (çift sayılmaz).
Kaçırabilir: sunucu taraflı (first-party proxy, sGTM) takip, 5 sn'den sonra veya kaydırma/etkileşimle başlayan takip, sadece localStorage'a yazan araçlar.

### web.privacy.trackers_after_reject
Yakalar: "Reddet" (ilk katman veya "Ayarlar" sonrası ikinci katman) tıklanıp sayfa yenilendikten sonra yine takip isteği gönderen veya takipçi çerezini yeniden yazan araçlar.
Kaçırabilir: reddetme düğmesi bulunamayan banner'lar (check atlanır, "geçti" sayılmaz), kapalı shadow DOM'daki düğmeler, iç sayfalarda farklı davranan siteler.

### web.privacy.consent_banner_missing
Yakalar: takip aracı çalışıyor ama ne görünür bir çerez banner'ı (sabit/diyalog katman + çerez/KVKK/consent kelimesi + kabul/reddet/ayarlar düğmesi; TR/EN) ne de bilinen bir CMP (`deep/browser/cmps.yaml`) var.
Kaçırabilir: banner'ı sadece belirli ülkelere gösteren siteler (sonuç sunucunun konumuna bağlı; worker AB'de çalışır), çok sıra dışı banner tasarımları (yanlış pozitif verebilir).

### web.security.vulnerable_js_library
Yakalar: tarayıcının yüklediği tüm script'ler + Faz 1 bundle'larında retire.js veritabanı (`uri`, `filename`, `filecontent`, `hashes`) ile tespit edilen ve açığı olan sürümler; önem retire'ın en yüksek önemi (critical → high ile sınırlı).
Kaçırabilir: lisans yorumu küçültülürken silinmiş, bundle içine gömülmüş kütüphaneler; `func` çıkarıcıları (sayfada ifade çalıştırır) bilinçli olarak kullanılmaz; veritabanında olmayan kütüphaneler.

### web.security.risky_third_party_script
Yakalar: kamuya açık olaylarla ele geçirildiği/terk edildiği bilinen CDN alan adlarından (ve alt alan adlarından) yüklenen script'ler (`LC_DEEP_RISKY_SCRIPT_DOMAINS`, her giriş kaynaklı: polyfill.io ve aynı operatörün alan adları, rawgit).
Kaçırabilir: listede olmayan yeni olaylar ve şu an temiz görünen ama sonradan ele geçirilecek CDN'ler (SRI eksikliği ayrı bir konu).

### web.a11y.axe_violations
Yakalar: axe-core (WCAG 2.0–2.2 A/AA etiketleri) ana sayfa + en fazla 4 kilit/menü sayfasında, mobil ve masaüstünde; `serious` → medium, `critical` → high, kural bazında tek bulgu. Faz 1'in aynı konudaki bulgusu varsa (`image-alt` ↔ `img_missing_alt`, `meta-viewport` ↔ `viewport_missing`) kural tekrar sayılmaz.
Kaçırabilir: otomatik araçların göremediği sorunlar (anlamlı alt metin, klavye tuzakları, odak sırası mantığı), `moderate`/`minor` ihlaller, giriş arkasındaki sayfalar.

## Faz 2 — huni yürüyüşü modülü

Tarayıcı şeridinde gizlilikten sonra, yeni bir **mobil** context'te çalışır. Ana sayfadaki birincil CTA'ya tıklanır (menü dışı, form içinde/`submit` olmayan, "sepete ekle / satın al / çıkış" gibi durum değiştirmeyen; `keywords` → `funnel.skip_cta`). Açılan sayfa kayıt formu değilse ve bir giriş sayfasıysa kayıt linkine geçilir. Bulunamazsa render'ın link grafiğindeki kayıt adresleri denenir. Fiyat sayfası da açılır. Her adımda tık sayısı (render'ın iç link grafiğinde BFS), yüklenme süresi (Navigation Timing; SPA geçişinde tıklamadan `load`'a), adres ve mobil ekran görüntüsü kaydedilir. Huni haritası `meta.funnel`'a yazılır: adımlar, her adımdaki bulgular, form özeti, fiyat özeti. **Hiçbir alana yazılmaz, form gönderilmez**; bu, tarayıcı testlerinde sunucu kayıtlarıyla doğrulanır. Kayıt formu bulunamazsa form ve adım check'leri atlanır ("geçti" sayılmaz). Ücretli plan sinyali ve fiyat yoksa fiyat check'leri geçer.

### web.funnel.signup_friction
Yakalar: kayıt formunda 6'dan fazla alan, 4'ten fazla zorunlu alan (`required`, `aria-required` veya `*` ile biten etiket), kart alanı (`cc-*`, kart/cvc adlı alanlar, Stripe/iyzico/PayTR iframe'i), sosyal giriş yok (Google/Apple/GitHub... düğme metni, görsel alt metni veya OAuth adresi). Sadece sosyal giriş eksikse low, diğerleri medium. Kayıt formu; iki şifre alanı, şifre + 2 alan, ya da e-posta + kayıt düğmesi/kayıt adresiyle tanınır. Giriş, arama ve bülten formları elenir.
Kaçırabilir: çok adımlı kayıt sihirbazlarının sonraki adımları (sadece ilk ekran görülür), kapalı shadow DOM'daki formlar, sosyal girişi sadece simgeyle (etiketsiz SVG) gösteren düğmeler.

### web.funnel.too_many_steps
Yakalar: ana sayfadan kayıt formuna 3'ten fazla tık veya yoldaki bir adımın (CTA sayfası, giriş sayfası, kayıt sayfası) 3 sn'den uzun yüklenmesi.
Kaçırabilir: yüklenme süreleri kısıtlamasız ağda ölçülür (gerçek mobil ağda daha yavaş olabilir; hız check'leri Lighthouse ile ayrıca bakar); CTA'nın açtığı modal içindeki ek adımlar.

### web.funnel.mobile_input_types
Yakalar: kayıt formunda türü `email` olmayan e-posta alanları, `tel` olmayan telefon alanları (uygun `inputmode` varsa sorun yok) ve `autocomplete` değeri olmayan e-posta/telefon/ad/şifre alanları.
Kaçırabilir: alan türünü adından/etiketinden çıkaramadığımız alanlar ("Kullanıcı bilgisi" gibi genel etiketler), JS ile maskelenmiş özel giriş bileşenleri.

### web.funnel.price_hidden
Yakalar: ücretli plan sinyali (fiyat sayfası adresi, "premium/abonelik/satın al/pricing/upgrade" kelimeleri veya sitede fiyat) var ama fiyat görünen en yakın sayfa ana sayfadan 2+ tık uzakta ya da hiçbir sayfada fiyat yok. Fiyat yerine "teklif alın / satış ekibiyle görüşün" diyen sayfalarda low. Fiyat sayfası ürünü ücretsiz diyorsa ve hiçbir sayfada fiyat yoksa bulgu yok (bedava ürün).
Kaçırabilir: fiyatı görselde veya PDF'te gösteren siteler (yanlış pozitif olabilir), render'ın açmadığı derin sayfalardaki fiyatlar.

### web.funnel.vat_excluded_price
Yakalar: fiyatın kendi kartında/kapsayıcısında (başka bir fiyatı içermeyen, en fazla 3 üst öğe) "+KDV", "KDV hariç", "KDV dahil değil", "KDV ödeme adımında", "excl. VAT" gibi ifadeler. Sayfanın başka yerindeki ifadeler (SSS, fatura bilgisi) sayılmaz. "KDV dahil" sorun değildir.
Kaçırabilir: KDV'yi sadece ödeme adımında ekleyen ama fiyat sayfasında hiç belirtmeyen siteler (ödeme adımına gidilmez), sadece şirketlere satış yapan siteler (orada KDV hariç olağan; metin bunu açıkça söyler).

## Faz 2 — kıyas modülü

Tarayıcı şeridinde huniden sonra çalışır. Örnekler (en fazla 6) şöyle seçilir: önce kullanıcının rakipleri (en fazla 3; canlı taranır, 24 saat tüm kullanıcılar için ortak önbellek), sonra kategorinin referans siteleri. Referans siteler haftalık taranır ve Faz 2 sırasında ziyaret edilmez. Kategoriyi kullanıcı seçer (`options.category`, `GET /api/benchmark/categories`); seçmezse kural tabanlı tespit yapılır. Kategori belirsizse referans örnek kullanılmaz. Kullanıcının sitesi örneklerle aynı yöntemle taranır: aynı tarayıcı, mobil ana sayfa + fiyat + kayıt sayfası, aynı LCP ölçümü. Rakip ve referans sitelerde hiçbir güvenlik check'i çalışmaz, sadece sayfa açılır ve anatomi çıkarılır. robots.txt izin vermiyorsa site atlanır ve raporda söylenir. En az 2 geçerli örnek yoksa check'ler atlanır.

### web.benchmark.common_pattern_missing
Yakalar: örneklerin en az %60'ında (en az 2 örnek) olup kullanıcıda olmayan desenler (22 desen; ör. ilk 3 bölümde sosyal kanıt, müşteri yorumları, logo bandı, kullanıcı sayısı, SSS, son CTA, fiyatın 1 tıkla görülmesi, ücretsiz plan, yıllık indirim, Google ile kayıt, kısa kayıt formu), en fazla 8. Herhangi biri ≥ %80 ise medium, değilse low. Değeri bilinmeyen örnek (ör. kayıt formu bulunamadı) paydaya girmez. Kullanıcının değeri bilinmiyorsa "sende yok" denmez.
Kaçırabilir: bölüm türü belirsiz kalan özgün tasarımlar (`unknown`), görsel içindeki metinler (logo bandı alt metni olmadan), giriş arkasındaki kayıt formları.

### web.benchmark.missing_page_types
Yakalar: örneklerin en az %60'ında olup kullanıcının iç linklerinde görülmeyen sayfa türleri (fiyat, SSS, blog, hakkımızda, iletişim, müşteriler, kariyer, karşılaştırma, entegrasyonlar, durum, değişiklik günlüğü, dokümantasyon). Türler adres yolundan TR/EN kelimelerle tanınır.
Kaçırabilir: alışılmadık adlı sayfalar (`/biz` gibi), ana sayfadan link verilmeyen sayfalar, alt alan adındaki (`docs.site.com`) sayfalar.

### web.benchmark.slower_than_peers
Yakalar: ana içerik görünme süresi (LCP) örneklerin ortancasının 1,5 katından kötü. Kullanıcıda ve en az 2 örnekte CrUX origin verisi varsa saha verisi, yoksa aynı tarayıcıda aynı koşullarda ölçülmüş laboratuvar LCP'si kullanılır. İki yöntem karıştırılmaz.
Kaçırabilir: laboratuvar ölçümü kısıtlamasız ağdadır ve tek ölçümdür (ağ dalgalanması); referans sitelerin ölçümü haftalıktır, kullanıcınınki tarama anındadır.

## web.privacy.form_without_consent

Yakalar: ad, e-posta, telefon, posta adresi, T.C. kimlik, doğum tarihi gibi kişisel veri alanı olan formlarda KVKK onay/aydınlatma bağlantısı yoksa, spam koruması yoksa ya da form HTTP'ye gönderiliyorsa; arama ve giriş formları atlanır. `type="url"` veya `autocomplete="url"` alanları ("Site adresi") web adresidir, posta adresi sayılmaz.
Kaçırabilir: JS ile sonradan oluşturulan formlar (derin taramada render edilen sayfalar okunur), aydınlatmanın formdan uzakta ama aynı sayfada olduğu durumlar; alan adı/etiketi hiçbir kelimeye uymayan alanlar.

## Arka yüz haritası (İş 1)

Yakalar: keşifteki aynı origin uçları, Supabase/Firebase isim özetleri ve Faz 2'nin sayfa isteklerinden gördüğü host'lar; kimliksiz liste, 500 + SQL hatası ve aynı host'ta 401 ile 200'ün bir arada olduğu uçlar mevcut bulgunun kanıtından müşteri diline çevrilir. `/admin` gibi yalnızca tarayıcıda açılan sayfa, çağırdığı API yolu varsa onunla iki satır halinde durur.
Kaçırabilir: web ile APK birleşmesi İş 4'tedir ve bu kurucunun çıktısına rapor anında eklenir. İkinci adres ayrı host olarak İş 3'te bağlanır. Denetim günlüğündeki 200 yanıt, yanında liste kanıtı yoksa açık sayılmaz.

## Arka yüz haritası (İş 2) — zengin route keşfi

Yakalar: aynı origin'deki kaynak haritasından API yolu, dosya adı (`service_role` / `admin` / `seed`) ve başka host adresi; Next `_buildManifest` / `app-paths-manifest` ve Vite manifestosundan `/api/...` yolları ile manifesto içindeki server action anahtarı; bundle'da `.from("tablo")`, `.rpc("fn")` ve `trpc.x.y.useQuery/useMutation`. Yüksek güvenli ve menüde/sayfa isteğinde olmayan adresler "Menüde olmayan N adres" cümlesine girer. Haritada `names_only` durur; bu iş test etmez.
Kaçırabilir: çalışma anında kurulan yol ve isimler, çapasız veya obfuscate edilmiş bundle, herkese açık olmayan sunucu manifestosu, boyut limitini aşan harita. İkinci host bu işte çekilmez; ayrı satır İş 3'tedir.

## Arka yüz haritası (İş 3) — platformun ikinci adresi

Yakalar: sayfanın kendi başarılı yüklemesinde, bundle veya kaynak haritasında, ya da müşteri alan adıyla aynı crt.sh kaydında görünen platform varsayılan adresleri (`web_platform_default_domains`: railway, vercel, fly, onrender, netlify ve listedeki diğerleri). `proje-git-main-….vercel.app` gibi önizleme adı da bu soneklerden birine uyduğu için girer. Haritada ayrı host satırı ve tek orta bulgu (`web.infra.second_host`) olur. Canlılık pasiftir: sayfa kaynağı yüklediyse veya sertifika kaydı `LC_SECOND_HOST_CERT_RECENT_DAYS` içindeyse "ayakta"; yalnızca kaynak haritasında görülen adres için canlılık yazılmaz. Satır "Sahiplik yok, test edilmedi" der ve doğrulama daveti taşır.
Kaçırabilir: sayfanın hiç yüklemediği ve sertifika kaydında müşteri alan adıyla yan yana durmayan adresler, kendi alan adındaki `pr-12.siten.com` (platform soneki değil; C7a kapsamında), Supabase/Firebase/CDN, sitenin kendisi zaten platform alt alan adındaysa ikinci bir bulgu. Bu host'a Faz 3 isteği gitmez; ikinci sahiplik testi known-issues C7(b) olarak açıktır.

## Arka yüz haritası (İş 4) — web ve APK tek harita

Yakalar: aynı ürünün site taraması ile APK taramasını tek haritada, her satırda "sitede / APK'da / ikisinde" etiketiyle birleştirir. Otomatik birleşme yalnızca aynı Supabase proje ref'i, aynı Firebase proje id'si ya da APK adresinin sitenin alt alan adı olmasıyla olur. Kullanıcı APK yüklerken web raporunun bağlantısını yapıştırırsa bu kimlik olmasa da birleşir. Üstte ortam uyuşmazlığı durur: sitede çalışan bir adres varken APK `10.0.2.2`, yerel ağ ya da `staging-api` gibi deneme adresine gidiyorsa. Ortak backend tek satırda "ikisinde" olur. Yalnızca APK'nın çağırdığı yol `apk` etiketi taşır. APK satırının durumu statik analizdir; APK'ya aktif test daveti yazılmaz.
Kaçırabilir: paket adı veya marka benzerliği (bilerek birleşmez; yanlış eşleşme başka taramanın verisini gösterir), APK string'lerinde durmayan ve bulguya yazılmamış adresler, bakılan son tarama penceresinin (`LC_SURFACE_JOIN_LOOKBACK`) dışındaki açık bağsız taramalar. Yeni istek ve APK üzerinde Faz 3 testi yoktur. Başka alan adındaki API'ye test known-issues C7(b) olarak açıktır.

## Faz 3 (aktif test) — Aşama 0

Aşama 0'da kayıtlı Faz 3 check'i yok (`active/packs/` boş); bu bölüm altyapının sınırlarını kaydeder. Aşama 1'de her test buraya kendi "yakalar / kaçırabilir" notuyla eklenir.

**Kapsam kilidi.** Yakalar: sonek benzerliği (`evil-siten.com`), doğrulanmamış alt alan adı, farklı şema/port, `user@host` hilesi, ayrıştırıcı farkı (kontrol, gönderilecek `httpx.Request` üzerinden), kapsam dışına yönlendirme (takip edilmez). Proxy katmanı istemciden bağımsız olarak da reddeder.
Kaçırabilir: kapsamdaki sitenin kendi sunucusunun isteği başka bir yere iletmesi (sunucu tarafı SSRF; bizim isteğimiz kapsam içindedir). Aşama 1 testleri bunu tetiklememeli.

**Zarar vermeyen yazma.** Yakalar: guard dışından yazma, sentinel'siz kayıt, mevcut kaydı hedefleyen telafi, kapsam dışı yazma, telafi kaydı yazılamadan yazma; temizlik başarısızsa tam tanımlayıcılı yetim raporu üretir.
Kaçırabilir: hedef API'nin oluşturma isteğine yan etkiyle başka kayıtlar da yazması (tetikleyici, webhook). Bu yüzden yazma testleri ayrı onay ister ve varsayılan olarak kuru modda planlanır.

## active.generic.api_unauth_data

Yakalar: keşifte bulunan kendi API uçlarından (en fazla 15) kimliksiz 200 + JSON dönüp hassas alan ADLARI taşıyanlar. Alan adları kelimelere bölünür (camelCase, snake_case, TR/EN listeler); bir "güçlü" alan (parola, token, T.C. kimlik, IBAN, kart...) tek başına, diğerleri (e-posta, telefon, adres...) en az iki farklı alan birlikteyse sayılır. Kanıtta değer yok.
Kaçırabilir: koddan çıkarılamayan uçlar (çalışma anında üretilen yollar), sayfalanmış uçların ikinci sayfası, alan adı anlamsız kısaltma olan veriler; JSON olmayan (CSV/XML) yanıtlar.

## active.generic.idor_unauth_object_read

Yakalar: sıralı sayısal ID'li uçta kayıt ve tek bir komşusu kimliksiz, hassas alanlarla ve farklı içerikle dönüyorsa; liste ucu korumalı (401) ama `/<liste>/1`, `/2` açık olan Django/REST tarzı yapılar.
Kaçırabilir: UUID/rastgele ID'li uçlar (komşu tahmin edilemez; bu Seviye B'de iki hesapla test edilir), yalnızca POST ile okunan kayıtlar, ID'si sorgu parametresinde olan uçlar.

## active.generic.paths_sensitive

Yakalar: Spring Actuator (env, heapdump: HEAD ile, gövde indirilmez), Apache server-status, Go pprof, Symfony profiler, Laravel Telescope/Horizon, Werkzeug konsolu, Django debug toolbar, phpMyAdmin, Adminer, ELMAH, trace.axd; yalnızca içerik imzası tutan ve SPA taban çizgisinden farklı 200 yanıtlar.
Kaçırabilir: listede olmayan ya da özel yola taşınmış paneller, giriş ekranı arkasındaki paneller (bilinçli: kimliksiz erişim yok), imzası değiştirilmiş temalı sürümler.

## active.generic.dir_listing

Yakalar: Apache/nginx "Index of /", Python http.server, IIS "[To Parent Directory]" ve S3 uyumlu `ListBucketResult` listeleri; config'teki klasörler + keşfedilen script/uç klasörleri.
Kaçırabilir: listede olmayan klasörler, JS ile çizilen özel dosya tarayıcıları, başka alan adındaki bucket'lar (kapsam dışı).

## active.generic.graphql_introspection

Yakalar: keşfedilen GraphQL yolları + yaygın yollar (`/graphql`, `/api/graphql`, `/v1/graphql`, `/query`) GET ile introspection'a `__schema` döndürüyorsa (Apollo için preflight başlığıyla). Kanıtta yalnızca tip sayısı.
Kaçırabilir: yalnızca POST kabul eden uçlar (yazma metodu kullanılmaz; raporda `untested: graphql_post`), introspection kapalı ama alan önerileri ("Did you mean...") açık şemalar.

## active.generic.cors_reflect_credentials

Yakalar: GET veya OPTIONS (preflight) yanıtında sahte Origin'i ya da `null`'u yansıtan ve `Access-Control-Allow-Credentials: true` veren ana sayfa + ilk 5 API ucu.
Kaçırabilir: yalnızca belirli alt yollarda açık CORS, sonek/önek eşleşmesiyle (ör. `*.siten.com.evil`) gevşek izin listesi (aynı alan adına benzer sahte origin denenmez), çerez yerine token kullanan uçlar (orada risk düşük).

## active.generic.redirect_open

Yakalar: config'teki yollarda (`/`, `/login`, `/logout`...) yaygın yönlendirme parametreleri (`next`, `redirect_uri`, `returnTo`...) `//sahte` veya `https://sahte` değeriyle 3xx + dış `Location` veriyorsa. Yol başına tüm parametreler tek istekte denenir; isabette parametre o yolda tek tek bulunur.
Kaçırabilir: JS ile (istemci tarafı) yapılan yönlendirmeler, listede olmayan parametre adları, `@`/`\` gibi atlatma biçimleri gerektiren kısmi doğrulamalar.

## active.generic.host_header_injection

Yakalar: sahte `X-Forwarded-Host` veya `Host` değeri `Location` başlığına ya da sayfadaki bir linke (`//sahte`, tırnaklı mutlak adres) yansıyorsa; ana sayfa ve şifre sıfırlama sayfaları.
Kaçırabilir: yansımanın yalnızca gönderilen e-postada olduğu durumlar (e-posta tetiklenmez; bilinçli), CDN'in sahte host'u reddettiği ama başka bir başlıkla atlatılabilen yapılandırmalar.

## active.generic.verbose_errors

Yakalar: bozuk girdiyle (tırnak, `%00`, `%`) tetiklenen 4xx/5xx yanıtlarında Python/Node/Java/PHP/.NET yığın izi, SQL hata metinleri, Werkzeug/Whitelabel/Ignition hata sayfaları, sunucu dosya yolları.
Kaçırabilir: yalnızca POST gövdesiyle tetiklenen hatalar, hata ayrıntısının yalnızca bir JSON alanında kodlanmış olarak dönmesi, 200 ile dönen hata sayfaları (bilinçli: yanlış pozitif riski).

## active.generic.jwt_weaknesses

Yakalar: ziyaretçiye verilen (çerez ya da sayfa içi) JWT `alg=none` ile üretiliyorsa; kimliksiz 401/403 dönen bir uç, aynı token'ın imzasız (`alg=none`) hâlini kabul edip 2xx dönüyorsa; ömür `LC_PHASE3_JWT_MAX_LIFETIME_DAYS`'ı aşıyorsa. Supabase anon anahtarı hariç.
Kaçırabilir: yalnızca girişten sonra verilen token'lar (Seviye B), zayıf HMAC anahtarı (kaba kuvvet denenmez), `kid`/`jku` başlık manipülasyonları.

## active.generic.ssrf

Yakalar: keşfedilen uçlar + sık "adres çeken" yollarda (`/_next/image`, `/api/preview`, `/api/og`, `/api/proxy`...) URL kabul eden yaygın parametrelere (`url`, `image`, `link`, `feed`, `webhook`...) verilen tahmin edilemez kanarya adresine sunucudan HTTP isteği gelirse (kör SSRF dahil). Yol başına tek istek; isabet yolu hangi parametre olduğunu söyler.
Kaçırabilir: yalnızca POST gövdesiyle adres alan uçlar (yazma onayı gerekir), HTTPS'i zorunlu tutan çekiciler (kanarya Aşama 1'de yalnızca HTTP), **HTTP çıkışı kapalı ama DNS çözen** sunucular. Gelecek: yetkili DNS logu ile DNS düzeyi kanarya (Aşama 1 sonrası), HTTPS wildcard sertifika (DNS-01). Ayrıca `LC_PHASE3_CANARY_WAIT_S`'tan (10 sn) geç çeken kuyruklu sistemler.

## active.generic.inj_sql

Yakalar: GET parametrelerinde (koddan bilinen parametreler, yoksa `id`/`q`; en fazla 8 çift) tırnaklı, çift tırnaklı ve sayısal bağlamda doğru/yanlış koşul farkı (doğru koşul taban yanıtıyla aynı, yanlış koşul farklı, doğru koşul tekrar aynı); MySQL `SLEEP`, PostgreSQL `pg_sleep`, MSSQL `WAITFOR` ile zaman temelli kör SQLi (iki kez + gecikmesiz kontrol). Zararsız metadata olarak veritabanı TÜRÜ (yerleşik ifadelerle doğru/yanlış).
Kaçırabilir: POST gövdesindeki parametreler (bu sürüm GET; `untested: post_injection`), yalnızca hata mesajıyla sızan SQLi (verbose_errors bunu ayrıca yakalar), ikinci derece (saklanıp sonra çalışan) injection, WAF arkasında payload'ı engellenen ama başka kodlamayla geçen durumlar.

## active.generic.inj_nosql

Yakalar: GET sorgu dizesinde `param[$ne]=<eşleşmeyen>` operatörü, aynı değerin düz hâline göre daha fazla kayıt döndürüyorsa (Express `qs` + MongoDB). Kayıtlara bakılmaz; yalnızca sayı.
Kaçırabilir: JSON gövdeli NoSQL injection ve login atlatma (bilinçli: birinin hesabına girmek olur; düzeltme 5), `$regex`/`$where` gibi diğer operatörler.

## active.generic.inj_command

Yakalar: GET parametresine `;`, `|`, `$()` ve ters tırnakla eklenen `sleep` komutunun yanıtı tam gecikme kadar uzatması (iki kez + `sleep 0` kontrolü).
Kaçırabilir: çıktıyı arka planda/kuyrukta çalıştıran sistemler (gecikme yanıta yansımaz), Windows (`timeout`/`ping` gerekir), yalnızca POST'la tetiklenenler.

## active.generic.inj_ssti

Yakalar: `{{7*7}}` (Jinja2/Twig/Nunjucks), `${7*7}` (FreeMarker/JS şablonları), `<%= 7*7 %>` (ERB/EJS), `#{7*7}` (Pug/Ruby) ifadelerinin benzersiz işaretler arasında 49 olarak hesaplanması ve ikinci ifadeyle (56) doğrulanması.
Kaçırabilir: yalnızca istemci tarafında (tarayıcıda) çalışan şablonlar (sunucu açığı değil), çıktısı sayfaya yansımayan şablonlar (e-posta), farklı sözdizimli motorlar (Smarty `{7*7}` vb.).

## active.generic.ratelimit_login

Yakalar: keşfedilen ya da yaygın login uçlarından (`/api/auth/login`, `/login`, `/auth/token`...) sahte kimliğe JSON/4xx dönen ilkine, var olmayan sahte hesapla (`nonexistent-<nonce>@test.invalid`) 20 deneme; hiçbirinde 429, `RateLimit`/`Retry-After` başlığı ya da kilit/captcha mesajı yoksa.
Kaçırabilir: yalnızca gerçek (var olan) hesaplarda devreye giren hesap kilidi, 20'den yüksek eşikli sınırlar, HTML form + CSRF token isteyen login'ler (JSON gönderilir), WAF'ın sessizce yavaşlattığı ama reddetmediği durumlar.

## active.generic.ratelimit_otp_reset

Yakalar: e-posta ile kod/sıfırlama linki gönderen uçlarda (`forgot`, `reset`, `otp`, `magic-link`...) hiç teslim edilmeyen `@test.invalid` adresiyle 5 denemede sınır görülmüyorsa. SMS/telefon içeren uçlar HİÇ çağrılmaz (`untested: sms_otp`; yalnızca SMS ucu varsa test "atlandı: güvenlik").
Kaçırabilir: 5'ten yüksek eşikli sınırlar ("test penceremizde sınır görülmedi" olarak raporlanır), yalnızca SMS ile çalışan akışlar, adres doğrulaması yapıp `.invalid`'i baştan reddeden uçlar (bu durumda sınır test edilemez).

## Supabase paketi — ortak not

Bütün testler yalnızca sahipliği ayrıca kanıtlanmış Supabase projesine istek atar. Kanıt şöyle alınır: kullanıcı tek bir SQL ile token döndüren `launchcheck_verify()` fonksiyonunu oluşturur, biz onu GET ile çağırırız. Kanıt her tarama başında yeniden kontrol edilir. Anon/publishable anahtar tarama başında siteden alınır ve yalnızca bellekte tutulur.
Kaçırabilir: birden fazla Supabase projesi kullanan sitelerde koddan çıkarılan tablo/RPC adları hangi projeye ait olduğu ayrıştırılamadığı için her projede denenir; servis rolüyle (backend'den) erişilen tablolar anon testinin konusu değildir.

## active.supabase.rls_read_open

Yakalar: koddaki `.from("tablo")` çağrıları ve (anon'a açıksa) PostgREST şemasındaki tablolardan en fazla 15'ine `select=*&limit=1`. Satır dönen ve adı hassas (users, profiles, orders, kullanicilar...) ya da satırında hassas alan bulunan tablolar. Kanıtta yalnızca sütun adları var.
Kaçırabilir: koddan ve şemadan adı çıkarılamayan tablolar, yalnızca belirli filtreyle açık olan policy'ler (ör. `status = 'public'`), boş tablolar (satır yokken açık olduğu kanıtlanamaz).

## active.supabase.column_exposure

Yakalar: adı hassas olmayan, herkese açık olması normal tabloların okunan satırında "güçlü" hassas bir sütun (parola, hash, token, secret, kart, sağlık...) bulunması.
Kaçırabilir: anlamsız adlı hassas sütunlar, yalnızca bazı satırlarda dolu olan sütunlar (ilk satır boşsa ad yine görünür ama değer kanıtlanmaz).

## active.supabase.rpc_unauth

Yakalar: koddaki `.rpc("fn")` ve şemadaki `/rpc/` fonksiyonlarından en fazla 10'unu **yalnızca GET** ile, parametresiz çağırıp **hassas** veri dönenler: adı hassas veri çağrıştıran (`get_users`, `kullanicilari_getir`) ya da hassas alan (e-posta+telefon, parola, token...) döndüren. Sayaç/katalog döndüren herkese açık fonksiyonlar (`get_stats`, `search_products`) bulgu değildir. Volatile (veri değiştirebilen) fonksiyonlar 405 döner ve hiç çalışmaz (`untested: volatile_rpc`). `launchcheck_verify` hiç test edilmez.
Kaçırabilir: parametre isteyen fonksiyonlar, volatile fonksiyonlar (bilinçli, düzeltme 3), boş dönen ama yan etkili fonksiyonlar.

## active.supabase.storage_listable

Yakalar: `GET /storage/v1/bucket` anon ile bucket listesi döndürüyorsa. Nesne listeleme POST ister; hiç denenmez (`untested: storage_list_post`).
Kaçırabilir: bucket listesi kapalı ama nesne listelemesi açık olan yapılandırmalar.

## active.supabase.storage_public_bucket

Yakalar: adı hassas içerik çağrıştıran (invoice, document, private, kyc, kimlik, fatura, belge, sözleşme...) bucket'ın bilgisinde `public: true` olması, kodda `/object/public/<bucket>/` adresinin geçmesi ya da (bucket bilgisi anon'a kapalıysa) herkese açık nesne yolundan rastgele adlı olmayan bir dosya istendiğinde `NoSuchKey` dönmesi (özel/olmayan bucket `NoSuchBucket` döner; dosya okunmaz). Avatar/logo gibi bucket'ların açık olması bulgu değildir.
Kaçırabilir: anlamsız adlı hassas bucket'lar, public olmayan ama geniş `storage.objects` policy'si olan bucket'lar (dosya yolu bilinmeden kanıtlanamaz).

## active.supabase.auth_signup_open

Yakalar: herkese açık `/auth/v1/settings`'te `disable_signup=false` ve `mailer_autoconfirm=true` (herkes anında doğrulanmış hesap açabilir). Salt okunur, hesap oluşturulmaz (düzeltme 2).
Kaçırabilir: telefonla kayıt (`phone_autoconfirm`), sosyal giriş sağlayıcılarının açık kayıtları, captcha ayarı (settings'te görünmez).

## active.supabase.rls_write_open

Yakalar: şemada birincil anahtarı varsayılanlı ve zorunlu sütunlarının hepsi metin olan tablolara (en fazla 5) guard üzerinden sentinel satır ekleme (`Prefer: return=representation`). Satır hemen silinir ve silindiği doğrulanır. Ekleme var ama silme yoksa (insert-only policy) satır yetim olarak tam tanımlayıcıyla raporlanır. İletişim/bülten gibi herkesin yazması tasarım gereği olan tablolara dokunulmaz (`untested: submission_tables`).
Şema anon'a gizliyse (yeni projeler): sütunlar koddaki `.from("t").insert({...})` çağrısından alınır, `id` sütununun varlığı önce yan etkisiz GET (`select=id&limit=0`) ile doğrulanır.
Kaçırabilir: şema gizliyken kodda düz nesneyle insert'i görünmeyen tablolar (`untested: supabase_schema_hidden`), birincil anahtarı `id` olmayanlar, metin dışı zorunlu sütunu olan tablolar (değer uydurmak veri kirletir), birincil anahtarı istemcinin üretmesi gereken tablolar.

## Firebase paketi — ortak not

Testler yalnızca sahipliği Firebase Hosting'deki kanıt dosyasıyla (`https://<proje>.web.app/.well-known/launchcheck-verify.txt`) doğrulanmış projede çalışır. Kanıt veri katmanına (RTDB/Firestore) yazdırılmaz; açık DB'ye saldırgan da yazabilir. Kapsam yol önekiyle projeye bağlanır: `firestore.googleapis.com/v1/projects/<id>/`, `firebasestorage.googleapis.com/v0/b/<id>.appspot.com/`, `<id>-default-rtdb...`. Başka projenin kaynağına istek istemci tarafından gönderilmez. Proxy host düzeyinde kontrol eder; yol kontrolü istemcide.
Kaçırabilir: Hosting kullanmayan projeler (kanıt için minimal bir Hosting deploy'u gerekir; Remote Config ve Cloud Function kanıt kanalları sonra eklenebilir), adı proje kimliğiyle başlamayan özel RTDB örnekleri ve bucket'lar (`untested: rtdb_other_instance`).

## active.firebase.rtdb_read_unauth

Yakalar: projeye ait RTDB örneğinde `/.json?shallow=true` kimliksiz 200 dönüyorsa. Veri varsa critical (yalnızca üst düzey anahtar adları alınır, veri okunmaz); boşsa (`null`) high, çünkü kapalı kurallar 401 döner ve ilk kayıt yazıldığı an herkese açık olur.
Kaçırabilir: yalnızca alt yollarda açık kurallar (`/public/...` açık, kök kapalı).

## active.firebase.rtdb_write_unauth

Yakalar: `launchcheck_tests` yoluna kimliksiz push (POST) kabul ediliyorsa. Kayıt guard ile hemen silinir ve doğrulanır; silme reddedilirse yetim olarak raporlanır.
Kaçırabilir: yalnızca belirli yollara yazmaya izin veren kurallar (gerçek yollara bilinçli olarak yazılmaz).

## active.firebase.firestore_read_unauth

Yakalar: koddaki `collection(db, "x")` / `.collection("x")` koleksiyonlarında (en fazla 10) `pageSize=1` ile kimliksiz belge dönmesi; adı hassas koleksiyonlar ya da hassas alan taşıyan belgeler (critical). Kanıtta yalnızca alan adları. Adı hassas koleksiyon boş ama 200 dönüyorsa (kapalıysa 403) high.
Kaçırabilir: koddan adı çıkarılamayan koleksiyonlar (kök koleksiyon listesi POST ister), alt koleksiyonlar, belirli belge kimliğiyle açık kurallar.

## active.firebase.firestore_write_unauth

Yakalar: kendi `launchcheck_tests` koleksiyonumuza kimliksiz belge oluşturma (genel "test modu" yazma kuralı). Belge hemen silinir ve doğrulanır. Gerçek koleksiyonlara yazılmaz; `onCreate` tetikleyicileri çalışmasın.
Kaçırabilir: yalnızca belirli koleksiyonlara yazmaya izin veren kurallar.

## active.firebase.storage_rules_open

Yakalar: projeye ait bucket'larda `o?maxResults=1` ile kimliksiz listeleme. Kanıtta yalnızca sayı var, dosya adı yok (kişisel bilgi içerebilir).
Kaçırabilir: listeleme kapalı ama bilinen yol üzerinden okuma açık olan kurallar (dosya yolu bilinmeden kanıtlanamaz).

## active.firebase.apikey_unrestricted

Yakalar: yapılandırmadaki API anahtarı, referrer'sız bir istekte ücretsiz ve yan etkisiz `getProjectConfig`'e 200 + bizim proje kimliğimizle yanıt veriyorsa (referrer kısıtlaması yok).
Kaçırabilir: IP veya uygulama kısıtlamalı anahtarlar (bizim sunucudan zaten çalışmaz), anahtarın hangi ücretli API'lere açık olduğu (ücretli API çağrılmaz; düzeltme 4).

## active.generic.webhook_no_signature

Yakalar: keşfedilen (`webhook`, `stripe`, `iyzico`, `ipn`, `callback`...) ve yaygın webhook yollarına imzasız, boş bir `launchcheck.test` olayı gönderildiğinde 2xx ile işlenmesi. 400/401/403/422 güvenli sayılır; 404/405 ve SPA sayfası "uç yok" demektir. Uç başına en fazla 2 deneme. Gövde guard'da denetlenir: yalnızca `id/type/object/data` anahtarları, `launchcheck.` türü; ödeme/başarı anlamı taşıyan tek bir kelime varsa istek gönderilmez (sahte başarı imkânsız).
Kaçırabilir: imzayı yalnızca bilinen olay türlerinde doğrulayan uçlar (bilinmeyen türü sessizce 200'le geçer: yanlış pozitif riski var, kanıtta yanıt görünür), adı tahmin edilemeyen webhook yolları.

## active.generic.mass_assignment_unauth

Yakalar: yalnızca "uygulama API'sine yazma" onayıyla; keşfedilen, yan etkisi olmayan oluşturma uçlarına (hesap, ödeme, sipariş, e-posta, mesaj, davet, iletişim, yükleme, admin hariç) sentinel'li kayıt + `isAdmin/role/verified` alanları; yanıttaki kayıtta bu alanlar aynı değerle duruyorsa. Kayıt `DELETE <uç>/<id>` ile silinip doğrulanır, silinemezse yetim raporu.
Kaçırabilir: kayıt/üye olma uçları (hesap oluşturur; bilinçli olarak dokunulmaz), yanıtta kaydı döndürmeyen API'ler, alan adı farklı yetki alanları.

## active.generic.upload_abuse

Yakalar: yalnızca "uygulama API'sine yazma" onayıyla; keşfedilen yükleme uçlarına betik içermeyen, sentinel metinli `.html` dosyası; dönen adres aynı sitede `text/html` olarak, `attachment` olmadan açılıyorsa (kalıcı XSS / oltalama zemini). Dosya silinip doğrulanır.
Kaçırabilir: SVG/PDF içinde betik (denenmez), yol gezinme (`untested: upload_path_traversal`), dosyayı ayrı alan adında (CDN) sunan yapılar (kapsam dışı; orada risk zaten düşük), adresi yanıtta dönmeyen yüklemeler.

## active.authz.idor_read

Yakalar: A hesabının oturumuyla B hesabının KENDİ kaydının tekil adresi (REST `<koleksiyon>/<id>`, Supabase `?id=eq.<id>`) istendiğinde aynı kimlikli kaydın dönmesi (ve tersi). Koleksiyon başına bir bulgu. Kayıtlar kimlik doğrulamalı keşiften; gerçek müşteri kimliği hiç denenmez.
Kaçırabilir: kendi kaydı keşfedilemeyen koleksiyonlar (sayfalanmış listeler, GraphQL, `?id=` biçimli tekil adresler), kimliği yok sayıp kendi kaydını döndüren uçlardaki farklı açıklar.

## active.authz.paywall_bypass

Yakalar: `/api/me` yanıtından açıkça ücretsiz plan okunan hesabın, ücretli özellik çağrıştıran (`premium`, `export`, `analytics`, `/pro/`…) bir GET ucundan "yükselt" demeyen, boş olmayan veri alması.
Kaçırabilir: planı yanıtta görünmeyen hesaplar (test edilmez), adı ücretli özellik çağrıştırmayan uçlar, yalnızca POST ile çalışan ücretli eylemler (B2.5, API yazma onayıyla).

## active.authz.session_not_invalidated

Yakalar: test hesabının kendi oturumu çıkış ucuyla (koddaki POST/GET logout ya da Supabase `/auth/v1/logout`) kapatıldıktan sonra eski oturumla doğrulama adresinin hâlâ açılması. Kısa ömürlü JWT (≤ 1 saat) düşük önemde. En son çalışır.
Kaçırabilir: kodda adı geçmeyen çıkış uçları, yalnızca arayüzde (token silerek) yapılan çıkış (bu durumda zaten sunucu tarafı geçersizleştirme yoktur ama uç bulunamaz).

## active.jwt.tampered_identity

Yakalar: A hesabının JWT'sinde kullanıcı kimliği (`sub`/`user_id`/`uid`) B'ninkiyle değiştirilip (eski imza ya da `alg: none`) doğrulama adresine gönderildiğinde yanıtın B hesabı olarak dönmesi.
Kaçırabilir: JWT olmayan oturumlar (sunucu tarafı çerez; uygulanamaz), kimliği yanıtta göstermeyen doğrulama adresleri, yalnızca başka uçlarda imza doğrulamayan uygulamalar.

## active.authz.idor_write

Yakalar: A hesabının oturumuyla B'nin KENDİ kaydının güvenli bir metin alanına (başlık, not…; kimlik/iletişim/yetki/zaman alanlarına asla) PATCH ile işaretli değer yazılabilmesi; değişiklik B'nin oturumuyla okunarak kanıtlanır, B'nin oturumuyla hemen geri yüklenir ve doğrulanır. "API yazma" onayı şart.
Kaçırabilir: yalnızca PUT ya da POST ile güncellenen kayıtlar, güvenli metin alanı olmayan kayıtlar, kendi kaydı keşfedilemeyen koleksiyonlar.

## active.authz.privilege_escalation

Yakalar: hesabın KENDİ kaydında zaten var olan yetki alanlarının (role, is_admin, plan, credits…) PATCH ile yükseltilebilmesi; hemen eski değere döndürülür ve doğrulanır. "API yazma" onayı şart (yönetici listesine düşme gibi yan etki riski).
Kaçırabilir: yetki alanı ayrı bir tabloda/uçta tutulan uygulamalar (kayıtta görünmez), enum dışı değeri reddeden ama başka geçerli değere izin veren şemalar.

## active.authz.mass_assignment

Yakalar: hesabın KENDİ kaydına, kayıtta OLMAYAN bir yetki alanının (is_admin, yoksa role) PATCH ile eklenip kaydedilmesi (şemasız depolar, toplu atama yapan ORM'ler); alan hemen null'a çekilir.
Kaçırabilir: yalnızca oluşturma (POST) sırasında toplu atama yapan uçlar, gizli alanı yanıtta göstermeyen uygulamalar (değişiklik kanıtlanamaz).


## Mağaza modülü (apk.store.*, apk.links.assetlinks_invalid)

Veri: APK collector, paket adının herkese açık Play sayfasını (`LC_APK_PLAY_LISTING_URL`, `hl=en`), oradaki gizlilik politikasını ve manifest'teki `autoVerify` https host'larının `/.well-known/assetlinks.json` dosyasını SafeFetcher ile okur (normal ziyaretçi isteği; `LC_APK_STORE_LOOKUP_ENABLED`). Sayfa okunamazsa veya uygulama yayında değilse check'ler `checks_skipped` olur, "geçti" sayılmaz.

### apk.store.data_safety_mismatch
Yakalar: Play'de "No data collected" yazarken uygulamada veriyi cihazdan çıkaran SDK'lar (Firebase Auth/Analytics/Crashlytics/Messaging/Firestore/Storage/Database, Google Sign-In, Sentry, OneSignal, RevenueCat, Supabase…) ve "No data shared" yazarken reklam/pazarlama SDK'ları (AdMob, Facebook, Mixpanel, Amplitude, AppsFlyer, Adjust). İlgili izinler kanıta eklenir.
Kaçırabilir: SDK'sız, kendi sunucusuna veri gönderen uygulamalar (step 2'deki sunucu listesi ileride sinyal olabilir); beyanı kısmen eksik (ör. fotoğraf işaretlenmemiş) formlar.

### apk.store.privacy_policy_missing
Yakalar: Play sayfasında gizlilik politikası bağlantısı yok veya bağlantı 4xx/5xx/ağ hatası veriyor.
Kaçırabilir: açılan ama içi boş/alakasız sayfalar.

### apk.store.policy_no_kvkk_gdpr
Yakalar: politikada KVKK/6698/veri sorumlusu ve GDPR/2016/679/data controller ifadelerinin hiçbiri yok (düşük).
Kaçırabilir: JS ile yüklenen politika metinleri (boş görünür → yanlış pozitif); başka dilde yazılmış politikalar.

### apk.store.contact_mismatch
Yakalar: Play destek e-postası politikada geçmiyor ve politikada başka bir adres var.
Kaçırabilir: e-postasını resim veya form olarak veren politikalar.

### apk.links.assetlinks_invalid
Yakalar: `autoVerify="true"` intent-filter host'unda assetlinks.json yok (200 dışı, yönlendirme izlenmez), JSON değil veya `handle_all_urls` ile bu paket adını listelemiyor.
Kaçırabilir: SHA-256 parmak izi uyuşmazlığı (APK imzası ile Play imzası farklı olabilir, karşılaştırılmaz); joker (`*.`) host'lar.

## apk.build.obfuscation_off

Yakalar: Flutter/FlutterFlow'da `libapp.so` içinde en az 15 farklı düz Dart sınıf adı (`…State`, `…Screen`, `…Page`, `…Service`, `…Repository`… ile biten; framework'ün `_ScaffoldState` gibi sınıfları dahil), yani `--obfuscate` kapalı; native uygulamada kendi paketi altında en az 10 sınıfın %80'inden fazlasının okunur adlı olması (R8/ProGuard küçültmesi kapalı). React Native/Expo'da çalışmaz.
Kaçırabilir: az sınıflı küçük uygulamalar (eşik altında kalır) ve sadece bazı modülleri karıştırılmış build'ler; keep kurallarıyla çok sayıda sınıf adını koruyan küçültülmüş native build'ler yanlış pozitif verebilir.

## apk.firebase.app_check_missing

Yakalar: smali'de Firestore, Realtime Database, Storage veya Functions SDK paketi var ama App Check'in kendisi (`com/google/firebase/appcheck/FirebaseAppCheck`) veya bir sağlayıcısı (Play Integrity, debug, SafetyNet, reCAPTCHA Enterprise) yok (Flutter ve RN eklentileri de native SDK'yı getirir). Firestore/Storage ile her zaman gelen `appcheck/interop` kütüphanesi App Check sayılmaz. Sadece Analytics/Messaging kullanan uygulamalar sayılmaz.
Kaçırabilir: Firebase'i sadece REST ile kullanan uygulamalar (SDK paketi yok); App Check kütüphanesi ekli ama Console'da zorunlu (enforce) yapılmamış projeler APK'dan görülemez.

## apk.sdk.min_sdk_user_ca

Yakalar: `minSdkVersion` < 24; Android 7 öncesinde uygulamalar kullanıcının yüklediği sertifikalara güvenir ve network security config bu sürümlerde yoktur.
Kaçırabilir: kendi sertifika doğrulamasını (pinning) yapan uygulamalar da raporlanır (risk o sürümlerde yine de azalır); minSdk apktool.yml'den okunamazsa bulgu üretilmez.

## apk.secrets.leaked_key — OpenWeatherMap

Bulgu açıklaması anahtarın servisini adıyla yazar (`SERVICE_NAMES`); adı olmayan desenlerde (ör. private_key) genel örnek listesi kalır.

Yakalar: 2000 karakter yakınında "openweathermap" geçen 32 haneli küçük harf hex değer (orta). Flutter `libapp.so` string havuzunda sıra rastgele olduğu için orada değer kendi başına bir string ise (başka metne yapışık değilse) bağlam tüm dosyada aranır.
Kaçırabilir: anahtarı adresten uzak bir dosyada veya parçalara bölünmüş tutan uygulamalar; aynı yakınlıkta (libapp.so'da aynı dosyada) duran başka bir 32 haneli hex (ör. md5) yanlış pozitif verebilir.

## web.headers.cors_permissive (sadece API modu)

Yakalar: APK'dan bulunan sunucunun köküne uydurma bir `Origin` (`LC_WEB_CORS_PROBE_ORIGIN`) ile tek GET; yanıt `Access-Control-Allow-Origin` olarak bu origin'i geri yansıtıyor ve `Allow-Credentials: true` ise high, sadece yansıtıyorsa veya `*` ise low. Normal web taramasında çalışmaz (herkese açık sayfalarda `*` normaldir).
Kaçırabilir: CORS'u sadece `/api` altındaki yollarda veya OPTIONS ön isteğinde açan sunucular; origin'i belirli bir desene göre (ör. `*.siten.com`) kabul eden gevşek kurallar.

## Sunucu (API modu) taraması — APK raporundan

Yakalar: APK string'lerindeki `https://` adreslerinden, bilinen servis alan adları (Google/Firebase/reCAPTCHA, Supabase, analitik, sosyal ağlar, CDN, ödeme…) elendikten sonra kalan en fazla 5 host (`meta.backend_hosts`; AWS API Gateway/Lambda URL host'ları korunur). Kullanıcı birini seçince web taraması API modunda çalışır: sadece `api_relevant` check'ler (güvenlik başlıkları, HTTPS, açık dosyalar, API dokümanı, origin, anahtarlar); kök adresin 4xx/5xx dönmesi taramayı durdurmaz, bot duvarı durdurur.
APK'nın yüzey haritası ve `meta.api_endpoints` kütüphanelere gömülü doküman, hata takipçisi, XML namespace ve OAuth kapsam adreslerini (github.com, developer.android.com, docs.flutter.dev, issuetracker.google.com, ns.adobe.com, www.googleapis.com/auth/…, recaptcha.net…) göstermez; liste `checks/shared/non_api_hosts.py`'de (`NON_API_DOMAINS`, `NON_API_HOSTS`). Eski raporlarda da harita okunurken elenir.
APK raporu aynı sunucunun API modundaki taramasıyla eşleşince harita "site" yerine "sunucu taraması" der (`surface.partner_mode = "api"`); "test edilmedi" sayısına sadece uygulama sahibine ait sunuculardaki (`meta.backend_hosts`) yollar girer, üçüncü taraf adresleri girmez; ortak taramanın zaten istediği kök (`/`) iki tarafta da görülmüş sayılır.
Kaçırabilir: adresini kodda parça parça kuran uygulamalar ve listede olmayan üçüncü taraf servisler (kullanıcıya aday olarak görünebilir, taranması zararsızdır); API'nin kökte değil `/api` altında sunduğu başlıklar.
