# web.funnel.manual_payment

Faz 1 web check'i. Uygulama bu dosyaya göre yapılır.

Kaynak: hushwise.app gece taraması (2026-12-22). `/pricing` sayfasında tek satın alma yolu
"Email to buy a licence" bağlantısı ve "We reply with Zelle payment details" cümlesiydi; hiçbir
check bunu bulmadı.

## Kimlik

| | |
|---|---|
| id | `web.funnel.manual_payment` |
| sınıf | `WebCheck` |
| phase | `1` |
| category | `CONVERSION` |
| default_severity | `MEDIUM` |
| ağ | Yok. Toplanmış sayfaların HTML'i. E-posta adresine yazılmaz, bağlantı açılmaz |

## Ne yakalar

Ücretli ürünün satın alma yolu e-posta veya elle ödeme; sitede kartla ödeme ya da mağazadan
alma yolu yok. İki sinyalden biri ve aynı sayfada para birimli bir fiyat (`_pricing.find_prices`,
`<script>` içi sayılmaz) gerekir:

1. Metni satın alma diyen `mailto:` bağlantısı: `keywords` → `manual_payment.buy_words`
   (buy*, purchase*, order, get a licen*, satın al*, sipariş*, lisans al*). "Contact sales"
   satın alma sözü değildir.
2. Elle ödeme yöntemi (`manual_payment.methods`: Zelle, Venmo, Cash App, bank/wire transfer,
   IBAN, havale, EFT, Papara...) aynı metin düğümünde ya da 60 karakter içinde bir talimatla
   (`manual_payment.instructions`: pay by/via/with, payment details, once you've paid, ödeme
   bilgi*, ödemeyi, dekont*...). Yöntemin adı tek başına yetmez: bir fintech ürününün "Zelle
   işlemlerini takip et" cümlesi bulgu değildir.

## Susar

Taranan herhangi bir sayfada otomatik ödeme veya satış kanalı varsa: `script[src]`, `a[href]`,
`form[action]`, `iframe[src]` host'u Stripe, Paddle, Lemon Squeezy, Gumroad, Polar, FastSpring,
Chargebee, PayPal, Shopify, iyzico, PayTR, App Store, Google Play, Microsoft Store, itch.io,
Steam. Ücretsiz ürün (fiyat yok) raporlanmaz.

## Evidence

```json
{"page": "/pricing", "mailto_buy": true, "methods": ["zelle"]}
```

`methods` en fazla 3 öğe, sadeleştirilmiş (fold) adlarıyla. E-posta adresi yazılmaz.

## Kaçırabilir

Satın alma düğmesi bir formu açıp ödeme bilgisini sonra e-postayla gönderen siteler (form
gönderilmez); fiyatı yalnızca görselde yazan sayfalar; ödeme sağlayıcısı yalnızca uygulamanın
içinde olan masaüstü ürünler (o zaman bulgu yanlış olabilir: sağlayıcı izi sitede görünmez).

## Testler

`apps/api/tests/checks/web/test_manual_payment.py`: üç yapı (düz HTML, Next.js benzeri,
WordPress benzeri), Türkçe havale, tek başına mailto; yanlış alarm olarak sağlayıcı (aynı ve
başka sayfada, mağaza linki), fiyatsız sayfa, talimatsız yöntem adı, "Contact sales".
