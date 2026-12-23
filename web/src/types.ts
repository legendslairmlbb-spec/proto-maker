export type Dims = { w: number; h: number; d: number };

/** Ukuran yang menentukan pas tidaknya komponen di casing. */
export type Measure = { key: 'w' | 'h' | 'd' | 'hole'; label: string; mm: number; over: number; under: number; soft: boolean };
export type SizeRow = { key: string; label: string; want: number; got: number; gap: number; state: 'same' | 'near' | 'diff'; alt: boolean; source: string; text: string };
/** Kecocokan barang di toko dengan komponen di gambar teknik. */
export type Fit = {
  state: 'ok' | 'diff' | 'todo'; text: string; todo: ('size' | 'shape')[]; size: { state: string; low?: boolean; rows: SizeRow[]; note: string };
  shape: { state: 'same' | 'diff' | 'unsure' | 'none'; by: 'vision' | 'user' | 'text' | null; seen: string; differences: string[]; at: number | null };
};
export type Hunt = {
  state: 'running' | 'done' | 'stopped' | 'failed'; phase: 'search' | 'check'; text: string; done: number; total: number; started: number; finished: number | null;
  found: Record<string, number>; missing: string[]; replaced: { component_id: string; from: string; to: string; why: string }[]; notes: string[];
};
export type Component = {
  id: string; class: string; name: string; short: string; dims: Dims; dims_source: string; dims_ref: string; measure: string[]; mass_g: number;
  price: { idr: number; basis: string }; spec: Record<string, unknown>; elec: Record<string, any>; group: string; keywords: string[]; notes?: string[] | null;
  custom?: boolean; image: string | null; trusted: boolean; mount: string; look?: string | null; alike?: string | null; card: string | null; measures: Measure[];
};
export type RegistryRow = Component & { listings: number; review: number; last_checked: number | null };
export type Flag = { kind: string; text: string };
export type Listing = {
  id: number; marketplace: string; marketplace_name: string; title: string; shop: string | null; city: string | null; price: number; price_before: number | null;
  stock: number | null; rating: number | null; sold: number | null; buy_url: string; last_checked: number; pack: number; min_order: number; variant: string | null;
  unit_price: number; flags: Flag[]; confidence?: number; match_status?: string; method?: string; reasons?: string[]; issues?: string[]; needs_variant?: boolean; cost?: number; images?: string[]; fit?: Fit | null;
};
export type Availability = { state: 'available' | 'out' | 'review' | 'unknown'; cost: number; unit_price: number; options: number; review: number; last_checked: number | null; stock_known: boolean };
export type Slot = {
  slot: string; label: string; group: string; component_id: string; qty: number; why: string; availability: Availability; options: string[]; option_state: Record<string, Availability>;
};
export type Check = { id: string; status: 'pass' | 'info' | 'warn' | 'fail'; title: string; detail: string; value: number | null; limit: number | null; unit: string };
export type Counts = Record<'pass' | 'info' | 'warn' | 'fail', number>;
export type Plan = {
  choice: { arch: string; cells: number; [k: string]: any }; circuit: { nodes: any[]; nets: any[] }; validation: { ok: boolean; checks: Check[]; counts: Counts; facts: Record<string, any> };
  slots: Slot[]; cost_electronics: number; missing: string[]; notes: string[];
};
export type Fn = { kind: string; params: Record<string, any> };
export type Spec = {
  name: string; summary: string; functions: Fn[]; sources: string[]; runtime_h: number | null; environment: string; portable: boolean; pose: string; max_dims: Dims | null; budget: number | null;
  fabrication: string; material: string; wifi: boolean; handle: boolean; corner_radius: number; grille: string; body_color: string; accent_color: string; unsupported: string[]; assumptions: string[];
};
export type Question = { id: string; title: string; why: string; options: { value: string; label: string; note: string }[]; default: string };
export type Round = { round: number; changes: string[]; ok: boolean; failed: { title: string; detail: string }[]; size?: number[]; seconds?: number; by?: string };
export type BomRow = {
  component_id: string; name: string; short: string; class: string; group: string; group_label: string; slot: string | null; slot_label: string | null; qty: number; qty_text: string; uses: string[];
  owned: boolean; often_owned: boolean; listing: Listing | null; packs: number | null; cost: number; price_basis: string; unit_price: number; backups: Listing[]; candidates: number; locked: boolean; fit: Fit | null;
};
export type Store = { marketplace: string; marketplace_name: string; shop: string; city: string | null; items: string[]; subtotal: number };
export type Bom = {
  rows: BomRow[]; stores: Store[]; goods_listed: number; goods_estimated: number; shipping: number; shipping_each: number; shipping_saved: number; total: number; budget: number | null; over_budget: number;
  unpriced: string[]; oldest_check: number | null; newest_check: number | null;
};
export type Wire = { id: string; net: string; net_name: string; from: [string, string]; to: [string, string]; from_label: string; to_label: string; color: string; color_name: string; awg: number; length_mm: number; built_in: string | null; note: string };
export type Step = { id: string; phase: string; title: string; body: string[]; warn: string[]; checks: { point: string; expect: string }[]; image: { src: string; alt: string } | null; wires: string[]; nets: string[]; minutes: number; use: string[] };
export type Guide = { steps: Step[]; tools: string[]; safety: { title: string; detail: string }[]; minutes: number; phases: string[]; measure: { component_id: string; name: string; expected: string; measure: string[]; source: string }[] };
export type FileRef = { path: string; label: string; kind: string; bytes: number };
export type Design = {
  ok: boolean; checks: Check[]; counts: Counts; facts: { size: number[]; mass_g: number; print_mass_g: number; print_hours: number; prints: Record<string, { mass_g: number; hours: number; volume_cm3: number }>; tip_deg?: number };
  rounds: Round[]; swaps: any[]; critique: null | { verdict: string; summary: string; issues: { view: string; problem: string; severity: string }[] }; notes: string[]; custom_code: boolean; wires: Wire[]; guide: Guide;
  firmware: null | { board: string; libraries: string[]; code: string; filename: string; wifi: boolean }; files: FileRef[]; model: string; images: Record<string, string>; sheets: { path: string; title: string }[];
  pieces: { name: string; label: string; kind: string; component_id?: string }[]; cut_x: number; laser: null | { cut_m: number; area_cm2: number }; seconds: number; unverified: { component_id: string; name: string; source: string }[];
};
export type Job = { state: 'idle' | 'running' | 'done' | 'failed'; step?: string; steps?: { at: number; text: string }[]; started?: number; error?: string; rounds?: Round[]; note?: string; seconds?: number };
export type Project = {
  id: string; name: string; idea: string; stage: string; created: number; updated: number; spec: Spec; questions: Question[]; engine: string; plan: Plan | null; diagram?: string; fixed: Record<string, string>; cells: number | null;
  approved: { components: number | null; drawings: number | null }; version: number; versions: { n: number; at: number; note: string; ok: boolean; size: number[]; total: number; custom_code: boolean }[]; design: Design | null; bom: Bom | null;
  substitutions: { at: number; label: string; from: string; to: string; reason: string; source: string }[]; job: Job; code: string | null; components: Record<string, Component>;
  attention: { kind: string; component_id: string; text: string; can_swap: boolean; slot?: string; to?: string }[]; files_base: string; hunt: Hunt | null; picks: Record<string, { listing: Listing; fit: Fit | null }>; owned: string[]; locked: Record<string, number>;
};
export type ProjectRow = { id: string; name: string; idea: string; stage: string; updated: number; version: number; cover: string | null; total: number | null; size: number[] | null; ok: boolean | null; running: boolean; fabrication: string };
export type Labels = {
  functions: Record<string, string>; sources: Record<string, string>; fabrication: Record<string, string>; pose: Record<string, string>; environment: Record<string, string>; dims_source: Record<string, string>; trusted: string[];
  groups: Record<string, string>; markets: Record<string, string>;
};
export type Meta = { version: string; labels: Labels; llm: { enabled: boolean; vision: boolean }; data_dir: string; bridge: boolean };
export type JobRow = { id: number; kind: string; marketplace: string; query: string; component_id: string | null; status: string; found: number | null; error: string | null; created: number; finished: number | null; engine: 'apify' | 'chrome' };
export type Market = {
  connected: boolean; seen: number | null; version: string | null; old: boolean; queued: number; running: number; blocked: Record<string, { reason: string; text: string; at: number }>; recent: JobRow[];
  markets: { id: string; name: string; listings: number; stocked: number; last_checked: number | null }[]; review: number; settings: any; extension_dir: string;
  lineup: string[]; searchable: number; apify: { keys: number; ready: number; cost: { search: number; detail: number } };
};
export type ApifyKey = { id: string; hint: string; state: 'ok' | 'empty' | 'bad' | 'denied' | 'busy'; text: string; until: number | null; name: string | null; left: number | null; limit: number | null; checked: number | null; active: boolean };
