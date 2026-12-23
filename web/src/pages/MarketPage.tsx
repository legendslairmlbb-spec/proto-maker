import { ExternalLink, Search } from 'lucide-react';
import { useEffect, useState } from 'react';
import { ago, api, num, rupiah, sold, span, stamp, usd, useLoad, usePoll } from '../lib';
import { Link } from '../router';
import type { Component, Listing, Market, Meta } from '../types';
import { Bone, Btn, Copy, Drawer, Empty, Fault, Mark, Pill, Segmented, useAction } from '../ui';

type Item = { id: number; marketplace_name: string; title: string; shop: string | null; city: string | null; price: number; stock: number | null; rating: number | null; sold: number | null; buy_url: string; last_checked: number; match: null | { component_id: string; name: string; confidence: number; status: string; method: string; reasons: string[]; issues: string[] } };
type Review = { total: number; groups: { component: Component; items: Listing[] }[] };
const KIND: Record<string, string> = { search: 'Cari', shop: 'Cari di toko', product: 'Cek stok' };
const STATE: Record<string, string> = { queued: 'Antre', running: 'Dibaca', done: 'Selesai', failed: 'Gagal', blocked: 'Tertahan' };

export function MarketPage({ meta }: { meta: Meta }) {
  const m = useLoad<Market>('/api/market');
  const [tab, setTab] = useState<'review' | 'listing' | 'queue'>('review');
  const [ask, setAsk] = useState(false);
  const { busy, run } = useAction();
  useEffect(() => { document.title = 'Toko, Proto Maker'; }, []);
  const active = !!m.data && m.data.queued + m.data.running > 0;
  usePoll(m.reload, active ? 3000 : 8000, true);
  const wake = () => window.postMessage('proto-maker:kerja', location.origin);
  const d = m.data;
  const name = (id: string) => meta.labels.markets[id] ?? id;
  const reader = !!d && (d.connected || d.apify.keys > 0);
  const paid = !!d && d.apify.ready > 0;
  const all = async () => { const r = await run('all', () => api<{ queued: number; cached: number }>('/api/market/check', 'POST', {})); if (r) { setAsk(false); setTab('queue'); wake(); void m.reload(); } };
  return (
    <div className="canvas">
      <div className="title-row"><div><h1>Toko</h1><p className="sub">{d ? `Harga, stok, ukuran, dan foto barang dibaca dari sini. ${active ? `${d.queued + d.running} pencarian antre.` : 'Tidak ada antrean.'}` : 'Memuat status.'}</p></div>
        {reader && <div className="actions"><Btn kind="primary" disabled={active} onClick={() => setAsk(true)}>Perbarui semua komponen</Btn></div>}</div>
      {m.error && <Fault text={m.error} retry={m.reload} />}
      {d && Object.entries(d.blocked).map(([id, b]) => <div key={id} className="notice" role="status"><p><b>{id === 'apify' ? 'Apify' : name(id)} berhenti {ago(b.at)}.</b> {b.text}</p><Btn small busy={busy === id} onClick={async () => { await run(id, () => api(`/api/market/resume/${id}`, 'POST')); wake(); void m.reload(); }}>Sudah, lanjutkan</Btn></div>)}
      {!d && !m.error && <Bone h={120} />}
      {d && (
        <div className="stack">
          <div className="grid">
            <section className="panel span-5" aria-labelledby="apify"><header><h2 id="apify">Apify</h2><Pill tone={!d.apify.keys ? 'neutral' : paid ? 'pos' : 'neg'}>{!d.apify.keys ? 'Belum diisi' : `${num(d.apify.ready, 0)} dari ${num(d.apify.keys, 0)} key siap`}</Pill></header>
              <p className="sub">{d.apify.keys ? `Membaca semua toko tanpa membuka Chrome. Sekitar ${usd(d.apify.cost.search)} per barang yang dicari di ${name(d.lineup[0])}.` : 'Membaca Shopee dan Tokopedia tanpa membuka Chrome, dan satu-satunya cara mencari di toko lain.'}</p>
              <div className="actions"><Link to="/pengaturan#apify" className="btn">{d.apify.keys ? 'Atur key' : 'Isi key'}</Link></div></section>
            <section className="panel span-7" aria-labelledby="pasang"><header><h2 id="pasang">Pembaca di Chrome</h2><Pill tone={d.old ? 'warn' : d.connected ? 'pos' : 'neutral'}>{d.old ? 'Perlu dimuat ulang' : d.connected ? `Aktif, versi ${d.version || '-'}` : 'Belum aktif'}</Pill></header>
              <p className="sub">Gratis, membaca Shopee dan Tokopedia dari Chrome Anda. {d.apify.keys ? 'Dipakai untuk pembaruan harga otomatis, dan saat semua key Apify habis.' : 'Halaman dibuka satu per satu dengan jeda.'}</p>
              {d.old && <p className="hint">Ekstensi di Chrome masih versi lama dan belum membaca foto produk. Buka <span className="mono">chrome://extensions</span>, lalu tekan ikon muat ulang di kartu Proto Maker. <Copy text="chrome://extensions" label="Salin alamat" /></p>}
              {!d.connected && <details><summary>Cara memasang ekstensinya</summary>
                <ol className="setup">
                  <li>Buka <span className="mono">chrome://extensions</span> di Chrome. <Copy text="chrome://extensions" label="Salin alamat" /></li>
                  <li>Nyalakan <b>Mode pengembang</b> di pojok kanan atas.</li>
                  <li>Pilih <b>Muat yang belum dikemas</b>, lalu pilih folder ini:<div className="path"><span className="mono">{d.extension_dir}</span><Copy text={d.extension_dir} /></div></li>
                  <li>Halaman ini akan menandai pembacanya sebagai aktif dalam satu menit.</li>
                </ol>
                <p className="hint">Ekstensi hanya membuka halaman pencarian dan produk. Ia tidak mengisi login, tidak melewati captcha, dan hanya mengirim data ke komputer ini.</p></details>}</section>
          </div>
          <section className="panel" aria-labelledby="urutan"><header><h2 id="urutan">Urutan pencarian</h2><p className="meta">Toko berikutnya dibuka hanya kalau barangnya belum ketemu</p></header>
            <div className="table-wrap"><table className="fold shops">
              <thead><tr><th className="n">Urutan</th><th>Toko</th><th className="n">Listing tersimpan</th><th className="n">Stok pasti</th><th className="n">Terakhir dibaca</th></tr></thead>
              <tbody>{d.markets.map((x) => { const n = d.lineup.indexOf(x.id); return <tr key={x.id} className={n < 0 ? 'off' : ''}><td className="n" data-l="Urutan">{n < 0 ? '-' : n + 1}</td><td className="id"><b>{x.name}</b>{n < 0 ? <small className="sub">Tidak dicari sekarang</small> : x.id === 'shopee' && !d.apify.keys ? <small className="sub">Di Chrome, butuh login Shopee lebih dulu</small> : null}</td>
                <td className="n" data-l="Listing">{num(x.listings, 0)}</td><td className="n" data-l="Stok pasti">{num(x.stocked, 0)}</td><td className="n" data-l="Terakhir">{x.last_checked ? stamp(x.last_checked) : 'belum pernah'}</td></tr>; })}</tbody></table></div>
            {!d.apify.keys && <p className="hint after">Toko selain Shopee dan Tokopedia ikut dicari setelah key Apify diisi.</p>}
          </section>
        </div>
      )}
      <Segmented label="Tampilan" value={tab} options={[{ value: 'review', label: d?.review ? `Perlu dicek (${num(d.review, 0)})` : 'Perlu dicek' }, { value: 'listing', label: 'Semua listing' }, { value: 'queue', label: 'Antrean' }]} onChange={setTab} />
      {tab === 'review' && <ReviewList llm={meta.llm.enabled} changed={m.reload} />}
      {tab === 'listing' && <Listings />}
      {tab === 'queue' && d && (d.recent.length ? (
        <div className="stack"><div className="table-wrap"><table className="fold"><thead><tr><th>Tugas</th><th>Toko</th><th>Lewat</th><th>Status</th><th className="n">Dibaca</th><th className="n">Waktu</th></tr></thead>
          <tbody>{d.recent.map((j) => <tr key={j.id}><td className="id"><span className="truncate">{KIND[j.kind]}: {j.kind === 'product' ? j.query.split('/').pop() : j.query.replace('|', ', ')}</span></td><td data-l="Toko">{name(j.marketplace)}</td><td data-l="Lewat">{j.engine === 'apify' ? 'Apify' : 'Chrome'}</td><td data-l="Status">{j.status === 'failed' ? <span className="neg-ink">{STATE[j.status]}. {j.error}</span> : STATE[j.status]}</td><td className="n" data-l="Dibaca">{j.found ?? '-'}</td><td className="n" data-l="Waktu">{ago(j.finished ?? j.created)}</td></tr>)}</tbody></table></div>
          {active && <div className="actions"><Btn onClick={async () => { await run('stop', () => api('/api/market/cancel', 'POST'), 'Antrean dikosongkan'); void m.reload(); }}>Kosongkan antrean</Btn></div>}</div>
      ) : <Empty>Belum ada pencarian dalam enam jam terakhir.</Empty>)}
      <Drawer center open={ask} onClose={() => setAsk(false)} title="Perbarui semua komponen?">
        {d && <p className="sub">{num(d.searchable, 0)} komponen di registry dicari satu per satu. {paid ? `Itu bisa memakai sekitar ${usd(d.searchable * d.apify.cost.search)} kredit Apify, lebih kalau barangnya harus dicari di toko berikutnya.` : `Lewat Chrome butuh sekitar ${span((d.searchable * (d.settings.delay_s + 4)) / 60)}.`} Untuk satu proyek saja, lebih hemat pakai tombol cari di halaman proyeknya.</p>}
        <div className="actions end"><Btn onClick={() => setAsk(false)}>Batal</Btn><Btn kind="primary" busy={busy === 'all'} onClick={all}>Cari semuanya</Btn></div>
      </Drawer>
    </div>
  );
}

function ReviewList({ llm, changed }: { llm: boolean; changed: () => void }) {
  const { data, error, reload, setData } = useLoad<Review>('/api/market/review');
  const { busy, run } = useAction();
  const decide = async (cid: string, id: number, accept: boolean) => {
    const ok = await run(`${cid}-${id}`, () => api('/api/market/decide', 'POST', { listing_id: id, component_id: cid, accept }));
    if (ok) { setData((o) => (o ? { total: o.total - 1, groups: o.groups.map((g) => (g.component.id === cid ? { ...g, items: g.items.filter((x) => x.id !== id) } : g)).filter((g) => g.items.length) } : o)); changed(); }
  };
  if (error) return <Fault text={error} retry={reload} />;
  if (!data) return <div className="stack"><Bone h={60} /><Bone h={60} /></div>;
  if (!data.groups.length) return <Empty>Tidak ada pasangan yang perlu dicek.</Empty>;
  return (
    <div className="stack">{data.groups.map((g) => (
      <section key={g.component.id} className="panel review"><header><div><h2>{g.component.name}</h2><p className="meta">Apakah listing di bawah ini memang barang tersebut?</p></div>
        {llm && <Btn small busy={busy === `ai-${g.component.id}`} onClick={async () => { const r = await run(`ai-${g.component.id}`, () => api<{ accept: number; reject: number; unsure: number }>(`/api/market/ai-review/${g.component.id}`, 'POST')); if (r) { void reload(); changed(); } }}>Periksa dengan LLM</Btn>}</header>
        <ul className="offers">{g.items.map((l) => <li key={l.id}><div className="offer"><a href={l.buy_url} target="_blank" rel="noreferrer noopener">{l.title}{'\u00a0'}<ExternalLink size={12} aria-label="buka di tab baru" /></a><p className="muted">{[l.shop, l.marketplace_name, rupiah(l.price)].filter(Boolean).join(', ')}</p>{!!l.issues?.length && <p className="why"><Mark s="warn" />{l.issues.join('; ')}</p>}</div>
          <div className="offer-side row"><Btn small busy={busy === `${g.component.id}-${l.id}`} onClick={() => decide(g.component.id, l.id, true)}>Cocok</Btn><Btn small kind="ghost" disabled={busy === `${g.component.id}-${l.id}`} onClick={() => decide(g.component.id, l.id, false)}>Bukan</Btn></div></li>)}</ul></section>
    ))}{data.total > data.groups.reduce((a, g) => a + g.items.length, 0) && <p className="hint">Menampilkan sebagian dari {data.total} pasangan. Sisanya muncul setelah yang ini dijawab.</p>}</div>
  );
}

function Listings() {
  const [q, setQ] = useState('');
  const [find, setFind] = useState('');
  const [status, setStatus] = useState<'' | 'accept' | 'none'>('');
  const [n, setN] = useState(40);
  useEffect(() => { const t = setTimeout(() => { setFind(q); setN(40); }, 220); return () => clearTimeout(t); }, [q]);
  const { data, error, reload } = useLoad<{ total: number; items: Item[] }>(`/api/market/listings?limit=${n}&q=${encodeURIComponent(find)}&status=${status}`);
  return (
    <div className="stack">
      <div className="filters"><label className="search"><Search size={14} aria-hidden="true" /><span className="sr">Cari listing</span><input className="input" type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Cari judul atau nama toko" /></label>
        <Segmented label="Kecocokan" value={status} options={[{ value: '', label: 'Semua' }, { value: 'accept', label: 'Cocok' }, { value: 'none', label: 'Tidak cocok' }]} onChange={(v) => { setStatus(v); setN(40); }} />{data && <span className="stamp num">{num(data.total, 0)} listing</span>}</div>
      {error && <Fault text={error} retry={reload} />}
      {!data && !error && <><Bone h={44} /><Bone h={44} /><Bone h={44} /></>}
      {data && !data.items.length && <Empty>Tidak ada listing yang cocok dengan pencarian ini.</Empty>}
      {!!data?.items.length && <div className="table-wrap"><table className="fold"><thead><tr><th>Judul listing</th><th>Dikenali sebagai</th><th className="n">Yakin</th><th className="n">Stok</th><th className="n">Harga</th><th className="n">Dicek</th></tr></thead>
        <tbody>{data.items.map((x) => <tr key={x.id}><td className="id"><a className="listing" href={x.buy_url} target="_blank" rel="noreferrer noopener">{x.title}</a><small className="sub">{[x.shop, x.city, sold(x.sold)].filter(Boolean).join(', ')}</small></td>
          <td data-l="Dikenali">{x.match ? <>{x.match.name}{x.match.status === 'review' && <> <Pill tone="warn">Judul belum jelas</Pill></>}</> : <span className="muted">Bukan komponen di registry</span>}</td><td className="n" data-l="Yakin">{x.match ? `${num(x.match.confidence * 100, 0)}%` : '-'}</td><td className="n" data-l="Stok">{x.stock ?? '-'}</td><td className="n" data-l="Harga">{rupiah(x.price)}</td><td className="n" data-l="Dicek">{ago(x.last_checked)}</td></tr>)}</tbody></table></div>}
      {data && data.items.length < data.total && <div className="actions"><Btn onClick={() => setN(Math.min(300, n + 60))} disabled={n >= 300}>Muat lebih banyak</Btn><span className="stamp num">1 sampai {data.items.length} dari {num(data.total, 0)}</span></div>}
    </div>
  );
}
