import { useEffect, useRef } from 'react';

/**
 * Diagram kabel dari server (SVG milik kita sendiri, bukan masukan pengguna mentah: semua teks sudah di-escape di sana).
 * Menyorot komponen berarti meredupkan kabel yang tidak menyentuhnya.
 */
export function Diagram({ svg, focus, onFocus, nets }: { svg: string; focus?: string | null; onFocus?: (ref: string | null) => void; nets?: string[] | null }) {
  const host = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = host.current;
    if (!el) return;
    el.innerHTML = svg;
    const pic = el.querySelector('svg');
    if (pic) pic.style.minWidth = `${Math.round(pic.viewBox.baseVal.width)}px`;          // tulisan tidak pernah lebih kecil dari 11 px
    const links = new Map<string, Set<string>>();
    // Kabel menyentuh balok bila salah satu ujungnya berada di tepi balok itu.
    const boxes = [...el.querySelectorAll<SVGGElement>('.block')].map((g) => { const r = g.querySelector('rect')!; return { ref: g.dataset.ref!, x: +r.getAttribute('x')!, y: +r.getAttribute('y')!, w: +r.getAttribute('width')!, h: +r.getAttribute('height')! }; });
    for (const w of el.querySelectorAll<SVGPathElement>('.wire')) {
      const [x, y] = w.getAttribute('d')!.slice(1).split('L')[0].split(' ').map(Number);
      const b = boxes.find((q) => (Math.abs(q.x - x) < 0.7 || Math.abs(q.x + q.w - x) < 0.7) && y > q.y && y < q.y + q.h);
      if (b) { if (!links.has(b.ref)) links.set(b.ref, new Set()); links.get(b.ref)!.add(w.dataset.net!); }
    }
    (el as any).links = links;
  }, [svg]);
  useEffect(() => {
    const el = host.current;
    if (!el) return;
    const links: Map<string, Set<string>> = (el as any).links ?? new Map();
    const on = nets?.length ? new Set(nets) : focus ? links.get(focus) ?? new Set<string>() : null;
    for (const w of el.querySelectorAll<SVGElement>('[data-net]')) w.classList.toggle('dim', !!on && !on.has(w.dataset.net!));
    for (const b of el.querySelectorAll<SVGElement>('.block')) {
      const mine = links.get(b.dataset.ref!);
      b.classList.toggle('on', b.dataset.ref === focus);
      b.classList.toggle('dim', !!on && b.dataset.ref !== focus && !(mine && [...mine].some((n) => on.has(n))));
    }
  }, [focus, nets, svg]);
  return (
    <div className="diagram-scroll" tabIndex={0} role="region" aria-label="Diagram pengkabelan, bisa digeser">
      <div className="diagram" ref={host}
        onPointerOver={(e) => onFocus?.((e.target as Element).closest<SVGElement>('.block')?.dataset.ref ?? null)} onPointerLeave={() => onFocus?.(null)} />
    </div>
  );
}
