import { ExternalLink } from 'lucide-react';
import { useState } from 'react';
import { ago, api, num, rupiah, stamp, useLoad, usePoll } from '../lib';
import type { StageProps } from '../pages/Project';
import type { BomRow, Component, Market, Project } from '../types';
import { Btn, Copy, DimLine, Empty, Pic } from '../ui';
import { FitPill, HuntPanel, ItemDrawer, Notices, Owned, type Look } from './Fit';

function Row({ r, p, look, own }: { r: BomRow; p: Project; look: (at: Look) => void; own: (r: BomRow, v: boolean) => Promise<unknown> }) {
  const [want, setWant] = useState<boolean | null>(null);          // centang langsung terlihat, hitungannya menyusul dari server
  const c: Component | undefined = p.components[r.component_id];
  const l = r.listing;
  const casing = !!c?.measures.length;
  return (
    <li className={`buy ${r.owned ? 'owned' : ''}`}>
      <Pic src={c?.image} size={40} />
      <div className="buy-main">
        <b>{r.name}</b>
        {l ? <a className="listing" href={l.buy_url} target="_blank" rel="noreferrer noopener">{l.title}{'\u00a0'}<ExternalLink size={12} aria-label="buka di tab baru" /></a> : <p className="muted">{r.owned ? 'Sudah punya' : r.uses.length ? `Untuk ${r.uses.join(', ')}` : 'Belum ada listing yang cocok'}</p>}
        <p className={`small ${l?.stock === 0 ? 'neg-ink' : 'muted'}`}>{l ? [l.stock === null ? 'Stok belum pasti' : l.stock ? `Stok ${num(l.stock, 0)}` : 'Stok habis', l.variant ? `pilih varian ${l.variant}` : null, `harga dicek ${ago(l.last_checked)}`, r.backups.length ? `${r.backups.length} toko cadangan` : 'belum ada cadangan'].filter(Boolean).join(', ') : !r.owned ? 'Harga perkiraan' : ''}</p>
        {r.owned ? casing && <p className="fitline"><Owned c={c!} /><button type="button" className="link" aria-label={`Isi ukuran ${r.short}`} onClick={() => look({ id: r.component_id })}>Isi ukuran</button></p>
          : r.fit && <><p className="fitline"><FitPill fit={r.fit} /><button type="button" className="link" aria-label={`Bandingkan ${r.short}`} onClick={() => look({ id: r.component_id })}>Bandingkan</button></p>{r.fit.state === 'diff' && <p className="small neg-ink">{r.fit.text}</p>}</>}
      </div>
      <div className="buy-cost num"><b>{r.owned ? '-' : rupiah(r.cost)}</b>{l && (r.packs ?? 1) > 1 && <small>{rupiah(l.price)} per {l.pack > 1 ? 'paket' : 'buah'}</small>}</div>
      <div className="buy-foot">
        <div className="buy-qty num"><b>{r.packs && l && l.pack > 1 ? `${r.packs} paket` : r.qty_text}</b><small>{r.packs && l && l.pack > 1 ? `butuh ${r.qty_text}` : ''}</small></div>
        <div className="buy-act">
          {!r.owned && r.candidates > 0 && <button type="button" className="link" aria-label={`Ganti barang ${r.short}`} onClick={() => look({ id: r.component_id, list: true })}>Ganti</button>}
          <label className="mini"><input type="checkbox" checked={want ?? r.owned} onChange={(e) => { setWant(e.target.checked); void own(r, e.target.checked).finally(() => setWant(null)); }} />Punya</label>
        </div>
      </div>
    </li>
  );
}

export function Shopping(stage: StageProps) {
  const { p, set, run, busy, open } = stage;
  const b = p.bom!;
  const [at, setAt] = useState<Look>(null);
  const change = (body: object, msg?: string) => run('shop', () => api<Project>(`/api/projects/${p.id}/shopping`, 'POST', body), msg).then((n) => { if (n) set(n); return n; });
  const own = (r: BomRow, v: boolean) => change({ component_id: r.component_id, owned: v });
  const by = new Map(b.rows.map((r) => [r.component_id, r]));
  const loose = b.rows.filter((r) => !r.listing);
  const links = b.rows.filter((r) => r.listing).map((r) => `${r.name}: ${r.listing!.buy_url}`).join('\n');

  return (
    <div className="stack">
      <Notices {...stage} look={setAt} />
      <div className="grid top">
        <div className="span-8 stack">
          {!!b.rows.length && <section className="panel" aria-labelledby="daftar-beli">
            <header><h2 id="daftar-beli">Daftar beli</h2><p className="meta">{b.stores.length} toko, {b.rows.length} jenis barang</p></header>
            {b.stores.map((s) => (
              <div key={s.marketplace + s.shop} className="store">
                <div className="store-head"><h3>{s.shop}</h3><p className="meta">{[s.marketplace_name, s.city].filter(Boolean).join(', ')}</p>{s.items.length > 1 && <p className="num strong">{rupiah(s.subtotal)}</p>}</div>
                <ul className="buys">{s.items.map((cid) => by.get(cid)).filter((r): r is BomRow => !!r).map((r) => <Row key={r.component_id} r={r} p={p} look={setAt} own={own} />)}</ul>
              </div>
            ))}
            {!!loose.length && (
              <div className="store">
                <div className="store-head"><h3>Tanpa listing toko</h3><p className="meta">Sering sudah ada di bengkel, atau belum ketemu listing yang pasti cocok</p><p className="num strong">{rupiah(loose.reduce((a, r) => a + r.cost, 0))}</p></div>
                <ul className="buys">{loose.map((r) => <Row key={r.component_id} r={r} p={p} look={setAt} own={own} />)}</ul>
              </div>
            )}
          </section>}
          {!b.rows.length && <Empty>Daftar belanja kosong.</Empty>}
        </div>
        <aside className="span-4 stack sticky">
          <section className="panel" aria-labelledby="total">
            <h2 id="total">Total belanja</h2>
            <p className="big num">{rupiah(b.total)}</p>
            {b.budget && <DimLine value={b.total} limit={b.budget} label={b.over_budget ? `Lebih ${rupiah(b.over_budget)}` : `Sisa ${rupiah(b.budget - b.total)}`} limitLabel={`Anggaran ${rupiah(b.budget)}`} />}
            <dl className="facts">
              <div><dt>Barang dari toko</dt><dd className="num">{rupiah(b.goods_listed)}</dd></div>
              <div><dt>Bahan, harga perkiraan</dt><dd className="num">{rupiah(b.goods_estimated)}</dd></div>
              <div><dt>Ongkir, {b.stores.length} toko × {rupiah(b.shipping_each)}</dt><dd className="num">{rupiah(b.shipping)}</dd></div>
            </dl>
            {b.shipping_saved > 0 && <p className="hint">Menggabungkan toko menghemat {rupiah(b.shipping_saved)} dibanding membeli tiap barang di toko termurahnya.</p>}
            <div className="actions col"><Btn kind="primary" onClick={() => open('rakit')}>Buka panduan rakit</Btn>
              <div className="pair"><a className="btn" href={`${p.files_base}belanja.csv?download=true`} download>Unduh CSV</a><Copy text={links} label="Salin semua tautan" /></div></div>
          </section>
          <HuntPanel {...stage} title="Harga, stok, dan kecocokan" lead={b.oldest_check ? `Harga paling lama dicek ${stamp(b.oldest_check)}.` : 'Belum ada harga dari toko.'} />
          <Together p={p} set={set} run={run} busy={busy} />
        </aside>
      </div>
      <ItemDrawer {...stage} at={at} close={() => setAt(null)} />
    </div>
  );
}

/** Mencari di dalam toko tertentu hanya bisa lewat Chrome, jadi tawarannya muncul kalau ekstensinya tersambung. */
function Together({ p, set, run, busy }: Pick<StageProps, 'p' | 'set' | 'run' | 'busy'>) {
  const market = useLoad<Market>('/api/market');
  const m = market.data;
  const left = m ? m.recent.filter((j) => j.kind === 'shop' && ['queued', 'running'].includes(j.status)).length : 0;
  usePoll(async () => {
    const n = await api<Market>('/api/market').catch(() => null);
    if (!n) return;
    market.setData(n);
    if (!n.recent.some((j) => j.kind === 'shop' && ['queued', 'running'].includes(j.status))) { const q = await api<Project>(`/api/projects/${p.id}`).catch(() => null); if (q) set(q); }
  }, 5000, left > 0);
  if (!m?.connected || (p.bom?.stores.length ?? 0) < 2) return null;
  return (
    <section className="panel" aria-labelledby="gabung"><h2 id="gabung">Hemat ongkir</h2><p className="sub">Cari sisa barang di toko yang sudah dipilih, supaya paketnya lebih sedikit.</p>
      <div className="actions"><Btn busy={busy === 'shops'} disabled={left > 0} onClick={async () => { const r = await run('shops', () => api(`/api/projects/${p.id}/check-shops`, 'POST')); if (r) { window.postMessage('proto-maker:kerja', location.origin); void market.reload(); } }}>{left ? `${left} halaman antre` : 'Cari di toko yang sama'}</Btn></div></section>
  );
}
