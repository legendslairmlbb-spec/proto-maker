import { Eye, EyeOff } from 'lucide-react';
import { lazy, Suspense, useEffect, useMemo, useState } from 'react';
import { api, bytes, few, num } from '../lib';
import type { StageProps } from '../pages/Project';
import { Link } from '../router';
import type { FileRef, Project, Round } from '../types';
import { Btn, Drawer, Fault, Mark, Pill } from '../ui';
import { CheckList } from './Components';

const Viewer = lazy(() => import('../Viewer'));

export function Files({ p, kinds, only }: { p: Project; kinds?: string[]; only?: (f: FileRef) => boolean }) {
  const list = (p.design?.files ?? []).filter((f) => (!kinds || kinds.includes(f.kind)) && (!only || only(f)));
  return <ul className="files">{list.map((f) => <li key={f.path}><a href={`${p.files_base}${f.path}?download=true`} download><span>{f.label}</span><small className="num">{f.kind}, {bytes(f.bytes)}</small></a></li>)}</ul>;
}

function Rounds({ rounds }: { rounds: Round[] }) {
  return (
    <ol className="rounds">{rounds.map((r, i) => (
      <li key={i}><Mark s={r.ok ? 'pass' : 'fail'} /><div><b>{r.by === 'llm' ? 'Perubahan oleh LLM' : r.by === 'critic' ? 'Penilaian visual' : r.changes.length ? r.changes.join('. ') : 'Rancangan pertama'}</b>
        <p>{r.ok ? 'Lolos semua pemeriksaan wajib.' : r.failed.map((f) => `${f.title}: ${f.detail}`).join(' ')}</p></div></li>
    ))}</ol>
  );
}

function Progress({ p, busy, cancel }: { p: Project; busy: boolean; cancel: () => void }) {
  const [now, setNow] = useState(Date.now() / 1000);
  useEffect(() => { const t = setInterval(() => setNow(Date.now() / 1000), 1000); return () => clearInterval(t); }, []);
  const steps = p.job.steps ?? [];
  const spent = Math.max(0, Math.round(now - (p.job.started ?? now)));
  return (
    <section className="panel progress" aria-labelledby="proses">
      <header><h2 id="proses">Desain sedang dibuat</h2><p className="meta num">{Math.floor(spent / 60)}:{String(spent % 60).padStart(2, '0')}</p></header>
      <ol aria-live="polite">{steps.map((s, i) => <li key={s.at + s.text} className={i === steps.length - 1 ? 'now' : ''}><span className="dot-step" aria-hidden="true" />{s.text}<small className="num">{i < steps.length - 1 ? `${num(steps[i + 1].at - s.at)} dtk` : ''}</small></li>)}</ol>
      <p className="hint">Biasanya selesai dalam satu sampai dua menit. Halaman ini boleh ditinggal.</p>
      <div className="actions"><Btn busy={busy} onClick={cancel}>Batalkan</Btn></div>
    </section>
  );
}

export function DesignStage({ p, meta, set, run, busy, open, justDone }: StageProps & { justDone: boolean }) {
  const d = p.design;
  const [pick, setPick] = useState<string | null>(null);
  const outside = useMemo(() => (d?.pieces ?? []).filter((x) => x.kind === 'external').map((x) => x.name), [d]);
  const [hidden, setHidden] = useState<string[]>(outside);
  useEffect(() => { setHidden(outside); setPick(null); }, [outside]);
  const [ask, setAsk] = useState('');
  const [codeOpen, setCodeOpen] = useState(false);
  const running = p.job.state === 'running';
  const start = async (body: object) => { const n = await run('design', () => api<Project>(`/api/projects/${p.id}/design`, 'POST', body)); if (n) { set(n); setAsk(''); setCodeOpen(false); } };
  const cancel = async () => { const n = await run('cancel', () => api<Project>(`/api/projects/${p.id}/cancel`, 'POST'), 'Pembuatan desain dibatalkan'); if (n) { set(n); if (!n.design) open('komponen'); } };
  const failed = p.job.state === 'failed';

  if (!d) {
    return running ? <Progress p={p} busy={busy === 'cancel'} cancel={cancel} /> : (
      <section className="panel narrow"><h2>{failed ? 'Desain belum berhasil' : 'Belum ada desain'}</h2>
        {failed && <Fault text={p.job.error ?? 'Pembuatan desain gagal.'} />}
        {!!p.job.rounds?.length && <Rounds rounds={p.job.rounds} />}
        <div className="actions"><Btn onClick={() => open('spesifikasi')}>Ubah spesifikasi</Btn><Btn onClick={() => open('komponen')}>Ganti komponen</Btn><Btn kind="primary" busy={busy === 'design'} onClick={() => start({})}>{failed ? 'Coba lagi' : 'Buat desain'}</Btn></div></section>
    );
  }
  const piece = d.pieces.find((x) => x.name === pick);
  const printed = Object.entries(d.facts.prints);
  return (
    <div className="stack">
      {failed && <Fault text={p.job.error ?? 'Pembuatan desain gagal.'} />}
      {justDone && d.ok && <div className="notice ok" role="status"><p>Desain v{p.version} selesai dalam {num(p.job.seconds ?? d.seconds, 0)} detik dan lolos {d.counts.pass} pemeriksaan.</p></div>}
      <div className="grid top">
        <div className="span-8 stack">
          <section className="panel flush" aria-label="Model 3D">
            {running ? <Progress p={p} busy={busy === 'cancel'} cancel={cancel} /> : (
              <Suspense fallback={<div className="viewer"><div className="viewer-stage"><img src={`${p.files_base}${d.images.iso}`} alt="" /></div></div>}>
                <Viewer url={`${p.files_base}${d.model}`} still={`${p.files_base}${d.images.iso}`} name={p.name} hidden={hidden} selected={pick} onSelect={setPick} selectedLabel={piece ? piece.label : null} cutAt={d.cut_x + 0.5} />
              </Suspense>
            )}
          </section>
          <section className="panel" aria-labelledby="bagian">
            <header><h2 id="bagian">Bagian</h2><p className="meta">Pilih untuk menyorot di model, tombol mata untuk menyembunyikan.</p></header>
            <ul className="pieces">{d.pieces.map((x) => {
              const off = hidden.includes(x.name);
              return <li key={x.name} className={pick === x.name ? 'on' : ''}>
                <button type="button" className="piece" aria-pressed={pick === x.name} onClick={() => setPick(pick === x.name ? null : x.name)}><span>{x.label}</span><small>{x.kind === 'printed' ? (p.spec.fabrication === '3d_print' ? 'Dicetak' : 'Dipotong') : x.kind === 'external' ? 'Di luar casing' : 'Komponen'}</small></button>
                <button type="button" className="icon-btn" aria-label={`${off ? 'Tampilkan' : 'Sembunyikan'} ${x.label}`} aria-pressed={!off} onClick={() => setHidden(off ? hidden.filter((h) => h !== x.name) : [...hidden, x.name])}>{off ? <EyeOff size={16} aria-hidden="true" /> : <Eye size={16} aria-hidden="true" />}</button>
              </li>;
            })}</ul>
          </section>
        </div>
        <aside className="span-4 stack">
          <section className="panel" aria-labelledby="periksa">
            <header><h2 id="periksa">Bisa dibuat?</h2><p className="meta">{d.counts.fail ? `${d.counts.fail} gagal` : `${d.counts.pass} dari ${d.checks.length} lulus`}</p></header>
            <CheckList checks={d.checks} limit={5} />
          </section>
          <div className="actions col">
            {d.ok ? <Btn kind="primary" disabled={running} onClick={() => open('gambar')}>Lihat gambar teknik</Btn> : <Btn kind="primary" onClick={() => open('spesifikasi')}>Longgarkan spesifikasi</Btn>}
            {!!d.unverified.length && <p className="hint">Sebelum mencetak, ukur dulu barang yang sering berbeda antar penjual: {few(d.unverified.map((u) => p.components[u.component_id]?.short ?? u.name))}.</p>}
          </div>
          <section className="panel" aria-labelledby="bentuk"><h2 id="bentuk">Ubah bentuknya</h2>
            {meta.llm.enabled ? (
              <form onSubmit={(e) => { e.preventDefault(); if (ask.trim()) void start({ request: ask }); }}>
                <div className="field"><label htmlFor="ubah">Perintah perubahan</label><textarea id="ubah" className="input" rows={3} maxLength={1200} value={ask} onChange={(e) => setAsk(e.target.value)} placeholder="Contoh: tambahkan celah udara di sisi kiri" /></div>
                <div className="actions"><Btn type="submit" busy={busy === 'design'} disabled={!ask.trim() || running}>Jalankan perubahan</Btn><button type="button" className="link" onClick={() => setCodeOpen(true)}>Buka kode desain</button></div>
              </form>
            ) : <><p className="sub">Perubahan lewat kalimat butuh LLM, hubungkan di <Link to="/pengaturan">Pengaturan</Link>. Tanpa itu, bentuk diubah dari spesifikasi atau kodenya.</p>
              <div className="actions"><button type="button" className="link" onClick={() => setCodeOpen(true)}>Buka kode desain</button></div></>}
            {d.custom_code && <p className="hint"><Pill>Kode diubah</Pill></p>}
          </section>
        </aside>
      </div>
      <div className="grid">
        <section className="panel span-6"><h2>{p.spec.fabrication === '3d_print' ? 'Berkas cetak dan CAD' : 'Berkas potong dan CAD'}</h2>
          {p.spec.fabrication === '3d_print' && <dl className="facts">{printed.map(([k, v]) => <div key={k}><dt>{d.pieces.find((x) => x.name === k)?.label ?? k}</dt><dd className="num">{num(v.mass_g, 0)} g, {num(v.hours)} jam</dd></div>)}</dl>}
          {d.laser && <dl className="facts"><div><dt>Panjang garis potong</dt><dd className="num">{num(d.laser.cut_m)} m</dd></div><div><dt>Luas bahan</dt><dd className="num">{num(d.laser.area_cm2, 0)} cm²</dd></div></dl>}
          <Files p={p} only={(f) => ['STL', 'STEP'].includes(f.kind) || f.path.startsWith('potong')} /></section>
        <section className="panel span-6"><h2>Catatan perbaikan otomatis</h2><p className="sub">Setiap putaran menghitung ulang tata letak, membangun model, lalu memeriksanya.</p><Rounds rounds={d.rounds} />
          {d.critique && <p className="hint">Penilaian visual: {d.critique.summary}</p>}{!!d.notes.length && <ul className="notes">{d.notes.map((n) => <li key={n}>{n}</li>)}</ul>}</section>
      </div>
      <CodeDrawer open={codeOpen} onClose={() => setCodeOpen(false)} p={p} busy={busy === 'design'} start={start} />
    </div>
  );
}

function CodeDrawer({ open, onClose, p, busy, start }: { open: boolean; onClose: () => void; p: Project; busy: boolean; start: (b: object) => Promise<void> }) {
  const [text, setText] = useState<string | null>(null);
  const [params, setParams] = useState<string>('');
  const [error, setError] = useState<string | null>(null);
  const [first, setFirst] = useState('');
  useEffect(() => {
    if (!open) return;
    setText(null); setError(null);
    Promise.all([fetch(`${p.files_base}desain.py`), fetch(`${p.files_base}parameter.json`)]).then(async ([a, b]) => {
      if (!a.ok || !b.ok) throw new Error('Berkas kode tidak ditemukan');
      const t = await a.text(); setText(t); setFirst(t); setParams(await b.text());
    }).catch((e) => setError((e as Error).message));
  }, [open, p.files_base]);
  return (
    <Drawer open={open} onClose={onClose} wide title="Kode desain">
      <p className="sub">Kode membaca semua ukuran dari parameter, jadi mengganti komponen tidak mengubah kode ini. Hanya build123d dan math yang boleh dipakai.</p>
      {error && <Fault text={error} />}
      {text !== null && <><label htmlFor="kode" className="sr">Kode Python</label><textarea id="kode" className="code" spellCheck={false} value={text} onChange={(e) => setText(e.target.value)} /></>}
      <details><summary>Parameter (JSON)</summary><pre className="code">{params}</pre></details>
      <div className="actions end">{p.design?.custom_code && <Btn onClick={() => start({ reset_code: true })}>Kembali ke kode bawaan</Btn>}<Btn kind="primary" busy={busy} disabled={text === null || text === first} onClick={() => start({ code: text })}>Bangun dengan kode ini</Btn></div>
    </Drawer>
  );
}
