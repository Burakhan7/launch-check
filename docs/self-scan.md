# Kendi sitemizi kendi aracımızla taradık

Launch Check'in herkese sunduğu taramayı önce kendi sitemizde (sonoyun.space) çalıştırıyoruz. Betik:
`python3 scripts/self_scan.py https://sonoyun.space`. Normal bir kullanıcı gibi canlı API'den hızlı ve
derin tarama başlatır.

## 2026-11-28: ilk tarama

| Tarama | Genel skor | Güvenlik | Yayına hazırlık | Performans | Dönüşüm |
|---|---|---|---|---|---|
| Hızlı | 87 | 76 | 96 | – | 100 |
| Derin | 85 | 74 | 96 | 100 | 86 |

Bulgular: critical 0, high 1, medium 4, low 6.

### Ne çıktı, ne yaptık

| Bulgu | Önem | Gerçek mi? | Ne yapıldı |
|---|---|---|---|
| Yasal metinde doldurulmamış alan (`https://yoursite.com`) | high | Yanlış alarm | Gizlilik sayfasında "ör. https://yoursite.com" bir açıklamaydı. Kural genelleştirildi: "ör." / "e.g." / "örneğin" / "for example" gibi bir işaretin hemen ardından gelen örnek alan adı artık sayılmıyor. |
| API dokümanı açık (`/swagger-ui.html`) | medium | Bulgu yanlış, altındaki hata gerçek | Sitede doküman yoktu. Asıl hata şuydu: uzantılı her yol (`/swagger-ui.html`, `/sitemap.xml`) dil kodu sanılıp 200 ve `lang="swagger-ui.html"` ile açılıyordu. Desteklenmeyen dil artık 404. Kural da sıkılaştırıldı: istenen yolu sayfaya yansıtan "bulunamadı" sayfaları doküman sayılmıyor. |
| KVKK onayı olmayan kişisel veri formu | medium | Yanlış alarm | Tarama formundaki "Site adresi" kutusu posta adresi sanılmıştı. `type="url"` / `autocomplete="url"` alanları artık kişisel veri sayılmıyor. |
| Erişilebilirlik: dil düğmesinin adı görünen yazıyla uyuşmuyor | medium | Gerçek | Ekran okuyucu adı görünen yazıyla başlıyor ("English: dili değiştir"). |
| Erişilebilirlik: yeşil başlık kontrastı düşük | medium | Gerçek | Açık temada yeşil `#059669` → `#047857` (beyaz zeminde ≈5.5:1). |
| Fiyatlar kolay bulunmuyor | medium | Bilinçli | Şu an her şey ücretsiz. "Ücretli" kelimesi Faz 3 duyurusundan geliyor; fiyat sayfası Faz 3'le birlikte eklenecek. |
| Sitemap yok | low | Gerçek (aynı 404 hatası) | `app/sitemap.ts` ve `app/robots.ts` eklendi. |
| Varsayılan favicon | low | Gerçek | create-next-app simgesi ve kullanılmayan svg'ler silindi; logo `icon.svg` ve `favicon.ico` olarak eklendi. |
| Telefonda küçük dokunma hedefleri | low | Gerçek | Header ve footer linkleri en az 32×32 px. |
| E-posta sahteciliğine açık (SPF/DMARC yok) | low | Gerçek | Alan adından e-posta gönderilmiyor. DNS'e "hiç göndermiyoruz" SPF'i ve `p=reject` DMARC kaydı eklenecek (Burakhan, `docs/ops.md`). |
| CSP yok | low | Bilinçli, şimdilik | Next.js'in satır içi betikleri için nonce'lu CSP gerekiyor; Faz 3 öncesi ayrı iş olarak ele alınacak. |
| Yapılandırılmış veri fırsatı (SSS) | low | Bilinçli | Gizlilik sayfası SSS değil; ana sayfa için ileride değerlendirilecek. |

Kısacası: araç kendi sitemizde iki gerçek hata (geçersiz yolların 200 dönmesi, varsayılan favicon) ve
birkaç erişilebilirlik sorunu buldu. Üç yanlış alarm, kuralların daha genel hâle getirilmesini sağladı.
Bunlar herkesin taramasında yanlış alarmları azaltır.

## Tekrar tarama

Düzeltmeler canlıya çıkınca tekrar taranacak ve sonuç buraya eklenecek.

## 2026-12-02: uyum temeli sonrası (PHASE3-UYUM U7)

Yeni sürüm yayında (iletişim, çerez, KVKK aydınlatma sayfaları; açık rıza v2). Burakhan hızlı ve derin taramayı arayüzden, Claude ayrıca hızlı taramayı API'den çalıştırdı.

| Tarama | Genel skor |
|---|---|
| Hızlı | 95 |
| Derin | 92 |

Bulgular: critical 0, high 0, medium 5, low 5.

- **U7 hedefi:** `web.legal.privacy_missing` ve `web.legal.terms_missing` yok; footer tutarlı (`web.links.dead_or_inconsistent_nav` yok); iletişim formu olmadığı için `web.privacy.form_without_consent` uygulanamaz.
- **`web.content.template_placeholders` hâlâ çıkıyor, ama yanlış alarm:** örnek rapordaki CSS seçicisi `meta[name=robots]`. Yasal sayfalarda yer tutucu yok (derleme doğrulaması bunu zaten engelliyor).

Bulguların sınıflandırması ve düzeltme fikirleri: `docs/known-issues.md`.
- Yanlış alarm: şablon metni, test verisi, sunucu HTML'i boş, fiyat gizli.
- Doğrulanmadı: üst üste binme.
- Gerçek: 404, CSP, kısa açıklama, küçük dokunma hedefleri, SSS yapılandırılmış veri fırsatı.

Karar (Burakhan): bunlar şimdi düzeltilmiyor, `known-issues.md`'de toplanıyor.

