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
