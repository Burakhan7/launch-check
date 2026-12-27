# PHASE3-UYUM.md — Uyum temeli: İletişim + KVKK (ödeme öncesi)

Bu dosya Codex için, Faz 3 ücretli/canlı açılmadan önce yapılacak **uyum temeli**nin tanımıdır. Kod yazmadan önce `AGENTS.md`, `docs/PRE_PHASE3.md` (A4/A5), `docs/PHASE3-ASAMA0/1/2.md` ve `docs/decisions.md`'yi oku.

**Karar (Burakhan):** Faz 3 bir süre ücretsiz kalacak; ödeme ertelendi. Ama Faz 3 ücretsiz olsa bile aktif test yapıyor ve kişisel/hassas veri işliyor (onay kaydı + IP HMAC özeti, sahiplik token'ı, şifreli kısa ömürlü oturum, maskeli kanıt/audit). Bu yüzden **KVKK ve iletişim, paradan önce yapılır.** Bu belge PRE_PHASE3 A4 (gizlilik/KVKK/şartlar) ve A5 (kurumsal e-posta) maddelerini şimdi düzgün tamamlar ve Faz 3'ün işlediği veriyi de kapsar.

**Hukukçu yok (bilinçli karar):** Metinler standart uygulamaya ve ürünün gerçek veri akışına göre yazılır. Bu yüzden iki koruma şart: (1) tüm yasal bilgi tek kaynaktan gelir ve boşsa/yer tutucuysa prod build durur; (2) metin muhafazakâr ve dürüst olur, abartılı/yanlış taahhüt içermez.

---

## 1. İlke: tek kaynak + build doğrulaması

- Tüm yasal ve iletişim bilgileri tek dosyadan: `apps/web/content/legal.{tr,en}.yaml` (ve backend'in de okuyabileceği ortak bir kaynak; tek doğruluk noktası).
- Sitede hiçbir yere e-posta, adres, unvan **sabit yazılmaz**; hepsi bu dosyadan okunur.
- **Build doğrulaması:** Zorunlu alanlardan biri boşsa veya köşeli/süslü parantez yer tutucu (`[...]`, `{{...}}`, `TODO`, `example`, `alanadiniz`) içeriyorsa prod build **hata verir** (kendi `web.content.template_placeholders` kuralımızla aynı mantık). Yer tutucu metin canlıya çıkamaz.

### 1.1 `legal.yaml` şeması (Burakhan dolduracak alanlar ⚑)
```yaml
veri_sorumlusu:
  tur: gercek_kisi            # gercek_kisi | tuzel_kisi   ⚑
  ad_unvan: ""                # ⚑ gerçek kişi: ad soyad ("Bglabs" marka adıyla); tüzel: tam unvan
  marka: "Bglabs"
  adres: ""                   # ⚑ açık adres
  eposta: ""                  # ⚑ destek@sonoyun.space gibi
  kvkk_basvuru_eposta: ""     # ⚑ aynı olabilir
  telefon: ""                 # opsiyonel
barindirma:
  saglayici: "Hetzner Online GmbH"
  ulke: "Almanya"             # sunucunun bulunduğu ülkeyi doğrula (CX23 lokasyonu)
ucuncu_taraf:
  - ad: "Google (Chrome UX Report)"
    amac: "Faz 2 hız verisi"
    aktarilan: "yalnızca taranan sitenin adresi (URL)"
    ulke: "ABD/AB"
verbis:
  kayitli: false              # ⚑ VERBİS kaydı yapıldıysa true + numara
  numara: ""
guncelleme_tarihi: ""         # ⚑ metinlerin son güncellenme tarihi
```
Build, ⚑ alanlarının dolu ve yer-tutucusuz olmasını şart koşar.

---

## 2. İletişim

- **E-posta:** `legal.yaml`'daki `eposta`. Sitedeki tüm iletişim bağlantıları bundan okunur; kaynakta `@gmail.com` veya sabit adres kalmaz (test: kaynakta sabit e-posta yok). Kutu kurulu değilse bu bir ops işi (yönlendirme), kod beklemez; `docs/ops.md`'ye "destek e-postası yönlendirmesi + SPF/DMARC (mevcut)" notu.
- **İletişim sayfası** (`/[locale]/iletisim`, `/[locale]/contact`): veri sorumlusu kimliği (ad/unvan, marka, adres), e-posta, varsa telefon. İsteğe bağlı basit iletişim formu — form eklenirse KVKK aydınlatma linki + spam koruması (honeypot/Turnstile) ister (kendi `web.privacy.form_without_consent` kuralımız bizi işaretlemesin).
- **Footer:** Gizlilik, Çerez, Kullanım Şartları, İletişim bağlantıları her sayfada (tek footer bileşeni; kendi `web.links.dead_or_inconsistent_nav` kuralımız bizi işaretlemesin).

---

## 3. KVKK aydınlatma metni (`/[locale]/gizlilik`, `/privacy`)

İçerik yapılandırılmış bir kaynaktan üretilir; metin muhafazakâr ve ürünün **gerçek** veri akışına sadık. Bölümler:

1. **Veri sorumlusu:** `legal.yaml`'dan kimlik + iletişim.
2. **İşlenen veriler ve amaçlar (gerçek akışa göre):**
   - *Faz 1/2 (ücretsiz tarama):* Taranan site adresi; yüklenen APK (**tarama biter bitmez silinir**); tarama raporu ve bulguları (**7 gün sonra silinir**); hesap/giriş yok; **IP veritabanına yazılmaz** (yalnızca kötüye kullanımı önlemek için geçici, TTL'li hız-sınırı sayacı — AGENTS §6).
   - *Faz 3 (aktif güvenlik testi):* Onay kaydı ve **IP adresinin geri çözülemeyen özeti** (HMAC; kötüye kullanım ve kayıt ispatı için — Aşama 0 kararı); site sahipliği doğrulaması (DNS TXT, `/.well-known/launchcheck.txt` dosyası ya da ana sayfada meta etiketi; hepsi herkese açık bir token, kişisel veri değil) ve doğrulamayı başlatan bağlantının **geri çözülemeyen ağ özeti** (HMAC; IPv4 adresi ya da IPv6 /64; aynı ağdan dönen sahibe aynı token'ı vermek için, kayıtla birlikte 7 gün); backend sahiplik kanıtı; Seviye B'de kullanıcının verdiği **test hesabı oturumu/parolası** (şifreli, çok kısa ömürlü, **tarama sonu imha**, kanıt/raporda görünmez); maskeli test kanıtı ve denetim logu (**7 gün**).
   - Her amaç için **hukuki sebep**: ücretsiz tarama ve güvenlik testi için kullanıcının açık talebi/onayı; hız-sınırı ve kayıt ispatı için meşru menfaat.
3. **Saklama süreleri:** APK anında; rapor/kanıt/audit 7 gün; oturum/parola tarama sonu (parola en fazla 300 sn); onay kaydı ve IP özeti (süreyi `decisions.md`'den al).
4. **Yurt dışı aktarım:** Sunucular `barindirma.ulke` (Hetzner); Faz 2 için Google CrUX'a **yalnızca URL**. `ucuncu_taraf` listesinden üretilir. Not: 2024 KVKK md.9 değişikliği sonrası aktarım hukuki temeli; metin "kullanıcının açık talebi/onayı kapsamında" der, kesin değerlendirme kullanıcının sorumluluğunda (muhafazakâr ifade).
5. **İlgili kişinin hakları (md.11):** erişim, düzeltme, silme, itiraz vb. + başvuru yolu (`kvkk_basvuru_eposta`).
6. **Başvuru:** nasıl başvurulur, ne kadar sürede yanıtlanır (standart: en geç 30 gün).
7. **Güncelleme tarihi:** `legal.yaml`'dan.

TR ve EN. Mevcut `/privacy` sayfası bununla değiştirilir/genişletilir.

---

## 4. Çerez aydınlatması (`/[locale]/cerez`, `/cookies`)

- Site **çerez anlamında asgari** kullanır: tema/öncelik tercihleri ve sürmekte olan sahiplik doğrulamalarının numaraları (`lc:phase3:verifications`; yalnızca numara, aynı değeri yeniden göstermek için sunucuya döner) **localStorage**'da (teknik olarak çerez değil, ama dürüstçe açıklanır); analitik/takip **yok** (varsa ekle).
- Faz 3 oturum kasası sunucu tarafında ve şifreli; tarayıcıya üçüncü-taraf çerez yazılmaz.
- Kısa, net metin: ne tutuluyor, neden, nasıl temizlenir.

---

## 5. Faz 3 açık rıza metni v2 (`i18n` `phase3_consent`)

KVKK'nın parçası olarak buraya bağlanır. v2 kapsaması gerekenler:
- Aktif test yapıldığı ve **yazma** türleri (BaaS / uygulama API'si; geri alma; nadir yetim olasılığı ve bildirileceği).
- **IP özeti saklandığı** (Aşama 0 kararı; metin açıkça söyler).
- Seviye B: test hesapları; oturum/parola işleme (şifreli, kısa ömür, imha); **"gerçek müşteri hesabı kullanma, sadece test hesabı aç"** uyarısı.
- Çıkış testinin test oturumunu kapatacağı.
- Kullanıcının yalnızca **sahibi olduğu veya test etme hakkı olan** siteyi/backend'i taratabileceği.
- Metin sürümü: `LC_PHASE3_CONSENT_TEXT_VERSION` artırılır (mekanizma hazır; eski sürüm onayı 409 alır).

Bu metin de muhafazakâr; garanti/taahhüt dili yok ("tespit edebildiğimiz kadarıyla", "tavsiye niteliğinde").

---

## 6. Başvuru (md.11) akışı

- En basit: `kvkk_basvuru_eposta`'ya e-posta. Sayfada nasıl başvurulacağı ve 30 gün yanıt süresi yazılı.
- İstenirse ileride form; şimdilik e-posta yeterli, ama başvuru kanalı gizlilik sayfasında ve iletişim sayfasında açıkça görünür.

---

## 7. VERBİS

- `legal.yaml`'da `verbis.kayitli` bayrağı. Kayıt yapıldıysa `true` + numara; sayfada gösterilir.
- Kayıt yükümlülüğü eşiklere bağlı; Burakhan KVKK'nın resmî VERBİS kriterlerinden kendi durumunu netleştirir. Kod sadece bayrağı yansıtır, karar vermez.

---

## 8. Kendi sitemizi kendi aracımızla doğrula (dogfood)

Bu iş bitince sonoyun.space, kendi Faz 1/2 taramamızdan şu bulgular **olmadan** geçmeli:
- `web.legal.privacy_missing`, `web.legal.terms_missing`
- `web.content.template_placeholders` (build zaten yer tutucuyu engelliyor)
- `web.privacy.form_without_consent` (iletişim formu varsa)
- `web.links.dead_or_inconsistent_nav` (footer tutarlı)
`scripts/self_scan.sh` ile doğrula; sonucu `docs/self-scan.md`'ye yaz.

---

## 9. Milestone'lar
Her milestone sonunda: ruff + eslint + tsc + pytest/vitest temiz; `docker compose up` çalışıyor; `docs/decisions.md` güncel.

- **U1 — Tek kaynak + build doğrulaması:** `legal.yaml` şeması, okuyucu, boş/yer-tutucu build hatası, config testleri.
- **U2 — İletişim:** iletişim sayfası, tüm e-postaların config'ten okunması (sabit adres kaldırma), tutarlı footer.
- **U3 — KVKK aydınlatma metni:** Bölüm 3, TR/EN, gerçek veri akışına göre; mevcut /privacy'nin genişletilmesi.
- **U4 — Çerez aydınlatması:** Bölüm 4.
- **U5 — Açık rıza v2:** Bölüm 5; sürüm artışı; eski sürüm 409 testi.
- **U6 — Başvuru + VERBİS yansıtma:** Bölüm 6-7.
- **U7 — Dogfood:** Bölüm 8; kendi sitemizde self-scan temiz.

---

## 10. Testler
- [x] Zorunlu `legal.yaml` alanı boş veya yer-tutucuyken prod build başarısız.
- [x] Kaynakta sabit e-posta/adres yok (hepsi config'ten).
- [x] Aydınlatma metni, koddaki gerçek saklama süreleriyle tutarlı (APK anında, rapor/kanıt 7 gün, oturum tarama sonu) — metinler bu sabitlerden/sabit referanstan üretiliyorsa test eşleştirir.
- [x] Açık rıza metni sürümü artınca eski sürümü onaylayan `POST /phase3/scans` 409 alıyor.
- [x] Footer tüm sayfalarda aynı ve yasal bağlantılar var.
- [x] İletişim formu (varsa) KVKK linki + spam koruması taşıyor.
- [ ] Dogfood: self-scan'de `web.legal.*` ve `template_placeholders` bulgusu yok. — `web.legal.*` yok; `template_placeholders` yanlış alarm (örnek rapordaki CSS seçicisi), `docs/known-issues.md` A1

---

## 11. "Bitti" tanımı
- [x] `legal.yaml` dolu (⚑ alanlar), build doğrulaması çalışıyor.
- [x] İletişim, Gizlilik/KVKK, Çerez sayfaları TR/EN yayında; başvuru kanalı görünür.
- [x] Açık rıza v2 metni; sürüm mekanizması çalışıyor.
- [x] Tüm iletişim bilgisi tek config'ten; kurumsal e-posta kutusu çalışır (ops).
- [ ] Kendi sitemiz kendi aracımızdan temiz geçiyor (dogfood). — yasal bulgular temiz; kalanlar `docs/known-issues.md`'de (karar: sonra)
- [x] Bölüm 10 testleri geçiyor; `docs/decisions.md` güncel.

---

## 12. Burakhan'ın dolduracağı / karar vereceği
- `legal.yaml`'daki ⚑ alanlar: veri sorumlusu türü + ad/unvan, adres, iletişim/başvuru e-postası, güncelleme tarihi.
- `destek@sonoyun.space` kutusu/yönlendirmesi (ops).
- VERBİS kaydı gerekip gerekmediği (resmî kriterlerden) → `verbis.kayitli`.
- Barındırma ülkesini doğrula (CX23 lokasyonu) → `barindirma.ulke`.

## 13. Sonraki (ertelenen)
Ödeme, iki katmanın fiyatlandırması ve canlı ücretli açılış (Aşama 3 ödeme bölümü) bu uyum temeli oturduktan sonra, ayrı bir md ile ele alınacak. Faz 3'ü ücretsiz açmak istersen bile, önce bu belgenin "bitti" tanımı + PRE_PHASE3 ops işleri (izleme, yedek, tam yeniden dağıtım) tamamlanmalı.
