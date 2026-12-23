/**
 * Data uji tekan untuk tampilan. Hanya dimuat oleh `npm run dev`; tidak ikut ke situs yang dibangun.
 *
 * Data aslinya tetap dari server. Yang diganti hanya nilainya, di batas yang sama dengan data biasa (`api()` di lib.ts),
 * supaya yang diuji benar-benar komponennya. Setiap nilai bisa muncul sungguhan: judul dan nama toko sepanjang batas Shopee,
 * nama proyek sepanjang batas skema (80), nama komponen sepanjang batas formulir (90), jumlah 0, 1, dan ribuan.
 */
import type { ApifyKey, BomRow, Check, Component, Fit, Hunt, Listing, Market, Project, ProjectRow, RegistryRow } from '../types';

export type Mode = 'demo' | 'buruk' | 'kosong' | 'satu' | 'banyak';
export const MODES: { value: Mode; label: string }[] = [
  { value: 'demo', label: 'Data asli' }, { value: 'buruk', label: 'Terburuk' }, { value: 'kosong', label: 'Kosong' }, { value: 'satu', label: 'Satu' }, { value: 'banyak', label: 'Ribuan' },
];
export function mode(): Mode {
  const q = new URLSearchParams(location.search).get('data') as Mode | null;
  if (q) sessionStorage.setItem('uji', q);
  return (sessionStorage.getItem('uji') as Mode | null) ?? 'demo';
}

const now = () => Date.now() / 1000;
const TIMES = [2, 12 * 86400, 330 * 86400, 3 * 365 * 86400];
const at = <T,>(list: readonly T[], i: number): T => list[i % list.length];
const NAMES = [
  'Kipas angin meja portabel bertenaga surya dengan lampu tidur dan pengisi daya HP',
  'AC',
  'ESP32-C3-SuperMini_DHT22_SSD1306_TP4056_MT3608_v12-final-revisi-2',
  '<b>Lampu</b> &amp; **speaker** untuk Đặng Thị Ngọc Hân',
  '🌱 Penyiram tanaman',  // taste-skill-ignore: nama yang diawali emoji memang data uji
  'مروحة مكتبية محمولة تعمل بالطاقة الشمسية',
];
const IDEA = `Kipas angin meja portabel bertenaga surya, bisa dicas lewat USB-C, tahan 5 jam, maksimal 22 cm, budget 300 ribu, dicetak 3D.\nPerlu bisa dilipat, tidak berisik waktu dipakai tidur, dan bisa dibawa naik motor. ${'Kalau bisa casingnya tahan jatuh dari meja dan mudah dibersihkan karena sering kena debu dapur. '.repeat(18)}`.slice(0, 2000);
const COMP = ['Modul charger baterai Li-ion 1S TP4056 USB Tipe-C 1 A dengan proteksi DW01A dan FS8205A-2', 'LED', 'Kabel-serabut-silikon-tahan-panas-22AWG-0,33mm²-60-untai-per-meter', 'Baut M3 × 10 mm kepala JP'];
const TITLE = [
  '[BISA COD] Panel Surya Solar Cell 6V 6Wp Papan Modul Fotovoltaik Portable Polycrystalline High Efficiency untuk Proyek DIY Pompa Air Mini Lampu Taman Charger HP Power Bank Kipas Angin Outdoor Camping Original Garansi Resmi 1 Tahun READY STOCK Jakarta',
  'LED',
  'TP4056-MICRO/TYPE-C-1A-3.7V-18650-LITHIUM-BATTERY-CHARGER-PROTECTION-BOARD-MODULE',
  'Kipas DC 12V <Original> "NMB" 120x120x25mm & Grill Ø120',
];
const SHOP = ['Sumber Rejeki Makmur Sentosa Elektronik dan Perlengkapan Listrik Glodok Jaya', 'A', 'elektronikmurahjakartabaratofficialstore', 'Toko Bu Đặng'];
const CITY = ['Kab. Kepulauan Siau Tagulandang Biaro', 'Solo', null, 'Kota Administrasi Jakarta Selatan'];
const VARIANT = ['USB Tipe-C dengan proteksi, kabel 20 cm, tanpa baterai, isi 10 buah', null, 'HITAM-DOFF-120x120x25-12V-0.25A-SLEEVE-BEARING', '2'];
const clone = <T,>(v: T): T => structuredClone(v);

/** Kecocokan dalam semua keadaannya, termasuk ukuran yang jauh meleset dan alasan yang panjang. */
function fit(f: Fit | null | undefined, i: number): Fit | null {
  if (!f) return null;
  const rows = [
    { key: 'w', label: 'Panjang', want: 1234.56, got: 1200.4, gap: -34.16, state: 'diff' as const, alt: false, source: 'deskripsi', text: 'ukuran modul termasuk konektor dan pin header yang belum disolder 1200,4 x' },
    { key: 'h', label: 'Lebar', want: 17, got: 17.8, gap: 0.8, state: 'near' as const, alt: false, source: 'varian', text: '17,8mm' }, { key: 'x', label: 'Jarak lubang baut', want: 105, got: 105, gap: 0, state: 'same' as const, alt: true, source: 'judul', text: TITLE[3] }];
  return at<Fit>([
    { state: 'diff', text: 'Panjang 1200,4 mm, di gambar 1234,56 mm (34,16 mm lebih kecil). Bentuk di foto beda: tidak ada blok terminal; lubang baut hanya dua; konektor USB di sisi yang berlawanan.', todo: [], size: { state: 'diff', rows, note: '' }, shape: { state: 'diff', by: 'vision', seen: IDEA.slice(0, 260), differences: ['tidak ada blok terminal', 'lubang baut hanya dua', 'konektor USB di sisi yang berlawanan'], at: now() - TIMES[1] } },
    { state: 'todo', text: 'Panjang dan lebar cocok. Tinggi tidak ditulis penjual. Bentuknya belum jelas dari foto.', todo: ['size', 'shape'], size: { state: 'part', rows: rows.slice(1), note: '' }, shape: { state: 'unsure', by: 'vision', seen: '', differences: [], at: now() } },
    { state: 'ok', text: 'Anda sudah memastikan barang ini sama.', todo: [], size: { state: 'missing', rows: [], note: '' }, shape: { state: 'same', by: 'user', seen: '', differences: [], at: now() - TIMES[3] } },
    { state: 'diff', text: 'Penjual menyebut bentuk lain: berproteksi atau berujung menonjol, jadi lebih panjang dari gambar.', todo: [], size: { state: 'missing', rows: [], note: '' }, shape: { state: 'diff', by: 'text', seen: '', differences: ['berproteksi atau berujung menonjol, jadi lebih panjang dari gambar'], at: null } },
    { state: 'ok', text: 'Bentuknya sama. Panjang dan lebar sama. Tinggi 6 mm, di gambar 1234,56 mm, jadi tetap muat.', todo: [], size: { state: 'same', low: true, rows: [...rows.slice(1), { ...rows[0], label: 'Tinggi', got: 6, gap: -1228.56, state: 'same' }], note: 'Panjang dan lebar sama. Tinggi 6 mm, di gambar 1234,56 mm, jadi tetap muat.' }, shape: { state: 'same', by: 'vision', seen: 'Papan memanjang dengan satu trimpot biru tegak, tanpa port USB.', differences: [], at: now() } },
    { state: 'todo', text: 'Penjual tidak menulis ukurannya. Fotonya belum diperiksa.', todo: ['size', 'shape'], size: { state: 'missing', rows: [], note: '' }, shape: { state: 'none', by: null, seen: '', differences: [], at: null } },
  ], i);
}
const PHOTOS = [['/registry/gambar/tidak-ada.png', '/registry/gambar/boost-mt3608.png', '/registry/gambar/fan-80x25-5v.png'], [], ['/registry/rujukan/switch-kcd1.png'], Array.from({ length: 12 }, (_, i) => `/registry/gambar/${['cell-18650-2600', 'holder-18650-1', 'jack-dc-022b'][i % 3]}.png?${i}`)];
const HUNT: Hunt = { state: 'done', phase: 'check', text: '', done: 1284, total: 1284, started: now() - 900, finished: now() - 60, found: { shopee: 1284, tokopedia: 99, lazada: 7, blibli: 1, aliexpress: 12 }, missing: ['a', 'b', 'c'],
  replaced: [{ component_id: 'a', from: TITLE[0], to: TITLE[2], why: 'Ukuran beda dari gambar. Tebal 25 mm, di gambar 15 mm (10 mm lebih besar).' }, { component_id: 'b', from: 'LED', to: 'LED', why: 'Bentuk di foto beda dari gambar: tidak ada mur; panjang ulirnya separuh.' }], notes: ['Tidak ada key Apify yang bisa dipakai: 1.284 kreditnya habis, 3 ditolak. Kredit paling cepat terisi lagi 01/01/2027.', 'Bentuk belum diperiksa karena model vision belum diatur di halaman Pengaturan.'] };
const KEYS: ApifyKey[] = Array.from({ length: 1284 }, (_, i) => ({ id: `k${i}`, hint: `apify_api_…${(4096 + i * 37).toString(16)}`, state: at(['ok', 'empty', 'bad', 'denied', 'busy'] as const, i), text: at(['', 'Kredit bulan ini habis.', 'Key ditolak Apify. Mungkin salah salin atau sudah dicabut.', 'Akun ini tidak diizinkan memakai scraper berbayar sampai alamat emailnya diverifikasi di Apify Console.', 'Akun ini sedang penuh.'], i),
  until: i % 5 === 1 ? now() + 9 * 86400 : null, name: at(['bartholomew.fitzgerald-northwind-industries-holdings', null, 'a'], i), left: at([1234.5, 0, null], i), limit: at([5000, 5, null], i), checked: at([now(), now() - TIMES[2], null], i), active: i === 0 }));

function listing(l: Listing, i: number): Listing {
  return { ...l, images: at(PHOTOS, i), fit: fit(l.fit, i), title: at(TITLE, i), shop: at(SHOP, i), city: at(CITY, i), variant: at(VARIANT, i), price: at([12345678, 1, 99, 1250000], i), stock: at([1284567, 1, null, 0], i), rating: at([4.9666667, null, 5, 1], i), sold: at([1234567, 0, null, 1], i),
    last_checked: now() - at(TIMES, i), flags: i % 2 ? [] : [{ kind: 'variant', text: 'Pilih varian yang tepat sebelum membayar' }, { kind: 'out', text: 'Stok tinggal 1' }, { kind: 'min', text: 'Minimal beli 10 buah' }], issues: ['beberapa pilihan jumlah slot, pilih varian yang tepat', 'tegangan tidak disebut di judul', 'harga jauh di bawah harga pasar'] };
}
function component<T extends Component>(c: T, i: number): T {
  return { ...c, name: at(COMP, i), short: at(COMP, i).slice(0, 32), dims: at([{ w: 1234.56, h: 1000.25, d: 999.9 }, { w: 1, h: 1, d: 0.5 }, c.dims, c.dims], i), image: i % 3 === 1 ? null : i % 3 === 2 ? '/registry/gambar/tidak-ada.png' : c.image, trusted: i % 2 === 1 };
}
const check = (c: Check, i: number): Check => ({ ...c, status: at(['fail', 'warn', 'info', 'pass'] as const, i), title: at([c.title, 'Arus puncak pompa celup melewati kemampuan modul step-up dan baterai', 'Tip'], i), detail: at([c.detail, `${c.detail} Pompa menarik 12.345,678 A saat mulai berputar, sedangkan modul hanya kuat 0,000001 A. Ganti modul, kurangi beban, atau tambah sel baterai.`, '-'], i) });

function project(p: Project): Project {
  const o = clone(p);
  o.name = NAMES[0]; o.idea = IDEA; o.spec.name = NAMES[0]; o.spec.summary = IDEA.slice(0, 600);
  o.spec.unsupported = ['Bisa dilipat dengan engsel yang mengunci sendiri di tiga posisi berbeda saat dibawa', 'Anti air']; o.spec.assumptions = ['Dipakai di dalam ruangan karena tidak disebut akan kena hujan atau cipratan air', 'Bahan PETG'];
  o.versions = o.version ? Array.from({ length: 12 }, (_, i) => ({ n: i + 1, at: now() - (12 - i) * 86400, note: 'Kode desain diubah manual', ok: i % 4 !== 0, size: [1234, 988, 455], total: 12345678, custom_code: i % 2 === 0 })) : [];
  o.components = Object.fromEntries(Object.entries(o.components).map(([k, c], i) => [k, component(c, i)]));
  if (o.plan) {
    o.plan.slots = o.plan.slots.map((s, i) => ({ ...s, label: at([s.label, 'Penurun tegangan untuk mikrokontroler dan semua sensor'], i), why: `${s.why} ${IDEA.slice(0, 160)}`, qty: at([12, 1, 1284], i), availability: { ...s.availability, state: at(['out', 'review', 'unknown', 'available'] as const, i), cost: at([12345678, 0, 99], i), options: 1284, review: 1, last_checked: now() - at(TIMES, i) } }));
    o.plan.validation.checks = o.plan.validation.checks.map(check); o.plan.cost_electronics = 12345678; o.plan.notes = [IDEA.slice(0, 220), 'Pendek'];
  }
  if (o.bom) {
    o.bom.rows = o.bom.rows.map((r, i): BomRow => ({ ...r, name: at(COMP, i), listing: r.listing && listing(r.listing, i), fit: fit(r.fit, i), cost: at([12345678, 0, 99, 1250000], i), backups: r.backups.slice(0, 1), qty_text: at(['1.284 buah', '1', '0,25 m'], i), packs: at([1284, 1, 2], i) }));
    o.bom.stores = o.bom.stores.map((s, i) => ({ ...s, shop: `${at(SHOP, i)}${i > 3 ? ` ${i}` : ''}`, city: at(CITY, i), subtotal: 12345678 }));
    Object.assign(o.bom, { total: 98765432, budget: 300000, over_budget: 98465432, goods_listed: 86419754, goods_estimated: 12345678, shipping: 1200000, shipping_saved: 12345678, oldest_check: now() - TIMES[3] });
  }
  o.picks = Object.fromEntries(Object.entries(o.picks).map(([k, v], i) => [k, { listing: listing(v.listing, i), fit: fit(v.fit, i) }]));
  const ids = Object.keys(o.components);
  o.hunt = { ...HUNT, missing: ids.slice(0, 5), replaced: HUNT.replaced.map((x, i) => ({ ...x, component_id: ids[i] ?? x.component_id })) };
  o.attention = [{ kind: 'stale', component_id: 'c', text: `Ukuran berubah setelah gambar v12 dibuat: ${COMP[0]} dari 1234,56 × 1000,25 × 999,9 mm menjadi 1200 × 1000 × 999,9 mm. Buat ulang desain supaya casingnya pas.`, can_swap: false }, { kind: 'fit', component_id: ids[0] ?? 'd', text: `Semua ${COMP[0]} yang tercatat beda dari gambar. Cari lagi, atau pilih satu lalu samakan gambarnya.`, can_swap: true }, { kind: 'out', component_id: 'a', text: `${COMP[0]} habis di ${SHOP[0]} dan tidak ada toko cadangan.`, can_swap: true }, { kind: 'out', component_id: 'b', text: 'LED habis.', can_swap: false }, { kind: 'twin', component_id: 'e', slot: 'solar_jack', to: ids[0], text: `Belum ada barang yang sudah dipastikan sama dengan ${COMP[0]}. Untuk ${COMP[2]} sudah ada, dan fungsinya sama.`, can_swap: false }];
  o.substitutions = [{ at: now(), label: 'Penurun tegangan untuk mikrokontroler dan semua sensor', from: COMP[0], to: COMP[2], reason: 'Stok habis di toko', source: 'user' }];
  if (o.design) {
    const d = o.design;
    d.facts.size = [1234.4, 987.6, 455.2]; d.facts.mass_g = 12345.678; d.checks = d.checks.map(check); d.counts = { pass: 1, info: 1, warn: 4, fail: 5 }; d.ok = false;
    d.pieces = d.pieces.map((x, i) => ({ ...x, label: at(['Penurun tegangan untuk mikrokontroler dan semua sensor', 'Kaki', x.label], i) }));
    d.files = d.files.map((f, i) => ({ ...f, label: at(['Badan casing depan beserta dudukan kipas dan pegangan, siap cetak tanpa penyangga', 'STL', f.label], i), bytes: at([1500000000, 0, 1023], i) }));
    d.rounds = Array.from({ length: 8 }, (_, i) => ({ round: i + 1, changes: i ? ['Tinggi badan ditambah dari 214,7 mm menjadi 1.234,5 mm', 'Kaki depan diperpanjang supaya tidak mudah terguling'] : [], ok: false, failed: [{ title: 'Ada benda yang bertabrakan', detail: `${COMP[0]} menembus dinding badan sedalam 12,3 mm.` }] }));
    d.critique = { verdict: 'fail', summary: IDEA.slice(0, 300), issues: [] }; d.notes = [IDEA.slice(0, 240)]; d.unverified = Object.keys(o.components).map((k, i) => ({ component_id: k, name: at(COMP, i), source: 'typical_clone' }));
    d.wires = d.wires.map((w, i) => ({ ...w, from_label: at(['Penurun tegangan untuk mikrokontroler dan semua sensor', w.from_label], i), to_label: at([w.to_label, COMP[0]], i), length_mm: at([12345, 0, 85], i) }));
    d.guide.steps = d.guide.steps.map((s, i) => ({ ...s, title: at([`${s.title} lalu pastikan ujung kabel plus dan minus tidak saling bersentuhan`, 'Uji', s.title], i), minutes: at([1284, 0, 1], i), body: [...s.body, IDEA.slice(0, 400)], warn: [...s.warn, IDEA.slice(130, 330)], checks: [...s.checks, { point: COMP[2], expect: '1234,56 × 1000,25 × 999,9 mm' }] }));
    d.guide.safety = [...d.guide.safety, { title: 'Tip', detail: '-' }];
    d.sheets = d.sheets.map((x, i) => ({ ...x, title: at(['Rakitan terurai beserta daftar bagian dan nomor balon', 'Kaki'], i) }));
  }
  if (o.job.state === 'failed') o.job.error = `Rancangan belum lolos setelah 8 putaran. ${COMP[0]} menembus dinding badan. ${IDEA.slice(0, 200)}`;
  return o;
}

function empty(p: Project): Project {
  const o = clone(p);
  if (o.plan) { o.plan.slots = []; o.plan.notes = []; o.plan.validation.checks = []; o.plan.validation.counts = { pass: 0, info: 0, warn: 0, fail: 0 }; }
  if (o.bom) Object.assign(o.bom, { rows: [], stores: [], total: 0, goods_listed: 0, goods_estimated: 0, shipping: 0, shipping_saved: 0, oldest_check: null });
  if (o.design) { o.design.checks = []; o.design.pieces = []; o.design.files = []; o.design.rounds = []; o.design.unverified = []; o.design.wires = []; o.design.guide.safety = []; o.design.guide.tools = []; }
  o.questions = []; o.spec.functions = []; o.spec.sources = []; o.picks = {}; o.hunt = null;
  return o;
}
function single(p: Project): Project {
  const o = clone(p);
  if (o.plan) { o.plan.slots = o.plan.slots.slice(0, 1); o.plan.validation.checks = o.plan.validation.checks.slice(0, 1); o.plan.validation.counts = { pass: 1, info: 0, warn: 0, fail: 0 }; }
  if (o.bom) { const r = o.bom.rows.find((x) => x.listing); o.bom.rows = r ? [{ ...r, backups: r.backups.slice(0, 1) }] : o.bom.rows.slice(0, 1); o.bom.stores = o.bom.stores.slice(0, 1).map((s) => ({ ...s, items: r ? [r.component_id] : s.items })); }
  o.hunt = { ...HUNT, state: 'running', phase: 'search', text: 'Mencari di Tokopedia', done: 0, total: 1, finished: null, found: {}, missing: [], replaced: [], notes: [] };
  if (o.design) { o.design.checks = o.design.checks.slice(0, 1); o.design.pieces = o.design.pieces.slice(0, 1); o.design.files = o.design.files.slice(0, 1); o.design.guide.steps = o.design.guide.steps.slice(0, 1); o.design.guide.phases = o.design.guide.phases.slice(0, 1); o.design.sheets = o.design.sheets.slice(0, 1); }
  return o;
}
function many(p: Project): Project {
  const o = clone(p);
  if (o.bom) { const rows = o.bom.rows, stores = o.bom.stores; o.bom.rows = Array.from({ length: 120 }, (_, i) => ({ ...at(rows, i), component_id: i < rows.length ? rows[i].component_id : `${at(rows, i).component_id}~${i}` })); o.bom.stores = [...stores, ...Array.from({ length: 24 }, (_, i) => ({ ...at(stores, i), shop: `${at(stores, i).shop} ${i + 2}` }))]; }
  return o;
}

const rows = (list: ProjectRow[]): ProjectRow[] => Array.from({ length: Math.max(6, list.length) }, (_, i) => ({ ...at(list, i), id: at(list, i).id + (i >= list.length ? `?${i}` : ''), name: at(NAMES, i), idea: at([IDEA, 'Kipas', IDEA], i), cover: at([list[0]?.cover ?? null, null, '/files/tidak-ada.png'], i), total: at([12345678, null, 0], i), size: at([[1234.4, 987.6, 455.2], null, [1, 1, 1]], i), updated: now() - at([...TIMES, -3 * 86400], i) }));
function market(m: Market): Market {
  return { ...m, connected: true, old: true, version: '1.0.0', extension_dir: 'C:\\Users\\Bartholomew Fitzgerald\\Documents\\Proyek Inovasi Barang Fisik 2026\\proto-maker\\extension', review: 1284, markets: m.markets.map((x, i) => ({ ...x, listings: at([1284567, 1], i), stocked: at([1284, 0], i), last_checked: now() - at(TIMES, i) })),
    searchable: 1284, apify: { keys: 1284, ready: 257, cost: { search: 0.0246, detail: 0.015 } }, blocked: { apify: { reason: 'keys', at: now() - 60, text: HUNT.notes[0] }, shopee: { reason: 'login', at: now() - 40 * 86400, text: 'Shopee meminta login. Masuk di tab Chrome yang terbuka, selesaikan verifikasi kalau diminta, lalu tekan lanjutkan.' } },
    recent: ['queued', 'running', 'done', 'failed', 'blocked'].map((status, i) => ({ id: 9000 + i, kind: at(['search', 'shop', 'product'], i), marketplace: at(['tokopedia', 'shopee'], i), query: at(['modul charger tp4056 usb type c dengan proteksi baterai lithium 18650', 'elektronikmurahjakartabaratofficialstore|kipas dc 12v 120mm', 'https://www.tokopedia.com/sumberrejeki/panel-surya-6v-6wp-1730584920184'], i), component_id: null, status, found: at([null, null, 1284], i), error: status === 'failed' ? 'Halaman tidak memuat daftar produk dalam 45 detik. Periksa koneksi internet lalu ulangi dari halaman ini.' : null, created: now() - at(TIMES, i), finished: null, engine: at(['apify', 'chrome'] as const, i) })) };
}

/** Ubah jawaban server sesuai mode uji. */
export function bend(path: string, data: any): any {
  const m = mode();
  if (m === 'demo' || !data) return data;
  const u = path.split('?')[0];
  if (u === '/api/projects' && Array.isArray(data)) return m === 'kosong' ? [] : m === 'satu' ? data.slice(0, 1) : m === 'banyak' ? Array.from({ length: 1000 }, (_, i) => ({ ...at(data, i), id: `${at(data, i).id}?${i}`, name: `${at(data, i).name} ${i + 1}` })) : rows(data);
  if (/^\/api\/projects\/[^/]+/.test(u) && data.spec && data.approved) return { buruk: project, kosong: empty, satu: single, banyak: many }[m](data);
  if (/\/savings$/.test(u) && Array.isArray(data)) return m === 'buruk' ? [{ text: `Ganti ${COMP[0]} dengan ${COMP[2]}`, saves: 12345678, effect: IDEA.slice(0, 200), fixed: {}, cells: null }, { text: 'LED', saves: 1, effect: '', fixed: {}, cells: null }] : m === 'banyak' ? data : m === 'satu' ? data.slice(0, 1) : [];
  if (u === '/api/registry' && Array.isArray(data)) return m === 'kosong' ? [] : m === 'satu' ? data.slice(0, 1) : m === 'banyak' ? Array.from({ length: 1000 }, (_, i) => ({ ...at(data as RegistryRow[], i), id: `${at(data as RegistryRow[], i).id}~${i}` })) : (data as RegistryRow[]).map((c, i) => ({ ...component(c, i), mass_g: at([12345.678, 0.1], i), price: { idr: at([12345678, 0], i), basis: '' }, listings: at([1284, 1, 0], i) }));
  if (/^\/api\/registry\/[^/]+$/.test(u) && data.candidates) return m === 'buruk' ? { ...component(data, 0), candidates: data.candidates.map(listing) } : m === 'kosong' ? { ...data, candidates: [] } : m === 'satu' ? { ...data, candidates: data.candidates.slice(0, 1) } : data;
  if (u === '/api/market') return m === 'buruk' ? market(data) : m === 'kosong' ? { ...data, recent: [], review: 0, markets: data.markets.map((x: any) => ({ ...x, listings: 0, stocked: 0, last_checked: null })) } : data;
  if (u === '/api/settings') return { ...data, apify: { ...data.apify, keys: m === 'kosong' ? [] : m === 'satu' ? KEYS.slice(0, 1) : KEYS } };
  if (u === '/api/market/listings') return m === 'kosong' ? { total: 0, items: [] } : m === 'satu' ? { total: 1, items: data.items.slice(0, 1) } : m === 'buruk' ? { total: 1284567, items: data.items.map((x: any, i: number) => ({ ...x, ...listing(x, i), match: x.match && { ...x.match, name: at(COMP, i) } })) } : { total: 1284567, items: Array.from({ length: 300 }, (_, i) => ({ ...at(data.items as any[], i), id: i })) };
  if (u === '/api/market/review') return m === 'kosong' ? { total: 0, groups: [] } : m === 'satu' ? { total: 1, groups: data.groups.slice(0, 1).map((g: any) => ({ ...g, items: g.items.slice(0, 1) })) } : m === 'buruk' ? { total: 1284, groups: data.groups.map((g: any, i: number) => ({ component: component(g.component, i), items: g.items.map(listing) })) } : data;
  return data;
}

/** Tombol kecil di bawah layar, di luar rancangan yang diuji. */
export function toggle(): void {
  const bar = document.createElement('div');
  bar.id = 'uji';
  bar.style.cssText = 'position:fixed;left:50%;bottom:8px;transform:translateX(-50%);z-index:99;display:flex;gap:2px;padding:3px;border-radius:9px;background:#d9d9d9;font:12px/1 system-ui,sans-serif';
  for (const o of MODES) {
    const b = document.createElement('button');
    b.textContent = o.label; b.type = 'button';
    b.style.cssText = `padding:7px 10px;border:0;border-radius:7px;cursor:pointer;color:#222;background:${o.value === mode() ? '#fff' : 'transparent'}`;
    b.onclick = () => { sessionStorage.setItem('uji', o.value); const u = new URL(location.href); u.searchParams.set('data', o.value); location.href = u.href; };
    bar.append(b);
  }
  document.body.append(bar);
}
