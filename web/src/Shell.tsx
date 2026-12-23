import { Boxes, FolderOpen, Menu, Settings, Store, X } from 'lucide-react';
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { ago, api, num, useLoad, usePoll } from './lib';
import { Link, useNav } from './router';
import type { Market, ProjectRow } from './types';

const NAV = [
  { to: '/', label: 'Proyek', icon: FolderOpen, on: (p: string) => p === '/' || p.startsWith('/proyek') },
  { to: '/komponen', label: 'Komponen', icon: Boxes, on: (p: string) => p.startsWith('/komponen') },
  { to: '/toko', label: 'Toko', icon: Store, on: (p: string) => p.startsWith('/toko') },
  { to: '/pengaturan', label: 'Pengaturan', icon: Settings, on: (p: string) => p.startsWith('/pengaturan') },
];
const PLACE: Record<string, string> = { spec: 'Spesifikasi', components: 'Komponen', design: 'Desain 3D', drawings: 'Gambar teknik', shopping: 'Belanja', assembly: 'Rakit' };

export function Logo() {
  return (
    <svg viewBox="0 0 32 32" width="26" height="26" aria-hidden="true"><rect width="32" height="32" rx="7" fill="var(--primary)" />
      <g fill="none" stroke="#fff" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d="M8 7v7M24 7v7M8.6 10.5h14.8M11.4 8.2 8.6 10.5l2.8 2.3M20.6 8.2l2.8 2.3-2.8 2.3" /><path d="M8 18h16v7H8z" /></g></svg>
  );
}

export function Shell({ children }: { children: ReactNode }) {
  const { path } = useNav();
  const [open, setOpen] = useState(false);
  const recent = useLoad<ProjectRow[]>('/api/projects');
  const [market, setMarket] = useState<Market | null>(null);
  const look = () => { void api<Market>('/api/market').then(setMarket).catch(() => setMarket(null)); };
  useEffect(look, []);
  usePoll(look, 20000, true);
  useEffect(() => { setOpen(false); void recent.reload(); }, [path]);      // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {                                                      // nama atau tahap proyek yang terbuka baru saja berubah
    const again = () => void recent.reload();
    addEventListener('proto-maker:proyek', again);
    return () => removeEventListener('proto-maker:proyek', again);
  }, [recent.reload]);
  useEffect(() => {
    if (!open) return;
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false); };
    addEventListener('keydown', esc);
    return () => removeEventListener('keydown', esc);
  }, [open]);
  const sheet = useRef<HTMLElement>(null);
  useLayoutEffect(() => {
    const el = sheet.current;
    if (!el) return;
    const fit = () => el.style.setProperty('--bar', `${el.offsetWidth - el.clientWidth - 2}px`);          // 2 px garis tepi
    fit();
    const o = new ResizeObserver(fit);
    o.observe(el);
    return () => o.disconnect();
  }, []);
  const here = NAV.find((n) => n.on(path));
  const blocked = market ? Object.keys(market.blocked) : [];
  const reading = !!market && (market.connected || market.apify.ready > 0);
  return (
    <div className="app">
      <a className="skip" href="#isi">Langsung ke isi</a>
      <header className="phonebar">
        <button type="button" className="icon-btn" aria-label={open ? 'Tutup menu' : 'Buka menu'} aria-expanded={open} onClick={() => setOpen(!open)}>{open ? <X size={20} aria-hidden="true" /> : <Menu size={20} aria-hidden="true" />}</button>
        <span>{here?.label ?? 'Proto Maker'}</span>
      </header>
      <nav className={`sidebar ${open ? 'open' : ''}`} aria-label="Menu utama">
        <Link to="/" className="brand"><Logo /><span>Proto Maker</span></Link>
        {NAV.map((n) => (
          <Link key={n.to} to={n.to} className="nav-item" aria-current={n.on(path) ? 'page' : undefined}>
            <n.icon size={16} strokeWidth={1.6} aria-hidden="true" /><span>{n.label}</span>
            {n.to === '/toko' && blocked.length > 0 && <span className="count">{blocked.some((x) => x !== 'apify') ? 'Perlu login' : 'Kredit habis'}</span>}
          </Link>
        ))}
        {!!recent.data?.length && (
          <>
            <p className="group-label">Terakhir dikerjakan</p>
            {recent.data.slice(0, 5).map((p) => (
              <Link key={p.id} to={`/proyek/${p.id}`} className="nav-project" aria-current={path.startsWith(`/proyek/${p.id}`) ? 'page' : undefined}>
                <span className="t">{p.name}</span><span className="s">{p.running ? 'Sedang dibuat' : PLACE[p.stage]}</span>
              </Link>
            ))}
          </>
        )}
        <Link to="/toko" className="bridge">
          <span className={`dot ${reading ? 'on' : ''}`} aria-hidden="true" />
          <span><b>{reading ? 'Pembaca toko aktif' : 'Pembaca toko belum aktif'}</b><small>{!market ? 'Memuat status' : reading ? (market.queued + market.running ? `${num(market.queued + market.running, 0)} pencarian antre` : market.apify.ready ? `Apify, ${num(market.apify.ready, 0)} key siap` : 'Chrome, menunggu tugas') : market.apify.keys ? 'Semua key Apify habis' : market.seen ? `Terakhir ${ago(market.seen)}` : 'Isi key Apify atau pasang ekstensi'}</small></span>
        </Link>
      </nav>
      <main id="isi" className="sheet" tabIndex={-1} ref={sheet}>{children}</main>
    </div>
  );
}
