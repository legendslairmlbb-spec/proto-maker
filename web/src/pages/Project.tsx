import { Check, Download, Lock } from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { api, date, num, rupiah, size, tied, useLoad, usePoll } from '../lib';
import { useNav } from '../router';
import { Assembly } from '../stages/Assembly';
import { Components } from '../stages/Components';
import { DesignStage } from '../stages/Design';
import { Drawings } from '../stages/Drawings';
import { Shopping } from '../stages/Shopping';
import { SpecStage } from '../stages/Spec';
import type { Meta, Project } from '../types';
import { Bone, Fault, Select, useAction } from '../ui';

const TABS = [
  { slug: 'spesifikasi', label: 'Spesifikasi' }, { slug: 'komponen', label: 'Komponen' }, { slug: 'desain', label: 'Desain 3D' }, { slug: 'gambar', label: 'Gambar teknik' }, { slug: 'belanja', label: 'Belanja' }, { slug: 'rakit', label: 'Rakit' },
] as const;
type Tab = (typeof TABS)[number]['slug'];
export type StageProps = { p: Project; meta: Meta; set: (p: Project) => void; run: ReturnType<typeof useAction>['run']; busy: string | null; open: (tab: Tab) => void };

/** Alasan sebuah tahap belum bisa dibuka, atau null kalau sudah bisa. */
function locked(p: Project, t: Tab): string | null {
  if (t === 'komponen' && !p.plan) return 'Lengkapi spesifikasi dulu';
  if (t === 'desain' && !p.design && !p.approved.components && p.job.state !== 'running') return 'Setujui komponen dulu';
  if (t === 'gambar' && !p.design) return 'Muncul setelah desain 3D selesai';
  if ((t === 'belanja' || t === 'rakit') && !p.design) return 'Muncul setelah desain 3D selesai';
  if ((t === 'belanja' || t === 'rakit') && !p.approved.drawings) return 'Setujui gambar teknik dulu';
  return null;
}
function finished(p: Project, t: Tab): boolean {
  if (t === 'spesifikasi') return !!p.plan;
  if (t === 'komponen') return !!p.approved.components;
  if (t === 'desain') return !!p.design?.ok && p.job.state !== 'running' && !!p.approved.components;
  return t === 'gambar' && !!p.approved.drawings;
}
const LANDING: Record<string, Tab> = { spec: 'spesifikasi', components: 'komponen', design: 'desain', drawings: 'desain', shopping: 'belanja', assembly: 'rakit' };

export function ProjectPage({ id, tab, meta }: { id: string; tab?: string; meta: Meta }) {
  const { go } = useNav();
  const { data: p, error, setData, reload } = useLoad<Project>(`/api/projects/${id}`);
  const { busy, run } = useAction();
  const [fresh, setFresh] = useState(0);                     // versi yang baru saja selesai dibuat selama halaman ini terbuka
  const last = useRef<string | undefined>(undefined);
  const running = p?.job.state === 'running';
  usePoll(async () => {
    try {
      const j = await api<{ job: Project['job']; stage: string; updated: number }>(`/api/projects/${id}/job`);
      if (j.job.state === 'running') setData((o) => (o ? { ...o, job: j.job } : o)); else await reload();
    } catch { /* server sedang sibuk; dicoba lagi di putaran berikutnya */ }
  }, 900, !!running);
  useEffect(() => { if (p) document.title = `${p.name}, Proto Maker`; }, [p?.name]);                       // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (p) dispatchEvent(new Event('proto-maker:proyek')); }, [p?.stage, p?.name, p?.job.state]);       // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (last.current === 'running' && p?.job.state === 'done') setFresh(p.version); last.current = p?.job.state; }, [p?.job.state, p?.version]);
  const open = useCallback((t: Tab) => go(`/proyek/${id}/${t}`), [go, id]);

  if (error && !p) return <div className="canvas"><Fault text={error} retry={reload} /></div>;
  if (!p) return <div className="canvas"><div className="etiket"><Bone w={320} h={22} /></div><Bone w="100%" h={36} /><div className="bones"><Bone h={360} /><Bone h={360} /></div></div>;

  const wanted = TABS.find((t) => t.slug === tab)?.slug ?? LANDING[p.stage] ?? 'spesifikasi';
  const now: Tab = locked(p, wanted) ? (LANDING[p.stage] && !locked(p, LANDING[p.stage]) ? LANDING[p.stage] : 'spesifikasi') : wanted;
  const props: StageProps = { p, meta, set: setData, run, busy, open };
  const f = p.design?.facts;
  return (
    <div className="canvas">
      <header className={`etiket ${now === 'spesifikasi' ? '' : 'brief'}`}>
        <div className="etiket-name">
          {p.design && <img src={`${p.files_base}gambar/cover.png`} alt="" width={72} height={72} />}
          <div><h1>{p.name}</h1><p>{tied(p.spec.summary)}</p></div>
        </div>
        <dl>
          <div><dt>Ukuran</dt><dd className="num">{f ? <>{size(f.size)} <small>mm</small></> : '-'}</dd></div>
          <div><dt>Berat jadi</dt><dd className="num">{f ? <>{num(f.mass_g, 0)} <small>g</small></> : '-'}</dd></div>
          <div><dt>Total biaya</dt><dd className="num">{p.bom ? rupiah(p.bom.total) : p.plan ? <>{rupiah(p.plan.cost_electronics)} <small>elektronik</small></> : '-'}</dd></div>
          <div><dt>{p.versions.length > 1 ? <label htmlFor="versi">Versi</label> : 'Versi'}</dt>
            <dd>{p.versions.length > 1
              ? <Select id="versi" value={String(p.version)} options={[...p.versions].reverse().map((v) => ({ value: String(v.n), label: `v${v.n}, ${date(v.at)}` }))} onChange={(v) => { void run('restore', () => api<Project>(`/api/projects/${id}/restore/${v}`, 'POST'), `Versi ${v} dibuka`).then((n) => { if (n) { setData(n); open('desain'); } }); }} />
              : p.version ? <>v{p.version} <small>{date(p.versions[0]?.at)}</small></> : 'Belum ada'}
              {p.design && <a className="get" href={`/api/projects/${id}/zip`} download aria-label="Unduh semua berkas versi ini"><Download size={16} aria-hidden="true" /></a>}</dd></div>
        </dl>
      </header>
      <div className="tabs-row">
        <nav className="tabs" aria-label="Tahap proyek">
          {TABS.map((t) => {
            const why = locked(p, t.slug);
            return (
              <button key={t.slug} type="button" aria-current={t.slug === now ? 'step' : undefined} disabled={!!why} title={why ?? undefined} onClick={() => open(t.slug)}>
                {finished(p, t.slug) ? <Check size={14} aria-label="selesai" /> : why ? <Lock size={12} aria-hidden="true" /> : null}{t.label}
              </button>
            );
          })}
        </nav>
        {p.design && <a className="btn ghost" href={`/api/projects/${id}/zip`} download><Download size={16} aria-hidden="true" />Unduh semua</a>}
      </div>
      {now === 'spesifikasi' && <SpecStage {...props} />}
      {now === 'komponen' && <Components {...props} />}
      {now === 'desain' && <DesignStage {...props} justDone={fresh > 0 && fresh === p.version} />}
      {now === 'gambar' && <Drawings {...props} />}
      {now === 'belanja' && <Shopping {...props} />}
      {now === 'rakit' && <Assembly {...props} />}
    </div>
  );
}
