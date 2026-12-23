/*
 * Ekstraktor Shopee.
 *
 * Shopee hanya menampilkan pencarian dan produk kepada pengguna yang sudah
 * login, jadi ini membaca halaman yang terbuka di sesi Chrome pengguna sendiri.
 * Yang dipakai adalah pola yang bertahan lintas rilis: tautan produk selalu
 * berakhir dengan `-i.<shopid>.<itemid>`, harga diawali "Rp", dan lokasi berada
 * di elemen `aria-label="location-..."`.
 */
(function (root) {
  'use strict';

  const ITEM = /-i\.(\d+)\.(\d+)/;
  const ALT = /\/product\/(\d+)\/(\d+)/;

  function rupiah(text) {
    const m = /(\d{1,3}(?:\.\d{3})+|\d{3,})/.exec((text || '').replace(/\s/g, ''));
    return m ? parseInt(m[1].replace(/\./g, ''), 10) : null;
  }

  // "10RB+ terjual", "1,2RB Terjual/Bln", "883 Terjual"
  function sold(text) {
    const m = /([\d.,]+)\s*(rb|jt|k)?\+?\s*(?:\/bln\s*)?terjual|terjual\s*([\d.,]+)\s*(rb|jt|k)?/i.exec(text || '');
    if (!m) return null;
    const digits = m[1] || m[3];
    const unit = (m[2] || m[4] || '').toLowerCase();
    const n = unit ? parseFloat(digits.replace(',', '.')) : parseInt(digits.replace(/[.,]/g, ''), 10);
    return Math.round(n * (unit === 'rb' || unit === 'k' ? 1e3 : unit === 'jt' ? 1e6 : 1));
  }

  function cleanUrl(href) {
    try {
      const u = new URL(href, 'https://shopee.co.id');
      if (!/(^|\.)shopee\.co\.id$/.test(u.hostname)) return null;
      const m = ITEM.exec(decodeURIComponent(u.pathname)) || ALT.exec(u.pathname);
      if (!m) return null;
      return ITEM.test(decodeURIComponent(u.pathname)) ? 'https://shopee.co.id' + u.pathname : `https://shopee.co.id/product/${m[1]}/${m[2]}`;
    } catch (e) {
      return null;
    }
  }

  const textOf = (e) => (e ? (e.innerText || e.textContent || '').replace(/\s+/g, ' ').trim() : '');

  // Setiap simpul teks yang memuat harga. "Rp" dan angkanya sering berada di dua span bersebelahan.
  function prices(card) {
    const flat = textOf(card).replace(/Rp\s+/g, 'Rp');
    return [...flat.matchAll(/Rp\s?(\d{1,3}(?:\.\d{3})+|\d{3,})/g)].map((m) => parseInt(m[1].replace(/\./g, ''), 10));
  }

  function search(doc) {
    const seen = new Set();
    const out = [];
    for (const a of doc.querySelectorAll('a[href*="-i."]')) {
      const url = cleanUrl(a.getAttribute('href'));
      if (!url || seen.has(url)) continue;
      const card = a.closest('li, [data-sqe="item"], .shopee-search-item-result__item') || a;
      const found = prices(card);
      if (!found.length) continue;

      const img = card.querySelector('img[alt]:not([alt=""])') || card.querySelector('img');
      const named = card.querySelector('[data-sqe="name"], .line-clamp-2');
      // Judul: elemen nama bila ada, lalu alt gambar, lalu teks terpanjang yang bukan harga.
      const candidates = [textOf(named), img ? img.getAttribute('alt') || '' : '']
        .concat([...card.querySelectorAll('div, span')].filter((e) => !e.children.length).map(textOf))
        .map((t) => t.trim())
        .filter((t) => t.length > 8 && !/^(custom-overlay|flash|rp|\d)/i.test(t) && !/terjual/i.test(t));
      const title = candidates[0] || '';
      if (!title) continue;

      const whole = textOf(card);
      const place = card.querySelector('[aria-label^="location-"]');
      const star = /(?:^|\s)([1-5][.,]\d)(?=\s)/.exec(whole);
      seen.add(url);
      out.push({
        marketplace: 'shopee',
        url,
        title,
        price: Math.min(...found),
        price_before: found.length > 1 && Math.max(...found) > Math.min(...found) * 1.02 ? Math.max(...found) : null,
        rating: star ? parseFloat(star[1].replace(',', '.')) : null,
        sold: sold(whole),
        shop: null,
        city: place ? place.getAttribute('aria-label').replace('location-', '') : null,
        badge: /star\+|mall|official/i.test(whole) ? 'Star/Mall' : null,
        image: img ? img.getAttribute('src') : null,
        preorder: /pre-?order/i.test(whole),
        stock: null,
      });
    }
    return out;
  }

  // Foto galeri berada sebelum judul; foto ulasan dan barang lain sesudahnya. Akhiran ukuran dibuang supaya yang dipakai foto penuhnya.
  function photos(doc, title) {
    const found = new Set();
    for (const img of title ? doc.querySelectorAll('img[src*="susercontent.com/file/"]') : []) {
      if (!(img.compareDocumentPosition(title) & Node.DOCUMENT_POSITION_FOLLOWING)) break;
      found.add(img.getAttribute('src').replace(/(@resize|_tn|\?).*$/, ''));
    }
    return [...found].slice(0, 8);
  }

  function product(doc, href) {
    const h1 = doc.querySelector('h1') || doc.querySelector('.attM6y, ._44qnta');
    const title = textOf(h1) || (doc.title || '').replace(/^Jual\s+/, '').replace(/\s*\|\s*Shopee.*$/, '');
    const body = textOf(doc.body).slice(0, 20000);
    const found = prices(doc.querySelector('[aria-live="polite"]') || doc.body);
    if (!title || !found.length) return null;

    const s = /(?:tersisa|stok|tersedia)\s*:?\s*([\d.]+)|([\d.]+)\s*(?:tersisa|buah tersisa|tersedia)/i.exec(body);
    let stock = s ? parseInt((s[1] || s[2]).replace(/\./g, ''), 10) : null;
    if (/\b(stok habis|habis terjual|sold out)\b/i.test(body) && !stock) stock = 0;

    const variants = [...doc.querySelectorAll('button[aria-label], button.product-variation, button.sApkZm')]
      .filter((b) => b.closest('section, [class*="variation"], [class*="flex"]') && (b.getAttribute('aria-label') || '').length > 1)
      .map((b) => ({ name: b.getAttribute('aria-label').trim(), selected: /selected/.test(b.className), available: b.getAttribute('aria-disabled') !== 'true' && !b.disabled }))
      .filter((v) => !/^(tambah|kurang|beli|chat|bagikan|favorit|tutup|masukkan)/i.test(v.name))
      .slice(0, 40);
    const from = /Dikirim Dari\s+([A-Z][A-Za-z.\s]+?)(?=\s{2,}|\n|Deskripsi|$)/i.exec(body);
    const shopLink = doc.querySelector('a[href*="?entryPoint=ShopByPDP"], section a[href^="/shop/"]');

    const images = photos(doc, h1);
    return {
      marketplace: 'shopee',
      url: cleanUrl(href || (doc.location && doc.location.href) || ''),
      title,
      price: found[0],
      stock,
      rating: null,
      sold: sold(body),
      shop: textOf(shopLink) || null,
      city: from ? from[1].trim().toLowerCase().replace(/\b\w/g, (c) => c.toUpperCase()) : null,
      weight_g: null,
      min_order: 1,
      variants,
      image: images[0] || null,
      images,
      description: body.slice(0, 4000),
    };
  }

  function obstacle(doc) {
    const path = (doc.location && doc.location.pathname) || '';
    const t = (doc.title || '') + ' ' + textOf(doc.body).slice(0, 1200);
    if (/\/verify\/captcha/.test(path)) return 'verification';
    if (/\/buyer\/login/.test(path) || /\/verify\/traffic\/error/.test(path)) return 'login';
    if (/silakan log ?in|halaman tidak tersedia/i.test(t) && !doc.querySelector('a[href*="-i."]')) return 'login';
    if (/captcha|geser untuk|verifikasi bahwa/i.test(t) && !doc.querySelector('a[href*="-i."]')) return 'verification';
    if (/produk (?:ini )?tidak (?:ada|ditemukan|tersedia)/i.test(t)) return 'gone';
    return null;
  }

  root.PMExtract = root.PMExtract || {};
  root.PMExtract.shopee = { search, product, obstacle, sold, rupiah, cleanUrl };
})(typeof globalThis !== 'undefined' ? globalThis : this);
