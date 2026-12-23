import { useCallback, useEffect, useRef, useState } from 'react';

export class ApiError extends Error {
  constructor(message: string, public status: number) { super(message); }
}

/** Hanya dipakai `npm run dev`: mengganti jawaban server dengan data uji tekan (lihat dev/uji.ts). */
let bend: ((path: string, data: unknown) => unknown) | null = null;
export const setBend = (f: typeof bend) => { bend = f; };

export async function api<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  let r: Response;
  try {
    r = await fetch(path, { method, headers: body === undefined ? undefined : { 'content-type': 'application/json' }, body: body === undefined ? undefined : JSON.stringify(body) });
  } catch {
    throw new ApiError('Server Proto Maker tidak menjawab. Pastikan jendela programnya masih menyala.', 0);
  }
  const data = await r.json().catch(() => null);
  if (!r.ok) {
    const d = data?.detail;
    throw new ApiError(typeof d === 'string' ? d : Array.isArray(d) ? 'Isian belum sah. Periksa lagi kolomnya.' : `Permintaan gagal (${r.status})`, r.status);
  }
  return (import.meta.env.DEV && bend ? bend(path, data) : data) as T;
}

const idr = new Intl.NumberFormat('id-ID', { maximumFractionDigits: 0 });
export const rupiah = (v: number | null | undefined) => (v === null || v === undefined ? '-' : `Rp${idr.format(Math.round(v))}`);
export const num = (v: number | null | undefined, d = 1) => (v === null || v === undefined || Number.isNaN(v) ? '-' : new Intl.NumberFormat('id-ID', { maximumFractionDigits: d }).format(v));
export const usd = (v: number) => `$${new Intl.NumberFormat('id-ID', { minimumFractionDigits: 2, maximumFractionDigits: v > 0 && v < 0.01 ? 3 : 2 }).format(v)}`;
/** Ukuran penting komponen: 36 × 17 × 14, atau 65 × Ø18,4 untuk yang bulat. */
export const spec = (m: { mm: number; label: string }[]) => m.map((x) => `${x.label.startsWith('Diameter') ? 'Ø' : ''}${num(x.mm, 2)}`).join(' × ');
export const list = (w: string[]) => (w.length < 3 ? w.join(' dan ') : `${w.slice(0, -1).join(', ')}, dan ${w[w.length - 1]}`);
/** Beberapa nama pertama saja, sisanya disebut jumlahnya. */
export const few = (w: string[], n = 4) => (w.length <= n + 1 ? list(w) : `${w.slice(0, n).join(', ')}, dan ${w.length - n} lainnya`);
export const dims = (d: { w: number; h: number; d: number }) => `${num(d.w)} × ${num(d.h)} × ${num(d.d)}`;
export const size = (s: number[] | null | undefined) => (s ? s.map((v) => num(v, 0)).join(' × ') : '-');

const day = new Intl.DateTimeFormat('id-ID', { day: 'numeric', month: 'short', year: 'numeric' });
const clock = new Intl.DateTimeFormat('id-ID', { hour: '2-digit', minute: '2-digit' });
/** Angka dan satuannya tidak terpisah di ujung baris: "22 cm", "5 jam", "300 ribu". */
export const tied = (t: string) => t.replace(/(\d) (?=(?:mm|cm|m|jam|hari|menit|ribu|rb|juta|v|volt|w|watt|wp|a|ah|mah|persen)\b)/gi, '$1\u00a0');
export const date = (t: number | null | undefined) => (t ? day.format(t * 1000) : '-');
export const stamp = (t: number | null | undefined) => (t ? `${day.format(t * 1000)}, ${clock.format(t * 1000)}` : '-');

export function ago(t: number | null | undefined): string {
  if (!t) return 'belum pernah';
  const s = Date.now() / 1000 - t;
  if (s < 60) return 'baru saja';
  if (s < 3600) return `${Math.floor(s / 60)} menit lalu`;
  if (s < 86400) return `${Math.floor(s / 3600)} jam lalu`;
  if (s < 86400 * 14) return `${Math.floor(s / 86400)} hari lalu`;
  return date(t);
}
/** Lama pengerjaan dari menit: 40 menit, 2,2 jam. */
export const span = (min: number) => (min < 90 ? `${num(min, 0)} menit` : `${num(min / 60)} jam`);
export const bytes = (n: number) => (n < 1024 * 1024 ? `${num(n / 1024, 0)} KB` : `${num(n / 1024 / 1024, 1)} MB`);
export const sold = (n: number | null) => (n === null ? null : n >= 1000 ? `${num(n / 1000, 1)} rb terjual` : `${n} terjual`);

/** Muat data sekali, dengan status memuat, galat, dan muat ulang yang tidak mengosongkan layar. */
export function useLoad<T>(path: string | null) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const turn = useRef(0);
  const reload = useCallback(async () => {
    if (!path) return;
    const mine = ++turn.current;
    setLoading(true);
    try {
      const d = await api<T>(path);
      if (mine === turn.current) { setData(d); setError(null); }
    } catch (e) {
      if (mine === turn.current) setError((e as Error).message);
    } finally {
      if (mine === turn.current) setLoading(false);
    }
  }, [path]);
  useEffect(() => { void reload(); return () => { turn.current++; }; }, [reload]);
  return { data, error, loading, reload, setData };
}

export function usePoll(fn: () => void, ms: number, on: boolean) {
  const last = useRef(fn);
  last.current = fn;
  useEffect(() => {
    if (!on) return;
    const t = setInterval(() => { if (!document.hidden) last.current(); }, ms);
    return () => clearInterval(t);
  }, [ms, on]);
}

export function useStored<T>(key: string, initial: T): [T, (v: T) => void] {
  const [v, setV] = useState<T>(() => {
    try { const s = localStorage.getItem(key); return s ? (JSON.parse(s) as T) : initial; } catch { return initial; }
  });
  const save = useCallback((n: T) => { setV(n); try { localStorage.setItem(key, JSON.stringify(n)); } catch { /* penyimpanan penuh atau diblokir */ } }, [key]);
  return [v, save];
}

export function useMedia(q: string) {
  const [on, setOn] = useState(() => matchMedia(q).matches);
  useEffect(() => { const m = matchMedia(q); const f = () => setOn(m.matches); f(); m.addEventListener('change', f); return () => m.removeEventListener('change', f); }, [q]);
  return on;
}

export const reducedMotion = () => matchMedia('(prefers-reduced-motion: reduce)').matches;
