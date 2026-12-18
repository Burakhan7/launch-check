# web.conversion.header_cta_offsite

Kaynak: 18 Aralık 2026 araştırma taraması, daria.gg. Header'daki öne çıkan düğme "Join the Community" ve `discord.gg` davetine gidiyor. Ürünü başlatan "Add to Discord" (`/install`) header'da yok, yalnızca hero'da.

## Kimlik

| | |
|---|---|
| id | `web.conversion.header_cta_offsite` |
| faz | `2` |
| sınıf | `RenderCheck` |
| module | `render` |
| category | `CONVERSION` |
| default_severity | `MEDIUM` |
| ağ | Yok. Render'ın zaten açtığı sayfalar. Yeni tıklama, yeni gezinti yok |

Faz 1 seçilmedi. Header JS ile çiziliyor olabilir; "renkli, buton görünümlü" kararı hesaplanmış stile bakar. Sunucu HTML'i bunu vermez. Faz 1 kayıt defterinde bu id yoktur.

## Toplama

`RenderedPage` bugün header düğmesinin hedefini ve vurgusunu tutmuyor. `internal_links` yalnızca adrestir. `sd.actions` header'ı bilerek dışarıda bırakır.

Aynı `measure.js` turunda, yeni istek olmadan, `RenderedPage.header_actions` eklenir. En fazla 12 kayıt:

```json
{"text": "Join the Community", "href": "https://discord.gg/ornek", "prominent": true}
```

Kapsam: `header`, `nav`, `[role=banner]`, `[role=navigation]` içindeki `a[href]`, `button` ve `[role=button]`. `href` mutlak, sorgu dizesi ve `#` atılmış. Metin `label()`, en fazla 80 karakter.

`prominent` true olur, şunlardan biri yeter:

- öğe `button` veya `role=button`
- class `btn`, `button`, `cta` veya `primary` taşır (mevcut `PROMINENT_CLASS_RE` ile aynı fikir)
- hesaplanmış arka plan saydam değildir ve header'ın arka planından farklıdır

Düz metin linki `prominent` false kalır.

## Tetikleme

Yalnızca ana sayfa (`pages[0]`). Header'daki `prominent` kayıtlar alınır.

Bulgu için hepsi gerekir:

1. En az bir vurgulu header düğmesi var.
2. Bu vurgulu düğmelerin hepsinin hedefi topluluk veya sosyal alandır. Host listesi `config.py` → `web_community_hosts`: `discord.gg`, `discord.com`, `t.me`, `telegram.me`, `x.com`, `twitter.com`, `facebook.com`, `linkedin.com`, `reddit.com`, `youtube.com`, `instagram.com`, `tiktok.com`. `discord.com` yalnızca yolu `/invite` ile başlıyorsa topluluktur.
3. Header'da, vurgulu olsun olmasın, başlangıç hedefi olan başka bir düğme veya link yoktur.

Başlangıç hedefi, aynı sitenin yolu veya metni şu listelerden birine uyuyorsa:

- `keywords` → `header_start.paths`: install, signup, sign-up, register, download, pricing, app, get-started, kayit, indir, kurulum, basla
- `keywords` → `header_start.texts`: get started, start free, try free, sign up, download, install, add to, basla, kayit ol, indir, kur, dene

Aynı sitedeki `/install` başlangıçtır. Hero'daki başlangıç düğmesi header'da yoksa bulguyu düşürmez. Örnek sitedeki durum budur.

## Discord botu

Header düğmesinin hedefi ürünün kendisiyse bulgu yoktur:

- `discord.com/oauth2/authorize`
- `discord.com/api/oauth2/authorize`
- aynı sitenin `/install` yolu

`discord.gg/...` ve `discord.com/invite/...` kurulum değildir, topluluktur.

## Kanıt

```json
{
  "page": "/",
  "button": "Join the Community",
  "host": "discord.gg",
  "start_in_header": false
}
```

Davet kodu, sorgu dizesi ve tam URL yazılmaz. Yalnızca host. `button` metni 80 karakter.

## Önem

`MEDIUM`. Header'daki tek vurgulu eylem ziyaretçiyi üründen çıkarır. Hero'da başlangıç olsa bile header'ı okuyan ziyaretçi onu görmeyebilir.

## Yanlış alarm

- Header'da hem "Join the Community" hem "Get started" / "Add to Discord" var. Bulgu yok.
- Discord botu, header düğmesi `discord.com/oauth2/authorize?...`. Bulgu yok.
- Header'da topluluk linki var ama vurgulu değil; vurgulu düğme "Start free" ve aynı siteye gidiyor. Bulgu yok.
- Header'da hiç vurgulu düğme yok. Bulgu yok.
- Vurgulu düğme `youtube.com` üzerindeki ürün videosuna gidiyor ve header'da başlangıç düğmesi de var. Bulgu yok.

## Fixture'lar

Test `RenderData` kurar, ağ yok. Üç yapı:

1. Düz header: tek vurgulu link "Join the Community" → `https://discord.gg/abc`. Bulgu. `host` `discord.gg`, kanıtta `abc` yok.
2. Next benzeri `header > nav`: vurgulu "Topluluğa katıl" → `https://t.me/ornek`, hero'da "Hemen başla" → `/kayit`. Bulgu. Hero header sayılmaz.
3. WordPress benzeri menü: vurgulu düğme class `btn` , hedef `https://www.facebook.com/ornek`. Bulgu.

Yanlış alarm fixture'ları:

4. Aynı header'da vurgulu topluluk düğmesi ve "Get started" → `/signup`. Bulgu yok.
5. Vurgulu "Add to Discord" → `https://discord.com/oauth2/authorize?client_id=1`. Bulgu yok. Kanıt üretilmediği için `client_id` zaten yazılmaz.

Ek: class'sız, arka planı header ile aynı düz link `https://x.com/ornek`. Bulgu yok. Faz 1 `for_target(..., 1)` bu id'yi içermez. Etki kartı tr ve en dolu.

## Kullanıcı metni

"Güvenli" yok.

TR:

- title: "Header'daki öne çıkan düğme siteden dışarı gidiyor"
- description: "Header'daki vurgulu düğme ({button}) {host} adresine gidiyor. Ürünü başlatan bir düğme header'da yok."
- why_it_matters: "Ziyaretçi ilk bakışta header'daki düğmeye basar. O düğme topluluğa gidiyorsa ürünü denemeden siteden ayrılır."
- nasıl düzeltilir: header'daki vurgulu düğmeyi kayıt, deneme, indirme veya kuruluma bağla; topluluk linkini düz bir menü linki olarak bırak veya başlangıç düğmesinin yanına ikinci sırada koy.
- fix_prompt: header'daki vurgulu düğmeyi bul. Hedefi Discord daveti, Telegram veya sosyal ağ ise onu başlangıç adresine çevir (`/install`, kayıt veya deneme). Topluluk linkini header'da düz link olarak tut. Hero'daki mevcut başlangıç düğmesine dokunma.

EN aynı anlamda. `text_params`: `button`, `host`.

Etki kartı: `ease` easy, `fix_minutes` 20. `who` "Ana sayfayı açan ziyaretçi". Zaman çizelgesinde rakam yok.

## checks.md

```
### web.conversion.header_cta_offsite
Yakalar: ana sayfa header'ındaki vurgulu düğmelerin hepsi topluluk veya sosyal alana gidiyorsa ve header'da kayıt, deneme, indirme veya kurulum hedefi yoksa. Discord OAuth ve `/install` kurulum sayılır, davet linki sayılmaz.
Kaçırabilir: vurgusu yalnızca hover renginde olan düğme, header yerine sabit bir çubukta duran ve `header`/`nav` dışında kalan düğme, ölçüm anında henüz çizilmemiş menü.
```
