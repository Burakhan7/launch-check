# Faz 3 canlı doğrulama (A1.10) — taklit demo site + test projeleri

Bu klasör, Faz 3 aktif testlerinin gerçek ortamda doğru çalıştığını kanıtlamak içindir. **Gerçek açık
barındırmaz** (docs/decisions.md, Aşama 1 düzeltme 8): `app.py` açıkları yalnızca taklit eder.

| Parça | Ne |
|---|---|
| `app.py` | Tek uygulama, iki yüz: `vuln.sonoyun.space` açıkları taklit eder, `secure.sonoyun.space` aynı uçların doğru hâli |
| `supabase-setup.sql` | Atılabilir Supabase test projesine açık/kapalı RLS, RPC ve bucket senaryoları |
| `firebase/` | Atılabilir Firebase test projesi: `open/` ve `locked/` kural setleri, Hosting klasörü |

Ön doğrulama (ağsız) `apps/api/tests/active/test_vulnlab.py`'dedir: jenerik paketin tamamı iki yüze karşı
çalışır; `vuln` yüzünde her taklit açık bulunmalı, `secure` yüzünde hiçbir bulgu olmamalı.

## Adımlar

### 1. DNS (Burakhan)
Cloudflare → sonoyun.space → iki A kaydı, ikisi de `46.225.118.16`, DNS only: `vuln`, `secure`.
Site sahipliği için (2. adımda API'nin verdiği değerlerle) `_launchcheck.sonoyun.space` adına TXT kayıtları.

### 2. Test projeleri (Burakhan)
- **Supabase:** yeni, boş, ücretsiz proje → SQL Editor → `supabase-setup.sql`'i çalıştır. Proje ref'ini ve
  publishable (anon) anahtarı `.env`'ye yaz (`VULN_SUPABASE_URL`, `VULN_SUPABASE_KEY`).
- **Firebase:** yeni proje → Hosting, Realtime Database ve Firestore'u etkinleştir. Web uygulaması ekle,
  yapılandırma nesnesini tek satır JSON olarak `.env`'ye yaz (`VULN_FIREBASE_CONFIG`).
  `firebase/public/.well-known/launchcheck-verify.txt` içine kurulum ekranının verdiği değeri koy ve
  `cd deploy/vuln-site/firebase && firebase deploy` (önce `firebase use <proje-id>`).

### 3. Demo siteyi aç (sunucu)
```bash
cd /opt/launch-check && nano .env   # VULN_DOMAIN=vuln.sonoyun.space, SECURE_DOMAIN=secure.sonoyun.space, VULN_*
docker compose --profile vulnlab -f docker-compose.yml -f docker-compose.small.yml up -d --build
```

### 4. Taramalar (Claude, yerel stack'ten; Faz 3 yalnızca yerelde açık)
1. **Açık tur:** Firebase `open/` kuralları. `vuln.sonoyun.space` → beklenen: jenerik, Supabase ve Firebase
   açıklarının hepsi; yetim kayıt yok.
2. **Kapalı tur:** `firebase.json`'da `locked/` kurallarına geç + deploy. `secure.sonoyun.space` → beklenen:
   sıfır bulgu (yanlış pozitif yok); Supabase'te yalnızca `secure_profiles` (kapalı).

### 5. Kapasite (sunucu, kısa süre)
Faz 3'ü yalnızca ölçüm süresince aç (`LC_PHASE3_ENABLED=true`, `--profile phase3`), `vuln` yüzüne bir tarama
+ `scripts/capacity_probe.py` benzeri ölçüm, sonra kapat. SSRF kanaryası da bu turda doğrulanır.

### 6. Temizlik
`docker compose --profile vulnlab rm -sf vuln-site` (durdur ve sil: durmuş container'ı healthwatch uyarı sayar); test projelerini sil; DNS kayıtlarını kaldır.

## Seviye B demo uygulaması (B2.8): `/app/...`

`demo_app.py`: giriş yapılan küçük bir uygulama taklidi. Gerçek kullanıcı yok, iki yerleşik demo hesap:

| Hesap | E-posta | Parola |
|---|---|---|
| A | `demo-a@example.test` | `demo-a-parola` |
| B | `demo-b@example.test` | `demo-b-parola` |

- Doğrulama adresi (kurulumda "giriş yapmışken açılan adres"): `https://<yüz>.sonoyun.space/app/api/me`
- Giriş sayfası (e-posta + parola ve yardımcı kod için): `https://<yüz>.sonoyun.space/app/login`
- Token (yapıştırma için): `curl -s -X POST https://<yüz>.sonoyun.space/app/api/login -H 'content-type: application/json' -d '{"email":"demo-a@example.test","password":"demo-a-parola"}'`
- Demo veriyi sıfırla: `POST /app/api/reset`

`vuln` yüzü: imza doğrulamaz, IDOR (okuma/yazma), yetki yükseltme, fazladan alan, ücretli rapor, çıkış sonrası geçerli token. `secure` yüzü hepsinin doğrusu. Ön doğrulama (ağsız): `apps/api/tests/active/test_vulnlab_b.py`.

## Bilinen sınır
Host başlığı testi burada doğrulanamaz: Caddy sahte Host'u başka bir siteye yönlendirir ve
`X-Forwarded-Host`'u kendi değeriyle ezer (bu, Caddy arkasındaki sitelerin doğru davranışıdır).
