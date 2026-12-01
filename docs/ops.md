# Operasyon (sunucu, hesaplar, panel işleri)

Bu belge sunucu, DNS ve dış servis hesapları gerektiren işlerin adım adım anlatımıdır. Kurulum ve
güncelleme: [README → Dağıtım](../README.md#dağıtım-sunucu). Kararların gerekçeleri:
[decisions.md](decisions.md).

Sunucu: Hetzner CX23 (2 vCPU / 4 GB / 40 GB), repo `/opt/launch-check`. Bütün `docker compose`
komutları bu klasörde ve küçük sunucu profiliyle çalışır:

```bash
cd /opt/launch-check
alias lc='docker compose -f docker-compose.yml -f docker-compose.small.yml'
```

---

## Google API anahtarı (CrUX)

Kod Google'ın sadece **Chrome UX Report (CrUX) API**'sini kullanır: hız raporundaki "gerçek
kullanıcı" verisi için Google'a yalnızca sitenin adresi gönderilir. Anahtar kısıtsız olursa ve
sızarsa, aynı Google Cloud projesindeki ücretli API'lerde (Maps, Places vb.) kullanılıp fatura
doğurabilir. Bu yüzden anahtar hem API'ye hem sunucu IP'sine kısıtlanır.

Anahtar isteğe bağlıdır: `LC_GOOGLE_API_KEY` boşsa tarama yine tamamlanır, sadece saha verisi olmaz.

### Eski anahtarı iptal et

1. https://console.cloud.google.com → doğru projeyi seç → **APIs & Services → Credentials**.
2. "API Keys" listesinde eski anahtarın satırında **⋮ → Delete**. Sadece "Regenerate" yetmez: eski
   anahtar silinmeli.

### Yeni ve kısıtlı anahtar oluştur

1. Aynı sayfada **+ Create credentials → API key**.
2. Açılan anahtarın **Edit** ekranında:
   - **API restrictions → Restrict key →** listeden yalnızca **Chrome UX Report API**.
     (Listede yoksa önce **APIs & Services → Library**'den "Chrome UX Report API"yi etkinleştir.)
   - **Application restrictions → IP addresses →** sunucunun genel IPv4 adresi. Sunucuda IPv6
     varsa onu da ekle. Adresleri sunucuda öğren:
     ```bash
     curl -4 -s https://ifconfig.co; echo
     curl -6 -s https://ifconfig.co; echo   # IPv6 yoksa hata verir, sorun değil
     ```
3. **Save**.

### Kullanılmayan ücretli API'leri kapat ve bütçe uyarısı koy

1. **APIs & Services → Enabled APIs & services**: Maps, Places, Geocoding gibi kullanmadığın her
   API'yi aç → **Disable API**. Sadece Chrome UX Report API açık kalsın.
2. Projeye faturalandırma hesabı bağlı değilse ücret çıkamaz; bağlıysa **Billing → Budgets &
   alerts → Create budget**: tutar 1 USD, %50 / %90 / %100 e-posta uyarıları.

### Sunucuya yaz ve doğrula

```bash
cd /opt/launch-check
nano .env                      # LC_GOOGLE_API_KEY=<yeni anahtar>
lc up -d                       # .env değişince container'lar yeniden oluşturulur
sleep 10
curl -s https://sonoyun.space/api/health; echo
```

`"crux":"ok"` görmelisin. Diğer değerler:

| Değer | Anlamı | Ne yapmalı |
|---|---|---|
| `ok` | Anahtar çalışıyor | — |
| `unauthorized` | Anahtar geçersiz veya kısıta takıldı | IP kısıtında sunucu IP'si doğru mu, API kısıtında CrUX seçili mi |
| `quota` | Günlük kota doldu | Ertesi gün kendiliğinden düzelir |
| `error` | Google'a ulaşılamadı | Geçici olabilir; sürerse `lc logs api` |
| `disabled` | Anahtar tanımlı değil | Bilerek boş bıraktıysan sorun yok |
| `pending` | Kontrol henüz bitmedi | Birkaç saniye sonra tekrar bak |

**Kısıtın çalıştığını doğrula (kabul):** Aynı anahtarla sunucu dışındaki bir bilgisayardan istek
at; IP kısıtı yüzünden **403** dönmeli. Anahtarı komut geçmişinde bırakmamak için başına boşluk koy
veya terminali kapattıktan sonra geçmişi temizle:

```bash
 curl -s -o /dev/null -w "%{http_code}\n" -X POST \
   -H "X-Goog-Api-Key: <yeni anahtar>" -H "Content-Type: application/json" \
   -d '{"origin":"https://www.google.com"}' \
   https://chromeuxreport.googleapis.com/v1/records:queryRecord
```

---

## Loglarda sızmış secret taraması (tek seferlik)

Docker container loglarında (döndürülmüş eski dosyalar dahil) ve `/var/log` altında `.env`'deki
gizli değerlerin kendisini ve bilinen secret biçimlerini (Google `AIza…`, AWS, GitHub, OpenAI, özel
anahtar, şifreli veritabanı adresi) arar. **Bulunan değeri asla yazdırmaz**; sadece dosya adı, ne
eşleştiği ve satır sayısı.

```bash
cd /opt/launch-check
sudo sh scripts/scan_logs_for_secrets.sh
```

- `Temiz: ...` → bir şey yapma.
- `BULGU: ...` satırları → ilgili anahtarı/şifreyi iptal edip yenile (Google anahtarı için yukarıdaki
  bölüm; Postgres şifresi için `ALTER USER`), ardından eski logları sıfırla:
  `lc up -d --force-recreate` (container logları yeni dosyayla başlar).

---

## Bir siteyi taramadan çıkarma (site sahibi talebi)

Bot sayfası, site sahiplerine iletişim adresinden "beni tarama" talebinde bulunabileceklerini
söylüyor. Talep gelince (alan adının gerçekten talep edenin olduğundan emin ol, ör. alan adındaki bir
e-posta adresinden yazmasını iste):

```bash
cd /opt/launch-check
nano .env      # LC_BLOCKED_ORIGINS=ornek.com,baska-site.com.tr   (virgülle ayır)
lc up -d       # api, worker ve worker-deep yeni listeyle yeniden başlar
```

Alt alan adları da engellenir (`ornek.com` → `www.ornek.com`, `app.ornek.com`). Engelli siteye
tarama isteği "Bu sitenin sahibi... taranmamasını istedi" mesajıyla reddedilir; başka bir siteden
yönlendirmeyle gelinse veya rakip olarak girilse bile hiç istek gönderilmez.

---

## İzleme ve uyarı

Üç katman var. Hepsinin uyarısı aynı Telegram sohbetine düşer.

| Katman | Ne yakalar | Araç |
|---|---|---|
| Dışarıdan erişilebilirlik | Sunucu çöktü, site/API açılmıyor | UptimeRobot (ücretsiz, 5 dk) |
| Cron heartbeat | 7 günlük silme, referans kütüphanesi, yedek çalışmıyor | Healthchecks.io (ücretsiz) |
| Sunucu içi | Disk, bellek yetmezliği, container yeniden başlaması, worker çöktü | `scripts/healthwatch.sh` (cron) |

### 1) Telegram botu (2 dakika)

1. Telegram'da **@BotFather** → `/newbot` → bir ad ver. Verdiği **token**'ı kaydet.
2. Kendi botuna bir mesaj yaz (ör. "merhaba"). Sonra tarayıcıda şu adresi aç:
   `https://api.telegram.org/bot<TOKEN>/getUpdates`. Yanıttaki `"chat":{"id": ...}` değeri
   **chat id**'dir.
3. Sunucuda `.env`'ye ekle:
   ```
   LC_ALERT_TELEGRAM_BOT_TOKEN=<token>
   LC_ALERT_TELEGRAM_CHAT_ID=<chat id>
   ```

### 2) Dışarıdan erişilebilirlik: UptimeRobot

1. https://uptimerobot.com → ücretsiz hesap. **Integrations → Telegram** ile bota bağla (ya da
   e-posta uyarısını kullan).
2. **New monitor → Keyword**:
   - URL: `https://sonoyun.space/api/health`
   - Keyword: `"status":"ok"` → **Alert when keyword not exists**
   - Interval: 5 dakika

   Bu tek monitör üç durumu yakalar: sunucunun çökmesi, veritabanı/Redis hatası (503) ve bir
   worker'ın durması (`"status":"degraded"`).
3. İkinci monitör **HTTP(s)**: `https://sonoyun.space/tr` (ana sayfa).

**Kabul testi:** `lc stop web` → en geç 10 dakika içinde uyarı gelmeli. `lc start web` → "up" mesajı.

### 3) Cron heartbeat: Healthchecks.io

1. https://healthchecks.io → ücretsiz hesap → **Integrations → Telegram**.
2. Üç check oluştur ve her birinin **ping URL**'sini `.env`'ye yaz:

   | Check | Period | Grace | `.env` |
   |---|---|---|---|
   | launchcheck-cleanup | 1 saat | 30 dk | `LC_HEARTBEAT_CLEANUP_URL` |
   | launchcheck-reference | 1 saat | 1 saat | `LC_HEARTBEAT_REFERENCE_URL` |
   | launchcheck-backup | 1 gün | 2 saat | `LC_HEARTBEAT_BACKUP_URL` |

3. `lc up -d` çalıştır; worker'lar yeni ayarla başlar. Birkaç dakika içinde cleanup check'i "up"
   olur, çünkü worker bu işi açılışta bir kez çalıştırır.

Ping adresleri sırdır; kod onları loglamaz.

**Kabul testi:** `lc stop worker` → 1,5 saat içinde "launchcheck-cleanup down" uyarısı gelmeli.

### 4) Sunucu içi: healthwatch

```bash
cd /opt/launch-check
sh scripts/healthwatch.sh                         # elle bir kez dene: "Tamam: sorun yok."
echo '*/5 * * * * root cd /opt/launch-check && sh scripts/healthwatch.sh >/dev/null 2>&1' \
  > /etc/cron.d/launchcheck-healthwatch
```

Bir sorunu ilk gördüğünde uyarır, sorun sürerse 6 saatte bir hatırlatır, düzelince "düzeldi" der.

---

## Yedek (Cloudflare R2, şifreli, en fazla 7 gün)

- Günlük `pg_dump` yerelde `age` ile şifrelenip R2'ye yüklenir.
- 7 günden eskiler silinir. Raporlar 7 günde silindiği için yedek daha uzun tutulmaz.
- Ekran görüntüleri yedeğe girmez.
- Şifreyi açan **gizli anahtar sunucuda durmaz**; sunucu ele geçirilse bile yedekler okunamaz.

### 1) Şifreleme anahtarı (kendi bilgisayarında)

age'i kur. Windows'ta https://github.com/FiloSottile/age/releases adresinden `age.exe`'yi indir;
macOS'ta `brew install age`. Sonra:

```bash
age-keygen -o launchcheck-yedek-anahtari.txt
```

- Dosyadaki `# public key: age1...` satırındaki değer **genel anahtar**dır; bu sunucuya gider.
- Dosyanın tamamı **gizli anahtar**dır. Şifre yöneticisinde ve en az bir çevrimdışı yerde sakla;
  kaybolursa yedekler açılamaz. Sunucuya koyma.

### 2) Cloudflare R2

1. Cloudflare panel → **R2** → **Create bucket**: `launchcheck-yedek` (konum: Avrupa veya otomatik).
2. Bucket → **Settings → Object lifecycle rules**: "8 gün sonra sil" kuralı ekle. Bu, betiğin
   sildiklerine ek bir güvencedir.
3. **R2 → Manage R2 API Tokens → Create API token**: izin **Object Read & Write**, sadece bu bucket.
   Verdiği **Access Key ID**, **Secret Access Key** ve **endpoint**
   (`https://<hesap-id>.r2.cloudflarestorage.com`) değerlerini kaydet.

### 3) Sunucu

```bash
apt-get install -y age
cd /opt/launch-check && nano .env
#   LC_BACKUP_AGE_RECIPIENT=age1...                 (1. adımdaki genel anahtar)
#   LC_BACKUP_S3_ENDPOINT=https://<hesap-id>.r2.cloudflarestorage.com
#   LC_BACKUP_S3_BUCKET=launchcheck-yedek
#   LC_BACKUP_S3_ACCESS_KEY_ID=...
#   LC_BACKUP_S3_SECRET_ACCESS_KEY=...
#   LC_BACKUP_KEEP_DAYS=7
sh scripts/backup.sh                              # "Yedek tamam: launchcheck-....dump.age"
echo '30 3 * * * root cd /opt/launch-check && sh scripts/backup.sh >/dev/null 2>&1' \
  > /etc/cron.d/launchcheck-backup
```

### Geri yükleme

Gizli anahtarın olduğu bir makinede çalıştır. Gerekirse geçici olarak sunucuda da olur; iş bitince
anahtarı sunucudan sil.

```bash
cd /opt/launch-check
lc up -d postgres                                  # boş ortamda önce veritabanı
sh scripts/restore.sh ~/launchcheck-yedek-anahtari.txt               # en yeni yedek
sh scripts/restore.sh ~/launchcheck-yedek-anahtari.txt launchcheck-20261128T033000Z.dump.age
lc up -d
```

Betik önce onay ister (`evet`), sonra mevcut tabloları yedektekiyle değiştirir ve en sonda tarama
sayısını yazar.

**Deneme sonucu:** 2026-11-28'de yerelde boş bir Postgres'e geri yükleme denendi. Yedek uygulamanın
gerçek şemasıyla alınmıştı. Tüm kayıtlar ve migration sürümü geldi (docs/decisions.md, B2).

---

## Kapasite ölçümü (canlı sunucuda)

Sunucuda bir derin tarama sırasında CPU, bellek, swap ve bellek yetmezliği (OOM) olaylarını kaydeder.
Üç farklı yapıda siteyle çalıştır; günde en fazla 3 derin tarama yapılabilir:

```bash
cd /opt/launch-check
python3 scripts/capacity_probe.py https://nextjs.org --api https://sonoyun.space
python3 scripts/capacity_probe.py https://wordpress.org --api https://sonoyun.space
python3 scripts/capacity_probe.py https://hoppscotch.io --api https://sonoyun.space
```

Her çalıştırma bir özet basar ve `capacity-<tarih>.csv` dosyasını yazar. Üç özetin çıktısını bana
gönder; sonuçları decisions.md'ye tablo olarak yazıp gerekirse ayarları kısarım.

---

## Canlıda APK taraması

1. Repodaki örnek APK'yı bilgisayarına al: `apps/api/tests/fixtures/apk/flutter_debug.apk`.
   Bu bir debug Flutter uygulaması. Beklenen bulgular: debug build, debug sertifikası, Flutter debug.
2. https://sonoyun.space → **Android uygulaması** → dosyayı sürükle, "sahibiyim" onayını ver → tara.
3. Varsa kendi release APK'nla da tara.
4. Her taramadan sonra sunucuda geçici dosya kalmadığını kontrol et:
   ```bash
   cd /opt/launch-check
   lc exec worker sh -c 'find /tmp -name "*.apk" | wc -l'
   lc exec api sh -c 'ls -A /var/lib/launchcheck/uploads | wc -l'
   ```
   İki sayı da **0** olmalı.
5. Tarama sırasında belleği görmek için `docker stats --no-stream` çalıştır (worker satırına bak).
   Sonuçları bana gönder.

---

## E-posta sahteciliğine karşı DNS kayıtları (SPF + DMARC)

sonoyun.space'ten e-posta gönderilmiyor (iletişim Gmail üzerinden). Başkalarının bu alan adı adına sahte
e-posta atmasını engellemek için Cloudflare → **sonoyun.space** → DNS → **Add record** ile iki TXT kaydı
ekle:

| Type | Name | Content |
|---|---|---|
| TXT | `@` | `v=spf1 -all` |
| TXT | `_dmarc` | `v=DMARC1; p=reject; adkim=s; aspf=s` |

İleride alan adından e-posta gönderilirse (ör. `destek@sonoyun.space`) bu kayıtlar o servisin
talimatına göre değiştirilmeli; yoksa giden postalar reddedilir.

---

## Faz 3 (aktif test) — açma adımları

Faz 3 varsayılan olarak kapalıdır (`LC_PHASE3_ENABLED=false`; API uçları 404, `worker-active` başlamaz). Aşama 0 bitti ama ücretli olarak açılmadan önce onay metni ve gizlilik sayfası hukukçu kontrolünden geçmeli (docs/decisions.md). Denemek için:

```bash
cd /opt/launch-check && nano .env
#   LC_PHASE3_ENABLED=true
#   LC_PHASE3_CONSENT_IP_SALT=<openssl rand -hex 32 çıktısı>   (rate-limit tuzundan farklı)
sh deploy/check-env.sh
docker compose --profile phase3 -f docker-compose.yml -f docker-compose.small.yml up -d --build
curl -s https://sonoyun.space/api/health      # queues.active.worker = "up" olmalı
```

Kapatmak için `LC_PHASE3_ENABLED=false` yap, `docker compose stop worker-active` çalıştır ve `up -d` ile servisleri yeniden başlat.

### SSRF kanaryası (Faz 3, A1.3)

SSRF testi, hedef sunucunun bizim kontrolümüzdeki bir adrese istek atıp atmadığına bakar. Adres
`<tarama>-<rastgele>.oob.sonoyun.space` biçimindedir ve ayrı, küçük bir dinleyiciye (`canary` servisi) gider.

1. Cloudflare → **sonoyun.space** → DNS → **Add record**:
   - Type: **A**, Name: `*.oob`, IPv4: `46.225.118.16`, Proxy: **DNS only** (gri bulut).
2. `.env`: `LC_PHASE3_CANARY_DOMAIN=oob.sonoyun.space`
3. `docker compose --profile phase3 -f docker-compose.yml -f docker-compose.small.yml up -d --build`

Deneme: `curl -s http://test-1.oob.sonoyun.space/` → `ok` (geçersiz ad; kaydedilmez, yanıt aynı).

Dinleyici dışarıya hiç istek atmaz, dakikada en fazla `LC_PHASE3_CANARY_RATE_PER_MIN` kayıt yazar.
Kayıtlar (hedef sunucunun IP'si, yol, zaman) 7 gün sonra Redis'ten düşer. Kanarya yalnızca HTTP'dir
(wildcard sertifika gerekmez). Faz 3 kapalıyken servis çalışmaz; Caddy bu adlara 502 döner.

## İletişim e-postası (PHASE3-UYUM U2)

- Sitedeki iletişim ve KVKK başvuru adresi `apps/web/content/legal.json` → `controller.email` / `controller.kvkkEmail` (tek kaynak; değiştirince web yeniden derlenir). Şu an Burakhan'ın kişisel adresi (karar: 2026-12-01).
- `sonoyun.space` alan adından e-posta gönderilmiyor: SPF `v=spf1 -all` ve DMARC `p=reject` kayıtları başkalarının bu alan adı adına e-posta göndermesini engeller (mevcut). İleride `destek@sonoyun.space` kurulursa önce SPF/DKIM güncellenmeli, sonra `legal.json` değiştirilmeli.
