import { AlertTriangle, Check, ChevronDown, Info, X } from 'lucide-react';
import { createContext, useCallback, useContext, useEffect, useId, useRef, useState, type ButtonHTMLAttributes, type ReactNode } from 'react';

/* ------------------------------------------------------------ tombol */
type BtnProps = ButtonHTMLAttributes<HTMLButtonElement> & { kind?: 'primary' | 'plain' | 'ghost' | 'danger'; busy?: boolean; small?: boolean };
export function Btn({ kind = 'plain', busy, small, className = '', children, disabled, ...rest }: BtnProps) {
  return (
    <button type="button" className={`btn ${kind} ${small ? 'small' : ''} ${className}`} aria-busy={busy || undefined} disabled={disabled || busy} {...rest}>
      {busy && <span className="spin" aria-hidden="true" />}
      {children}
    </button>
  );
}

/* ------------------------------------------------------------ status */
export function Mark({ s }: { s: 'pass' | 'info' | 'warn' | 'fail' }) {
  const I = { pass: Check, info: Info, warn: AlertTriangle, fail: X }[s];
  const label = { pass: 'Lulus', info: 'Catatan', warn: 'Perlu perhatian', fail: 'Gagal' }[s];
  return <span className={`mark ${s}`}><I size={14} strokeWidth={2} aria-hidden="true" /><span className="sr">{label}</span></span>;
}

export function Pill({ tone = 'neutral', children }: { tone?: 'neutral' | 'pos' | 'neg' | 'warn'; children: ReactNode }) {
  return <span className={`pill ${tone}`}>{children}</span>;
}

/* ------------------------------------------------------------ garis ukur: nilai dibanding batasnya, digambar seperti ukuran di gambar teknik */
export function DimLine({ value, limit, label, limitLabel, lowerIsBad = false, hint }: { value: number; limit: number | null; label: string; limitLabel?: string; lowerIsBad?: boolean; hint?: string }) {
  const top = Math.max(value, limit ?? 0, 1e-9);
  const w = Math.max(2, (value / top) * 100);
  const lw = limit ? (limit / top) * 100 : 0;
  const bad = limit !== null && (lowerIsBad ? value < limit * 0.95 : value > limit * 1.0001);
  return (
    <div className={`dimline ${bad ? 'bad' : ''}`}>
      <div className={`dl ${w < 42 ? 'out' : ''}`} style={{ width: `${w}%` }}><span>{label}</span></div>
      {limit !== null && <div className={`dl limit ${lw < 42 ? 'out' : ''}`} style={{ width: `${lw}%` }}><span>{limitLabel}</span></div>}
      {hint && <p className="hint">{hint}</p>}
    </div>
  );
}

/* ------------------------------------------------------------ isian */
export function Field({ label, hint, error, children, unit }: { label: string; hint?: string; error?: string; unit?: string; children: (id: string, describe: string | undefined) => ReactNode }) {
  const id = useId();
  const note = error || hint;
  return (
    <div className="field">
      <label htmlFor={id}>{label}{unit && <small> ({unit})</small>}</label>
      {children(id, note ? `${id}-n` : undefined)}
      {note && <p id={`${id}-n`} className={error ? 'hint err' : 'hint'}>{note}</p>}
    </div>
  );
}

export function NumberInput({ value, onChange, min, max, step = 1, id, describe, placeholder }: { value: number | null; onChange: (v: number | null) => void; min?: number; max?: number; step?: number; id?: string; describe?: string; placeholder?: string }) {
  const [text, setText] = useState(value === null ? '' : String(value).replace('.', ','));
  const mine = useRef(value);
  useEffect(() => { if (value !== mine.current) { mine.current = value; setText(value === null ? '' : String(value).replace('.', ',')); } }, [value]);
  return (
    <input id={id} aria-describedby={describe} className="input num" inputMode="decimal" value={text} placeholder={placeholder} data-min={min} data-max={max} data-step={step}
      onChange={(e) => {
        const t = e.target.value.replace(/[^\d.,]/g, '');
        setText(t);
        const n = t === '' ? null : Number(t.replace(/\.(?=\d{3}(\D|$))/g, '').replace(',', '.'));
        if (n === null || !Number.isNaN(n)) { mine.current = n; onChange(n); }
      }} />
  );
}

export function Segmented<T extends string>({ value, options, onChange, label }: { value: T; options: { value: T; label: string }[]; onChange: (v: T) => void; label: string }) {
  return (
    <div className="segmented" role="group" aria-label={label}>
      {options.map((o) => <button key={o.value} type="button" aria-pressed={o.value === value} onClick={() => onChange(o.value)}>{o.label}</button>)}
    </div>
  );
}

export function Switch({ checked, onChange, label }: { checked: boolean; onChange: (v: boolean) => void; label: string }) {
  return <label className="switch-row"><span>{label}</span><input type="checkbox" role="switch" className="switch" checked={checked} onChange={(e) => onChange(e.target.checked)} /></label>;
}

export function Select({ value, onChange, options, id, label }: { value: string; onChange: (v: string) => void; options: { value: string; label: string }[]; id?: string; label?: string }) {
  return (
    <span className="select">
      <select id={id} aria-label={label} className="input" value={value} onChange={(e) => onChange(e.target.value)}>{options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</select>
      <ChevronDown size={14} aria-hidden="true" />
    </span>
  );
}

/** Gambar hiasan dengan kotak polos sebagai pengganti kalau berkasnya tidak ada. */
export function Pic({ src, size, big, lazy = true }: { src: string | null | undefined; size: number; big?: boolean; lazy?: boolean }) {
  const [bad, setBad] = useState<string | null>(null);
  return src && bad !== src ? <img src={src} alt="" width={size} height={size} loading={lazy ? 'lazy' : undefined} onError={() => setBad(src)} /> : <span className={`no-media ${big ? 'big' : ''}`} aria-hidden="true" />;
}

/* ------------------------------------------------------------ keadaan kosong, memuat, dan galat */
export const Empty = ({ children }: { children: ReactNode }) => <div className="empty">{children}</div>;
export const Bone = ({ w = '100%', h = 14 }: { w?: number | string; h?: number }) => <span className="skeleton" style={{ width: w, height: h }} />;
export function Fault({ text, retry }: { text: string; retry?: () => void }) {
  return <div className="fault" role="alert"><X size={16} aria-hidden="true" /><p>{text}</p>{retry && <button type="button" className="link" onClick={retry}>Coba lagi</button>}</div>;
}

/* ------------------------------------------------------------ laci dan dialog */
export function Drawer({ open, onClose, title, children, wide, center }: { open: boolean; onClose: () => void; title: string; children: ReactNode; wide?: boolean; center?: boolean }) {
  const ref = useRef<HTMLDialogElement>(null);
  const id = useId();
  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) d.showModal();
    if (!open && d.open) d.close();
  }, [open]);
  return (
    <dialog ref={ref} className={`${center ? 'modal' : 'drawer'} ${wide ? 'wide' : ''}`} aria-labelledby={id} onClose={onClose} onCancel={onClose}
      onPointerDown={(e) => { if (e.target === ref.current) onClose(); }}>
      {open && (
        <div className="drawer-in">
          <header><h2 id={id}>{title}</h2><button type="button" className="icon-btn" onClick={onClose} aria-label="Tutup"><X size={18} aria-hidden="true" /></button></header>
          <div className="drawer-body">{children}</div>
        </div>
      )}
    </dialog>
  );
}

/* ------------------------------------------------------------ pesan singkat */
type Toast = { id: number; text: string; bad: boolean };
const ToastCtx = createContext<(text: string, bad?: boolean) => void>(() => {});
export const useToast = () => useContext(ToastCtx);
export function Toaster({ children }: { children: ReactNode }) {
  const [list, setList] = useState<Toast[]>([]);
  const next = useRef(1);
  const push = useCallback((text: string, bad = false) => {
    const id = next.current++;
    setList((l) => [...l.slice(-2), { id, text, bad }]);
    setTimeout(() => setList((l) => l.filter((t) => t.id !== id)), bad ? 7000 : 3600);
  }, []);
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="toasts" role="status" aria-live="polite">
        {list.map((t) => <div key={t.id} className={`toast ${t.bad ? 'bad' : ''}`}><span>{t.text}</span><button type="button" aria-label="Tutup pesan" onClick={() => setList((l) => l.filter((x) => x.id !== t.id))}><X size={14} aria-hidden="true" /></button></div>)}
      </div>
    </ToastCtx.Provider>
  );
}

/** Jalankan aksi dengan status sibuk dan pesan galat yang seragam. */
export function useAction() {
  const toast = useToast();
  const [busy, setBusy] = useState<string | null>(null);
  const run = useCallback(async <T,>(key: string, fn: () => Promise<T>, done?: string): Promise<T | undefined> => {
    setBusy(key);
    try {
      const r = await fn();
      if (done) toast(done);
      return r;
    } catch (e) {
      toast((e as Error).message, true);
      return undefined;
    } finally {
      setBusy(null);
    }
  }, [toast]);
  return { busy, run };
}

export function Copy({ text, label = 'Salin' }: { text: string; label?: string }) {
  const [ok, setOk] = useState(false);
  return <Btn small onClick={async () => { try { await navigator.clipboard.writeText(text); setOk(true); setTimeout(() => setOk(false), 1600); } catch { /* peramban menolak akses papan klip */ } }}>{ok ? 'Tersalin' : label}</Btn>;
}
