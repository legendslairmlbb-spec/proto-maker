import { ExternalLink } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { ago, api, few, list as join, num, rupiah, sold, spec, stamp, useLoad, usePoll, usd } from '../lib';
import type { StageProps } from '../pages/Project';
import { Link } from '../router';
import type { Component, Fit, Hunt, Listing, Market, Measure, Project } from '../types';
import { Bone, Btn, DimLine, Drawer, Empty, Fault, Field, NumberInput, Pic, Pill } from '../ui';

const TONE = { ok: 'pos', diff: 'neg', todo: 'warn' } as const;
const WORD = { ok: 'Sama dengan gambar', diff: 'Beda dari gambar', todo: 'Belum pasti sama' };
export const FitPill = ({ fit }: { fit: Fit }) => <Pill tone={TONE[fit.state]}>{WORD[fit.state]}</Pill>;
const dot = (t: string) => t.replace(/[.\s]*$/, '.');
/** Alasan statusnya. Untuk yang sama, label hijaunya sudah cukup kecuali kepastiannya datang dari pengguna. */
export const reason = (f: Fit) => (f.state === 'ok' && f.shape.by !== 'user' ? '' : f.text);
/** Barang yang dibuka di laci. `list` langsung ke daftar pilihannya. */
export type Look = { id: string; list?: boolean } | null;

/* ------------------------------------------------------------ hal yang perlu keputusan */
export function Notices({ p, set, run, busy, open, look }: StageProps & { look: (at: Look) => void }) {
  if (p.job.state === 'running') return null;
  const post = async (key: string, path: string, body: object | undefined, done?: string) => { const n = await run(key, () => api<Project>(`/api/projects/${p.id}/${path}`, 'POST', body), done); if (n) set(n); return n; };
  return (
    <>{p.attention.map((a) => (
      <div key={a.kind + a.component_id + (a.slot ?? '')} className="notice" role="status"><p>{a.text}</p>
        {a.kind === 'stale' && !!p.approved.components && <Btn small busy={busy === 'redo'} onClick={async () => { if (await post('redo', 'design', { request: '' })) open('desain'); }}>Buat ulang desain</Btn>}
        {a.kind === 'fit' && <Btn small onClick={() => look({ id: a.component_id, list: true })}>Lihat pilihan</Btn>}
        {a.kind === 'twin' && <Btn small busy={busy === `twin-${a.slot}`} onClick={() => post(`twin-${a.slot}`, 'component', { slot: a.slot, component_id: a.to }, 'Komponen diganti, rangkaian dihitung ulang')}>Ganti ke {p.components[a.to ?? '']?.name.split(',')[0] ?? 'penggantinya'}</Btn>}
        {a.kind !== 'stale' && a.can_swap && <Btn small busy={busy === `sub-${a.component_id}`} onClick={() => post(`sub-${a.component_id}`, `substitute/${a.component_id}`, undefined, 'Pengganti dipasang, rangkaian dihitung ulang')}>Pakai komponen pengganti</Btn>}</div>
    ))}</>
  );
}

/* ------------------------------------------------------------ mencari lalu mencocokkan */
export function HuntPanel({ p, meta, set, run, busy, title, lead }: StageProps & { title: string; lead?: string }) {
  const market = useLoad<Market>('/api/market');
  const [h, setH] = useState<Hunt | null>(p.hunt);
  useEffect(() => setH(p.hunt), [p.hunt]);
  const on = h?.state === 'running';
  usePoll(async () => {
    const n = await api<Hunt | null>(`/api/projects/${p.id}/check`).catch(() => undefined);
    if (n === undefined) return;                                        // server sedang sibuk; dicoba lagi di putaran berikutnya
    if (n?.state === 'running') { setH(n); return; }
    const q = await api<Project>(`/api/projects/${p.id}`).catch(() => null);
    if (q) set(q); else setH(n);
    void market.reload();
  }, 1200, on);
  const m = market.data;
  const name = (id: string) => meta.labels.markets[id] ?? id;
  const wake = () => window.postMessage('proto-maker:kerja', location.origin);
  const ids = p.design ? (p.bom?.rows ?? []).filter((r) => !r.component_id.startsWith('filament')).map((r) => r.component_id) : [...new Set((p.plan?.slots ?? []).map((s) => s.component_id))];
  const casing = ids.filter((c) => p.components[c]?.measures.length);
  const state = (c: string) => p.picks[c]?.fit?.state;
  const same = casing.filter((c) => state(c) === 'ok').length, diff = casing.filter((c) => state(c) === 'diff').length;
  const reader = !!m && (m.connected || m.apify.keys > 0);
  const start = async (force: boolean) => {
    const n = await run('hunt', () => api<Hunt>(`/api/projects/${p.id}/check`, 'POST', { force }));
    if (n) { setH(n); wake(); }
  };
  return (
    <section className="panel" aria-labelledby="cari-toko">
      <h2 id="cari-toko">{title}</h2>
      {on ? (
        <>
          <p className="sub" role="status">{h.text || 'Menyiapkan pencarian'}</p>
          <DimLine value={h.done} limit={h.total || null} label={h.total ? `${h.done} selesai` : 'Mulai'} limitLabel={`${h.total} barang`} />
          <div className="actions"><Btn busy={busy === 'halt'} onClick={() => run('halt', () => api(`/api/projects/${p.id}/check/stop`, 'POST'))}>Hentikan</Btn></div>
        </>
      ) : (
        <>
          {lead && <p className="sub">{lead}</p>}
          {!!casing.length && <p>{same} dari {casing.length} barang yang menentukan ukuran casing sudah pasti sama dengan gambar{diff ? `, ${diff} beda` : ''}.</p>}
          {h && <Summary h={h} p={p} name={name} />}
          {m && Object.entries(m.blocked).map(([id, x]) => (
            <div key={id} className="notice" role="status"><p><b>{id === 'apify' ? 'Apify' : name(id)}.</b> {x.text}</p><Btn small busy={busy === `res-${id}`} onClick={async () => { await run(`res-${id}`, () => api(`/api/market/resume/${id}`, 'POST')); wake(); void market.reload(); }}>Lanjutkan</Btn></div>
          ))}
          {m && !reader ? <p className="hint">Belum ada yang bisa membaca toko. Isi key Apify di <Link to="/pengaturan#apify">Pengaturan</Link>, atau pasang ekstensi Chrome di halaman <Link to="/toko">Toko</Link>.</p>
            : m && !h && <p className="hint">Urutannya {join(m.lineup.map(name))}. Toko berikutnya dibuka hanya kalau barangnya belum ketemu.</p>}
          <div className="actions col"><Btn busy={busy === 'hunt'} disabled={!reader || !ids.length} onClick={() => start(false)}>{h ? 'Cari dan cocokkan lagi' : 'Cari dan cocokkan barang'}</Btn>
            {m && m.apify.ready > 0 && !!ids.length && <p className="hint">Sekitar {usd(ids.length * m.apify.cost.search + casing.length * m.apify.cost.detail)} kredit Apify kalau semua dibaca baru. Hasil di bawah {num(m.settings.cache_hours, 0)} jam dipakai lagi.</p>}
            {h?.state === 'done' && reader && <button type="button" className="link" disabled={busy === 'hunt'} onClick={() => start(true)}>Baca ulang semuanya</button>}</div>
        </>
      )}
    </section>
  );
}

function Summary({ h, p, name }: { h: Hunt; p: Project; name: (id: string) => string }) {
  const short = (id: string) => p.components[id]?.short ?? id;
  const found = Object.entries(h.found);
  return (
    <div className="result">
      <p>{h.state === 'failed' ? <span className="neg-ink">Pencarian gagal {ago(h.finished)}. {h.text}</span> : h.state === 'stopped' ? 'Pencarian terakhir dihentikan sebelum selesai.' : <>Dicari {ago(h.finished)}{found.length ? `, ketemu ${join(found.map(([k, n]) => `${num(n, 0)} di ${name(k)}`))}` : ''}.</>}</p>
      {!!h.missing.length && <p className="warn-ink">Belum ketemu: {few(h.missing.map(short), 6)}.</p>}
      {!!(h.replaced.length + h.notes.length) && <ul className="notes">
        {h.replaced.map((x, i) => <li key={i}><b>{short(x.component_id)} diganti.</b> {dot(x.why)}</li>)}
        {h.notes.map((n) => <li key={n}>{n}</li>)}</ul>}
    </div>
  );
}

/* ------------------------------------------------------------ tabel kecocokan di tahap gambar */
const FROM = (c: Component) => (c.dims_source === 'measured' ? 'Hasil ukur Anda' : c.dims_source === 'listing' ? 'Mengikuti ukuran penjual' : c.trusted ? 'Datasheet atau ukuran standar' : 'Ukuran umum modul ini');

export function FitTable({ p, look }: { p: Project; look: (at: Look) => void }) {
  const rows = (p.bom?.rows ?? []).filter((r) => p.components[r.component_id]?.measures.length);
  if (!rows.length) return null;
  const sure = rows.filter((r) => (r.owned ? p.components[r.component_id].dims_source === 'measured' : r.fit?.state === 'ok')).length;
  const bad = rows.filter((r) => !r.owned && r.fit?.state === 'diff').length;
  return (
    <section className="panel" aria-labelledby="cocok">
      <header><h2 id="cocok">Barang di toko dibanding gambar</h2><p className="meta">{sure} dari {rows.length} sudah pasti sama{bad ? `, ${bad} beda` : ''}</p></header>
      <div className="table-wrap"><table className="fold fits">
        <thead><tr><th>Komponen</th><th className="n">Di gambar (mm)</th><th>Barang terpilih</th><th>Kecocokan</th><th><span className="sr">Tindakan</span></th></tr></thead>
        <tbody>{rows.map((r) => {
          const c = p.components[r.component_id];
          const l = r.owned ? null : r.listing;
          const word = l ? 'Bandingkan' : r.owned ? 'Isi ukuran' : r.candidates ? 'Lihat pilihan' : null;
          return (
            <tr key={r.component_id}><td className="id"><div className="with-media"><Pic src={c.image} size={36} /><span><b>{c.short}</b><small className="sub">{FROM(c)}</small></span></div></td>
              <td className="n mono" data-l="Di gambar">{spec(c.measures)}</td>
              <td>{l ? <span><a className="listing clamp" href={l.buy_url} target="_blank" rel="noreferrer noopener">{l.title}</a><small className="sub">{[l.shop, l.marketplace_name].filter(Boolean).join(', ')}</small></span> : <span className="muted">{r.owned ? 'Sudah punya' : 'Belum ketemu'}</span>}</td>
              <td>{r.owned ? <Owned c={c} /> : r.fit ? <span><FitPill fit={r.fit} />{reason(r.fit) && <small className="sub">{reason(r.fit)}</small>}</span> : <span className="muted">-</span>}</td>
              <td className="n act">{word && <button type="button" className="link" aria-label={`${word} ${c.short}`} onClick={() => look({ id: r.component_id })}>{word}</button>}</td></tr>
          );
        })}</tbody></table></div>
    </section>
  );
}
/** Barang milik sendiri tidak bisa dicocokkan dengan toko; kepastiannya datang dari mengukurnya. */
export const Owned = ({ c }: { c: Component }) => (c.dims_source === 'measured' ? <Pill tone="pos">Sudah diukur</Pill> : <Pill tone="warn">Belum diukur</Pill>);

/* ------------------------------------------------------------ laci: gambar dan foto berdampingan, atau semua pilihan */
export function ItemDrawer({ at, close, ...s }: StageProps & { at: Look; close: () => void }) {
  const c = at ? s.p.components[at.id] : undefined;
  return <Drawer open={!!at} onClose={close} wide title={c?.name ?? 'Barang'}>{at && c && <Item key={at.id} c={c} close={close} start={at.list ? null : s.p.picks[at.id]?.listing.id ?? null} {...s} />}</Drawer>;
}

type Act = 'look' | 'same' | 'diff' | 'clear' | 'adopt';
function Item({ c, start, close, ...s }: StageProps & { c: Component; start: number | null; close: () => void }) {
  const { p, set, run, busy, meta } = s;
  const { data, error, reload } = useLoad<{ candidates: Listing[] }>(`/api/registry/${c.id}`);
  const [view, setView] = useState<number | null>(start);
  const top = useRef<HTMLDivElement>(null);
  const moved = useRef(false);
  useEffect(() => { if (moved.current) { top.current?.focus(); top.current?.closest('.drawer-body')?.scrollTo(0, 0); } moved.current = true; }, [view]);
  const now = p.picks[c.id], all = data?.candidates ?? null, owned = p.owned.includes(c.id);
  const l = view === null ? undefined : all?.find((x) => x.id === view) ?? (now?.listing.id === view ? { ...now.listing, fit: now.fit } : undefined);
  const take = (n: Project | undefined) => { if (n) { set(n); void reload(); } return n; };
  const act = async (action: Act, id: number, done?: string) => take(await run(`fit-${action}`, () => api<Project>(`/api/projects/${p.id}/fit`, 'POST', { component_id: c.id, listing_id: id, action }), done));
  const lock = async (id: number | null) => {
    const n = await run(`lock-${id}`, () => api<Project>(`/api/projects/${p.id}/shopping`, 'POST', { component_id: c.id, listing_id: id, lock: id !== null }), id ? 'Barang dipakai, ongkir dihitung ulang' : 'Kembali ke pilihan otomatis');
    if (n) { set(n); close(); }
  };
  const refuse = async (id: number) => {
    const mine = now?.listing.id === id;
    const n = await act('diff', id);
    if (n && mine) setView(n.picks[c.id]?.listing.id ?? null);          // langsung perlihatkan pilihan berikutnya
  };
  const measured = async () => { const n = await api<Project>(`/api/projects/${p.id}`).catch(() => null); take(n ?? undefined); };
  const form = <MeasureForm c={c} saved={measured} run={run} busy={busy} title={owned ? 'Isi hasil ukurnya' : undefined} />;
  return (
    <div className="stack" ref={top} tabIndex={-1}>
      {error && <Fault text={error} retry={reload} />}
      {owned ? <><Owned c={c} /><Card c={c} />{form}</>
        : l ? <><Compare c={c} l={l} using={now?.listing.id === l.id} act={act} lock={lock} refuse={refuse} busy={busy} vision={meta.llm.vision} />
          <div><button type="button" className="link" onClick={() => setView(null)}>{all ? `Lihat semua pilihan (${all.length})` : 'Lihat semua pilihan'}</button></div>{form}</>
          : <Choices c={c} all={all} using={now?.listing.id} locked={p.locked[c.id] !== undefined} lock={lock} busy={busy} show={setView} />}
    </div>
  );
}

function Choices({ c, all, using, locked, lock, busy, show }: { c: Component; all: Listing[] | null; using?: number; locked: boolean; lock: (id: number | null) => void; busy: string | null; show: (id: number) => void }) {
  const [n, setN] = useState(20);
  if (!all) return <><Bone h={56} /><Bone h={56} /><Bone h={56} /></>;
  if (!all.length) return <Empty>Belum ada barang yang cocok. Jalankan pencarian dulu.</Empty>;
  return (
    <>
      <ul className="offers">{all.slice(0, n).map((l) => (
        <li key={l.id} className={using === l.id ? 'now' : ''}><Pic src={l.images?.[0]} size={56} big /><Offer l={l} />
          <div className="offer-side"><b className="num">{rupiah(l.price)}</b>{l.match_status === 'review' ? <Pill tone="warn">Judul belum jelas</Pill> : l.fit && <FitPill fit={l.fit} />}
            <span className="row-links">{!!c.measures.length && <button type="button" className="link" aria-label={`Bandingkan ${l.title}`} onClick={() => show(l.id)}>Bandingkan</button>}{using === l.id ? <Pill>Dipakai</Pill> : <Btn small busy={busy === `lock-${l.id}`} onClick={() => lock(l.id)}>Pakai ini</Btn>}</span></div></li>))}</ul>
      {all.length > n && <div className="actions"><Btn onClick={() => setN(n + 40)}>Tampilkan {Math.min(40, all.length - n)} lainnya</Btn></div>}
      {locked && <button type="button" className="link" onClick={() => lock(null)}>Kembalikan ke pilihan otomatis</button>}
    </>
  );
}

function Offer({ l }: { l: Listing }) {
  return (
    <div className="offer"><a href={l.buy_url} target="_blank" rel="noreferrer noopener">{l.title}{'\u00a0'}<ExternalLink size={12} aria-label="buka di tab baru" /></a>
      <p>{[l.shop, l.city, l.marketplace_name].filter(Boolean).join(', ')}</p>
      <p className="muted">{[l.rating ? `rating ${num(l.rating)}` : null, sold(l.sold), l.stock === null ? 'stok belum pasti' : l.stock ? `stok ${num(l.stock, 0)}` : 'stok habis', l.pack > 1 ? `isi ${l.pack}` : null, l.min_order > 1 ? `minimal ${l.min_order}` : null].filter(Boolean).join(', ')}</p>
      {!!l.flags.length && <p className="small neg-ink">{l.flags.map((f) => dot(f.text)).join(' ')}</p>}</div>
  );
}

const Card = ({ c }: { c: Component }) => (
  <figure className="shape"><figcaption>Di gambar teknik</figcaption>{c.card ? <img src={c.card} alt={`Bentuk ${c.name} yang dipakai di gambar, dari sudut miring, atas, dan samping`} width={880} height={500} /> : <div className="no-photo">Tanpa gambar rujukan</div>}{c.look && <p className="hint">{c.look}</p>}{c.alike && <p className="hint"><b>Sering tertukar dengan:</b> {c.alike}</p>}</figure>
);

const gapText = (g: number) => (Math.abs(g) < 0.05 ? 'sama' : `${g > 0 ? '+' : '−'}${num(Math.abs(g), 2)}`);
const JUDGED = { same: 'Bentuknya sama.', diff: 'Bentuknya beda.', unsure: 'Belum jelas dari foto.', none: '' };

function Compare({ c, l, using, act, lock, refuse, busy, vision }: { c: Component; l: Listing; using: boolean; act: (a: Act, id: number, done?: string) => Promise<unknown>; lock: (id: number) => void; refuse: (id: number) => void; busy: string | null; vision: boolean }) {
  const fit = l.fit, photos = l.images ?? [];
  if (!fit) return <Offer l={l} />;
  const { size, shape } = fit;
  const own = size.rows.filter((r) => !r.alt), alt = size.rows.filter((r) => r.alt);
  const by = new Map(own.map((r) => [r.key, r]));
  const mine = shape.by === 'user';
  return (
    <>
      <div className="fit-head"><FitPill fit={fit} />{using && <Pill>Dipakai</Pill>}{reason(fit) && <p>{reason(fit)}</p>}</div>
      <div className="compare">
        <Card c={c} />
        <Photos key={l.id} photos={photos} l={l} judged={shape.by === 'vision'} />
      </div>
      <div className="table-wrap"><table className="sizes">
        <thead><tr><th>Ukuran (mm)</th><th className="n">Di gambar</th><th className="n">Ditulis penjual</th><th className="n">Selisih</th></tr></thead>
        <tbody>
          {c.measures.map((m, i) => { const r = by.get(m.key); return <tr key={m.key}><td>{m.label}{r && r.text !== by.get(c.measures[i - 1]?.key)?.text && <Quote r={r} />}</td><td className="n mono">{num(m.mm, 2)}</td><td className={r ? 'n mono' : 'n muted'}>{r ? num(r.got, 2) : 'tidak ditulis'}</td><td className={`n mono ${r?.state === 'diff' ? 'neg-ink' : r?.state === 'near' ? 'warn-ink' : ''}`}>{r ? gapText(r.gap) : '-'}</td></tr>; })}
          {alt.map((r) => <tr key={r.label}><td>{r.label}<Quote r={r} /></td><td className="n mono">{num(r.want, 2)}</td><td className="n mono">{num(r.got, 2)}</td><td className="n mono">{gapText(r.gap)}</td></tr>)}</tbody></table></div>
      {(size.state === 'type' || size.low) && size.note && <p className="hint">{size.note}</p>}
      {shape.by === 'vision' && <p><b>Penilaian foto{shape.at ? `, ${stamp(shape.at)}` : ''}.</b> {JUDGED[shape.state]} {shape.seen}{shape.differences.length ? ` Bedanya: ${shape.differences.join('; ')}.` : ''}</p>}
      <div>
        <div className="actions">
          {mine ? <Btn busy={busy === 'fit-clear'} onClick={() => act('clear', l.id, 'Keputusan dibatalkan')}>Batalkan keputusan saya</Btn> : <>
            {fit.state !== 'ok' && <Btn busy={busy === 'fit-same'} onClick={() => act('same', l.id, 'Barang ini ditandai sama')}>Saya pastikan sama</Btn>}
            <Btn busy={busy === 'fit-diff'} onClick={() => refuse(l.id)}>{using ? 'Beda, pakai yang lain' : 'Tandai beda'}</Btn></>}
          {vision && !mine && shape.by !== 'text' && !!photos.length && <Btn busy={busy === 'fit-look'} onClick={() => act('look', l.id)}>{shape.state === 'none' ? 'Periksa foto' : 'Periksa foto lagi'}</Btn>}
          {own.some((r) => r.gap !== 0) && <Btn busy={busy === 'fit-adopt'} onClick={() => act('adopt', l.id, 'Ukuran di gambar mengikuti barang ini')}>Samakan gambar dengan barang ini</Btn>}
          {!using && <Btn kind="primary" busy={busy === `lock-${l.id}`} onClick={() => lock(l.id)}>Pakai barang ini</Btn>}
        </div>
        {!vision && !mine && <p className="hint after">Foto belum bisa diperiksa otomatis. Atur model yang bisa melihat gambar di <Link to="/pengaturan#foto">Pengaturan</Link>, atau bandingkan sendiri di atas.</p>}
      </div>
    </>
  );
}
const Quote = ({ r }: { r: { source: string; text: string } }) => <small className="sub">dari {r.source}: “{r.text}”</small>;

function Photos({ photos, l, judged }: { photos: string[]; l: Listing; judged: boolean }) {
  const [at, setAt] = useState(0);
  const [bad, setBad] = useState<string[]>([]);
  const src = photos[at];
  return (
    <figure className="shape"><figcaption>Di {l.marketplace_name}</figcaption>
      {!src ? <div className="no-photo">{judged ? 'Fotonya dilihat langsung di halaman barang, tidak disimpan di sini.' : 'Foto belum terbaca. Jalankan pencarian supaya halaman barangnya dibuka.'}</div> : bad.includes(src) ? <div className="no-photo">Foto ini tidak bisa dimuat</div> : <img src={src} alt={`Foto ${at + 1} dari penjual`} width={880} height={500} onError={() => setBad([...bad, src])} />}
      {photos.length > 1 && <div className="thumbs" role="group" aria-label="Foto dari penjual">{photos.slice(0, 8).map((x, i) => <button key={x} type="button" aria-pressed={i === at} aria-label={`Foto ${i + 1}`} onClick={() => setAt(i)}><Pic src={x} size={44} /></button>)}</div>}
      <p className="hint"><a href={l.buy_url} target="_blank" rel="noreferrer noopener">{l.title}{'\u00a0'}<ExternalLink size={12} aria-label="buka di tab baru" /></a> {[l.shop, rupiah(l.price), l.variant ? `pilih varian ${l.variant}` : null].filter(Boolean).join(', ')}</p></figure>
  );
}

/** Isian hasil ukur: satu-satunya cara memastikan ukuran sampai persepuluhan milimeter. */
export function MeasureForm({ c, saved, run, busy, title = 'Barangnya sudah ada? Isi hasil ukurnya' }: { c: { id: string; measures: Measure[]; dims_source: string; measure: string[]; custom?: boolean }; saved: () => unknown; run: StageProps['run']; busy: string | null; title?: string }) {
  const [v, setV] = useState<Record<string, number | null>>({});
  const put = async (body: object, msg: string) => { const r = await run('ukur', () => api(`/api/registry/${c.id}/dims`, 'PUT', body), msg); if (r) { setV({}); await saved(); } };
  if (!c.measures.length) return null;
  return (
    <section className="well"><h3>{title}</h3>
      <p className="hint">{c.measure.length ? `Yang paling perlu diukur: ${c.measure.join('; ')}.` : 'Ukur dengan jangka sorong. Gambar teknik akan memakai angka ini.'}</p>
      <div className="fields three">{c.measures.map((m) => <Field key={m.key} label={m.label} unit="mm">{(id) => <NumberInput id={id} value={v[m.key] ?? null} placeholder={num(m.mm, 2)} onChange={(n) => setV({ ...v, [m.key]: n })} />}</Field>)}</div>
      <div className="actions"><Btn busy={busy === 'ukur'} disabled={!Object.values(v).some((x) => typeof x === 'number')} onClick={() => put(Object.fromEntries(c.measures.map((m) => [m.key, v[m.key] ?? m.mm])), 'Ukuran asli disimpan. Buat ulang desain supaya casingnya ikut berubah.')}>Simpan ukuran</Btn>
        {['measured', 'listing'].includes(c.dims_source) && !c.custom && <button type="button" className="link" onClick={() => put({}, 'Kembali ke ukuran bawaan')}>Kembalikan bawaan</button>}</div>
    </section>
  );
}
