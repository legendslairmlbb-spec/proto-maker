import {
  ACESFilmicToneMapping, Box3, BufferGeometry, Color, DirectionalLight, EdgesGeometry, Group, HemisphereLight, LineBasicMaterial, LineSegments, Mesh, MeshStandardMaterial, Object3D, PerspectiveCamera, Plane, PMREMGenerator,
  Raycaster, Scene, Sphere, Spherical, Vector2, Vector3, WebGLRenderer,
} from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { reducedMotion } from './lib';

export type ViewName = 'iso' | 'front' | 'back' | 'right' | 'top';
const ANGLE: Record<ViewName, [number, number]> = { iso: [-34, 20], front: [0, 0], back: [180, 0], right: [90, 0], top: [0, 89.5] };
type Piece = { name: string; label: string; kind: string; root: Object3D; home: Vector3; out: Vector3; meshes: Mesh[]; box: Box3 };

/** Pegas teredam kritis: berhenti tanpa memantul, dan selalu melanjutkan kecepatan yang sedang berjalan ketika targetnya diganti. */
class Spring {
  v = 0;
  constructor(public x: number, public to: number, private response = 0.38) {}
  step(dt: number): boolean {
    const w = (2 * Math.PI) / this.response;
    const n = Math.max(1, Math.ceil(dt / 0.008));
    for (let i = 0; i < n; i++) {
      const h = dt / n;
      this.v += (-2 * w * this.v - w * w * (this.x - this.to)) * h;
      this.x += this.v * h;
    }
    if (Math.abs(this.x - this.to) < 1e-4 && Math.abs(this.v) < 1e-3) { this.x = this.to; this.v = 0; return false; }
    return true;
  }
  jump(x: number) { this.x = this.to = x; this.v = 0; }
}

export class Stage3D {
  private renderer: WebGLRenderer;
  private scene = new Scene();
  private camera = new PerspectiveCamera(26, 1, 1, 6000);
  private controls: OrbitControls;
  private pieces: Piece[] = [];
  private raf = 0;
  private drawing = false;
  private last = 0;
  private awake = 0;
  private explode = new Spring(0, 0);
  private theta = new Spring(0, 0);
  private phi = new Spring(0, 0);
  private zoom = new Spring(1, 1);
  private turning = false;
  private hidden = new Set<string>();
  private selected: string | null = null;
  private watch: ResizeObserver;
  private down = new Vector2();
  private closed: { c: Vector3; r: number } = { c: new Vector3(), r: 100 };
  private opened: { c: Vector3; r: number } = { c: new Vector3(), r: 200 };
  private dead = false;
  private placed = false;

  constructor(private host: HTMLElement, private onSelect: (name: string | null) => void) {
    this.renderer = new WebGLRenderer({ antialias: true, alpha: true, powerPreference: 'high-performance' });
    this.renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
    this.renderer.toneMapping = ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.05;
    host.appendChild(this.renderer.domElement);
    const pmrem = new PMREMGenerator(this.renderer);
    this.scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
    this.scene.environmentIntensity = 0.55;
    pmrem.dispose();
    this.scene.add(new HemisphereLight(0xffffff, 0xb9c2bc, 0.9));
    const key = new DirectionalLight(0xffffff, 1.9);
    key.position.set(-260, 420, 520);
    const rim = new DirectionalLight(0xffffff, 0.7);
    rim.position.set(420, 160, -380);
    this.scene.add(key, rim);

    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.09;
    this.controls.enablePan = false;
    this.controls.enableZoom = false;                                          // aktif setelah model diklik, supaya halaman tetap bisa digulir
    this.controls.rotateSpeed = 0.9;
    this.controls.addEventListener('start', () => { this.turning = false; this.poke(2500); });
    this.controls.addEventListener('change', () => this.poke(500));
    this.controls.addEventListener('end', () => { this.keepZoom(); this.poke(900); });
    this.renderer.domElement.addEventListener('pointerdown', (e) => this.down.set(e.clientX, e.clientY));
    this.renderer.domElement.addEventListener('pointerup', (e) => { if (Math.hypot(e.clientX - this.down.x, e.clientY - this.down.y) < 5) this.pick(e); });
    this.watch = new ResizeObserver(() => this.resize());
    this.watch.observe(host);
  }

  async load(url: string): Promise<void> {
    const gltf = await new GLTFLoader().loadAsync(url);
    if (this.dead) return;
    const root = new Group();
    const edge = new LineBasicMaterial({ color: 0x101412, transparent: true, opacity: 0.38 });
    for (const node of [...gltf.scene.children]) {
      const meshes: Mesh[] = [];
      node.traverse((o) => { if ((o as Mesh).isMesh) meshes.push(o as Mesh); });
      for (const m of meshes) {
        const mat = (m.material as MeshStandardMaterial).clone();
        mat.polygonOffset = true; mat.polygonOffsetFactor = 1; mat.polygonOffsetUnits = 1;
        mat.userData.color = mat.color.clone();
        m.material = mat;
        m.userData.piece = node.name;
        const lines = new LineSegments(new EdgesGeometry(m.geometry as BufferGeometry, 26), edge);
        lines.raycast = () => {};
        m.add(lines);
      }
      root.add(node);
      const ex = (node.userData.explode as number[] | undefined) ?? [0, 0, 0];
      this.pieces.push({ name: node.userData.part || node.userData.ref || node.name, label: String(node.userData.label ?? node.name), kind: String(node.userData.kind ?? 'printed'), root: node, home: node.position.clone(), out: new Vector3(...(ex as [number, number, number])), meshes, box: new Box3().setFromObject(node) });
    }
    for (const p of this.pieces) for (const m of p.meshes) m.userData.piece = p.name;
    this.scene.add(root);
    this.measure();
    this.view('iso', false);
    this.resize();
  }

  /** Kotak pembatas saat rapat dan saat terurai, tanpa benda di luar casing. */
  private measure() {
    const near = new Box3(), far = new Box3();
    for (const p of this.pieces) {
      if (this.hidden.has(p.name)) continue;
      near.union(p.box);
      far.union(p.box.clone().translate(p.out));
    }
    if (near.isEmpty()) return;
    for (const [b, t] of [[near, this.closed], [far, this.opened]] as const) {
      const s = b.getBoundingSphere(new Sphere());
      t.c.copy(s.center); t.r = s.radius;
    }
    this.controls.minDistance = this.fit(0).d * 0.3; this.controls.maxDistance = this.fit(1).d * 2.6;
  }

  private fit(t: number) {
    const c = this.closed.c.clone().lerp(this.opened.c, t);
    const r = this.closed.r + (this.opened.r - this.closed.r) * t;
    const v = (this.camera.fov * Math.PI) / 360;
    const h = Math.atan(Math.tan(v) * this.camera.aspect);
    return { c, d: (r / Math.sin(Math.min(v, h))) * 0.94 };
  }

  private keepZoom() { const f = this.fit(this.explode.x); this.zoom.jump(this.camera.position.distanceTo(this.controls.target) / f.d); }

  view(name: ViewName, animate = true) {
    const [az, el] = ANGLE[name];
    const theta = (az * Math.PI) / 180, phi = Math.max(0.01, ((90 - el) * Math.PI) / 180);
    const s = new Spherical().setFromVector3(this.camera.position.clone().sub(this.controls.target));
    if (!animate || reducedMotion()) { this.theta.jump(theta); this.phi.jump(phi); this.zoom.jump(1); } else {
      const near = theta + Math.round((s.theta - theta) / (2 * Math.PI)) * 2 * Math.PI;           // putar lewat arah terpendek
      if (!this.turning) { this.theta.jump(s.theta); this.phi.jump(s.phi); }
      this.theta.to = near; this.phi.to = phi; this.zoom.to = 1;
    }
    this.turning = true;
    this.poke(1200);
  }

  /** Roda tetikus dan cubitan hanya bekerja saat model sedang dipakai. */
  engage(on: boolean) { this.controls.enableZoom = on; }

  /** Putar (derajat) dan perbesar, dipakai papan ketik dan tombol. */
  nudge(turn: number, tilt: number, scale = 1) {
    if (!this.turning) {
      const s = new Spherical().setFromVector3(this.camera.position.clone().sub(this.controls.target));
      this.theta.jump(s.theta); this.phi.jump(s.phi); this.keepZoom();
    }
    this.theta.to += (turn * Math.PI) / 180;
    this.phi.to = Math.min(Math.PI - 0.01, Math.max(0.01, this.phi.to + (tilt * Math.PI) / 180));
    this.zoom.to = Math.min(2.6, Math.max(0.3, this.zoom.to * scale));
    if (reducedMotion()) { this.theta.jump(this.theta.to); this.phi.jump(this.phi.to); this.zoom.jump(this.zoom.to); }
    this.turning = true;
    this.poke(1200);
  }

  setExplode(v: number, animate: boolean) {
    if (animate && !reducedMotion()) this.explode.to = v; else this.explode.jump(v);
    this.poke(1200);
  }

  setHidden(names: string[]) { this.hidden = new Set(names); for (const p of this.pieces) p.root.visible = !this.hidden.has(p.name); this.measure(); this.poke(200); }

  setCut(on: boolean, x: number) { this.renderer.clippingPlanes = on ? [new Plane(new Vector3(-1, 0, 0), x)] : []; this.poke(200); }

  select(name: string | null) {
    this.selected = name;
    const hit = this.pieces.find((p) => p.name === name);
    for (const p of this.pieces) {
      const on = p.name === name;
      const ghost = !!hit && !on && p.kind === 'printed' && hit.kind !== 'printed';
      for (const m of p.meshes) {
        const mat = m.material as MeshStandardMaterial;
        mat.emissive = new Color(on ? 0x1f5fa8 : 0x000000);
        mat.emissiveIntensity = on ? 0.45 : 0;
        mat.transparent = ghost; mat.opacity = ghost ? 0.2 : 1; mat.depthWrite = !ghost;
        mat.needsUpdate = true;
      }
    }
    this.poke(200);
  }

  private pick(e: PointerEvent) {
    const r = this.renderer.domElement.getBoundingClientRect();
    const ray = new Raycaster();
    ray.setFromCamera(new Vector2(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1), this.camera);
    const planes = this.renderer.clippingPlanes;
    const hits = ray.intersectObjects(this.pieces.filter((p) => p.root.visible).flatMap((p) => p.meshes), false).filter((h) => planes.every((q) => q.distanceToPoint(h.point) >= 0));
    const solid = hits.find((h) => ((h.object as Mesh).material as MeshStandardMaterial).opacity === 1) ?? hits[0];
    const name = solid ? (solid.object.userData.piece as string) : null;
    this.onSelect(name === this.selected ? null : name);
  }

  private resize() {
    const w = this.host.clientWidth, h = this.host.clientHeight;
    if (!w || !h) return;
    this.renderer.setSize(w, h, false);
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
    if (this.placed && !this.turning) {                      // ukuran jendela berubah: pertahankan arah pandang pengguna
      const s = new Spherical().setFromVector3(this.camera.position.clone().sub(this.controls.target));
      this.theta.jump(s.theta); this.phi.jump(s.phi);
    }
    this.turning = true;
    this.poke(200);
  }

  private poke(ms: number) {
    this.awake = Math.max(this.awake, performance.now() + ms);
    if (!this.raf && !this.drawing && !this.dead) { this.last = performance.now(); this.raf = requestAnimationFrame(this.tick); }
  }

  private tick = (now: number) => {
    this.raf = 0;
    if (this.dead) return;
    this.drawing = true;                                     // `controls.update()` memicu poke(); jangan sampai satu bingkai memesan dua bingkai
    const dt = Math.min(0.05, (now - this.last) / 1000);
    this.last = now;
    const opening = this.explode.step(dt);
    let moving = opening;
    if (this.turning) {
      const a = this.theta.step(dt), b = this.phi.step(dt), c = this.zoom.step(dt);
      moving = moving || a || b || c;
    }
    const e = this.explode.x;
    for (const p of this.pieces) p.root.position.copy(p.home).addScaledVector(p.out, e);
    if (this.turning || opening) {
      const f = this.fit(Math.min(1, Math.max(0, e)));
      const s = this.turning ? new Spherical(f.d * this.zoom.x, this.phi.x, this.theta.x) : new Spherical().setFromVector3(this.camera.position.clone().sub(this.controls.target));
      s.radius = f.d * this.zoom.x;
      this.controls.target.copy(f.c);
      this.camera.position.setFromSpherical(s).add(f.c);
      this.camera.near = Math.max(1, s.radius / 60); this.camera.far = s.radius * 6;
      this.camera.updateProjectionMatrix();
      this.placed = true;
      if (!moving) this.turning = false;
    }
    this.controls.update();
    this.renderer.render(this.scene, this.camera);
    this.drawing = false;
    if (moving || now < this.awake) this.raf = requestAnimationFrame(this.tick);
  };

  dispose() {
    this.dead = true;
    cancelAnimationFrame(this.raf);
    this.watch.disconnect();
    this.controls.dispose();
    this.scene.traverse((o) => { const m = o as Mesh; m.geometry?.dispose?.(); const mat = m.material as MeshStandardMaterial | undefined; mat?.dispose?.(); });
    this.renderer.dispose();
    this.renderer.domElement.remove();
  }
}
