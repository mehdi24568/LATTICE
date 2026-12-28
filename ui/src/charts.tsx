import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { num } from "./lib";

/** Categorical slots, in fixed order. Each theme has its own steps, both checked for colour-blind separation across all pairs. */
export const C = { teal: "var(--c-teal)", brass: "var(--c-brass)", indigo: "var(--c-indigo)", rust: "var(--c-rust)", grey: "var(--c-grey)" };
const RAMP = ["#e8efe9", "#b9d6d2", "#7fb8b9", "#43949d", "#1b6b79", "#0e3b43"];
const DIV = ["#b8503a", "#dba28f", "#eeeae0", "#8dbfc4", "#0e7480"];
const mix = (stops: string[], t: number) => {
  const x = Math.min(1, Math.max(0, isFinite(t) ? t : 0)) * (stops.length - 1), i = Math.min(Math.floor(x), stops.length - 2), f = x - i;
  const p = (h: string) => [1, 3, 5].map((k) => parseInt(h.slice(k, k + 2), 16));
  const a = p(stops[i]), b = p(stops[i + 1]);
  return `rgb(${a.map((v, k) => Math.round(v + (b[k] - v) * f)).join(",")})`;
};
export const seq = (t: number) => mix(RAMP, t);
export const div = (t: number) => mix(DIV, (t + 1) / 2);

function useWidth(): [React.RefObject<HTMLDivElement | null>, number] {
  const ref = useRef<HTMLDivElement>(null), [w, set] = useState(560);
  useLayoutEffect(() => { // measured before the first paint, so a chart is never drawn wider than its panel
    const o = new ResizeObserver(([e]) => set(Math.max(220, e.contentRect.width)));
    if (ref.current) { set(Math.max(220, ref.current.getBoundingClientRect().width)); o.observe(ref.current); }
    return () => o.disconnect();
  }, []);
  return [ref, w];
}
type Scale = { (v: number): number; ticks: number[] };
function scale(vals: number[], r0: number, r1: number, log = false, pad = 0.04): Scale {
  const ok = vals.filter((v) => isFinite(v) && (!log || v > 0));
  let lo = Math.min(...ok), hi = Math.max(...ok);
  if (!ok.length) { lo = log ? 1 : 0; hi = log ? 10 : 1; }
  const T = log ? Math.log10 : (v: number) => v;
  let a = T(lo), b = T(hi);
  if (a === b) { a -= 0.5; b += 0.5; }
  const m = (b - a) * pad; a -= m; b += m;
  const f = ((v: number) => r0 + ((T(v) - a) / (b - a)) * (r1 - r0)) as Scale;
  const ticks: number[] = [];
  if (log) {
    for (let e = Math.floor(a); e <= Math.ceil(b); e++) for (const k of b - a > 2.5 ? [1] : b - a > 1.2 ? [1, 3] : [1, 2, 5]) { const v = k * 10 ** e; if (T(v) >= a && T(v) <= b) ticks.push(v); }
    while (ticks.length > 7) for (let i = ticks.length - 2; i > 0; i -= 2) ticks.splice(i, 1);
  } else {
    const raw = (b - a) / 5, p = 10 ** Math.floor(Math.log10(raw)), s = [1, 2, 5, 10].map((k) => k * p).find((k) => k >= raw)!;
    for (let v = Math.ceil(a / s) * s; v <= b + 1e-12; v += s) ticks.push(Math.abs(v) < s / 1e6 ? 0 : v);
  }
  f.ticks = ticks;
  return f;
}
type Tip = { x: number; y: number; body: ReactNode } | null;
const TipBox = ({ tip, w }: { tip: Tip; w: number }) => tip && <div className="tip" style={{ left: Math.min(tip.x + 12, w - 190), top: Math.max(0, tip.y - 14) }}>{tip.body}</div>;
export const Legend = ({ items }: { items: { name: string; color: string; dash?: boolean }[] }) =>
  <div className="legend">{items.map((i) => <span key={i.name}><i style={{ background: i.dash ? `repeating-linear-gradient(90deg,${i.color} 0 5px,transparent 5px 8px)` : i.color }} />{i.name}</span>)}</div>;

function Axes({ x, y, W, H, L, B, T, xl, yl }: { x: Scale; y: Scale; W: number; H: number; L: number; B: number; T: number; xl: string; yl: string }) {
  return <g className="axes">
    {y.ticks.map((t) => <g key={t}><line x1={L} x2={W - 10} y1={y(t)} y2={y(t)} /><text x={L - 7} y={y(t) + 4} textAnchor="end">{num(t)}</text></g>)}
    {x.ticks.map((t) => <text key={t} x={x(t)} y={H - B + 17} textAnchor="middle">{num(t)}</text>)}
    <path d={`M${L} ${H - B}H${W - 10}`} />
    <text className="name" x={(L + W) / 2} y={H - 5} textAnchor="middle">{xl}</text>
    <text className="name" x={L - 48} y={T - 9}>{yl}</text></g>;
}

export type Point = { x: number; y: number; id?: string; tip?: ReactNode; lo?: number | null; hi?: number | null };
export type Series = { name: string; color: string; points: Point[]; ring?: boolean };
export type Pick = { id: string; label: string; color: string };
export function Scatter({ series, xl, yl, log = false, identity, zero, height = 300, onPick, active, picks = [], limit, extent = [] }: {
  series: Series[]; xl: string; yl: string; log?: boolean; identity?: boolean; zero?: boolean; height?: number; onPick?(id: string): void; active?: string;
  picks?: Pick[]; limit?: { y: number; label: string }; extent?: Point[] }) { // extent: points that only set the axis range
  const [ref, W] = useWidth(), [tip, setTip] = useState<Tip>(null), L = 60, B = 40, T = 26, H = height;
  const all = [...series.flatMap((s) => s.points), ...extent], xs = all.map((p) => p.x), ys = all.map((p) => p.y);
  const both = identity ? [...xs, ...ys] : null;
  const x = scale(both ?? xs, L, W - 14, log), y = scale(both ?? (zero ? [...ys, 0] : ys), H - B, T, log);
  return <div className="chart" ref={ref}>
    {series.length > 1 && <Legend items={series} />}
    <svg width={W} height={H} onMouseLeave={() => setTip(null)}>
      <Axes {...{ x, y, W, H, L, B, T, xl, yl }} />
      {limit && <><rect x={L} y={T} width={Math.max(0, W - 10 - L)} height={Math.max(0, y(limit.y) - T)} fill="var(--bad-bg)" opacity={0.75} /><line x1={L} x2={W - 10} y1={y(limit.y)} y2={y(limit.y)} stroke="var(--bad)" strokeWidth={1.5} /><text x={W - 16} y={y(limit.y) - 7} textAnchor="end">{limit.label}</text></>}
      {both && all.length > 0 && <line className="ref" x1={x(Math.min(...both))} y1={y(Math.min(...both))} x2={x(Math.max(...both))} y2={y(Math.max(...both))} />}
      {zero && <line className="ref" x1={L} x2={W - 10} y1={y(0)} y2={y(0)} />}
      {series.map((s) => <g key={s.name}>{s.points.map((p, i) => {
        const on = active !== undefined && p.id === active;
        return <g key={i}>{p.lo != null && p.hi != null && p.lo > 0 && <line x1={x(p.x)} x2={x(p.x)} y1={Math.min(y(p.lo), H - B)} y2={Math.max(y(p.hi), T)} stroke={s.color} strokeOpacity={0.35} strokeWidth={2} />}
          <circle cx={x(p.x)} cy={y(p.y)} r={on ? 7 : 4} fill={s.ring ? "var(--card)" : s.color} stroke={on ? "var(--ink)" : s.ring ? s.color : "var(--card)"} strokeWidth={s.ring || on ? 2 : 1} />
          <circle cx={x(p.x)} cy={y(p.y)} r={11} fill="transparent" style={{ cursor: onPick && p.id ? "pointer" : undefined }}
            onMouseEnter={() => setTip({ x: x(p.x), y: y(p.y), body: <><b>{s.name}{p.id ? ` ${p.id}` : ""}</b>{p.tip ?? <span>{num(p.x, 4)}, {num(p.y, 4)}</span>}</> })}
            onClick={() => onPick && p.id && onPick(p.id)} /></g>;
      })}</g>)}
      {picks.map((k) => { const p = series.flatMap((s) => s.points).find((q) => q.id === k.id); return p && <g key={k.label} pointerEvents="none"><circle cx={x(p.x)} cy={y(p.y)} r={11} fill={k.color} stroke="var(--card)" strokeWidth={2} /><text x={x(p.x)} y={y(p.y) + 4} textAnchor="middle" style={{ fill: "var(--badge)", fontWeight: 600 }}>{k.label}</text></g>; })}
    </svg><TipBox tip={tip} w={W} /></div>;
}

export type Line = { name: string; color: string; y: (number | null)[]; dash?: boolean; band?: [number | null, number | null][]; dots?: boolean };
export function Lines({ x: xv, lines, xl, yl, logX, logY, height = 280, shade, shadeLabel, mark }: {
  x: number[]; lines: Line[]; xl: string; yl: string; logX?: boolean; logY?: boolean; height?: number; shade?: [number, number]; shadeLabel?: string; mark?: number }) {
  const [ref, W] = useWidth(), [at, setAt] = useState<number | null>(null), L = 60, B = 40, T = 26, H = height;
  const ys = lines.flatMap((l) => [...l.y, ...(l.band?.flat() ?? [])]).filter((v): v is number => v !== null);
  const x = scale(xv, L, W - 14, logX, 0.02), y = scale(ys, H - B, T, logY);
  const ok = (v: number | null | undefined): v is number => v !== null && v !== undefined && isFinite(v) && (!logY || v > 0);
  const path = (v: (number | null)[]) => v.map((q, i) => (ok(q) ? `${i && ok(v[i - 1]) ? "L" : "M"}${x(xv[i]).toFixed(1)} ${y(q).toFixed(1)}` : "")).join("");
  return <div className="chart" ref={ref}>{lines.length > 1 && <Legend items={lines} />}
    <svg width={W} height={H} onMouseLeave={() => setAt(null)} onMouseMove={(e) => {
      const px = e.clientX - e.currentTarget.getBoundingClientRect().left;
      let b = 0; xv.forEach((v, i) => { if (Math.abs(x(v) - px) < Math.abs(x(xv[b]) - px)) b = i; }); setAt(b);
    }}>
      {shade && <><rect x={x(shade[0])} width={Math.max(0, x(shade[1]) - x(shade[0]))} y={T} height={H - B - T} fill="var(--range)" />
        <text className="shade" x={x(shade[0]) + 6} y={T + 14}>{shadeLabel}</text></>}
      <Axes {...{ x, y, W, H, L, B, T, xl, yl }} />
      {lines.map((l) => <g key={l.name}>
        {l.band && l.band.every(([a, b]) => ok(a) && ok(b)) && <path fill={l.color} fillOpacity={0.16} d={"M" + l.band.map(([, b], i) => `${x(xv[i])} ${y(b!)}`).join("L") + "L" + l.band.map(([a], i) => `${x(xv[i])} ${y(a!)}`).reverse().join("L") + "Z"} />}
        <path d={path(l.y)} fill="none" stroke={l.color} strokeWidth={2} strokeDasharray={l.dash ? "5 4" : undefined} strokeLinejoin="round" />
        {l.dots && l.y.map((v, i) => ok(v) && <circle key={i} cx={x(xv[i])} cy={y(v)} r={4} fill={l.color} stroke="var(--card)" />)}</g>)}
      {mark !== undefined && <><line x1={x(mark)} x2={x(mark)} y1={T} y2={H - B} stroke="var(--ink)" strokeWidth={1.5} /><path d={`M${x(mark) - 6} ${T - 2}h12l-6 8z`} fill="var(--ink)" /></>}
      {at !== null && xv[at] !== undefined && <line className="cross" x1={x(xv[at])} x2={x(xv[at])} y1={T} y2={H - B} />}
    </svg>
    <TipBox w={W} tip={at === null || xv[at] === undefined ? null : { x: x(xv[at]), y: 40, body: <><b>{xl}: {num(xv[at], 4)}</b>{lines.map((l) => <span key={l.name}><i style={{ background: l.color }} />{l.name}: {num(l.y[at], 4)}</span>)}</> }} /></div>;
}

export type Curve = { name: string; color: string; points: [number, number][]; bold?: boolean; dash?: boolean; dots?: boolean };
/** Curves that each have their own x values, such as test records. Hovering names the nearest curve. */
export function Curves({ curves, xl, yl, height = 280, zero, band, legend, ticks }: {
  curves: Curve[]; xl: string; yl: string; height?: number; zero?: boolean; band?: { color: string; points: [number, number][] }; legend?: { name: string; color: string; dash?: boolean }[]; ticks?: string[] }) {
  const [ref, W] = useWidth(), [tip, setTip] = useState<Tip>(null), [hot, setHot] = useState<string | null>(null), L = 60, B = 40, T = 26, H = height;
  const all = [...curves.flatMap((c) => c.points), ...(band?.points ?? [])], x = scale(all.map((p) => p[0]), L, W - 14, false, 0.02), y = scale([...all.map((p) => p[1]), ...(zero ? [0] : [])], H - B, T);
  if (ticks) x.ticks = [];
  const d = (p: [number, number][]) => "M" + p.map(([a, b]) => `${x(a).toFixed(1)} ${y(b).toFixed(1)}`).join("L"), lit = [...curves].sort((a, b) => +!!a.bold - +!!b.bold || +(a.name === hot) - +(b.name === hot));
  return <div className="chart" ref={ref}>{legend && legend.length > 1 && <Legend items={legend} />}
    <svg width={W} height={H} onMouseLeave={() => { setTip(null); setHot(null); }} onMouseMove={(e) => {
      const r = e.currentTarget.getBoundingClientRect(), px = e.clientX - r.left, py = e.clientY - r.top;
      let best = 1600, t: Tip = null, n: string | null = null; // within 40 pixels
      for (const c of curves) for (const [a, b] of c.points) { const q = (x(a) - px) ** 2 + (y(b) - py) ** 2; if (q < best) { best = q; n = c.name; t = { x: x(a), y: y(b), body: <><b>{c.name}</b><span>{ticks ? "" : `${xl}: ${num(a, 4)}`}</span><span>{yl}: {num(b, 4)}</span></> }; } }
      setTip(t); setHot(n);
    }}>
      <Axes {...{ x, y, W, H, L, B, T, xl, yl }} />
      {ticks?.map((t, i) => <text key={t} x={x(i + 1)} y={H - B + 17} textAnchor="middle">{t}</text>)}
      {band && <path d={d(band.points) + "Z"} fill={band.color} fillOpacity={0.16} />}
      {zero && <line className="ref" x1={L} x2={W - 10} y1={y(0)} y2={y(0)} />}
      {lit.map((c) => c.dots ? <g key={c.name}>{c.points.map(([a, b], i) => <circle key={i} cx={x(a)} cy={y(b)} r={5} fill={c.color} stroke="var(--card)" strokeWidth={2} />)}</g>
        : c.points.length > 0 && <path key={c.name} d={d(c.points)} fill="none" stroke={c.color} strokeWidth={c.bold ? 2.4 : 1.4} strokeOpacity={c.bold || c.name === hot || !hot ? 0.95 : 0.35} strokeDasharray={c.dash ? "6 4" : undefined} strokeLinejoin="round" />)}
      {tip && <circle cx={tip.x} cy={tip.y} r={4} fill="var(--ink)" />}
    </svg><TipBox tip={tip} w={W} /></div>;
}

export function Bars({ rows, xl, log, fmt = (v) => num(v) }: { rows: { name: string; value: number; color: string; note?: string }[]; xl: string; log?: boolean; fmt?(v: number): string }) {
  const [ref, W] = useWidth(), L = Math.min(170, W * 0.36), rh = 26, H = rows.length * rh + 28;
  const pos = rows.map((r) => r.value).filter((v) => v > 0), hi = Math.max(...pos, 1e-12), lo = Math.min(...pos, hi);
  const w = (v: number) => (v <= 0 ? 0 : log ? (Math.log10(v / lo) + 0.15) / (Math.log10(hi / lo) + 0.15) : v / hi) * (W - L - 76);
  return <div className="chart" ref={ref}><svg width={W} height={H} role="img" aria-label={xl}>
    {rows.map((r, i) => <g key={r.name}><title>{`${r.name}: ${fmt(r.value)}${r.note ? ", " + r.note : ""}`}</title>
      <text x={L - 8} y={i * rh + 17} textAnchor="end">{r.name}</text>
      <path d={`M${L} ${i * rh + 5}h${Math.max(0, w(r.value) - 4)}q4 0 4 4v8q0 4 -4 4h-${Math.max(0, w(r.value) - 4)}z`} fill={r.color} />
      <text className="val" x={L + w(r.value) + 7} y={i * rh + 17}>{fmt(r.value)}</text></g>)}
    <text className="name" x={L} y={H - 6}>{xl}{log ? ", log scale" : ""}</text></svg></div>;
}

/** One value per row with its interval, against a reference line. Intervals that leave the plot end in an arrow. */
export function Dots({ rows, xl, mark }: { rows: { name: string; value: number; lo?: number; hi?: number; color: string }[]; xl: string; mark?: { value: number; label: string } }) {
  const [ref, W] = useWidth(), [tip, setTip] = useState<Tip>(null), L = Math.min(220, W * 0.36), rh = 26, T = 24, B = 40, H = rows.length * rh + T + B, all = [...rows.map((r) => r.value), ...(mark ? [mark.value] : [])];
  const span = Math.max(...all) - Math.min(...all) || Math.abs(all[0]) * 0.1 || 1, x = scale([Math.min(...all) - 0.35 * span, Math.max(...all) + 0.35 * span], L, W - 14, false, 0), [a, b] = [L + 2, W - 14];
  return <div className="chart" ref={ref}><svg width={W} height={H} role="img" aria-label={xl} onMouseLeave={() => setTip(null)}>
    <g className="axes">{x.ticks.map((t) => <g key={t}><line x1={x(t)} x2={x(t)} y1={T} y2={H - B} /><text x={x(t)} y={H - B + 17} textAnchor="middle">{num(t)}</text></g>)}<path d={`M${L} ${H - B}H${W - 14}`} /><text className="name" x={(L + W) / 2} y={H - 5} textAnchor="middle">{xl}</text></g>
    {mark && <><line x1={x(mark.value)} x2={x(mark.value)} y1={T - 4} y2={H - B} stroke="var(--ink)" strokeWidth={1.5} /><text className="name" x={x(mark.value)} y={T - 9} textAnchor="middle">{mark.label}</text></>}
    {rows.map((r, i) => { const y = T + (i + 0.5) * rh, lo = r.lo === undefined ? null : x(r.lo), hi = r.hi === undefined ? null : x(r.hi);
      return <g key={r.name} onMouseEnter={() => setTip({ x: x(r.value), y, body: <><b>{r.name}</b><span>{num(r.value, 4)}</span>{r.lo !== undefined && <span>90% interval: {num(r.lo, 4)} to {num(r.hi, 4)}</span>}</> })}><rect x={0} y={y - rh / 2} width={W} height={rh} fill="transparent" /><text x={L - 10} y={y + 4} textAnchor="end">{r.name}</text>
        {lo !== null && hi !== null && <><line x1={Math.max(a, lo)} x2={Math.min(b, hi)} y1={y} y2={y} stroke={r.color} strokeWidth={2} strokeOpacity={0.55} />{lo < a && <path d={`M${a} ${y}l7 -4v8z`} fill={r.color} />}{hi > b && <path d={`M${b} ${y}l-7 -4v8z`} fill={r.color} />}</>}
        <circle cx={x(r.value)} cy={y} r={5} fill={r.color} stroke="var(--card)" strokeWidth={2} /></g>; })}</svg><TipBox tip={tip} w={W} /></div>;
}

export function Hist({ counts, edges, name }: { counts: number[]; edges: number[]; name: string }) {
  const m = Math.max(...counts, 1), w = 220 / counts.length;
  return <figure className="hist"><figcaption>{name}</figcaption><svg viewBox="0 0 220 74" role="img" aria-label={`Distribution of ${name}`}>
    {counts.map((c, i) => <rect key={i} x={i * w + 1} width={w - 2} y={58 - (c / m) * 54} height={(c / m) * 54} rx={1.5} fill={C.teal}><title>{`${num(edges[i])} to ${num(edges[i + 1])}: ${c}`}</title></rect>)}
    <path d="M0 58.5H220" /><text x={0} y={71}>{num(edges[0])}</text><text x={220} y={71} textAnchor="end">{num(edges[edges.length - 1])}</text></svg></figure>;
}

export function Matrix({ names, values }: { names: string[]; values: number[][] }) {
  return <div className="scroll"><table className="matrix"><thead><tr><th />{names.map((n) => <th key={n}><span>{n}</span></th>)}</tr></thead><tbody>
    {values.map((r, i) => <tr key={i}><th>{names[i]}</th>{r.map((v, j) => <td key={j} title={`${names[i]} and ${names[j]}: ${v.toFixed(2)}`}
      style={{ background: div(v), color: Math.abs(v) > 0.75 ? "#fff" : "#23302f" }}>{v.toFixed(2)}</td>)}</tr>)}</tbody></table></div>;
}

export function FieldMap({ values, title, diverging, unit = "" }: { values: number[][]; title: string; diverging?: boolean; unit?: string }) {
  const ref = useRef<HTMLCanvasElement>(null), flat = values.flat(), hi = Math.max(...flat), lo = Math.min(...flat), a = Math.max(Math.abs(hi), Math.abs(lo)) || 1;
  useEffect(() => {
    const c = ref.current!, n = values.length, g = c.getContext("2d")!;
    c.width = c.height = n;
    values.forEach((r, i) => r.forEach((v, j) => { g.fillStyle = diverging ? div(v / a) : seq((v - lo) / (hi - lo || 1)); g.fillRect(i, n - 1 - j, 1, 1); }));
  }, [values, diverging, a, hi, lo]);
  return <figure className="fieldmap"><canvas ref={ref} role="img" aria-label={title} /><figcaption><b>{title}</b>
    <span className="ramp" style={{ background: `linear-gradient(90deg,${(diverging ? DIV : RAMP).join(",")})` }} />
    <span className="ends"><span>{num(diverging ? -a : lo)}</span><span>{num(diverging ? a : hi)} {unit}</span></span></figcaption></figure>;
}
