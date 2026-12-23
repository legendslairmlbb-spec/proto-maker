import { Minus, Plus } from 'lucide-react';
import { useEffect, useRef, useState, type KeyboardEvent } from 'react';
import { Segmented, Switch } from './ui';
import type { Stage3D, ViewName } from './scene';

const VIEWS: { value: ViewName; label: string }[] = [{ value: 'iso', label: 'Serong' }, { value: 'front', label: 'Depan' }, { value: 'right', label: 'Kanan' }, { value: 'back', label: 'Belakang' }, { value: 'top', label: 'Atas' }];

export default function Viewer({ url, still, name, hidden, selected, onSelect, selectedLabel, cutAt }: { url: string; still: string; name: string; hidden: string[]; selected: string | null; onSelect: (n: string | null) => void; selectedLabel: string | null; cutAt: number }) {
  const host = useRef<HTMLDivElement>(null);
  const stage = useRef<Stage3D | null>(null);
  const [state, setState] = useState<'loading' | 'ready' | 'failed'>('loading');
  const [open, setOpen] = useState(0);
  const [cut, setCut] = useState(false);
  const [view, setView] = useState<ViewName>('iso');
  const pick = useRef(onSelect);
  pick.current = onSelect;

  useEffect(() => {
    let gone = false;
    setState('loading'); setOpen(0); setCut(false); setView('iso');
    void import('./scene').then(async ({ Stage3D }) => {
      if (gone || !host.current) return;
      try {
        const s = new Stage3D(host.current, (n) => pick.current(n));
        stage.current = s;
        await s.load(url);
        if (gone) return;
        s.setHidden(hidden);
        s.view('iso', false);
        setState('ready');
      } catch {
        if (!gone) setState('failed');
      }
    }).catch(() => { if (!gone) setState('failed'); });
    return () => { gone = true; stage.current?.dispose(); stage.current = null; };
  }, [url]);                                                       // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { if (state === 'ready') stage.current?.setHidden(hidden); }, [hidden, state]);
  useEffect(() => { if (state === 'ready') stage.current?.select(selected); }, [selected, state]);
  useEffect(() => { if (state === 'ready') stage.current?.setCut(cut, cutAt); }, [cut, cutAt, state]);

  const keys = (e: KeyboardEvent) => {
    const act: Record<string, [number, number, number]> = { ArrowLeft: [-15, 0, 1], ArrowRight: [15, 0, 1], ArrowUp: [0, -10, 1], ArrowDown: [0, 10, 1], '+': [0, 0, 0.8], '=': [0, 0, 0.8], '-': [0, 0, 1.25] };
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key === 'Escape') { onSelect(null); return; }
    const a = act[e.key];
    if (a) { e.preventDefault(); stage.current?.nudge(...a); }
  };
  return (
    <div className="viewer">
      <div className="viewer-stage" data-state={state}>
        <div className="viewer-canvas" ref={host} role="application" tabIndex={0} onKeyDown={keys} onPointerDownCapture={() => stage.current?.engage(true)} onFocus={() => stage.current?.engage(true)} onBlur={() => stage.current?.engage(false)}
          aria-label={`Model 3D ${name}. Tombol panah memutar, plus dan minus mengubah ukuran, seret untuk memutar bebas.`} />
        {state !== 'ready' && <img src={still} alt="" />}
        {state === 'failed' && <p className="viewer-note">Peramban ini tidak bisa menampilkan model 3D, jadi yang tampil adalah gambar diam.</p>}
        {selectedLabel && <p className="viewer-note">{selectedLabel}</p>}
        {state !== 'failed' && <div className="viewer-tools"><button type="button" className="icon-btn" aria-label="Perkecil model" onClick={() => stage.current?.nudge(0, 0, 1.25)}><Minus size={16} aria-hidden="true" /></button><button type="button" className="icon-btn" aria-label="Perbesar model" onClick={() => stage.current?.nudge(0, 0, 0.8)}><Plus size={16} aria-hidden="true" /></button></div>}
      </div>
      {state !== 'failed' && (
        <div className="viewer-bar">
          <Segmented label="Arah pandang" value={view} options={VIEWS} onChange={(v) => { setView(v); stage.current?.view(v); }} />
          <div className="slider"><button type="button" className="link" onClick={() => { const v = open > 0.5 ? 0 : 1; setOpen(v); stage.current?.setExplode(v, true); }}>{open > 0.5 ? 'Rapatkan' : 'Uraikan'}</button>
            <input type="range" min={0} max={100} value={Math.round(open * 100)} onChange={(e) => { const v = Number(e.target.value) / 100; setOpen(v); stage.current?.setExplode(v, false); }} aria-label="Jarak urai rakitan" /></div>
          <Switch label="Potong" checked={cut} onChange={setCut} />
        </div>
      )}
    </div>
  );
}
