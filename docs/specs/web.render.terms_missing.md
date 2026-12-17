# web.render.terms_missing

Ortak motor, toplama alanı (`link_labels`), çift bulgu kuralı ve test düzeni `web.render.privacy_missing.md` içindedir. Bu dosya yalnızca terms farklarıdır.

## Kimlik

`web.render.terms_missing`. `RenderCheck`, `phase = 2`, `module = "render"`, `category = PROD_READINESS`, `default_severity = LOW`.

Önem ticaret sinyali olsa da `LOW` kalır. `evidence.severity_reason` yine `no_commerce` veya `commerce` yazılır; severity değişmez. Böylece rapor, ödemeli sitede de kullanım şartını low gösterir (Faz 1 `web.legal.terms_missing` ile aynı tavan).

## Eşleşme

`keywords` → `legal.terms`: terms, conditions, tos, kullanim sart, kullanim kosul, hizmet sart, sozlesme, eula.

Privacy kelimesi terms'i susturmaz. `/legal` + metin "Privacy" terms değildir. `/legal` + metin "Legal" veya "Yasal", ya da metni boş `/legal`, terms'dir.

`web_privacy_policy_hosts` terms için kullanılmaz.

`ctx.parent_findings` içinde `web.legal.terms_missing` varsa `[]`. Privacy bulgusu bu check'i susturmaz.

## Testler

RenderData fixture, ağ yok. Privacy spec'indeki kabul tablosunun terms sütunu burada ayrı ayrı assert edilir. Ek olarak:

| # | Durum | Beklenen |
|---|---|---|
| 1 | Footer "Terms" veya `/terms` | Bulgu yok |
| 2 | Yalnızca "Privacy" linki | Bulgu var, low |
| 3 | Banner metni "Kullanım koşulları" | Bulgu yok |
| 4 | TR footer "Kullanım şartları", href `/sayfa` | Bulgu yok (`link_labels`) |
| 5 | Faz 1 `web.legal.terms_missing` ebeveyn bulgusu | Bulgu yok |
| 6 | Fiyat var, terms linki yok | Bulgu var, severity yine low |
| 7 | Papa Radio benzeri boş DOM | Bulgu var |

Faz 1 kayıt defterinde id yoktur. Etki kartı tr/en dolu.

## Müşteri metni

TR:

- title: "Çizilen sayfada kullanım şartları linki yok"
- description: "Sayfa tarayıcıda açıldığında kullanım şartlarına giden bir link görünmüyor."
- why_it_matters: "Ücretli bir hizmette veya hesap açılan sitede ziyaretçi kuralları, iadeyi ve hesabın kapanmasını göremiyor."
- fix_steps: kullanım şartları sayfası yaz; linkini footer'a ve kayıt ekranına koy.
- fix_prompt: footer'a kullanım şartları linki ekle. Sayfa yoksa `/terms` taslağı oluştur. Gizlilik linkine dokunma.

EN aynı anlamda.

Etki kartı: `who` "Hesap açan veya satın alan ziyaretçi", `ease` easy, `fix_minutes` 40. Rakam yok, "güvenli" yok.

## checks.md

```
### web.render.terms_missing
Yakalar: çizilen sayfalarda kullanım şartları linki (adres veya metin) yoksa. Faz 1 aynı bulguyu verdiyse ikincisi yazılmaz. Önem low kalır.
Kaçırabilir: tıklanınca DOM'a eklenen metin, açılmayan sayfadaki tek link, yalnızca "legal" yazıp kullanım şartı olmayan bir menü başlığı dışında bırakılan `/legal` + "Privacy" çifti (o privacy'dir).
```
