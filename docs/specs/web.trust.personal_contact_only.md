# web.trust.personal_contact_only

Faz 1 web check'i. Uygulama bu dosyaya göre yapılır.

## Kimlik

| | |
|---|---|
| id | `web.trust.personal_contact_only` |
| sınıf | `WebCheck` |
| phase | `1` |
| module | yok |
| category | `CONVERSION` |
| default_severity | `LOW` |
| yükseltme | Ödeme sağlayıcısı izi varsa `MEDIUM` (aşağıda) |
| ağ | Yok. Toplanmış sayfaların HTML'i. Form gönderilmez. E-posta adresine, `mailto:` hedefine ve harici adrese istek atılmaz |

Kategori listesinde `trust` yoktur. Bulgu satış kararını etkilediği için `CONVERSION`.

## Ne yakalar

Ücretli bir ürün satan sitede, ziyaretçinin gördüğü tek iletişim yolu ücretsiz posta servisidir (gmail.com, outlook.com, …). Sitede alan adına ait bir e-posta, iletişim formu ve şirket adı yoktur.

İkinci sinyal, bulgunun şartı değildir: telif satırındaki ad, ürün adı ve alan adıyla örtüşmüyorsa `evidence.copyright_mismatch` true olur. Örtüşme varsa bu bir marka sayılır ve bulgu üretilmez.

## Ücretli ürün

Aşağıdakilerden biri, toplanmış sayfalarda. Hiçbiri yoksa bulgu yoktur. Ücretsiz site, belge, kişisel blog raporlanmaz.

1. Dönemli veya para birimli bir fiyat. `web.funnel.annual_discount_mismatch` ile aynı para birimi kuralı. Dönem şart değil; `$7` veya `100 TL` yeter. Sayı `<script>` içindeyse sayılmaz.
2. Plan sözü, yalnızca kısa öğede: `button`, `a`, `h1`–`h3`, veya sınıf/id içinde `plan` / `price` / `pricing` geçen öğe. Sözler `keywords` → `pricing.plan_words`: Pro, Upgrade, Premium, Subscribe, Satın al, Abone ol, Yükselt. Gövde paragrafındaki "pro tips" veya "ücretli" geçişi sayılmaz (known-issues A4 ile aynı gerekçe: uzun metin yanlış alarm üretir).
3. Ödeme sağlayıcısı: `script src` veya `a href` host'u `stripe.com`, `js.stripe.com`, `paddle.com`, `lemonsqueezy.com`. Düz metindeki "stripe" kelimesi yetmez.

(3) varsa önem `MEDIUM`. Yalnızca (1) veya (2) varsa `LOW`. Gerekçe: kart bilgisi alan bir sayfada kişisel posta kutusu daha ağırdır; "Pro" yazısı tek başına daha zayıf bir sinyaldir.

## E-posta

Aranan yerler, sayfanın tamamı değil:

- `mailto:` bağlantıları (her yerde; tıklanabilir iletişim yoludur)
- `footer`, `header`, `address`, `[role=contentinfo]` içindeki metin
- Yolu iletişim sayfası olan, collector'ın zaten çektiği sayfanın tamamı. Kelimeler `keywords` → `contact.paths`: iletisim, bize-ulasin, contact, support

Gövde paragrafı, yorum ve referans cümlesindeki adres sayılmaz. "Müşterimiz jane@gmail.com dedi ki" bulgu çıkarmaz.

Serbest posta alan adları `config.py` → `web_free_mail_domains`. Başlangıç: `gmail.com`, `googlemail.com`, `outlook.com`, `hotmail.com`, `live.com`, `yahoo.com`, `icloud.com`, `me.com`, `proton.me`, `protonmail.com`, `yandex.com`, `gmx.com`. Alt alan adı da serbest sayılır (`mail.gmail.com` değil; host'un kayıtlı alanı bu listede mi). Liste dil dosyasında durmaz; alan adları dile ait değildir.

Alan adına ait adres: adresin alan adı, sitenin kayıtlı alan adıdır veya onun alt alan adıdır (`hello@siten.com`, `destek@mail.siten.com`). Böyle bir adres varsa bulgu yoktur. Serbest adres yanında durması da yeter; "tek yol" bozulmuştur.

## İletişim formu

Şunlardan biri varsa bulgu yoktur:

- `input[type=email]` içeren bir `form`
- Düğme veya başlığı `keywords` → `contact.actions` ile eşleşen bir `form`: iletişim, bize yazın, contact, contact us, send message
- İletişim yolu olan bir iç link (`contact.paths`)

Form gönderilmez, alan doldurulmaz.

## Şirket veya marka

Bulgu için şirket adı da olmamalıdır. Varsa check susar:

- JSON-LD `Organization` veya `LocalBusiness` içinde `name`
- `Ltd`, `LLC`, `Inc`, `GmbH`, `A.Ş.`, `A.S.`, `Şti`, `Limited` taşıyan kısa bir footer/header satırı (80 karakteri aşan paragraf sayılmaz)
- Telif satırındaki ad, ürün veya alan adıyla örtüşüyorsa

Örtüşme: telif satırından yıl ve `©` `copyright` `telif` kelimeleri atılır. Kalan parçalar 3 karakterden uzunsa, `fold()` sonrası, sitenin kayıtlı alan adının etiketleriyle veya `<title>` / `<h1>` ürün adının kelimeleriyle kesişiyor mu. `Invoice to CSV` ile `invoicetocsv.com` örtüşür. `Jane Doe` ile örtüşmez.

Örtüşmeyen telif, şirket adı sayılmaz. Bu durumda bulgu çıkabilir ve `copyright_mismatch: true` yazılır. Telif satırı yoksa bu alan `false` olur; diğer şartlar tutuyorsa bulgu yine çıkar.

## Evidence

Tam adres, yerel kısım (`jane`) ve görünen ad yazılmaz. Yalnızca serbest posta alan adı.

```json
{
  "page": "/",
  "mail_domains": ["gmail.com"],
  "paid_signal": "provider",
  "copyright_mismatch": true
}
```

`paid_signal`: `price`, `plan` veya `provider`. `mail_domains` en fazla 3, sıralı, tekrarsız. Test, bulgunun JSON'unda `@` ve adresin yerel kısmı olmadığını doğrular.

## Ne zaman raporlamaz

- Ücretli ürün sinyali yok.
- Hiç e-posta yok.
- Alan adına ait bir e-posta var.
- İletişim formu veya iletişim sayfası linki var.
- Şirket adı, tüzel ek veya örtüşen telif var.
- Serbest adres yalnızca gövde paragrafında.

## Yanlış alarm

- Kişisel blog, gmail footer'da, fiyat yok.
- Hem `destek@siten.com` hem gmail.
- Stripe var, yanında iletişim formu var.
- Referans metnindeki gmail, footer'da form var.
- "Acme Ltd." + gmail: şirket adı var, bulgu yok.
- Telif "© 2026 Invoice to CSV", ürün aynı ad: örtüşme, bulgu yok.

## Testler

Ağ yok. Üç yapı: düz HTML, Next.js benzeri (`<footer>` + plan düğmesi), WordPress benzeri (alt bilgi widget'ı + Stripe `script src`).

| # | Durum | Beklenen |
|---|---|---|
| 1 | Fiyat + yalnızca `mailto:jane@gmail.com` + telif "Jane Doe" + başlık "Invoice to CSV" | Bulgu. `mail_domains` `["gmail.com"]`, `copyright_mismatch` true, JSON'da `jane` ve `@` yok |
| 2 | Aynı, bir de `hello@siten.com` | Bulgu yok |
| 3 | Ücretli + gmail + `input type=email` formu | Bulgu yok |
| 4 | Gmail var, fiyat/plan/ödeme yok | Bulgu yok |
| 5 | Gmail yalnızca `<article>` içinde, footer'da adres yok | Bulgu yok |
| 6 | Stripe script + footer'da outlook.com, form yok, tüzel ek yok | Bulgu, önem `medium`, `paid_signal` `provider` |
| 7 | "Pro" düğmesi + `support@outlook.com`, fiyat yok | Bulgu, önem `low`, `paid_signal` `plan` |
| 8 | "Acme Ltd." + gmail + fiyat | Bulgu yok |
| 9 | Telif ürün adıyla aynı + gmail + fiyat | Bulgu yok |
| 10 | WordPress alt bilgi, gmail, fiyat, form yok | Bulgu var |

i18n alanları tr ve en `checks/web.{tr,en}.yaml` içinde tam. Faz 2 etki kartı yok.

## Müşteri metni

"Güvenli" yok. Adresin yerel kısmı metne de girmez.

TR:

- title: "Ücretli üründe tek iletişim kişisel e-posta"
- description: "Sitede ödeme veya ücretli plan var. Ziyaretçinin yazabileceği adres {domain} üzerinde; alan adına ait bir e-posta, iletişim formu veya şirket adı görünmüyor."
- why_it_matters: "Kart bilgisi bırakacak kişi, yanıtı kişisel bir posta kutusundan gelecek bir işletmeye daha az güvenir. İade ve fatura sorusunda kime yazacağı da belirsiz kalır."
- fix_steps: alan adında bir adres aç (`destek@…`); footer ve iletişim sayfasında onu kullan; kısa bir iletişim formu ekle; telif satırına ürün veya şirket adını yaz.
- fix_prompt: footer ve iletişim bölümündeki kişisel posta adreslerini bul; bunları alan adına ait bir adresle değiştir; iletişim formu yoksa ekle; telif satırını ürün adıyla örtüşecek şekilde güncelle. Yeni adrese istek atma, sadece metni değiştir.

EN aynı anlamda. `text_params.domain`, `mail_domains` listesinin virgülle birleşimi.

## checks.md

```
### web.trust.personal_contact_only
Yakalar: ücretli üründe (fiyat, kısa öğede plan sözü veya Stripe/Paddle/Lemon script'i) görünen tek e-posta serbest posta servisindeyse; alan adı adresi, iletişim formu ve şirket adı yoksa. Kanıtta yalnızca alan adı durur.
Kaçırabilir: adresi resimde gösteren sayfalar, gövde paragrafına gömülü ve footer'da olmayan gerçek iletişim adresleri, iletişim sayfası collector'ın çekmediği bir yoldaysa oradaki form.
```

## Bilinçli bırakılanlar

E-posta kutusuna doğrulama postası atılmaz. Adres çalışıyor mu bakılmaz. Marka, logo resminden okunmaz. Ödeme sağlayıcısı listesi bu üç host ile sınırlıdır; iyzico ve PayTR bu check'in şartı değildir (metin içinde "iyzico" geçmesi tek başına ücretli ürün sayılmaz, fiyat veya plan sözü varsa onlar sayılır).
