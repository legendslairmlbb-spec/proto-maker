import { AlertTriangle } from 'lucide-react';
import { useMemo, useState } from 'react';
import { Diagram } from '../Diagram';
import { num, span, useMedia, useStored } from '../lib';
import type { StageProps } from '../pages/Project';
import type { Wire } from '../types';
import { Copy, Drawer } from '../ui';

function Wires({ list }: { list: Wire[] }) {
  return (
    <div className="table-wrap"><table className="wires fold">
      <thead><tr><th>Kabel</th><th>Dari</th><th>Ke</th><th>Warna saran</th><th className="n">AWG</th><th className="n">Panjang</th></tr></thead>
      <tbody>{list.map((w) => <tr key={w.id}><td className="mono lead">{w.id}</td><td className="id">{w.from_label}<small className="sub mono">{w.from[1]}</small></td><td data-l="Ke">{w.to_label}<small className="sub mono">{w.to[1]}</small></td>
        <td data-l="Warna"><span className="wire-dot" style={{ background: w.color }} />{w.color_name}</td><td className="n" data-l="AWG">{w.built_in ? 'bawaan' : w.awg}</td><td className="n" data-l="Panjang">{w.length_mm ? `${num(w.length_mm, 0)} mm` : '-'}</td></tr>)}</tbody>
    </table></div>
  );
}

export function Assembly({ p }: StageProps) {
  const d = p.design!;
  const g = d.guide;
  const [done, setDone] = useStored<string[]>(`rakit-${p.id}-v${p.version}`, []);
  const [at, setAt] = useState(() => Math.max(0, g.steps.findIndex((s) => !done.includes(s.id))));
  const [code, setCode] = useState(false);
  const s = g.steps[Math.min(at, g.steps.length - 1)];
  const isDone = done.includes(s.id);
  const wires = useMemo(() => d.wires.filter((w) => s.wires.includes(w.id)), [d.wires, s]);
  const left = g.steps.filter((x) => !done.includes(x.id)).reduce((a, x) => a + x.minutes, 0);
  const narrow = useMedia('(max-width: 1180px)');
  const [list, setList] = useState(false);
  const pickStep = (i: number) => { setAt(i); setList(false); document.getElementById('langkah')?.scrollIntoView({ block: 'nearest' }); };
  const finish = () => { setDone(isDone ? done.filter((x) => x !== s.id) : [...done, s.id]); if (!isDone && at < g.steps.length - 1) { setAt(at + 1); document.getElementById('langkah')?.scrollIntoView({ block: 'nearest' }); } };
  return (
    <div className="grid top assembly">
      <nav className="span-3 steps" aria-label="Langkah rakit">
        <p className="meta">{done.length} dari {g.steps.length} langkah selesai{left ? `, sisa sekitar ${span(left)}` : ''}</p>
        {narrow && <button type="button" className="btn wide-btn" aria-expanded={list} onClick={() => setList(!list)}>{list ? 'Tutup daftar langkah' : `Langkah ${at + 1} dari ${g.steps.length}, lihat semua`}</button>}
        {(!narrow || list) && g.phases.map((ph) => (
          <div key={ph}><p className="group-label">{ph}</p>
            <ol>{g.steps.map((x, i) => (x.phase === ph ? <li key={x.id}><button type="button" aria-current={i === at ? 'step' : undefined} className={done.includes(x.id) ? 'done' : ''} onClick={() => pickStep(i)}><span className="tick" aria-hidden="true" />{x.title}{done.includes(x.id) && <span className="sr"> (selesai)</span>}</button></li> : null))}</ol></div>
        ))}
      </nav>
      <div className="span-9 stack">
        <article className="panel step" id="langkah" aria-live="polite">
          <header><div><p className="meta">{s.phase}{s.minutes ? `, sekitar ${span(s.minutes)}` : ''}</p><h2>{s.title}</h2></div></header>
          <div className={s.image ? 'step-cols' : ''}>
            {s.image && <img className="step-img" src={p.files_base + s.image.src} alt={s.image.alt} width={960} height={640} />}
            <div>
              {s.warn.map((w) => <p key={w} className="warnline"><AlertTriangle size={16} aria-hidden="true" /><span>{w}</span></p>)}
              <ol className="body">{s.body.map((b) => <li key={b}>{b}</li>)}</ol>
              {!!s.checks.length && <div className="table-wrap"><table><thead><tr><th>Yang diperiksa</th><th className="n">Hasil yang benar</th></tr></thead><tbody>{s.checks.map((c) => <tr key={c.point}><td>{c.point}</td><td className="n mono">{c.expect}</td></tr>)}</tbody></table></div>}
            </div>
          </div>
          {!!wires.length && <><Diagram svg={p.diagram!} nets={s.nets} /><Wires list={wires} /></>}
          <div className="actions"><button type="button" className="btn" disabled={at === 0} onClick={() => setAt(at - 1)}>Sebelumnya</button><button type="button" className="btn primary" onClick={finish}>{isDone ? 'Tandai belum selesai' : at === g.steps.length - 1 ? 'Selesai' : 'Selesai, lanjut'}</button></div>
        </article>
        <div className="grid top">
          <section className="panel span-8" aria-labelledby="baca"><h2 id="baca">Baca dulu</h2><ul className="safety">{g.safety.map((x) => <li key={x.title}><b>{x.title}</b><p>{x.detail}</p></li>)}</ul></section>
          <div className="span-4 stack">
            <section className="panel" aria-labelledby="bengkel"><h2 id="bengkel">Bawa ke bengkel</h2><ul className="files">
              <li><a href={`${p.files_base}panduan-rakit.pdf?download=true`} download><span>Panduan lengkap</span><small>PDF</small></a></li>
              <li><a href={`${p.files_base}kabel.csv?download=true`} download><span>Daftar potong kabel</span><small>CSV</small></a></li>
              <li><a href={`${p.files_base}diagram-kabel.svg?download=true`} download><span>Diagram kabel</span><small>SVG</small></a></li>
              {d.firmware && <li><button type="button" onClick={() => setCode(true)}><span>Program mikrokontroler</span><small>INO</small></button></li>}</ul></section>
            <section className="panel" aria-labelledby="alat"><h2 id="alat">Alat</h2><ul className="notes">{g.tools.map((t) => <li key={t}>{t}</li>)}</ul></section>
          </div>
        </div>
      </div>
      {d.firmware && <Drawer open={code} onClose={() => setCode(false)} wide title="Program awal">
        <p className="sub">Papan {d.firmware.board}. {d.firmware.libraries.length ? `Pustaka: ${d.firmware.libraries.join('; ')}.` : 'Tidak perlu pustaka tambahan.'} Kode ini membaca sensor dan menyalakan keluaran dengan ambang bawaan, belum diuji di papan Anda.</p>
        <div className="actions"><Copy text={d.firmware.code} label="Salin kode" /><a className="btn small" href={`${p.files_base}program/program.ino?download=true`} download>Unduh program.ino</a></div>
        <pre className="code">{d.firmware.code}</pre></Drawer>}
    </div>
  );
}
