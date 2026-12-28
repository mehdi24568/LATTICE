import { createContext, useContext, useEffect, useRef, useState, useSyncExternalStore, type ReactNode } from "react";

declare global {
  interface Window {
    lattice?: { token: string; reveal(path: string): Promise<void>; savePdf(reportId: string): Promise<string | null> };
  }
}

export type Dict<T = any> = Record<string, T>;
export type Geometry = { topology: string; length: number; width: number; nx: number; ny: number; strut_width: number; depth: number };
export type Design = { geometry: Geometry; material_id: string; load: { pressure: number; support: string } };
export type Rec = { id: string; kind: string; project: string | null; name: string; created: number; refs: Dict; summary: Dict; body?: Dict };
export type Job = { id: string; kind: string; title: string; status: string; done: number; total: number; note: string;
  result: Dict | null; error: string | null; created: number; started: number | null; finished: number | null };

const headers = (): Dict<string> => (window.lattice ? { "X-Lattice-Token": window.lattice.token } : {});

/** The user's results and the demo are separate databases behind separate addresses. */
export type Space = "mine" | "demo";
let space: Space = "mine";
export const setSpace = (s: Space) => { space = s; };

export async function raw(path: string, body?: unknown, method?: string, where: Space | "app" = space): Promise<Response> {
  let r: Response;
  const file = body instanceof Blob; // measurement files are sent as they are
  try {
    r = await fetch((where === "demo" ? "/api/demo/workspace" : "/api") + path, {
      method: method ?? (body === undefined ? "GET" : "POST"),
      headers: { ...headers(), ...(body === undefined ? {} : { "Content-Type": file ? "application/octet-stream" : "application/json" }) },
      body: body === undefined ? undefined : file ? body : JSON.stringify(body),
    });
  } catch {
    throw new Error("The local calculation service is not responding. Restart LATTICE to reconnect.");
  }
  if (!r.ok) throw new Error((await r.json().catch(() => null))?.error ?? `Request failed (${r.status})`);
  return r;
}
export const api = async <T = any,>(path: string, body?: unknown, method?: string): Promise<T> => (await raw(path, body, method)).json();

/** Requests about the demo itself, or explicitly to the user's own workspace. */
export const appApi = async <T = any,>(path: string, body?: unknown): Promise<T> => (await raw(path, body, undefined, "app")).json();

/* ---------------------------------------------------------------- theme */
export type Theme = "system" | "light" | "dark";
const night = matchMedia("(prefers-color-scheme:dark)"), watchers = new Set<() => void>();
let choice: Theme = "system";
const apply = () => { document.documentElement.dataset.theme = choice === "system" ? (night.matches ? "dark" : "light") : choice; watchers.forEach((f) => f()); };
night.addEventListener("change", apply);
apply();
/** The choice is stored by the calculation service, because the address of this page changes with every start. */
export const loadTheme = () => appApi<{ theme: Theme }>("/preferences").then((p) => { choice = p.theme; apply(); }, () => undefined);
export const saveTheme = async (t: Theme) => { choice = t; apply(); await raw("/preferences", { theme: t }, "PUT", "app"); };
const watch = (f: () => void) => { watchers.add(f); return () => { watchers.delete(f); }; };
export const useDark = () => useSyncExternalStore(watch, () => document.documentElement.dataset.theme === "dark");
export const useTheme = () => useSyncExternalStore(watch, () => choice);

export async function download(path: string, name: string) {
  const url = URL.createObjectURL(await (await raw(path)).blob());
  const a = document.createElement("a");
  a.href = url; a.download = name; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 5000);
}

/* ---------------------------------------------------------------- units */
const DISPLAY: Dict<[number, string]> = { m: [1e3, "mm"], "N/m": [1e-3, "kN/m"], Pa: [1e-3, "kPa"] };
export const LABEL: Dict<string> = {
  length: "Length", width: "Width", nx: "Cells along length", ny: "Cells along width", strut_width: "Strut width", depth: "Depth",
  mass: "Mass", deflection: "Deflection", compliance: "Compliance", strength_index: "Strength index",
  frequency: "Frequency", buckling_load: "Buckling load",
};
let units: Dict<string> = {};
export const setUnits = (u: Dict<string>) => { units = u; };
export const unitOf = (k: string) => (DISPLAY[units[k]] ?? [1, units[k] === "-" ? "" : units[k] ?? ""]) as [number, string];
export const disp = (k: string, v: number) => v * unitOf(k)[0];
export const axis = (k: string) => LABEL[k] + (unitOf(k)[1] ? ` (${unitOf(k)[1]})` : "");
export const num = (v: number | null | undefined, d = 3) =>
  v === null || v === undefined || !isFinite(v) ? "n/a"
    : v !== 0 && (Math.abs(v) >= 1e6 || Math.abs(v) < 1e-3) ? v.toExponential(d - 1) : String(+v.toPrecision(d));
export const show = (k: string, v: number | null | undefined, d = 4) =>
  v === null || v === undefined ? "n/a" : `${num(disp(k, v), d)}${unitOf(k)[1] ? " " + unitOf(k)[1] : ""}`;
export const pct = (v: number | null | undefined, d = 2) => (v === null || v === undefined ? "n/a" : `${(100 * v).toFixed(100 * v >= 100 ? 0 : d)}%`);
export const when = (t: number) => new Date(t * 1000).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
export const secs = (s: number) => (s < 1 ? `${Math.round(s * 1000)} ms` : s < 90 ? `${s.toFixed(1)} s` : `${(s / 60).toFixed(1)} min`);

/* ---------------------------------------------------------------- app context */
export type Ctx = {
  meta: Dict; materials: Dict[]; project: Rec | null; design: Design; setDesign(d: Design): void; dirty: boolean;
  jobs: Job[]; run(path: string, body: unknown): Promise<Job>; tick: number; refresh(): void;
  sel: Dict<string>; pick(kind: string, id: string): void; fail(e: unknown): void; go(page: string): void; openProject(r: Rec): void; saveProject(): Promise<void>;
};
export const AppCtx = createContext<Ctx>(null as never);
export const useApp = () => useContext(AppCtx);

/** Loads on mount and whenever deps change; keeps the previous value while reloading. */
export function useLoad<T>(fn: () => Promise<T> | null, deps: unknown[]): [T | null, string | null, boolean] {
  const [v, set] = useState<T | null>(null), [e, setE] = useState<string | null>(null), [busy, setBusy] = useState(false);
  useEffect(() => {
    let live = true;
    const p = fn();
    if (!p) { set(null); setE(null); return; }
    setBusy(true);
    p.then((x) => { if (live) { set(x); setE(null); } }, (x) => { if (live) setE(String(x.message ?? x)); })
      .finally(() => { if (live) setBusy(false); });
    return () => { live = false; };
  }, deps); // eslint-disable-line react-hooks/exhaustive-deps
  return [v, e, busy];
}
export const useRecords = (kind: string) => {
  const { tick } = useApp();
  return useLoad<Rec[]>(() => api(`/records?kind=${kind}`), [kind, tick])[0];
};
export const useRecord = (id: string | undefined) => {
  const { tick } = useApp();
  return useLoad<Rec>(() => (id ? api(`/records/${id}`) : null), [id, tick])[0];
};

/* ---------------------------------------------------------------- controls */
export function Panel({ title, note, actions, children, className = "" }: { title?: ReactNode; note?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string }) {
  return <section className={"panel " + className}>
    {(title || actions) && <header><div>{title && <h2>{title}</h2>}{note && <p className="note">{note}</p>}</div>{actions && <div className="actions">{actions}</div>}</header>}
    {children}
  </section>;
}
export const Empty = ({ title, children, action }: { title: string; children: ReactNode; action?: ReactNode }) =>
  <div className="empty"><h3>{title}</h3><p>{children}</p>{action}</div>;

export function Num({ label, value, onChange, unit, scale = 1, step, min, max, int }: {
  label: string; value: number; onChange(v: number): void; unit?: string; scale?: number; step?: number; min?: number; max?: number; int?: boolean }) {
  const [text, setText] = useState(num(value * scale, 6)), focus = useRef(false);
  useEffect(() => { if (!focus.current) setText(num(value * scale, 6)); }, [value, scale]);
  const v = Number(text.replace(",", "."));
  const bad = text.trim() === "" || !isFinite(v) || (min !== undefined && v < min * scale * (1 - 1e-9)) || (max !== undefined && v > max * scale * (1 + 1e-9)) || (int && !Number.isInteger(v));
  const commit = (t: string) => {
    setText(t);
    const x = Number(t.replace(",", "."));
    if (t.trim() !== "" && isFinite(x) && (min === undefined || x >= min * scale * (1 - 1e-9)) && (max === undefined || x <= max * scale * (1 + 1e-9)) && (!int || Number.isInteger(x))) onChange(x / scale);
  };
  const range = min !== undefined && max !== undefined ? `${num(min * scale)} to ${num(max * scale)}` : "";
  return <label className="field"><span>{label}</span>
    <span className={"input" + (bad ? " bad" : "")}>
      <input inputMode="decimal" value={text} aria-invalid={bad} onFocus={() => { focus.current = true; }} onBlur={() => { focus.current = false; if (bad) setText(num(value * scale, 6)); }}
        onChange={(e) => commit(e.target.value)}
        onKeyDown={(e) => {
          if (e.key !== "ArrowUp" && e.key !== "ArrowDown") return;
          e.preventDefault();
          const s = step ?? (int ? 1 : Math.pow(10, Math.floor(Math.log10(Math.abs(v) || 1)) - 1));
          commit(String(+(v + (e.key === "ArrowUp" ? s : -s)).toPrecision(8)));
        }} />
      {unit && <em>{unit}</em>}</span>
    {bad && <small role="alert">{range ? `Enter ${int ? "a whole number, " : ""}${range}` : "Enter a number"}</small>}
  </label>;
}
export const Select = ({ label, value, onChange, options }: { label: string; value: string; onChange(v: string): void; options: [string, string][] }) =>
  <label className="field"><span>{label}</span><select value={value} onChange={(e) => onChange(e.target.value)}>
    {options.map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select></label>;
export const Tabs = ({ value, onChange, options, label }: { value: string; onChange(v: string): void; options: [string, string][]; label: string }) =>
  <div className="tabs" role="group" aria-label={label}>{options.map(([v, t]) =>
    <button key={v} aria-pressed={v === value} onClick={() => onChange(v)}>{t}</button>)}</div>;
export function Button({ onClick, children, kind = "", disabled, title }: { onClick(): unknown; children: ReactNode; kind?: string; disabled?: boolean; title?: string }) {
  const [busy, setBusy] = useState(false), { fail } = useApp();
  return <button className={"btn " + kind} title={title} disabled={disabled || busy} aria-busy={busy} onClick={async () => {
    setBusy(true);
    try { await onClick(); } catch (e) { fail(e); } finally { setBusy(false); }
  }}>{children}</button>;
}
/** Says whether a stored result was shipped with the demo or calculated on this computer. */
export function Origin({ rec, seconds }: { rec: Rec | null | undefined; seconds?: number }) {
  if (!rec) return null;
  const p = rec.summary.precomputed;
  return p ? <span className="origin pre" title={`Calculated on ${p.date} with LATTICE ${p.version} (${p.computer}) and shipped with the demo.`}>Precomputed, {p.date}</span>
    : <span className="origin live" title={rec.id}>Calculated on this computer{seconds !== undefined && ` in ${secs(seconds)}`}</span>;
}
export const Slider = ({ label, value, min, max, step, onChange, text }: { label: string; value: number; min: number; max: number; step: number; onChange(v: number): void; text: string }) =>
  <label className="slider"><span>{label}<b>{text}</b></span><input type="range" min={min} max={max} step={step} value={value} aria-valuetext={text} onChange={(e) => onChange(+e.target.value)} /></label>;
export const Stat = ({ label, value, sub }: { label: string; value: ReactNode; sub?: ReactNode }) =>
  <div className="stat"><span>{label}</span><strong>{value}</strong>{sub && <small>{sub}</small>}</div>;
export const Table = ({ head, rows, onRow, active }: { head: ReactNode[]; rows: ReactNode[][]; onRow?(i: number): void; active?: number }) =>
  <div className="scroll"><table><thead><tr>{head.map((h, i) => <th key={i}>{h}</th>)}</tr></thead><tbody>
    {rows.map((r, i) => <tr key={i} className={(onRow ? "pickable" : "") + (i === active ? " active" : "")} onClick={onRow && (() => onRow(i))}
      tabIndex={onRow ? 0 : undefined} onKeyDown={onRow && ((e) => { if (e.key === "Enter") onRow(i); })}>{r.map((c, j) => <td key={j}>{c}</td>)}</tr>)}</tbody></table></div>;
export const Warn = ({ items }: { items: string[] }) => items.length ? <ul className="warn">{items.map((w, i) => <li key={i}>{w[0].toUpperCase() + w.slice(1)}.</li>)}</ul> : null;

export function JobBar({ kinds }: { kinds: string[] }) {
  const { jobs, fail } = useApp();
  const live = jobs.filter((j) => kinds.includes(j.kind) && ["queued", "running"].includes(j.status));
  const last = jobs.find((j) => kinds.includes(j.kind));
  return <>{live.map((j) => <div className="job" key={j.id} role="status">
    <div><b>{j.title}</b><span>{j.status === "queued" ? "Waiting for the current calculation" : j.note || `${j.done} of ${j.total}`}</span></div>
    <progress max={j.total || 1} value={j.done} />
    <button className="btn quiet" onClick={() => api(`/jobs/${j.id}/cancel`, {}).catch(fail)}>Cancel</button></div>)}
    {!live.length && last?.status === "failed" && <div className="job failed" role="alert"><div><b>{last.title} failed</b><span>{last.error}</span></div></div>}</>;
}
export function Picker({ kind, label }: { kind: string; label: string }) {
  const list = useRecords(kind), { sel, pick } = useApp();
  if (!list?.length) return null;
  return <Select label={label} value={sel[kind] ?? list[0].id} onChange={(v) => pick(kind, v)} options={list.map((r) => [r.id, `${r.name}, ${when(r.created)}`])} />;
}
/** Selected record of a kind, or the newest one. */
export function useCurrent(kind: string): Rec | null {
  const list = useRecords(kind), { sel } = useApp();
  return useRecord(list?.length ? (list.some((r) => r.id === sel[kind]) ? sel[kind] : list[0].id) : undefined);
}
