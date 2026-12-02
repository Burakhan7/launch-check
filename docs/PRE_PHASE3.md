# PRE_PHASE3.md — Faz 3 öncesi düzeltmeler

Bu dosya Codex için Faz 3'e geçmeden önce yapılacak işlerin listesidir. Önce AGENTS.md, `docs/PHASE2.md` ve `docs/decisions.md`'yi oku. Bu dosyayı repoya `docs/PRE_PHASE3.md` olarak ekle.

Her maddede **Kim** alanı var:
- **Codex:** Kodla yapılabilir, sen yap.
- **Burakhan:** Panel, DNS, hesap veya sunucu erişimi gerektiriyor. Sen sadece hazırlığını (komut, betik, açıklama) yap, işin kendisini Burakhan yapacak. README veya `docs/ops.md`'ye adım adım yaz.

Sıra önemlidir: R bölümünü (güvenlik) önce bitir. Her madde bitince `docs/decisions.md`'ye kısa not düş ve bu dosyadaki kutuyu işaretle.

Genel kurallar: AGENTS.md'deki kod kuralları ve "Genelleme kuralları" geçerli. Lint, format, test ve build her madde sonunda temiz olmalı.

---

## R — Hemen (güvenlik)

### R1. Google API anahtarını iptal et ve kısıtlı yenisini kullan
**Neden:** Anahtar bir komut çıktısında açıkta göründü. Kod sadece CrUX API'sini kullanıyor (`deep/perf/crux.py`, `deep/benchmark`), ama anahtar kısıtlanmamışsa aynı Google Cloud projesindeki ücretli API'lerde (Maps vb.) kullanılabilir ve fatura doğurur.
**Kim:** Burakhan (panel) + Codex (doküman ve kontrol)
**Burakhan:**
- [x] Google Cloud Console → APIs & Services → Credentials: eski anahtarı **sil** (sadece yenilemek yetmez).
- [x] Yeni anahtar oluştur. "API restrictions": sadece **Chrome UX Report API**. "Application restrictions": **IP addresses**, sunucunun genel IPv4 (ve varsa IPv6) adresi.
- [x] Projede kullanılmayan ücretli API'leri (Maps, Places, Geocoding vb.) devre dışı bırak. Faturalandırma hesabına bütçe uyarısı ekle (ör. 1 USD).
- [x] Yeni anahtarı sunucudaki `.env`'ye yaz, `docker compose up -d` ile servisleri yeniden başlat.
**Codex:**
- [x] `docs/ops.md`'ye yukarıdaki adımları yaz ("Google API anahtarı nasıl oluşturulur ve kısıtlanır").
- [x] `.env.example`'daki `LC_GOOGLE_API_KEY` yorumuna "sadece Chrome UX Report API + sunucu IP kısıtı" notunu ekle.
- [x] Uygulama açılışında anahtar varsa bir kez CrUX'a test isteği atan ve sonucu (başarılı / yetkisiz / kota) loglayan, **anahtarı asla loglamayan** bir sağlık kontrolü ekle. `/api/health` yanıtına `crux: ok|unauthorized|disabled` alanını ekle (anahtar değeri yok).
**Kabul:** Eski anahtar silinmiş; yeni anahtarla CrUX çalışıyor; anahtar başka bir IP'den kullanılınca reddediliyor.

### R2. Repoda ve loglarda sızıntı taraması
**Kim:** Codex
- [x] `gitleaks` (veya eşdeğeri) ile tüm git geçmişini tara. Bulunan her secret için: hangi dosyada, hangi commit'te, gerçek mi örnek mi; sonucu `docs/decisions.md`'ye yaz (değerleri yazma).
- [x] Gerçek bir secret geçmişteyse geçmişi yeniden yazma; Burakhan'a "bu anahtarı iptal et" diye listele (iptal etmek yeterlidir, geçmiş yeniden yazımı fork'ları temizlemez).
- [x] CI'a gitleaks adımı ekle (her push'ta, sadece yeni commit'ler).
- [x] Log rotasyonu yapılandırmasında eski logların içinde `AIza` veya `.env` değerleri olup olmadığını kontrol eden tek seferlik bir betik yaz (`scripts/scan_logs_for_secrets.sh`); Burakhan sunucuda çalıştıracak.
**Kabul:** Rapor `docs/decisions.md`'de; CI adımı çalışıyor.

### R3. Bot sayfasındaki yanlış ifade
**Neden:** Bot sayfası, "site sahibi"nin başlattığı taramalarda robots.txt'e bakılmadığını söylüyor. Faz 1 ve Faz 2'de sahiplik doğrulaması yok; herkes herhangi bir URL'yi tarayabiliyor. İfade yanlış ve Faz 3'teki sahiplik doğrulamasıyla karışacak.
**Kim:** Codex
- [x] TR ve EN bot sayfasında "site sahibinin başlattığı tarama" ifadesini "bir kullanıcının doğrudan o site için başlattığı tarama" olarak düzelt. Bu taramalarda robots.txt'e neden bakılmadığını açıkça yaz: sadece herkese açık sayfalar ve sınırlı sayıda istek; site sahibi engellemek isterse iletişim adresinden bildirebilir.
- [x] Site sahiplerinin taramayı engelleme talebi için basit bir mekanizma: config'te `LC_BLOCKED_ORIGINS` listesi, bu origin'lere tarama isteği `origin_blocked` hatasıyla reddedilir. Test ekle.
**Kabul:** Metinler düzeltilmiş; engelleme listesi testle çalışıyor.

---

## A — Kendi sitemiz (güven ve dönüşüm)

Başkalarına bu eksikleri söyleyen bir aracın kendi sitesi temiz olmalı. Bu bölüm bittiğinde sonoyun.space, Faz 1 ve Faz 2'den kritik/yüksek bulgu olmadan geçmeli.

### A1. Ana sayfada Faz 2'yi görünür yap
**Neden:** Ana sayfa sadece Faz 1'i anlatıyor. Faz 2 (ücretsiz derin tarama) ürünün vitrini ama ziyaretçi onu ancak Faz 1 raporunda öğreniyor.
**Kim:** Codex
- [x] Ana sayfaya "İki aşamalı tarama" bölümü ekle: Hızlı tarama (~1 dk) ve Derin tarama (~5-15 dk, ücretsiz). Her biri için neyi kontrol ettiğini 4-5 madde ile anlat (Derin tarama: gerçek tarayıcıda telefon/masaüstü görünümü, hız ölçümü, unutulmuş alt alan adları, çerez/KVKK takipçileri, kayıt yolu, rakip/örnek site kıyası). — süre ölçüme göre ~3-10 dk (decisions)
- [x] "Faz 3 yakında" için tek cümle: "Sahipliğini doğruladığın siteleri içeriden test eden ücretli aşama yakında." Bekleme listesi veya e-posta toplama yok.
- [x] Metinler TR ve EN.
**Kabul:** Ana sayfadan ziyaretçi iki aşamayı ve aralarındaki farkı anlıyor.

### A2. Örnek rapor
**Neden:** Ana sayfa "puanlı rapor" vaat ediyor ama örnek göstermiyor; ziyaretçi ne alacağını görmeden URL girmiyor.
**Kim:** Codex
- [x] Sahibi olduğumuz veya bu amaç için kurulmuş bir demo sitenin (kasıtlı hatalar içeren, `demo.sonoyun.space` gibi) Faz 1 + Faz 2 raporunu statik bir "örnek rapor" sayfası olarak yayınla: `/[locale]/ornek-rapor` (`/en/sample-report`). Gerçek kişi/şirket sitesi kullanma. — demo.sonoyun.space, 2026-11-28 derin taraması (skor 42)
- [x] Örnek rapor 7 günlük silmeye tabi olmamalı (statik veri olarak frontend'de veya ayrı bir sabit fixture olarak). Sayfa `noindex` olmasın; SEO'ya açık olsun. — statik JSON + public/sample-report
- [x] Ana sayfada CTA'nın yanına "Örnek raporu gör" linki. — veri yayınlanınca görünür
**Kabul:** Örnek rapor sayfası Faz 2'nin tüm bölümlerini (fark paneli, gördüğün vs gördükleri, etki kartları, kıyas, öncelik planı, test edilmemiş kapılar) gösteriyor.

### A3. Paylaşım görseli ve meta düzeltmeleri
**Kim:** Codex
- [x] Ana sayfa, gizlilik, bot ve örnek rapor sayfaları için 1200×630 `og:image` (TR ve EN ayrı görsel, statik dosya) ve `twitter:card=summary_large_image` + `twitter:image`. — ayrıca kullanım şartları
- [x] Her sayfaya kendi URL'sini gösteren `canonical` ve TR/EN `hreflang` alternatifleri.
- [x] `<html lang>` değerinin locale'e göre doğru olduğunu doğrula (test). — apps/web/scripts/seo/check.py (derlenmiş site)
- [x] Ana sayfadaki "Nasıl çalışır" adımlarında adım numarasının metne yapıştığı görülüyor (dış araçlarda "21-2 dakika" gibi okunuyor). Numara ve metni ayrı öğelerde tut ve aralarına görünmez bir ayraç koy ya da numarayı `aria-hidden` yap; erişilebilir metin "Adım 2: 1-2 dakika" gibi okunsun.
- [x] Boş `next-size-adjust` meta etiketi Next.js'in kendi çıktısıysa dokunma, `docs/decisions.md`'ye not düş.
**Kabul:** sonoyun.space'i kendi aracımızla taradığımızda `web.meta.og_missing`, `web.meta.og_image_unreachable` ve `web.seo.duplicate_title_description` bulgusu çıkmıyor.

### A4. Gizlilik metni, KVKK ve kullanım şartları
**Neden:** Kendi check'lerimiz (`web.legal.terms_missing`, `web.privacy.kvkk_transfer_basis`, `web.content.template_placeholders`) bizi işaretler. Faz 3'te ödeme alınacağı için bu sayfalar zorunlu hâle geliyor.
**Kim:** Codex (metin taslağı + altyapı), Burakhan (bilgileri doldurma + hukukçu kontrolü)
- [x] Yasal bilgiler tek bir config/YAML kaynağından gelsin (`apps/web/content/legal.{tr,en}.yaml` veya backend config): veri sorumlusu adı/ünvanı, adres, iletişim e-postası, sunucu sağlayıcısı ve ülkesi, güncelleme tarihi. — content/legal.json (iletişim adresi NEXT_PUBLIC_CONTACT_EMAIL)
- [x] **Build kontrolü:** Bu alanlardan biri boşsa veya köşeli parantezli yer tutucu içeriyorsa prod build hata versin (kendi `template_placeholders` kuralımızla aynı mantık). Yer tutucu metin asla canlıya çıkmasın. — scripts/check-legal.mjs (prebuild) + testler
- [x] Gizlilik sayfasına ekle: veri sorumlusu bölümü, KVKK md. 11 hakları ve başvuru yolu, sunucu konumu ve yurt dışı aktarım bölümü (hukuki sebep alanı config'ten), CrUX için Google'a sadece URL gönderildiği.
- [x] Kullanım şartları sayfası (`/[locale]/terms`): hizmetin kapsamı, kullanıcının sadece tarama başlatma hakkı olan siteleri taraması gerektiği, kötüye kullanım yasağı (başkasının sitesine saldırı amacıyla kullanma), sorumluluk sınırı, raporların tavsiye niteliğinde olduğu, değişiklikler.
- [x] Footer'a: Gizlilik, Kullanım şartları, Bot, İletişim.
- [x] Taslak metinlerin başına (sadece repoda, sitede değil) "Hukukçu kontrolünden geçmeden Faz 3'te ödeme açılmayacak" notu. — legal.json `_note`
**Burakhan:**
- [x] Veri sorumlusu bilgilerini doldur (şahıs mı, şirket mi kararı). — şahıs: Burakhan Gültoplar, Yunusemre/Manisa
- [ ] Metinleri Faz 3'ten önce bir hukukçuya kontrol ettir.
**Kabul:** Build kontrolü testli; sayfalar yayında; kendi aracımızla taradığımızda `web.legal.*` ve `web.content.template_placeholders` bulgusu çıkmıyor.

### A5. Alan adına bağlı iletişim e-postası
**Neden:** İletişim şu an kişisel bir Gmail adresi; güven düşürüyor ve Faz 3'te ödeme/fatura e-postaları için kurumsal adres gerekecek.
**Kim:** Burakhan (DNS + e-posta servisi), Codex (sitedeki adresleri tek yerden yönetmek)
- [ ] Burakhan: `destek@sonoyun.space` (veya benzeri) adresini kur. Ücretsiz seçenek: gelen postayı mevcut adrese yönlendiren bir e-posta yönlendirme servisi. Gönderim için de SPF/DKIM/DMARC kayıtlarını ekle (kendi `web.external.email_spoofing` check'imiz).
- [x] Codex: Sitedeki tüm e-posta adreslerini tek config değerinden (`LC_CONTACT_EMAIL` / frontend env) okuyacak şekilde düzenle; sabit yazılmış adres kalmasın (test: kaynakta `@gmail.com` geçmiyor). — NEXT_PUBLIC_CONTACT_EMAIL; test: kaynakta .example dışında adres yok
**Kabul:** Sitede sadece alan adına bağlı adres görünüyor; DMARC kaydı var.

### A6. Kendi sitemizi kendi aracımızla tara
**Kim:** Codex (betik), Burakhan (canlıda çalıştırma)
- [x] `scripts/self_scan.sh`: sonoyun.space için Faz 1 + Faz 2 taramasını API üzerinden başlatan, bitince rapor linkini ve önem bazında bulgu sayılarını yazdıran betik. — scripts/self_scan.py (standart kütüphane)
- [x] Çıkan critical/high bulguları kapat; medium ve altı için ya kapat ya da `docs/decisions.md`'ye "neden bilinçli olarak kaldı" yaz. — 0 critical, 1 high (yanlış alarm, kural düzeltildi); ayrıntı docs/self-scan.md
- [x] Sonucu `docs/self-scan.md`'ye yaz (tarih, skorlar, kapatılan bulgular). Bu ileride pazarlamada "kendi sitemizi böyle tarıyoruz" içeriği olarak kullanılacak.
**Kabul:** Son self-scan'de critical/high bulgu yok.

---

## B — Operasyon (Faz 3'te para alınacağı için zorunlu)

### B1. İzleme ve uyarı
**Güncelleme (2026-12-02):** Ücretli dış izleme yerine her şey Healthchecks.io'dan (ücretsiz, e-posta): `healthwatch.sh` 5 dk'da bir sitenin herkese açık adresini ve sunucuyu kontrol edip sonucu ping'liyor; sunucu çökerse ping gelmediği için yine uyarı geliyor. Telegram isteğe bağlı. Adımlar docs/ops.md. **Kuruldu (2026-12-02):** Healthchecks.io dört check, healthwatch cron 5 dk.
**Neden:** Sunucuda bir sorun çıkınca otomatik haber gelmiyor. Ücretli hizmette kabul edilemez.
**Kim:** Codex (yapılandırma + betikler), Burakhan (hesaplar)
- [x] **Dışarıdan erişilebilirlik:** Sunucunun kendisi çökerse kendini izleyemez; bu yüzden ücretsiz bir harici uptime izleme servisi ile `/api/health` ve ana sayfa için 5 dakikalık kontrol. Hangi servisin seçildiği `docs/ops.md`'ye. — seçim ve adımlar docs/ops.md (UptimeRobot); hesap kurulumu Burakhan
- [x] **İç durum:** `/api/health` yanıtına veritabanı, Redis, Faz 1 kuyruğu ve deep kuyruğu durumu, kuyruktaki iş sayısı, son başarılı tarama zamanı (kişisel veri yok).
- [x] **Kaynaklar:** Disk > %80, bellek baskısı/OOM olayı, container yeniden başlama sayısı için cron ile çalışan basit bir betik (`scripts/healthwatch.sh`); eşik aşılınca e-posta veya Telegram bot ile uyarı (yapılandırılabilir, varsayılan kapalı). — Telegram
- [x] **Heartbeat:** Cron job'ları (7 günlük silme, referans kütüphanesi, yedekleme) bitince harici bir heartbeat adresine ping atsın; ping gelmezse uyarı gelsin. — Healthchecks.io; adres .env'de
**Kabul:** Sunucuyu kapatınca 10 dakika içinde uyarı geliyor; silme cron'u çalışmayınca uyarı geliyor.

### B2. Veritabanı yedeği
**Karar (Burakhan, 2026-12-02):** yedekler şimdilik yalnızca sunucuda (`LC_BACKUP_LOCAL_DIR`). Sunucu kaybına karşı korumaz; R2 desteği betikte duruyor. **Kuruldu (2026-12-02):** ilk yedek 114 KB, `/var/backups/launchcheck` 700/600 root, cron 03:30 UTC.
**Kim:** Codex (betik), Burakhan (depolama hesabı)
- [x] `scripts/backup.sh`: günlük `pg_dump`, şifrelenmiş (ör. `age`), sunucu dışına yükleme (ücretsiz kotalı bir S3 uyumlu depolama; seçim `docs/ops.md`'ye). — age + Cloudflare R2 (rclone imajı)
- [x] **Saklama süresi 7 günü geçmemeli.** Raporlar 7 günde siliniyor; yedekler daha uzun tutulursa gizlilik sayfasındaki vaat çiğnenmiş olur. En fazla 7 günlük yedek tut, eskiyi sil. Faz 3'te kalıcı tutulması gereken veriler (ödeme kayıtları, sahiplik doğrulamaları) ayrı tablolara gelecek; o zaman saklama politikası tablo bazında yeniden yazılacak (`docs/decisions.md`'ye not düş).
- [x] Ekran görüntüleri (asset'ler) yedeğe dahil edilmez.
- [x] `scripts/restore.sh` ve `docs/ops.md`'de geri yükleme adımları. Geri yükleme en az bir kez boş bir ortamda denenmeli; sonucu yaz. — yerelde boş Postgres'e denendi
**Kabul:** Günlük yedek oluşuyor, 7 günden eskiler siliniyor, geri yükleme denenmiş.

### B3. CX23'te bellek ve kapasite kontrolü
**Neden:** P11 ölçümü yerel makinede yapıldı. Canlı sunucu küçük; Chromium + Lighthouse aynı anda bellek sınırını aşabilir. Faz 3 ve P8 (yerel LLM) için sunucu kararı bu ölçüme bağlı.
**Kim:** Codex (betik), Burakhan (canlıda çalıştırma)
- [x] `scripts/capacity_probe.sh`: Bir derin tarama başlatıp bitene kadar her 5 sn'de `docker stats` (CPU, bellek), swap kullanımı ve OOM olaylarını CSV'ye yazan, sonunda özet (tepe bellek, toplam süre, OOM var mı) basan betik. — scripts/capacity_probe.py (standart kütüphane)
- [x] Aynı betikle 3 farklı yapıda site ölç (Next.js, WordPress, SPA). Sonuçları `docs/decisions.md`'ye tablo olarak yaz.
- [x] OOM veya swap'a düşme varsa: önce `LC_DEEP_MAX_PAGES` ve Lighthouse çalıştırma sayısını düşür, `LC_DEEP_MAX_CONCURRENT=1` olduğunu doğrula; yine olmuyorsa Burakhan'a sunucu büyütme önerisini (gereken RAM ile) yaz. — 2026-12-02: OOM yok, swap tepe 0,32 GiB; değişiklik gerekmedi (decisions.md)
- [x] Yerel LLM (P8) için gereken bellek tahminini de aynı tabloya ekle; mevcut sunucuda çalışmayacaksa açıkça yaz. — 7-8B Q4 ~5 GB; CX23 (4 GB) yetmez
**Kabul:** Canlı sunucuda 3 sitelik ölçüm tablosu var; OOM yok veya çözüm önerisi yazılmış.

### B4. Canlıda APK taraması
**Ertelendi (Burakhan, 2026-12-02):** ileride yapılacak.
**Neden:** Ana sayfa APK taramasını öne çıkarıyor ama canlıda uçtan uca hiç denenmedi.
**Kim:** Burakhan (yükleme), Codex (kontrol listesi)
- [ ] Repodaki fixture APK'lardan biri (ör. debug Flutter) ve gerçek bir release APK ile canlıda tarama.
- [ ] Kontrol: rapor oluşuyor, beklenen bulgular çıkıyor, yükleme sonrası sunucuda geçici dosya kalmıyor (komutu `docs/ops.md`'ye yaz), bellek tepe değeri (B3 betiğiyle).
**Kabul:** Sonuç `docs/decisions.md`'de.

---

## C — Küçük ama verdiğimiz bir söz

### C1. Rakip/örnek sitelerde güvenlik check'i çalışmadığını kanıtlayan test
**Neden:** Bot sayfasında ve PHASE2.md'de söz verildi; kod böyle tasarlandı ama doğrudan bunu kanıtlayan test yok.
**Kim:** Codex
- [x] Test: Rakip ve referans site taramalarında çalışan kod yolunda hiçbir `Category.SECURITY` check'inin çağrılmadığını ve `/.env`, `/.git/config` gibi hassas yollara istek atılmadığını doğrula (sahte bir rakip sunucuya gelen tüm istekleri kaydet ve listele).
- [x] Test: Rakip sitenin `robots.txt`'i yasaklıyorsa hiç istek atılmıyor (varsa mevcut testle birleştir). — mevcut robots testleri
**Kabul:** Testler CI'da çalışıyor.

---

## D — Düşük öncelik (Faz 3 tasarımını beklemez, ama sırası gelince)

- [x] D1. `faz1-ek-paket-1.md`'yi `docs/` altına commitle (içeriği kodda var; belge olarak bağlam için).
- [x] D2. AGENTS.md §18 ve PHASE2.md §16'daki "bitti" listelerini tek tek kontrol et, karşılanan maddeleri işaretle, karşılanmayanları bu dosyaya madde olarak ekle. — karşılanmayanlar D2 sonucu altında
  - **D2 sonucu (2026-11-28):** Karşılanmayan maddeler:
    - AGENTS §18 "web + APK uçtan uca TR/EN": web canlıda çalışıyor; APK canlıda denenmedi → **B4**.
    - PHASE2 §16 "§6-7'deki tüm check'ler": 52 check'in 51'i var; eksik `web.conversion.persona_walkthrough` LLM'e bağlı → **D3**.
    - PHASE2 §16 "LLM çıktıları düz metin; injection fixture'ları": LLM yok → **D3**.
- [x] D3. P8 (yerel LLM: model bağlantısı, `web.conversion.persona_walkthrough`, metin önerileri, kıyas sentezi, injection testleri, Streaming Response ve HTML kaçış testi): **B3 sonucuna göre** başla. Sunucu yetmiyorsa başlama, `docs/decisions.md`'ye "sunucu büyütülene kadar askıda" yaz. — askıda (decisions)
- [x] D4. APK için Faz 2: ayrı task olarak açılacak (PHASE2.md §17). Bu dosyada kod değişikliği yapma.

---

## Bitti tanımı

- [ ] R1-R3 tamamlandı; eski Google anahtarı silindi, yenisi kısıtlı — R1: Burakhan yaptı (2026-12-02)
- [ ] A1-A6 tamamlandı; son self-scan'de critical/high bulgu yok
- [ ] B1-B4 tamamlandı; izleme, uyarı ve 7 günlük yedek çalışıyor; canlı kapasite ölçüldü
- [ ] C1 testleri CI'da
- [ ] `docs/decisions.md` her madde için güncel
