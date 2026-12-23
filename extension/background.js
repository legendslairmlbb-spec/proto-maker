/*
 * Pekerja latar ekstensi.
 *
 * Alurnya: ambil satu tugas dari server lokal, buka halamannya di satu tab
 * kerja, baca isinya, kirim hasilnya, tunggu beberapa detik, ulangi. Tidak ada
 * request ke API toko, tidak ada penyamaran, dan tidak ada upaya melewati
 * login atau captcha. Kalau toko memintanya, tab dibiarkan terbuka untuk
 * diselesaikan pengguna dan antrean toko itu berhenti.
 */
'use strict';

const SERVER = 'http://localhost:8787';
const LOAD_LIMIT = 30000;
const READ_LIMIT = 24000;
const VERSION = chrome.runtime.getManifest().version;
let busy = false;

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function api(path, body) {
  const r = await fetch(SERVER + path, {
    method: body === undefined ? 'GET' : 'POST',
    headers: { 'content-type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!r.ok) throw new Error('Server menjawab ' + r.status);
  return r.json();
}

const state = {
  async get() {
    return { enabled: true, tabId: null, last: null, count: 0, ...(await chrome.storage.local.get(['enabled', 'tabId', 'last', 'count'])) };
  },
  set: (patch) => chrome.storage.local.set(patch),
};

function loaded(tabId) {
  return new Promise((resolve) => {
    const done = (ok) => {
      clearTimeout(timer);
      chrome.tabs.onUpdated.removeListener(watch);
      resolve(ok);
    };
    const watch = (id, info) => { if (id === tabId && info.status === 'complete') done(true); };
    const timer = setTimeout(() => done(false), LOAD_LIMIT);
    chrome.tabs.onUpdated.addListener(watch);
  });
}

// Satu tab kerja dipakai berulang supaya tidak menumpuk.
async function open(url) {
  const { tabId } = await state.get();
  if (tabId !== null) {
    try {
      await chrome.tabs.get(tabId);
      const wait = loaded(tabId);
      await chrome.tabs.update(tabId, { url });
      await wait;
      return tabId;
    } catch (e) { /* tab sudah ditutup pengguna */ }
  }
  const tab = await chrome.tabs.create({ url, active: false });
  await state.set({ tabId: tab.id });
  await loaded(tab.id);
  return tab.id;
}

// Dijalankan di dalam halaman toko: gulir sedikit, baca, ulangi sampai jumlahnya cukup atau tidak bertambah.
async function readPage(market, kind, max, limit) {
  const x = globalThis.PMExtract && globalThis.PMExtract[market];
  if (!x) return { error: 'Pembaca halaman tidak termuat' };
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  const begin = Date.now();
  const end = begin + limit;
  let items = [];
  let still = 0;
  while (Date.now() < end) {
    const stop = x.obstacle(document);
    if (stop === 'gone') return kind === 'product' ? { gone: true } : { items };
    if (stop) return { blocked: stop, url: location.href };
    if (kind === 'product') {
      const p = x.product(document, location.href);
      if (p && p.price) {
        await wait(900);
        return { product: x.product(document, location.href) || p };
      }
    } else {
      const now = x.search(document);
      still = now.length > items.length ? 0 : still + 1;
      if (now.length >= items.length) items = now;
      if (items.length >= max || (items.length && still >= 4)) return { items: items.slice(0, max) };
      if (kind === 'shop' && !items.length && Date.now() - begin > 7000 && document.readyState === 'complete') return { items: [] };   // toko ini memang tidak menjualnya
      window.scrollBy({ top: Math.round(window.innerHeight * 0.8), behavior: 'auto' });
    }
    await wait(900);
  }
  return kind === 'product' ? { error: 'Halaman produk tidak terbaca' } : { items: items.slice(0, max), slow: true };
}

async function extract(tabId, job, limit) {
  await chrome.scripting.executeScript({ target: { tabId }, files: [`extractors/${job.marketplace}.js`] });
  const [r] = await chrome.scripting.executeScript({ target: { tabId }, func: readPage, args: [job.marketplace, job.kind, job.max, limit] });
  return (r && r.result) || { error: 'Halaman tidak menjawab' };
}

async function handle(job) {
  const tabId = await open(job.url);
  let out = await extract(tabId, job, READ_LIMIT / 2);
  const empty = out.error || (job.kind === 'search' && out.items && !out.items.length);
  if (empty && !out.blocked && !out.gone) {
    // Tab latar kadang tidak digambar penuh oleh Chrome. Tampilkan sebentar, lalu baca sekali lagi.
    await chrome.tabs.update(tabId, { active: true });
    await sleep(1200);
    out = await extract(tabId, job, READ_LIMIT / 2);
  }
  if (out.blocked) {
    await chrome.tabs.update(tabId, { active: true });
    await state.set({ tabId: null });                         // tab ini milik pengguna sekarang
  }
  return out;
}

async function work() {
  if (busy) return;
  busy = true;
  try {
    while ((await state.get()).enabled) {
      let next;
      try {
        next = await api('/api/bridge/next', { version: VERSION });
      } catch (e) {
        await state.set({ last: { at: Date.now(), text: 'Proto Maker belum menyala' } });
        break;
      }
      const job = next.job;
      if (!job) break;
      let out;
      try {
        out = await handle(job);
      } catch (e) {
        out = { error: String((e && e.message) || e).slice(0, 200) };
      }
      const { count } = await state.get();
      const text = out.blocked ? 'Toko meminta login atau verifikasi' : out.error ? out.error : out.product ? 'Satu produk dibaca' : out.gone ? 'Produk sudah tidak ada' : `${out.items.length} produk dibaca`;
      await state.set({ count: count + 1, last: { at: Date.now(), text, market: job.marketplace } });
      try { await api(`/api/bridge/result/${job.id}`, out); } catch (e) { break; }
      await sleep(Math.max(3, next.delay_s || 5) * 1000);
    }
    await closeTab();
  } finally {
    busy = false;
  }
}

async function closeTab() {
  const { tabId } = await state.get();
  if (tabId === null) return;
  await state.set({ tabId: null });
  try { await chrome.tabs.remove(tabId); } catch (e) { /* sudah ditutup */ }
}

function arm() { chrome.alarms.create('cek', { periodInMinutes: 0.5, delayInMinutes: 0.05 }); }
chrome.runtime.onInstalled.addListener(arm);
chrome.runtime.onStartup.addListener(arm);
chrome.alarms.onAlarm.addListener((a) => { if (a.name === 'cek') work(); });
chrome.runtime.onMessage.addListener((msg, _sender, reply) => {
  if (msg === 'kerja') { arm(); work(); reply({ ok: true }); return false; }
  if (msg && msg.toggle !== undefined) { state.set({ enabled: msg.toggle }).then(() => { if (msg.toggle) work(); reply({ ok: true }); }); return true; }
  if (msg === 'status') { state.get().then((s) => reply({ ...s, busy, version: VERSION })); return true; }
  return false;
});
