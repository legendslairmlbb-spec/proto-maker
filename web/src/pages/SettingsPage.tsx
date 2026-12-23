import { useEffect, useState, type ReactNode } from 'react';
import { ago, api, date, list, num, usd, useLoad } from '../lib';
import type { ApifyKey } from '../types';
import { Btn, Bone, Fault, Field, NumberInput, Pill, Segmented, Select, Switch, useAction } from '../ui';

const LLM = [
  { value: 'none', label: 'Tidak dipakai', url: '', model: '', hint: 'Semua fitur utama tetap jalan. Ide dibaca dengan aturan bawaan.' },
  { value: 'openai', label: 'Server kompatibel OpenAI', url: 'http://localhost:11434/v1', model: 'qwen2.5vl:7b', hint: 'Ollama, 9router, OpenRouter, Gemini, LM Studio, dan sejenisnya.' },
  { value: 'anthropic', label: 'Claude API', url: 'https://api.anthropic.com', model: 'claude-sonnet-5-6', hint: 'Butuh kunci API dari console Anthropic.' },
];

const EYES = [
  { value: 'llm', label: 'Sama dengan LLM di atas', url: '', model: '' },
  { value: 'openai', label: 'Server kompatibel OpenAI', url: 'http://localhost:11434/v1', model: 'qwen2.5vl:7b' },
  { value: 'anthropic', label: 'Claude API', url: 'https://api.anthropic.com', model: 'claude-sonnet-5-6' },
];
type Test = { ok: boolean; text: string } | null;

function Section({ id, title, text, children }: { id?: string; title: string; text: ReactNode; children: ReactNode }) {
  return <section className="setting" id={id}><div><h2>{title}</h2><p className="sub">{text}</p></div><div className="setting-panel">{children}</div></section>;
}

export function SettingsPage({ changed }: { changed: () => void }) {
  const { data, error, reload, setData } = useLoad<any>('/api/settings');
  const [s, setS] = useState<any>(null);
  const [key, setKey] = useState('');
  const [eyeKey, setEyeKey] = useState('');
  const [test, setTest] = useState<Test>(null);
  const [seen, setSeen] = useState<Test>(null);
  const { busy, run } = useAction();
  useEffect(() => { document.title = 'Pengaturan, Proto Maker'; }, []);
  useEffect(() => { if (data) setS((o: any) => o ?? structuredClone(data)); }, [data]);
  useEffect(() => { if (s && location.hash) document.getElementById(location.hash.slice(1))?.scrollIntoView(); }, [!s]);                  // eslint-disable-line react-hooks/exhaustive-deps
  /** Pakai jawaban server untuk bagian yang disimpan saja; isian bagian lain yang belum disimpan dibiarkan. */
  const accept = (r: any, parts: string[]) => { setData(r); setS((o: any) => ({ ...o, ...Object.fromEntries(parts.map((k) => [k, structuredClone(r[k])])) })); };
  if (error) return <div className="canvas"><h1>Pengaturan</h1><Fault text={error} retry={reload} /></div>;
  if (!s) return <div className="canvas"><h1>Pengaturan</h1><Bone h={160} /><Bone h={160} /></div>;
  const put = (a: string, k: string, v: any) => setS((o: any) => ({ ...o, [a]: { ...o[a], [k]: v } }));
  const save = async (a: string, body: any, msg: string) => { const r = await run(a, () => api<any>('/api/settings', 'PUT', { [a]: body }), msg); if (r) { accept(r, [a]); changed(); } return r; };
  const same = (a: string) => JSON.stringify(s[a]) === JSON.stringify(data[a]);
  const kind = LLM.find((x) => x.value === s.llm.provider) ?? LLM[0];
  const eye = EYES.find((x) => x.value === s.vision.provider) ?? EYES[0];
  const probe = async (id: string, path: string, show: (t: Test) => void, say: (answer: string) => string) => {
    show(null);
    const r = await run(id, async () => { try { const a = await api<{ answer: string }>(path, 'POST'); return { ok: true, text: say(a.answer) }; } catch (e) { return { ok: false, text: (e as Error).message }; } });
    if (r) show(r);
  };
  const bed = (a: 'printer' | 'laser', i: number, v: number | null) => put(a, 'bed', s[a].bed.map((x: number, k: number) => (k === i ? v ?? x : x)));
  return (
    <div className="canvas settings">
      <div className="title-row"><div><h1>Pengaturan</h1><p className="sub">Ukuran mesin menentukan bentuk casing, jadi isi sesuai alat yang Anda punya.</p></div></div>

      <Section title="Printer 3D" text="Casing dijaga muat di meja cetak. Kelonggaran dan koreksi lubang mengikuti hasil cetak printer Anda.">
        <div className="fields three">{['Lebar meja', 'Dalam meja', 'Tinggi cetak'].map((l, i) => <Field key={l} label={l} unit="mm">{(id) => <NumberInput id={id} value={s.printer.bed[i]} onChange={(v) => bed('printer', i, v)} />}</Field>)}
          <Field label="Nosel" unit="mm">{(id) => <NumberInput id={id} value={s.printer.nozzle} onChange={(v) => put('printer', 'nozzle', v ?? 0.4)} />}</Field>
          <Field label="Kelonggaran" unit="mm" hint="Celah antar bagian yang saling masuk">{(id, d) => <NumberInput id={id} describe={d} value={s.printer.clearance} onChange={(v) => put('printer', 'clearance', v ?? 0.25)} />}</Field>
          <Field label="Koreksi lubang" unit="mm" hint="Tambahan diameter karena plastik menyusut">{(id, d) => <NumberInput id={id} describe={d} value={s.printer.hole_comp} onChange={(v) => put('printer', 'hole_comp', v ?? 0.2)} />}</Field></div>
        <Field label="Bahan utama">{() => <Segmented label="Bahan utama" value={s.printer.material} options={[{ value: 'PETG', label: 'PETG' }, { value: 'PLA', label: 'PLA' }]} onChange={(v) => put('printer', 'material', v)} />}</Field>
        <div className="actions end"><Btn kind="primary" busy={busy === 'printer'} disabled={same('printer')} onClick={() => save('printer', s.printer, 'Pengaturan printer disimpan')}>Simpan</Btn></div>
      </Section>

      <Section title="Mesin laser" text="Dipakai kalau casing dibuat dari lembaran akrilik.">
        <div className="fields two"><Field label="Lebar meja" unit="mm">{(id) => <NumberInput id={id} value={s.laser.bed[0]} onChange={(v) => bed('laser', 0, v)} />}</Field><Field label="Dalam meja" unit="mm">{(id) => <NumberInput id={id} value={s.laser.bed[1]} onChange={(v) => bed('laser', 1, v)} />}</Field>
          <Field label="Tebal lembar" unit="mm" hint="Ukur lembaran aslinya, akrilik 3 mm sering 2,8 mm">{(id, d) => <NumberInput id={id} describe={d} value={s.laser.thickness} onChange={(v) => put('laser', 'thickness', v ?? 3)} />}</Field><Field label="Lebar potongan laser" unit="mm" hint="Tanyakan ke jasa potong, umumnya 0,1 sampai 0,2">{(id, d) => <NumberInput id={id} describe={d} value={s.laser.kerf} onChange={(v) => put('laser', 'kerf', v ?? 0)} />}</Field></div>
        <div className="actions end"><Btn kind="primary" busy={busy === 'laser'} disabled={same('laser')} onClick={() => save('laser', s.laser, 'Pengaturan laser disimpan')}>Simpan</Btn></div>
      </Section>

      <Section title="Biaya dan toko" text="Ongkir dihitung per toko supaya barang yang bisa digabung ikut digabung.">
        <div className="fields two"><Field label="Ongkir per toko" unit="Rp">{(id) => <NumberInput id={id} value={s.cost.shipping_per_store} onChange={(v) => put('cost', 'shipping_per_store', v ?? 0)} />}</Field><Field label="Umur harga" unit="jam" hint="Lewat dari ini harga dicek ulang">{(id, d) => <NumberInput id={id} describe={d} value={s.market.cache_hours} onChange={(v) => put('market', 'cache_hours', v ?? 24)} />}</Field>
          <Field label="Jeda antar halaman" unit="detik" hint="Minimal 3 supaya tidak membebani toko">{(id, d) => <NumberInput id={id} describe={d} value={s.market.delay_s} onChange={(v) => put('market', 'delay_s', v ?? 5)} />}</Field><Field label="Jam matahari puncak" unit="jam per hari" hint="Rata-rata Indonesia sekitar 4,5">{(id, d) => <NumberInput id={id} describe={d} value={s.energy.sun_hours} onChange={(v) => put('energy', 'sun_hours', v ?? 4.5)} />}</Field>
          <Field label="Tag afiliasi Tokopedia" hint="Boleh kosong. Ditambahkan di belakang tautan beli">{(id, d) => <input id={id} aria-describedby={d} className="input" value={s.market.affiliate.tokopedia} onChange={(e) => put('market', 'affiliate', { ...s.market.affiliate, tokopedia: e.target.value })} />}</Field><Field label="Tag afiliasi Shopee" hint="Boleh kosong">{(id, d) => <input id={id} aria-describedby={d} className="input" value={s.market.affiliate.shopee} onChange={(e) => put('market', 'affiliate', { ...s.market.affiliate, shopee: e.target.value })} />}</Field></div>
        <Switch label="Perbarui harga proyek aktif secara otomatis" checked={s.market.auto_refresh} onChange={(v) => put('market', 'auto_refresh', v)} />
        <div className="actions end"><Btn kind="primary" busy={busy === 'cost'} disabled={same('cost') && same('market') && same('energy')} onClick={async () => { const r = await run('cost', () => api<any>('/api/settings', 'PUT', { cost: s.cost, market: s.market, energy: s.energy }), 'Pengaturan biaya disimpan'); if (r) accept(r, ['cost', 'market', 'energy']); }}>Simpan</Btn></div>
      </Section>

      <Section id="apify" title="Pencarian lewat Apify" text="Mencari barang di Shopee, lalu Tokopedia, lalu toko lain tanpa membuka Chrome. Key disimpan di komputer ini saja.">
        <Apify s={s} data={data} put={put} accept={accept} run={run} busy={busy} same={JSON.stringify([s.apify.max_results, s.apify.others]) === JSON.stringify([data.apify.max_results, data.apify.others])} />
      </Section>

      <Section title="LLM" text="Menambah tiga kemampuan: membaca ide yang rumit, mengubah bentuk lewat kalimat, dan menilai render secara visual.">
        <Field label="Penyedia" hint={kind.hint}>{(id, d) => <span aria-describedby={d}><Select id={id} value={s.llm.provider} options={LLM} onChange={(v) => { const n = LLM.find((x) => x.value === v)!; setS({ ...s, llm: { ...s.llm, provider: v, base_url: n.url } }); setTest(null); }} /></span>}</Field>
        {s.llm.provider !== 'none' && <>
          <div className="fields two"><Field label="Alamat server">{(id) => <input id={id} className="input" value={s.llm.base_url} onChange={(e) => put('llm', 'base_url', e.target.value)} />}</Field><Field label="Nama model" hint={s.llm.model ? undefined : 'LLM baru dipakai setelah kolom ini diisi.'}>{(id, d) => <input id={id} aria-describedby={d} className="input" placeholder={`Contoh: ${kind.model}`} value={s.llm.model} onChange={(e) => put('llm', 'model', e.target.value)} />}</Field></div>
          <Field label="Kunci API" hint={data.llm.has_key ? 'Sudah tersimpan di komputer ini. Isi hanya kalau ingin mengganti.' : 'Disimpan di komputer ini saja, di folder proyek. Server lokal seperti Ollama tidak membutuhkannya.'}>{(id, d) => <input id={id} aria-describedby={d} className="input" type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)} />}</Field>
          <Switch label="Model ini bisa melihat gambar" checked={s.llm.vision} onChange={(v) => put('llm', 'vision', v)} />
        </>}
        {test && <p className={test.ok ? 'hint pos-ink' : 'hint err'} role="status">{test.text}</p>}
        <div className="actions end">{data.llm.provider !== 'none' && <Btn busy={busy === 'test'} onClick={() => probe('test', '/api/llm/test', setTest, (a) => `Terhubung. Jawaban model: ${a}`)}>Uji koneksi</Btn>}
          <Btn kind="primary" busy={busy === 'llm'} disabled={same('llm') && !key} onClick={async () => { const { has_key: _h, ...rest } = s.llm; const r = await save('llm', { ...rest, ...(key ? { api_key: key } : {}) }, 'Pengaturan LLM disimpan'); if (r) setKey(''); }}>Simpan</Btn></div>
      </Section>

      <Section id="foto" title="Pemeriksa foto produk" text="Model yang bisa melihat gambar membandingkan foto penjual dengan bentuk komponen di gambar teknik. Barang yang bentuknya beda disingkirkan dan diganti pilihan berikutnya.">
        <Field label="Model yang dipakai" hint={s.vision.provider === 'llm' ? (data.vision.ready && data.vision.provider === 'llm' ? 'LLM di atas bisa melihat gambar, jadi langsung dipakai.' : 'Isi bagian LLM dengan model yang bisa melihat gambar, atau pilih server lain di sini.') : undefined}>{(id, d) => <span aria-describedby={d}><Select id={id} value={s.vision.provider} options={EYES} onChange={(v) => { const n = EYES.find((x) => x.value === v)!; setS({ ...s, vision: { ...s.vision, provider: v, base_url: n.url, model: v === 'llm' ? '' : s.vision.model } }); setSeen(null); }} /></span>}</Field>
        {s.vision.provider !== 'llm' && <>
          <div className="fields two"><Field label="Alamat server foto">{(id) => <input id={id} className="input" value={s.vision.base_url} onChange={(e) => put('vision', 'base_url', e.target.value)} />}</Field><Field label="Nama model foto" hint={s.vision.model ? undefined : 'Baru dipakai setelah kolom ini diisi.'}>{(id, d) => <input id={id} aria-describedby={d} className="input" placeholder={`Contoh: ${eye.model}`} value={s.vision.model} onChange={(e) => put('vision', 'model', e.target.value)} />}</Field></div>
          <Field label="Kunci API model foto" hint={data.vision.has_key ? 'Sudah tersimpan di komputer ini. Isi hanya kalau ingin mengganti.' : 'Disimpan di komputer ini saja. Server lokal tidak membutuhkannya.'}>{(id, d) => <input id={id} aria-describedby={d} className="input" type="password" autoComplete="off" value={eyeKey} onChange={(e) => setEyeKey(e.target.value)} />}</Field>
        </>}
        {seen && <p className={seen.ok ? 'hint pos-ink' : 'hint err'} role="status">{seen.text}</p>}
        <div className="actions end">{data.vision.ready && <Btn busy={busy === 'eye'} onClick={() => probe('eye', '/api/vision/test', setSeen, (a) => `Modelnya bisa melihat gambar. Kartu kipas disebutnya: ${a}`)}>Uji dengan satu gambar</Btn>}
          <Btn kind="primary" busy={busy === 'vision'} disabled={same('vision') && !eyeKey} onClick={async () => { const { has_key: _h, ready: _r, ...rest } = s.vision; const r = await save('vision', { ...rest, ...(eyeKey ? { api_key: eyeKey } : {}) }, 'Pemeriksa foto disimpan'); if (r) setEyeKey(''); }}>Simpan</Btn></div>
      </Section>
    </div>
  );
}

/* ------------------------------------------------------------ Apify */
const KEY_STATE = { ok: ['Siap', 'pos'], empty: ['Kredit habis', 'warn'], bad: ['Tidak sah', 'neg'], denied: ['Tidak diizinkan', 'neg'], busy: ['Sedang penuh', 'warn'] } as const;

function KeyRow({ k, n, fixed, busy, remove }: { k: ApifyKey; n: number; fixed: boolean; busy: boolean; remove: () => void }) {
  const [word, tone] = KEY_STATE[k.state];
  const fresh = k.state === 'ok' && !k.checked;
  const more = [k.name, k.left !== null && k.limit ? `sisa ${usd(k.left)} dari ${usd(k.limit)}` : null, k.state === 'empty' && k.until ? `terisi lagi ${date(k.until)}` : null, k.state !== 'ok' && k.state !== 'empty' ? k.text.replace(/\.$/, '') : null, k.checked ? `diperiksa ${ago(k.checked)}` : null].filter(Boolean).join(', ');
  return (
    <li><span className="key-n num" aria-hidden="true">{n}</span><div><p><b className="mono">{k.hint}</b> <Pill tone={fresh ? 'neutral' : tone}>{fresh ? 'Belum diperiksa' : word}</Pill>{k.active && <Pill>Dipakai sekarang</Pill>}</p>{more && <p className="hint">{more}</p>}</div>
      {!fixed && <Btn small kind="ghost" busy={busy} aria-label={`Hapus key ${k.hint}`} onClick={remove}>Hapus</Btn>}</li>
  );
}

const SHOWN = 6;
function Apify({ s, data, put, accept, run, busy, same }: { s: any; data: any; put: (a: string, k: string, v: any) => void; accept: (r: any, parts: string[]) => void; run: ReturnType<typeof useAction>['run']; busy: string | null; same: boolean }) {
  const [text, setText] = useState('');
  const [all, setAll] = useState(false);
  const keys: ApifyKey[] = data.apify.keys;
  const fixed: boolean = data.apify.from_env;
  const typed = [...new Set(text.split(/[\s,;]+/).filter(Boolean))].length;
  /** Menambah atau menghapus key tidak mengubah isian lain yang belum disimpan. */
  const patch = async (id: string, body: object, msg: string, parts: string[] = []) => { const r = await run(id, () => api<any>('/api/settings', 'PUT', { apify: body }), msg); if (r) accept(r, parts); return r; };
  const probe = async (d: any) => { const r = await run('probe', () => api<ApifyKey[]>('/api/apify/check', 'POST')); if (r) accept({ ...d, apify: { ...d.apify, keys: r } }, []); };
  const others: { id: string; name: string; abroad: boolean }[] = data.apify.shops;
  const on: string[] = s.apify.others;
  const ready = keys.filter((k) => k.state === 'ok').length;
  return (
    <>
      {fixed ? <p className="hint">Key dibaca dari <span className="mono">APIFY_KEYS</span> di berkas <span className="mono">.env</span>, jadi menambah dan menghapusnya di sana.</p> : (
        <div>
          <Field label="Tambah key" hint="Pisahkan dengan koma, jumlahnya bebas. Dipakai berurutan: kalau satu habis atau ditolak, pencarian pindah ke key berikutnya.">{(id, d) => <textarea id={id} aria-describedby={d} className="input mono" rows={3} spellCheck={false} autoComplete="off" value={text} placeholder="apify_api_xxx, apify_api_yyy, apify_api_zzz" onChange={(e) => setText(e.target.value)} />}</Field>
          <div className="actions after"><Btn busy={busy === 'keys'} disabled={!typed} onClick={async () => { const r = await patch('keys', { add: text }, `${typed} key disimpan`); if (r) { setText(''); void probe(r); } }}>{typed > 1 ? `Simpan ${typed} key` : 'Simpan key'}</Btn></div>
        </div>
      )}
      {!!keys.length && (
        <div>
          <div className="keys-head"><h3>{num(keys.length, 0)} key tersimpan, {num(ready, 0)} siap dipakai</h3><Btn small busy={busy === 'probe'} onClick={() => probe(data)}>Periksa semua key</Btn></div>
          <ol className="keys">{(all ? keys : keys.slice(0, SHOWN)).map((k, i) => <KeyRow key={k.id} k={k} n={i + 1} fixed={fixed} busy={busy === `rm-${k.id}`} remove={() => patch(`rm-${k.id}`, { remove: [k.id] }, 'Key dihapus')} />)}</ol>
          {keys.length > SHOWN && <button type="button" className="link" onClick={() => setAll(!all)}>{all ? 'Ciutkan daftar' : `Tampilkan semua ${num(keys.length, 0)} key`}</button>}
        </div>
      )}
      <p className="hint">Ketentuan Apify hanya membolehkan satu akun pribadi per orang. Untuk key cadangan, pakai akun organisasi atau paket berbayar. <a href="https://docs.apify.com/legal/general-terms-and-conditions" target="_blank" rel="noreferrer noopener">Baca ketentuannya</a>.</p>
      <Field label="Hasil per barang" hint="Makin banyak makin besar peluang ketemu, dan makin banyak kredit terpakai">{(id, d) => <NumberInput id={id} describe={d} value={s.apify.max_results} onChange={(v) => put('apify', 'max_results', v ?? 12)} />}</Field>
      <fieldset className="group flat"><legend>Toko lain</legend><p className="hint">Dibuka hanya kalau barangnya tidak ada di Shopee dan Tokopedia, sesuai urutan ini.</p>
        <div className="switches">{others.map((o) => <Switch key={o.id} label={o.abroad ? `${o.name}, kirim dari luar negeri` : o.name} checked={on.includes(o.id)} onChange={(v) => put('apify', 'others', others.map((x) => x.id).filter((x) => (x === o.id ? v : on.includes(x))))} />)}</div></fieldset>
      <div className="actions end"><Btn kind="primary" busy={busy === 'apify'} disabled={same} onClick={() => patch('apify', { max_results: s.apify.max_results, others: on }, on.length ? `Setelah Tokopedia dicari di ${list(others.filter((o) => on.includes(o.id)).map((o) => o.name))}` : 'Hanya Shopee dan Tokopedia yang dicari', ['apify'])}>Simpan</Btn></div>
    </>
  );
}
