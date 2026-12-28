import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { raw, num, useDark, type Geometry } from "./lib";
import { seq, div } from "./charts";

export type Overlay = {
  nodes: number[][]; elements: number[][]; height: number[]; // height: normalized out-of-plane shape per node
  color: number[]; label: string; lo: number; hi: number; diverging?: boolean; unit?: string; perElement?: boolean; exaggeration: number;
};

export type Motion = "grow" | "vibrate";
const still = () => matchMedia("(prefers-reduced-motion:reduce)").matches;

/** Load arrows on the top face and support symbols under the edges, sized with the panel. */
function symbols(g: Geometry, support: string) {
  const s = Math.max(g.length, g.width), out = new THREE.Group(), at = new THREE.Matrix4();
  const add = (shape: THREE.BufferGeometry, color: string, places: [number, number, number][]) => {
    const m = new THREE.InstancedMesh(shape, new THREE.MeshStandardMaterial({ color, roughness: 0.7 }), places.length);
    places.forEach((p, i) => m.setMatrixAt(i, at.makeTranslation(...p)));
    out.add(m);
  };
  const top = g.depth / 2, L = s * 0.13, head = s * 0.034, arrows: [number, number][] = [];
  for (let i = 0; i < 6; i++) for (let j = 0; j < 5; j++) arrows.push([((i + 0.5) / 6 - 0.5) * g.length, ((j + 0.5) / 5 - 0.5) * g.width]);
  add(new THREE.CylinderGeometry(s * 0.0028, s * 0.0028, L, 8).rotateX(Math.PI / 2), "#b07a1e", arrows.map(([x, y]) => [x, y, top + head + L / 2]));
  add(new THREE.ConeGeometry(s * 0.011, head, 16).rotateX(-Math.PI / 2), "#b07a1e", arrows.map(([x, y]) => [x, y, top + head / 2]));
  const h = s * 0.034, edge: [number, number, number][] = [], nx = 9, ny = Math.max(3, Math.round(9 * g.width / g.length)), z = -g.depth / 2 - h / 2;
  for (let i = 0; i <= nx; i++) for (const y of [-0.5, 0.5]) edge.push([(i / nx - 0.5) * g.length, y * g.width, z]);
  for (let j = 1; j < ny; j++) for (const x of [-0.5, 0.5]) edge.push([x * g.length, (j / ny - 0.5) * g.width, z]);
  add(support === "clamped" ? new THREE.BoxGeometry(h, h, h) : new THREE.ConeGeometry(h * 0.62, h, 4, 1).rotateX(Math.PI / 2).rotateZ(Math.PI / 4), "#6d7a77", edge);
  return out;
}

/** Shows either the exact strut-union solid or calculated results on the frame mesh. */
export function Viewer({ geometry, overlay, height = 420, support, laminate, motion, bare }: {
  geometry: Geometry; overlay?: Overlay | null; height?: number | string; support?: string; laminate?: boolean; motion?: Motion; bare?: boolean }) {
  const host = useRef<HTMLDivElement>(null), ctx = useRef<{ scene: THREE.Scene; cam: THREE.PerspectiveCamera; ctl: OrbitControls; group: THREE.Group; draw(): void; size: number } | null>(null);
  const [error, setError] = useState<string | null>(null), dark = useDark();

  useEffect(() => {
    const el = host.current!;
    let r: THREE.WebGLRenderer;
    try { r = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true }); }
    catch { setError("3D view needs WebGL, which this system does not provide."); return; }
    r.setPixelRatio(Math.min(devicePixelRatio, 2));
    el.appendChild(r.domElement);
    const scene = new THREE.Scene();
    const cam = new THREE.PerspectiveCamera(32, 1, 0.01, 50);
    cam.up.set(0, 0, 1);
    scene.add(new THREE.HemisphereLight("#ffffff", "#8fa3a0", 2.1));
    const sun = new THREE.DirectionalLight("#fff6e4", 2.2);
    sun.position.set(1, -1.6, 3);
    scene.add(sun);
    const group = new THREE.Group();
    scene.add(group);
    const rim = new THREE.DirectionalLight("#cfe6ea", 0.9);
    rim.position.set(-2, 1.5, 0.8);
    scene.add(rim);
    const ctl = new OrbitControls(cam, r.domElement);
    const draw = () => r.render(scene, cam);
    ctl.addEventListener("change", draw);
    ctx.current = { scene, cam, ctl, group, draw, size: 0 };
    const o = new ResizeObserver(() => {
      if (!el.clientWidth || !el.clientHeight) return;
      r.setSize(el.clientWidth, el.clientHeight); cam.aspect = el.clientWidth / el.clientHeight;
      cam.fov = Math.min(60, 2 * Math.atan(Math.tan(16 * Math.PI / 180) * Math.max(1, 1.45 / cam.aspect)) * 180 / Math.PI); // narrow views see as much width as wide ones
      cam.updateProjectionMatrix(); draw();
    });
    o.observe(el);
    return () => { o.disconnect(); ctl.dispose(); r.dispose(); r.domElement.remove(); ctx.current = null; };
  }, []);

  useEffect(() => {
    const c = ctx.current; if (!c) return;
    c.scene.background = new THREE.Color(getComputedStyle(document.documentElement).getPropertyValue("--scene").trim());
    c.draw();
  }, [dark]);

  const frame = (reset = false) => {
    const c = ctx.current; if (!c) return;
    const s = Math.max(geometry.length, geometry.width);
    if (reset || Math.abs(s - c.size) > 1e-9) { c.size = s; c.cam.position.set(s * 0.75, -s * 1.75, s * 1.25); c.ctl.target.set(0, 0, 0); c.ctl.update(); }
    c.draw();
  };
  const clear = () => {
    const g = ctx.current!.group;
    g.traverse((m) => { if (m instanceof THREE.Mesh || m instanceof THREE.LineSegments) { m.geometry.dispose(); (m.material as THREE.Material).dispose(); } });
    g.clear();
  };

  useEffect(() => {
    if (!ctx.current || overlay) return;
    let live = true;
    const t = setTimeout(() => raw("/geometry/mesh", geometry).then((r) => r.arrayBuffer()).then((b) => {
      if (!live || !ctx.current) return;
      setError(null); clear();
      const g = new THREE.BufferGeometry();
      g.setAttribute("position", new THREE.BufferAttribute(new Float32Array(b), 3));
      g.translate(-geometry.length / 2, -geometry.width / 2, 0);
      g.computeVertexNormals();
      const group = ctx.current.group;
      group.add(new THREE.Mesh(g, new THREE.MeshStandardMaterial(laminate ? { color: dark ? "#8b9ca1" : "#3a484b", roughness: 0.42, metalness: 0.35 } : { color: dark ? "#3f9ba5" : "#2f7f88", roughness: 0.55, metalness: 0.15 })));
      group.add(new THREE.LineSegments(new THREE.EdgesGeometry(g, 30), new THREE.LineBasicMaterial({ color: dark ? "#0b1316" : laminate ? "#111b1d" : "#0e3b43", transparent: true, opacity: 0.45 })));
      if (support) group.add(symbols(geometry, support));
      frame();
    }).catch((e) => { if (live) setError(e.message); }), 120);
    return () => { live = false; clearTimeout(t); };
  }, [JSON.stringify(geometry), !!overlay, support, laminate, dark]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!ctx.current || !overlay) return;
    clear(); setError(null);
    const { nodes, elements, height: hz, color, lo, hi, diverging, perElement, exaggeration } = overlay;
    const pos: number[] = [], rest: number[] = [], col: number[] = [], c = new THREE.Color();
    const shade = (v: number) => c.set(diverging ? div(v / (Math.max(Math.abs(lo), Math.abs(hi)) || 1)) : seq((v - lo) / (hi - lo || 1))).clone();
    const b = geometry.strut_width / 2, d = geometry.depth / 2;
    elements.forEach(([i, j], e) => {
      const p = [i, j].map((n) => [nodes[n][0] - geometry.length / 2, nodes[n][1] - geometry.width / 2, hz[n] * exaggeration]);
      const L = Math.hypot(p[1][0] - p[0][0], p[1][1] - p[0][1]), nx = (-(p[1][1] - p[0][1]) / L) * b, ny = ((p[1][0] - p[0][0]) / L) * b;
      const v = p.map(([x, y, z]) => [[x + nx, y + ny, z - d], [x - nx, y - ny, z - d], [x - nx, y - ny, z + d], [x + nx, y + ny, z + d]]);
      const cc = perElement ? [shade(color[e]), shade(color[e])] : [shade(color[i]), shade(color[j])];
      for (let k = 0; k < 4; k++) {
        const m = (k + 1) % 4;
        for (const [q, w] of [[0, k], [1, k], [1, m], [0, k], [1, m], [0, m]]) { pos.push(...v[q][w]); rest.push(w < 2 ? -d : d); col.push(cc[q].r, cc[q].g, cc[q].b); }
      }
    });
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
    g.setAttribute("color", new THREE.Float32BufferAttribute(col, 3));
    g.computeVertexNormals();
    ctx.current.group.add(new THREE.Mesh(g, new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.8, side: THREE.DoubleSide })));
    const w = geometry.length / 2, h = geometry.width / 2;
    const outline = new THREE.BufferGeometry().setFromPoints([[-w, -h], [w, -h], [w, -h], [w, h], [w, h], [-w, h], [-w, h], [-w, -h]].map(([x, y]) => new THREE.Vector3(x, y, 0)));
    ctx.current.group.add(new THREE.LineSegments(outline, new THREE.LineBasicMaterial({ color: "#b07a1e" })));
    if (support) ctx.current.group.add(symbols(geometry, support));
    frame();
    if (!motion || still()) return;
    const z = g.getAttribute("position") as THREE.BufferAttribute, full = pos.filter((_, i) => i % 3 === 2), t0 = performance.now();
    let id = requestAnimationFrame(function step(now) {
      const t = (now - t0) / 1000, k = motion === "grow" ? 1 - Math.pow(1 - Math.min(1, t / 1.1), 3) : Math.cos(2 * Math.PI * t / 2.4);
      for (let i = 0; i < rest.length; i++) z.setZ(i, rest[i] + (full[i] - rest[i]) * k);
      z.needsUpdate = true;
      ctx.current?.draw();
      if (motion === "vibrate" || t < 1.1) id = requestAnimationFrame(step);
    });
    return () => cancelAnimationFrame(id);
  }, [overlay, motion, support]); // eslint-disable-line react-hooks/exhaustive-deps

  return <div className="viewer" style={{ height }}>
    <div ref={host} className="gl" role="img" aria-label="Three-dimensional view of the panel" />
    {!bare && <div className="dims"><b>{num(geometry.length * 1e3)} x {num(geometry.width * 1e3)} x {num(geometry.depth * 1e3)} mm</b>
      <span>{num(geometry.length / geometry.nx * 1e3)} x {num(geometry.width / geometry.ny * 1e3)} mm cells, {num(geometry.strut_width * 1e3)} mm struts</span></div>}
    {!bare && <button className="btn quiet reset" onClick={() => frame(true)}>Reset view</button>}
    {overlay && <div className="scalebar"><b>{overlay.label}</b>
      <span className="ramp" style={{ background: `linear-gradient(90deg,${[0, .25, .5, .75, 1].map((t) => overlay.diverging ? div(2 * t - 1) : seq(t)).join(",")})` }} />
      <span className="ends"><span>{num(overlay.diverging ? -Math.max(Math.abs(overlay.lo), Math.abs(overlay.hi)) : overlay.lo)}</span><span>{num(overlay.diverging ? Math.max(Math.abs(overlay.lo), Math.abs(overlay.hi)) : overlay.hi)} {overlay.unit}</span></span></div>}
    {error && <div className="viewer-error" role="alert">{error}</div>}
  </div>;
}
