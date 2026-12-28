import { useEffect, useState } from "react";
import { C, Curves, Scatter, type Curve } from "./charts";
import { Credibility } from "./studio";
import { api, Button, download, Empty, JobBar, Num, num, Panel, pct, Picker, raw, Select, Stat, Table, Tabs, useApp, useCurrent, useLoad, useRecords, Warn, when, type Dict, type Rec } from "./lib";

const KIND: Dict<string> = { SYNTHETIC_DEMO: "Synthetic, calculated by LATTICE", PUBLIC_EXPERIMENTAL: "Published measurements", USER_EXPERIMENTAL: "Your measurements" };
const WHERE: Dict<[string, string]> = { inside: ["", "Inside the model's domain"], near: ["sparse", "Near the boundary of the model's domain"], outside: ["outside", "Outside the model's domain"] };
/** Says where numbers come from. Synthetic and measured data never share a label. */
export const Evidence = ({ kind }: { kind: string }) => <span className={"origin " + (kind === "SYNTHETIC_DEMO" ? "pre" : "live")} title={kind}>{KIND[kind] ?? kind}</span>;
const signed = (v: number | null | undefined, d = 1) => (v === null || v === undefined ? "n/a" : `${v > 0 ? "+" : ""}${(100 * v).toFixed(d)}%`);
/** Display units of one series: force tests in N and mm, pressure tests in kPa and mm. */
const unitsOf = (y: string) => y === "force" ? { y: 1, yu: "N", k: 1e-3, ku: "N/mm", yl: "Load (N)" } : { y: 1e-3, yu: "kPa", k: 1e-6, ku: "kPa/mm", yl: "Pressure (kPa)" };

export function ValidationLab() {
  const { go, pick, project, refresh, tick } = useApp(), x = useCurrent("experiment"), list = useRecords("experiment"), [view, setView] = useState("compare"), [importing, setImporting] = useState(false);
  const [curves] = useLoad<Dict>(() => (x ? api(`/experiments/${x.id}/curves`) : null), [x?.id]);
  const open = async () => { const r = await api<Rec>("/experiments/example", {}); pick("experiment", r.id); refresh(); };
  void tick;
  if (importing) return <Import close={() => setImporting(false)} done={(id) => { setImporting(false); pick("experiment", id); refresh(); setView("data"); }} />;
  if (list && !list.length) return <Panel><div className="empty"><h3>Compare LATTICE with specimens that were really tested</h3>
    <p>39 published bending tests on 3D-printed PLA are included: solid bars, which set the material stiffness, and lattice beams, which test the prediction. Import your own tests in the same way.</p>
    <div className="choices center"><Button kind="primary big" onClick={open}>Open the published beam tests</Button><button className="btn big" onClick={() => setImporting(true)}>Import your own tests</button></div>
    <p className="note">Tapia, Universidad de Talca, 2026, CC BY 4.0. The files are part of LATTICE, so nothing is downloaded or sent.</p></div></Panel>;
  if (!x || curves?.id !== x.id) return <p className="note" role="status">Reading measurements.</p>;
  return <><div className="labbar"><Tabs label="View" value={view} onChange={setView} options={[["compare", "Compare with a model"], ["data", "Measured data"], ["history", "Saved comparisons"], ["credibility", "Credibility"]]} />
    <div className="actions"><Picker kind="experiment" label="Data set" /><button className="btn" onClick={() => setImporting(true)}>Import tests</button>{!list?.some((r) => r.summary.example) && <Button onClick={open}>Open published tests</Button>}</div></div>
    {view === "compare" ? <Compare key={x.id} x={x} curves={curves.curves} project={project} go={go} /> : view === "credibility" ? <Credibility /> : view === "data" ? <Data key={x.id} x={x} curves={curves.curves} /> : <History open={(id) => { pick("validation", id); setView("compare"); }} />}</>;
}

/* ---------------------------------------------------------------- comparison */
function Compare({ x, curves, project, go }: { x: Rec; curves: Dict[]; project: Rec | null; go(p: string): void }) {
  const { materials, pick, refresh, jobs } = useApp(), series: Dict[] = x.body!.series, r = useCurrent("validation"), mine = r?.refs.experiment === x.id ? r : null;
  const bars = series.filter((s) => s.model === "solid_bar"), first = series.find((s) => s.model && s.model !== "solid_bar") ?? series[0];
  const [test, setTest] = useState<string>(first.id), [off, setOff] = useState<string[]>([]), t = series.find((s) => s.id === test)!, same = series.filter((s) => s.model && s.id !== test && (s.material ?? "") === (t.material ?? ""));
  const [cal, setCal] = useState<string[]>(bars.filter((s) => s.id !== first.id).map((s) => s.id)), [mode, setMode] = useState(bars.length ? "specimens" : "value");
  const [v, setV] = useState({ modulus: 3e9, cv: 0.05, source: "", material: "" }), [c, setC] = useState({ nu: 0.35, nu_half: 0.05, tol: 5e-5, lo: 0.2, hi: 0.4, solid: true });
  const use = cal.filter((k) => same.some((s) => s.id === k)), ids: string[] = t.specimens.filter((i: string) => !off.includes(i)), iso = materials.filter((m) => m.kind === "isotropic");
  const missing = !ids.length ? "Choose at least one test specimen." : !t.model ? "" : mode === "specimens" ? (use.length ? "" : "Choose calibration specimens of the same material.") : v.material || v.source.trim() ? "" : "State where the modulus comes from.";
  const finished = jobs.find((j) => j.kind === "validation" && j.status === "done")?.result?.id;
  useEffect(() => { if (finished) pick("validation", finished); }, [finished]); // eslint-disable-line react-hooks/exhaustive-deps
  const canSolid = t.model === "lattice_beam" && t.description.geometry.topology === "cubic";
  return <div className="split"><div className="side">
    <Panel title="1. Specimens to test"><Select label="Test series" value={test} onChange={(k) => { setTest(k); setOff([]); }} options={series.map((s) => [s.id, `${s.name}${s.model ? "" : " (no model)"}`])} />
      <div className="picks">{t.specimens.map((i: string) => <label key={i}><input type="checkbox" checked={!off.includes(i)} onChange={(e) => setOff(e.target.checked ? off.filter((q) => q !== i) : [...off, i])} />{i}</label>)}</div>
      <p className="note">{t.model ? t.description.title + "." : `${t.no_model_reason ?? "The geometry has no LATTICE model"}. Measurements can be shown, but nothing can be predicted.`}</p></Panel>
    {t.model && <><Panel title="2. Material stiffness"><Tabs label="Source of the modulus" value={mode} onChange={setMode} options={[["specimens", "From specimens"], ["value", "Entered"]]} />
      {mode === "specimens" ? <div className="checks">{same.length ? same.map((s) => <label key={s.id}><input type="checkbox" checked={use.includes(s.id)} onChange={(e) => setCal(e.target.checked ? [...use, s.id] : use.filter((k) => k !== s.id))} /><span><b>{s.name}</b><small>{s.specimens.length} specimens</small></span></label>) : <p className="note">No other series uses this material.</p>}
        <p className="note">These specimens set Young's modulus. They are never counted as test results.</p></div>
        : <div className="subform"><Select label="Material" value={v.material} onChange={(m) => setV({ ...v, material: m })} options={[["", "Enter a value"], ...iso.map((m) => [m.id, m.name] as [string, string])]} />
          {!v.material && <><Num label="Young's modulus" unit="GPa" scale={1e-9} value={v.modulus} min={1e6} max={1e12} onChange={(q) => setV({ ...v, modulus: q })} /><label className="field"><span>Source of this value</span><input className="text" value={v.source} onChange={(e) => setV({ ...v, source: e.target.value })} placeholder="Data sheet, test report" /></label></>}
          <Num label="Relative standard uncertainty" unit="%" scale={100} value={v.cv} min={0} max={1} onChange={(q) => setV({ ...v, cv: q })} /></div>}</Panel>
      <Panel title="3. Analysis conditions"><div className="grid2"><Num label="Poisson's ratio" value={c.nu} min={0.01} max={0.49} onChange={(q) => setC({ ...c, nu: q })} /><Num label="Range, plus or minus" value={c.nu_half} min={0} max={0.2} onChange={(q) => setC({ ...c, nu_half: q })} />
        <Num label="Section tolerance" unit="mm" scale={1000} value={c.tol} min={0} max={0.01} onChange={(q) => setC({ ...c, tol: q })} /></div><p className="note">Range and tolerance are assumptions, not measurements. They widen the interval.</p>
        <details><summary>Fitting window</summary><div className="grid2"><Num label="From, of peak load" unit="%" scale={100} value={c.lo} min={0} max={0.8} onChange={(q) => setC({ ...c, lo: q })} /><Num label="To, of peak load" unit="%" scale={100} value={c.hi} min={0.05} max={0.9} onChange={(q) => setC({ ...c, hi: q })} /></div><p className="note">Stiffness is the slope between these loads, the same rule for every specimen.</p></details>
        <label className="check"><input type="checkbox" disabled={!canSolid} checked={c.solid && canSolid} onChange={(e) => setC({ ...c, solid: e.target.checked })} />Add a 3D solid model{canSolid ? " (about half a minute)" : " (cubic cores only)"}</label></Panel></>}
    {missing && <p className="note" role="status">{missing}</p>}
    <Button kind="primary wide stick" disabled={!!missing} onClick={() => api("/validations", { experiment: x.id, series: test, specimens: ids, project: project?.id, nu: c.nu, nu_half: c.nu_half, strut_tolerance: c.tol, window: [c.lo, c.hi], solid: c.solid && canSolid,
      calibration: !t.model ? {} : mode === "specimens" ? { series: use } : v.material ? { material_id: v.material, relative_uncertainty: v.cv } : { modulus: v.modulus, source: v.source, relative_uncertainty: v.cv } })}>Predict and compare</Button></div>
    <div className="main"><JobBar kinds={["validation"]} />{mine?.body ? <Result r={mine} go={go} refresh={refresh} /> : <Preview t={t} curves={curves} />}</div></div>;
}
function Preview({ t, curves }: { t: Dict; curves: Dict[] }) {
  const u = unitsOf(t.y);
  return <Panel title={`Measured: ${t.name}`} note="These curves are shown before any prediction is made. The model does not use them until the comparison."><Curves xl="Displacement (mm)" yl={u.yl} curves={curves.filter((c) => c.series === t.id).map((c) => ({ name: c.specimen, color: C.brass, points: c.curve.x.map((a: number, i: number) => [a * 1e3, c.curve.y[i] * u.y]) }))} legend={[{ name: "Measured", color: C.brass }]} /></Panel>;
}

function Result({ r, go, refresh }: { r: Rec; go(p: string): void; refresh(): void }) {
  const { project } = useApp(), b = r.body!, u = unitsOf(b.series.y), app = b.applicability, p = b.prediction, e = b.errors, rows: Dict[] = b.specimens ?? [], cal = b.calibration;
  const K = (v: number) => `${num(v * u.k, 4)} ${u.ku}`, Y = (v: number) => `${num(v * u.y, 4)} ${u.yu}`;
  const report = async () => { await api("/reports", { title: `Comparison: ${b.series.name}`, project: project?.id, records: { ...(project ? { project: project.id } : {}), validation: r.id } }); refresh(); go("reports"); };
  const head = <Panel title={b.series.name} note={<><Evidence kind={b.source.evidence} /> {b.source.authors ?? "Author not recorded"}{b.source.licence && `, ${b.source.licence}`}. <code>{r.id}</code></>} actions={<Button onClick={report}>Build report</Button>}>
    <p className="finding">{b.statement}</p>{p && <div className="stats"><Stat label="Measured stiffness" value={K(b.measured_summary.mean)} sub={`${b.measured_summary.n} specimens, ${K(b.measured_summary.min)} to ${K(b.measured_summary.max)}`} /><Stat label="Predicted stiffness" value={K(p.stiffness)} sub={`90% interval ${K(p.lo)} to ${K(p.hi)}`} />
      <Stat label="Error" value={signed(e.stiffness_error)} sub={e.resolved ? "larger than the uncertainty" : "within the uncertainty"} /><Stat label="Young's modulus used" value={`${num(cal.modulus / 1e9, 4)} GPa`} sub={cal.n ? `${cal.n} calibration specimens` : cal.source} /></div>}</Panel>;
  const domain = <Panel title="Does the model apply to this specimen?"><div className={"verdict " + WHERE[app.status][0]}><b>{WHERE[app.status][1]}</b><span>The least favourable line decides.</span></div>
    <Table head={["Check", "Status", "This case", "Rule"]} rows={app.checks.map((c: Dict) => [c.check, c.status === "inside" ? "Inside" : <b className={c.status === "outside" ? "bad-text" : ""}>{c.status === "near" ? "Near boundary" : "Outside"}</b>, c.value, c.rule])} /></Panel>;
  if (!p) return <>{head}{domain}<Panel title="Measured values"><Table head={["Specimen", "Initial stiffness", "Peak"]} rows={b.measured.map((m: Dict) => [m.specimen, K(m.stiffness), Y(m.peak)])} /></Panel></>;
  const end = Math.max(...rows.map((q) => q.measured.linear_limit)), toe = Object.fromEntries(rows.map((q) => [q.specimen, q.measured.toe]));
  const shifted = (i: string, limit: number) => { const c = b.curves[i]; return c.x.map((a: number, j: number) => [a - toe[i], c.y[j]]).filter(([a]: number[]) => a >= 0 && a <= limit) as [number, number][]; };
  const measured: Curve[] = rows.map((q) => ({ name: q.specimen, color: C.brass, points: shifted(q.specimen, 1.6 * end).map(([a, f]) => [a * 1e3, f * u.y]) }));
  const line = (name: string, k: number, color: string, dash = false): Curve => ({ name, color, dash, bold: true, points: [[0, 0], [end * 1e3, k * end * u.y]] });
  const solid = b.models.find((m: Dict) => m.id === "solid"), lines = [line(b.models[0].name, p.stiffness, C.teal), ...(solid ? [line(solid.name, solid.stiffness, C.indigo, true)] : [])];
  const metrics: [string, string, string][] = [["stiffness_error", "Initial stiffness error", signed(e.stiffness_error)], ["displacement_error", "Displacement error", signed(e.displacement_error)], ["mae", "Mean absolute load error", Y(e.mae)], ["rmse", "Root mean square load error", Y(e.rmse)], ["relative_rmse", "Relative RMSE", pct(e.relative_rmse, 1)], ["shape_error", "Curve shape error", pct(e.shape_error, 1)], ["energy_error", "Elastic energy error", signed(e.energy_error)], ["coverage", "Interval coverage", pct(e.coverage, 0)]];
  return <>{head}
    <Panel title="Measured and predicted" note="Each curve starts where its straight part meets zero load. The prediction ends where the specimens stop being linear."><Curves height={340} xl="Displacement (mm)" yl={u.yl} curves={[...measured, ...lines]} band={{ color: C.teal, points: [[0, 0], [end * 1e3, p.lo * end * u.y], [end * 1e3, p.hi * end * u.y]] }} legend={[{ name: `Measured, ${rows.length} specimens`, color: C.brass }, { name: `${b.models[0].name}, 90% interval`, color: C.teal }, ...(solid ? [{ name: solid.name, color: C.indigo, dash: true }] : [])]} /></Panel>
    <div className="two"><Panel title="Difference along the curve" note="Predicted minus measured load. A straight drift means wrong stiffness; a bend means the specimen is not linear."><Curves zero xl="Displacement (mm)" yl={`Difference (${u.yu})`} curves={rows.map((q) => ({ name: q.specimen, color: C.rust, points: shifted(q.specimen, q.measured.linear_limit).map(([a, f]) => [a * 1e3, (p.stiffness * a - f) * u.y]) }))} /></Panel>
      <Panel title="Stiffness of each specimen" note="The band is the predicted 90% interval."><Curves xl="Specimen" yl={`Stiffness (${u.ku})`} ticks={rows.map((q) => q.specimen)} curves={[{ name: "Predicted", color: C.teal, bold: true, points: [[0.5, p.stiffness * u.k], [rows.length + 0.5, p.stiffness * u.k]] }, { name: "Measured", color: C.brass, dots: true, points: rows.map((q, i) => [i + 1, q.measured.stiffness * u.k]) }]} band={{ color: C.teal, points: [[0.5, p.lo * u.k], [rows.length + 0.5, p.lo * u.k], [rows.length + 0.5, p.hi * u.k], [0.5, p.hi * u.k]] }} legend={[{ name: "Measured", color: C.brass }, { name: "Predicted", color: C.teal }]} /></Panel></div>
    {domain}
    <Panel title="Specimens"><Table head={["Specimen", "Measured stiffness", "Error", "In interval", "Relative RMSE", "Straight up to", "Peak (not predicted)", "Energy to peak (not predicted)"]} rows={rows.map((q) => [q.specimen, K(q.measured.stiffness), signed(q.stiffness_error), q.covered ? "yes" : <b className="bad-text">no</b>, pct(q.relative_rmse, 1), `${pct(q.measured.linear_fraction, 0)} of peak`, Y(q.measured.peak), b.series.y === "force" ? `${num(q.measured.energy_to_peak, 3)} J` : "n/a"])} />
      <p className="note">LATTICE is linear elastic. It has no prediction for peak load or absorbed energy, so no error is given for them.</p></Panel>
    <div className="two"><Panel title="Models compared"><Table head={["Model", "Stiffness", "Error"]} rows={b.models.map((m: Dict) => [m.name, K(m.stiffness), signed(m.error)])} />{b.solid_note && <p className="note">{b.solid_note}</p>}<p className="note">{b.surrogates}</p></Panel>
      <Panel title="Where the uncertainty comes from"><Table head={["Input", "Relative standard uncertainty"]} rows={Object.entries(p.parts as Dict<number>).map(([k, v]) => [{ modulus: cal.n ? "Modulus, scatter between specimens" : "Modulus, entered", poisson_ratio: "Poisson's ratio, assumed range", section_size: "Section size, assumed tolerance" }[k] ?? k, pct(v, 1)])} /><p className="note">Model error is not in this interval. It is what the comparison is meant to reveal.</p></Panel></div>
    <Panel title="What each error means"><Table head={["Measure", "Value", "Meaning"]} rows={metrics.map(([k, n, v]) => [n, v, b.metrics[k]])} /></Panel></>;
}

/* ---------------------------------------------------------------- measured data */
function Data({ x, curves }: { x: Rec; curves: Dict[] }) {
  const b = x.body!, m = b.metadata, [sid, setS] = useState<string>(b.series[0].id), [on, setOn] = useState<string | null>(null), [stress, setStress] = useState("load"), [ok, setOk] = useState<Dict[] | null>(null);
  const s = b.series.find((q: Dict) => q.id === sid), u = unitsOf(s.y), bar = s.model === "solid_bar", asStress = bar && stress === "stress", specs: Dict[] = b.specimens.filter((q: Dict) => q.series === sid), mine = curves.filter((c) => c.series === sid);
  const pts = (c: Dict): [number, number][] => { const g = specs.find((q) => q.id === c.specimen)?.geometry; return c.curve.x.map((a: number, i: number) => asStress ? [600 * a * g.depth / g.span ** 2, 1.5e-6 * c.curve.y[i] * g.span / (g.width * g.depth ** 2)] : [a * 1e3, c.curve.y[i] * u.y]); };
  const facts: [string, unknown][] = [["Authors", m.authors], ["Institution", m.institution], ["Source", m.source_url], ["Published", m.publication_date], ["Version", m.version], ["Licence", m.licence], ["Downloaded", m.download_date], ["Measurement", m.measurement_method], ["Changes made", m.changes]];
  return <><Panel title={m.title} note={<><Evidence kind={x.summary.evidence} /> <code>{x.id}</code> content <code>{x.summary.version}</code></>} actions={<><Button onClick={() => download(`/experiments/${x.id}/measurements.csv`, `${x.id}.csv`)}>All samples, SI units (CSV)</Button><Button onClick={async () => setOk(await api(`/experiments/${x.id}/integrity`))}>Check stored originals</Button></>}>
    {ok && <p className="lead" role="status">{ok.every((f) => f.intact) ? `All ${ok.length} original files match their checksums.` : <span className="bad-text">Changed since import: {ok.filter((f) => !f.intact).map((f) => f.name).join(", ")}</span>}</p>}
    <div className="two flat"><dl className="kv wrap">{facts.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v ? String(v) : "not recorded"}</dd></div>)}</dl><div>{m.known_issues?.length > 0 && <><h3>Known issues in this data</h3><Warn items={m.known_issues.map((w: string) => w.replace(/\.$/, ""))} /></>}</div></div></Panel>
    <Panel title="Curves" actions={<>{bar && <Tabs label="Axes" value={stress} onChange={setStress} options={[["load", "Load, displacement"], ["stress", "Stress, strain"]]} />}<Select label="Series" value={sid} onChange={(k) => { setS(k); setOn(null); }} options={b.series.map((q: Dict) => [q.id, q.name])} /></>}>
      <Curves height={340} xl={asStress ? "Outer-fibre strain (%)" : "Displacement (mm)"} yl={asStress ? "Outer-fibre stress (MPa)" : u.yl} curves={mine.map((c) => ({ name: c.specimen, color: on === c.specimen ? C.teal : C.brass, bold: on === c.specimen, points: pts(c) }))} />
      {asStress && <p className="note">Calculated from load and displacement with elastic beam formulas and nominal size. Beyond the straight part these are apparent values.</p>}
      <Table active={mine.findIndex((c) => c.specimen === on)} onRow={(i) => setOn(on === mine[i].specimen ? null : mine[i].specimen)} head={["Specimen", "Samples", "Missing", "Repeated", "Reversals", "Outliers", "Initial stiffness", "R²", "Peak"]} rows={mine.map((c) => { const q = specs.find((z) => z.id === c.specimen)!.quality, z = c.measured; return [c.specimen, q.samples, q.missing, q.duplicates, q.reversals, q.outliers, z.error ? <span className="bad-text">{z.error}</span> : `${num(z.stiffness * u.k, 4)} ${u.ku}`, num(z.r2, 5), z.peak ? `${num(z.peak * u.y, 4)} ${u.yu}` : "n/a"]; })} />
      <p className="note">Flagged samples stay in the data. Drawn curves are thinned; calculations use every sample.</p></Panel>
    <div className="two"><Panel title="How this series was described"><dl className="kv wrap">{[["Material", s.material], ["Manufacturing", s.manufacturing], ["Orientation", s.orientation], ["Loading", s.loading], ["Model", s.description?.title ?? s.no_model_reason], ["Theory", s.description?.theory], ["Notes", s.notes]].filter(([, v]) => v).map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl></Panel>
      <Panel title="Processing"><ul className="plain">{s.processing.map((p: string) => <li key={p}>{p}</li>)}</ul><Table head={["Original file", "SHA-256"]} rows={b.files.map((f: Dict) => [<>{f.name}{f.derived_from && <small className="note"> extracted from {typeof f.derived_from === "string" ? f.derived_from : f.derived_from.file ?? "the published workbook"}</small>}</>, <code>{f.sha256.slice(0, 16)}</code>])} /></Panel></div></>;
}

/* ---------------------------------------------------------------- history */
function History({ open }: { open(id: string): void }) {
  const list = useRecords("validation");
  if (!list?.length) return <Panel><Empty title="No comparison saved yet">Every comparison is stored with its data version, material input, settings and software version.</Empty></Panel>;
  const done = list.filter((r) => r.summary.stiffness_error !== null);
  return <Panel title="Saved comparisons" note="Select a row to open it. Different settings on the same specimens are not independent tests.">
    {done.length > 1 && <Scatter height={220} zero xl="Modulus used (GPa)" yl="Stiffness error (%)" onPick={open} series={[{ name: "Comparison", color: C.teal, points: done.map((r) => ({ id: r.id, x: r.summary.modulus / 1e9, y: 100 * r.summary.stiffness_error, tip: <><span>{r.summary.series}</span><span>{when(r.created)}</span></> })) }]} />}
    <Table onRow={(i) => open(list[i].id)} head={["Series", "Data", "Specimens", "Modulus", "Error", "In interval", "Domain", "Saved"]} rows={list.map((r) => { const s = r.summary; return [s.series, <Evidence kind={s.evidence} />, s.specimens, s.modulus ? `${num(s.modulus / 1e9, 4)} GPa` : "n/a", signed(s.stiffness_error), pct(s.coverage, 0), WHERE[s.status][1], when(r.created)]; })} /></Panel>;
}

/* ---------------------------------------------------------------- import */
const GEO: Dict<[string, string, number, boolean?][]> = {
  solid_bar: [["span", "Support span", 0.064], ["width", "Width", 0.0127], ["depth", "Depth", 0.0032]],
  lattice_beam: [["pitch", "Cell pitch", 0.008], ["strut", "Strut width", 0.001], ["skin", "Skin thickness", 0.001], ["cells_length", "Cells along length", 12, true], ["cells_width", "Cells along width", 2, true], ["cells_depth", "Cells through depth", 2, true], ["span", "Support span", 0.064]],
  pressure_panel: [["length", "Length", 0.7], ["width", "Width", 0.6], ["nx", "Cells along length", 7, true], ["ny", "Cells along width", 6, true], ["strut_width", "Strut width", 0.004], ["depth", "Depth", 0.015]],
};
const TEXT: [string, string][] = [["title", "Title"], ["authors", "Authors"], ["institution", "Institution"], ["source_url", "Source address"], ["licence", "Licence"], ["publication_date", "Publication date"], ["version", "Version"], ["download_date", "Download date"], ["measurement_method", "Measurement method"]];
const fresh = (kind: string, g: Dict): Dict => ({ ...Object.fromEntries((GEO[kind] ?? []).map(([k, , v]) => [k, v])), ...(kind === "lattice_beam" ? { topology: "cubic" } : kind === "pressure_panel" ? { ...g, support: "simply_supported" } : {}) });
function Import({ close, done }: { close(): void; done(id: string): void }) {
  const { fail, project, design } = useApp(), [ev, setEv] = useState("USER_EXPERIMENTAL"), [meta, setMeta] = useState<Dict>({}), [issues, setIssues] = useState(""), [S, setS] = useState<Dict[]>([]), [rep, setRep] = useState<Dict | null>(null), [accept, setAccept] = useState(false);
  const edit = (i: number, p: Dict) => { setS((q) => q.map((s, j) => (j === i ? { ...s, ...p } : s))); setRep(null); setAccept(false); };
  const add = async (files: FileList | null) => {
    for (const f of [...(files ?? [])]) try {
      if (/\.json$/i.test(f.name)) { // a saved description: fills the form, still checked like typed values
        const d = JSON.parse(await f.text());
        if (d.evidence in KIND && d.evidence !== "SYNTHETIC_DEMO") setEv(d.evidence);
        setMeta({ ...(d.metadata ?? {}) }); setIssues((d.metadata?.known_issues ?? []).join("\n"));
        setS((q) => q.map((s) => ({ ...s, ...((d.series ?? []).find((z: Dict) => (z.filename ?? z.file) === s.filename) ?? {}), file: s.file, filename: s.filename, info: s.info })));
      } else {
        const r = await (await raw(`/experiments/files?name=${encodeURIComponent(f.name)}`, f)).json(), sheets: Dict[] = r.sheets.filter((s: Dict) => s.measurement), like = sheets[0] ?? r.sheets.find((s: Dict) => s.columns.length);
        const columns: Dict = {}; for (const c of like?.columns ?? []) if (c.quantity && c.unit && !columns[c.quantity]) columns[c.quantity] = { index: c.index, unit: c.unit };
        setS((q) => [...q, { file: r.token, filename: r.name, info: r, name: r.name.replace(/\.[^.]+$/, ""), sheets: sheets.length ? sheets.map((s) => s.name) : like ? [like.name] : [], columns, specimen_column: like?.label_columns?.[0]?.index ?? null, model: "", geometry: {}, material: "", manufacturing: "", orientation: "", loading: "", notes: "" }]);
      }
      setRep(null);
    } catch (e) { fail(e); }
  };
  const payload = () => ({ evidence: ev, project: project?.id, accept_warnings: accept, metadata: { ...meta, known_issues: issues.split("\n").map((q) => q.trim()).filter(Boolean) }, series: S.map(({ info, ...s }) => { void info; return { ...s, model: s.model || null, geometry: s.model ? s.geometry : {} }; }) });
  return <><Panel title="Import measured tests" note="Files stay on this computer. The originals are kept unchanged beside the converted values." actions={<button className="btn" onClick={close}>Close</button>}>
    <label className="drop"><input type="file" multiple accept=".csv,.tsv,.txt,.xlsx,.json" onChange={(e) => { void add(e.target.files); e.target.value = ""; }} /><b>Choose CSV, text or Excel files</b><span>One file per test series. A JSON description can fill in the form after the files are added.</span></label></Panel>
    {S.map((s, i) => <SeriesForm key={s.file + i} s={s} edit={(p) => edit(i, p)} remove={() => { setS(S.filter((_, j) => j !== i)); setRep(null); }} design={design.geometry} />)}
    {S.length > 0 && <Panel title="Where the data comes from"><Tabs label="Evidence category" value={ev} onChange={(k) => { setEv(k); setRep(null); }} options={[["USER_EXPERIMENTAL", KIND.USER_EXPERIMENTAL], ["PUBLIC_EXPERIMENTAL", KIND.PUBLIC_EXPERIMENTAL]]} />
      <div className="grid3">{TEXT.map(([k, n]) => <label className="field" key={k}><span>{n}{(k === "title" || (ev === "PUBLIC_EXPERIMENTAL" && ["authors", "source_url", "licence"].includes(k))) && " (required)"}</span><input className="text" value={meta[k] ?? ""} onChange={(e) => { setMeta({ ...meta, [k]: e.target.value }); setRep(null); }} /></label>)}</div>
      <label className="field"><span>Known issues, one per line</span><textarea rows={3} value={issues} onChange={(e) => { setIssues(e.target.value); setRep(null); }} /></label>
      {S.some((q) => Object.values(q.columns as Dict<Dict>).some((z) => !z.unit)) && <p className="note" role="status">Choose the unit of every column. The file does not state it.</p>}
      <Button kind="primary" disabled={!meta.title?.trim() || S.some((q) => Object.values(q.columns as Dict<Dict>).some((z) => !z.unit))} onClick={async () => setRep(await api("/experiments/check", payload()))}>Check import</Button></Panel>}
    {rep && <Panel title="Import quality report" note={`${rep.total.samples} samples in ${rep.specimens.length} specimens. Nothing is saved yet.`}>
      <div className="stats"><Stat label="Usable samples" value={rep.total.usable} sub={`of ${rep.total.samples}`} /><Stat label="Missing values" value={rep.total.missing} /><Stat label="Text instead of numbers" value={rep.total.text_cells} /><Stat label="Repeated samples" value={rep.total.duplicates} /><Stat label="Displacement reversals" value={rep.total.reversals} /><Stat label="Outliers" value={rep.total.outliers} /></div>
      {rep.errors.length > 0 && <div className="error" role="alert"><span>{rep.errors.join(". ")}.</span></div>}<Warn items={rep.warnings} />
      {rep.series.map((s: Dict) => { const u = unitsOf(s.y); return <div key={s.id}><h3>{s.name}</h3><Curves xl="Displacement (mm)" yl={u.yl} curves={rep.specimens.filter((q: Dict) => q.series === s.id).map((q: Dict) => ({ name: q.id, color: C.brass, points: q.curve.x.map((a: number, j: number) => [a * 1e3, q.curve.y[j] * u.y]) }))} /></div>; })}
      {rep.warnings.length > 0 && <label className="check"><input type="checkbox" checked={accept} onChange={(e) => setAccept(e.target.checked)} />I have read the {rep.warnings.length === 1 ? "warning" : `${rep.warnings.length} warnings`}. Store {rep.warnings.length === 1 ? "it" : "them"} with the data.</label>}
      <Button kind="primary" disabled={rep.errors.length > 0 || (rep.warnings.length > 0 && !accept)} onClick={async () => done((await api<Rec>("/experiments", payload())).id)}>Save data set</Button></Panel>}</>;
}
function SeriesForm({ s, edit, remove, design }: { s: Dict; edit(p: Dict): void; remove(): void; design: Dict }) {
  const { meta } = useApp(), units: Dict<Dict<number>> = meta.experiment_units, info = s.info, sheet = info.sheets.find((q: Dict) => s.sheets.includes(q.name)) ?? info.sheets[0], cols: Dict[] = sheet.columns, need = s.model ? meta.specimen_models[s.model].quantity : s.columns.pressure && !s.columns.force ? "pressure" : "force";
  const set = (q: string, p: Dict | null) => { const c = { ...s.columns }; if (p === null) delete c[q]; else c[q] = { unit: "", ...c[q], ...p }; edit({ columns: c }); };
  const row = (q: string, label: string, optional = false) => { const c = s.columns[q]; return <div className="map" key={q}><Select label={label} value={c ? String(c.index) : ""} onChange={(v) => set(q, v === "" ? null : { index: +v, ...(cols.find((z) => z.index === +v)?.unit in units[q] ? { unit: cols.find((z) => z.index === +v)!.unit } : { unit: "" }) })} options={[["", optional ? "Not used" : "Choose a column"], ...cols.map((z) => [String(z.index), z.name + (z.unit ? ` (${z.unit})` : "")] as [string, string])]} />
    <Select label="Unit" value={c?.unit ?? ""} onChange={(v) => c && set(q, { unit: v })} options={[...(c?.unit ? [] : [["", c ? "Choose" : ""] as [string, string]]), ...Object.keys(units[q]).map((z) => [z, z] as [string, string])]} />{c && !optional && <label className="check"><input type="checkbox" checked={!!c.invert} onChange={(e) => set(q, { invert: e.target.checked })} />Invert sign</label>}</div>; };
  const text = (k: string, label: string, hint = "") => <label className="field"><span>{label}</span><input className="text" value={s[k] ?? ""} placeholder={hint} onChange={(e) => edit({ [k]: e.target.value })} /></label>;
  return <Panel title={s.filename} note={`${info.sheets.length > 1 ? `${info.sheets.length} sheets, ` : ""}SHA-256 ${info.sha256.slice(0, 16)}`} actions={<button className="btn quiet" onClick={remove}>Remove</button>}>
    <Warn items={info.notes} /><div className="two flat"><div>
      <h3>Columns</h3>{info.sheets.length > 1 && <div className="picks">{info.sheets.filter((q: Dict) => q.columns.length).map((q: Dict) => <label key={q.name}><input type="checkbox" checked={s.sheets.includes(q.name)} onChange={(e) => edit({ sheets: e.target.checked ? [...s.sheets, q.name] : s.sheets.filter((z: string) => z !== q.name) })} />{q.name}</label>)}</div>}
      {row("displacement", "Displacement")}{row(need, need === "force" ? "Force" : "Pressure")}{row("time", "Time", true)}
      {sheet.label_columns?.length > 0 && <Select label="Specimen names" value={s.specimen_column === null ? "" : String(s.specimen_column)} onChange={(v) => edit({ specimen_column: v === "" ? null : +v })} options={[["", "One specimen per sheet"], ...sheet.label_columns.map((q: Dict) => [String(q.index), q.name] as [string, string])]} />}
      <h3>First rows</h3><Table head={(sheet.preview[0] ?? []).map((_: unknown, i: number) => i + 1)} rows={sheet.preview.slice(0, 6).map((r: unknown[]) => r.map((c) => (typeof c === "number" ? num(c, 5) : String(c))))} /></div>
      <div><h3>Specimen</h3>{text("name", "Series name")}<Select label="Model that describes it" value={s.model ?? ""} onChange={(k) => edit({ model: k, geometry: fresh(k, design), columns: Object.fromEntries(Object.entries(s.columns).filter(([q]) => !["force", "pressure"].includes(q) || !k || q === meta.specimen_models[k].quantity)) })} options={[["", "None: show measurements only"], ...Object.entries(meta.specimen_models as Dict<Dict>).map(([k, m]) => [k, m.title] as [string, string])]} />
        {s.model === "pressure_panel" && <p className="note">Filled in from the current design ({design.topology}). Change it if the tested panel differs.</p>}
        {s.model === "lattice_beam" && <Select label="Core" value={s.geometry.topology} onChange={(k) => edit({ geometry: { ...s.geometry, topology: k } })} options={[["cubic", "Cubic"], ["bcc", "BCC with edges"]]} />}
        <div className="grid2">{(GEO[s.model] ?? []).map(([k, n, , int]) => <Num key={k} label={n} int={int} unit={int ? undefined : "mm"} scale={int ? 1 : 1000} value={s.geometry[k]} min={int ? 1 : 1e-6} max={int ? 40 : 10} onChange={(v) => edit({ geometry: { ...s.geometry, [k]: v } })} />)}</div>
        {s.model && <p className="note">{meta.specimen_models[s.model].theory}</p>}
        <div className="grid2">{text("material", "Material")}{text("manufacturing", "Manufacturing")}{text("orientation", "Orientation")}{text("loading", "Loading and supports")}</div></div></div></Panel>;
}
