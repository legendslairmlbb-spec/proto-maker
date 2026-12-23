import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type AnchorHTMLAttributes, type MouseEvent, type ReactNode } from 'react';

type Nav = { path: string; go: (to: string, replace?: boolean) => void };
const Ctx = createContext<Nav>({ path: '/', go: () => {} });

export function Router({ children }: { children: ReactNode }) {
  const [path, setPath] = useState(location.pathname);
  useEffect(() => {
    const on = () => setPath(location.pathname);
    addEventListener('popstate', on);
    return () => removeEventListener('popstate', on);
  }, []);
  const go = useCallback((to: string, replace = false) => {
    if (to !== location.pathname) history[replace ? 'replaceState' : 'pushState'](null, '', to);
    setPath(location.pathname);
    if (!replace) document.querySelector('.sheet')?.scrollTo(0, 0);
  }, []);
  // Pindah halaman memindahkan fokus ke isi supaya pembaca layar dan papan ketik tidak tertinggal di tempat lama.
  // Pindah tahap dalam proyek yang sama tidak, kecuali tombol yang ditekan ikut hilang.
  const before = useRef(path);
  useEffect(() => {
    const place = (p: string) => p.split('/').slice(1, 3).join('/');
    const moved = place(before.current) !== place(path);
    const same = before.current === path;
    before.current = path;
    if (same) return;
    const t = setTimeout(() => { if (moved || !document.activeElement || document.activeElement === document.body) document.getElementById('isi')?.focus({ preventScroll: true }); }, 60);
    return () => clearTimeout(t);
  }, [path]);
  const value = useMemo(() => ({ path, go }), [path, go]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export const useNav = () => useContext(Ctx);

export function Link({ to, onClick, ...rest }: { to: string } & AnchorHTMLAttributes<HTMLAnchorElement>) {
  const { go } = useNav();
  const click = (e: MouseEvent<HTMLAnchorElement>) => {
    onClick?.(e);
    if (e.defaultPrevented || e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    go(to);
  };
  return <a href={to} onClick={click} {...rest} />;
}
