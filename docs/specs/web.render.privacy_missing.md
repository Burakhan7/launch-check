# web.render.privacy_missing ve web.render.terms_missing

Faz 2, render şeridi. İki check aynı motoru kullanır. Kardeş dosya: `web.render.terms_missing.md` (kelime listesi, önem, metin). Ortak kurallar buradadır.

Faz 1 `web.legal.privacy_missing` ve `web.legal.terms_missing` sunucu HTML'i ile JS paketindeki rota dizesine bakar. Papa Radio gibi sayfayı JS ile çizen sitede ikisi de susar. Bu check'ler tarayıcının çizdiği DOM'a bakar.

## Kimlik

| | privacy | terms |
|---|---|---|
| id | `web.render.privacy_missing` | `web.render.terms_missing` |
| sınıf | `RenderCheck` | `RenderCheck` |
| phase | `2` | `2` |
| module | `render` | `render` |
| category | `PROD_READINESS` | `PROD_READINESS` |
| default_severity | `LOW` | `LOW` |

Faz 1 kayıt defterinde bu id'ler yoktur (`phase == 2`). Etki kartı zorunlu: `i18n/impact/web_deep.{tr,en}.yaml`.

## Çift bulgu

Faz 2 raporu Faz 1 bulgularını zaten kopyalar. `ctx.parent_findings` içinde `web.legal.privacy_missing` varsa privacy check'i `[]` döner. `web.legal.terms_missing` varsa terms check'i `[]` döner. Biri diğerini susturmaz: yalnızca gizlilik linki varsa terms bulgusu durur.

## Nerede aranır

`ctx.render.pages` üzerinde, yeni gezinti yok. Bir sayfada link yeter; check sayfa başına değil, tarama başına tek bulgu üretir.

Bugünkü alanlar yetmez. `internal_links` ve `priority_links` yalnızca adrestir, bağlantı metnini tutmaz. `sd.actions` görünür düğme ve link etiketidir ama `header, nav, footer, aside` içini atar. Footer'da metni "Privacy", adresi `/legal` olan bir link bu üç alanda da gizlilik sayılmaz. Kabul ölçütü bunu yasaklıyor.

Toplama genişlemesi, aynı `measure.js` turunda, yeni istek yok:

- Her `a[href]` için, chrome ve çerez banner'ı dahil, en fazla 80 kayıt: `{ "url": sorgu ve parçası atılmış adres, "text": en fazla 80 karakter }`.
- `RenderedPage.link_labels` ve `SdSignals` değil; sayfanın kendi alanı. Python `measure.js` çıktısındaki `linkLabels` anahtarını buraya yazar.
- Dış adresler de girer (iubenda, termly). Metin `label()` ile alınır; boş metin de durur, adres yolu yine eşleşebilir.

Check şunlara bakar:

1. `internal_links`, `priority_links` ve `external_links` anahtarlarının yolu
2. `link_labels` içindeki `url` yolu ve `text`
3. `sd.actions` etiketleri (banner düğmesi footer dışında ve görünürse burada da durur)

Gizli `a[href]` DOM'da duruyorsa adres eşleşmesi yeter. Görünürlük, adres eşlemesini düşürmez.

## Kelimeler

`keywords/tr.yaml` ve `keywords/en.yaml`. Mevcut `legal_pages` tek listedir ve iki check'i ayırmaz; ona dokunulmaz. Yeni anahtarlar:

`legal.privacy`: privacy, gizlilik, kvkk, kisisel veri, aydinlatma, datenschutz, cookie policy, cerez politika

`legal.terms`: terms, conditions, tos, kullanim sart, kullanim kosul, hizmet sart, sozlesme, eula

Eşleşme `fold()` ve kelime sınırı. `legal` tek başına terms sayılmaz. `/legal` adresi, metni "Privacy" veya "Gizlilik" ise yalnızca privacy'dir. Metni "Legal" veya "Yasal" ise terms'dir. Metin boş ve yol yalnızca `/legal` ise terms'dir (Faz 1 `TERMS_RE` içindeki `legal` ile aynı yön).

Bilinen politika host'ları, metin şartı olmadan privacy sayılır: `iubenda.com`, `termly.io`, `privacypolicies.com`. Host listesi `config.py` → `web_privacy_policy_hosts`. Terms için host kısayolu yok.

## Önem

İkisinin tabanı `LOW`.

Privacy, şu sinyallerden biri varsa `MEDIUM` (Faz 1 privacy ile aynı tavan):

- Herhangi bir sayfada `sd.prices > 0`
- `sd.actions` veya link yolu, `keywords` → `login.texts` / `login.paths` ile kayıt veya hesap açma diyorsa
- `external_links` veya `loaded_hosts` içinde `stripe.com`, `paddle.com`, `lemonsqueezy.com`

Gövde metnindeki "ücretli" kelimesi sinyal değildir.

Terms, sinyal olsa da `LOW` kalır. Faz 1 terms zaten low'dur. Sinyal yokken ikisi de low'dur: Papa Radio tetiklenir, önem low olur.

## Evidence

```json
{
  "pages": ["/"],
  "severity_reason": "no_commerce"
}
```

`severity_reason`: `no_commerce` veya `commerce`. Sayfa yolları en fazla 5. Müşteri metni link uydurmaz.

## Kabul

| Fixture | privacy | terms |
|---|---|---|
| Papa Radio benzeri: çizilmiş sayfada bu kelimeler ve host'lar yok | Bulgu, low | Bulgu, low |
| SPA footer'da `<a href="/privacy">Privacy</a>` | Yok | Varsa terms durur |
| Footer `<a href="/legal">Privacy</a>` (`link_labels` metni Privacy) | Yok | Yok değil, terms bakar |
| Çerez banner'ında "Gizlilik" linki veya düğmesi | Yok | — |
| Banner'da "Terms" | — | Yok |
| `parent_findings` içinde Faz 1 privacy | Yok | Faz 1 terms yoksa terms bağımsız |
| Fiyat veya Stripe var, link yok | Bulgu, medium | Bulgu, low |

Canlı siteye istek yok. Test, `RenderData` kurar. `link_labels` toplayıcısı için mevcut tarayıcı ölçüm testine bir cümle eklenir: footer linkinin metni `linkLabels` içine girer. Check testi tarayıcı açmaz.

Ayrıca: Faz 1 `for_target(..., 1)` bu id'leri içermez. Etki kartı tr/en dolu, `fix_minutes` pozitif tam sayı, zaman çizelgesinde uydurma rakam yok.

## Müşteri metni (privacy)

TR:

- title: "Çizilen sayfada gizlilik linki yok"
- description: "Sayfa tarayıcıda açıldığında gizlilik politikasına veya KVKK aydınlatma metnine giden bir link görünmüyor."
- why_it_matters: "Ziyaretçi verisini ne yaptığını göremiyor. Kayıt veya ödeme varsa mağazalar ve ödeme sağlayıcıları bu linki ayrıca ister."
- fix_steps: bir gizlilik sayfası yaz; linkini footer'a koy; çerez banner'ı kullanıyorsan orada da aynı link dursun.
- fix_prompt: çizilen sayfadaki footer ve çerez banner'ına gizlilik / KVKK linki ekle. Sayfa yoksa `/privacy` taslağı oluştur. Mevcut metni silme. Taslağı hukukçuya bırak.

EN aynı anlamda.

Etki kartı privacy: `who` "Sayfayı açan her ziyaretçi", `ease` easy, `fix_minutes` 40. Sonuç cümlesinde istatistik yok.

## checks.md

```
### web.render.privacy_missing
Yakalar: tarayıcının çizdiği sayfalarda gizlilik linki (adres, link metni, banner etiketi veya iubenda/termly) yoksa. Faz 1 aynı bulguyu verdiyse ikincisi yazılmaz. Ödeme veya hesap açma yoksa önem low, varsa medium.
Kaçırabilir: tıklanınca DOM'a sonradan eklenen banner, resmi okunamayan link, açılmayan iç sayfada duran tek link.
```

## Bilinçli bırakılanlar

Faz 1 check'i değişmez. JS paketindeki rota dizesi bu check'i susturmaz; susturan yalnızca çizilmiş DOM'daki link veya Faz 1'in zaten üretmiş olduğu bulgudur. Yeni sayfa açılmaz, form gönderilmez.
