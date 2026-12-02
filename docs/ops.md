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

Karar (2026-12-02): ücretli dış izleme yok. Her şey **Healthchecks.io** (ücretsiz, kart yok) üzerinden, uyarılar **e-postayla**. Telegram isteğe bağlı ek kanal.

| Ne | Nasıl yakalanır | Healthchecks check'i |
|---|---|---|
| Site/API açılmıyor, worker durdu, disk %80+, bellek yetmezliği, container durdu/yeniden başladı | `scripts/healthwatch.sh` 5 dk'da bir sitenin herkese açık adresini ve sunucuyu kontrol eder; sorun varsa `/fail` ping'i (açıklamasıyla) | launchcheck-healthwatch |
| Sunucunun kendisi çöktü / ağ gitti | healthwatch ping'i hiç gelmez, süre dolunca uyarı | launchcheck-healthwatch |
| 7 günlük silme, referans kütüphanesi, gece yedeği çalışmıyor | İş bitince ping atar; gelmezse uyarı | cleanup / reference / backup |

### Healthchecks.io kurulumu

1. https://healthchecks.io → **Sign Up** (ücretsiz). Hesabın e-postası varsayılan uyarı kanalıdır.
2. Dört check oluştur (**Add Check** → adını değiştir → **Change Schedule** → Period/Grace → **Save**) ve her birinin `https://hc-ping.com/...` ping URL'sini `.env`'ye yaz:

   | Check | Period | Grace | `.env` |
   |---|---|---|---|
   | launchcheck-healthwatch | 5 dakika | 10 dakika | `LC_HEARTBEAT_HEALTHWATCH_URL` |
   | launchcheck-cleanup | 1 saat | 30 dakika | `LC_HEARTBEAT_CLEANUP_URL` |
   | launchcheck-reference | 1 saat | 1 saat | `LC_HEARTBEAT_REFERENCE_URL` |
   | launchcheck-backup | 1 gün | 2 saat | `LC_HEARTBEAT_BACKUP_URL` |

   Ping adresleri sırdır; kod onları loglamaz, `ps` çıktısında da görünmez.

   healthwatch, projedeki **durmuş** her container'ı sorun sayar. İsteğe bağlı servisleri (Faz 3, `vulnlab`) kapatırken `stop` değil `rm -sf` kullan (durdur ve sil).
3. Sunucuda:
   ```bash
   cd /opt/launch-check
   alias lc='docker compose -f docker-compose.yml -f docker-compose.small.yml'
   lc up -d                                          # worker'lar yeni heartbeat adresleriyle
   sh scripts/healthwatch.sh                         # "Tamam: sorun yok."
   echo '*/5 * * * * root cd /opt/launch-check && sh scripts/healthwatch.sh >/dev/null 2>&1'      > /etc/cron.d/launchcheck-healthwatch
   ```

**Kabul testi:**
- Birkaç dakika içinde dört check de yeşil "up" olmalı.
- `lc stop web` → en geç 10 dk içinde "launchcheck-healthwatch down" e-postası gelmeli; e-postada sorunun açıklaması ("Ana sayfa açılmıyor") görünür.
- `lc start web` → bir sonraki çalışmada "up" e-postası.

### İsteğe bağlı: Telegram

healthwatch, `.env`'de `LC_ALERT_TELEGRAM_BOT_TOKEN` ve `LC_ALERT_TELEGRAM_CHAT_ID` varsa Telegram'a da yazar (ilk uyarı, 6 saatte bir hatırlatma, "düzeldi"). Chat id için önce bota bir mesaj yaz, sonra `https://api.telegram.org/bot<TOKEN>/getUpdates`. Healthchecks'in de Telegram entegrasyonu var (**Integrations → Telegram**).

---

## Yedek (sunucuda, en fazla 7 gün)

Karar (2026-12-02): yedekler şimdilik **yalnızca sunucuda** tutuluyor.

- Günlük `pg_dump`, `/var/backups/launchcheck` klasörüne yazılır. Klasör ve dosyalar yalnızca root'a açık (700/600).
- 7 günden eskiler silinir. Gizlilik metni bunu söylüyor: silinen bir kayıt yedeklerde en fazla 7 gün daha kalabilir.
- Ekran görüntüleri yedeğe girmez.
- **Neye karşı korur:** hatalı güncelleme/migration, yanlışlıkla silme, bozulan veritabanı.
- **Neye karşı korumaz:** sunucunun kendisinin gitmesi (disk arızası, sunucunun silinmesi, ele geçirilmesi). O durumda yedek de gider. Sunucu dışı yedek gerekirse betik Cloudflare R2'yi de destekliyor (`LC_BACKUP_S3_*` + `LC_BACKUP_AGE_RECIPIENT`; age şifrelemesi o modda zorunlu).
- Şifreleme isteğe bağlı: veritabanının kendisi de aynı diskte şifresiz durduğu için yerel yedeği şifrelemek ek koruma sağlamaz. `LC_BACKUP_AGE_RECIPIENT` verilirse yine şifrelenir.

### Kurulum (sunucu)

```bash
cd /opt/launch-check && nano .env
#   LC_BACKUP_LOCAL_DIR=/var/backups/launchcheck
#   LC_BACKUP_KEEP_DAYS=7
sh scripts/backup.sh                              # "Yedek tamam: launchcheck-....dump (... bayt, saklama 7 gün)"
ls -la /var/backups/launchcheck                   # dosya -rw------- root
echo '30 3 * * * root cd /opt/launch-check && sh scripts/backup.sh >/dev/null 2>&1'   > /etc/cron.d/launchcheck-backup
```

### Geri yükleme

```bash
cd /opt/launch-check
alias lc='docker compose -f docker-compose.yml -f docker-compose.small.yml'
lc up -d postgres                                   # boş ortamda önce veritabanı
sh scripts/restore.sh                               # en yeni yedek (LC_BACKUP_LOCAL_DIR'den)
sh scripts/restore.sh launchcheck-20261202T033000Z.dump   # belirli bir yedek
lc up -d
```

Betik önce onay ister (`evet`), sonra mevcut tabloları yedektekiyle değiştirir ve en sonda tarama
sayısını yazar. Şifreli (`.dump.age`) yedek için: `AGE_IDENTITY=<gizli anahtar> sh scripts/restore.sh`.

**Deneme sonucu:**
- 2026-11-28: yerelde boş bir Postgres'e (şifreli R2 biçimi) denendi.
- 2026-12-02: sunucuda sakla modu yerelde uçtan uca denendi. Yedek alındı, 9 günlük eski dosya silindi, tablo boşaltılıp geri yüklendi, kayıt geri geldi (docs/decisions.md).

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

**Durum: 2026-12-02'den beri yayında açık (ücretsiz).** Faz 3 kodda varsayılan olarak kapalıdır (`LC_PHASE3_ENABLED=false`; API uçları 404, `worker-active` başlamaz). Aşama 0 bitti ama ücretli olarak açılmadan önce onay metni ve gizlilik sayfası hukukçu kontrolünden geçmeli (docs/decisions.md). Denemek için:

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
