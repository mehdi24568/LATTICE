import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { api, AppCtx, setUnits, type Ctx, type Design, type Dict, type Job, type Rec } from "./lib";
import { Analyst, DatasetLab, GeometryStudio, OptimizationLab, Overview, PhysicsLab, ReliabilityLab, Reports, Settings, SimulationLab, SurrogateLab } from "./pages";
import "./styles.css";

const PAGES: [string, string, string, () => React.ReactNode][] = [
  ["overview", "Overview", "Projects, verification and recent results", Overview],
  ["geometry", "Geometry", "Define the panel and its material", GeometryStudio],
  ["simulation", "Simulation", "Solve one panel with the frame model", SimulationLab],
  ["dataset", "Dataset", "Sample and solve many designs", DatasetLab],
  ["physics", "Physics", "Train a network on the plate equations", PhysicsLab],
  ["surrogate", "Surrogates", "Compare models on designs they have not seen", SurrogateLab],
  ["reliability", "Reliability", "See where predictions can be trusted", ReliabilityLab],
  ["optimization", "Optimization", "Find feasible trade-offs", OptimizationLab],
  ["reports", "Reports", "Assemble stored evidence", Reports],
  ["analyst", "Analyst", "Explain results in words", Analyst],
  ["settings", "Settings", "Components and storage", Settings],
];
const START: Design = { geometry: { topology: "orthogrid", length: 0.7, width: 0.6, nx: 7, ny: 6, strut_width: 0.004, depth: 0.015 }, material_id: "al6061t6", load: { pressure: 2000, support: "simply_supported" } };

function App() {
  const [page, setPage] = useState(location.hash.slice(1) || "overview"), [meta, setMeta] = useState<Dict | null>(null), [materials, setMaterials] = useState<Dict[]>([]), [error, setError] = useState<string | null>(null);
  const [project, setProject] = useState<Rec | null>(null), [design, setDesign] = useState<Design>(START), [jobs, setJobs] = useState<Job[]>([]), [tick, setTick] = useState(0), [sel, setSel] = useState<Dict<string>>({});
  const fail = useCallback((e: unknown) => setError(e instanceof Error ? e.message : String(e)), []), done = useRef<Set<string> | null>(null), refresh = useCallback(() => setTick((t) => t + 1), []);

  useEffect(() => { api("/meta").then((m) => { setUnits(m.units); setMeta(m); }).catch(fail); }, [fail]);
  useEffect(() => { api("/materials").then(setMaterials).catch(fail); }, [tick, fail]);
  useEffect(() => {
    api<Rec[]>("/records?kind=project").then((p) => { if (p[0]) { setProject(p[0]); setDesign(p[0].summary.design); } }).catch(() => undefined);
    const f = () => setPage(location.hash.slice(1) || "overview");
    addEventListener("hashchange", f);
    return () => removeEventListener("hashchange", f);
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
        if (done.current && [...now].some((x) => !done.current!.has(x))) { setSel({}); refresh(); } // newest result becomes current
        done.current = now;
      } catch { /* the next poll reports recovery; user actions surface their own errors */ }
      if (live) t = window.setTimeout(poll, busy ? 700 : 1800);
    };
    poll();
    return () => { live = false; clearTimeout(t); };
  }, [refresh]);

  const go = useCallback((p: string) => { location.hash = p; document.querySelector("main")?.scrollTo(0, 0); }, []);
  const dirty = !project || JSON.stringify(project.summary.design) !== JSON.stringify(design);
  const ctx = useMemo<Ctx | null>(() => meta && {
    meta, materials, project, design, setDesign, dirty, jobs, tick, refresh, sel, fail, go,
    pick: (k, id) => setSel((s) => ({ ...s, [k]: id })), run: (p, b) => api(p, b),
    openProject: (r) => { setProject(r); setDesign(r.summary.design); refresh(); go("geometry"); },
    saveProject: async () => {
      const body = { name: project?.name ?? `${design.geometry.topology} panel`, description: project?.summary.description ?? "", design };
      setProject(await api(project ? `/projects/${project.id}` : "/projects", body, project ? "PUT" : "POST")); refresh();
    },
  }, [meta, materials, project, design, dirty, jobs, tick, refresh, sel, fail, go]);

  const cur = PAGES.find((p) => p[0] === page) ?? PAGES[0], Page = cur[3], live = jobs.find((j) => j.status === "running");
  return <div className="app"><nav aria-label="Sections">
    <div className="brand"><svg viewBox="0 0 32 32" aria-hidden="true"><path d="M3 3h26v26H3zM3 16h26M16 3v26M3 3l26 26M29 3L3 29" /></svg><b>LATTICE</b></div>
    {PAGES.map(([id, name]) => <a key={id} href={"#" + id} aria-current={id === cur[0] ? "page" : undefined}>{name}</a>)}
    <div className="running" role="status">{live ? <><b>{live.title}</b><progress max={live.total || 1} value={live.done} /></> : <span>No calculation running</span>}</div></nav>
    <main><header className="top"><div><h1>{cur[1]}</h1><p>{cur[2]}</p></div>{project && <span className="proj">{project.name}{dirty && ", unsaved changes"}</span>}</header>
      {error && <div className="error" role="alert"><span>{error}</span><button className="btn quiet" onClick={() => setError(null)}>Dismiss</button></div>}
      {ctx && materials.length > 0 ? <AppCtx.Provider value={ctx}><div className="page" key={cur[0]}><Page /></div></AppCtx.Provider> : !error && <p className="note" role="status">Starting the calculation service.</p>}</main></div>;
}
createRoot(document.getElementById("root")!).render(<App />);
