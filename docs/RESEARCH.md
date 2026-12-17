# Araştırma taraması (Aşama 0)

Amaç: müşteri kitlemize uyan gerçek sitelere bakıp Launch Check'in henüz yakalamadığı açıkları
bulmak ve bunlardan yeni check'ler çıkarmak. Plan: "Launch Check: kendi kendini geliştiren AI
döngüsü planı" (Claude Doc).

## Kural: sadece ziyaretçinin gördüğü

Araştırılan siteler bizim değil, sahipleri izin vermedi. Bu yüzden araştırma taraması normal
taramadan farklıdır (`launchcheck.research.profile`):

| | Normal tarama | Araştırma taraması |
|---|---|---|
| Güvenlik check'leri (`Category.SECURITY`) | çalışır | çalışmaz |
| `web.files.*`, `web.secrets.*`, `web.security.*`, `web.downloads.*` | çalışır | çalışmaz |
| Gizli yol yoklaması (`/.env`, `/.git`...) | yapılır | yapılmaz; sadece `/robots.txt`, `/sitemap.xml`, `/favicon.ico` |
| robots.txt | — | `LaunchCheckBot` yasaklıysa site hiç açılmaz |
| Faz 2 (tarayıcı) | 7 modül | sadece render ve huni yürüyüşü (`--deep`) |
| Faz 2 yönetim rotası yoklaması, kaynak haritası, rota manifestosu | yapılır | yapılmaz |
| Faz 2 ekran görüntüleri | kaydedilir | kaydedilmez |
| Kayıt | veritabanı + rapor linki | sadece JSON dosyası, 15 gün |

Yasak olanlar aynen geçerli: form göndermek, giriş denemek, bulunan anahtarı kullanmak, hedefin
API'sine istek atmak. Yoklama engeli `WebContext.allowed_probe_paths` ile kodda zorlanır; bir check
`probe`/`real_file` çağırsa bile listede olmayan yol istenmez.

## Çalıştırma (VPS)

Kuyruk dosyası: `/var/lib/launchcheck-research/queue.txt`, her satırda bir site (`#` yorum).

```sh
# elle, tek site
cd /opt/launch-check
docker compose exec -T worker python -m launchcheck.research https://ornek.com

# elle, tek site, tarayıcıyla (Chromium worker-deep imajında)
docker compose exec -T worker-deep python -m launchcheck.research --deep https://ornek.com

# gece işi: kuyruğun ilk 3 sitesi, Faz 1 + Faz 2, sonuç /var/lib/launchcheck-research/YYYY-MM-DD.json
sh scripts/research_nightly.sh
# sadece Faz 1 (worker): DEEP=0 sh scripts/research_nightly.sh
```

Cron (`/etc/cron.d/launchcheck-research`):

```
0 3 * * * root cd /opt/launch-check && sh scripts/research_nightly.sh >> /var/log/launchcheck-research.log 2>&1
```

Sunucu yükü: siteler sırayla taranır (aynı anda tek site, tek tarayıcı). Faz 2, worker-deep
konteynerinin bellek sınırı içinde kalır (küçük sunucu profilinde 2,5 GB RAM + swap). O sırada bir
müşterinin derin taraması da çalışırsa iki Chromium aynı sınırı paylaşır: yavaşlar, swap'e taşar.
Bu yüzden gece 03:00'te çalışır. Gecede 3 site varsayılandır (`LIMIT`).

Faz 2 ayrıca şunları yapmaz: yönetim rotası adaylarını açmak (`deep_admin_route_probes = 0`),
kaynak haritası ve rota manifestosu dosyası çekmek (`RenderModule(fetch_files=False)`). Huni
yürüyüşü sadece link ve `submit` olmayan CTA tıklar, form doldurmaz.

Faz 1 bulguları tarayıcıda görülenle doğrulanır (normal derin taramanın render kuralları). Sonuç
bulgunun `verification` alanına yazılır: `refuted` yanlış pozitiftir (ör. viewport etiketi JS ile
ekleniyor), bulgu silinmez; açık listesi çıkarılırken sayılmaz.

## Sonraki aşamalar (bu PR'da yok)

- Aşama 1: kuyruğu otomatik doldurma (Indie Hackers vb. kaynaklardan seçim puanıyla).
- Aşama 2: JSON sonuçlarından "mevcut check yakalamadı" listesini çıkarma ve spec isteği yazma
  (spec'i Grok yazar, `docs/specs/<check-id>.md` olarak main'e girer, uygulamayı Claude yapar).
