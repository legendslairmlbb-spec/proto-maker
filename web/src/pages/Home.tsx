import { ArrowRight, Trash2 } from 'lucide-react';
import { useEffect, useState } from 'react';
import { ago, api, rupiah, size, useLoad, usePoll } from '../lib';
import { Link, useNav } from '../router';
import type { Project, ProjectRow } from '../types';
import { Bone, Btn, Drawer, Empty, Fault, useAction } from '../ui';

const EXAMPLES = [
  { label: 'Kipas meja surya', idea: 'Kipas angin meja portabel bertenaga surya, bisa dicas lewat USB-C, tahan 5 jam, maksimal 22 cm, budget 300 ribu, dicetak 3D' },
  { label: 'Penyiram tanaman', idea: 'Alat penyiram tanaman otomatis dengan sensor kelembapan tanah dan pompa, bisa dipantau lewat WiFi, tenaga surya, budget 350 ribu' },
  { label: 'Monitor suhu dinding', idea: 'Monitor suhu dan kelembapan ruangan yang dipasang di dinding, layar OLED, WiFi, colok adaptor 5V' },
  { label: 'Speaker Bluetooth', idea: 'Speaker Bluetooth portabel dengan baterai, dicas lewat USB-C, dicetak 3D' },
];
export const STAGES = [
  { id: 'spec', label: 'Spesifikasi' }, { id: 'components', label: 'Komponen' }, { id: 'design', label: 'Desain 3D' }, { id: 'drawings', label: 'Gambar teknik' }, { id: 'shopping', label: 'Belanja' }, { id: 'assembly', label: 'Rakit' },
];

function Thumb({ src }: { src: string | null }) {
  const [bad, setBad] = useState(false);
  return <span className="thumb">{src && !bad ? <img src={src} alt="" loading="lazy" onError={() => setBad(true)} /> : <span className="thumb-none">Belum ada bentuk</span>}</span>;
}

export function Home() {
  const { go } = useNav();
  const { data, error, loading, reload } = useLoad<ProjectRow[]>('/api/projects');
  const [idea, setIdea] = useState('');
  const [drop, setDrop] = useState<ProjectRow | null>(null);
  const { busy, run } = useAction();
  useEffect(() => { document.title = 'Proyek, Proto Maker'; }, []);
  usePoll(reload, 2500, !!data?.some((p) => p.running));
  const short = idea.trim().length > 0 && idea.trim().length < 8;
  const start = async () => {
    if (idea.trim().length < 8) return;
    const p = await run('new', () => api<Project>('/api/projects', 'POST', { idea }));
    if (p) go(`/proyek/${p.id}/spesifikasi`);
  };
  return (
    <div className="canvas home">
      <div className="title-row"><div><h1>Proyek</h1><p className="sub">Tulis idenya, setujui komponennya, lalu cetak dan rakit.</p></div></div>
      <form className="idea" onSubmit={(e) => { e.preventDefault(); void start(); }}>
        <label htmlFor="ide">Mau bikin apa?</label>
        <textarea id="ide" rows={3} maxLength={2000} value={idea} onChange={(e) => setIdea(e.target.value)} aria-describedby="ide-n" placeholder="Contoh: kipas meja portabel tenaga surya, maksimal 22 cm, budget 300 ribu"
          onKeyDown={(e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); void start(); } }} />
        <div className="idea-foot">
          <p id="ide-n" className="hint">{short ? 'Tambah sedikit lagi, minimal 8 huruf.' : 'Sebut ukuran, sumber daya, dan anggaran kalau sudah tahu. Yang belum jelas akan ditanyakan.'}</p>
          <Btn kind="primary" type="submit" busy={busy === 'new'} disabled={idea.trim().length < 8}>Mulai rancang</Btn>
        </div>
        <div className="examples"><span>Coba:</span>{EXAMPLES.map((e) => <button key={e.label} type="button" className="chip" onClick={() => { setIdea(e.idea); document.getElementById('ide')?.focus(); }}>{e.label}</button>)}</div>
      </form>

      <section aria-labelledby="daftar">
        <h2 id="daftar">Semua proyek{data ? ` (${data.length})` : ''}</h2>
        {error && <Fault text={error} retry={reload} />}
        {!data && loading && <ul className="projects">{[0, 1, 2].map((i) => <li key={i} className="project"><span className="thumb" /><div className="project-main"><Bone w="60%" h={16} /><Bone w="40%" h={12} /></div></li>)}</ul>}
        {data && !data.length && <Empty>Belum ada proyek. Tulis satu ide di atas, atau pilih salah satu contoh.</Empty>}
        {!!data?.length && (
          <ul className="projects">
            {data.map((p) => {
              const at = STAGES.findIndex((s) => s.id === p.stage);
              return (
                <li key={p.id} className="project">
                  <Link to={`/proyek/${p.id}`} className="project-link">
                    <Thumb src={p.cover} />
                    <span className="project-main">
                      <span className="project-name">{p.name}</span>
                      <span className="project-idea" title={p.idea}>{p.idea}</span>
                      <span className="stage-line"><span className="ticks" aria-hidden="true">{STAGES.map((s, i) => <i key={s.id} className={i < at || p.stage === 'assembly' ? 'done' : i === at ? 'now' : ''} />)}</span>{p.running ? 'Desain sedang dibuat' : STAGES[at]?.label}</span>
                    </span>
                    <span className="project-facts num">
                      <span><small>Ukuran</small>{p.size ? `${size(p.size)} mm` : '-'}</span>
                      <span><small>Total biaya</small>{p.total ? rupiah(p.total) : '-'}</span>
                      <span><small>Diubah</small>{ago(p.updated)}</span>
                    </span>
                    <ArrowRight size={16} aria-hidden="true" className="go" />
                  </Link>
                  <button type="button" className="icon-btn" aria-label={`Hapus proyek ${p.name}`} onClick={() => setDrop(p)}><Trash2 size={16} aria-hidden="true" /></button>
                </li>
              );
            })}
          </ul>
        )}
      </section>
      <Drawer center open={!!drop} onClose={() => setDrop(null)} title="Hapus proyek ini?">
        <p>“{drop?.name}” beserta {drop?.version ? `${drop.version} versi desain dan ` : ''}semua berkasnya akan dihapus dari komputer ini. Tindakan ini tidak bisa dibatalkan.</p>
        <div className="actions end"><Btn onClick={() => setDrop(null)}>Batal</Btn>
          <Btn kind="danger" busy={busy === 'del'} onClick={async () => { if (!drop) return; const ok = await run('del', () => api(`/api/projects/${drop.id}`, 'DELETE'), 'Proyek dihapus'); if (ok) { setDrop(null); void reload(); } }}>Hapus proyek</Btn></div>
      </Drawer>
    </div>
  );
}
