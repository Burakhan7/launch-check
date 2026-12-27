// Sayfa içi ölçüm (launchcheck/deep/browser/viewport.py). opts: {mobile, full}
(opts) => {
  // Layout viewport: mobil emülasyonda taşan sayfa uzaklaştırılınca innerWidth büyür (görsel
  // viewport); clientWidth etiketin verdiği genişlikte kalır (etiket yoksa 980).
  const vw = document.documentElement.clientWidth || window.innerWidth;
  const vh = document.documentElement.clientHeight || window.innerHeight;
  const CHROME = 'header, nav, footer, aside, [role=navigation], [role=banner], [role=contentinfo]';
  const style = (el) => getComputedStyle(el);
  const visible = (el) => {
    const s = style(el);
    if (s.display === 'none' || s.visibility === 'hidden' || parseFloat(s.opacity) === 0) return false;
    const r = el.getBoundingClientRect();
    return r.width > 2 && r.height > 2;
  };
  const short = (t) => (t || '').replace(/\s+/g, ' ').trim().slice(0, 80);
  const sel = (el) => {
    let s = el.tagName.toLowerCase();
    if (el.id) return s + '#' + el.id;
    const cls = [...el.classList].filter((c) => c.length < 30).slice(0, 2);
    return cls.length ? s + '.' + cls.join('.') : s;
  };
  const label = (el) => short(el.innerText || el.getAttribute('aria-label') || el.getAttribute('alt')
    || el.getAttribute('title') || el.value || '');
  const box = (el) => {
    const r = el.getBoundingClientRect();
    return {tag: el.tagName.toLowerCase(), text: label(el), x: r.left + scrollX, y: r.top + scrollY,
            w: r.width, h: r.height, selector: sel(el)};
  };
  const inChrome = (el) => !!el.closest(CHROME);
  const words = (t) => (t || '').split(/\s+/).filter(Boolean).length;
  const out = {innerWidth: vw, innerHeight: vh};
  const all = [...document.body.querySelectorAll('*')];

  // --- yatay taşma: sayfa genişliği viewport'u aşıyorsa sorumlu en dış öğeler
  const scrollWidth = Math.max(document.documentElement.scrollWidth, document.body.scrollWidth);
  out.scrollWidth = scrollWidth;
  const clipped = (el) => {
    for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) {
      const o = style(p).overflowX;
      if (o === 'hidden' || o === 'auto' || o === 'scroll' || o === 'clip') return true;
    }
    return false;
  };
  out.overflowing = [];
  if (scrollWidth > vw + 1) {
    for (const el of all) {
      if (out.overflowing.length >= 10) break;
      const r = el.getBoundingClientRect();
      if (r.right <= vw + 1 || !visible(el) || clipped(el)) continue;
      const pr = el.parentElement ? el.parentElement.getBoundingClientRect() : null;
      if (!pr || pr.right <= vw + 1) out.overflowing.push(box(el));
    }
  }

  // --- üst üste binen metin/düğme kutuları (sabit/yapışkan katmanlar hariç)
  const ownText = (el) => [...el.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim());
  const interactive = 'a[href], button, input:not([type=hidden]), select, textarea, [role=button]';
  const fixedLayer = (el) => {
    for (let p = el; p && p !== document.body; p = p.parentElement) {
      const pos = style(p).position;
      if (pos === 'fixed' || pos === 'sticky') return true;
    }
    return false;
  };
  // Metni boş link/düğme (kapalı <details> içindeki içindekiler linki, görünmez kaplama) ve
  // kapalı <details> içeriği ziyaretçinin gördüğü bir çakışma değildir.
  const hiddenInDetails = (el) => !!el.closest('details:not([open])') && !el.closest('summary');
  // role=img içindeki metin (HTML ile çizilmiş ürün görseli, şifre duvarı) ve aria-hidden
  // katmanın altındakiler resmin parçasıdır; okunacak metin değildir.
  const pictureLayer = (el) => !!el.closest('[aria-hidden=true], [role=img], svg');
  // Etiketi boş yaprak (yalnız ikon/boşluk karakteri olan menü düğmesi) okunacak metin değildir
  const readable = (el) => /[\p{L}\p{N}]/u.test(label(el));
  // Görünür metni ve resmi olmayan, adı yalnızca aria-label'dan gelen düğme/link: 3B sahne
  // veya görselin üstündeki tıklama alanıdır, okunacak bir şeyi örtmez (forkscript.com gece
  // taraması, 23 Ara 2026: "Open Owner's Manual" alanı ile "BEST 70" yazısı).
  const hotspot = (el) => el.matches(interactive) && !(el.innerText || '').trim()
    && !el.querySelector('img, svg, picture, canvas, video');
  // Kapalı akordeon cevabı: kendi kutusu tam boyda ama overflow:hidden atası (yüksekliği 0)
  // onu kesiyor; ekranda görünmez (docuqueue.com SSS, gece taraması 24 Ara 2026).
  const clippedAway = (el) => {
    const r = el.getBoundingClientRect();
    for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) {
      const s = style(p);
      if (!/hidden|clip|auto|scroll/.test(s.overflow + ' ' + s.overflowY)) continue;
      const pr = p.getBoundingClientRect();
      const ih = Math.min(r.bottom, pr.bottom) - Math.max(r.top, pr.top);
      const iw = Math.min(r.right, pr.right) - Math.max(r.left, pr.left);
      if (ih <= 2 || iw <= 2) return true;
    }
    return false;
  };
  // Ölçüm anında süren animasyon/geçiş (scroll'da beliren kartlar) son yerleşim değildir
  const animated = new Set((document.getAnimations ? document.getAnimations() : [])
    .filter((a) => a.playState === 'running' && a.effect && a.effect.target
      && Number.isFinite(a.effect.getComputedTiming().iterations))
    .map((a) => a.effect.target));
  const moving = (el) => {
    for (let p = el; p && p !== document.body; p = p.parentElement) if (animated.has(p)) return true;
    return false;
  };
  const leaves = all.filter((el) => (ownText(el) || el.matches(interactive)) && readable(el)
    && !hotspot(el) && !clippedAway(el) && !moving(el)
    && visible(el) && !pictureLayer(el) && !fixedLayer(el)
    && !hiddenInDetails(el)).slice(0, 400);
  // Kartın tamamını kaplayan "stretched link" (a.absolute.inset-0) kartın metnini örter ama
  // tıklama alanını genişletmek içindir; ziyaretçi metni okur (mailclean.app, 21 Ara 2026).
  const stretched = (a, b) => {
    if (!a.matches(interactive) || style(a).position !== 'absolute' || !a.parentElement) return false;
    if (!a.parentElement.contains(b)) return false;
    const r = a.getBoundingClientRect(), p = a.parentElement.getBoundingClientRect();
    return r.width * r.height >= 0.8 * p.width * p.height;
  };
  // Aynı metnin birebir üst üste iki kopyası (geçiş animasyonu katmanı) tek metin gibi görünür
  const sameCopy = (a, b, ra, rb) => label(a) === label(b) && Math.abs(ra.left - rb.left) < 4
    && Math.abs(ra.top - rb.top) < 4;
  // İki satıra kırılan satır içi link tek bir büyük kutu değildir: satır kutuları karşılaştırılır
  // Metin taşıyan kapsayıcı (div.wrap, tablo hücresi) kendi kutusuyla değil kendi metninin
  // satır kutularıyla ölçülür: boş kalan kutu alanı bir şeyi örtmez (8hats.ai, 21 Ara 2026).
  const textRects = (el) => {
    const list = [];
    for (const n of el.childNodes) {
      if (n.nodeType !== 3 || !n.textContent.trim()) continue;
      const range = document.createRange();
      range.selectNodeContents(n);
      list.push(...[...range.getClientRects()].filter((r) => r.width > 0 && r.height > 0));
    }
    return list;
  };
  // Tek satıra kesilen (truncate/line-clamp) metnin satır kutusu öğenin dışına taşar ama
  // görünen kısım öğenin kutusu kadardır (booknomics.com kart yazarları, 25 Ara 2026).
  const clipTo = (list, el) => {
    const s = style(el);
    if (!/hidden|clip/.test(s.overflow + ' ' + s.overflowX + ' ' + s.overflowY)) return list;
    const b = el.getBoundingClientRect();
    return list.map((r) => {
      const left = Math.max(r.left, b.left), right = Math.min(r.right, b.right);
      const top = Math.max(r.top, b.top), bottom = Math.min(r.bottom, b.bottom);
      return {left, right, top, bottom, width: right - left, height: bottom - top};
    }).filter((r) => r.width > 0 && r.height > 0);
  };
  const rects = (el) => {
    if (!el.matches(interactive)) {
      const own = clipTo(textRects(el), el);
      if (own.length) return own;
    }
    const list = [...el.getClientRects()].filter((r) => r.width > 0 && r.height > 0);
    return list.length > 1 ? list : [el.getBoundingClientRect()];
  };
  const overlapping = (as, bs) => as.some((ra) => bs.some((rb) => {
    const ix = Math.min(ra.right, rb.right) - Math.max(ra.left, rb.left);
    const iy = Math.min(ra.bottom, rb.bottom) - Math.max(ra.top, rb.top);
    if (ix <= 0 || iy <= 0) return false;
    return ix * iy > 0.5 * Math.min(ra.width * ra.height, rb.width * rb.height);
  }));
  out.overlaps = [];
  for (let i = 0; i < leaves.length && out.overlaps.length < 10; i++) {
    const a = leaves[i], ra = rects(a);
    for (let j = i + 1; j < leaves.length; j++) {
      const b = leaves[j];
      if (a.contains(b) || b.contains(a)) continue;
      const rb = rects(b);
      if (sameCopy(a, b, ra[0], rb[0]) || stretched(a, b) || stretched(b, a)) continue;
      if (overlapping(ra, rb)) { out.overlaps.push([box(a), box(b)]); break; }
    }
  }

  // --- küçük dokunma hedefleri (sadece mobil; cümle içindeki satır içi linkler hariç)
  out.smallTargets = [];
  out.smallTargetCount = 0;
  if (opts.mobile) {
    for (const el of document.querySelectorAll(interactive)) {
      if (!visible(el)) continue;
      const r = el.getBoundingClientRect();
      // 24 px (WCAG 2.5.8); alt piksel yuvarlaması (23.98) küçük sayılmaz
      if (r.width >= 23.5 && r.height >= 23.5) continue;
      if (el.tagName === 'A' && style(el).display === 'inline') {
        const parentText = (el.parentElement && el.parentElement.innerText) || '';
        if (words(parentText) > words(el.innerText) + 2) continue;
      }
      out.smallTargetCount += 1;
      if (out.smallTargets.length < 15) out.smallTargets.push(box(el));
    }
  }

  // --- birincil CTA: menü dışı, "btn/cta/primary" sınıflı veya hero içindeki ilk eylem
  const h1 = document.querySelector('h1');
  let hero = null;
  if (h1) {
    hero = h1.parentElement;
    for (let p = h1.parentElement, i = 0; p && i < 2; p = p.parentElement, i++) {
      if (/hero|banner|jumbotron|masthead|intro|splash/i.test(p.className || '')) { hero = p; break; }
    }
    if (hero && ['MAIN', 'ARTICLE', 'BODY', 'HTML'].includes(hero.tagName)) hero = null;
  }
  // Aynı sayfada yukarıdaki araca dönen link ("Convert a PDF statement above" → #tool) birincil
  // eylem değildir; asıl eylem zaten ilk ekrandadır (bankstatementconverteronline.com, 25 Ara 2026).
  const backToTop = (el) => {
    const h = el.getAttribute('href') || '';
    if (!h.startsWith('#') || h.length < 2) return false;
    let t = null;
    try { t = document.getElementById(decodeURIComponent(h.slice(1))); } catch (e) { return false; }
    return !!t && t.getBoundingClientRect().top + scrollY < vh;
  };
  const ctaCandidates = [...document.querySelectorAll('a[href], button')].filter((el) =>
    !inChrome(el) && visible(el) && label(el) && el.type !== 'submit' && !backToTop(el)
    && (/btn|button|cta|primary/i.test(el.className || '') || (hero && hero.contains(el))));
  const cta = ctaCandidates[0] || null;
  out.primaryCta = cta ? box(cta) : null;

  // --- ilk ekran özeti
  const kinds = [['h1, h2, h3', 'heading'], ['p', 'paragraph'], ['button, a[href]', 'link'],
                 ['img', 'image'], ['video, iframe[src*="youtube"], iframe[src*="vimeo"]', 'video'],
                 ['form', 'form']];
  const first = [];
  for (const [selector, kind] of kinds) {
    for (const el of document.querySelectorAll(selector)) {
      const r = el.getBoundingClientRect();
      if (r.top >= vh || r.bottom <= 0 || !visible(el)) continue;
      if (kind === 'paragraph' && words(el.innerText) < 4) continue;
      if (kind === 'image' && r.width * r.height < vw * vh * 0.02) continue;
      if (kind === 'link' && inChrome(el)) continue;
      const cy = r.top + r.height / 2;
      const visibleArea = Math.max(0, Math.min(r.bottom, vh) - Math.max(r.top, 0)) * Math.min(r.width, vw);
      first.push({kind: kind === 'link' && /btn|button|cta/i.test(el.className || '') ? 'button' : kind,
                  text: label(el), top: r.top, position: cy < vh / 3 ? 'top' : cy < 2 * vh / 3 ? 'middle' : 'bottom',
                  size_pct: Math.round(1000 * visibleArea / (vw * vh)) / 10, primary_cta: el === cta});
    }
  }
  // logo ızgarası: en az 4 küçük görsel içeren kapsayıcı
  for (const el of document.querySelectorAll('ul, div, section')) {
    const imgs = el.querySelectorAll(':scope > * img, :scope > img');
    const r = el.getBoundingClientRect();
    if (imgs.length >= 4 && r.top < vh && r.bottom > 0 && r.height < vh * 0.4 && visible(el)) {
      first.push({kind: 'logo_grid', text: '', top: r.top, position: 'middle', size_pct: 0, primary_cta: false});
      break;
    }
  }
  out.firstScreen = first.sort((a, b) => a.top - b.top).slice(0, 25);

  // Bot doğrulama sayfası (Cloudflare, Vercel Security Checkpoint, DataDome...): taranmaz
  out.challenge = /just a moment|attention required|security checkpoint|verify you are human/i
    .test(document.title || '')
    || !!document.querySelector('#challenge-form, [id^=cf-chl], script[src*="challenge-platform"], '
      + 'script[src*="captcha-delivery.com"]');

  if (!opts.full) return out;

  // --- sayfa bilgileri (tek görünümde yeterli)
  const meta = (p) => { const m = document.querySelector(`meta[property="${p}"], meta[name="${p}"]`); return m ? (m.content || '') : ''; };
  out.title = short(document.title);
  out.h1 = h1 ? short(h1.innerText) : '';
  const canon = document.querySelector('link[rel=canonical]');
  out.canonical = canon ? canon.href : '';
  out.og = {};
  for (const p of ['og:title', 'og:description', 'og:image', 'twitter:image']) { const v = meta(p); if (v) out.og[p] = v.slice(0, 300); }
  // Yapılandırılmış veri (JSON-LD) ham metni: Python ayrıştırır ve doğrular
  out.jsonld = [...document.querySelectorAll('script[type="application/ld+json"]')].slice(0, 10)
    .map((s) => (s.textContent || '').slice(0, 50000));
  out.microdata = [...new Set([...document.querySelectorAll('[itemtype]')]
    .map((e) => (e.getAttribute('itemtype') || '').slice(0, 100)))].slice(0, 20);
  // Video gömmeleri ve linkleri (YouTube oEmbed doğrulaması için; sadece adres)
  // embed: sayfada oynatılıyor (iframe/lite-youtube) → gömme kapalıysa ziyaretçi oynatamaz
  const vids = new Map();
  for (const el of document.querySelectorAll('iframe[src], a[href], lite-youtube[videoid], [data-youtube-id]')) {
    if (vids.size >= 30) break;
    const vid = el.getAttribute('videoid') || el.getAttribute('data-youtube-id');
    if (vid) { vids.set('https://www.youtube.com/watch?v=' + vid.slice(0, 40), true); continue; }
    const raw = el.getAttribute('src') || el.getAttribute('href') || '';
    if (!/youtu\.be|youtube(-nocookie)?\.com/i.test(raw)) continue;
    try {
      const href = new URL(raw, location.href).href.slice(0, 300);
      vids.set(href, vids.get(href) || el.tagName === 'IFRAME');
    } catch (e) { /* geçersiz adres */ }
  }
  out.videos = [...vids].map(([url, embed]) => ({url, embed}));
  // Yapılandırılmış veri fırsatı sinyalleri: karar Python'da, dile özgü kelime listeleriyle
  const PRICE = /(?:₺|\bTL\b|\bTRY\b|\$|€|£|\bUSD\b|\bEUR\b)\s?\d|\d[\d.,]*\s?(?:₺|\bTL\b|\bTRY\b|\bUSD\b|\bEUR\b|€|\$|£)/;
  let prices = 0;
  const pw = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let n = pw.nextNode(), seen = 0; n && seen < 3000 && prices < 50; n = pw.nextNode(), seen++) {
    const t = n.textContent;
    if (t && t.length < 40 && PRICE.test(t) && n.parentElement && !n.parentElement.closest('script, style')
      && visible(n.parentElement)) prices += 1;
  }
  const qHeads = [...document.querySelectorAll('h2, h3, h4, h5, summary, dt, button[aria-expanded]')]
    .filter((el) => visible(el) || el.tagName === 'SUMMARY');
  out.sd = {
    headings: [...document.querySelectorAll('h1, h2, h3')].filter(visible).map((el) => short(el.innerText))
      .filter(Boolean).slice(0, 40),
    actions: [...document.querySelectorAll('button, a[href], input[type=submit], [role=button]')]
      .filter((el) => !inChrome(el) && visible(el)).map(label).filter(Boolean).slice(0, 60),
    questions: qHeads.filter((el) => /\?\s*$/.test((el.innerText || el.textContent || '').trim())).length,
    accordions: document.querySelectorAll('details, [aria-expanded]').length,
    prices,
    tel: document.querySelectorAll('a[href^="tel:"]').length,
    map: !!document.querySelector('iframe[src*="google.com/maps"], iframe[src*="maps.google"], '
      + 'iframe[src*="yandex"][src*="map"], iframe[src*="openstreetmap"], iframe[src*="maps.apple"]'),
    address: !!document.querySelector('address'),
  };
  const chromeWords = [...document.querySelectorAll(CHROME)].filter((el) => !el.parentElement.closest(CHROME))
    .reduce((n, el) => n + words(el.innerText), 0);
  out.mainWords = Math.max(0, words(document.body.innerText) - chromeWords);
  const links = new Set(), priority = new Set(), external = new Map();
  // Her linkin adresi ve metni (menü, footer, çerez banner'ı dahil): yasal link check'leri için
  out.linkLabels = [];
  for (const a of document.querySelectorAll('a[href]')) {
    let u;
    try { u = new URL(a.getAttribute('href'), location.href); } catch (e) { continue; }
    if (!/^https?:$/.test(u.protocol)) continue;
    if (out.linkLabels.length < 80) out.linkLabels.push({url: (u.origin + u.pathname).slice(0, 300), text: label(a)});
    if (u.origin !== location.origin) {
      // Dış linkler (link doğrulaması): sorgu dizesi ve # olmadan, konumuyla
      const key = u.origin + u.pathname;
      if (!external.has(key) && external.size < 150) external.set(key, inChrome(a) ? 'chrome' : 'content');
      continue;
    }
    const clean = u.origin + u.pathname;
    links.add(clean);
    if (inChrome(a)) priority.add(clean);
  }
  out.links = [...links].slice(0, 200);
  out.priorityLinks = [...priority].slice(0, 100);
  out.externalLinks = [...external].map(([url, where]) => ({url: url.slice(0, 300), where}));
  out.brokenImages = [];
  for (const img of document.querySelectorAll('img')) {
    const src = img.currentSrc || img.getAttribute('src') || '';
    if (!src || src.startsWith('data:') || !img.complete) continue;
    const r = img.getBoundingClientRect();
    if (img.naturalWidth === 0 && style(img).display !== 'none') {
      out.brokenImages.push({src: src.split('?')[0].slice(0, 300), hero: r.top < vh && r.width > vw * 0.3});
      if (out.brokenImages.length >= 15) break;
    }
  }
  out.junk = [];
  // Belge cümlesindeki değer adı ("the values can be <b>null</b>", "returns undefined",
  // "null or a number") hata metni değildir (sparcero.com gece taraması, 23 Ara 2026).
  const PROSE_BEFORE = /(?:\b(?:can|may|might|could|will|would|should|must)\s+(?:also\s+)?be|\breturns?|\beither|\bor|\b(?:set|defaults?)\s+to|\bbecomes?)\s*$/i;
  const PROSE_AFTER = /^\s*(?:or|if|when|until|otherwise)\b/i;
  const proseValue = (el, token) => {
    const block = el.closest('p, li, td, dd, dt, blockquote, figcaption') || el.parentElement;
    const text = (block && (block.innerText || block.textContent) || '').replace(/\s+/g, ' ');
    const at = text.indexOf(token);
    if (at < 0 || text.trim() === token) return false;
    return PROSE_BEFORE.test(text.slice(Math.max(0, at - 30), at))
      || PROSE_AFTER.test(text.slice(at + token.length, at + token.length + 30));
  };
  const JUNK = /(^|[^\w])(undefined|NaN|null)([^\w]|$)|\[object Object\]|\{\{[^}]{0,40}\}\}|Invalid Date/;
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let n = walker.nextNode(); n && out.junk.length < 10; n = walker.nextNode()) {
    const t = n.textContent.replace(/\s+/g, ' ').trim();
    if (!t || t.length > 60) continue;
    const parent = n.parentElement;
    if (!parent || parent.closest('script, style, code, pre, textarea, noscript, template, kbd, samp')) continue;
    if (!visible(parent)) continue;
    const m = t.match(JUNK);
    if (m && m[2] && proseValue(parent, m[2])) continue;
    if (m) out.junk.push({token: (m[2] || m[0]).trim(), snippet: t});
  }
  // Header'daki eylemler (web.conversion.header_cta_offsite): adres sorgu ve # olmadan.
  // prominent: düğme, btn/cta sınıfı ya da header'dan farklı, saydam olmayan arka plan.
  const HEADER = 'header, nav, [role=banner], [role=navigation]';
  const PROMINENT = /btn|button|cta|primary/i;
  const clear = (c) => !c || c === 'transparent' || /^rgba\(.*,\s*0\)$/.test(c);
  const bgOf = (el) => {
    for (let p = el; p && p !== document.documentElement; p = p.parentElement) {
      const c = style(p).backgroundColor;
      if (!clear(c)) return c;
    }
    return '';
  };
  out.headerActions = [];
  const seenActions = new Set();
  for (const el of document.querySelectorAll('a[href], button, [role=button]')) {
    if (out.headerActions.length >= 12) break;
    const head = el.closest(HEADER);
    if (!head || !visible(el)) continue;
    const link = el.matches('a[href]') ? el : el.closest('a[href]');
    let href = '';
    if (link) {
      try {
        const u = new URL(link.getAttribute('href'), location.href);
        if (/^https?:$/.test(u.protocol)) href = (u.origin + u.pathname).slice(0, 300);
      } catch (e) { /* geçersiz adres */ }
    }
    const text = label(el);
    const key = href + '|' + text;
    if (seenActions.has(key)) continue;
    seenActions.add(key);
    const own = style(el).backgroundColor;
    const prominent = el.tagName === 'BUTTON' || el.getAttribute('role') === 'button'
      || PROMINENT.test(typeof el.className === 'string' ? el.className : '')
      || (!clear(own) && own !== bgOf(head));
    out.headerActions.push({text, href, prominent});
  }
  // Görünür metin (web.trust.social_proof_missing): kanıta yazılmaz, yalnızca kelime araması
  out.text = (document.body.innerText || '').slice(0, 20000);
  // Ürün ekranı taklidi (role=img, aria-hidden, svg) içindeki alıntı ve etiketler gerçek
  // müşteri yorumu değildir (playback.dev gece taraması, 22 Ara 2026: hata raporu taklidi).
  const mockup = (el) => !!el.closest('[role=img], [aria-hidden=true], svg');
  out.starLabels = [...document.querySelectorAll('[aria-label], [title]')]
    .filter((el) => !mockup(el)).map((el) => short(el.getAttribute('aria-label') || el.getAttribute('title')))
    .filter((t) => t && t.length <= 40 && /\d/.test(t)).slice(0, 10);
  // Adı olan alıntı: cite/figcaption ya da blockquote'tan sonraki 80 karakterde iki kelimelik ad
  const NAME = /(?:^|\s)[A-ZÇĞİÖŞÜ][a-zçğıöşü]+\s+[A-ZÇĞİÖŞÜ][a-zçğıöşü.]+/;
  out.namedQuotes = 0;
  for (const bq of [...document.querySelectorAll('blockquote')].filter((b) => !mockup(b)).slice(0, 20)) {
    const card = bq.closest('figure') || bq.parentElement;
    if (bq.querySelector('cite') || (card && card.querySelector('cite, figcaption'))) {
      out.namedQuotes += 1;
      continue;
    }
    const all = card ? (card.innerText || '') : '';
    const own = (bq.innerText || '').trim();
    const at = own ? all.indexOf(own) : -1;
    if (at >= 0 && NAME.test(all.slice(at + own.length, at + own.length + 80))) out.namedQuotes += 1;
  }
  out.hasPassword = !!document.querySelector('input[type=password]');
  const headings = [...document.querySelectorAll('h1, h2, title')].map((e) => e.innerText || e.textContent || '').join(' ');
  out.admin = [];
  if (/\b(admin|administrator|y[öo]netim|y[öo]netici|dashboard|kontrol paneli|y[öo]netim paneli|backoffice)\b/i.test(headings)) out.admin.push('admin_heading');
  if ([...document.querySelectorAll('table')].some((t) => t.querySelectorAll('tbody tr, tr').length >= 4)) out.admin.push('data_table');
  const destructive = [...document.querySelectorAll('button, a[href], [role=button]')]
    .filter((el) => /^(sil|düzenle|duzenle|delete|edit|remove|ban|engelle|kaldır|kaldir)$/i.test(label(el))).length;
  if (destructive >= 2) out.admin.push('destructive_buttons');
  return out;
}
