import { ArrowRight } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import { Diagram } from '../Diagram';
import { ago, api, dims, num, rupiah } from '../lib';
import type { StageProps } from '../pages/Project';
import { Link } from '../router';
import type { Availability, Check, Project, Slot } from '../types';
import { Bone, Btn, DimLine, Drawer, Mark, Pic, Pill } from '../ui';
import { FitPill, HuntPanel, ItemDrawer, Notices, type Look } from './Fit';

export function Stock({ a }: { a: Availability | undefined }) {
  if (!a) return <span className="muted">-</span>;
  if (a.state === 'available') return <span>{a.options} listing{a.stock_known ? ', stok ada' : ''}</span>;
  if (a.state === 'out') return <Pill tone="neg">Habis</Pill>;
  if (a.state === 'review') return <span className="muted">{a.review} perlu dicek</span>;
  return <span className="muted">Belum dicari</span>;
}

export function CheckList({ checks, limit = 5 }: { checks: Check[]; limit?: number }) {
  const [all, setAll] = useState(false);
  const loud = checks.filter((c) => c.status !== 'pass');
  const show = all ? checks : [...loud, ...checks.filter((c) => c.status === 'pass')].slice(0, Math.max(limit, loud.length));
  return (
    <>
      <ul className="checklist">{show.map((c) => <li key={c.id}><Mark s={c.status} /><div><b>{c.title}</b><p>{c.detail}</p></div></li>)}</ul>
      {checks.length > show.length || all ? <button type="button" className="link" onClick={() => setAll(!all)}>{all ? 'Tampilkan yang penting saja' : `Tampilkan semua ${checks.length} pemeriksaan`}</button> : null}
    </>
  );
}

type Tip = { text: string; saves: number; effect: string; fixed: Record<string, string>; cells: number | null };

export function Components(stage: StageProps) {
  const { p, meta, set, run, busy, open } = stage;
  const plan = p.plan!;
  const [look, setLook] = useState<Look>(null);
  const [slot, setSlot] = useState<Slot | null>(null);
  const [focus, setFocus] = useState<string | null>(null);
  const [tips, setTips] = useState<Tip[] | null>(null);
  const [asking, setAsking] = useState(false);
  const f = plan.validation.facts;
  const v = plan.validation;
  const total = p.bom && p.approved.components ? p.bom.total : null;
  const cost = total ?? plan.cost_electronics;
  const groups = useMemo(() => Object.entries(meta.labels.groups).map(([g, label]) => ({ g, label, rows: plan.slots.filter((s) => s.group === g) })).filter((x) => x.rows.length), [plan.slots, meta.labels.groups]);
  const swap = async (s: Slot, cid: string | null) => {
    const n = await run(`pick-${cid}`, () => api<Project>(`/api/projects/${p.id}/component`, 'POST', { slot: s.slot, component_id: cid }), 'Rangkaian dan harga dihitung ulang');
    if (n) { set(n); setSlot(null); }
  };
  useEffect(() => { setTips(null); }, [plan]);
  const approve = async () => {
    const n = await run('approve', () => api<Project>(`/api/projects/${p.id}/approve/components`, 'POST'));
    if (n) { set(n); open('desain'); }
  };
  const done = !!p.approved.components;

  return (
    <div className="stack">
      <Notices {...stage} look={setLook} />
      <div className="grid top">
        <div className="span-8 stack">
          <section className="panel flush" aria-labelledby="rangkaian">
            <header><h2 id="rangkaian">Rangkaian</h2><p className="meta">{plan.circuit.nodes.length} komponen, {plan.circuit.nets.length} sambungan. Pilih komponen untuk menyorot kabelnya.</p></header>
            {p.diagram && <Diagram svg={p.diagram} focus={focus} onFocus={setFocus} />}
            <details className="nets"><summary>Daftar sambungan</summary>
              <ul>{plan.circuit.nets.map((n) => <li key={n.id}><span className="wire-dot" style={{ background: n.color }} aria-hidden="true" /><b>{n.name}</b><span className="muted">{(n.pins as [string, string][]).map(([ref, pin]) => `${plan.circuit.nodes.find((x) => x.ref === ref)?.label ?? ref} ${pin.split(' (')[0]}`).join(', ')}</span></li>)}</ul></details>
          </section>
          <section className="panel" aria-labelledby="daftar-komp">
            <header><h2 id="daftar-komp">Komponen</h2>
              <button type="button" className="link" disabled={asking} onClick={async () => { setAsking(true); const t = await run('tips', () => api<Tip[]>(`/api/projects/${p.id}/savings`)); setTips(t ?? null); setAsking(false); }}>{asking ? 'Menghitung' : 'Cari cara lebih hemat'}</button></header>
            {asking && <div className="tips"><Bone w="70%" /><Bone w="55%" /></div>}
            {tips && !asking && (
              <div className="tips">{tips.length ? tips.map((t) => (
                <div key={t.text} className="tip"><p><b>{t.text}</b>, hemat {rupiah(t.saves)}.{t.effect && <span className="muted"> Akibatnya {t.effect}.</span>}</p>
                  <Btn small busy={busy === t.text} onClick={async () => { const n = await run(t.text, () => api<Project>(`/api/projects/${p.id}/savings`, 'POST', { fixed: t.fixed, cells: t.cells }), 'Usulan dipakai'); if (n) set(n); }}>Pakai</Btn></div>
              )) : <p className="muted">Kombinasi ini sudah yang paling murah tanpa mengurangi fungsi.</p>}</div>
            )}
            <div className="table-wrap"><table className="fold parts">
              <thead><tr><th>Komponen</th><th className="n">Ukuran (mm)</th><th>Di toko</th><th className="n">Biaya</th><th><span className="sr">Tindakan</span></th></tr></thead>
              {groups.map((g) => (
                <tbody key={g.g}>
                  <tr className="group-row"><th colSpan={5} scope="rowgroup">{g.label}</th></tr>
                  {g.rows.map((s) => {
                    const c = p.components[s.component_id];
                    if (!c) return null;
                    const pick = p.picks[s.component_id];
                    const node = plan.circuit.nodes.find((n) => n.slot === s.slot && n.component_id === s.component_id);
                    return (
                      <tr key={s.slot + s.component_id} onMouseEnter={() => setFocus(node?.ref ?? null)} onMouseLeave={() => setFocus(null)} onFocus={() => setFocus(node?.ref ?? null)} onBlur={() => setFocus(null)}>
                        <td className="id"><div className="with-media"><Pic src={c.image} size={36} /><span><b>{s.qty > 1 ? `${s.qty} × ` : ''}{c.name}</b><small className="sub">{s.label}. {s.why}</small></span></div></td>
                        <td className="n mono" data-l="Ukuran">{dims(c.dims)}{!c.trusted && <small className="sub warn-ink">perlu diukur</small>}</td>
                        <td data-l="Di toko"><span><Stock a={s.availability} />{pick?.fit && <span className="fitline"><FitPill fit={pick.fit} /></span>}<small className="sub">{s.availability.last_checked ? `${pick ? `${pick.listing.marketplace_name}, ` : ''}${ago(s.availability.last_checked)}` : ''}</small></span></td>
                        <td className="n" data-l="Biaya">{rupiah(s.availability.cost)}{s.availability.state !== 'available' && <small className="sub">perkiraan</small>}</td>
                        <td className="n act"><span className="row-links">{s.options.length ? <button type="button" className="link" aria-label={`Ganti ${s.label}`} onClick={() => setSlot(s)}>Ganti</button> : null}
                          {pick && <button type="button" className="link" aria-label={`${pick.fit ? 'Bandingkan' : 'Lihat barang'} ${c.short}`} onClick={() => setLook({ id: s.component_id, list: !pick.fit })}>{pick.fit ? 'Bandingkan' : 'Lihat barang'}</button>}</span></td>
                      </tr>
                    );
                  })}
                </tbody>
              ))}
            </table></div>
            {!!plan.notes.length && <ul className="notes">{plan.notes.map((n) => <li key={n}>{n}</li>)}</ul>}
          </section>
        </div>
        <aside className="span-4 stack">
          <section className="panel" aria-labelledby="cukup">
            <h2 id="cukup">{p.spec.budget ? 'Biaya terhadap anggaran' : 'Perkiraan biaya'}</h2>
            <DimLine value={cost} limit={p.spec.budget} label={rupiah(cost)} limitLabel={p.spec.budget ? `Anggaran ${rupiah(p.spec.budget)}` : undefined} hint={total ? 'Termasuk casing, baut, kabel, dan ongkir.' : 'Elektronik saja. Casing, baut, kabel, dan ongkir dihitung setelah desain jadi.'} />
            {f.runtime_h !== undefined && <><h3>Lama menyala sekali cas</h3><DimLine lowerIsBad value={f.runtime_h} limit={p.spec.runtime_h} label={`${num(f.runtime_h)} jam`} limitLabel={p.spec.runtime_h ? `Target ${num(p.spec.runtime_h)} jam` : undefined} hint={f.solar_hours_day ? `Panel menambah sekitar ${num(f.solar_hours_day)} jam pemakaian per hari cerah.` : undefined} /></>}
            <div className="actions col">
              <Btn kind="primary" busy={busy === 'approve'} disabled={!v.ok || p.job.state === 'running'} onClick={done && p.design ? () => open('desain') : approve}>{done && p.design ? 'Lihat desain 3D' : 'Setujui, buat desain 3D'}</Btn>
              <p className="hint">{v.ok ? (done ? 'Komponen sudah disetujui. Mengganti salah satunya akan membuat versi baru.' : 'Casing dihitung dari ukuran komponen ini, sekitar satu menit.') : 'Perbaiki pemeriksaan yang gagal dulu.'}</p>
            </div>
          </section>
          <HuntPanel {...stage} title="Cari di toko" lead={p.design ? undefined : 'Sebaiknya sebelum desain dibuat, supaya casingnya mengikuti barang yang benar-benar dijual.'} />
          <section className="panel" aria-labelledby="aman">
            <header><h2 id="aman">Kelistrikan</h2><p className="meta">{v.counts.fail ? `${v.counts.fail} gagal, ` : ''}{v.counts.pass} lulus{v.counts.warn ? `, ${v.counts.warn} perlu perhatian` : ''}{v.counts.info ? `, ${v.counts.info} catatan` : ''}</p></header>
            <CheckList checks={v.checks} limit={6} />
          </section>
        </aside>
      </div>
      {!!p.substitutions.length && (
        <section className="panel"><h2>Riwayat penggantian</h2>
          <ul className="history">{[...p.substitutions].reverse().slice(0, 8).map((s, i) => <li key={i}><span>{s.label}: {p.components[s.from]?.short ?? s.from}<ArrowRight size={12} aria-label="menjadi" />{p.components[s.to]?.short ?? s.to}</span><small>{s.reason}, {ago(s.at)}</small></li>)}</ul></section>
      )}

      <ItemDrawer {...stage} at={look} close={() => setLook(null)} />
      <Drawer open={!!slot} onClose={() => setSlot(null)} title={slot ? `Ganti ${slot.label.toLowerCase()}` : ''}>
        {slot && (
          <ul className="options">
            {[slot.component_id, ...slot.options].map((cid) => {
              const c = p.components[cid];
              const a = cid === slot.component_id ? slot.availability : slot.option_state[cid];
              if (!c) return null;
              const now = cid === slot.component_id;
              return (
                <li key={cid} className={now ? 'now' : ''}>
                  <Pic src={c.image} size={64} big />
                  <div><b>{c.name}</b><p className="mono">{dims(c.dims)} mm</p><p><Stock a={a} />{a && <span className="muted">, {rupiah(a.cost)}{a.state !== 'available' ? ' (perkiraan)' : ''}</span>}</p></div>
                  {now ? <Pill>Dipakai</Pill> : <Btn small busy={busy === `pick-${cid}`} onClick={() => swap(slot, cid)}>Pakai ini</Btn>}
                </li>
              );
            })}
          </ul>
        )}
        {slot && p.fixed[slot.slot] && <button type="button" className="link" onClick={() => swap(slot, null)}>Kembalikan ke pilihan otomatis</button>}
        <p className="hint">Semua pilihan diuji ulang kelistrikannya. Komponen yang belum ada bisa ditambah di halaman <Link to="/komponen">Komponen</Link>.</p>
      </Drawer>
    </div>
  );
}
