import { useMemo, useState } from 'react';
import { api, tied } from '../lib';
import type { StageProps } from '../pages/Project';
import type { Project, Spec } from '../types';
import { Btn, Field, NumberInput, Segmented, Select, Switch } from '../ui';

const GRILLES = [{ value: 'rings', label: 'Cincin' }, { value: 'honeycomb', label: 'Sarang lebah' }, { value: 'bars', label: 'Garis' }];
const BODY = ['#e9e6df', '#f2f3f3', '#c9d3cb', '#b9c4d0', '#3a3f42', '#1f2224'];
const ACCENT = ['#2f3437', '#1f5f4a', '#1f5fa8', '#9a3b2e', '#c08a1e', '#e8e8e6'];

export function SpecStage({ p, meta, set, run, busy, open }: StageProps) {
  const [s, setS] = useState<Spec>(p.spec);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const L = meta.labels;
  const patch = (x: Partial<Spec>) => setS((o) => ({ ...o, ...x }));
  const change = useMemo(() => Object.fromEntries((Object.keys(s) as (keyof Spec)[]).filter((k) => JSON.stringify(s[k]) !== JSON.stringify(p.spec[k])).map((k) => [k, s[k]])), [s, p.spec]);
  const dirty = Object.keys(change).length > 0;
  const kinds = new Set(s.functions.map((f) => f.kind));
  const fan = s.functions.find((f) => f.kind === 'airflow');
  const asking = p.questions.length > 0;

  const toggle = (k: string) => patch({ functions: kinds.has(k) ? s.functions.filter((f) => f.kind !== k) : [...s.functions, { kind: k, params: k === 'airflow' ? { size_mm: 120 } : {} }] });
  const source = (k: string) => {
    const has = s.sources.includes(k);
    let next = has ? s.sources.filter((x) => x !== k) : [...s.sources, k];
    if (!has && k === 'solar' && !next.includes('battery')) next = [...next, 'battery'];
    patch({ sources: next });
  };
  const save = async () => {
    const n = await run('spec', () => api<Project>(`/api/projects/${p.id}/spec`, 'PATCH', { change, answers: asking ? answers : null }));
    if (n) { set(n); if (n.plan) open('komponen'); }
  };
  const blocked = !s.functions.length ? 'Pilih minimal satu fungsi.' : !s.sources.length ? 'Pilih minimal satu sumber daya.' : null;

  return (
    <div className="grid top">
      <div className="span-8 stack">
        {asking && (
          <section className="panel" aria-labelledby="tanya">
            <h2 id="tanya">{p.questions.length === 1 ? 'Satu hal lagi yang menentukan hasilnya' : `${p.questions.length} hal lagi yang menentukan hasilnya`}</h2>
            <p className="sub">Boleh dilewati. Yang tidak dijawab memakai pilihan yang sudah ditandai.</p>
            {p.questions.map((q) => (
              <fieldset key={q.id} className="question">
                <legend>{q.title}</legend>
                <p className="hint">{q.why}</p>
                <div className="choices">
                  {q.options.map((o) => (
                    <label key={o.value} className="choice"><input type="radio" name={q.id} value={o.value} checked={(answers[q.id] ?? q.default) === o.value} onChange={() => setAnswers({ ...answers, [q.id]: o.value })} />
                      <span><b>{o.label}</b><small>{o.note}</small></span></label>
                  ))}
                </div>
              </fieldset>
            ))}
          </section>
        )}
        <section className="panel" aria-labelledby="isi-spek">
          <h2 id="isi-spek">Spesifikasi</h2>
          <fieldset className="group"><legend>Fungsi</legend>
            <div className="checks">{Object.entries(L.functions).map(([k, v]) => <label key={k} className="check"><input type="checkbox" checked={kinds.has(k)} onChange={() => toggle(k)} /><span>{v}</span></label>)}</div>
          </fieldset>
          <fieldset className="group"><legend>Sumber daya</legend>
            <div className="checks">{Object.entries(L.sources).map(([k, v]) => <label key={k} className="check"><input type="checkbox" checked={s.sources.includes(k)} onChange={() => source(k)} /><span>{v}</span></label>)}</div>
          </fieldset>
          <div className="fields three">
            <Field label="Lebar maksimal" unit="mm" hint="Kosong berarti bebas">{(id, d) => <NumberInput id={id} describe={d} value={s.max_dims?.w ?? null} onChange={(v) => patch({ max_dims: v ? { w: v, h: s.max_dims?.h ?? v, d: s.max_dims?.d ?? v } : null })} />}</Field>
            <Field label="Tinggi maksimal" unit="mm">{(id) => <NumberInput id={id} value={s.max_dims?.h ?? null} onChange={(v) => patch({ max_dims: v ? { w: s.max_dims?.w ?? v, h: v, d: s.max_dims?.d ?? v } : null })} />}</Field>
            <Field label="Tebal maksimal" unit="mm">{(id) => <NumberInput id={id} value={s.max_dims?.d ?? null} onChange={(v) => patch({ max_dims: v ? { w: s.max_dims?.w ?? v, h: s.max_dims?.h ?? v, d: v } : null })} />}</Field>
            <Field label="Anggaran" unit="Rp" hint="Termasuk perkiraan ongkir">{(id, d) => <NumberInput id={id} describe={d} value={s.budget} onChange={(v) => patch({ budget: v })} />}</Field>
            <Field label="Menyala sekali cas" unit="jam">{(id) => <NumberInput id={id} value={s.runtime_h} onChange={(v) => patch({ runtime_h: v })} />}</Field>
            {fan && <Field label="Diameter kipas" unit="mm">{(id) => <Select id={id} value={String(fan.params.size_mm ?? 120)} options={['40', '80', '92', '120'].map((v) => ({ value: v, label: v }))} onChange={(v) => patch({ functions: s.functions.map((f) => (f.kind === 'airflow' ? { ...f, params: { ...f.params, size_mm: Number(v) } } : f)) })} />}</Field>}
          </div>
          <div className="fields three">
            <Field label="Dipakai di">{(id) => <Select id={id} value={s.environment} options={Object.entries(L.environment).map(([value, label]) => ({ value, label }))} onChange={(v) => patch({ environment: v })} />}</Field>
            <Field label="Posisi">{(id) => <Select id={id} value={s.pose} options={Object.entries(L.pose).map(([value, label]) => ({ value, label }))} onChange={(v) => patch({ pose: v })} />}</Field>
            <Field label="Cara buat casing">{(id) => <Select id={id} value={s.fabrication} options={Object.entries(L.fabrication).map(([value, label]) => ({ value, label }))} onChange={(v) => patch({ fabrication: v })} />}</Field>
          </div>
          <div className="switches"><Switch label="Terhubung WiFi" checked={s.wifi} onChange={(v) => patch({ wifi: v })} />{s.fabrication === '3d_print' && <Switch label="Punya pegangan" checked={s.handle} onChange={(v) => patch({ handle: v })} />}</div>
        </section>
        <section className="panel" aria-labelledby="gaya">
          <h2 id="gaya">Bentuk dan warna</h2>
          <div className="fields three">
            {s.fabrication === '3d_print' && <Field label="Bahan cetak">{() => <Segmented label="Bahan cetak" value={s.material} options={[{ value: 'PETG', label: 'PETG' }, { value: 'PLA', label: 'PLA' }]} onChange={(v) => patch({ material: v })} />}</Field>}
            {fan && <Field label="Pola gril">{(id) => <Select id={id} value={s.grille} options={GRILLES} onChange={(v) => patch({ grille: v })} />}</Field>}
            {s.fabrication === '3d_print' && <Field label="Jari-jari sudut" unit="mm">{(id) => <NumberInput id={id} value={s.corner_radius} onChange={(v) => patch({ corner_radius: Math.min(30, v ?? 0) })} />}</Field>}
          </div>
          <div className="fields two">
            {([['Warna badan', 'body_color', BODY], ['Warna aksen', 'accent_color', ACCENT]] as const).map(([label, key, list]) => (
              <fieldset key={key} className="swatches"><legend>{label}</legend>
                {list.map((c) => <label key={c} title={c}><input type="radio" name={key} checked={s[key] === c} onChange={() => patch({ [key]: c })} /><span style={{ background: c }} /><span className="sr">{c}</span></label>)}
              </fieldset>
            ))}
          </div>
        </section>
      </div>
      <aside className="span-4 stack sticky">
        <section className="panel">
          <h2>Ide Anda</h2>
          <blockquote>{tied(p.idea)}</blockquote>
          <p className="hint">Dibaca dengan {p.engine === 'llm' ? 'LLM dan aturan bawaan' : 'aturan bawaan'}. Periksa kolom di sebelah kalau ada yang salah tangkap.</p>
          {!!p.spec.assumptions.length && <><h3>Yang diasumsikan</h3><ul className="notes">{p.spec.assumptions.map((a) => <li key={a}>{a}</li>)}</ul></>}
          {!!p.spec.unsupported.length && <><h3>Belum didukung otomatis</h3><ul className="notes">{p.spec.unsupported.map((a) => <li key={a}>{a}</li>)}</ul></>}
        </section>
        <div className="actions col">
          <Btn kind="primary" busy={busy === 'spec'} disabled={!!blocked || (!asking && !dirty && !!p.plan)} onClick={save}>{asking || !p.plan ? 'Lanjut, pilihkan komponen' : 'Simpan dan hitung ulang'}</Btn>
          <p className="hint">{blocked ?? (p.plan ? (dirty ? 'Komponen dihitung ulang. Versi desain lama tetap tersimpan.' : 'Belum ada yang diubah.') : 'Komponen, rangkaian, dan harga dihitung di langkah berikutnya.')}</p>
        </div>
      </aside>
    </div>
  );
}
