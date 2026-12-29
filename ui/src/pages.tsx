import { useEffect, useMemo, useState } from "react";
import { api, axis, Button, disp, download, Empty, JobBar, LABEL, Num, num, Panel, pct, Picker, raw, saveTheme, secs, Select, show, Stat, Table, Tabs, unitOf, useApp, useCurrent, useLoad, useRecords, useTheme, Warn, when, type Theme, type Dict, type Geometry, type Rec } from "./lib";
import { Bars, C, FieldMap, Hist, Lines, Matrix, Scatter } from "./charts";
import { Evidence } from "./validation";
import { Viewer, type Overlay } from "./viewer";

export const OUT = ["mass", "deflection", "compliance", "strength_index", "frequency", "buckling_load"];
export const FAMILY: Dict<[string, string]> = { trees: [C.brass, "Tree ensembles"], linear: [C.indigo, "Smooth statistical models"], neural: [C.indigo, "Smooth statistical models"], kernel: [C.indigo, "Smooth statistical models"], physics: [C.rust, "Physics only, nothing fitted"], hybrid: [C.teal, "Physics prior + GP"] };
const topo = (m: Dict): [string, string][] => Object.entries(m.topologies as Dict<string>).map(([k]) => [k, { orthogrid: "Orthogrid", diagrid: "Diagrid", trigrid: "Triangular grid", xgrid: "X-braced grid" }[k] ?? k]);

/* ================================================================ Overview */
export function Overview() {
  const { go, jobs, openProject, project, tick } = useApp();
  const [recs] = useLoad<Rec[]>(() => api("/records?limit=400"), [tick]);
  const projects = recs?.filter((r) => r.kind === "project") ?? [];
  const mine = recs?.filter((r) => r.kind !== "project" && r.kind !== "material") ?? [];
  const has = (k: string) => mine.some((r) => r.kind === k);
  const steps: [string, string, string, boolean][] = [["geometry", "Design", "Choose a lattice, its size and material", !!project], ["simulation", "Simulate", "Solve the frame model for one panel", has("simulation")],
    ["dataset", "Generate data", "Solve hundreds of sampled designs", has("dataset")], ["physics", "Train the PINN", "Learn the plate equations without labels", has("pinn")], ["surrogate", "Train models", "Compare models on unseen designs", has("model")],
    ["reliability", "Test trust", "See where predictions stop holding", has("model")], ["validation", "Compare with tests", "Check a prediction against measured specimens", has("validation")], ["optimization", "Optimize", "Search trade-offs, then re-solve them", has("optimization")], ["experiment", "Plan what is next", "Rank tests and simulations by what they teach", has("plan")], ["reports", "Report", "Export the evidence", has("report")]];
  const v = mine.find((r) => r.kind === "verification");
  return <>
    <Panel title="From design to evidence" note="Each step uses the results of the ones before it.">
      <ol className="flow">{steps.map(([p, t, d, done]) => <li key={p}><button onClick={() => go(p)}><b>{t}</b><span>{d}</span><em className={done ? "done" : ""}>{done ? "Has results" : "Not started"}</em></button></li>)}</ol>
    </Panel>
    <div className="two">
      <Panel title="Projects" actions={<Button onClick={async () => openProject(await api("/projects/sample", {}))}>Open sample project</Button>}>
        {projects.length ? <Table head={["Name", "Design", "Saved"]} active={projects.findIndex((p) => p.id === project?.id)} onRow={(i) => openProject(projects[i])}
          rows={projects.map((p) => [p.name, `${p.summary.design.geometry.topology} ${p.summary.design.geometry.nx} x ${p.summary.design.geometry.ny}`, when(p.created)])} />
          : <Empty title="No projects yet">Open the sample project to see a complete panel definition, or go to Geometry and save your own.</Empty>}
      </Panel>
      <Panel title="Numerical verification" note="Compares the solver with closed-form solutions, published values and a 3D solid model." actions={<Button onClick={() => api("/verification", {})}>Run benchmarks</Button>}>
        <JobBar kinds={["verification"]} />
        {v ? <Verification id={v.id} /> : <Empty title="Not run on this computer yet">The suite takes about a minute.</Empty>}
      </Panel>
    </div>
    <Panel title="Recent activity">
      {mine.length ? <Table head={["Record", "Kind", "Identifier", "Created"]} rows={mine.slice(0, 12).map((r) => [r.name, r.kind, <code>{r.id}</code>, when(r.created)])} />
        : <Empty title="Nothing calculated yet">Results appear here with a permanent identifier.</Empty>}
      {jobs.some((j) => j.status === "failed") && <p className="note">Most recent failure: {jobs.find((j) => j.status === "failed")!.title}. {jobs.find((j) => j.status === "failed")!.error}</p>}
    </Panel></>;
}
function Verification({ id }: { id: string }) {
  const [r] = useLoad<Rec>(() => api(`/records/${id}`), [id]);
  if (!r) return null;
  return <><p className="lead">{r.summary.passed} of {r.summary.total} benchmarks within tolerance <small>{when(r.created)}</small></p>
    <div className="tall"><Table head={["Case", "Error", "Tolerance", "Result"]} rows={r.body!.cases.map((c: Dict) => [<span title={c.source}>{c.name}</span>, `${(100 * c.relative_error).toFixed(3)}%`, `${num(100 * c.tolerance)}%`, c.passed ? "Pass" : <b className="bad-text">Fail</b>])} /></div></>;
}

/* ================================================================ Geometry */
export function GeometryStudio() {
  const { meta, materials, design, setDesign, saveProject, dirty, project, refresh } = useApp();
  const g = design.geometry, L = meta.limits, [exp, setExp] = useState<Dict | null>(null), [adding, setAdding] = useState(false);
  const [info, error] = useLoad<Dict>(() => api("/geometry", { geometry: g, material_id: design.material_id }), [JSON.stringify(g), design.material_id]);
  const set = (p: Partial<Geometry>) => setDesign({ ...design, geometry: { ...g, ...p } });
  const mm = (k: keyof Geometry, label: string) => <Num label={label} unit="mm" scale={1000} value={g[k] as number} min={L[k][0]} max={L[k][1]} onChange={(v) => set({ [k]: v })} />;
  const m = materials.find((x) => x.id === design.material_id)!, p = info?.properties;
  return <div className="split">
    <div className="side">
      <Panel title="Panel"><Select label="Lattice" value={g.topology} onChange={(v) => set({ topology: v })} options={topo(meta)} />
        <p className="note">{meta.topologies[g.topology]}</p>
        <div className="grid2">{mm("length", "Length")}{mm("width", "Width")}
          <Num label="Cells along length" int value={g.nx} min={L.nx[0]} max={L.nx[1]} onChange={(v) => set({ nx: v })} /><Num label="Cells along width" int value={g.ny} min={L.ny[0]} max={L.ny[1]} onChange={(v) => set({ ny: v })} />
          {mm("strut_width", "Strut width")}{mm("depth", "Depth")}</div></Panel>
      <Panel title="Material" actions={<button className="btn quiet" onClick={() => setAdding(!adding)}>{adding ? "Close" : "Add your own"}</button>}>
        <Select label="Material" value={design.material_id} onChange={(v) => setDesign({ ...design, material_id: v })} options={materials.map((x) => [x.id, x.name])} />
        {adding && <AddMaterial done={(id) => { setAdding(false); refresh(); setTimeout(() => setDesign({ ...design, material_id: id }), 400); }} />}
        {m && <MaterialCard m={m} />}</Panel>
    </div>
    <div className="main">
      <Panel title={project ? project.name : "Unsaved design"} note={dirty ? "Changed since last save" : undefined} actions={<Button kind="primary" onClick={saveProject}>Save project</Button>}>
        {error ? <div className="viewer-error static" role="alert">This geometry cannot be built. {error}</div> : <Viewer geometry={g} height={440} laminate={m?.kind === "laminate"} />}
        {p && !error && <><div className="stats"><Stat label="Mass" value={show("mass", p.mass_kg)} sub="joints counted once" /><Stat label="Solid fraction" value={pct(p.relative_density, 1)} /><Stat label="Strut spacing" value={`${num(p.clearance_m * 1e3)} mm`} sub="between centre lines" />
          <Stat label="Diagonal angle" value={p.diagonal_angle_deg === null ? "none" : `${num(p.diagonal_angle_deg)} deg`} /><Stat label="Struts / joints" value={`${p.struts} / ${p.nodes}`} sub={p.connected_components === 1 ? "all connected" : `${p.connected_components} separate parts`} /></div><Warn items={p.warnings} /></>}
      </Panel>
      <Panel title="Export" note="Each file is read back and its volume and size are compared with the design." actions={<>{["step", "stl", "json"].map((f) =>
        <Button key={f} disabled={!!error} onClick={async () => setExp(await api("/geometry/export", { geometry: g, material_id: design.material_id, format: f }))}>Export {f.toUpperCase()}</Button>)}</>}>
        {exp && <div className="result"><p><b>{exp.check.passed ? "Checked" : "Check failed"}</b> <code>{exp.path}</code></p>
          {exp.check.volume_error !== undefined && <p className="note">Volume differs by {(100 * exp.check.volume_error).toExponential(1)}%, size by {num(exp.check.size_error_m * 1e3)} mm.{exp.check.watertight && " The mesh is closed."}{exp.check.solids && ` ${exp.check.solids} valid solid.`}</p>}
          {window.lattice && <Button kind="quiet" onClick={() => window.lattice!.reveal(exp.path)}>Show in folder</Button>}</div>}
      </Panel>
      {project && <Revisions key={project.id} id={project.id} />}
    </div></div>;
}
/** Every saved design of the project, and the results calculated from each of them. */
function Revisions({ id }: { id: string }) {
  const { tick, setDesign, design, materials } = useApp(), [h] = useLoad<Dict>(() => api(`/projects/${id}/history`), [id, tick]);
  if (!h?.revisions.length) return null;
  const used = (n: number) => h.records.filter((r: Dict) => r.revision === n && r.kind !== "revision").length;
  return <Panel title="Design history" note="Saving a changed design adds a revision. Earlier revisions are kept."><Table head={["Revision", "Design", "Material", "Load", "Results", "Saved", ""]} rows={h.revisions.map((r: Rec) => { const d = r.summary.design, g = d.geometry, now = JSON.stringify(d) === JSON.stringify(design);
    return [r.summary.number, `${g.topology} ${g.nx} x ${g.ny}, strut ${show("strut_width", g.strut_width, 3)}, depth ${show("depth", g.depth, 3)}`, materials.find((m) => m.id === d.material_id)?.name ?? d.material_id, `${num(d.load.pressure / 1e3)} kPa`, used(r.summary.number), when(r.created), now ? "shown" : <button className="btn quiet" onClick={() => setDesign(d)}>Show</button>]; })} /></Panel>;
}
function MaterialCard({ m }: { m: Dict }) {
  const GPa = (v: number) => `${num(v / 1e9, 4)} GPa`, MPa = (v: number) => `${num(v / 1e6, 4)} MPa`, tag = ({ sourced: "Sourced values", user: "Entered by you", example: "Example values" } as Dict)[m.provenance];
  const rows: [string, string][] = m.kind === "isotropic" ? [["Model", "Isotropic"], ["Density", `${m.density} kg/m³`], ["Young's modulus", GPa(m.E)], ["Poisson's ratio", num(m.nu)], ["Yield strength", MPa(m.yield_strength)]]
    : [["Model", "Orthotropic plies, laminate theory"], ["Layup through depth", `[${m.layup.map((a: number) => num(a)).join("/")}]`], ["Density", `${m.density} kg/m³`], ["Ply E1 / E2", `${GPa(m.ply.E1)} / ${GPa(m.ply.E2)}`], ["Ply G12 / nu12", `${GPa(m.ply.G12)} / ${num(m.ply.nu12)}`],
      ["Strength Xt / Xc", `${MPa(m.ply.Xt)} / ${MPa(m.ply.Xc)}`], ["Strength Yt / Yc / S", `${num(m.ply.Yt / 1e6)} / ${num(m.ply.Yc / 1e6)} / ${MPa(m.ply.S)}`], ["Effective axial E", GPa(m.effective_moduli.E_axial)]];
  return <div className="material"><span className={"chip " + m.provenance}>{tag}</span><dl>{[...rows, ["Failure criterion", m.failure_criterion]].map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
    <p className="note">{m.source}</p>{m.assumptions.map((a: string) => <p className="note" key={a}>Assumption: {a}.</p>)}</div>;
}
function AddMaterial({ done }: { done(id: string): void }) {
  const [kind, setKind] = useState("isotropic"), [name, setName] = useState(""), [v, setV] = useState<Dict<number>>({ density: 2700, E: 70e9, nu: 0.33, yield_strength: 200e6, E1: 130e9, E2: 9e9, nu12: 0.3, G12: 5e9, G13: 5e9, G23: 3e9, Xt: 1500e6, Xc: 1200e6, Yt: 40e6, Yc: 200e6, S: 70e6 });
  const [layup, setLayup] = useState("0/45/-45/45/-45/0".replace("45/-45/45/-45", "45/-45/-45/45"));
  const f = (k: string, label: string, unit = "", scale = 1) => <Num key={k} label={label} unit={unit} scale={scale} value={v[k]} onChange={(x) => setV({ ...v, [k]: x })} />;
  const iso = kind === "isotropic";
  return <div className="subform"><label className="field"><span>Name</span><input className="text" value={name} onChange={(e) => setName(e.target.value)} /></label>
    <Tabs label="Material model" value={kind} onChange={setKind} options={[["isotropic", "Isotropic"], ["laminate", "Laminate"]]} />
    <div className="grid2">{f("density", "Density", "kg/m³")}{iso ? [f("E", "Young's modulus", "GPa", 1e-9), f("nu", "Poisson's ratio"), f("yield_strength", "Yield strength", "MPa", 1e-6)]
      : [f("E1", "E1", "GPa", 1e-9), f("E2", "E2", "GPa", 1e-9), f("nu12", "nu12"), f("G12", "G12", "GPa", 1e-9), f("G13", "G13", "GPa", 1e-9), f("G23", "G23", "GPa", 1e-9), f("Xt", "Xt", "MPa", 1e-6), f("Xc", "Xc", "MPa", 1e-6), f("Yt", "Yt", "MPa", 1e-6), f("Yc", "Yc", "MPa", 1e-6), f("S", "S", "MPa", 1e-6)]}</div>
    {!iso && <label className="field"><span>Layup angles, bottom to top (symmetric and balanced)</span><input className="text" value={layup} onChange={(e) => setLayup(e.target.value)} /></label>}
    <Button kind="primary" disabled={!name.trim()} onClick={async () => {
      const ply = Object.fromEntries(["E1", "E2", "nu12", "G12", "G13", "G23", "Xt", "Xc", "Yt", "Yc", "S"].map((k) => [k, v[k]]));
      const r = await api("/materials", iso ? { name, kind, density: v.density, E: v.E, nu: v.nu, yield_strength: v.yield_strength } : { name, kind, density: v.density, ply, layup: layup.split("/").map(Number) });
      done(r.id);
    }}>Add material</Button></div>;
}

/* ================================================================ Simulation */
/** Turns one stored calculation into a coloured 3D view. */
export function overlayOf(b: Dict | undefined, view: string): Overlay | null {
  const f = b?.fields, g: Geometry | undefined = b?.config.geometry;
  if (!f || !g) return null;
  const size = 0.12 * Math.max(g.length, g.width), base = { nodes: f.nodes, elements: f.elements }, mx = Math.max(...f.uz.map(Math.abs)) || 1, w = f.uz.map((v: number) => v / mx);
  if (view === "deflection") return { ...base, height: w, exaggeration: size, color: f.uz.map((v: number) => -v * 1e3), label: `Downward displacement, drawn ${num(size / mx, 2)} x`, lo: 0, hi: mx * 1e3, unit: "mm" };
  if (view === "strength") return { ...base, height: w, exaggeration: 0, color: f.strength_index, perElement: true, label: `Strength index (${b!.strength_criterion})`, lo: 0, hi: Math.max(...f.strength_index) };
  const s = view === "buckling" ? f.buckling : f.modes[+view.slice(4)];
  return s && { ...base, height: s, exaggeration: size, color: s, label: view === "buckling" ? "Out-of-plane buckling shape, normalized" : `Mode ${+view.slice(4) + 1}, ${num(b!.frequencies_hz[+view.slice(4)], 4)} Hz, normalized`, lo: -1, hi: 1, diverging: true };
}
export function SimulationLab() {
  const { design, setDesign, project, refresh, meta, pick, jobs } = useApp();
  const r = useCurrent("simulation"), [view, setView] = useState("deflection"), [study, setStudy] = useState<Dict[] | null>(null);
  const b = r?.body, f = b?.fields, g: Geometry | undefined = b?.config.geometry;
  useEffect(() => setStudy(null), [r?.id]);
  const overlay = useMemo(() => overlayOf(b, view), [r, view]); // eslint-disable-line react-hooks/exhaustive-deps
  const solid = jobs.find((j) => j.kind === "solid" && j.status === "done")?.result;
  return <div className="split"><div className="side">
    <Panel title="Load case" note={`Uses the current ${design.geometry.topology} design, ${design.geometry.nx} x ${design.geometry.ny} cells.`}>
      <Num label="Uniform pressure" unit="kPa" scale={1e-3} value={design.load.pressure} min={1} max={1e7} onChange={(v) => setDesign({ ...design, load: { ...design.load, pressure: v } })} />
      <Select label="Edge support" value={design.load.support} onChange={(v) => setDesign({ ...design, load: { ...design.load, support: v } })} options={[["simply_supported", "Simply supported"], ["clamped", "Clamped"]]} />
      <p className="note">Supports hold the edges out of plane. In plane the edges can move.</p>
      <Button kind="primary wide" onClick={async () => { const n = await api("/simulate", { design, project: project?.id }); pick("simulation", n.id); refresh(); }}>Run calculation</Button></Panel>
    <Panel title="Results on record"><Picker kind="simulation" label="Calculation" />
      {b && <dl className="kv">{[["Solver", b.diagnostics.solver], ["Degrees of freedom", b.diagnostics.dofs], ["Relative residual", num(b.diagnostics.relative_residual, 2)], ["Load balance error", num(b.diagnostics.equilibrium_error, 2)], ["Solve time", secs(b.diagnostics.duration_s)]].map(([k, v]) => <div key={k as string}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>}</Panel>
  </div><div className="main">{!b || !g ? <Panel><Empty title="No calculation yet">Set the load, then run the calculation. A panel this size takes under a second.</Empty></Panel> : <>
    <Panel title={r!.name} note={<code>{r!.id}</code>} actions={<Tabs label="Result shown" value={view} onChange={setView} options={[["deflection", "Deflection"], ["strength", "Strength"], ...f.modes.map((m: unknown, i: number) => m ? [`mode${i}`, `Mode ${i + 1}`] : null).filter(Boolean), ...(f.buckling ? [["buckling", "Buckling"]] : [])] as [string, string][]} />}>
      <Viewer geometry={g} overlay={overlay} height={420} />
      <div className="stats">{OUT.map((k) => <Stat key={k} label={LABEL[k]} value={show(k, b.outputs[k])} sub={k === "strength_index" ? "failure at 1" : k === "buckling_load" ? `${b.buckling.governing.replaceAll("_", "-")} mode governs` : undefined} />)}</div>
      <Warn items={b.warnings} /></Panel>
    <div className="two">
      {b.plate && <Panel title="Against homogenized plate theory" note="The plate has infinitely many cells and no shear. Differences shrink as cells are added.">
        <Table head={["Quantity", "Frame", "Plate", "Ratio"]} rows={["deflection", "compliance", "frequency", "buckling_load"].map((k) => [LABEL[k], show(k, b.outputs[k]), show(k, b.plate[k]), num(b.outputs[k] / b.plate[k])])} /></Panel>}
      <Panel title="Numerical checks" actions={<><Button onClick={async () => setStudy(await api("/simulate/mesh-study", { design: r!.summary.design }))}>Refine mesh</Button><Button disabled={g.topology !== "orthogrid" || g.nx * g.ny > 16} title="Simply supported metal orthogrids up to 16 cells" onClick={() => api("/simulate/solid-check", { design: r!.summary.design })}>3D solid check</Button></>}>
        <JobBar kinds={["solid"]} />
        {study ? <Table head={["Elements per strut", ...["deflection", "strength_index", "frequency", "buckling_load"].map((k) => LABEL[k])]} rows={study.map((s) => [s.subdivisions, ...["deflection", "strength_index", "frequency", "buckling_load"].map((k) => `${(100 * s.change_vs_finest[k]).toFixed(3)}%`)])} />
          : <p className="note">Refining splits each strut into more elements and shows how far every result moves from the finest mesh.</p>}
        {solid && <p className="note">Last 3D solid check: the frame deflects {num(solid.ratio.deflection, 4)} times the solid ({solid.solid.dofs} degrees of freedom, {secs(solid.seconds)}).</p>}</Panel></div>
    <Panel title="How each number is calculated"><Table head={["Output", "Definition", "Calculation"]} rows={OUT.map((k) => [LABEL[k], meta.outputs[k].description, meta.outputs[k].path])} /></Panel></>}</div></div>;
}

/* ================================================================ Dataset */
export function DatasetLab() {
  const { meta, design, project } = useApp(), r = useCurrent("dataset");
  const [c, setC] = useState({ name: "Panel dataset", samples: 300, ood_samples: 60, method: "lhs", seed: 7 }), [bounds, setB] = useState<Dict<[number, number]>>(meta.default_bounds), [xk, setX] = useState("depth"), [yk, setY] = useState("deflection");
  const [rows] = useLoad<Dict[]>(() => (r ? api(`/datasets/${r.id}/rows`) : null), [r?.id]);
  const s = r?.summary, q = r?.body?.inspection, ok = rows?.filter((x) => x.status === "ok") ?? [];
  const names = [...meta.variables, ...OUT], opts = names.map((k: string) => [k, LABEL[k]] as [string, string]);
  const tip = (x: Dict) => <><span>{LABEL[xk]}: {show(xk, x[xk])}</span><span>{LABEL[yk]}: {show(yk, x[yk])}</span></>;
  return <div className="split"><div className="side"><Panel title="New dataset" note={`${design.geometry.topology}, ${num(design.load.pressure / 1e3)} kPa, simply supported. Lattice, material and load come from the current design.`}>
    <label className="field"><span>Name</span><input className="text" value={c.name} onChange={(e) => setC({ ...c, name: e.target.value })} /></label>
    <Select label="Sampling" value={c.method} onChange={(v) => setC({ ...c, method: v })} options={[["lhs", "Latin hypercube"], ["sobol", "Sobol sequence"]]} />
    <div className="grid2"><Num label="Designs" int value={c.samples} min={20} max={5000} onChange={(v) => setC({ ...c, samples: v })} /><Num label="Out-of-range designs" int value={c.ood_samples} min={0} max={2000} onChange={(v) => setC({ ...c, ood_samples: v })} /><Num label="Random seed" int value={c.seed} min={0} max={1e9} onChange={(v) => setC({ ...c, seed: v })} /></div>
    <h3>Design ranges</h3>{meta.variables.map((k: string) => { const [sc, u] = unitOf(k), int = k[0] === "n"; return <div className="range" key={k}><span>{LABEL[k]}{u && ` (${u})`}</span>
      {[0, 1].map((i) => <Num key={i} label={i ? "to" : "from"} int={int} scale={sc} value={bounds[k][i]} min={meta.limits[k][0]} max={meta.limits[k][1]} onChange={(v) => setB({ ...bounds, [k]: i ? [bounds[k][0], v] : [v, bounds[k][1]] })} />)}</div>; })}
    <Button kind="primary wide" onClick={() => api("/datasets", { ...c, project: project?.id, material_id: design.material_id, topology: design.geometry.topology, pressure: design.load.pressure, bounds })}>Generate dataset</Button></Panel></div>
    <div className="main"><JobBar kinds={["dataset"]} />{!r || !q || !s ? <Panel><Empty title="No dataset yet">Every design is solved by the frame model, so 360 designs take about a minute. Failed runs are kept and listed.</Empty></Panel> : <>
      <Panel title={r.name} note={<><Evidence kind="SYNTHETIC_DEMO" /> <code>{r.id}</code> version <code>{s.version}</code></>} actions={["csv", "parquet", "manifest"].map((f) => <Button key={f} onClick={() => download(`/datasets/${r.id}/file/${f}`, `${r.id}.${f === "manifest" ? "json" : f}`)}>{f === "manifest" ? "Manifest" : f.toUpperCase()}</Button>)}>
        <Picker kind="dataset" label="Dataset" />
        <div className="stats"><Stat label="Solved" value={q.ok} sub={`${q.failed} failed, ${q.rejected} rejected`} /><Stat label="Missing / invalid" value={`${q.missing} / ${q.invalid_outputs}`} /><Stat label="Duplicate designs" value={q.duplicates} /><Stat label="Outliers" value={q.outliers.length} sub="beyond 3 IQR in log scale" /><Stat label="Throughput" value={`${num(s.designs_per_second)} / s`} sub={`${s.workers} processes, ${secs(s.duration_s)}`} /></div>
        {q.errors.length > 0 && <details><summary>Designs without results</summary><Table head={["Design", "Status", "Reason"]} rows={q.errors.map((e: Dict) => [e.design_id, e.status, e.error])} /></details>}</Panel>
      <div className="two"><Panel title="Design space" actions={<><Select label="Horizontal" value={xk} onChange={setX} options={opts} /><Select label="Vertical" value={yk} onChange={setY} options={opts} /></>}>
        <Scatter log xl={axis(xk)} yl={axis(yk)} series={[{ name: "Inside training range", color: C.teal, points: ok.filter((x) => x.region === "domain").map((x) => ({ x: disp(xk, x[xk]), y: disp(yk, x[yk]), tip: <><b>{x.design_id}</b>{tip(x)}</> })) }, { name: "Out of range", color: C.brass, ring: true, points: ok.filter((x) => x.region === "ood").map((x) => ({ x: disp(xk, x[xk]), y: disp(yk, x[yk]), tip: <><b>{x.design_id}</b>{tip(x)}</> })) }]} /></Panel>
        <Panel title="Splits" note="Panels with the same cell counts always stay in one split, so test designs have cell counts the models never saw.">
          <Table head={["Split", "Designs", "Used for"]} rows={[["train", "fitting"], ["val", "choosing the model for each output"], ["calib", "setting interval widths"], ["test", "final scores, unseen cell counts"], ["ood", "scores outside the training range"]].map(([k, u]) => [k, s.splits[k] ?? 0, u])} />
          <p className="note">Cell-count groups shared between splits: {Object.values(q.group_leakage as Dict<number>).reduce((a, x) => a + x, 0)}. Groups in total: {q.coverage.groups}. Coverage discrepancy: {num(q.coverage.centered_discrepancy)} (lower is more even).</p></Panel></div>
      <Panel title="Distributions"><div className="hists">{names.map((k: string) => <Hist key={k} name={axis(k)} counts={q.histograms[k].counts} edges={q.histograms[k].edges.map((e: number) => disp(k, e))} />)}</div></Panel>
      <Panel title="Rank correlation" note="Spearman coefficients over all solved designs."><Matrix names={q.correlation.columns.map((k: string) => LABEL[k])} values={q.correlation.matrix} /></Panel></>}</div></div>;
}

/* ================================================================ Physics */
export function PhysicsLab() {
  const { project, sel, refresh } = useApp(), r = useCurrent("pinn"), ds = useCurrent("dataset");
  const [c, setC] = useState({ width: 28, layers: 3, adam_steps: 300, lbfgs_steps: 1600, learning_rate: 0.003, collocation: 384, seed: 0, hard_boundary: true, w_equilibrium: 1, w_kinematic: 1, w_boundary: 1, w_data: 0 }), [a, setA] = useState<[number, number]>([0.45, 0.3]);
  const [field, fe] = useLoad<Dict>(() => (r ? api(`/pinn/${r.id}/field?a1=${a[0]}&a2=${a[1]}`) : null), [r?.id, a[0], a[1]]);
  const n = (k: keyof typeof c, label: string, min: number, max: number, int = true) => <Num label={label} int={int} value={c[k] as number} min={min} max={max} onChange={(v) => setC({ ...c, [k]: v })} />;
  const h: Dict[] = r?.body?.history ?? [], acc = r?.summary.accuracy; void sel; void refresh;
  return <div className="split"><div className="side"><Panel title="Train a network" note="Training uses the governing equations only. The exact solution is used for scoring, never for fitting.">
    <div className="grid2">{n("width", "Neurons per layer", 4, 256)}{n("layers", "Hidden layers", 1, 8)}{n("adam_steps", "Adam steps", 0, 50000)}{n("lbfgs_steps", "L-BFGS steps", 0, 5000)}{n("learning_rate", "Learning rate", 1e-6, 0.1, false)}{n("collocation", "Points per step", 32, 20000)}{n("seed", "Random seed", 0, 1e9)}</div>
    <Select label="Edge conditions" value={c.hard_boundary ? "hard" : "soft"} onChange={(v) => setC({ ...c, hard_boundary: v === "hard" })} options={[["hard", "Built into the network"], ["soft", "Penalized in the loss"]]} />
    <h3>Loss weights</h3><div className="grid2">{n("w_equilibrium", "Equilibrium", 0, 1000, false)}{n("w_kinematic", "Kinematics", 0, 1000, false)}{!c.hard_boundary && n("w_boundary", "Boundary", 0, 1000, false)}{n("w_data", "Simulation data", 0, 1000, false)}</div>
    {c.w_data > 0 && <p className="note">Uses centre deflections from {ds ? ds.name : "a dataset, which you need to generate first"}. The frame model differs from the plate, so data and equations will compete.</p>}
    <Button kind="primary wide" onClick={() => api("/pinn", { config: c, project: project?.id, dataset: c.w_data > 0 ? ds?.id : null })}>Train PINN</Button></Panel></div>
    <div className="main"><JobBar kinds={["pinn"]} />
      <Panel title="The problem being solved" note="One network covers every simply supported panel, lattice and material, because all of them reduce to two numbers.">
        <div className="eq"><div><span>Kinematics</span><code>U = W<sub>xx</sub>, V = W<sub>yy</sub></code></div><div><span>Constitutive law, exact</span><code>P = -(α₁U + ½α₁₂V), Q = -(α₂V + ½α₁₂U)</code></div><div><span>Equilibrium</span><code>P<sub>xx</sub> + Q<sub>yy</sub> + 1 = 0</code></div><div><span>Simply supported edges</span><code>W = U = V = 0</code></div></div>
        <p className="note">W = wS/q with S = D₁₁/a⁴ + 2H/(a²b²) + D₂₂/b⁴, α₁ = D₁₁/(a⁴S), α₂ = D₂₂/(b⁴S), α₁₂ = 1 - α₁ - α₂.</p></Panel>
      {!r || !acc ? <Panel><Empty title="No trained network yet">The default settings train in about two minutes on a laptop processor.</Empty></Panel> : <>
        <Panel title={r.name} note={<code>{r.id}</code>}><Picker kind="pinn" label="Network" />
          <div className="stats"><Stat label="Median error" value={pct(acc.median_rel_l2)} sub="relative L2 against Navier's series" /><Stat label="Worst error" value={pct(acc.max_rel_l2)} sub={`over ${r.body!.evaluation.cases.length} parameter pairs`} /><Stat label="One-term baseline" value={`${pct(acc.one_term_median_rel_l2, 1)} / ${pct(acc.one_term_max_rel_l2, 1)}`} sub="median / worst" /><Stat label="Simulation labels" value={r.summary.labels_used} /><Stat label="Training" value={secs(r.summary.duration_s)} sub={`${r.summary.parameters} parameters, ${r.summary.device}`} /></div>
          <Warn items={r.summary.events} />
          <Lines logY x={h.map((x) => x.step)} xl="Training step (Adam, then L-BFGS)" yl="Mean squared residual" lines={[{ name: "Equilibrium", color: C.teal, y: h.map((x) => x.equilibrium) }, { name: "Kinematics", color: C.brass, y: h.map((x) => x.kinematic) }, ...(r.summary.config.hard_boundary ? [] : [{ name: "Boundary", color: C.rust, y: h.map((x) => x.boundary) }]), ...(h[0]?.data !== undefined ? [{ name: "Data", color: C.rust, y: h.map((x) => x.data) }] : []), { name: "Validation total", color: C.indigo, dash: true, y: h.map((x) => x.validation) }]} />
          <details><summary>Gradient norm during training</summary><Lines logY height={200} x={h.map((x) => x.step)} xl="Training step" yl="Gradient norm" lines={[{ name: "Gradient norm", color: C.teal, y: h.map((x) => x.grad_norm) }]} /></details></Panel>
        <Panel title="Solution field" note="Pick any stiffness split. The network was trained across all of them at once." actions={<><Num label="α₁" value={a[0]} min={0.01} max={0.98} onChange={(v) => setA([v, Math.min(a[1], +(1 - v).toFixed(4))])} /><Num label="α₂" value={a[1]} min={0.01} max={+(1 - a[0]).toFixed(4)} onChange={(v) => setA([a[0], v])} /></>}>
          {fe && <p role="alert" className="bad-text">{fe}</p>}
          {field && <div className="maps"><FieldMap title="PINN deflection W" values={field.pinn} /><FieldMap title="Exact series" values={field.exact} /><FieldMap title="Error" values={field.error} diverging /><FieldMap title="Equilibrium residual" values={field.equilibrium_residual} diverging /></div>}
          <p className="note">The residual is exactly 1 at the four corners for any field that meets the edge conditions. The loss is weighted to ignore those points.</p></Panel>
        <Panel title="Error across the parameter space"><Scatter xl="α₁" yl="Relative L2 error (%)" log={false} zero series={[{ name: "PINN", color: C.teal, points: r.body!.evaluation.cases.map((x: Dict) => ({ x: x.alpha1, y: 100 * x.rel_l2, tip: <><span>α₁ {x.alpha1}, α₂ {x.alpha2}</span><span>{pct(x.rel_l2)}</span></> })) }, { name: "One-term baseline", color: C.brass, ring: true, points: r.body!.evaluation.cases.map((x: Dict) => ({ x: x.alpha1, y: 100 * x.one_term_rel_l2, tip: <><span>α₁ {x.alpha1}, α₂ {x.alpha2}</span><span>{pct(x.one_term_rel_l2)}</span></> })) }]} /></Panel></>}</div></div>;
}

/* ================================================================ Surrogates */
/** Ticked at the start: the baseline, the simplest model, and the best ones of docs/MODEL_GENERALISATION_AUDIT.md. */
const USEFUL = ["plate", "ridge", "gp", "plate_gp", "mlp_ensemble"];
export function SurrogateLab() {
  const { meta, project, tick } = useApp(), ds = useCurrent("dataset"), pinn = useCurrent("pinn");
  const [chosen, setChosen] = useState<string[]>(meta.models.map((m: Dict) => m.id).filter((m: string) => USEFUL.includes(m))), [t, setT] = useState("deflection"), [open, setOpen] = useState<string | null>(null);
  const [res] = useLoad<Dict>(() => (ds ? api(`/datasets/${ds.id}/models`) : null), [ds?.id, tick]);
  const list: Rec[] = res?.models ?? [], shown = list.find((m) => m.id === open) ?? list.find((m) => m.id === res?.selection[t]?.record), curve = useCurrent("curve");
  const [full] = useLoad<Rec>(() => (shown ? api(`/records/${shown.id}`) : null), [shown?.id]);
  const spec = (id: string) => meta.models.find((m: Dict) => m.id === id) ?? { name: id, family: "linear" };
  const color = (id: string) => FAMILY[spec(id).family][0], have = list.filter((m) => m.summary.targets[t]);
  const bar = (split: string) => have.map((m) => ({ name: m.name, value: m.summary.targets[t][split]?.mape ?? 0, color: color(m.summary.model) })).sort((x, y) => x.value - y.value);
  const T = full?.body?.targets[t], P = full?.body?.predictions[t], needP = chosen.some((c) => spec(c).prior === "pinn"), k = unitOf(t)[0];
  const pts = (split: string, f: (a: number, p: number, i: number) => [number, number]) => P ? P.actual.map((a: number, i: number) => [a, P.predicted[i], i]).filter((x: number[]) => P.split[x[2]] === split).map(([a, p, i]: number[]) => { const [x, y] = f(a, p, i); return { x, y, id: P.design_id[i], tip: <><span>Frame: {show(t, a)}</span><span>Predicted: {show(t, p)}</span></> }; }) : [];
  const fams = [...new Map(have.map((m) => FAMILY[spec(m.summary.model).family])).entries()];
  const err = P && pts("test", (a, p) => [a, 100 * (p / a - 1)]).map((q: Dict) => q.y as number), bins = err?.length ? histogram(err) : null;
  if (!ds) return <Panel><Empty title="Models need a dataset">Generate a dataset first. Models learn to reproduce the frame model from its solved designs.</Empty></Panel>;
  return <div className="split"><div className="side"><Panel title="Train models" note={<>On {ds.name}, <code>{ds.summary.version}</code></>}><Picker kind="dataset" label="Dataset" /><Picker kind="pinn" label="Network for PINN models" />
    <p className="note">Suggested: the formula, the simplest model and the three that did best on unseen panels. <button className="link" onClick={() => setChosen(chosen.length === meta.models.length ? meta.models.map((m: Dict) => m.id).filter((m: string) => USEFUL.includes(m)) : meta.models.map((m: Dict) => m.id))}>{chosen.length === meta.models.length ? "Back to the suggestion" : "Tick all"}</button></p>
    <div className="checks">{meta.models.map((m: Dict) => <label key={m.id} title={m.description}><input type="checkbox" checked={chosen.includes(m.id)} onChange={(e) => setChosen(e.target.checked ? [...chosen, m.id] : chosen.filter((x) => x !== m.id))} /><span><b>{m.name}</b><small>{m.description}</small></span></label>)}</div>
    {needP && !pinn && <p className="note">Train a PINN on the Physics network page first, or clear the two PINN models.</p>}
    <Button kind="primary wide" disabled={!chosen.length || (needP && !pinn)} onClick={() => api("/models", { dataset: ds.id, models: chosen, pinn: pinn?.id, project: project?.id })}>Train {chosen.length} models</Button></Panel></div>
    <div className="main"><JobBar kinds={["models", "curve"]} />{!res ? <p className="note" role="status">Reading model records.</p> : !list.length ? <Panel><Empty title="No models trained on this dataset">All models get the same inputs, splits and scoring, so their errors are directly comparable.</Empty></Panel> : <>
      <Panel title="Error on unseen designs" note="Mean relative error against the frame model. This is surrogate fidelity, not experimental accuracy." actions={<Select label="Output" value={t} onChange={setT} options={OUT.map((o) => [o, LABEL[o]])} />}>
        <div className="legend">{fams.map(([c, n]) => <span key={n}><i style={{ background: c }} />{n}</span>)}</div>
        <div className="two flat"><Bars log rows={bar("test")} xl="Held-out test set" fmt={(v) => pct(v, v < 0.001 ? 3 : 2)} /><Bars log rows={bar("ood")} xl="Outside the training range" fmt={(v) => pct(v, v < 0.001 ? 3 : 2)} /></div>
        {t === "mass" && <p className="note">The physics models use the exact strut-union area, so mass is known rather than predicted.</p>}</Panel>
      <Panel title={`All metrics: ${LABEL[t].toLowerCase()}`} note="Select a row to inspect that model."><Table active={have.findIndex((m) => m.id === shown?.id)} onRow={(i) => setOpen(have[i].id)} head={["Model", `MAE${unitOf(t)[1] && ` (${unitOf(t)[1]})`}`, "RMSE", "R²", "Max error", "95th pct.", "Test rel.", "OOD rel.", "Fit, all outputs", "Latency", "Size"]}
        rows={have.map((m) => { const x = m.summary.targets[t].test; return [<>{m.name}{res!.selection[t]?.record === m.id && <span className="chip sourced">chosen</span>}</>, num(x.mae * k), num(x.rmse * k), num(x.r2, 5), num(x.max_abs * k), num(x.p95_abs * k), pct(x.mape), pct(m.summary.targets[t].ood?.mape), secs(m.summary.fit_seconds), `${num(m.summary.latency_ms)} ms`, `${num(m.summary.size_bytes / 1e3)} kB`]; })} />
        <p className="note">"Chosen" is the model with the lowest validation error for this output. Test and out-of-range scores play no part in the choice. Latency is for the model alone: plate theory and the exact strut area, which a new panel needs first, take longer than that.</p></Panel>
      {P && shown && <><div className="two"><Panel title={`${shown.name}: predicted against frame`}><Scatter log identity xl={`Frame ${axis(t).toLowerCase()}`} yl={`Predicted ${axis(t).toLowerCase()}`} series={[{ name: "Test", color: C.teal, points: pts("test", (a, p) => [a * k, p * k]) }, { name: "Out of range", color: C.brass, ring: true, points: pts("ood", (a, p) => [a * k, p * k]) }]} /></Panel>
        <Panel title="Residuals"><Scatter zero xl={`Frame ${axis(t).toLowerCase()}`} yl="Relative error (%)" series={[{ name: "Test", color: C.teal, points: pts("test", (a, p) => [a * k, 100 * (p / a - 1)]) }, { name: "Out of range", color: C.brass, ring: true, points: pts("ood", (a, p) => [a * k, 100 * (p / a - 1)]) }]} /></Panel></div>
        <div className="two"><Panel title="Which inputs the learned part relies on" note="Increase in log error when one input is shuffled. A physics prior keeps its own inputs.">{T.importance ? <Bars rows={Object.entries(T.importance as Dict<number>).map(([v, x]) => ({ name: LABEL[v], value: x, color: C.teal })).sort((a, b) => b.value - a.value)} xl="Error increase" /> : <p className="note">Nothing is fitted in this model.</p>}</Panel>
          <Panel title="Test error distribution">{bins && <Hist name="Relative error (%)" counts={bins.counts} edges={bins.edges} />}{T.notes.length > 0 && <p className="note">Fitting note: {T.notes[0]}</p>}</Panel></div></>}
      <Panel title="How much data does each approach need?" note="Test error against training-set size, averaged over three random subsets." actions={<Button disabled={!pinn} onClick={() => api("/learning-curve", { dataset: ds.id, target: t === "mass" ? "compliance" : t, pinn: pinn?.id, project: project?.id, models: ["gradient_boosting", "mlp", "gp", "plate_gp", "pinn", "pinn_gp"] })}>Measure for {(t === "mass" ? "compliance" : LABEL[t]).toLowerCase()}</Button>}>
        {curve ? <Curve r={curve} name={(m) => spec(m).name} /> : <Empty title="Not measured yet">Takes about a minute.</Empty>}</Panel></>}</div></div>;
}
const histogram = (v: number[]) => { const lo = Math.min(...v), hi = Math.max(...v), n = 14, w = (hi - lo) / n || 1, counts = Array(n).fill(0); v.forEach((x) => counts[Math.min(n - 1, Math.floor((x - lo) / w))]++); return { counts, edges: Array.from({ length: n + 1 }, (_, i) => lo + i * w) }; };
export function Curve({ r, name }: { r: Rec; name(m: string): string }) {
  const rows: Dict[] = r.body!.rows, x = [...new Set(rows.map((q) => q.n as number))].sort((a, b) => a - b), pal: Dict<[string, boolean]> = { gradient_boosting: [C.brass, false], mlp: [C.indigo, true], gp: [C.indigo, false], pinn: [C.rust, false], plate_gp: [C.teal, true], pinn_gp: [C.teal, false] };
  return <Lines logX logY x={x} xl="Training designs" yl={`${LABEL[r.summary.target]}: relative error (%)`} lines={r.summary.models.map((m: string) => ({ name: name(m), color: pal[m]?.[0] ?? C.grey, dash: pal[m]?.[1], dots: true, y: x.map((n) => { const q = rows.find((z) => z.model === m && z.n === n); return q ? 100 * q.test_mape : null; }) }))} />;
}

/* ================================================================ Reliability */
export function ReliabilityLab() {
  const { design, tick, meta } = useApp(), ds = useCurrent("dataset"), [t, setT] = useState("deflection"), [v, setV] = useState("depth"), [base, setBase] = useState<Dict<number> | null>(null);
  const [res] = useLoad<Dict>(() => (ds ? api(`/datasets/${ds.id}/models`) : null), [ds?.id, tick]);
  const b = base ?? (design.geometry as unknown as Dict<number>), q = useMemo(() => Object.fromEntries(meta.variables.map((k: string) => [k, b[k]])), [JSON.stringify(b)]); // eslint-disable-line react-hooks/exhaustive-deps
  const ready = !!res && Object.keys(res.selection).length > 0;
  const [sw, se, busy] = useLoad<Dict>(() => (ds && ready ? api("/sweep", { dataset: ds.id, base: q, variable: v }) : null), [ds?.id, ready, JSON.stringify(q), v, tick]);
  const [one, oe] = useLoad<Dict>(() => (ds && ready ? api("/predict", { dataset: ds.id, designs: [q] }) : null), [ds?.id, ready, JSON.stringify(q), tick]);
  if (!ds || !ready) return <Panel><Empty title="Reliability needs trained models">Generate a dataset, train surrogates, and this page shows where their predictions hold and where they fail.</Empty></Panel>;
  const p = one?.predictions[0], pr = sw?.predictions ?? [], k = unitOf(t)[0], sel = res!.selection, word: Dict = { inside: "Inside the training range", sparse: "Inside the range, few designs nearby", outside: "Outside the training range" };
  const rec: Rec[] = res!.models, cov = (o: string, s: string) => rec.find((m) => m.id === sel[o].record)!.summary.targets[o].cov90[s], narrow = (o: string) => (cov(o, "test") ?? 1) < 0.8; // 90% was asked for
  return <div className="split"><div className="side"><Panel title="Ask for a prediction" note="Try values outside the training range to see the warning."><Picker kind="dataset" label="Dataset" />
    <div className="grid2">{meta.variables.map((x: string) => <Num key={x} label={LABEL[x]} unit={unitOf(x)[1]} scale={unitOf(x)[0]} int={x[0] === "n"} value={b[x]} min={meta.limits[x][0]} max={meta.limits[x][1]} onChange={(n) => setBase({ ...q, [x]: n })} />)}</div>
    {base && <button className="btn quiet" onClick={() => setBase(null)}>Use current design</button>}</Panel>
    {p && <div className={"verdict " + p.domain} role="status"><b>{word[p.domain]}</b><span>{p.reason ? p.reason[0].toUpperCase() + p.reason.slice(1) + "." : `Distance to training designs is ${num(p.distance, 2)} of the limit.`}</span></div>}</div>
    <div className="main">
      <Panel title="Prediction with 90% intervals" note={p?.interval_valid ? "Intervals are calibrated on held-out designs." : "The intervals below are not valid here: calibration only covers the training range."}>
        {oe && <p className="bad-text" role="alert">{oe}</p>}
        {p && <Table head={["Output", "Prediction", "90% interval", "Model", "Test coverage", "OOD coverage"]} rows={OUT.filter((o) => p.outputs[o]).map((o) => [LABEL[o], show(o, p.outputs[o].value), <span className={p.interval_valid ? "" : "struck"}>{show(o, p.outputs[o].lo)} to {show(o, p.outputs[o].hi)}</span>, sel[o].name, narrow(o) ? <b className="bad-text">{pct(cov(o, "test"), 0)}</b> : pct(cov(o, "test"), 0), pct(cov(o, "ood"), 0)])} />}
        {p && OUT.some((o) => p.outputs[o] && narrow(o)) && <p className="bad-text">Too narrow on unseen panels: {OUT.filter((o) => p.outputs[o] && narrow(o)).map((o) => `${LABEL[o].toLowerCase()} (${pct(cov(o, "test"), 0)} instead of 90%)`).join(", ")}. Solve the frame model before relying on {OUT.filter((o) => p.outputs[o] && narrow(o)).length > 1 ? "these values" : "this value"}.</p>}
        <p className="note">Coverage is the share of designs whose true value fell inside the nominal 90% interval. Outside the training range nothing guarantees it.</p></Panel>
      <Panel title="Through the edge of the training range" note="One input varies, the rest stay fixed. The frame model is solved at every point for comparison." actions={<><Select label="Input" value={v} onChange={setV} options={meta.variables.map((x: string) => [x, LABEL[x]])} /><Select label="Output" value={t} onChange={setT} options={OUT.map((o) => [o, LABEL[o]])} /></>}>
        {se && <p className="bad-text" role="alert">{se}</p>}{busy && <p className="note" role="status">Solving the frame model along the sweep.</p>}
        {sw && sw.predictions[0].outputs[t] && <><Lines logY x={sw.x.map((x: number) => disp(sw.variable, x))} xl={axis(sw.variable)} yl={axis(t)} shade={sw.bounds.map((x: number) => disp(sw.variable, x)) as [number, number]} shadeLabel="Training range"
          lines={[{ name: `Prediction and interval (${sel[t].name})`, color: C.teal, y: pr.map((x: Dict) => x.outputs[t].value * k), band: pr.map((x: Dict) => [x.outputs[t].lo === null ? null : x.outputs[t].lo * k, x.outputs[t].hi === null ? null : x.outputs[t].hi * k]) }, { name: "Frame model", color: C.brass, dash: true, dots: true, y: sw.truth.map((x: Dict) => x[t] * k) }]} />
          <Lines height={190} x={sw.x.map((x: number) => disp(sw.variable, x))} xl={axis(sw.variable)} yl="Relative error (%)" shade={sw.bounds.map((x: number) => disp(sw.variable, x)) as [number, number]} shadeLabel="Training range" lines={[{ name: "Error", color: C.rust, dots: true, y: pr.map((x: Dict, i: number) => 100 * (x.outputs[t].value / sw.truth[i][t] - 1)) }]} /></>}</Panel>
      <Panel title="Interval calibration" note={`${LABEL[t]}: actual coverage against the level asked for. Points on the diagonal are well calibrated.`}><Calibration rec={rec.find((m) => m.id === sel[t].record)!} t={t} /></Panel></div></div>;
}
function Calibration({ rec, t }: { rec: Rec; t: string }) {
  const [r] = useLoad<Rec>(() => api(`/records/${rec.id}`), [rec.id]), c = r?.body?.targets[t].coverage;
  if (!c) return null;
  const x = c.test.map((q: Dict) => 100 * q.level);
  return <Lines height={260} x={x} xl="Requested level (%)" yl="Actual coverage (%)" lines={[{ name: "Test set", color: C.teal, dots: true, y: c.test.map((q: Dict) => 100 * q.coverage) }, ...(c.ood ? [{ name: "Out of range", color: C.brass, dots: true, y: c.ood.map((q: Dict) => 100 * q.coverage) }] : []), { name: "Ideal", color: C.grey, dash: true, y: x }]} />;
}

/* ================================================================ Optimization */
export function OptimizationLab() {
  const { project, meta, tick, jobs, setDesign, design, go } = useApp(), ds = useCurrent("dataset"), r = useCurrent("optimization");
  const [c, setC] = useState<Dict>({ objectives: ["mass", "deflection"], length: 0.7, width: 0.6, max_strength_index: 0.5, max_deflection: 0.004, min_frequency: 40, min_buckling_load: 10000, population: 60, generations: 60, seed: 1, conservative: true, evaluator: "surrogate", verify: 24, baseline_samples: 60 }), [id, setId] = useState<string | null>(null);
  const [res] = useLoad<Dict>(() => (ds ? api(`/datasets/${ds.id}/models`) : null), [ds?.id, tick]), robust = useRecords("robustness");
  const b = r?.body, pf: Dict[] = b?.candidates.filter((x: Dict) => x.pareto) ?? [], cur = b?.candidates.find((x: Dict) => x.id === id) ?? pf[Math.floor(pf.length / 2)];
  const rob = robust?.find((x) => x.refs.optimization === r?.id && x.summary.candidate === cur?.id), [robBody] = useLoad<Rec>(() => (rob ? api(`/records/${rob.id}`) : null), [rob?.id]);
  if (!ds) return <Panel><Empty title="Optimization needs a dataset">Generate a dataset and train surrogates first. The search uses them, then the frame model checks every candidate.</Empty></Panel>;
  const lim = (k: string, label: string, out: string) => <div className="limit" key={k}><input type="checkbox" aria-label={`Apply: ${label}`} checked={c[k] !== null} onChange={(e) => setC({ ...c, [k]: e.target.checked ? ({ max_strength_index: 0.5, max_deflection: 0.004, min_frequency: 40, min_buckling_load: 10000 } as Dict)[k] : null })} />
    {c[k] !== null ? <Num label={label} unit={unitOf(out)[1]} scale={unitOf(out)[0]} value={c[k]} min={1e-9} max={1e12} onChange={(v) => setC({ ...c, [k]: v })} /> : <span className="off">{label}: no limit</span>}</div>;
  const [o1, o2] = b?.config.objectives ?? c.objectives, pt = (x: Dict) => ({ x: disp(o1, x.outputs[o1]), y: disp(o2, x.outputs[o2]), id: x.id, tip: <><span>{LABEL[o1]}: {show(o1, x.outputs[o1])}</span><span>{LABEL[o2]}: {show(o2, x.outputs[o2])}</span></> });
  const need = c.evaluator === "surrogate" && !Object.keys(res?.selection ?? {}).length, obj = meta.objectives.map((o: string) => [o, `${["frequency", "buckling_load"].includes(o) ? "Maximize" : "Minimize"} ${LABEL[o].toLowerCase()}`]);
  const goal = (i: number) => (c.targets?.[c.objectives[i]] !== undefined ? "=" : "") + c.objectives[i], goals = [...obj, ...meta.objectives.map((o: string) => ["=" + o, `Reach a set ${LABEL[o].toLowerCase()}`])], start: Dict = { mass: 1, deflection: 0.002, compliance: 0.5, frequency: 60, buckling_load: 20000 };
  const aim = (i: number, v: string) => { const k = v.replace("=", ""), objectives = c.objectives.map((o: string, j: number) => (j === i ? k : o)), was = c.targets ?? {}, t = Object.fromEntries(Object.entries({ ...was, ...(v[0] === "=" ? { [k]: was[k] ?? start[k] } : {}) }).filter(([o]) => objectives.includes(o) && !(o === k && v[0] !== "="))); setC({ ...c, objectives, targets: t }); };
  const g = b?.guard;
  void jobs;
  return <div className="split"><div className="side"><Panel title="Search setup"><Picker kind="dataset" label="Dataset" />
    {["First objective", "Second objective"].map((n, i) => <div key={n}><Select label={n} value={goal(i)} onChange={(v) => aim(i, v)} options={goals as [string, string][]} />{c.targets?.[c.objectives[i]] !== undefined && <Num label="Wanted value" unit={unitOf(c.objectives[i])[1]} scale={unitOf(c.objectives[i])[0]} value={c.targets[c.objectives[i]]} min={1e-9} max={1e12} onChange={(v) => setC({ ...c, targets: { ...c.targets, [c.objectives[i]]: v } })} />}</div>)}
    <h3>Required panel size</h3><div className="grid2">{(["length", "width"] as const).map((k) => <Num key={k} label={LABEL[k]} unit="mm" scale={1000} value={c[k]} min={ds.summary.config.bounds[k][0]} max={ds.summary.config.bounds[k][1]} onChange={(v) => setC({ ...c, [k]: v })} />)}</div>
    <h3>Constraints</h3>{lim("max_strength_index", "Strength index at most", "strength_index")}{lim("max_deflection", "Deflection at most", "deflection")}{lim("min_frequency", "Frequency at least", "frequency")}{lim("min_buckling_load", "Buckling load at least", "buckling_load")}
    <details><summary>Search settings</summary><div className="grid2"><Num label="Population" int value={c.population} min={8} max={400} onChange={(v) => setC({ ...c, population: v })} /><Num label="Generations" int value={c.generations} min={1} max={500} onChange={(v) => setC({ ...c, generations: v })} /><Num label="Random seed" int value={c.seed} min={0} max={1e9} onChange={(v) => setC({ ...c, seed: v })} /><Num label="Baseline designs" int value={c.baseline_samples} min={0} max={1000} onChange={(v) => setC({ ...c, baseline_samples: v })} /></div>
      <Select label="Evaluate designs with" value={c.evaluator} onChange={(v) => setC({ ...c, evaluator: v })} options={[["surrogate", "Surrogates (fast)"], ["frame", "Frame model (slow, exact)"]]} />
      <label className="check"><input type="checkbox" checked={c.conservative} onChange={(e) => setC({ ...c, conservative: e.target.checked })} />Judge constraints at the unfavourable interval edge</label>
      <label className="check"><input type="checkbox" checked={c.stay_inside !== false} onChange={(e) => setC({ ...c, stay_inside: e.target.checked })} />Keep away from regions with few training designs</label></details>
    {need && <p className="note">Train surrogates for this dataset first, or evaluate with the frame model.</p>}{c.objectives[0] === c.objectives[1] && <p className="note">Choose two different objectives.</p>}
    <Button kind="primary wide" disabled={need || c.objectives[0] === c.objectives[1]} onClick={() => { setId(null); return api("/optimize", { dataset: ds.id, project: project?.id, config: c }); }}>Search designs</Button></Panel></div>
    <div className="main"><JobBar kinds={["optimization", "robustness"]} />{!b ? <Panel><Empty title="No search yet">NSGA-II explores the trade-off, then every candidate is solved again with the frame model before it is shown as feasible.</Empty></Panel> : <>
      <Panel title="Trade-off" note={b.statement} actions={<Button onClick={() => download(`/optimize/${r!.id}/candidates.csv`, `${r!.id}.csv`)}>Candidates CSV</Button>}><Picker kind="optimization" label="Search" />
        {pf.length ? <Scatter height={340} xl={axis(o1)} yl={axis(o2)} active={cur?.id} onPick={setId} series={[{ name: "Pareto candidates, frame-checked", color: C.teal, points: pf.map(pt) }, { name: "Best of plain sampling", color: C.brass, ring: true, points: b.baseline_front.map((x: Dict) => ({ ...pt(x), id: undefined })) }, ...(b.candidates.some((x: Dict) => !x.feasible) ? [{ name: "Rejected by frame check", color: C.rust, points: b.candidates.filter((x: Dict) => !x.feasible).map(pt) }] : [])]} />
          : <Empty title="No feasible design found">Every candidate broke a constraint when solved with the frame model. Relax a limit or widen the dataset ranges.</Empty>}
        <div className="stats"><Stat label="Pareto candidates" value={pf.length} /><Stat label="Rejected by frame check" value={b.rejected_by_frame} sub={`of ${b.candidates.length} candidates`} /><Stat label="Evaluations" value={b.evaluations.surrogate || b.evaluations.frame} sub={b.evaluations.surrogate ? `surrogate, then ${b.evaluations.frame} frame solves` : "frame solves"} />{b.hypervolume && <Stat label="Dominated area" value={`${num(b.hypervolume.optimized / (b.hypervolume.baseline || NaN))} x`} sub="relative to plain sampling" />}{g?.intervals_held && <Stat label="Predictions that held" value={`${g.intervals_held[0]} of ${g.intervals_held[1]}`} sub="frame result inside the 90% interval" />}<Stat label="Search time" value={secs(b.search_seconds)} sub={`check ${secs(b.verify_seconds)}`} /></div>
        {g && g.sparse > 0 && <Warn items={[`${g.sparse} candidates lie where few training designs are near. Trust their frame result, not the prediction`]} />}</Panel>
      {cur && <Panel title={`Candidate ${cur.id}`} note={cur.feasible ? "Meets every constraint in the frame model." : "Breaks a constraint in the frame model."} actions={<><Button onClick={() => { setDesign({ ...design, geometry: { topology: b.topology, ...cur.design }, material_id: b.material.id, load: { pressure: b.pressure, support: "simply_supported" } }); go("geometry"); }}>Open in Geometry</Button><Button onClick={() => api(`/optimize/${r!.id}/robustness`, { candidate: cur.id, project: project?.id })}>Test robustness</Button></>}>
        <div className="two flat"><Viewer height={300} laminate={b.material.kind === "laminate"} geometry={{ topology: b.topology, ...cur.design }} /><div><Table head={["Constraint", "Limit", "Frame result", "Margin"]} rows={b.constraints.map((k: Dict) => { const v = cur.outputs[k.output]; return [<span title={k.source}>{LABEL[k.output]}</span>, `${k.sense === "max" ? "at most" : "at least"} ${show(k.output, k.limit)}`, show(k.output, v), pct(k.sense === "max" ? 1 - v / k.limit : v / k.limit - 1, 1)]; })} />
          <dl className="kv"><div><dt>Cells</dt><dd>{cur.design.nx} x {cur.design.ny}</dd></div><div><dt>Strut width</dt><dd>{show("strut_width", cur.design.strut_width)}</dd></div><div><dt>Depth</dt><dd>{show("depth", cur.design.depth)}</dd></div><div><dt>Mass</dt><dd>{show("mass", cur.outputs.mass)}</dd></div>{Object.entries(cur.search_values as Dict<number>).map(([k, v]) => <div key={k}><dt>{LABEL[k]}, search against frame</dt><dd>{pct(v / cur.outputs[k] - 1, 3)}</dd></div>)}{cur.domain && <div><dt>Training designs near</dt><dd>{cur.domain.status === "inside" ? "enough" : <b className="bad-text">too few</b>}</dd></div>}</dl></div></div>
        <Approve key={cur.id} search={r!.id} id={cur.id} ok={cur.feasible} />
        {robBody?.body && <Robust b={robBody.body} />}</Panel>}
      <Panel title="All candidates"><Table active={b.candidates.findIndex((x: Dict) => x.id === cur?.id)} onRow={(i) => setId(b.candidates[i].id)} head={["Id", "Cells", "Strut width", "Depth", ...OUT.map((k) => LABEL[k]), "Status"]} rows={b.candidates.map((x: Dict) => [x.id, `${x.design.nx} x ${x.design.ny}`, show("strut_width", x.design.strut_width, 3), show("depth", x.design.depth, 3), ...OUT.map((k) => show(k, x.outputs[k], 3)), x.pareto ? "Pareto" : x.feasible ? "Dominated" : <b className="bad-text">Infeasible</b>])} /></Panel>
      <Panel title="Search progress"><Lines height={200} x={b.history.map((h: Dict) => h.generation)} xl="Generation" yl="Feasible designs in population" lines={[{ name: "Feasible", color: C.teal, y: b.history.map((h: Dict) => h.feasible) }]} /></Panel></>}</div></div>;
}
/** The engineer's decision on one design. Stored beside the search, never as a certificate. */
function Approve({ search, id, ok }: { search: string; id: string; ok: boolean }) {
  const { tick, refresh, project } = useApp(), [past] = useLoad<Rec[]>(() => api(`/decisions/${search}`), [search, tick]), [note, setNote] = useState(""), mine = past?.find((d) => d.summary.accepted.includes(id));
  if (mine) return <p className="lead" role="status">Approved by a person <small>{when(mine.created)}{mine.summary.note && `. ${mine.summary.note}`}. This is a design decision, not a certification.</small></p>;
  return <div className="decide"><label className="field"><span>Reason or remark (optional)</span><input className="text" value={note} onChange={(e) => setNote(e.target.value)} /></label><Button disabled={!ok} onClick={async () => { await api(`/decisions/${search}`, { verdict: "approved", accepted: [id], note, project: project?.id }); refresh(); }}>Approve this design</Button></div>;
}
function Robust({ b }: { b: Dict }) {
  const ins: [string, string][] = [["stiffness", "Stiffness"], ["load", "Load"], ["d_width", "Strut width error"], ["d_depth", "Depth error"]], outs = Object.keys(b.sensitivity);
  return <div className="robust"><h3>Robustness</h3><p>{pct(b.feasible_fraction, 0)} of {b.samples} varied panels stayed feasible (95% interval {pct(b.feasible_ci95[0], 0)} to {pct(b.feasible_ci95[1], 0)}).</p>
    <p className="note">Assumed scatter, not measured data: stiffness {pct(b.assumptions.stiffness_cv, 0)}, load {pct(b.assumptions.load_cv, 0)}, section size {num(b.assumptions.tolerance_m * 1e3)} mm.</p>
    <Table head={["Output", "5th to 95th percentile", ...ins.map(([, n]) => `${n}, rank corr.`)]} rows={outs.map((o) => [LABEL[o], `${show(o, b.quantiles[o][0])} to ${show(o, b.quantiles[o][2])}`, ...ins.map(([k]) => num(b.sensitivity[o][k], 2))])} /></div>;
}

/* ================================================================ Reports, Analyst, Settings */
const RECORDS: [string, string][] = [["simulation", "Calculation"], ["verification", "Verification"], ["dataset", "Dataset and its models"], ["pinn", "PINN"], ["optimization", "Optimization"], ["robustness", "Robustness"], ["validation", "Comparison with tests"], ["plan", "Proposed tests or simulations"]];
function useChoice(kinds: [string, string][]) {
  const all = Object.fromEntries(RECORDS.map(([k]) => [k, useCurrent(k)])), [off, setOff] = useState<string[]>([]); // fixed list, so hook order is stable
  const ids = Object.fromEntries(kinds.filter(([k]) => all[k] && !off.includes(k)).map(([k]) => [k, all[k]!.id]));
  return { ids, ui: <div className="checks">{kinds.map(([k, n]) => <label key={k}><input type="checkbox" disabled={!all[k]} checked={!!ids[k]} onChange={(e) => setOff(e.target.checked ? off.filter((x) => x !== k) : [...off, k])} /><span><b>{n}</b><small>{all[k] ? `${all[k]!.name} (${all[k]!.id})` : "none yet"}</small></span></label>)}</div> };
}
function useOllama() {
  const [s, , busy] = useLoad<Dict>(() => api("/analyst"), []), [m, setM] = useState("");
  return { s, busy, m, ui: s?.available && s.models.length ? <Select label="Wording by" value={m} onChange={setM} options={[["", "Rules only, no model"], ...s.models.map((x: string) => [x, x] as [string, string])]} /> : <p className="note">{busy ? "Looking for Ollama." : "Ollama is not running, so findings come from built-in rules."}</p> };
}
export function Reports() {
  const { project } = useApp(), list = useRecords("report"), { ids, ui } = useChoice(RECORDS), ai = useOllama(), [title, setTitle] = useState("Lattice panel design study"), [open, setOpen] = useState<string | null>(null), id = open ?? list?.[0]?.id;
  const [html] = useLoad<string>(() => (id ? raw(`/reports/${id}/html`).then((r) => r.text()) : null), [id]);
  return <div className="split"><div className="side"><Panel title="New report" note="Includes the newest or currently selected record of each kind."><label className="field"><span>Title</span><input className="text" value={title} onChange={(e) => setTitle(e.target.value)} /></label>{ui}{ai.ui}
    <Button kind="primary wide" disabled={!Object.keys(ids).length || !title.trim()} onClick={() => { setOpen(null); return api("/reports", { title, project: project?.id, model: ai.m || null, records: project ? { project: project.id, ...ids } : ids }); }}>Build report</Button></Panel></div>
    <div className="main"><JobBar kinds={["report"]} />{!list?.length || !id ? <Panel><Empty title="No reports yet">A report gathers stored results and labels each section as calculated, predicted, assumed or AI-written.</Empty></Panel>
      : <Panel title={list.find((r) => r.id === id)?.name} note={<code>{id}</code>} actions={<><Button onClick={() => download(`/reports/${id}/html`, `${id}.html`)}>HTML</Button><Button onClick={() => download(`/reports/${id}/md`, `${id}.md`)}>Markdown</Button>{window.lattice && <Button onClick={() => window.lattice!.savePdf(id)}>Save PDF</Button>}</>}>
        {list.length > 1 && <Select label="Report" value={id} onChange={setOpen} options={list.map((r) => [r.id, `${r.name}, ${when(r.created)}`])} />}{html && <iframe className="report" sandbox="" title="Report preview" srcDoc={html} />}</Panel>}</div></div>;
}
export function Analyst() {
  const { jobs } = useApp(), kinds = RECORDS.filter(([k]) => ["simulation", "dataset", "pinn", "optimization"].includes(k)), { ids, ui } = useChoice(kinds), ai = useOllama(), [q, setQ] = useState(""), a = jobs.find((j) => j.kind === "analyst" && j.status === "done")?.result;
  return <div className="split"><div className="side"><Panel title="Explain results" note="Runs on this computer. Nothing is sent to the internet.">{ui}{ai.ui}{ai.m && <label className="field"><span>Question (optional)</span><textarea rows={3} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Which predictions should I not trust?" /></label>}
    <Button kind="primary wide" disabled={!Object.keys(ids).length} onClick={() => api("/analyst", { records: ids, question: q, model: ai.m || null })}>Explain</Button>{ai.m && <p className="note">Local models can take a few minutes on a processor without a graphics card.</p>}</Panel></div>
    <div className="main"><JobBar kinds={["analyst"]} />{!a ? <Panel><Empty title="Nothing explained yet">Each finding cites the stored values it rests on. Findings are interpretation, not certification.</Empty></Panel> : <>
      {a.rules && <Panel title="Findings" note="Derived by built-in rules from stored results."><Findings a={a} items={a.rules} /></Panel>}
      <Panel title={a.rules ? "Written by the local model" : "Findings"} note={a.rules ? `${a.source}. Its numbers were checked. Its reasoning was not, and small models often get comparisons wrong.` : a.source}><p>{a.summary}</p>{a.error && <p className="bad-text" role="alert">{a.error}</p>}<Findings a={a} items={a.findings} />{a.findings.length === 0 && <p>No claim from the model could be verified. The rule-based findings below still apply.</p>}</Panel>

      {a.rejected.length > 0 && <Panel title="Withheld claims" note="Written by the model but not supported by the values it cited."><Table head={["Claim", "Why it was withheld"]} rows={a.rejected.map((x: Dict) => [x.claim, x.reason])} /></Panel>}</>}</div></div>;
}
const Findings = ({ a, items }: { a: Dict; items: Dict[] }) => <ul className="findings">{items.map((f, i) => <li key={i}><p>{f.claim}</p><div>{f.evidence.map((k: string) => <span key={k}><code>{k}</code> {a.facts[k]}</span>)}</div></li>)}</ul>;
export function Settings() {
  const theme = useTheme(), { tick, jobs, fail } = useApp(), saved = jobs.find((j) => j.kind === "backup" && j.status === "done")?.result, [s] = useLoad<Dict>(() => api("/system"), [tick]), [o] = useLoad<Dict>(() => api("/analyst"), []);
  if (!s) return <p className="note" role="status">Checking installed components.</p>;
  return <><Panel title="Appearance"><Tabs label="Theme" value={theme} onChange={(t) => { saveTheme(t as Theme).catch(fail); }} options={[["system", "Same as Windows"], ["light", "Light"], ["dark", "Dark"]]} /></Panel>
    <Panel title="This computer"><div className="stats"><Stat label="Processor threads" value={s.cpu_count} /><Stat label="Memory" value={`${s.memory_gb} GB`} sub={`LATTICE uses ${num(s.process_memory_mb)} MB`} /><Stat label="PINN device" value={s.device === "cuda" ? "GPU" : "Processor"} /><Stat label="Free disk" value={`${num(s.free_disk_gb)} GB`} /></div>
    <dl className="kv"><div><dt>LATTICE / solver</dt><dd>{s.version} / {s.solver_version}</dd></div><div><dt>Python</dt><dd>{s.python}</dd></div><div><dt>Results folder</dt><dd><code>{s.storage}</code></dd></div></dl>{window.lattice && <Button onClick={() => window.lattice!.reveal(s.storage)}>Show results folder</Button>}</Panel>
    <Panel title="Backup" note="One zip file with every record, stored original and model. Restore it into a new folder with: python -m lattice restore." actions={<Button onClick={() => api("/backup", {})}>Back up now</Button>}><JobBar kinds={["backup"]} />{saved ? <p className="note">Last backup: <code>{saved.path}</code>, {num(saved.bytes / 1e6)} MB, {saved.records} records.</p> : <p className="note">The backup is written to the results folder. Copy it to another disk to protect against losing this computer.</p>}</Panel>
    <Panel title="Components"><Table head={["Component", "Status", "Used for"]} rows={[...s.dependencies.map((d: Dict) => [d.name, d.available ? `Available ${d.detail ?? ""}` : "Not installed", d.used_for]), ["Ollama", o ? (o.available ? `Running, ${o.models.length} models` : "Not running") : "Checking", "analyst wording (optional)"]]} /></Panel></>;
}
