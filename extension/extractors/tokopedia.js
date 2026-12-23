/*
 * Ekstraktor Tokopedia.
 *
 * Fungsi murni: menerima `document`, mengembalikan data. Tidak ada klik dan
 * tidak ada request tambahan. Kelas CSS Tokopedia di-hash dan berubah tiap
 * rilis, jadi yang dipakai hanya penanda yang stabil: alt gambar, data-testid,
 * dan urutan teks di dalam kartu.
 *
 * Diuji pada halaman asli 22 Desember 2026: pencarian, halaman toko, dan
 * halaman produk (dengan varian, tanpa varian, dan varian habis).
 */
(function (root) {
  'use strict';

  const BADGE = /^(\d{1,3}%|preorder|pre-order|ad|iklan|hemat\b.*|bisa cod|gratis.*|cashback.*|promo.*|diskon.*|kejar diskon|.*pakai bonus|\+\d+ lain.*|terlaris.*|grosir|dilayani tokopedia|beli lokal|live|cicil.*)$/i;
  const RATING = /^[1-5][.,]\d$/;

  function rupiah(text) {
    const m = /Rp\s?([\d.]+)/.exec(text || '');
    return m ? parseInt(m[1].replace(/\./g, ''), 10) : null;
  }

  // "100+ terjual" -> 100, "2rb+ terjual" -> 2000, "Terjual 1,5 rb+" -> 1500
  function sold(text) {
    const m = /([\d.,]+)\s*(rb|jt)?\+?\s*terjual|terjual\s*([\d.,]+)\s*(rb|jt)?/i.exec(text || '');
    if (!m) return null;
    const digits = m[1] || m[3];
    const unit = (m[2] || m[4] || '').toLowerCase();
    const n = unit ? parseFloat(digits.replace(',', '.')) : parseInt(digits.replace(/[.,]/g, ''), 10);
    return Math.round(n * (unit === 'rb' ? 1e3 : unit === 'jt' ? 1e6 : 1));
  }

  // Tautan iklan membungkus URL asli di parameter `r`.
  function cleanUrl(href) {
    try {
      let u = new URL(href, 'https://www.tokopedia.com');
      if (u.hostname === 'ta.tokopedia.com' && u.searchParams.get('r')) u = new URL(u.searchParams.get('r'));
      if (!/(^|\.)tokopedia\.com$/.test(u.hostname)) return null;
      return 'https://www.tokopedia.com' + u.pathname.replace(/\/$/, '');
    } catch (e) {
      return null;
    }
  }

  function leafTexts(el) {
    const out = [];
    const walk = (n) => {
      for (const c of n.childNodes) {
        if (c.nodeType === 3) {
          const t = c.textContent.replace(/\s+/g, ' ').trim();
          if (t) out.push(t);
        } else if (c.nodeType === 1 && !/^(script|style|button|svg)$/i.test(c.tagName)) walk(c);
      }
    };
    walk(el);
    return out;
  }

  const read = (doc, id) => {
    const e = doc.querySelector(`[data-testid="${id}"]`);
    return e ? (e.innerText || e.textContent || '').trim() : null;
  };
  const city = (s) => (s ? s.replace(/^Kota Administrasi\s+/i, '').replace(/^Kota\s+/i, '').trim() : null);

  // Kartu produk di hasil pencarian maupun di halaman toko.
  function search(doc) {
    const shopName = read(doc, 'shopNameHeader');
    const shopCity = city(read(doc, 'shopLocationHeader'));
    const seen = new Set();
    const out = [];
    for (const a of doc.querySelectorAll('a[href]')) {
      const img = a.querySelector('img[alt="product-image"]');
      if (!img) continue;
      const url = cleanUrl(a.getAttribute('href'));
      if (!url || seen.has(url)) continue;

      const texts = leafTexts(a);
      const at = texts.findIndex((t) => /^Rp\s?[\d.]+/.test(t));
      if (at < 1) continue;
      const title = texts.slice(0, at).filter((t) => !BADGE.test(t)).sort((x, y) => y.length - x.length)[0];
      if (!title) continue;

      const rest = texts.slice(at);
      const prices = rest.map(rupiah).filter(Boolean);
      const soldText = rest.find((t) => /terjual/i.test(t));
      const rating = rest.find((t) => RATING.test(t));
      const tail = rest.filter((t) => !/^Rp/.test(t) && !BADGE.test(t) && !/terjual/i.test(t) && !RATING.test(t));
      const badge = a.querySelector('img[alt="shop badge"]');

      seen.add(url);
      out.push({
        marketplace: 'tokopedia',
        url,
        title,
        price: prices[0],
        price_before: prices.find((p) => p > prices[0]) || null,
        rating: rating ? parseFloat(rating.replace(',', '.')) : null,
        sold: soldText ? sold(soldText) : null,
        shop: shopName || (tail.length >= 2 ? tail[tail.length - 2] : null),
        city: shopName ? shopCity : tail.length >= 1 ? tail[tail.length - 1] : null,
        badge: badge ? decodeURIComponent((badge.getAttribute('src') || '').split('/').pop().split('~')[0]).replace(/\.\w+$/, '') : null,
        image: img.getAttribute('src') || null,
        preorder: texts.some((t) => /^pre-?order$/i.test(t)),
        stock: null,
      });
    }
    return out;
  }

  // Foto galeri. Foto utama dibaca dalam ukuran besar, sisanya sebesar gambar kecilnya: alamatnya bertanda tangan, jadi tidak bisa diubah.
  function photos(doc) {
    const found = new Map();
    for (const where of ['[data-testid="PDPMainImage"] img, img[alt^="Gambar "]', '[data-testid="PDPImageThumbnail"] img']) {
      for (const img of doc.querySelectorAll(where)) {
        const src = img.getAttribute('src') || '';
        const id = src.split(/[~?]/)[0].split('/').pop();
        if (/^https:/.test(src) && !/\.svg$/i.test(id) && !found.has(id)) found.set(id, src);
      }
    }
    return [...found.values()].slice(0, 8);
  }

  function product(doc, href) {
    const title = read(doc, 'lblPDPDetailProductName');
    if (!title) return null;

    const label = read(doc, 'stock-label') || '';
    const body = (doc.body.innerText || doc.body.textContent || '').slice(0, 20000);
    const m = /(?:total|sisa|stok)\D{0,12}([\d.]+)/i.exec(label);
    let stock = null;
    if (/habis|kosong/i.test(label)) stock = 0;
    else if (m) stock = parseInt(m[1].replace(/\./g, ''), 10);
    else if (/stok (produk )?(habis|kosong)|produk tidak tersedia/i.test(body)) stock = 0;

    const info = read(doc, 'lblPDPInfoProduk') || '';
    // Produk bervarian menulis rentang berat, "120 - 153 g": ambil yang terberat.
    const w = /Berat Satuan:?\s*([\d.,]+)(?:\s*-\s*([\d.,]+))?\s*(kg|g)/i.exec(info);
    const min = /Min\.\s*(?:Beli|Pemesanan):?\s*(\d+)/i.exec(info);
    const from = /Dikirim dari\s+([^\n|]+)/i.exec(body);
    // Chip varian: btnVariantChipActiveSelected | btnVariantChipActive | btnVariantChipInactive
    const variants = [...doc.querySelectorAll('[data-testid^="btnVariantChip"]')]
      .map((b) => {
        const id = b.getAttribute('data-testid');
        return { name: (b.innerText || b.textContent || '').trim(), selected: /Selected/.test(id), available: !/Inactive/i.test(id) };
      })
      .filter((v) => v.name);

    const images = photos(doc);
    return {
      marketplace: 'tokopedia',
      url: cleanUrl(href || (doc.location && doc.location.href) || ''),
      title,
      price: rupiah(read(doc, 'lblPDPDetailProductPrice') || read(doc, 'pdpProductPrice')),
      stock,
      rating: parseFloat((read(doc, 'lblPDPDetailProductRatingNumber') || '').replace(',', '.')) || null,
      sold: sold(read(doc, 'lblPDPDetailProductSoldCounter')),
      shop: read(doc, 'llbPDPFooterShopName'),
      city: from ? city(from[1]) : null,
      weight_g: w ? Math.round(parseFloat((w[2] || w[1]).replace(/\./g, '').replace(',', '.')) * (w[3].toLowerCase() === 'kg' ? 1000 : 1)) : null,
      min_order: min ? parseInt(min[1], 10) : 1,
      variants,
      image: images[0] || null,
      images,
      description: (read(doc, 'lblPDPDescriptionProduk') || '').slice(0, 4000),
    };
  }

  // Halaman yang bukan hasil: ditolak, diminta verifikasi, atau produknya hilang.
  function obstacle(doc) {
    const t = (doc.title || '') + ' ' + ((doc.body && (doc.body.innerText || doc.body.textContent)) || '').slice(0, 1500);
    if (/access denied|akses ditolak/i.test(t)) return 'denied';
    if (/captcha|bukan robot|verifikasi (?:bahwa )?(?:kamu|anda)/i.test(t) && !doc.querySelector('img[alt="product-image"]')) return 'verification';
    if (/produk (?:nggak|tidak) ditemukan|barangnya (?:nggak|tidak) (?:ada|bisa ditemukan)/i.test(t)) return 'gone';
    return null;
  }

  root.PMExtract = root.PMExtract || {};
  root.PMExtract.tokopedia = { search, product, obstacle, sold, rupiah, cleanUrl };
})(typeof globalThis !== 'undefined' ? globalThis : this);
