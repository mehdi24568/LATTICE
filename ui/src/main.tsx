import { Component, Fragment, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { Demo } from "./demo";
import { api, appApi, AppCtx, loadTheme, setSpace, setUnits, type Ctx, type Design, type Dict, type Job, type Rec, type Space } from "./lib";
import { Analyst, DatasetLab, GeometryStudio, OptimizationLab, Overview, PhysicsLab, ReliabilityLab, Reports, Settings, SimulationLab } from "./pages";
import { ModelStudio, Planner } from "./studio";
import { ValidationLab } from "./validation";
import { Viewer } from "./viewer";
import "./styles.css";

/** Pages by workflow: [group, [id, name, purpose, view]]. A group without a name has no heading. */
const GROUPS: [string, [string, string, string, () => React.ReactNode][]][] = [
  ["", [["overview", "Overview", "Projects, verification and recent results", Overview]]],
  ["Design", [["geometry", "Geometry", "Define the panel and its material", GeometryStudio],
    ["simulation", "Simulation", "Solve one panel with the frame model", SimulationLab]]],
  ["Learn", [["dataset", "Dataset", "Sample and solve many designs", DatasetLab],
    ["physics", "Physics network", "Train a network on the plate equations", PhysicsLab],
    ["surrogate", "Model Studio", "Train, compare and question models that imitate the frame model", ModelStudio],
    ["reliability", "Reliability", "See where predictions can be trusted", ReliabilityLab]]],
  ["Decide", [["optimization", "Optimization", "Find feasible trade-offs", OptimizationLab],
    ["validation", "Validation Lab", "Compare predictions with specimens that were really tested", ValidationLab],
    ["experiment", "Experiment Planner", "Choose the next test or simulation by what it would teach", Planner]]],
  ["Report", [["reports", "Reports", "Assemble stored evidence", Reports],
    ["analyst", "Analyst", "Explain results in words", Analyst]]],
  ["", [["settings", "Settings", "Appearance, components and storage", Settings]]],
];
const PAGES = GROUPS.flatMap(([, p]) => p);
const START: Design = { geometry: { topology: "orthogrid", length: 0.7, width: 0.6, nx: 7, ny: 6, strut_width: 0.004, depth: 0.015 }, material_id: "al6061t6", load: { pressure: 2000, support: "simply_supported" } };

const Mark = () => <svg viewBox="0 0 32 32" aria-hidden="true"><path d="M3 3h26v26H3zM3 16h26M16 3v26M3 3l26 26M29 3L3 29" /></svg>;
const go = (p: string) => { location.hash = p; document.querySelector("main")?.scrollTo(0, 0); };

/** Loads one workspace (the user's or the demo) and follows its background calculations. */
function useWorkspace() {
  const [meta, setMeta] = useState<Dict | null>(null), [materials, setMaterials] = useState<Dict[]>([]), [error, setError] = useState<string | null>(null), [empty, setEmpty] = useState<boolean | null>(null);
  const [project, setProject] = useState<Rec | null>(null), [design, setDesign] = useState<Design>(START), [jobs, setJobs] = useState<Job[]>([]), [tick, setTick] = useState(0), [sel, setSel] = useState<Dict<string>>({});
  const fail = useCallback((e: unknown) => setError(e instanceof Error ? e.message : String(e)), []), done = useRef<Set<string> | null>(null), refresh = useCallback(() => setTick((t) => t + 1), []);

  useEffect(() => { api("/meta").then((m) => { setUnits(m.units); setMeta(m); }).catch(fail); }, [fail]);
  useEffect(() => { api("/materials").then(setMaterials).catch(fail); }, [tick, fail]);
  useEffect(() => {
    api<Rec[]>("/records?limit=1000").then((r) => {
      const p = r.find((x) => x.kind === "project");
      if (p) { setProject(p); setDesign(p.summary.design); }
      setEmpty(!r.length);
    }).catch(() => setEmpty(false));
  }, []);
  useEffect(() => {
    let t: number, live = true;
    const poll = async () => {
      let busy = false;
      try {
        const j = await api<Job[]>("/jobs?limit=60");
        if (!live) return;
        setJobs(j);
        busy = j.some((x) => x.status === "queued" || x.status === "running");
        const now = new Set(j.filter((x) => x.status === "done").map((x) => x.id));
        const fresh = done.current ? j.filter((x) => x.status === "done" && !done.current!.has(x.id)).map((x) => x.kind) : [];
        // The newest result of the finished kind becomes current. Other choices, such as the dataset, stay as they are.
        if (fresh.length) { setSel((s) => Object.fromEntries(Object.entries(s).filter(([k]) => !fresh.includes(k)))); refresh(); }
        done.current = now;
      } catch { /* the next poll reports recovery; user actions surface their own errors */ }
      if (live) t = window.setTimeout(poll, busy ? 700 : 1800);
    };
    poll();
    return () => { live = false; clearTimeout(t); };
  }, [refresh]);

  const dirty = !project || JSON.stringify(project.summary.design) !== JSON.stringify(design);
  const ctx = useMemo<Ctx | null>(() => meta && {
    meta, materials, project, design, setDesign, dirty, jobs, tick, refresh, sel, fail, go,
    pick: (k, id) => setSel((s) => ({ ...s, [k]: id })), run: (p, b) => api(p, b),
    openProject: (r) => { setProject(r); setDesign(r.summary.design); refresh(); go("geometry"); },
    saveProject: async () => {
      const body = { name: project?.name ?? `${design.geometry.topology} panel`, description: project?.summary.description ?? "", design };
      setProject(await api(project ? `/projects/${project.id}` : "/projects", body, project ? "PUT" : "POST")); refresh();
    },
  }, [meta, materials, project, design, dirty, jobs, tick, refresh, sel, fail]);
  return { ctx: materials.length && empty !== null ? ctx : null, error, setError, empty, jobs, project, dirty };
}

const HERO = { topology: "trigrid", length: 0.7, width: 0.6, nx: 6, ny: 5, strut_width: 0.004, depth: 0.012 };
function Welcome({ skip }: { skip(): void }) {
  return <div className="welcome"><div className="pitch"><div className="brand"><Mark /><b>LATTICE</b></div>
    <h1>Design a light, stiff panel, and see which predictions hold up.</h1>
    <p>The demo follows one carbon-fibre lattice panel from a first guess to a checked design. You solve it, compare models that learned from 360 solved panels, search for better designs and export the result.</p>
    <div className="choices"><button className="btn primary big" onClick={() => go("demo/design")}>Start demo</button><button className="btn big" onClick={() => go("validation")}>Compare with real tests</button><button className="btn big" onClick={skip}>Open an empty workspace</button></div>
    <p className="note">The demo takes about five minutes and uses calculated data only. The real tests are published measurements on 3D-printed PLA. LATTICE runs on this computer, needs no account or internet connection, and keeps the demo apart from your projects.</p></div>
    <Viewer geometry={HERO} height="100%" laminate support="simply_supported" bare /></div>;
}

function App({ page, space }: { page: string; space: Space }) {
  const { ctx, error, setError, empty, jobs, project, dirty } = useWorkspace(), [skipped, setSkipped] = useState(false);
  const cur = PAGES.find((p) => p[0] === page) ?? PAGES[0], Page = cur[3], live = jobs.find((j) => j.status === "running");
  if (space === "mine" && empty && !skipped && cur === PAGES[0] && !error) return <Welcome skip={() => setSkipped(true)} />;
  return <div className={space === "demo" ? "app borrowed" : "app"}><nav aria-label="Sections">
    <div className="brand"><Mark /><b>LATTICE</b></div>
    <a className="todemo" href="#demo/design">{space === "demo" ? "Back to guided demo" : "Guided demo"}</a>
    {GROUPS.map(([group, pages], i) => <Fragment key={i}>{group && <h2>{group}</h2>}{pages.map(([id, name]) => <a key={id} href={"#" + id} aria-current={id === cur[0] ? "page" : undefined}>{name}</a>)}</Fragment>)}
    <div className="running" role="status">{live ? <><b>{live.title}</b><progress max={live.total || 1} value={live.done} /></> : <span>No calculation running</span>}</div></nav>
    <main>{space === "demo" && <div className="spacebar"><span><b>Demo workspace.</b> This is the example study. Your own projects are stored separately.</span><a className="btn" href="#mine">Go to my workspace</a></div>}
      <header className="top"><div><h1>{cur[1]}</h1><p>{cur[2]}</p></div>{project && <span className="proj">{project.name}{dirty && ", unsaved changes"}</span>}</header>
      {error && <div className="error" role="alert"><span>{error}</span><button className="btn quiet" onClick={() => setError(null)}>Dismiss</button></div>}
      {ctx ? <AppCtx.Provider value={ctx}><div className="page" key={cur[0]}><Page /></div></AppCtx.Provider> : !error && <p className="note" role="status">Starting the calculation service.</p>}</main></div>;
}

function Guided({ step }: { step: string }) {
  const { ctx, error, setError } = useWorkspace();
  return <>{error && <div className="error floating" role="alert"><span>{error}</span><button className="btn quiet" onClick={() => setError(null)}>Dismiss</button></div>}
    {ctx && <AppCtx.Provider value={ctx}><Demo step={step} /></AppCtx.Provider>}</>;
}

/** #demo/<step> is the guided demo. #explore opens the full application on the demo's data and #mine on the user's. */
function Root() {
  const [hash, setHash] = useState(location.hash.slice(1)), [ready, setReady] = useState(false), [error, setError] = useState<string | null>(null), [run, setRun] = useState(0), inDemo = useRef(false);
  useEffect(() => { const f = () => setHash(location.hash.slice(1)); addEventListener("hashchange", f); return () => removeEventListener("hashchange", f); }, []);
  const [area, sub] = hash.split("/");
  if (area === "demo" || area === "explore") inDemo.current = true;
  if (area === "mine" || area === "") inDemo.current = false;
  const space: Space = inDemo.current ? "demo" : "mine";
  setSpace(space); // before any child sends a request
  useEffect(() => {
    if (space !== "demo" || ready) return;
    setError(null);
    appApi("/demo/start", {}).then(() => setReady(true), (e) => setError(e.message));
  }, [space, ready, run]);
  if (space === "demo" && !ready) return <div className="wait"><div className="brand"><Mark /><b>LATTICE</b></div>{error
    ? <><p role="alert">The demo could not start. {error}</p><div><button className="btn" onClick={() => setRun(run + 1)}>Try again</button> <a className="btn" href="#mine">Go to my workspace</a></div></>
    : <p role="status">Preparing the demo workspace.</p>}</div>;
  if (area === "demo") return <Guided step={sub || "design"} />;
  return <App key={space} space={space} page={["explore", "mine", ""].includes(area) ? sub || "overview" : area} />;
}
/** A fault in one view must not leave an empty window. Stored results are not affected by it. */
class Guard extends Component<{ children: React.ReactNode }, { fault: string | null }> {
  state = { fault: null };
  static getDerivedStateFromError(e: unknown) { return { fault: e instanceof Error ? e.message : String(e) }; }
  render() {
    if (this.state.fault === null) return this.props.children;
    return <div className="wait"><p role="alert">This view stopped because of a fault in LATTICE. Your results are stored and safe. ({this.state.fault})</p><div><button className="btn" onClick={() => location.reload()}>Reload</button></div></div>;
  }
}
void loadTheme();
createRoot(document.getElementById("root")!).render(<Guard><Root /></Guard>);
