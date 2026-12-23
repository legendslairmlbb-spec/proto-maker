import { Minus, Plus } from 'lucide-react';
import { useEffect, useRef, useState, type PointerEvent, type ReactNode } from 'react';
import { api, date, few } from '../lib';
import type { StageProps } from '../pages/Project';
import type { Project } from '../types';
import { Btn } from '../ui';
import { Files } from './Design';
import { FitTable, ItemDrawer, Notices, type Look } from './Fit';

/** Lembar gambar yang bisa diperbesar dan digeser langsung dengan jari atau tetikus. */
function Paper({ src, title, tabs }: { src: string; title: string; tabs: ReactNode }) {
  const box = useRef<HTMLDivElement>(null);
  const [z, setZ] = useState(1);
  const [at, setAt] = useState({ x: 0, y: 0 });
  const grab = useRef<{ x: number; y: number; ox: number; oy: number } | null>(null);
  useEffect(() => { setZ(1); setAt({ x: 0, y: 0 }); }, [src]);
  const clamp = (x: number, y: number, k: number) => {
    const b = box.current;
    if (!b) return { x, y };
    const mx = (b.clientWidth * (k - 1)) / 2, my = (b.clientHeight * (k - 1)) / 2;
    return { x: Math.max(-mx, Math.min(mx, x)), y: Math.max(-my, Math.min(my, y)) };
  };
  const zoom = (k: number) => { const n = Math.max(1, Math.min(5, k)); setZ(n); setAt((a) => clamp((a.x * n) / z, (a.y * n) / z, n)); };
  const move = (e: PointerEvent) => { const g = grab.current; if (g) setAt(clamp(g.ox + e.clientX - g.x, g.oy + e.clientY - g.y, z)); };
  return (
    <div className="paper">
      <div className="paper-bar">{tabs}
        <div className="paper-tools"><button type="button" className="icon-btn" aria-label="Perkecil" disabled={z <= 1} onClick={() => zoom(z / 1.5)}><Minus size={16} aria-hidden="true" /></button><span className="num">{Math.round(z * 100)}%</span><button type="button" className="icon-btn" aria-label="Perbesar" disabled={z >= 5} onClick={() => zoom(z * 1.5)}><Plus size={16} aria-hidden="true" /></button></div></div>
      <div className={`paper-view ${z > 1 ? 'zoomed' : ''}`} ref={box} tabIndex={0} role="group" aria-label={`${title}. Tombol plus dan minus untuk memperbesar, panah untuk menggeser.`}
        onPointerDown={(e) => { if (z > 1) { (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId); grab.current = { x: e.clientX, y: e.clientY, ox: at.x, oy: at.y }; } }} onPointerMove={move} onPointerUp={() => { grab.current = null; }} onPointerCancel={() => { grab.current = null; }}
        onDoubleClick={() => zoom(z > 1 ? 1 : 2.5)}
        onKeyDown={(e) => {
          const step: Record<string, [number, number]> = { ArrowLeft: [60, 0], ArrowRight: [-60, 0], ArrowUp: [0, 60], ArrowDown: [0, -60] };
          if (e.key === '+' || e.key === '=') zoom(z * 1.4); else if (e.key === '-') zoom(z / 1.4); else if (step[e.key] && z > 1) { e.preventDefault(); setAt((a) => clamp(a.x + step[e.key][0], a.y + step[e.key][1], z)); }
        }}>
        <img src={src} alt={title} draggable={false} style={{ transform: `translate(${at.x}px, ${at.y}px) scale(${z})` }} />
      </div>
    </div>
  );
}

export function Drawings(stage: StageProps) {
  const { p, set, run, busy, open } = stage;
  const d = p.design!;
  const [i, setI] = useState(0);
  const [look, setLook] = useState<Look>(null);
  const at = Math.min(i, d.sheets.length - 1);
  const ok = !!p.approved.drawings;
  const approve = async () => { const n = await run('ok', () => api<Project>(`/api/projects/${p.id}/approve/drawings`, 'POST')); if (n) { set(n); open('belanja'); } };
  const unsure = (p.bom?.rows ?? []).filter((r) => !r.owned && r.fit && r.fit.state !== 'ok').length;
  return (
    <div className="stack">
      <Notices {...stage} look={setLook} />
      <div className="grid top drawings">
        <section className="span-9 stack" aria-label="Lembar gambar">
          <Paper src={p.files_base + d.sheets[at].path} title={d.sheets[at].title}
            tabs={<div className="paper-tabs" role="group" aria-label="Pilih lembar">{d.sheets.map((s, k) => <button key={s.path} type="button" aria-pressed={k === at} onClick={() => setI(k)}>{k + 1}. {s.title.split(',')[0]}</button>)}</div>} />
          <FitTable p={p} look={setLook} />
        </section>
        <aside className="span-3 stack">
          <section className="panel"><h2>Sebelum menyetujui</h2>
            <ul className="notes">
              <li>Bandingkan ukuran luar dengan tempat alat ini akan dipakai.</li>
              <li>Cek posisi port, saklar, dan lubang di tabel tiap lembar.</li>
              {unsure > 0 && <li>{unsure} barang di toko belum pasti sama dengan gambar. Bandingkan di tabel di bawah lembar gambar.</li>}
              {d.unverified.length > 0 && <li>Ukur dulu barang yang sering berbeda antar penjual: {few(d.unverified.map((u) => p.components[u.component_id]?.short ?? u.name))}.</li>}
            </ul>
            <div className="actions col"><Btn kind="primary" busy={busy === 'ok'} disabled={!d.ok || p.job.state === 'running'} onClick={ok ? () => open('belanja') : approve}>{ok ? 'Buka daftar belanja' : 'Setujui, susun belanja'}</Btn>
              {ok && <p className="hint">Disetujui {date(p.approved.drawings)}.</p>}
              <Btn onClick={() => open('desain')}>Kembali ke desain</Btn></div></section>
          <section className="panel"><h2>Unduh gambar</h2><Files p={p} only={(f) => f.path.startsWith('gambar-teknik')} /></section>
        </aside>
      </div>
      <ItemDrawer {...stage} at={look} close={() => setLook(null)} />
    </div>
  );
}
