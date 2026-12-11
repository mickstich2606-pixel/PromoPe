/*
 * The dashboard parts Report, Runs and Manage share, laid out like affectUI's Metrics Dashboard block and built from
 * the free components: stat cards that are tabs and pick what the panel under them shows, one chart (area or bars,
 * an optional comparison, a tooltip, read point by point from the keyboard), and a plain-language note that says
 * what a figure means.
 */
import { useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react";

import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { ChevronDownIcon, SparklesIcon, type IconData } from "@/lib/icons";
import { Icon } from "./Icon";

export function Sparkline({ values }: { values: number[] }) {
  if (values.length < 2) return <span className="report__spark" aria-hidden />;
  const min = Math.min(...values);
  const max = Math.max(...values);
  const pts = values.map((v, i) => `${(i / (values.length - 1)) * 100},${28 - ((v - min) / (max - min || 1)) * 24}`).join(" ");
  return (
    <svg className="report__spark" viewBox="0 0 100 32" preserveAspectRatio="none" aria-hidden>
      <polyline points={pts} fill="none" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}

export type StatItem = {
  id: string;
  label: string;
  value: string;
  /** Under the value: a Badge with the change, a short line, or both */
  note?: ReactNode;
  spark?: number[];
  /** A tooltip for the label, e.g. where the figure comes from */
  hint?: string;
  /** What the figure is about, on a tile beside the label; the panel's header repeats it */
  icon?: IconData;
};

/** An icon on a small tile: beside a stat card's label, a panel's title or a section heading. Active = selected */
export function TileIcon({ icon, active }: { icon: IconData; active?: boolean }) {
  return (
    <span className="tile-icon" data-active={active || undefined} aria-hidden>
      <Icon icon={icon} size={16} />
    </span>
  );
}

export const tabIdOf = (panelId: string, id: string) => `${panelId}-tab-${id}`;

/** Stat cards that are tabs (Metrics Dashboard): click one, or move with ← → Home End, to show it in the panel */
export function StatTabs({ label, items, value, onChange, panelId, titleAs = "h2" }: {
  label: string;
  items: StatItem[];
  value: string;
  onChange: (id: string) => void;
  panelId: string;
  /** h3 when a section label (an h2) sits above the cards, as on Report */
  titleAs?: "h2" | "h3";
}) {
  const ref = useRef<HTMLDivElement>(null);
  const at = Math.max(0, items.findIndex((x) => x.id === value));
  const onKey = (e: KeyboardEvent<HTMLDivElement>) => {
    const n = items.length;
    const to = e.key === "ArrowRight" ? (at + 1) % n : e.key === "ArrowLeft" ? (at - 1 + n) % n : e.key === "Home" ? 0 : e.key === "End" ? n - 1 : null;
    if (to == null) return;
    e.preventDefault();
    onChange(items[to].id);
    ref.current?.querySelectorAll<HTMLElement>('[role="tab"]')[to]?.focus();
  };
  return (
    <div ref={ref} className="report__stats" role="tablist" aria-label={label} onKeyDown={onKey}>
      {items.map((x) => {
        const selected = x.id === items[at]?.id;
        return (
          <Card key={x.id} className="report__stat report__kpi" interactive selected={selected}>
            <CardHeader
              titleAs={titleAs}
              className="report__kpi-head"
              title={
                <span className="report__kpi-title">
                  {x.icon && <TileIcon icon={x.icon} active={selected} />}
                  <button
                  type="button"
                  role="tab"
                  id={tabIdOf(panelId, x.id)}
                  aria-selected={selected}
                  aria-controls={panelId}
                  tabIndex={selected ? 0 : -1}
                  className="report__kpi-tab"
                  title={x.hint}
                  onClick={() => onChange(x.id)}
                >
                  {x.label}
                  </button>
                </span>
              }
              action={
                <span className="report__kpi-cue small" aria-hidden>
                  {selected ? "Shown below" : "Show"}
                  <Icon icon={ChevronDownIcon} size={14} />
                </span>
              }
            />
            <CardContent className="report__stat-body">
              <span className="report__stat-value">{x.value}</span>
              {x.note && <span className="report__stat-delta">{x.note}</span>}
              {x.spark && <Sparkline values={x.spark} />}
            </CardContent>
          </Card>
        );
      })}
    </div>
  );
}

/** What a figure means, in plain words, under the chart or panel it explains */
export function Insight({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <p className={["insight small", className].filter(Boolean).join(" ")}>
      <Icon icon={SparklesIcon} size={14} className="insight__icon" />
      <span>{children}</span>
    </p>
  );
}

/** One series over time, as an area or as bars, with an optional comparison as a dashed line. Hover for the
 *  figures, or focus it and use ← → (Home, End; Esc stops). Drawn at its real width, so it keeps one height */
export function TrendChart({ name, series, labels, compare, compareLabel = "", fmt, type, ariaLabel }: {
  name: string;
  series: number[];
  labels: string[];
  compare?: number[];
  compareLabel?: string;
  fmt: (v: number) => string;
  type: "area" | "bars";
  ariaLabel?: string;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const [W, setW] = useState(640);
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => setW(Math.max(240, Math.round(e.contentRect.width))));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  const H = 240;
  const n = series.length;
  const last = n - 1;
  const bars = type === "bars" || n < 2;
  // Bars sit in equal slots; the area runs edge to edge
  const slot = (W - 16) / Math.max(1, n);
  const pad = bars ? { l: 8 + slot / 2, r: 8 + slot / 2, t: 12, b: 26 } : { l: 8, r: 8, t: 12, b: 26 };
  const all = compare ? [...series, ...compare] : series;
  const lo = Math.min(...all);
  const hi = Math.max(...all);
  // Bars stand on a floor a little under the lowest value, so their differences show
  const min = bars ? Math.max(0, lo - (hi - lo || hi || 1) * 0.25) : lo;
  const span = hi - min || 1;
  const x = (i: number) => (n < 2 ? W / 2 : pad.l + (i / last) * (W - pad.l - pad.r));
  const y = (v: number) => pad.t + (1 - (v - min) / span) * (H - pad.t - pad.b);
  const path = (vs: number[]) => vs.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
  const area = `${path(series)} L${x(last)},${H - pad.b} L${x(0)},${H - pad.b} Z`;
  const barW = Math.min(32, slot * 0.6);
  const every = Math.max(1, Math.ceil(n / Math.max(2, Math.floor(W / 90))));

  const onKey = (e: KeyboardEvent<SVGSVGElement>) => {
    const keys: Record<string, () => number | null> = {
      ArrowLeft: () => Math.max(0, (hover ?? last + 1) - 1),
      ArrowRight: () => Math.min(last, (hover ?? -1) + 1),
      Home: () => 0,
      End: () => last,
      Escape: () => null,
    };
    if (!(e.key in keys)) return;
    e.preventDefault();
    setHover(keys[e.key]());
  };

  if (!n) return null;
  return (
    <div className="report__chart" ref={box}>
      <svg
        viewBox={`0 0 ${W} ${H}`}
        role="img"
        tabIndex={0}
        onKeyDown={onKey}
        onBlur={() => setHover(null)}
        aria-label={`${ariaLabel ?? `${name} over the last ${n} periods`}${compare ? `, against the ${compareLabel.toLowerCase()}` : ""}. Use the left and right arrow keys to read each point.`}
        onMouseMove={(e) => {
          const r = e.currentTarget.getBoundingClientRect();
          const i = n < 2 ? 0 : Math.round((((e.clientX - r.left) / r.width) * W - pad.l) / ((W - pad.l - pad.r) / last));
          setHover(Math.max(0, Math.min(last, i)));
        }}
        onMouseLeave={() => setHover(null)}
      >
        {[0, 0.25, 0.5, 0.75, 1].map((t) => (
          <line key={t} className="report__grid" x1={8} x2={W - 8} y1={pad.t + t * (H - pad.t - pad.b)} y2={pad.t + t * (H - pad.t - pad.b)} />
        ))}
        {bars ? (
          series.map((v, i) => (
            <rect key={i} className="report__col" data-active={hover === i || undefined} x={x(i) - barW / 2} y={y(v)} width={barW} height={Math.max(1, H - pad.b - y(v))} rx={3} />
          ))
        ) : (
          <>
            <path className="report__area" d={area} />
            <path className="report__line" d={path(series)} />
          </>
        )}
        {compare && <path className="report__line report__line--compare" d={path(compare)} />}
        {labels.map((l, i) =>
          (last - i) % every === 0 ? (
            <text key={l + i} className="report__tick" x={x(i)} y={H - 8} textAnchor={bars || (i !== 0 && i !== last) ? "middle" : i === 0 ? "start" : "end"}>
              {l}
            </text>
          ) : null,
        )}
        {hover != null && (
          <g>
            {!bars && <line className="report__guide" x1={x(hover)} x2={x(hover)} y1={pad.t} y2={H - pad.b} />}
            {!bars && <circle className="report__dot" cx={x(hover)} cy={y(series[hover])} r={4} />}
            {compare && <circle className="report__dot report__dot--compare" cx={x(hover)} cy={y(compare[hover])} r={3} />}
          </g>
        )}
      </svg>
      {hover != null && (
        <div className="report__tip small" style={{ left: `${(x(hover) / W) * 100}%`, top: `${(y(series[hover]) / H) * 100}%` }} data-edge={n > 1 && hover === 0 ? "start" : n > 1 && hover === last ? "end" : undefined} aria-hidden>
          <span className="muted">{labels[hover]}</span>
          <span className="report__tip-value">{fmt(series[hover])}</span>
          {compare && <span className="muted">{`${compareLabel}: ${fmt(compare[hover])}`}</span>}
        </div>
      )}
      <div className="report__chart-foot small">
        <span className="report__key">
          <span className="report__swatch" aria-hidden /> {name}
        </span>
        {compare && (
          <span className="report__key">
            <span className="report__swatch report__swatch--compare" aria-hidden /> {compareLabel}
          </span>
        )}
        <span className="runs__grow" />
        <span aria-live="polite">
          {hover != null ? (
            <span className="mono">{`${labels[hover]} · ${fmt(series[hover])}${compare ? ` · ${fmt(compare[hover])}` : ""}`}</span>
          ) : (
            <span className="muted">Hover the chart, or use the arrow keys, for figures</span>
          )}
        </span>
      </div>
    </div>
  );
}

/** A section label over a group of cards, in the canvas's stage style: KPIS, TREND, BREAKDOWNS… */
export function SectionLabel({ id, children, aside }: { id: string; children: ReactNode; aside?: ReactNode }) {
  return (
    <div className="section-label">
      <h2 id={id} className="section-label__text">
        {children}
      </h2>
      {aside && <span className="section-label__aside small muted">{aside}</span>}
    </div>
  );
}
