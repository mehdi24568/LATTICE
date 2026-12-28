import { useState } from "react";
import { C, Dots, Lines, Scatter } from "./charts";
import { api, axis, Button, disp, download, Empty, JobBar, LABEL, Num, num, Panel, pct, Picker, secs, Select, show, Stat, Table, Tabs, unitOf, useApp, useCurrent, useLoad, useRecord, useRecords, Warn, when, type Dict, type Rec } from "./lib";
import { FAMILY, OUT, SurrogateLab } from "./pages";

const signed = (v: number, d = 1) => `${v > 0 ? "+" : ""}${(100 * v).toFixed(d)}%`;
const DOMAIN: Dict = { inside: "Inside the range of the training designs", sparse: "Inside the range, but few training designs are near", outside: "Outside the range of the training designs" };
/** A credibility state, always with its definition at hand. */
export const State = ({ name, states }: { name: string; states: Dict<string> }) => <span className={"origin " + (name === "Unresolved" || name === "Out of domain" ? "bad" : name === "Experimentally compared" || name === "Cross-validated" ? "live" : "pre")} title={states[name]}>{name}</span>;
export const States = ({ states, declared }: { states: Dict<string>; declared: string[] }) => <details><summary>What the states mean</summary>
  <Table head={["State", "Criterion"]} rows={Object.entries(states).map(([k, v]) => [k, v + (declared.includes(k) ? " LATTICE never sets this state by itself." : "")])} /></details>;

/* ================================================================ Model Studio */
export function ModelStudio() {
  const [view, setView] = useState("train"), ds = useCurrent("dataset");
  if (!ds) return <SurrogateLab />;
  return <><div className="labbar"><Tabs label="View" value={view} onChange={setView} options={[["train", "Train and compare"], ["panel", "One panel, every model"], ["cards", "Model cards"]]} /></div>
    {view === "train" ? <SurrogateLab /> : view === "panel" ? <OnePanel ds={ds} /> : <Cards ds={ds} />}</>;
}

/** Physics and learned models side by side for one design. */
function OnePanel({ ds }: { ds: Rec }) {
  const { meta, design, tick, go } = useApp(), [own, setOwn] = useState<Dict<number> | null>(null), [t, setT] = useState("deflection");
  const from = own ?? (design.geometry as unknown as Dict<number>), q = Object.fromEntries(meta.variables.map((k: string) => [k, from[k]]));
  const [c, error, busy] = useLoad<Dict>(() => api(`/datasets/${ds.id}/compare`, { design: q }), [ds.id, JSON.stringify(q), tick]);
  const list: Dict[] = c?.models.filter((m: Dict) => m.outputs[t]) ?? [], k = unitOf(t)[0], best = list.find((m) => m.chosen.includes(t)), plate = c?.plate[t];
  const spread = list.length > 1 ? Math.max(...list.map((m) => m.outputs[t].value)) / Math.min(...list.map((m) => m.outputs[t].value)) - 1 : null;
  return <div className="split"><div className="side"><Panel title="Panel to predict" note={`${ds.summary.config.topology}, ${ds.summary.config.material.name}, ${num(ds.summary.config.pressure / 1e3)} kPa, as in the dataset.`}><Picker kind="dataset" label="Dataset" />
    <div className="grid2">{meta.variables.map((x: string) => <Num key={x} label={LABEL[x]} unit={unitOf(x)[1]} scale={unitOf(x)[0]} int={x[0] === "n"} value={q[x]} min={meta.limits[x][0]} max={meta.limits[x][1]} onChange={(n) => setOwn({ ...q, [x]: n })} />)}</div>
    {own && <button className="btn quiet" onClick={() => setOwn(null)}>Use current design</button>}</Panel>
    {c && <div className={"verdict " + c.domain.status} role="status"><b>{DOMAIN[c.domain.status]}</b><span>{c.advice}</span></div>}</div>
    <div className="main">{error && <Panel><p className="bad-text" role="alert">{error}</p></Panel>}{!c ? busy && <p className="note" role="status">Solving the panel and asking every model.</p> : <>
      <Panel title="Where the models agree" note="The line marks the frame model, which the learned models imitate." actions={<Select label="Output" value={t} onChange={setT} options={OUT.map((o) => [o, LABEL[o]])} />}>
        {list.length ? <Dots xl={axis(t)} mark={{ value: c.frame[t] * k, label: "Frame model" }} rows={[...(plate ? [{ name: "Plate theory", value: plate.value * k, color: C.rust }] : []),
          ...list.filter((m) => m.model !== "plate").map((m) => ({ name: m.name + (m === best ? " (chosen)" : ""), value: m.outputs[t].value * k, lo: m.outputs[t].lo * k, hi: m.outputs[t].hi * k, color: FAMILY[m.family][0] }))]} />
          : <Empty title="No fitted model on this computer" action={<button className="btn" onClick={() => go("surrogate")}>Train models</button>}>The frame model and plate theory are shown below.</Empty>}
        <div className="stats"><Stat label="Frame model" value={show(t, c.frame[t])} sub={`solved in ${secs(c.frame_ms / 1e3)}`} />{plate && <Stat label="Plate theory" value={signed(plate.against_frame)} sub="against the frame model" />}
          {best && <Stat label="Chosen model" value={signed(best.outputs[t].against_frame, 2)} sub={`${best.name}, against the frame model`} />}{spread !== null && <Stat label="Spread between models" value={pct(spread, 1)} sub="largest over smallest" />}</div>
        <details><summary>All values</summary><Table head={["Model", "Prediction", "Against frame", "90% interval", "Holds the frame result", "Broken physical rules"]} rows={list.map((m) => { const o = m.outputs[t]; return [m.name, show(t, o.value), signed(o.against_frame, 2), <span className={c.domain.status === "outside" ? "struck" : ""}>{show(t, o.lo)} to {show(t, o.hi)}</span>, o.holds ? "yes" : <b className="bad-text">no</b>, m.broken_rules.length ? <b className="bad-text">{m.broken_rules.join(", ")}: do not use</b> : "none"]; })} /></details></Panel>
      <Panel title="What stands behind each number"><Table head={["Source", "Kind of knowledge", "Evidence behind it"]} rows={[["Frame model", "Physics, numerical", "Checked against closed-form and published solutions. See Overview."], ["Plate theory", "Physics, analytical", "Assumes many cells and slender struts."],
        ["Learned models", "Learned from calculations", `${ds.summary.splits.train} panels solved by the frame model. They inherit every error of that model.`], ["Measurements", "Experiment", c.measured]]} /><Warn items={c.warnings} /></Panel></>}</div></div>;
}

function Cards({ ds }: { ds: Rec }) {
  const { tick, jobs } = useApp(), [r] = useLoad<Dict>(() => api(`/datasets/${ds.id}/cards`), [ds.id, tick]), [open, setOpen] = useState<string | null>(null);
  const rules = jobs.find((j) => j.kind === "consistency" && j.status === "done" && j.result?.dataset === ds.id)?.result;
  if (!r) return <p className="note" role="status">Reading model records.</p>;
  const cards: Dict[] = r.cards, c = cards.find((x) => x.record === open) ?? cards[0], better = (x: Dict) => Object.values(x.against_plate_theory as Dict<Dict>).filter((v) => v.better).length, of = (x: Dict) => Object.keys(x.against_plate_theory).length;
  if (!cards.length) return <Panel><Empty title="No trained model yet">Each trained model gets a card with its data, tests, limits and state.</Empty></Panel>;
  const share = (v: Dict | undefined, kind: string) => { if (!v) return "n/a"; const [k, x] = Object.entries(v as Dict<number>).sort((a, b) => b[1] - a[1])[0]; return <span className={x > (kind === "mirror" ? 0.02 : 0) ? "bad-text" : ""} title={LABEL[k]}>{pct(x, 1)}</span>; };
  return <><Panel title="Trained models" note={<>On {ds.name}. Training again adds a version and keeps the old one.</>} actions={<Picker kind="dataset" label="Dataset" />}>
    <Table active={cards.indexOf(c)} onRow={(i) => setOpen(cards[i].record)} head={["Model", "Version", "State", "Physics inside", "Better than plate theory", "Fit", "Prediction", "Size"]} rows={cards.map((x) => [x.contract.name, `${x.version} of ${x.versions}`, <State name={x.state} states={r.states} />, x.contract.physics, x.contract.learned ? `${better(x)} of ${of(x)} outputs` : "is the baseline", secs(x.cost.fit_seconds ?? 0), `${num(x.cost.latency_ms)} ms`, `${num((x.cost.size_bytes ?? 0) / 1e3)} kB`])} />
    <States states={r.states} declared={r.declared} /></Panel>
    <div className="two"><Panel title={c.contract.name} note={<><code>{c.record}</code> trained {when(c.created)}</>}>{!c.data.current && <Warn items={["The dataset changed after this model was trained"]} />}
      <dl className="kv wrap">{([["Takes", c.contract.inputs.map((k: string) => LABEL[k] ?? k).join(", ")], ["Predicts", c.contract.outputs.map((k: string) => LABEL[k] ?? k).join(", ")], ["Physics inside", c.contract.physics], ["Data", `${c.data.sizes.train ?? "n/a"} training designs, class ${c.data.class.toLowerCase()}`], ["Made for", `${c.data.lattice}, ${c.data.material}, ${num(c.data.pressure / 1e3)} kPa`], ["Uncertainty", c.contract.uncertainty], ["Built-in rules", c.contract.constraints.join(". ")], ["Seed", c.seed], ["Data version", c.data.fingerprint]] as [string, unknown][]).map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{String(v)}</dd></div>)}</dl>
      <h3>Limits</h3><ul className="plain">{c.contract.limits.map((x: string) => <li key={x}>{x}</li>)}</ul></Panel>
      <Panel title="Error against plate theory" note="Mean relative error on designs with unseen cell counts. Both are compared with the frame model.">{of(c) ? <Table head={["Output", c.contract.name, "Plate theory", ""]} rows={Object.entries(c.against_plate_theory as Dict<Dict>).map(([k, v]) => [LABEL[k], pct(v.error), pct(v.plate), !c.contract.learned ? "" : v.better ? "better" : <b className="bad-text">worse</b>])} /> : <p className="note">Train the plate theory model on this dataset to see this comparison.</p>}</Panel></div>
    <Panel title="Physical rules" note="Asks every model about designs it can be used for, and counts the answers that physics forbids." actions={<Button onClick={() => api(`/datasets/${ds.id}/consistency`, {})}>Check all models</Button>}><JobBar kinds={["consistency"]} />
      {rules ? <><Table head={["Model", "Negative values", "Energy", "Deeper is stiffer", "Wider is stiffer", "Mirror error"]} rows={rules.models.map((m: Dict) => [m.name, ...["positive", "energy", "depth", "strut_width", "mirror"].map((k) => share(m.rules[k], k))])} />
        <p className="note">{rules.designs} designs. The first four columns give the share of designs that break the rule, for the worst output. The last gives the median change when length and width swap places, which should be zero.</p><details><summary>The rules</summary><ul className="plain">{Object.values(rules.rules as Dict<string>).map((x) => <li key={x}>{x}.</li>)}</ul></details></>
        : <p className="note">Not checked since LATTICE was started. Takes less than a minute.</p>}</Panel></>;
}

/* ================================================================ Experiment Planner */
export function Planner() {
  const [view, setView] = useState("test");
  return <><div className="labbar"><Tabs label="Plan" value={view} onChange={setView} options={[["test", "Next tests"], ["simulation", "Next simulations"]]} /><p className="note">LATTICE ranks and explains. Nothing runs or is ordered until you approve it.</p></div>
    {view === "test" ? <Tests /> : <Simulations />}</>;
}
/** Newest plan of one type, or the one picked from the list. */
function usePlan(type: string): [Rec | null, React.ReactNode] {
  const list = useRecords("plan")?.filter((r) => r.summary.type === type) ?? [], [id, setId] = useState<string | null>(null), rec = useRecord(list.find((r) => r.id === id)?.id ?? list[0]?.id);
  return [rec?.summary.type === type ? rec : null, list.length > 1 ? <Select label="Proposal" value={rec?.id ?? ""} onChange={setId} options={list.map((r) => [r.id, `${r.name}, ${when(r.created)}`])} /> : null];
}
/** Approve chosen items or reject the proposal. The decision is a record of its own. */
function Decide({ plan, chosen, does }: { plan: Rec; chosen: string[]; does: string }) {
  const { tick, refresh, project } = useApp(), [past] = useLoad<Rec[]>(() => api(`/decisions/${plan.id}`), [plan.id, tick]), [note, setNote] = useState("");
  const send = async (verdict: string) => { await api(`/decisions/${plan.id}`, { verdict, accepted: verdict === "approved" ? chosen : [], note, project: project?.id }); refresh(); };
  if (!past) return null;
  if (past.length) return <p className="lead" role="status">{past[0].name} <small>{when(past[0].created)}{past[0].summary.note && `. ${past[0].summary.note}`}</small></p>;
  return <div className="decide"><label className="field"><span>Reason or remark (optional)</span><input className="text" value={note} onChange={(e) => setNote(e.target.value)} /></label>
    <Button kind="primary" disabled={!chosen.length} onClick={() => send("approved")}>{`Approve ${chosen.length}`}</Button><Button onClick={() => send("rejected")}>Reject all</Button><p className="note">{does}</p></div>;
}
function useChosen(plan: Rec | null): [string[], (id: string) => void] {
  const [off, setOff] = useState<Dict<string[]>>({}), mine = plan ? off[plan.id] ?? [] : [], ids: string[] = plan?.body!.items.map((i: Dict) => i.id) ?? [];
  return [ids.filter((i) => !mine.includes(i)), (id) => plan && setOff({ ...off, [plan.id]: mine.includes(id) ? mine.filter((x) => x !== id) : [...mine, id] })];
}

const GOALS: [string, string][] = [["joint_stiffness", "Stiffness of the joints"], ["strut_size", "Error of the printed strut size"], ["modulus", "Modulus of the material"], ["all", "All three together"]];
const amount = (u: string, v: number) => u === "modulus" ? `±${(100 * v).toFixed(1)}%` : u === "strut_size" ? `±${(1e3 * v).toFixed(3)} mm` : `factor ${Math.exp(v).toFixed(2)}`;
function Tests() {
  const { project, go, tick } = useApp(), x = useCurrent("experiment"), [plan, picker] = usePlan("test"), [chosen, toggle] = useChosen(plan), [money, setMoney] = useState(false);
  const [c, setC] = useState({ goal: "joint_stiffness", count: 3, replicates: 5 }), [b, setB] = useState({ strut_size: 5e-5, joint: 2.72, model: 0.03 }), [l, setL] = useState({ min_strut: 8e-4, max_length: 0.2, max_depth: 0.05 }), [cost, setCost] = useState({ bar: 1, gauge: 1, beam: 1 });
  const [past] = useLoad<Rec[]>(() => (plan ? api(`/decisions/${plan.id}`) : null), [plan?.id, tick]), p = plan?.body, seq: Dict[] = p?.sequence ?? [], names = Object.entries((p?.unknowns ?? {}) as Dict<string>), tint: Dict = { modulus: C.teal, strut_size: C.brass, joint_stiffness: C.indigo };
  const steps = p ? [p.now, ...seq.map((s) => s.after)] : [];
  if (!x) return <Panel><Empty title="Test planning needs measurements" action={<button className="btn" onClick={() => go("validation")}>Open the Validation Lab</button>}>Open the published beam tests, or import your own. The planner builds on a solid bar and a lattice beam of the same material.</Empty></Panel>;
  return <div className="split"><div className="side"><Panel title="What do you want to learn?"><Picker kind="experiment" label="Data set" /><Select label="Unknown" value={c.goal} onChange={(goal) => setC({ ...c, goal })} options={GOALS} />
    <div className="grid2"><Num label="Tests to propose" int value={c.count} min={1} max={10} onChange={(count) => setC({ ...c, count })} /><Num label="Specimens per test" int value={c.replicates} min={2} max={30} onChange={(replicates) => setC({ ...c, replicates })} /></div></Panel>
    <Panel title="What you assume now" note="Nobody measured these for the published beams. Use your own knowledge of the printer."><Num label="Strut size, plus or minus" unit="mm" scale={1000} value={b.strut_size} min={1e-6} max={1e-3} onChange={(v) => setB({ ...b, strut_size: v })} /><Num label="Joint stiffness, wrong by a factor of" value={b.joint} min={1.01} max={20} onChange={(v) => setB({ ...b, joint: v })} /><Num label="Error of the frame model itself" unit="%" scale={100} value={b.model} min={0.001} max={0.5} onChange={(v) => setB({ ...b, model: v })} /></Panel>
    <Panel title="What can be made"><div className="grid2"><Num label="Thinnest strut" unit="mm" scale={1000} value={l.min_strut} min={1e-4} max={0.01} onChange={(v) => setL({ ...l, min_strut: v })} /><Num label="Longest specimen" unit="mm" scale={1000} value={l.max_length} min={0.02} max={2} onChange={(v) => setL({ ...l, max_length: v })} /></div>
      <label className="check"><input type="checkbox" checked={money} onChange={(e) => setMoney(e.target.checked)} />Rank by information per cost</label>{money && <div className="grid2">{([["bar", "Solid bars"], ["beam", "Lattice beams"], ["gauge", "Measuring struts"]] as const).map(([k, n]) => <Num key={k} label={n} value={cost[k]} min={0.001} max={1e6} onChange={(v) => setCost({ ...cost, [k]: v })} />)}</div>}</Panel>
    <Button kind="primary wide stick" onClick={() => api(`/experiments/${x.id}/plan`, { ...c, project: project?.id, beliefs: { strut_size: b.strut_size, joint_stiffness: Math.log(b.joint), model: b.model }, limits: l, costs: money ? cost : null })}>Propose tests</Button></div>
    <div className="main"><JobBar kinds={["plan"]} />{!plan || !p ? <Panel><Empty title="No tests proposed yet">Stiffness alone cannot separate a stiff joint from a thick strut. The planner finds the specimens that can.</Empty></Panel> : <>
      <Panel title={plan.name} note={<code>{plan.id}</code>} actions={picker}>
        <div className="stats">{names.map(([k, n]) => <Stat key={k} label={n} value={amount(k, p.now[k])} sub={`assumed at first: ${amount(k, p.prior[k])}`} />)}</div>
        <ol className="proposals">{seq.map((s) => <li key={s.id}><label><input type="checkbox" checked={chosen.includes(s.id)} onChange={() => toggle(s.id)} disabled={!!past?.length} /><b>{s.name}</b></label><p>{s.why}</p>{s.caution && <p className="bad-text">{s.caution}</p>}</li>)}</ol>
        <Decide plan={plan} chosen={chosen} does="Approval stores your decision and gives a specimen sheet. LATTICE orders nothing." />
        {past?.[0]?.summary.verdict === "approved" && <Button onClick={() => download(`/plans/${plan.id}/sheet.csv`, `${plan.id}.csv`)}>Specimen sheet (CSV)</Button>}</Panel>
      <div className="two"><Panel title="What each test would leave open" note="Uncertainty after each test in the order above, as a share of the first assumption."><Lines x={steps.map((_, i) => i)} xl="Tests done" yl="Uncertainty left (%)" lines={names.map(([k, n]) => ({ name: n, color: tint[k], dots: true, y: steps.map((s) => 100 * s[k] / p.prior[k]) }))} /></Panel>
        <Panel title="What this rests on"><ul className="plain">{p.assumptions.map((a: string) => <li key={a}>{a}</li>)}</ul><p className="note">Taken from measurements: {p.from_measurements.length ? p.from_measurements.map((k: string) => (k === "modulus" ? "modulus, and its difference between printing directions" : "scatter between specimens")).join(", ") : "nothing yet"}. Lattice tests already used: {p.observations}.</p></Panel></div>
      <Panel title="All tests considered" note="Ranked one by one, before any other test is made."><details><summary>{p.ranking.length} tests, {p.dropped.length} left out</summary><Table head={["Test", "Information (nats)", ...names.map(([, n]) => n), "Remark"]} rows={p.ranking.map((r: Dict) => [r.name, num(r.gain), ...names.map(([k]) => amount(k, r.after[k])), r.caution || ""])} />
        {p.dropped.length > 0 && <><h3>Left out</h3><Table head={["Test", "Reason"]} rows={p.dropped.map((r: Dict) => [r.test, r.reason])} /></>}</details></Panel></>}</div></div>;
}

function Simulations() {
  const { project, go } = useApp(), ds = useCurrent("dataset"), [plan, picker] = usePlan("simulation"), [chosen, toggle] = useChosen(plan), [c, setC] = useState({ count: 10, strategy: "information", outputs: ["deflection", "strength_index"], min_strut: 0 });
  const source = plan?.refs.dataset as string | undefined, [rows] = useLoad<Dict[]>(() => (source ? api(`/datasets/${source}/rows`) : null), [source]), p = plan?.body, at = (d: Dict) => ({ x: disp("strut_width", d.strut_width), y: disp("depth", d.depth) });
  if (!ds) return <Panel><Empty title="Nothing to extend yet" action={<button className="btn" onClick={() => go("dataset")}>Generate a dataset</button>}>The planner proposes panels to add to an existing dataset.</Empty></Panel>;
  return <div className="split"><div className="side"><Panel title="Extend a dataset"><Picker kind="dataset" label="Dataset" /><Num label="Panels to propose" int value={c.count} min={1} max={100} onChange={(count) => setC({ ...c, count })} />
    <Select label="Choose by" value={c.strategy} onChange={(strategy) => setC({ ...c, strategy })} options={[["information", "Most information overall"], ["uncertainty", "Most uncertain panel"], ["coverage", "Emptiest region"], ["random", "Chance, as a yardstick"]]} />
    <h3>For which outputs</h3><div className="picks">{OUT.filter((o) => o !== "mass").map((o) => <label key={o}><input type="checkbox" checked={c.outputs.includes(o)} onChange={(e) => setC({ ...c, outputs: e.target.checked ? [...c.outputs, o] : c.outputs.filter((q) => q !== o) })} />{LABEL[o]}</label>)}</div>
    <Num label="Thinnest strut you would build" unit="mm" scale={1000} value={c.min_strut} min={0} max={0.1} onChange={(v) => setC({ ...c, min_strut: v })} />
    <Button kind="primary wide" disabled={!c.outputs.length} onClick={() => api(`/datasets/${ds.id}/plan`, { ...c, min_strut: c.min_strut || null, project: project?.id })}>Propose panels</Button></Panel></div>
    <div className="main"><JobBar kinds={["plan", "dataset"]} />{!plan || !p ? <Panel><Empty title="No simulations proposed yet">A Gaussian process shows where solved panels are missing. Approved panels are solved and stored as a new dataset. The old one stays.</Empty></Panel> : <>
      <Panel title={plan.name} note={<><code>{plan.id}</code> {p.strategies[p.strategy]}</>} actions={picker}>
        <div className="stats"><Stat label="Expected variance left" value={pct(p.variance_left, 0)} sub="over the whole design range, if all are solved" /><Stat label="Panels considered" value={p.excluded.pool} sub={`${p.excluded.held_out_cell_counts} left out to protect the test designs`} /><Stat label="Helps" value={p.benefits.join(", ")} /></div>
        {rows && <Scatter height={260} xl={axis("strut_width")} yl={axis("depth")} series={[{ name: "Training panels", color: C.grey, points: rows.filter((r) => r.split === "train").map(at) }, { name: "Proposed", color: C.teal, points: p.items.map((i: Dict) => ({ ...at(i.design), id: i.id, tip: <span>{i.why}</span> })) }]} />}
        <Table head={["", "Panel", "Cells", "Size", "Strut", "Depth", "Why"]} rows={p.items.map((i: Dict) => [<input type="checkbox" aria-label={`Approve ${i.id}`} checked={chosen.includes(i.id)} onChange={() => toggle(i.id)} />, i.id, `${i.design.nx} x ${i.design.ny}`, `${show("length", i.design.length, 3)} x ${show("width", i.design.width, 3)}`, show("strut_width", i.design.strut_width, 3), show("depth", i.design.depth, 3), i.why])} />
        <Decide plan={plan} chosen={chosen} does="Approved panels are solved at once. Then train the models again in Model Studio." /></Panel>
      <Panel title="What this rests on"><ul className="plain">{p.assumptions.map((a: string) => <li key={a}>{a}</li>)}</ul></Panel></>}</div></div>;
}

/* ================================================================ Credibility, shown in the Validation Lab */
export function Credibility() {
  const { tick } = useApp(), [r] = useLoad<Dict>(() => api("/credibility"), [tick]);
  if (!r) return <p className="note" role="status">Reading stored comparisons.</p>;
  const rows: unknown[][] = r.models.flatMap((m: Dict) => (m.comparisons.length ? m.comparisons : [null]).map((q: Dict | null, i: number) => [i ? "" : <b>{m.name}</b>, i ? "" : <State name={m.state} states={r.states} />, q ? q.series : "none", q ? q.specimens : "", q && q.error !== null ? signed(q.error) : "", q ? (q.role === "calibration" ? "set the modulus" : q.resolved ? <b className="bad-text">larger than the uncertainty</b> : "within the uncertainty") : ""]));
  return <Panel title="What stands behind each model" note="Computed from the newest stored comparison of every series. The least favourable one decides the state.">{rows.length ? <Table head={["Model", "State", "Compared with", "Specimens", "Error", "Finding"]} rows={rows as React.ReactNode[][]} /> : <Empty title="No comparison stored yet">Compare a series with a model first.</Empty>}
    {!r.panels_tested && <p className="lead gap">No panel under pressure has been tested. <small>Panel results in LATTICE rest on calculations only.</small></p>}
    <States states={r.states} declared={r.declared} /></Panel>;
}
