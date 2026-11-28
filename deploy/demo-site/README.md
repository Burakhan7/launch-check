# Demo site (Pusula Notlar)

Launch Check'in örnek raporu (`/tr/ornek-rapor`) için **kasıtlı hatalarla** hazırlanmış statik
site. Caddy `DEMO_DOMAIN` adresinden sunar (docker-compose.yml → caddy). Gerçek bir ürün, kişi
veya şirkete ait değildir. **Buradaki tüm anahtarlar, şifreler ve JWT'ler sahtedir** ve hiçbir
servise bağlı değildir; gitleaks bu klasörü bu yüzden atlar (`.gitleaks.toml`).

Kasıtlı hatalar: herkese açık `.env`, JS bundle'ında sahte OpenAI anahtarı ve Supabase
`service_role` JWT'si, açık source map, localhost/staging API adresleri, `noindex` ve
`Disallow: /`, açıklama/OG etiketi yok, güvenlik header'ı yok, alt metni olmayan görseller,
çalışma zamanı hatası, 9 alanlı kayıt formu (e-posta/telefon `type="text"`), gizlilik politikası
linki yok, sitemap/favicon yok. Sayfa kendi API'sini (`/api/notes`) çağırır: derin taramanın
"test edilmemiş kapılar" bölümü için.
