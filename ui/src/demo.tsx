import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api, appApi, axis, Button, disp, download, LABEL, num, Origin, Panel, pct, raw, secs, Select, show, Slider, Stat, Table, Tabs, unitOf, useApp, useLoad, useRecord, useRecords, type Design, type Dict, type Geometry, type Job, type Rec } from "./lib";
import { Bars, C, Lines, Scatter, type Pick } from "./charts";
import { Curve, FAMILY, OUT, overlayOf } from "./pages";
import { Viewer } from "./viewer";

const STEPS: [string, string, (d: Kit) => ReactNode, string][] = [
  ["design", "Design", (d) => <DesignStep d={d} />, "Solve this panel"], ["simulate", "Simulate", (d) => <SimulateStep d={d} />, "See the training data"], ["learn", "Learn", (d) => <LearnStep d={d} />, "Test the predictions"],
  ["validate", "Validate", (d) => <ValidateStep d={d} />, "Search for better designs"], ["optimize", "Optimize", (d) => <OptimizeStep d={d} />, "Export the chosen design"], ["export", "Export", (d) => <ExportStep d={d} />, ""],
];
const SLOT = [C.teal, C.brass, C.indigo], LETTER = ["A", "B", "C"];

type Work = { design: Design; sim: Rec | null; opt: string; picks: string[]; report: string | null };
type Kit = Work & { study: Dict; ids: Dict; config: Dict; set(p: Partial<Work>): void };
let kept: Work | null = null; // survives a visit to the full application

type Limit = { k: string; max: boolean; v: number };
const limitsOf = (c: Dict): Limit[] => ([["deflection", true, c.max_deflection], ["strength_index", true, c.max_strength_index], ["frequency", false, c.min_frequency], ["buckling_load", false, c.min_buckling_load]] as [string, boolean, number | null][]).filter((x) => x[2] !== null).map(([k, max, v]) => ({ k, max, v: v! }));
const used = (l: Limit, v: number) => (l.max ? v / l.v : l.v / v);
const kilo = (v: number) => `${v.toFixed(2)} kg`, change = (v: number) => (Math.abs(v) < 0.005 ? "same as the start" : `${pct(Math.abs(v), 0)} ${v > 0 ? "heavier" : "lighter"} than the start`);
const bound = (l: Limit) => `${l.max ? "at most" : "at least"} ${show(l.k, l.v, 3)}`;

/** Starts a background calculation and hands back its record once it is done. */
function useJob(): [(p: Promise<Job>) => Promise<void>, Job | undefined] {
  const { jobs } = useApp(), [id, setId] = useState<string | null>(null);
  return [async (p) => setId((await p).id), jobs.find((j) => j.id === id)];
}
const busy = (j?: Job) => !!j && ["queued", "running"].includes(j.status);
function Progress({ job }: { job?: Job }) {
  const { fail } = useApp();
  if (!job) return null;
  if (job.status === "failed") return <p className="bad-text" role="alert">{job.title} failed. {job.error}</p>;
  if (!busy(job)) return null;
  return <div className="run" role="status"><span>{job.status === "queued" ? "Waiting for the current calculation" : job.note || job.title}</span><progress max={job.total || 1} value={job.done} />
    <button className="btn quiet" onClick={() => api(`/jobs/${job.id}/cancel`, {}).catch(fail)}>Cancel</button></div>;
}

const Story = ({ n, title, children }: { n: number; title: string; children: ReactNode }) => <aside className="story"><span className="count">{`0${n}`}</span><h1>{title}</h1>{children}</aside>;
const Why = ({ children }: { children: ReactNode }) => <p className="why"><b>Why it matters</b>{children}</p>;

/** How much of each limit a design uses: under 100% passes, whatever the unit. */
function Usage({ limits, out }: { limits: Limit[]; out: Dict<number> }) {
  return <div className="usage">{limits.map((l) => { const u = used(l, out[l.k]), ok = u <= 1; return <div key={l.k}>
    <span>{LABEL[l.k]}<small>{bound(l)}</small></span><div className="track" title={`${(100 * u).toFixed(0)}% of the limit used`}><i className={ok ? "" : "over"} style={{ width: `${Math.min(100, u / 1.6 * 100)}%` }} /><em /></div>
    <b className={ok ? "" : "bad-text"}>{show(l.k, out[l.k], 3)}<small>{ok ? "holds" : "fails"}</small></b></div>; })}
    <p className="note">The dark line marks the limit. A shorter bar leaves more margin.</p></div>;
}

/* ================================================================ shell */
export function Demo({ step }: { step: string }) {
  const { tick, jobs, go, fail } = useApp(), [study, setStudy] = useState<Dict | null>(null), [work, setWork] = useState<Work | null>(kept), ask = useRef<HTMLDialogElement>(null), body = useRef<HTMLDivElement>(null);
  const fitting = jobs.some((j) => j.kind === "fit" && busy(j)), i = Math.max(0, STEPS.findIndex((s) => s[0] === step));
  useEffect(() => { appApi("/demo").then((s) => { setStudy(s); setWork((w) => w ?? { design: s.problem.design, sim: null, opt: s.ids.optimization, picks: s.problem.picks, report: null }); }).catch(fail); }, [tick, fitting, fail]);
  useEffect(() => { kept = work; }, [work]);
  useEffect(() => { body.current?.scrollTo(0, 0); }, [i]); // braces matter: scrollTo returns a promise, which React would take for a clean-up function
  if (!study || !work) return <div className="wait"><p role="status">Preparing the demo workspace.</p></div>;
  const d: Kit = { ...work, study, ids: study.ids, config: study.problem.config, set: (p) => setWork((w) => ({ ...w!, ...p })) };
  return <div className="demo"><header className="bar"><div className="brand"><svg viewBox="0 0 32 32" aria-hidden="true"><path d="M3 3h26v26H3zM3 16h26M16 3v26M3 3l26 26M29 3L3 29" /></svg><b>LATTICE</b><span className="mode">Demo</span></div>
    <ol className="steps">{STEPS.map(([id, name], k) => <li key={id} className={k < i ? "past" : ""}><a href={"#demo/" + id} aria-current={k === i ? "step" : undefined}><i>{`0${k + 1}`}</i>{name}</a></li>)}</ol>
    <div className="tools"><button onClick={() => ask.current!.showModal()}>Reset</button><a href="#mine">Leave demo</a></div></header>
    <div className="stage" ref={body}><div className="step" key={i}>{STEPS[i][2](d)}</div></div>
    <footer className="next">{i > 0 ? <a className="btn" href={"#demo/" + STEPS[i - 1][0]}>Back to {STEPS[i - 1][1].toLowerCase()}</a> : <span />}<span className="note">Everything here is stored in the demo workspace, apart from your projects.</span>
      {i < 5 ? <a className="btn primary big" href={"#demo/" + STEPS[i + 1][0]}>{STEPS[i][3]}</a> : <a className="btn primary big" href="#explore/overview">Explore the full application</a>}</footer>
    <dialog ref={ask}><h2>Reset the demo?</h2><p>This removes your changes and new results in the demo workspace and restores the original study. Files you exported and your own projects are kept.</p>
      <div className="actions"><Button kind="primary" onClick={async () => { await appApi("/demo/reset", {}); kept = null; go("demo/design"); location.reload(); }}>Reset demo</Button><button className="btn" onClick={() => ask.current!.close()}>Keep my changes</button></div></dialog></div>;
}

/* ================================================================ 01 design */
function DesignStep({ d }: { d: Kit }) {
  const { materials, meta } = useApp(), g = d.design.geometry, start: Design = d.study.problem.design, [forces, setForces] = useState(true), m = materials.find((x) => x.id === d.design.material_id)!;
  const [info, error] = useLoad<Dict>(() => api("/geometry", { geometry: g, material_id: d.design.material_id }), [JSON.stringify(g)]);
  const set = (p: Partial<Geometry>) => d.set({ design: { ...d.design, geometry: { ...g, ...p } } }), B = meta.default_bounds, q = d.design.load.pressure, area = g.length * g.width, same = JSON.stringify(g) === JSON.stringify(start.geometry);
  return <><Story n={1} title="A panel that must be light and stiff">
    <p>This carbon-fibre lattice carries laboratory equipment: {num(q / 1e3)} kPa spread evenly, about {Math.round(q * area / 9.81)} kg in total, on four supported edges.</p>
    <Why>Struts only pay for their weight where they carry load. How many to use, how wide and how deep is the design problem. Change them and watch the mass.</Why>
    <div className="knobs"><Slider label="Cells along length" value={g.nx} min={B.nx[0]} max={B.nx[1]} step={1} onChange={(v) => set({ nx: v })} text={String(g.nx)} /><Slider label="Cells along width" value={g.ny} min={B.ny[0]} max={B.ny[1]} step={1} onChange={(v) => set({ ny: v })} text={String(g.ny)} />
      <Slider label="Strut width" value={g.strut_width * 1e3} min={B.strut_width[0] * 1e3} max={B.strut_width[1] * 1e3} step={0.25} onChange={(v) => set({ strut_width: v / 1e3 })} text={`${num(g.strut_width * 1e3)} mm`} /><Slider label="Depth" value={g.depth * 1e3} min={B.depth[0] * 1e3} max={d.config.bounds.depth[1] * 1e3} step={0.25} onChange={(v) => set({ depth: v / 1e3 })} text={`${num(g.depth * 1e3)} mm`} /></div>
    <div className="big-number"><strong>{info && !error ? kilo(info.properties.mass_kg) : "n/a"}</strong><span>panel mass, joints counted once</span></div>
    {!same && <button className="btn quiet" onClick={() => d.set({ design: start })}>Back to the starting design</button>}{error && <p className="bad-text" role="alert">This lattice cannot be built. {error}</p>}</Story>
    <div className="show"><section className="panel view"><Viewer geometry={g} height="clamp(300px, 54vh, 560px)" laminate support={forces ? d.design.load.support : undefined} />
      <label className="check layer"><input type="checkbox" checked={forces} onChange={(e) => setForces(e.target.checked)} />Show load and supports</label></section>
      <div className="three"><Panel title="Requirements"><dl className="kv"><div><dt>Panel size</dt><dd>{num(g.length * 1e3)} x {num(g.width * 1e3)} mm</dd></div>{limitsOf(d.config).map((l) => <div key={l.k}><dt>{LABEL[l.k]}</dt><dd>{bound(l)}</dd></div>)}<div><dt>Depth available</dt><dd>{num(d.config.bounds.depth[1] * 1e3)} mm</dd></div></dl><p className="note">{d.study.problem.basis}</p></Panel>
        <Panel title="Material"><Plies layup={m.layup} /><p className="mat">{m.name}</p><p className="note">E1 {num(m.ply.E1 / 1e9)} GPa, E2 {num(m.ply.E2 / 1e9)} GPa, {m.density} kg/m³. Fails when the first ply does (Tsai-Hill).</p><details><summary>Source and assumptions</summary><p className="note">{m.source}.</p>{m.assumptions.map((a: string) => <p className="note" key={a}>Assumption: {a}.</p>)}</details></Panel>
        <Panel title="Load and supports"><dl className="kv"><div><dt>Load</dt><dd>{num(q / 1e3)} kPa, downward, constant</dd></div><div><dt>Edges</dt><dd>simply supported</dd></div><div><dt>Held</dt><dd>vertical movement</dd></div><div><dt>Free</dt><dd>rotation about the edge, in-plane movement</dd></div></dl><p className="note">Buckling is a separate check: uniform compression along the length.</p></Panel></div></div></>;
}
function Plies({ layup }: { layup: number[] }) {
  const h = 13, col = (a: number) => (a === 0 ? C.teal : a > 0 ? C.brass : C.indigo);
  return <svg className="plies" viewBox={`0 0 240 ${layup.length * h + 2}`} role="img" aria-label={`Fibre directions through the depth: ${layup.join(", ")} degrees`}>{layup.map((a, i) => <g key={i} transform={`translate(0 ${(layup.length - 1 - i) * h})`}>
    <clipPath id={`ply${i}`}><rect x={0} y={1} width={196} height={h - 2} rx={1.5} /></clipPath><rect x={0} y={1} width={196} height={h - 2} rx={1.5} fill={col(a)} opacity={0.22} />
    <g clipPath={`url(#ply${i})`} stroke={col(a)} strokeWidth={1.2}>{a === 0 ? [3.5, 6.5, 9.5].map((y) => <path key={y} d={`M0 ${y}H196`} />) : Array.from({ length: 40 }, (_, k) => <path key={k} d={a > 0 ? `M${k * 6 - 20} ${h}l${h} ${-h}` : `M${k * 6 - 20} 0l${h} ${h}`} />)}</g>
    <text x={204} y={10.5}>{a > 0 ? "+" : ""}{a}°</text></g>)}</svg>;
}

/* ================================================================ 02 simulate */
function useSolve(d: Kit): [boolean, () => void] {
  const { project, fail, tick } = useApp(), [busy, setBusy] = useState(false), key = JSON.stringify(d.design); void tick;
  const run = () => { setBusy(true); api<Rec>("/simulate", { design: d.design, project: project?.id }).then((r) => d.set({ sim: r })).catch(fail).finally(() => setBusy(false)); };
  useEffect(() => { if (JSON.stringify(d.sim?.summary.design) !== key) run(); }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  return [busy, run];
}
function SimulateStep({ d }: { d: Kit }) {
  const [busy, solve] = useSolve(d), [view, setView] = useState("deflection"), [stamp, setStamp] = useState(0), b = d.sim?.body, limits = limitsOf(d.config), ver = useRecord(d.ids.verification);
  const overlay = useMemo(() => { const o = overlayOf(b, view); return o && { ...o }; }, [d.sim?.id, view, stamp]); // eslint-disable-line react-hooks/exhaustive-deps
  const bad = b ? limits.filter((l) => used(l, b.outputs[l.k]) > 1) : [], w = b?.outputs.deflection, moving = view.startsWith("mode") || view === "buckling";
  return <><Story n={2} title={!b ? "Solving the panel" : bad.length ? "This design does not hold" : "This design meets every limit"}>
    {b && <p>{bad.length ? <>{bad.map((l) => `${LABEL[l.k]} is ${show(l.k, b.outputs[l.k], 3)}, but must be ${bound(l)}.`).join(" ")} Making it deeper or adding struts would fix that, at the price of mass.</> : <>It weighs {kilo(b.outputs.mass)}. The question for the rest of the demo is whether a lighter panel can do the same job.</>}</p>}
    <p>Every strut is a beam element that can stretch, bend, shear and twist. The solver returns movement, strength, vibration and buckling.</p>
    <Why>This solver is the reference. Everything LATTICE predicts later is measured against it.</Why>
    <Button onClick={() => { solve(); setStamp(stamp + 1); }} disabled={busy}>Solve again</Button>
    {b && <><p><Origin rec={d.sim} seconds={b.diagnostics.duration_s} /></p><dl className="kv small"><div><dt>Unknowns solved</dt><dd>{b.diagnostics.dofs}</dd></div><div><dt>Load balance error</dt><dd>{num(b.diagnostics.equilibrium_error, 1)}</dd></div>{b.plate && <div><dt>Deflection against plate theory</dt><dd>{num(w / b.plate.deflection)} x</dd></div>}{ver && <div><dt>Solver benchmarks passed</dt><dd>{ver.summary.passed} of {ver.summary.total}</dd></div>}</dl>
      <p className="note">These are numerical checks against theory and other models. No panel has been built or tested.</p></>}</Story>
    <div className="show"><section className="panel view"><div className="viewbar"><Tabs label="Result shown" value={view} onChange={setView} options={[["deflection", "Deflection"], ["strength", "Strength"], ["mode0", "Vibration"], ["buckling", "Buckling"]]} /><span className="note">{{ deflection: "Colour and shape show how far each strut moves down.", strength: "Colour shows how close each strut is to first-ply failure, which is at 1.", mode0: "Lowest vibration shape, slowed down.", buckling: "Shape the panel would buckle into, slowed down." }[view]}</span></div>
      <Viewer geometry={d.sim ? b!.config.geometry : d.design.geometry} overlay={overlay} height="clamp(280px, 50vh, 540px)" laminate support={d.design.load.support} motion={view === "strength" ? undefined : moving ? "vibrate" : "grow"} /></section>
      {b && <Panel title="Against the requirements"><Usage limits={limits} out={b.outputs} /></Panel>}</div></>;
}

/* ================================================================ 03 learn */
function LearnStep({ d }: { d: Kit }) {
  const { meta, tick, project } = useApp(), ds = useRecord(d.ids.dataset), curve = useRecord(d.ids.curve), [t, setT] = useState("deflection"), [rows] = useLoad<Dict[]>(() => api(`/datasets/${d.ids.dataset}/rows`), [d.ids.dataset]);
  const [res] = useLoad<Dict>(() => api(`/datasets/${d.ids.dataset}/models`), [tick]), [startData, dataJob] = useJob(), [startFit, fitJob] = useJob(), again = useRecord(dataJob?.result?.id);
  const list: Rec[] = (res?.models ?? []).filter((m: Rec) => m.summary.targets[t]), spec = (id: string) => meta.models.find((m: Dict) => m.id === id) ?? { name: id, family: "linear" }, color = (m: Rec) => FAMILY[spec(m.summary.model).family][0];
  const bars = (s: string) => list.map((m) => ({ name: m.name, value: m.summary.targets[t][s]?.mape ?? 0, color: color(m) })).sort((a, b) => a.value - b.value), best = res?.selection[t], tree = list.filter((m) => spec(m.summary.model).family === "trees").map((m) => m.summary.targets[t].test.mape);
  const ok = rows?.filter((x) => x.status === "ok") ?? [], pt = (x: Dict) => ({ x: disp("mass", x.mass), y: disp("deflection", x.deflection), tip: <><span>{x.nx} x {x.ny} cells, {num(x.strut_width * 1e3)} mm struts, {num(x.depth * 1e3)} mm deep</span><span>{show("mass", x.mass, 3)}, {show("deflection", x.deflection, 3)}</span></> }), n = ds?.summary.splits, cfg = ds?.summary.config, fams = [...new Map(Object.values(FAMILY)).entries()];
  return <><Story n={3} title={`Learn from ${ok.length || 360} solved panels`}>
    <p>One solve takes a fraction of a second. A search needs thousands, so LATTICE solved a spread of sampled panels once and trained {res?.models.length ?? 12} models to predict the results.</p>
    <Why>Some model families suit this problem and others do not. Ranking them on panels they have never seen shows which is which.</Why>
    {best && <p><b>{best.name}</b> predicts {LABEL[t].toLowerCase()} best, with {pct(best.test_mape)} mean error{tree.length > 0 && <>. The best tree-based model reaches {pct(Math.min(...tree), 1)}</>}.</p>}
    <p className="note">The physics-informed network solves the plate equations without simulation data. Plate theory already has an exact formula here, so the network shows the method and is no more accurate.</p>
    <div className="verify"><h3>Check it yourself</h3><Button disabled={!ds || busy(dataJob)} onClick={() => startData(api("/datasets", { name: "Recalculated dataset", project: project?.id, material_id: cfg.material.id, topology: cfg.topology, pressure: cfg.pressure, samples: cfg.samples, ood_samples: cfg.ood_samples, method: cfg.method, seed: cfg.seed, bounds: cfg.bounds }))}>Solve all {ok.length} panels here</Button>
      <Progress job={dataJob} />{again && ds && <p className="note" role="status">Solved in {secs(again.summary.duration_s)}. {again.summary.version === ds.summary.version ? <>Identical to the shipped dataset, version <code>{ds.summary.version}</code>.</> : <>Version <code>{again.summary.version}</code> differs from the shipped <code>{ds.summary.version}</code>. Another processor or library version can change the last digits.</>}</p>}
      <Button disabled={!res || busy(fitJob)} onClick={() => startFit(api("/models", { dataset: d.ids.dataset, models: res!.models.map((m: Rec) => m.summary.model), pinn: d.ids.pinn, project: project?.id }))}>Train the models here</Button><Progress job={fitJob} />{fitJob?.status === "done" && <p className="note" role="status">Trained on this computer. The charts now show these results.</p>}
      <p className="note">Each takes one to three minutes. The demo does not need them.</p></div></Story>
    <div className="show"><Panel title="Which model predicts best?" note="Mean relative error against the solver. Lower is better." actions={<Select label="Output" value={t} onChange={setT} options={OUT.map((o) => [o, LABEL[o]])} />}>
      <div className="legend">{fams.map(([c, name]) => <span key={name}><i style={{ background: c }} />{name}</span>)}</div>
      <div className="two flat"><Bars log rows={bars("test")} xl="Unseen panels, inside the range" fmt={(v) => pct(v, v < 0.001 ? 3 : 2)} /><Bars log rows={bars("ood")} xl="Outside the range" fmt={(v) => pct(v, v < 0.001 ? 3 : 2)} /></div><p><Origin rec={list[0]} /></p></Panel>
      <div className="two"><Panel title="The panels behind the models"><Scatter log height={270} xl={axis("mass")} yl={axis("deflection")} series={[{ name: "Inside the design range", color: C.teal, points: ok.filter((x) => x.region === "domain").map(pt) }, { name: "Outside, kept for testing", color: C.brass, ring: true, points: ok.filter((x) => x.region === "ood").map(pt) }]} />
        {n && <p className="note">{n.train} panels train the models, {n.val} choose between them, {n.calib} set the intervals and {n.test} score them. Panels with the same cell counts never appear in two groups. {n.ood} more lie outside the range.</p>}<p><Origin rec={ds} /></p></Panel>
        <Panel title="How little data is enough?">{curve && <><Curve r={curve} name={(m) => spec(m).name} /><p className="note">Average of three random subsets per size. Starting from plate theory helps most when few panels have been solved.</p><p><Origin rec={curve} /></p></>}</Panel></div></div></>;
}

/* ================================================================ 04 validate */
function ValidateStep({ d }: { d: Kit }) {
  const { tick, meta, fail } = useApp(), [v, setV] = useState("strut_width"), [t, setT] = useState("buckling_load"), base = useMemo(() => Object.fromEntries(meta.variables.map((k: string) => [k, (d.study.problem.design.geometry as Dict)[k]])), [d.study]); // eslint-disable-line react-hooks/exhaustive-deps
  const ds = useRecord(d.ids.dataset), wide: [number, number] | undefined = ds?.summary.ood_bounds[v], [x, setX] = useState<number | null>(null), ready = d.study.fitted, int = v[0] === "n", at = x ?? base[v], fit = d.study.fit as Job | null;
  const [one] = useLoad<Dict>(() => (ready ? api("/predict", { dataset: d.ids.dataset, designs: [{ ...base, [v]: at }] }) : null), [ready, v, at, tick]), [sw, se] = useLoad<Dict>(() => (ready ? api("/sweep", { dataset: d.ids.dataset, base, variable: v }) : null), [ready, v]);
  const [res] = useLoad<Dict>(() => api(`/datasets/${d.ids.dataset}/models`), [tick]), sel = res?.selection, k = unitOf(t)[0], p = one?.predictions[0], cur = sw?.variable === v ? sw : null, o = p?.outputs[t];
  const cov = sel && OUT.filter((q) => sel[q]).map((q) => { const m = res!.models.find((r: Rec) => r.id === sel[q].record).summary.targets[q].cov90; return { q, test: m.test as number, ood: m.ood as number }; }), low = cov && [...cov].sort((a, b) => a.ood - b.ood)[0];
  const near = cur && cur.x.reduce((b: number, q: number, i: number) => (Math.abs(q - at) < Math.abs(cur.x[b] - at) ? i : b), 0), off = cur && cur.predictions[near].outputs[t] ? cur.predictions[near].outputs[t].value / cur.truth[near][t] - 1 : null;
  const word: Dict = { inside: "Inside the tested range", sparse: "Inside the range, few panels nearby", outside: "Outside the tested range" };
  return <><Story n={4} title="Find where the predictions stop holding">
    <p>Each prediction comes with a 90% interval, sized on panels the models did not train on. Move the slider past the edge of the tested range and compare the prediction with the solver.</p>
    <Tabs label="Input to vary" value={v} onChange={(q) => { setV(q); setX(null); }} options={[["strut_width", "Strut width"], ["depth", "Depth"], ["nx", "Cells"]]} />
    {wide && <Slider label={LABEL[v]} value={at * unitOf(v)[0]} min={wide[0] * unitOf(v)[0]} max={wide[1] * unitOf(v)[0]} step={int ? 1 : 0.25} onChange={(q) => setX(q / unitOf(v)[0])} text={show(v, at, 3)} />}
    {!ready && <><p role="status">{busy(fit ?? undefined) ? "Rebuilding the prediction models on this computer." : "The prediction models are not ready."}</p>{!busy(fit ?? undefined) && <Button onClick={() => appApi("/demo/start", {}).catch(fail)}>Rebuild models</Button>}</>}
    {p && <div className={"verdict " + p.domain} role="status"><b>{word[p.domain]}</b><span>{p.domain === "outside" ? "No interval has been tested here, so LATTICE strikes it through." : "The interval applies here."}</span></div>}
    {o && <div className="big-number"><strong>{show(t, o.value, 3)}</strong><span className={p.interval_valid ? "" : "struck"}>90% interval {show(t, o.lo, 3)} to {show(t, o.hi, 3)}</span></div>}
    {off !== null && <p role="status">At {show(v, cur!.x[near!], 3)}, the nearest solved point, the prediction is <b>{Math.abs(off) < 0.0005 ? "equal to the solver" : `${pct(Math.abs(off), Math.abs(off) < 0.01 ? 2 : 0)} ${off > 0 ? "above" : "below"} the solver`}</b>.</p>}
    <Why>A model gives a confident number for any input. The useful part is knowing when to ignore it.</Why>
    {fit?.result && ready && <p className="note">Models rebuilt on this computer in {secs(fit.result.seconds)}. {fit.result.largest_test_error_change < 1e-5 ? "Their test errors match the shipped ones." : `Their test errors differ from the shipped ones by up to ${pct(fit.result.largest_test_error_change, 3)}.`}</p>}</Story>
    <div className="show"><Panel title="Prediction against the solver" note={cur ? `The solver ran on this computer for all ${cur.x.length} points on the dashed line.` : "Solving the comparison points."} actions={<Select label="Output" value={t} onChange={setT} options={OUT.map((q) => [q, LABEL[q]])} />}>
      {se && <p className="bad-text" role="alert">{se}</p>}{cur && cur.predictions[0].outputs[t] ? <Lines logY height={320} x={cur.x.map((q: number) => disp(v, q))} xl={axis(v)} yl={axis(t)} shade={cur.bounds.map((q: number) => disp(v, q)) as [number, number]} shadeLabel="Tested range" mark={disp(v, at)}
        lines={[{ name: `Prediction and 90% interval (${sel?.[t].name ?? ""})`, color: C.teal, y: cur.predictions.map((q: Dict) => q.outputs[t].value * k), band: cur.predictions.map((q: Dict) => [q.outputs[t].lo === null ? null : q.outputs[t].lo * k, q.outputs[t].hi === null ? null : q.outputs[t].hi * k]) }, { name: "Solver", color: C.brass, dash: true, dots: true, y: cur.truth.map((q: Dict) => q[t] * k) }]} /> : !se && <div className="hold" style={{ height: 346 }}><p className="note" role="status">{ready ? "Solving the comparison points." : "Waiting for the prediction models."}</p></div>}</Panel>
      <div className="two"><Panel title="Do 90% intervals catch 90%?" note="Share of panels whose solver result fell inside the interval.">{cov && <Coverage rows={cov} />}{low && <p className="note">{low.ood < 0.8 ? `Outside the tested range, only ${pct(low.ood, 0)} of ${LABEL[low.q].toLowerCase()} results fell inside.` : `Outside the range the intervals still caught ${pct(low.ood, 0)} or more in this study. That is not guaranteed: in the aluminium study of this project, buckling dropped to 50%.`}</p>}<p><Origin rec={res?.models[0]} /></p></Panel>
        <Panel title="What has been checked"><Table head={["Question", "Evidence here"]} rows={[["Does the solver do its sums right?", "Numerical verification: benchmarks with known answers"], ["Do the models match the solver?", "Cross-model comparison on unseen synthetic panels"], ["Does the solver match a real panel?", <b>Not tested. No physical experiment exists.</b>]]} /></Panel></div></div></>;
}
function Coverage({ rows }: { rows: { q: string; test: number; ood: number }[] }) {
  const L = 116, W = 440, h = 30, X = (v: number) => L + v * (W - L - 14), H = rows.length * h + 34;
  return <div className="chart"><div className="legend"><span><i style={{ background: C.teal }} />Unseen panels, inside the range</span><span><i style={{ background: C.brass }} />Outside the range</span></div>
    <svg viewBox={`0 0 ${W} ${H}`} style={{ width: "100%", maxWidth: 480 }} role="img" aria-label="Coverage of nominal 90% intervals for each output">{[0, .25, .5, .75, 1].map((v) => <g className="axes" key={v}><line x1={X(v)} x2={X(v)} y1={0} y2={H - 30} /><text x={X(v)} y={H - 14} textAnchor="middle">{100 * v}%</text></g>)}
      <line x1={X(.9)} x2={X(.9)} y1={0} y2={H - 30} stroke="var(--ink)" strokeWidth={1.5} /><text x={X(.9)} y={H - 1} textAnchor="middle" className="name">90% asked for</text>
      {rows.map((r, i) => <g key={r.q} transform={`translate(0 ${i * h + 15})`}><title>{`${LABEL[r.q]}: ${pct(r.test, 0)} inside, ${pct(r.ood, 0)} outside the range`}</title><text x={L - 10} y={4} textAnchor="end" className="val">{LABEL[r.q]}</text><line x1={X(Math.min(r.test, r.ood))} x2={X(Math.max(r.test, r.ood))} y1={0} y2={0} stroke="var(--edge)" strokeWidth={2} /><circle cx={X(r.ood)} r={5.5} fill="var(--card)" stroke={C.brass} strokeWidth={2.5} /><circle cx={X(r.test)} r={5.5} fill={C.teal} /></g>)}</svg></div>;
}

/* ================================================================ 05 optimize */
function OptimizeStep({ d }: { d: Kit }) {
  const { project, fail } = useApp(), r = useRecord(d.opt), b = r?.body, [start, job] = useJob(), [startRob, robJob] = useJob(), last = b?.history.length ?? 0, [gen, setGen] = useState<number | null>(null), [play, setPlay] = useState(false);
  const limits = limitsOf(d.config), first: Design = d.study.problem.design, [begin] = useLoad<Rec>(() => api(`/records/${d.ids.simulation}`), []), robs = useRecords("robustness"), robOf = (id: string) => robs?.find((x) => x.refs.optimization === d.opt && x.summary.candidate === id);
  useEffect(() => { const id = job?.status === "done" && job.result?.id; if (id && id !== d.opt) api<Rec>(`/records/${id}`).then((x) => { d.set({ opt: id, picks: defaults(x.body!) }); setGen(null); }).catch(fail); }, [job?.status]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (!play) return; const t = setInterval(() => setGen((g) => { const n = (g ?? 0) + 1; if (n >= last) { setPlay(false); return null; } return n; }), 110); return () => clearInterval(t); }, [play, last]);
  if (!b || !begin) return <><Story n={5} title="Trade mass against stiffness"><p role="status">Loading the search results.</p></Story><div className="show" /></>;
  const [o1, o2] = b.config.objectives, pt = (x: Dict) => ({ x: disp(o1, x.outputs[o1]), y: disp(o2, x.outputs[o2]), id: x.id, tip: <><span>{x.design.nx} x {x.design.ny} cells, {num(x.design.strut_width * 1e3)} mm struts, {num(x.design.depth * 1e3)} mm deep</span><span>{show(o1, x.outputs[o1], 3)}, {show(o2, x.outputs[o2], 3)}</span></> });
  const pf: Dict[] = b.candidates.filter((x: Dict) => x.pareto), chosen = d.picks.map((id) => b.candidates.find((x: Dict) => x.id === id)).filter(Boolean) as Dict[], picks: Pick[] = chosen.map((x, i) => ({ id: x.id, label: LETTER[i], color: SLOT[i] }));
  const out = begin.body!.outputs, base = { x: disp(o1, out[o1]), y: disp(o2, out[o2]), tip: <span>{show(o1, out[o1], 3)}, {show(o2, out[o2], 3)}</span> }, all = [...pf.map(pt), ...b.baseline_front.map(pt), base], fence = [0, 1].map((i) => { const q = all.map((p) => (i ? p.y : p.x)), m = Math.max(...q) - Math.min(...q); return [Math.min(...q) - .15 * m, Math.max(...q) + .3 * m]; });
  const past = gen !== null && b.history[gen - 1] ? b.history[gen - 1].front.map(([x, y]: number[]) => ({ x: disp(o1, x), y: disp(o2, y) })).filter((p: Dict) => p.x >= fence[0][0] && p.x <= fence[0][1] && p.y >= fence[1][0] && p.y <= fence[1][1]) : null;
  const toggle = (id: string) => d.set({ picks: d.picks.includes(id) ? (d.picks.length > 1 ? d.picks.filter((x) => x !== id) : d.picks) : [...d.picks.slice(0, 2), id], report: null });
  const cols = [{ key: "start", name: "Starting design", design: first.geometry as Dict, outputs: out as Dict<number>, color: C.grey, label: "0" }, ...chosen.map((x, i) => ({ key: x.id, name: `Candidate ${x.id}`, design: x.design, outputs: x.outputs as Dict<number>, color: SLOT[i], label: LETTER[i] }))];
  return <><Story n={5} title="Trade mass against stiffness">
    <p>A genetic search bred {b.history.length} generations of designs, judging each with the learned models. It then solved the {b.candidates.length} best again with the solver. {b.rejected_by_frame === 0 ? "All of them held every limit." : `${b.rejected_by_frame} broke a limit there and were rejected.`}</p>
    <Why>There is no single best panel. Each point on the front is the lightest design found for its stiffness, and choosing one is an engineering decision.</Why>
    <p>Select up to three points to compare. <b>A</b> is the design you export.</p>
    <div className="play"><Button onClick={() => { setGen(1); setPlay(true); }} disabled={play}>Replay the search</Button><Slider label="Generation" value={gen ?? last} min={1} max={last} step={1} onChange={(v) => { setPlay(false); setGen(v >= last ? null : v); }} text={gen === null ? "final, solved again" : String(gen)} /></div>
    <div className="verify"><h3>Check it yourself</h3><Button disabled={!d.study.fitted || busy(job)} onClick={() => start(api("/optimize", { dataset: d.ids.dataset, project: project?.id, config: d.config }))}>Run this search here</Button><Progress job={job} />
      {d.opt !== d.ids.optimization && <button className="btn quiet" onClick={() => d.set({ opt: d.ids.optimization, picks: d.study.problem.picks, report: null })}>Show the shipped search</button>}<p className="note">Same settings and random seed, {b.evaluations.surrogate} predictions and about {b.evaluations.frame + b.config.baseline_samples} solver runs. This took {secs(b.search_seconds + b.verify_seconds)} {r!.summary.precomputed ? "on the laptop that made the demo" : "here"}.</p></div></Story>
    <div className="show"><Panel title="Every point is a panel" note={gen === null ? "Solver results. Points in the red area bend too much." : `Generation ${gen}: predicted values, before the solver check.`} actions={<Button onClick={() => download(`/optimize/${d.opt}/candidates.csv`, `${d.opt}.csv`)}>Candidates CSV</Button>}>
      <Scatter height={350} xl={axis(o1)} yl={axis(o2)} onPick={toggle} picks={gen === null ? picks : []} extent={all} limit={{ y: disp("deflection", d.config.max_deflection), label: `Limit ${show("deflection", d.config.max_deflection, 3)}` }}
        series={[past ? { name: `Best predicted designs in generation ${gen}`, color: C.teal, points: past } : { name: "Best designs found, solved again", color: "#4a9aa2", points: pf.map(pt) }, { name: `Best of ${b.config.baseline_samples} random designs`, color: C.brass, ring: true, points: b.baseline_front.map((x: Dict) => ({ ...pt(x), id: undefined })) }, { name: "Starting design", color: "var(--ink)", points: [base] }]} />
      <p><Origin rec={r} seconds={b.search_seconds + b.verify_seconds} /> <span className="note">{b.statement}</span></p></Panel>
      <Panel title="Compare the candidates" note="Bars show how much of each limit a design uses. The dark line is 100%."><div className="compare" style={{ gridTemplateColumns: `108px repeat(${cols.length}, minmax(0, 1fr))` }}>
        <span />{cols.map((c) => <div className="head" key={c.key}><Viewer bare laminate height={132} geometry={{ topology: b.topology, ...c.design } as Geometry} /><b><i style={{ background: c.color }}>{c.label === "0" ? "\u00a0" : c.label}</i>{c.name}</b></div>)}
        <span>Mass</span>{cols.map((c) => <div key={c.key}><strong>{kilo(c.outputs.mass)}</strong>{c.key !== "start" && <small>{change(c.outputs.mass / out.mass - 1)}</small>}</div>)}
        <span>Cells</span>{cols.map((c) => <div key={c.key}>{c.design.nx} x {c.design.ny}</div>)}<span>Strut section</span>{cols.map((c) => <div key={c.key}>{num(c.design.strut_width * 1e3)} x {num(c.design.depth * 1e3)} mm</div>)}
        {limits.flatMap((l) => [<span key={l.k}>{LABEL[l.k]}<small>{bound(l)}</small></span>, ...cols.map((c) => { const u = used(l, c.outputs[l.k]); return <div key={l.k + c.key}><span className={u > 1 ? "bad-text" : ""}>{show(l.k, c.outputs[l.k], 3)}{u > 1 && ", fails"}</span><div className="track"><i className={u > 1 ? "over" : ""} style={{ width: `${Math.min(100, u / 1.6 * 100)}%` }} /><em /></div></div>; })])}
        <span>Varied copies that hold</span>{cols.map((c) => { const q = robOf(c.key); return <div key={c.key}>{c.key === "start" ? <small>fails as designed</small> : q ? <><strong>{pct(q.summary.feasible_fraction, 0)}</strong><small>{pct(q.summary.ci95[0], 0)} to {pct(q.summary.ci95[1], 0)}</small></> : <button className="btn" disabled={busy(robJob)} onClick={() => startRob(api(`/optimize/${d.opt}/robustness`, { candidate: c.key, project: project?.id })).catch(fail)}>Test</button>}</div>; })}
        <span />{cols.map((c, i) => <div key={c.key}>{i > 1 && <button className="btn" onClick={() => d.set({ picks: [c.key, ...d.picks.filter((x) => x !== c.key)], report: null })}>Export this one</button>}{i === 1 && <small>Selected for export</small>}</div>)}</div>
        <Progress job={robJob} />
        <p className="note">Varied copies: each design is solved 60 times with stiffness, load and strut size scattered by assumed amounts (5%, 10% and 0.1 mm). The lightest design is rarely the safest choice.</p></Panel></div></>;
}
/** A: the lightest candidate using at most 85% of every limit. B: the lightest of all. C: a stiffer one. */
const defaults = (b: Dict) => { const f: Dict[] = b.candidates.filter((c: Dict) => c.pareto), L = limitsOf(b.config), room = f.find((c) => L.every((l) => used(l, c.outputs[l.k]) <= 0.85)); return [...new Set([room?.id, f[0]?.id, f[Math.floor(f.length / 2)]?.id])].filter(Boolean) as string[]; };

/* ================================================================ 06 export */
function ExportStep({ d }: { d: Kit }) {
  const { project } = useApp(), robs = useRecords("robustness"), r = useRecord(d.opt), b = r?.body, a = b?.candidates.find((c: Dict) => c.id === d.picks[0]), [start, job] = useJob(), [files, setFiles] = useState<Dict[]>([]), [saved, setSaved] = useState<string | null>(null), [begin] = useLoad<Rec>(() => api(`/records/${d.ids.simulation}`), []);
  const geometry = a && ({ topology: b!.topology, ...a.design } as Geometry), id = d.report, [html] = useLoad<string>(() => (id ? raw(`/reports/${id}/html`).then((x) => x.text()) : null), [id]);
  useEffect(() => { if (job?.status === "done" && job.result?.id) d.set({ report: job.result.id }); }, [job?.status]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!a || !geometry || !begin) return <><Story n={6} title="Take the design with you"><p role="status">Loading the selected design.</p></Story><div className="show" /></>;
  const m0 = begin.body!.outputs, rel = a.outputs.mass / m0.mass - 1, tested = robs?.find((x) => x.refs.optimization === d.opt && x.summary.candidate === a.id), rob = tested ? { robustness: tested.id } : {};
  const file = async (format: string) => { const f = await api("/geometry/export", { geometry, material_id: b!.material.id, format }); setFiles((x) => [...x.filter((y) => y.format !== format), { ...f, format }]); };
  return <><Story n={6} title="Take the design with you">
    <p>Candidate {a.id} weighs {kilo(a.outputs.mass)}, {change(rel)}, and bends {show("deflection", a.outputs.deflection, 3)} instead of {show("deflection", m0.deflection, 3)}.</p>
    <Why>A result is only useful if someone else can check it. The report lists every setting, limit, source and identifier behind this design.</Why>
    <Button kind="primary wide" disabled={busy(job)} onClick={() => start(api("/reports", { title: `${d.study.problem.name}: design summary`, project: project?.id, candidates: d.picks, records: { project: d.ids.project, simulation: d.ids.simulation, verification: d.ids.verification, dataset: d.ids.dataset, pinn: d.ids.pinn, optimization: d.opt, ...rob } }))}>{id ? "Build the report again" : "Build the engineering report"}</Button><Progress job={job} />
    <h3>Geometry for CAD and manufacture</h3><div className="actions">{["step", "stl", "json"].map((f) => <Button key={f} onClick={() => file(f)}>{f.toUpperCase()}</Button>)}</div>
    {files.map((f) => <div className="result" key={f.format}><p><b>{f.format.toUpperCase()} {f.check.passed ? "saved and read back" : "failed its check"}</b>{f.check.volume_error !== undefined && `, volume within ${(100 * Math.abs(f.check.volume_error)).toExponential(0)}%`}</p>{window.lattice ? <Button kind="quiet" onClick={() => window.lattice!.reveal(f.path)}>Show in folder</Button> : <code>{f.path}</code>}</div>)}
    <h3>Continue with your own work</h3><Button disabled={!!saved} onClick={async () => { const p = await appApi<Rec>("/projects", { name: `${d.study.problem.name} ${a.id}`, description: `Candidate ${a.id} from the demo study.`, design: { geometry, material_id: b!.material.id, load: { pressure: b!.pressure, support: "simply_supported" } } }); setSaved(p.name); }}>Copy to my workspace</Button>
    {saved && <p className="note" role="status">Added as a new project, "{saved}". <a href="#mine">Open my workspace</a></p>}</Story>
    <div className="show">{id && html ? <Panel title="Engineering report" note={<code>{id}</code>} actions={<>{window.lattice && <Button kind="primary" onClick={() => window.lattice!.savePdf(id)}>Save PDF</Button>}<Button onClick={() => download(`/reports/${id}/html`, `${id}.html`)}>HTML</Button><Button onClick={() => download(`/reports/${id}/md`, `${id}.md`)}>Markdown</Button></>}><iframe className="report" sandbox="" title="Report preview" srcDoc={html} /></Panel>
      : <section className="panel view"><Viewer geometry={geometry} height={400} laminate support="simply_supported" /></section>}
      <div className="two"><Panel title={`Candidate ${a.id}`}><div className="stats"><Stat label="Mass" value={kilo(a.outputs.mass)} sub={change(rel)} /><Stat label="Cells" value={`${a.design.nx} x ${a.design.ny}`} /><Stat label="Strut section" value={`${num(a.design.strut_width * 1e3)} x ${num(a.design.depth * 1e3)} mm`} /></div><Usage limits={limitsOf(d.config)} out={a.outputs} /></Panel>
        <Panel title="What this result means"><ul className="plain"><li>The solver predicts that this panel meets all stated limits for perfect joints, perfect geometry and small movements.</li><li>It is the best trade-off this search found. A lighter panel may exist.</li><li>Joint stresses, delamination, impact, fatigue and manufacturing defects are not in the model.</li><li>The starting design was a first guess, so the change in mass describes this example only.</li><li>No panel has been built. Do not use this result to approve a structure.</li></ul></Panel></div></div></>;
}
