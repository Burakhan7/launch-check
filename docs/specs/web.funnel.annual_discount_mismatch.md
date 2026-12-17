# web.funnel.annual_discount_mismatch

Faz 1 web check'i. Uygulama bu dosyaya göre yapılır; davranış burada yazılanla sınırlıdır.

## Kimlik

| | |
|---|---|
| id | `web.funnel.annual_discount_mismatch` |
| sınıf | `WebCheck` (`checks/web/`). `FunnelCheck` değil: Faz 2 huni yürüyüşüne girmez, tarayıcı açmaz |
| phase | `1` |
| module | yok (`None`) |
| category | `CONVERSION` |
| default_severity | `MEDIUM` |
| ağ | Yok. Yalnızca `WebContext.pages` içindeki, collector'ın zaten çektiği HTML. Yeni istek, JS çalıştırma, fiyat sayfasını ayrıca açma yok |

Faz 2 modülleri `phase == 2` süzdüğü için bu check derin taramada yeniden çalışmaz. Faz 1 bulgusu, varsa, mevcut kopyalama yoluyla Faz 2 raporunda durur.

## Ne yakalar

Fiyatın yazdığı yerde yıllık indirim iddiası vardır, ama aynı plandaki aylık ve yıllık fiyatlar bu iddiayı tutmaz.

Örnek: aylık $7, yıllık $84 (12 × 7) ve kartta "Save 22%" yazıyor. İndirim 0 puandır.

## Nerede bakar

`ctx.pages` üzerinde, başkasına istek atmadan:

1. `pages[0]` (ana sayfa) her zaman.
2. Collector'ın zaten çektiği diğer sayfalardan, yolu veya `<title>` / ilk `<h1>` metni fiyat sayfası olanlar. Kelimeler `keywords/tr.yaml` ve `keywords/en.yaml` içinde `pricing.paths`: fiyat, fiyatlar, plan, planlar, ucret, pricing, prices, plans, billing. Eşleşme `fold()` + kelime sınırı; `*` önek kuralı mevcut `keywords.py` ile.

Blog, doküman, yasal sayfa ve diğer iç sayfalar taranmaz. Fiyat cümlesi oralarda geçse de bulgu yoktur.

`<script>`, `<style>`, `<noscript>` metni fiyat da iddia da sayılmaz. Fiyatlar yalnızca JS ile basılıyorsa HTML'de sayı yoktur; bu durumda bulgu üretilmez.

## Fiyatı çıkarma

Para birimi, sayının aynı metin düğümünde veya 8 karakter yanında durmalı: `$` `€` `£` `₺`, ya da kelime olarak `TL`, `TRY`, `USD`, `EUR`, `GBP`.

Sayı: binlik ayırıcı boşluk, nokta veya virgül (`1.299`, `1,299`, `1 299`); ondalık son ayracı bir veya iki basamak (`7,50`, `5.75`). Hem `7.00` hem `7,00` kabul. Para birimi yoksa sayı fiyat değildir.

Her fiyatın kendi penceresi vardır: metin düğümü ve sağından solundan 40 karakter. Pencere kartın tamamı değildir; iki planın cümlesi birbirine karışmasın.

Pencereye göre tür, bu sırayla:

1. Yıllık toplam: pencerede yıllık-toplam işareti var, aylık işaret yok. İşaretler: `/yr`, `/year`, `per year`, `a year`, `/yıl`, `yıllık`, `billed yearly`, `billed annually`, `annually`, `yıllık faturalanır`, `yıllık ödenir`.
2. Yıllık planın aylık karşılığı: pencerede aylık işaret var ve aynı pencerede yıllık faturalama cümlesi var (`billed yearly`, `billed annually`, `yıllık faturalanır`, `yıllık ödenir`). Örnek: `$5.75/mo billed yearly`. Bu, aylık planın fiyatı değildir.
3. Aylık plan: pencerede yalnızca aylık işaret. İşaretler: `/mo`, `/month`, `per month`, `a month`, `monthly`, `/ay`, `aylık`, `her ay`.
4. Dönem işareti yoksa fiyat yok sayılır. Üstü çizili "eski fiyat", etiketsiz sayı ve KDV satırı eşleşmeye girmez.

Kelime listeleri dile göre ayrıdır (`pricing.monthly`, `pricing.yearly_total`, `pricing.yearly_billed`). TR ve EN dengeli tutulur. Yeni bir dil eklenince listeye eklenir; Python'da düz yazılmaz.

## Planı ayırma

Bir plan, içinde tam bir aylık fiyat ve tam bir yıllık fiyat (toplam veya aylık karşılık) bulunan en küçük öğedir. Öğede ikinci bir aylık fiyat varsa o öğe plan değildir; çocuklarına inilir.

- Aynı kartta toggle nedeniyle iki fiyat birden HTML'de duruyorsa (biri `hidden` veya `display:none` olsa bile) ikisi de okunur. Faz 1 görünürlük ölçmez.
- Sayfada tek çift varsa ve iddia kartın dışında, sayfanın aylık/yıllık anahtar metnindeyse (`monthly`/`yearly`, `aylık`/`yıllık`) iddia o tek çifte uygulanır.
- Birden fazla plan varsa iddia yalnızca kendi kartının içindekine uygulanır. Üstteki ortak anahtar metnindeki iddia ("Save 20% on annual") her karta uygulanır; çünkü o metin hiçbir kartın içinde değildir ve dönem kelimesi taşır.
- Eşleşme bulanık kalırsa (bir kartta iki aylık, bir yıllık, hangisi hangi plana ait belli değil) o kart atlanır. Bulgu için tahmin yok.

## İddia

Kartta (ortak anahtar kuralı yukarıda) şunlardan biri:

- Yüzde: `Save 22%`, `22% off`, `%20 tasarruf`, `%20 indirim`, `20% tasarruf`, `yüzde 20`. Yakalanan sayı 1 ile 80 arasındaysa iddiadır. 0, 100 ve 80 üstü yok sayılır.
- Ay hediye: `2 months free`, `2 ay bedava`, `2 ay hediye`, `1 ay ücretsiz`. Ay sayısı yalnızca 1, 2 veya 3 ise iddiadır. İddia puanı `N / 12 * 100`.

İddia yoksa bulgu yoktur.

## Hesap ve tolerans

- Yıllık toplam: gerçekleşen = `(1 - yıllık / (aylık * 12)) * 100`
- Aylık karşılık: gerçekleşen = `(1 - yıllık_aylık / aylık) * 100`
- Aylık 0 ise o plan atlanır.
- `abs(gerçekleşen - iddia) > tolerans` ise bulgu. Tolerans `config.py`: `web_annual_discount_tolerance_points: int = 2`. Yuvarlama payıdır. Eşitlik ve 2 puanın içi bulgu değildir.
- İddia gerçekleşenden büyük de olabilir, küçük de. İkisi de uyuşmazlıktır.

Tek bulgu, sayfa başına. `evidence.plans` en fazla 5 plan. Uyuşan planlar listeye girmez.

## Evidence

Ham HTML, tam cümle ve sorgu dizesi yok.

```json
{
  "page": "/pricing",
  "plans": [
    {
      "monthly": "7",
      "yearly": "84",
      "yearly_kind": "total",
      "claimed": 22,
      "actual": 0
    }
  ]
}
```

`yearly_kind`: `total` veya `per_month`. `actual` bir ondalık. Para birimi yazılmaz; müşteri metni sayıları kullanır.

## Ne zaman raporlamaz

- HTML'de dönemli fiyat yok (fiyat JS ile geliyor, span boş).
- Yalnızca aylık fiyat var, yıllık yok.
- İddia yok.
- Tek fiyatlı sayfa, karşılaştırılacak ikinci dönem yok.
- Fark toleransın içinde.
- Eşleşme bulanık.
- Sayfa fiyat sayfası değil ve ana sayfa da değil.
- Ücretsiz plan (aylık 0).

## Yanlış alarm

- "Save 22%" yazıp yanında yalnızca aylık fiyat göstermek (yıllık fiyat yok): raporlanmaz.
- Eski/yeni aylık fiyat (`$10` üstü çizili, `$7/mo`) yıllık iddia değildir.
- Doğru yüzde, 2 puanlık yuvarlama, ay hediyesi matematiği tutan kart.
- Başka bir kartın doğru indirimini, iddianın yazmadığı karta mal etmek.
- Blog yazısındaki "Save 20%" cümlesi.

## Testler

Ağ yok. HTML dizeleri fixture. En az bir pozitif, bir negatif yetmez; aşağıdakilerin hepsi var. Üç yapı: düz HTML kart, toggle ile iki fiyatın aynı DOM'da olduğu (biri gizli) sayfa, WordPress tarzı tablo.

| # | Yapı | Beklenen |
|---|---|---|
| 1 | Düz kart. Aylık $10, yıllık $96, "Save 20%" | Bulgu yok (tam 20) |
| 2 | Düz kart. Aylık $7, yıllık $84, "Save 22%" | Bulgu. `actual` 0, `claimed` 22 |
| 3 | Toggle. `$10/mo` ve `$8/mo billed yearly`, "Save 20%" | Bulgu yok |
| 4 | Aynı toggle, iddia "Save 40%" | Bulgu. `yearly_kind` `per_month` |
| 5 | `$10/mo`, `$100/year`, "2 ay bedava" | Bulgu yok (2/12) |
| 6 | `$10/mo`, `$120/year`, "2 months free" | Bulgu |
| 7 | TR. "aylık 100 TL", "yıllık 1.200 TL", "%20 tasarruf" | Bulgu |
| 8 | TR. "aylık 100 TL", "yıllık 960 TL", "%20 tasarruf" | Bulgu yok |
| 9 | `$10/mo` ve `$7.80/mo billed yearly`, "Save 22%" | Bulgu yok (aylık karşılık) |
| 10 | Yalnızca `$7/mo` ve "Save 22%" | Bulgu yok |
| 11 | İddia var, fiyatlar boş `<span>` içinde, sayı sadece `<script>` içinde | Bulgu yok |
| 12 | `$9/mo`, `$84/year`, "Save 22%" | Bulgu yok (gerçekleşen yaklaşık 22,2; tolerans) |
| 13 | Blog yolu `/blog/indirim`, ana sayfa değil | Bulgu yok |
| 14 | İki kart. Pro tutuyor, Basic tutmuyor. İddia yalnızca Basic kartında | Yalnızca Basic `plans` içinde |

Check Faz 1 kayıt defterindedir. `module` yoktur. i18n `title`, `description`, `why_it_matters`, `fix_steps`, `fix_prompt` hem `checks/web.tr.yaml` hem `checks/web.en.yaml` içindedir. Eksik metin testi bunu zaten yakalar. Faz 2 etki kartı gerekmez (`phase == 1`).

## Müşteri metni

Ton sade. "Güvenli" kelimesi yok.

TR:

- title: "Yıllık indirim, yazılan fiyatla tutmuyor"
- description: "{page} sayfasında yıllık indirim vaadi var, ama aylık ve yıllık fiyatlar bu oranı vermiyor."
- why_it_matters: "Ziyaretçi iki fiyatı yan yana görünce hesabı yapar. Vaat tutmuyorsa ödeme adımından önce güvensizlik oluşur ve satış düşer."
- fix_steps: fiyatları aynı para biriminde yan yana koy; yüzdeyi `1 - yıllık / (aylık × 12)` formülünden yaz; aylık karşılık gösteriyorsan bunu "yıllık faturalanır" diye belirt; tutmuyorsa ya yüzdeyi ya yıllık fiyatı düzelt.
- fix_prompt: fiyatlandırma bölümündeki aylık fiyat, yıllık fiyat ve indirim cümlesini bul; yıllık toplam mı aylık karşılık mı ayır; yüzdeyi fiyatlardan hesapla; metindeki yüzde veya "ay bedava" cümlesini bu hesaba göre düzelt; başka metne dokunma.

EN karşılıkları aynı anlamda, `page` parametreli. `text_params` sayfa yolunu ve ilk planın `claimed` / `actual` değerlerini verir.

## checks.md

```
### web.funnel.annual_discount_mismatch
Yakalar: ana sayfada veya zaten çekilmiş fiyat sayfasında, aynı plandaki aylık ve yıllık fiyatın, yazılan yüzdeyi veya "N ay bedava" iddiasını 2 puandan fazla şaşırması. Yıllık fiyat toplam da olabilir, "aylık karşılık, yıllık faturalanır" da.
Kaçırabilir: fiyatı yalnızca JS ile basan sayfalar, dönem kelimesi yazılmamış fiyatlar, bir kartta birden fazla aylık fiyat olduğu için eşleşmesi bırakılan planlar, taranmayan iç sayfalardaki fiyatlar.
```

## Bilinçli bırakılanlar

Yeni istek yok. Fiyat sayfası ana sayfadan linklenmemişse ve collector onu çekmemişse bakılmaz. Görselin içindeki fiyat okunmaz. Döviz kuru çevrilmez; karttaki iki fiyat aynı birimde kabul edilir, birim uyuşmazlığı ayrıca hesaplanmaz.
