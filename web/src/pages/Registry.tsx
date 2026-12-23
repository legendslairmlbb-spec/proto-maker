import { Search } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import { api, dims, num, rupiah, spec, useLoad } from '../lib';
import type { Component, Listing, Meta, RegistryRow } from '../types';
import { FitPill, MeasureForm } from '../stages/Fit';
import { Bone, Btn, Drawer, Empty, Fault, Field, NumberInput, Pic, Segmented, Select, useAction } from '../ui';

type Detail = Component & { pins: { name: string; kind: string }[]; original_dims: { w: number; h: number; d: number } | null; candidates: Listing[]; match: any };
const GROUP: Record<string, string> = { airflow: 'Kipas', power: 'Daya', control: 'Kendali', sensors: 'Sensor', output: 'Keluaran', hardware: 'Baut dan bahan', custom: 'Buatan sendiri' };
const ELEC: Record<string, string> = { v_nom: 'Tegangan kerja', v_min: 'Tegangan terendah', v_max: 'Tegangan tertinggi', i_typ: 'Arus biasa', i_max: 'Arus puncak', i_in_cont: 'Arus masuk aman', i_out_cont: 'Arus keluar aman', eff: 'Efisiensi', p_w: 'Daya', v_oc: 'Tegangan tanpa beban', i_mp: 'Arus saat daya puncak', i_charge: 'Arus cas', v_in_min: 'Masukan terendah', v_in_max: 'Masukan tertinggi', v_logic: 'Tegangan logika' };
const PLAIN = [['w', 'Lebar'], ['h', 'Tinggi'], ['d', 'Tebal']] as const;       // komponen di luar casing tidak punya ukuran penentu
const UNIT = (k: string) => (k.startsWith('v') ? 'V' : k.startsWith('i') ? 'A' : k === 'p_w' ? 'W' : k === 'eff' ? '%' : '');

export function RegistryPage({ meta }: { meta: Meta }) {
  const { data, error, loading, reload } = useLoad<RegistryRow[]>('/api/registry');
  const [q, setQ] = useState('');
  const [group, setGroup] = useState('');
  const [trust, setTrust] = useState<'all' | 'todo'>('all');
  const [pick, setPick] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  useEffect(() => { document.title = 'Komponen, Proto Maker'; }, []);
  const rows = useMemo(() => (data ?? []).filter((c) => (!group || c.group === group) && (trust === 'all' || (!c.trusted && c.measure.length > 0)) && q.toLowerCase().split(/\s+/).every((w) => `${c.name} ${c.id} ${c.class}`.toLowerCase().includes(w))), [data, q, group, trust]);
  const todo = (data ?? []).filter((c) => !c.trusted && c.measure.length > 0).length;
  const groups = [...new Set((data ?? []).map((c) => c.group))];
  return (
    <div className="canvas">
      <div className="title-row"><div><h1>Komponen</h1><p className="sub">{data ? `${data.length} komponen kanonik. ${todo ? `${todo} di antaranya masih memakai ukuran umum dan sebaiknya diukur sebelum mencetak.` : 'Semua ukurannya sudah pasti.'}` : 'Memuat registry.'}</p></div>
        <Btn kind="primary" onClick={() => setAdding(true)} disabled={!data}>Tambah komponen</Btn></div>
      <div className="filters">
        <label className="search"><Search size={14} aria-hidden="true" /><span className="sr">Cari komponen</span><input className="input" type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Cari nama atau jenis" /></label>
        <Select label="Kelompok" value={group} onChange={setGroup} options={[{ value: '', label: 'Semua kelompok' }, ...groups.map((g) => ({ value: g, label: GROUP[g] ?? g }))]} />
        <Segmented label="Ketepatan ukuran" value={trust} options={[{ value: 'all', label: 'Semua' }, { value: 'todo', label: 'Perlu diukur' }]} onChange={setTrust} />
      </div>
      {error && <Fault text={error} retry={reload} />}
      {!data && loading && <div className="stack">{[0, 1, 2, 3, 4, 5].map((i) => <Bone key={i} h={44} />)}</div>}
      {data && !rows.length && <Empty>Tidak ada komponen yang cocok dengan pencarian ini.</Empty>}
      {!!rows.length && (
        <div className="table-wrap"><table className="fold registry">
          <thead><tr><th>Komponen</th><th>Kelompok</th><th className="n">Ukuran (mm)</th><th>Sumber ukuran</th><th className="n">Berat</th><th className="n">Harga acuan</th><th className="n">Listing cocok</th></tr></thead>
          <tbody>{rows.map((c) => (
            <tr key={c.id}><td className="id"><div className="with-media"><Pic src={c.image} size={36} /><button type="button" className="name-btn" onClick={() => setPick(c.id)}>{c.name}</button></div></td>
              <td data-l="Kelompok">{GROUP[c.group] ?? c.group}</td><td className="n mono" data-l="Ukuran">{dims(c.dims)}</td>
              <td data-l="Sumber">{c.trusted ? meta.labels.dims_source[c.dims_source] : <span className="warn-ink">{meta.labels.dims_source[c.dims_source]}</span>}</td>
              <td className="n" data-l="Berat">{num(c.mass_g)} g</td><td className="n" data-l="Harga">{c.price.idr ? rupiah(c.price.idr) : '-'}</td><td className="n" data-l="Listing">{c.listings || '-'}</td></tr>))}</tbody>
        </table></div>
      )}
      <DetailDrawer id={pick} meta={meta} close={() => setPick(null)} changed={reload} />
      <AddDrawer open={adding} close={() => setAdding(false)} all={data ?? []} added={(id) => { setAdding(false); void reload(); setPick(id); }} />
    </div>
  );
}

function DetailDrawer({ id, meta, close, changed }: { id: string | null; meta: Meta; close: () => void; changed: () => void }) {
  const { data: c, error, reload } = useLoad<Detail>(id ? `/api/registry/${id}` : null);
  const { busy, run } = useAction();
  const show = c && c.id === id ? c : null;
  const elec = show ? Object.entries(show.elec).filter(([k, v]) => ELEC[k] && typeof v === 'number') : [];
  return (
    <Drawer open={!!id} onClose={close} title={show?.name ?? 'Komponen'}>
      {error && <Fault text={error} retry={reload} />}
      {!show && !error && <><Bone h={160} /><Bone h={20} w="60%" /></>}
      {show && (
        <div className="stack">
          {show.image && <img className="comp-img" src={show.image} alt={`Bentuk sederhana ${show.name}`} width={240} height={240} />}
          <dl className="facts"><div><dt>Ukuran</dt><dd className="mono">{show.measures.length ? spec(show.measures) : dims(show.dims)} mm</dd></div><div><dt>Sumber</dt><dd>{meta.labels.dims_source[show.dims_source]}</dd></div><div><dt>Rujukan</dt><dd>{show.dims_ref || '-'}</dd></div><div><dt>Berat</dt><dd className="num">{num(show.mass_g)} g</dd></div>
            {elec.map(([k, v]) => <div key={k}><dt>{ELEC[k]}</dt><dd className="num">{num(k === 'eff' ? (v as number) * 100 : (v as number), 2)} {UNIT(k)}</dd></div>)}</dl>
          {!!show.pins.length && <p className="sub">Pin: <span className="mono">{show.pins.map((x) => x.name).join(', ')}</span></p>}
          {show.notes?.map((n) => <p key={n} className="sub">{n}</p>)}
          <MeasureForm key={show.id} c={show.measures.length ? show : { ...show, measures: PLAIN.map(([k, label]) => ({ key: k, label, mm: show.dims[k], over: 0, under: 0, soft: false })) }} title="Isi ukuran asli" run={run} busy={busy} saved={() => { void reload(); changed(); }} />
          <section><h3>Listing yang cocok ({show.candidates.filter((x) => x.match_status === 'accept').length})</h3>
            {show.candidates.length ? <ul className="offers compact">{show.candidates.slice(0, 6).map((l) => <li key={l.id}><div className="offer"><a href={l.buy_url} target="_blank" rel="noreferrer noopener">{l.title}</a><p className="muted">{[l.shop, l.marketplace_name].filter(Boolean).join(', ')}{l.match_status === 'review' ? ', judul belum jelas' : ''}</p>{l.fit && l.match_status !== 'review' && <p className="fitline"><FitPill fit={l.fit} /></p>}</div><b className="num">{rupiah(l.price)}</b></li>)}</ul> : <p className="sub">Belum ada. Cari lewat halaman Toko.</p>}</section>
          <div className="actions">{show.image && <a className="btn" href={`/api/registry/${show.id}/step`} download>Unduh STEP</a>}
            {show.custom && <Btn kind="danger" busy={busy === 'rm'} onClick={async () => { const r = await run('rm', () => api(`/api/registry/${show.id}`, 'DELETE'), 'Komponen dihapus'); if (r) { close(); changed(); } }}>Hapus komponen ini</Btn>}</div>
        </div>
      )}
    </Drawer>
  );
}

function AddDrawer({ open, close, all, added }: { open: boolean; close: () => void; all: RegistryRow[]; added: (id: string) => void }) {
  const base = all.filter((c) => c.image && !['material', 'wire', 'consumable', 'fastener'].includes(c.class));
  const [from, setFrom] = useState('');
  const [name, setName] = useState('');
  const [word, setWord] = useState('');
  const [price, setPrice] = useState<number | null>(null);
  const [m, setM] = useState<{ w: number | null; h: number | null; d: number | null }>({ w: null, h: null, d: null });
  const { busy, run } = useAction();
  const b = base.find((c) => c.id === from);
  const save = async () => { const r = await run('add', () => api<Component>('/api/registry', 'POST', { base_id: from, name, dims: m, price: price ?? 0, keyword: word }), 'Komponen ditambahkan'); if (r) { setName(''); setWord(''); setM({ w: null, h: null, d: null }); added(r.id); } };
  return (
    <Drawer open={open} onClose={close} title="Tambah komponen">
      <form className="stack" onSubmit={(e) => { e.preventDefault(); void save(); }}>
        <p className="sub">Pilih komponen yang paling mirip. Sifat listrik, pin, dan cara pasangnya disalin; Anda cukup mengisi nama dan ukuran aslinya.</p>
        <Field label="Mirip dengan">{(id) => <Select id={id} value={from} onChange={setFrom} options={[{ value: '', label: 'Pilih komponen' }, ...base.map((c) => ({ value: c.id, label: c.name }))]} />}</Field>
        <Field label="Nama">{(id) => <input id={id} className="input" value={name} maxLength={90} onChange={(e) => setName(e.target.value)} placeholder="Contoh: Step-up SX1308 2 A" />}</Field>
        <Field label="Kata kunci pencarian toko" hint="Dipakai untuk mencari dan mencocokkan judul listing">{(id, d) => <input id={id} aria-describedby={d} className="input" value={word} maxLength={120} onChange={(e) => setWord(e.target.value)} placeholder="step up sx1308" />}</Field>
        <div className="fields three">{(['w', 'h', 'd'] as const).map((k) => <Field key={k} label={{ w: 'Lebar', h: 'Tinggi', d: 'Tebal' }[k]} unit="mm">{(id) => <NumberInput id={id} value={m[k]} placeholder={b ? num(b.dims[k], 2) : ''} onChange={(v) => setM({ ...m, [k]: v })} />}</Field>)}</div>
        <Field label="Harga perkiraan" unit="Rp">{(id) => <NumberInput id={id} value={price} placeholder={b ? num(b.price.idr, 0) : ''} onChange={setPrice} />}</Field>
        <div className="actions"><Btn type="submit" kind="primary" busy={busy === 'add'} disabled={!from || name.trim().length < 3}>Simpan komponen</Btn>{(!from || name.trim().length < 3) && <span className="hint">Pilih komponen acuan dan isi namanya.</span>}</div>
      </form>
    </Drawer>
  );
}
