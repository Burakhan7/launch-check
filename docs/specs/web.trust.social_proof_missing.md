# web.trust.social_proof_missing

Kaynak: 18 Aralık 2026 araştırma taraması. biketune.app ($14.99 Pro, $4.99/ay Assist) ve daria.gg ($7.99 / $19.99) ana sayfalarında yorum, puan, kullanıcı sayısı, logo veya basın yok.

## Kimlik

| | |
|---|---|
| id | `web.trust.social_proof_missing` |
| faz | `2` |
| sınıf | `RenderCheck` |
| module | `render` |
| category | `CONVERSION` |
| default_severity | `MEDIUM` |
| düşürme | Görünür fiyat sayısı 1 ise `LOW` |
| ağ | Yok. Render metni ve JSON-LD. Widget'a ayrı istek yok, forma dokunulmaz |

Faz 2 şart. Yorum widget'ı JS ile gelir; Faz 1 HTML'i boş kabuk görür ve yanlış alarm üretir. Faz 1 kayıt defterinde bu id yoktur.

Kategoride `trust` yok. Bulgu satış kararını etkilediği için `CONVERSION`.

## Fiyat

Yeni fiyat regex'i yazılmaz. Mevcut yardımcılar:

- `RenderedPage.sd.prices`: `measure.js` içindeki görünür fiyat sayacı. Huni bunu `prices_on_site` diye kullanır.
- Huni modülü çalıştıysa `FunnelData.pricing` içindeki `prices`. Huni yoksa veya boşsa yalnızca `sd.prices` bakılır.
- Fiyat sayfası yolu için `keywords.has("pricing_pages", ...)` tek başına yetmez. Fiyatı olmayan bir `/pricing` sayfası ücretli ürün sayılmaz.

Tetik: render edilen sayfalardan en az birinde `sd.prices > 0`, veya huni fiyat özetinde fiyat var. Hiç fiyat yoksa bulgu yok. Ücretsiz ve açık kaynak sayfa buraya girmez.

## Sosyal kanıt

Render edilen sayfaların herhangi birinde bir işaret yeter. İşaret varsa bulgu yok.

`RenderedPage` bugün gövde metnini tutmuyor. Başlıklar ve `sd.actions` "10.000 kişi kullanıyor" cümlesini taşımaz. Aynı ölçüm turunda `RenderedPage.text` eklenir: `document.body.innerText`, en fazla 20.000 karakter. `innerText` script ve style'ı zaten dışarıda bırakır. Yeni istek yok. Metin kanıta yazılmaz; check yalnızca işaret arar.

İşaretler, `fold()` sonrası:

1. Kelime: `keywords` → `social_proof.words`. TR: yorum, yorumlar, degerlendirme, puan, kullanici yorumu. EN: testimonial, testimonials, review, reviews, rating, rated.
2. Yıldız: metinde `★` veya `⭐`, ya da bir öğenin `aria-label` / `title` değeri `social_proof.stars` ile eşleşir: "5 stars", "5 yıldız", "rated 5". Yıldız alanı için ölçüm `starLabels` listesini en fazla 10 kısa etiket olarak taşır.
3. JSON-LD: `RenderedPage.jsonld` içinde `@type` değeri `AggregateRating` veya `Review`.
4. Sayı kalıbı: `social_proof.count_prefix` ile bir sayı yan yana. TR: kullanici, kisi kullaniyor, ekip. EN: used by, trusted by, users, customers. Kalıp: önek ve ardından 1–3 basamak + isteğe bağlı binlik, veya `10k`, `10,000`. "kullanıcı" tek başına, sayı yoksa işaret değildir.
5. `blockquote` ve aynı kartta kişi adı. Ad: blockquote'dan sonraki 80 karakterde iki kelimelik özel ad, veya `cite` / `figcaption`. Yalnızca blockquote, ad yoksa işaret değildir.
6. Rozet host'u `external_links` veya `loaded_hosts` içinde: `trustpilot.com`, `g2.com`, `producthunt.com`, `capterra.com`. Liste `config.py` → `web_social_proof_hosts`.
7. Metin: "Featured on Product Hunt", "Product Hunt", "Trustpilot". Bunlar `social_proof.badges` içinde, TR ve EN dosyalarında aynı marka adlarıyla durur.

Bir işaret yeter. Üç yorum şartı yok.

## Kanıt

```json
{
  "page": "/",
  "prices": 2,
  "checked": ["words", "stars", "schema", "count", "quote", "badge"]
}
```

`prices` görülen fiyat sayısı. `checked` bakılan işaret türleri; bulunan işaret kanıta yazılmaz çünkü bulgu o zaman yoktur. Sayfa metni, yorum cümlesi ve kişi adı yazılmaz.

## Önem

- `sd.prices >= 2` veya birden fazla fiyat: `MEDIUM`. Ücretli ürün sayfası, kanıt yok.
- Tek fiyat: `LOW`. Tek bir "bağış $5" veya tek satırlık fiyat olabilir.

## Yanlış alarm

- Fiyat yok. Açık kaynak, ücretsiz araç. Bulgu yok.
- Yorumlar JS widget ile geldi ve render metninde "reviews" veya yıldız duruyor. Bulgu yok.
- "Featured on Product Hunt" metni veya `producthunt.com` rozeti var. Bulgu yok.
- JSON-LD `AggregateRating` var, görünür yorum yok. Bulgu yok.
- "Trusted by 2,000 teams" var. Bulgu yok.
- Fiyat yalnızca `<script>` içinde, `sd.prices` 0. Bulgu yok.

Widget ölçüm anından sonra yüklenirse metin boş kalır ve bulgu çıkabilir. Bu kaçırılan durum değil, yanlış alarm riskidir. Render'ın mevcut bekleme süresi uzatılmaz.

## Fixture'lar

Test `RenderData` kurar, ağ yok. Üç yapı:

1. Düz sayfa metni: "$14.99 Pro" ve "$4.99/ay", `prices` 2, metinde yorum/yıldız/sayı/rozet yok, JSON-LD yok. Bulgu, `MEDIUM`.
2. Next benzeri: fiyat metni var, `jsonld` boş dizi, `text` yalnızca özellik listesi. Bulgu.
3. WordPress benzeri: tek fiyat "$7.99", `prices` 1, kanıt işareti yok. Bulgu, `LOW`.

Yanlış alarm fixture'ları:

4. Aynı fiyatlar, `text` içinde "Trusted by 1,200 riders". Bulgu yok.
5. Fiyat var, `text` içinde "Featured on Product Hunt". Bulgu yok.
6. Fiyat yok, metin boş vitrin. Bulgu yok.
7. Fiyat var, `jsonld` içinde `AggregateRating`. Bulgu yok.
8. Fiyat var, `starLabels` içinde "5 stars". Bulgu yok.

Faz 1 kayıt defterinde id yok. Etki kartı tr ve en dolu, `fix_minutes` pozitif.

## Kullanıcı metni

"Güvenli" yok. Kişi adı ve yorum cümlesi metne girmez.

TR:

- title: "Ücretli sayfada sosyal kanıt yok"
- description: "Sayfada fiyat var, ama yorum, puan, kullanıcı sayısı, müşteri logosu veya basın izi görünmüyor."
- why_it_matters: "Fiyatı gören ziyaretçi, başkasının bu ürünü kullandığını da görmek ister. Hiçbir iz yoksa ödeme adımından önce tereddüt eder."
- nasıl düzeltilir: gerçek bir kullanıcı yorumunu adı ve kısa sonucuyla koy; varsa mağaza puanını veya "kaç kişi kullanıyor" sayısını fiyatın yanına yaz; uydurma yorum ve uydurma sayı ekleme.
- fix_prompt: fiyat bölümünün yanına sosyal kanıt ekle. Elimdeki gerçek yorum, puan veya kullanıcı sayısını kullan. Yoksa boş bir "yorumlar" başlığı koyma ve sayı uydurma. Fiyatları değiştirme.

EN aynı anlamda.

Etki kartı: `ease` moderate, `fix_minutes` 90. `who` "Fiyatı gören ziyaretçi". Gerçek yorum toplamak düğme değiştirmekten uzun sürer; kart bunu söyler, istatistik vermez.

## checks.md

```
### web.trust.social_proof_missing
Yakalar: render edilen sayfada görünür fiyat var (`sd.prices` veya huni fiyat özeti) ama yorum kelimesi, yıldız, AggregateRating/Review, sayılı "kullanıcı / trusted by" kalıbı, adlı blockquote veya Trustpilot/G2/Product Hunt rozeti yoksa. İki ve daha fazla fiyatta medium, tek fiyatta low.
Kaçırabilir: ölçümden sonra yüklenen yorum widget'ı, yalnızca görseldeki logo şeridi, sayının yazıyla yazıldığı "binlerce kullanıcı" cümlesi.
```
