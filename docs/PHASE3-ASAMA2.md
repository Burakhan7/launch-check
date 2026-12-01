# PHASE3-ASAMA2.md — Faz 3 Aşama 2: Seviye B (giriş yapmış kullanıcı testleri)

Bu dosya Codex için Faz 3 Aşama 2'nin tam tanımıdır. Kod yazmadan önce `AGENTS.md`, `docs/PHASE3-ASAMA0.md`, `docs/PHASE3-ASAMA1.md` ve `docs/decisions.md`'yi oku. Aşama 0 (ortak temel) ve Aşama 1 (Seviye A) tamamlandı ve canlıda (Faz 3 hâlâ `LC_PHASE3_ENABLED` ile kapalı). Aşama 2, Aşama 1'in motorunun üstüne **giriş yapmış kullanıcı olarak** çalışan testleri ekler; Aşama 0/1'in hiçbir güvenlik kuralı gevşetilmez.

---

## 0. Yol haritası ve bu aşamanın yeri

Faz 3 sırası: **Aşama 0 (bitti) → Aşama 1 / Seviye A (bitti) → Aşama 2 / Seviye B (bu dosya) → Aşama 3 (rapor cilası, ödeme, yasal).**

Seviye B = yalnızca giriş yapmış bir kullanıcı olarak görülebilen açıklar: IDOR, yetki yükseltme, mass assignment, paywall baypas, oturum geçersizleşme, kimlik doğrulamalı JWT manipülasyonu. Aşama 1'in tüm motorunu (kapsam, güvenli istemci, mutation guard, kanarya, kanıt, audit) aynen kullanır; üstüne **oturum erişimi** ve **iki-hesap mantığı** ekler.

**Önemli güvenlik farkı:** Seviye A'daki "saldırgan başkasının backend'ini gösterir" riski B'de yok, çünkü test edilen iki hesap da **doğrulanmış sitenin, kullanıcının kendi hesapları**. B testleri yalnızca bu iki test hesabının **kendi** kaynakları üzerinde çalışır; gerçek müşterilerin verisine asla dokunulmaz (Bölüm 6.1).

---

## 1. Ücretli iki katman

Faz 3 iki ücretli seçenek sunar:
- **Seçenek 1 — Seviye A:** Kimlik doğrulamasız derin tarama (Aşama 1).
- **Seçenek 2 — Seviye A + B:** Üstüne giriş yapmış kullanıcı testleri.

Giriş erişimi (oturum) **yalnızca kullanıcı A+B'yi seçerse** istenir ve aktif olur. A'yı seçen kullanıcıdan token/hesap istenmez.

**Seçimden önce özet:** Kullanıcı A+B'yi seçmeden önce, onu neyin beklediğini sade dille özetleriz: iki test hesabı gerektiği, giriş erişimini 3 yoldan biriyle sağlayacağı, "uygulama API'sine yazma" onayı vereceği (yetki/IDOR-yazma testleri için), karşılığında hangi açıkların aranacağı. Kullanıcı bilerek seçer.

---

## 2. Oturum erişimi: kurulumda 3 seçenek

A+B seçildiğinde, **tarama başlamadan önce**, kurulum el sıkışmasında kullanıcıya 3 seçenek sunulur. Önerilen en başta, "en güvenli" etiketiyle. Kullanıcı kolayına geleni seçer. **Tüm bu adımlar tarama başlamadan, kurulumda olur; tarama başladıktan sonra hiçbir şey sorulmaz (onay minimalizmi).**

Üç seçenek birbirini tamamlar, boşluk bırakmaz:

1. **(Önerilen, en güvenli) Token yapıştırma.** Kullanıcı iki test hesabıyla giriş yapar, Authorization başlığını / oturum çerezini kopyalayıp yapıştırır. Parola vermez. Her zaman çalışır ama en tekniği.
2. **Yardımcı kod (bookmarklet — birincil yardımcı biçim).** Kullanıcının, giriş yapmış olduğu kendi uygulama sekmesinde çalıştırdığı kısa, okunabilir bir kod; oturum token'ını okuyup tarama kimliğiyle HTTPS üzerinden bize gönderir. **Teknik sınır:** JavaScript httpOnly çerezleri okuyamaz; bu yüzden yardımcı kod yalnızca token localStorage/sessionStorage'da veya JS'in okuyabildiği bir yerde ise çalışır (Supabase varsayılanı, Firebase, çoğu SPA — yani hedef kitlemizin çoğu). httpOnly çerez kullanan uygulamada bu seçenek token'ı alamaz; kullanıcı 1. veya 3. seçeneğe yönlendirilir. Konsol snippet'i ikincil biçim olarak sunulabilir ama bookmarklet önceliklidir ("konsola kod yapıştır" alışkanlığını özendirmemek için). Kod kısa, şeffaf ve yalnızca token'ı bizim origin'imize gönderir.
3. **E-posta + parola.** Her durumda çalışır (httpOnly dahil), en az güvenli. **Parola saklanmaz:** başlıksız tarayıcıyla bir kez giriş yapılıp token'a/çereze çevrilir, parola anında bellekten atılır, yalnızca oturum saklanır.

### 2.1 Kurulum el sıkışması (başarısızlık, tekrar, atlama)
- Kullanıcı bir yöntem seçer ve oturum(lar)ı sağlar.
- **Oturum doğrulama (Bölüm 2.2):** B testlerine başlamadan, verilen oturumun gerçekten çalıştığını doğrularız.
- Doğrulama başarısızsa (giriş tutmadı, token geçersiz, vb.): kullanıcıya **(a) aynı yöntemi tekrar dene, (b) başka yöntem seç, (c) giriş testlerini atla** seçenekleri sunulur.
- **(c) Atla:** Kullanıcı başka yöntem denemek istemez veya giriş testlerini hiç istemezse, buna basar; A+B seçeneğindeyken B'ye bağlı tüm test fonksiyonları bypass edilir, kalan (A) testleri tamamlanır ve tarama biter. Bu bir **kurulum seçimidir**, tarama ortası değil.
- Bütün bu akış tarama başlamadan tamamlanır.

### 2.2 Oturum doğrulama
- Her sağlanan oturum için tek bir kimlik doğrulamalı istek atılır (kapsam içi origin'e, scope lock geçerli); yanıt "giriş yapılmış" durumunu gösteriyorsa oturum geçerli sayılır.
- Geçersizse Bölüm 2.1 akışı.

### 2.3 Tarama sırasında oturum ölürse
- B testleri token'ı yeniden kullanır. Token süresi tarama sırasında dolarsa yeniden sorulmaz (minimalizm). Kalan B testleri **"atlandı — oturum süresi doldu"** diye işaretlenir, tarama biter. Kullanıcı 7 gün içinde yeni token'la ücretsiz tekrar başlatabilir (Bölüm 8).

### 2.4 Tek hesap geçerliyse
- Çapraz testler (IDOR) iki geçerli oturum ister. Sadece biri geçerliyse: tek-hesaplı B testleri (yetki yükseltme, kendi kaydında mass assignment, paywall, oturum geçersizleşme, JWT) yine çalışır; çapraz IDOR **"atlandı — iki geçerli oturum gerekli"** diye raporlanır.

---

## 3. Kimlik bilgisi kasası (`active/auth/vault.py`) — Faz 3'ün en hassas kodu

- **Şifreli saklama:** Oturumlar (token/çerez) zarf şifrelemeyle saklanır; şifreleme anahtarı `.env`/KMS'te, repoda değil.
- **Çok kısa ömür:** Tarama biter bitmez (başarı/hata/iptal — `finally`) oturumlar imha edilir. Kalıcı tutulmaz.
- **Parola asla kalıcı değil:** 3. seçenekte parola yalnızca bir kez giriş için bellekte kullanılır, token'a çevrilince atılır; DB'ye asla yazılmaz.
- **Loga/kanıta/rapora asla girmez:** Token, çerez, parola hiçbir audit/evidence/rapor alanında görünmez (maskeli bile değil — hiç yok).
- **Kapsam kilidi token'a da uygulanır:** Token yalnızca doğrulanmış origin'e karşı kullanılır; kapsam dışı bir host'a token'lı istek engellenir (Aşama 0 scope guard).
- **İmha doğrulaması:** Tarama sonu imhanın gerçekleştiği testle kanıtlanır.

---

## 4. İki hesap ve önceden veri

- Kullanıcı yönergesi (A+B özetinde): "İki test hesabı aç, ikisiyle de giriş yapıp **birer örnek kayıt** oluştur (ör. bir not, bir sipariş, bir profil alanı)." IDOR'u test etmek için her hesabın kendi kaynağı olmalı.
- **Kimlik doğrulamalı keşif (`active/auth/discovery.py`):** Her hesapla giriş yapmış hâlde gezilir, o hesabın **kendi** kaynak IDّleri ve eriştiği endpoint'ler çıkarılır (Aşama 1 keşfinin kimlik doğrulamalı sürümü).
- Çapraz testler yalnızca **bu iki hesabın kendi kaynakları** arasında yapılır (Bölüm 6.1).

---

## 5. Model ve orkestratör

- B testleri Aşama 0'ın `ActiveCheck` modelini kullanır: `level="B"`. Orkestratör, A+B taramasında `level in {"A","B"}` testlerini seçer; A taramasında sadece `level="A"`.
- Kimlik doğrulamalı bağlam `ActiveContext`'e eklenir: iki hesabın oturumları, her hesabın keşfedilmiş kaynakları. `level="B"` testleri geçerli oturum yoksa (atlandı/tek hesap) uygun "atlandı" durumuyla raporlanır.
- `mutates=True` olan B testleri "uygulama API'sine yazma" onayına bağlıdır (Aşama 1 Bölüm 10 onay modeli, aynı tek kurulum ekranı).

---

## 6. Seviye B testleri

id biçimi: `active.<pack>.<ad>`, `level="B"`. Çekirdek paket: `authz` (yetkilendirme) + kimlik doğrulamalı koşan A paketleri.

### 6.1 Güvenlik kuralı: yalnızca iki test hesabının kendi verisi
- IDOR ve çapraz testler **yalnızca** sağlanan iki test hesabının **kendi** kaynak ID'leri üzerinde çalışır. A hesabı, B hesabının (bizim test hesabımızın) kaynağına erişmeyi dener. İki hesap da kullanıcının olduğu için bu veriyi raporda göstermek güvenlidir.
- **Gerçek müşteri ID'leri enumerate edilmez, gerçek kullanıcı verisi çekilmez.** "A, B'nin kaydını görebildi" kanıtı açığı ispatlamaya yeter; rastgele gerçek kullanıcıların kayıtlarını çekmek yasak (üçüncü taraf verisi okumak olur).

### 6.2 Test listesi

| id | Ne test eder | Nasıl (güvenli) | Önem | mutates |
|---|---|---|---|---|
| `active.authz.idor_read` | A, B'nin kaynağını okuyabiliyor mu | A oturumuyla B'nin kendi kaynak ID'sini iste; dönerse açık | critical | hayır |
| `active.authz.idor_write` | A, B'nin kaynağını değiştirebiliyor mu | Mutation guard: B'nin sentinel kaydını A ile değiştirmeyi dene, sonra **geri yükle+doğrula** | critical | evet (API) |
| `active.authz.privilege_escalation` | Kullanıcı kendi rolünü/planını yükseltebiliyor mu | A kendi profilinde `role/is_admin/plan/credits` set etmeyi dener; mutation guard: değişti mi doğrula, sonra **eski değere geri al** | critical | evet (API) |
| `active.authz.mass_assignment` | Kendi kaydına fazladan alan (`isAdmin:true`) kabul | A kendi create/update'inde fazladan alan; değişti mi, sonra geri al | high | evet (API) |
| `active.authz.paywall_bypass` | Ücretsiz hesap premium API'yi doğrudan çağırabiliyor mu | A (ücretsiz) premium endpoint'i çağırır; yan etkisiz çağrıda dur | high | hayır* |
| `active.authz.session_not_invalidated` | Çıkıştan sonra eski token çalışıyor mu | Çıkış yap, eski token'la kimlik doğrulamalı istek; hâlâ çalışıyorsa açık | medium | hayır |
| `active.jwt.tampered_identity` | JWT'deki kullanıcı ID'si değiştirilince kabul mü | A'nın JWT'sinde subject/id'yi B'ninkiyle değiştir, imza doğrulanıyor mu | critical | hayır |
| `active.<pack>.*` (A paketleri) | Aşama 1 testlerini kimlik doğrulamalı tekrar koş | Giriş yapınca açılan ek endpoint/veri üzerinde A paketleri | (A'daki gibi) | (A'daki gibi) |

\* `paywall_bypass`: premium eylem yazma/yan etki içeriyorsa (ödeme, e-posta) o kısım "API yazma" onayına bağlıdır; salt okunur premium veriye erişim onaysız test edilir.

### 6.3 Zarar verme (kimlik doğrulamalı bağlamda)
- Tüm yazma/yükseltme testleri mutation guard'dan geçer: değişikliği yap, açığı kanıtla, **anında geri al ve geri aldığını doğrula**. Yetim durumda Aşama 0 yetim raporu.
- `privilege_escalation`: "is_admin=true" yapmak test hesabını geçici admin yapar (admin listesine düşme, bildirim gibi yan etki olabilir); bu yüzden BaaS değil "API yazma" sınıfı, ayrı onayla, ve hemen geri alınır.
- Başarılı bir atlatma/erişimde elde edilen ek yetki/oturum **kullanılmaz, saklanmaz**; sadece kanıt tutulur.

---

## 7. Skorlama ve rapor

### 7.1 Skorlama
- B bulguları da Faz 3 skorlamasına (Aşama 1 Bölüm 12) girer; doğrulanmış IDOR/yetki yükseltme → critical. Başlık metrik yine "N sömürülebilir açık".

### 7.2 Rapor: B bölümü
- Her B testi üç-durum (Aşama 1 ile aynı): **çalıştı (güvenli/açık)** / **atlandı (sebep: oturum doğrulanamadı / süre doldu / iki oturum gerekli)** / **kullanıcı atladı**.
- **Bypass asla "güvenli" gibi okutulmaz.** Kullanıcı B'yi atladıysa veya giriş tutmadıysa, rapor B'yi açıkça **"çalıştırılmadı — şu yüzden; istersen şöyle çalıştırabilirsin"** diye gösterir (3 giriş seçeneğini hatırlatır).
- **7 gün ücretsiz tekrar:** A+B ödemiş ama B çalışmamış kullanıcı, 7 gün içinde token hazırlayıp B'yi **ücretsiz** yeniden çalıştırabilir. Rapor bunu açıkça davet eder. (İade/muhasebe yok.)
- İki hesabın kendi verisi dışında hiçbir gerçek kullanıcı verisi raporda yer almaz.

---

## 8. Config (yeni `LC_` anahtarları)
```
PHASE3_TIER_AB_ENABLED=true            # A+B katmanı açık mı (ödeme hazır olana dek kontrol)
PHASE3_SESSION_VAULT_KEY=              # kimlik bilgisi kasası zarf şifreleme anahtarı (.env)
PHASE3_SESSION_MAX_TTL_S=1800          # oturum kasada en fazla yaşam
PHASE3_B_FREE_RETRY_DAYS=7             # B çalışmazsa ücretsiz tekrar penceresi
PHASE3_HELPER_ALLOWED_ORIGINS=...      # yardımcı kodun token göndereceği uç (kendi origin'imiz)
```

---

## 9. Milestone'lar (Aşama 2)
Her milestone sonunda: ruff + pytest temiz, `docker compose up` çalışıyor, `docs/decisions.md` + `docs/checks.md` güncel. AGENTS.md genelleme kuralları (her check 3 farklı yapı + 2 yanlış-pozitif testi) geçerli.

- **B2.1 — Kasa + model:** `active/auth/vault.py`, `ActiveContext`'e kimlik doğrulamalı bağlam, `level="B"` orkestratör seçimi, imha+scope testleri. (Henüz B testi yok; sahte oturumla akış.)
- **B2.2 — Oturum erişimi (3 seçenek) + kurulum el sıkışması:** token yapıştırma, bookmarklet (+ konsol snippet ikincil), e-posta+parola→token çevirme; oturum doğrulama; tekrar/başka-yöntem/atla akışı. Hepsi tarama öncesi.
- **B2.3 — Kimlik doğrulamalı keşif + iki-hesap:** her hesabın kendi kaynak ID'leri ve endpoint'leri; tek-hesap durumu.
- **B2.4 — authz testleri (okuma):** `idor_read`, `paywall_bypass` (okuma), `session_not_invalidated`, `jwt.tampered_identity`.
- **B2.5 — authz testleri (yazma):** `idor_write`, `privilege_escalation`, `mass_assignment`; mutation guard ile yap-kanıtla-geri al; "API yazma" onayına bağlı.
- **B2.6 — A paketlerini kimlik doğrulamalı tekrar koşma:** jenerik/Supabase/Firebase testleri giriş yapmış bağlamda.
- **B2.7 — Rapor + 7 gün ücretsiz tekrar:** Bölüm 7.2; bypass/atlandı net etiket, tekrar daveti.
- **B2.8 — Canlı doğrulama (geçiş kapısı):** **Tamamlandı 2026-12-01** (`docs/decisions.md`; Supabase/Firebase senaryoları bu turda atlandı). Bizim test projelerimizde (A1.10'daki Supabase/Firebase + basit bir kimlik doğrulamalı demo) IDOR/yetki yükseltme açık ve kapalı senaryoları; token-ölümü, tek-hesap, atla yolları; mutation guard hiç yetim bırakmıyor, her yükseltme geri alınıyor; kasa tarama sonu boş. Sonuç `docs/decisions.md`'ye.

---

## 10. Test paketi (Aşama 2 geçiş kapısı)
Dış ağa çıkılmaz: sahte kimlik doğrulamalı hedef, sahte oturumlar.

**Kasa ve kimlik bilgisi**
- [x] Token/çerez/parola hiçbir log/evidence/rapor alanında görünmüyor.
- [x] Parola (3. seçenek) token'a çevrildikten sonra bellekte/DB'de kalmıyor.
- [x] Tarama sonu (başarı/hata/iptal) kasa boşalıyor (imha testi).
- [x] Token yalnızca kapsam içi origin'e kullanılıyor; kapsam dışına token'lı istek engelleniyor.

**Kurulum akışı**
- [x] A seçildiğinde oturum hiç istenmiyor; B testleri hiç kayıtlı değil/çalışmıyor.
- [x] Geçersiz oturumda tekrar/başka-yöntem/atla sunuluyor; "atla" B'yi bypass edip A'yı tamamlıyor.
- [x] Oturum doğrulama çalışmayan oturumu yakalıyor.
- [x] Token tarama ortasında ölünce kalan B testleri "atlandı — oturum süresi doldu"; tarama bitiyor, yeniden sorulmuyor.
- [x] Tek hesap geçerliyken tek-hesap testleri çalışıyor, çapraz IDOR "atlandı — iki oturum gerekli".
- [x] Bookmarklet yalnızca JS-okunabilir token'da çalışıyor; httpOnly senaryosunda kullanıcı diğer seçeneklere yönlendiriliyor.

**B testleri ve zarar verme**
- [x] IDOR/çapraz testler yalnızca iki test hesabının kendi kaynaklarında; gerçek kullanıcı ID'si enumerate edilmiyor, gerçek veri çekilmiyor (sahte hedefle kanıtla).
- [x] `idor_write`/`privilege_escalation`/`mass_assignment` mutation guard'dan geçiyor; değişiklik anında geri alınıyor ve doğrulanıyor; yetim kalmıyor.
- [x] Yazma gerektiren B testleri "API yazma" onayı yokken atlanıyor.
- [x] Başarılı atlatmada elde edilen yetki/oturum kullanılmıyor/saklanmıyor.

**Rapor**
- [x] B bölümü üç durumu ayırıyor; "kullanıcı atladı"/"atlandı" asla "güvenli" gibi görünmüyor.
- [x] B çalışmadıysa 7 gün ücretsiz tekrar daveti ve 3 seçenek hatırlatması var.

---

## 11. Aşama 2 "bitti" tanımı
- [x] A+B katmanı: 3 seçenekli oturum erişimi (bookmarklet birincil yardımcı), oturum doğrulama, tekrar/başka-yöntem/atla akışı kurulumda çalışıyor.
- [x] Bölüm 6'daki B testleri testleriyle mevcut; A paketleri kimlik doğrulamalı da koşuyor.
- [x] Kasa: şifreli, kısa ömür, tarama sonu imha, scope-kilitli, log/kanıt/raporda yok; parola saklanmıyor.
- [x] IDOR/çapraz testler yalnızca iki test hesabının kendi verisinde; gerçek müşteri verisine dokunulmuyor.
- [x] Yazma/yükseltme testleri mutation guard + API-yazma onayı; her değişiklik geri alınıyor, yetim yok.
- [x] Rapor B'yi üç-durum gösteriyor; bypass güvenli gibi okutulmuyor; 7 gün ücretsiz tekrar var.
- [x] Bölüm 10'un tamamı geçiyor; B2.8 canlı doğrulama `docs/decisions.md`'de.
- [x] Faz 3 hâlâ `LC_PHASE3_ENABLED` ile kapalı; canlı açılış Aşama 3'teki ödeme/yasal kapısına bağlı.

---

## 12. Sonraki aşama (Aşama 3)
Aşama 2 bitince son durumu Claude'a ileteceğiz; Aşama 3 md'si yazılacak: rapor cilası, **ödeme entegrasyonu** (iki katman, iyzico/PayTR/Stripe kararı), **yasal** (onay metni + kullanım şartları + gizlilik Faz 3 bölümü, hukukçu kontrolü), ve canlı açılış (`LC_PHASE3_ENABLED`).

## 13. Açık kararlar (Aşama 2'yi bloklamaz)
- **Faz 3 rapor saklama süresi:** 7 gün mü, ücretli olduğu için daha uzun mu? (Aşama 3; 7 gün ücretsiz tekrar penceresiyle ilişkilendir.)
- Ödeme sağlayıcısı ve iki katmanın fiyatlandırması. (Aşama 3)
- Konsol snippet'i yardımcı biçim olarak sunulsun mu, yoksa yalnızca bookmarklet mi? (B2.2'de netleşir; güvenlik açısından bookmarklet tercih.)
