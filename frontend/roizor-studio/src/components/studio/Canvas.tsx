/*
 * The flow canvas: pan, zoom, drop blocks from the palette, drag steps around, drag from a step's
 * output to another step to connect them, and click a step to open its properties.
 *
 * Pointer:  drag the background (or hold Space and drag) to pan · ⌘/Ctrl + scroll to zoom · scroll to pan
 * Click a connector to pick it; its × or Delete removes it.
 * Keyboard: Delete removes the selected step (or connector) · ⌘Z / ⇧⌘Z undo and redo · Esc clears the selection
 *           + / − zoom · ⇧1 fits the flow · Alt + arrows nudge the selected step (Alt ⇧: 50px)
 */
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type DragEvent, type PointerEvent as ReactPointerEvent } from "react";
import { ArrowRightIcon, LayoutTemplateIcon, XIcon } from "@/lib/icons";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { IconButton } from "@/components/ui/icon-button";
import { StageHeader, StepNode, type RunState } from "./StepNode";
import { DRAG_MIME, kindLabel } from "@/lib/flow";
import { AddButton, CanvasToolbar, ShortcutsButton, type Tool } from "./CanvasToolbar";
import { ANCHOR_Y, CARD_TOP, COL_W, NODE_W, defOf, isStep, needsOf, snap, stageIndexOf, summaryOf, unsetOf, type FlowEdge, type FlowNode, type Graph } from "@/lib/flow";
import { blockTypes } from "@/data/studio-mock";
import { useScope } from "@/lib/intake";
import { areaOf, kindOf, kinds, templates, type Template } from "@/data/taxonomy";
import { Popover } from "@/components/ui/popover";
import { Icon } from "./Icon";
import type { Flow } from "@/lib/useFlow";

type View = { x: number; y: number; z: number };

const MIN_Z = 0.4;
const MAX_Z = 1.5;
const clampZ = (z: number) => Math.min(MAX_Z, Math.max(MIN_Z, z));

/** Typing in a field must never move or delete steps */
const isTyping = (el: Element | null) =>
  !!el && (el.matches("input, textarea, select, [contenteditable='true']") || !!el.closest("[role='listbox'], [role='dialog'], [role='menu']"));

type Pt = [number, number];
type EdgeGeo = { d: string; start: Pt; end: Pt; mid: Pt };

const cubic = (p0: Pt, p1: Pt, p2: Pt, p3: Pt): EdgeGeo => ({
  d: `M ${p0[0]} ${p0[1]} C ${p1[0]} ${p1[1]}, ${p2[0]} ${p2[1]}, ${p3[0]} ${p3[1]}`,
  start: p0,
  end: p3,
  // The curve's halfway point, where a label sits
  mid: [(p0[0] + 3 * p1[0] + 3 * p2[0] + p3[0]) / 8, (p0[1] + 3 * p1[1] + 3 * p2[1] + p3[1]) / 8],
});

/** Straight segments through the points, each corner rounded; mid is halfway along the line */
function ortho(pts: Pt[]): EdgeGeo {
  const R = 10;
  let d = `M ${pts[0][0]} ${pts[0][1]}`;
  for (let i = 1; i < pts.length - 1; i++) {
    const [a, b, c] = [pts[i - 1], pts[i], pts[i + 1]];
    const r = Math.min(R, Math.hypot(b[0] - a[0], b[1] - a[1]) / 2, Math.hypot(c[0] - b[0], c[1] - b[1]) / 2);
    const into: Pt = [b[0] - Math.sign(b[0] - a[0]) * r, b[1] - Math.sign(b[1] - a[1]) * r];
    const out: Pt = [b[0] + Math.sign(c[0] - b[0]) * r, b[1] + Math.sign(c[1] - b[1]) * r];
    d += ` L ${into[0]} ${into[1]} Q ${b[0]} ${b[1]}, ${out[0]} ${out[1]}`;
  }
  const last = pts[pts.length - 1];
  d += ` L ${last[0]} ${last[1]}`;
  const lens = pts.slice(1).map((p, i) => Math.hypot(p[0] - pts[i][0], p[1] - pts[i][1]));
  let half = lens.reduce((x, y) => x + y, 0) / 2;
  let mid: Pt = pts[0];
  for (let i = 0; i < lens.length; i++) {
    if (half <= lens[i]) {
      const t = lens[i] ? half / lens[i] : 0;
      mid = [pts[i][0] + (pts[i + 1][0] - pts[i][0]) * t, pts[i][1] + (pts[i + 1][1] - pts[i][1]) * t];
      break;
    }
    half -= lens[i];
  }
  return { d, start: pts[0], end: last, mid };
}

type Box = { x0: number; y0: number; x1: number; y1: number };
/** The gap between two columns of cards: connectors run along the middle of it */
const GUTTER = COL_W - NODE_W;

/** Whether a straight, level or upright segment runs through a card (with a little room around it) */
const crosses = (a: Pt, b: Pt, r: Box) => {
  const m = 6;
  const [x0, x1] = [Math.min(a[0], b[0]), Math.max(a[0], b[0])];
  const [y0, y1] = [Math.min(a[1], b[1]), Math.max(a[1], b[1])];
  return x1 > r.x0 - m && x0 < r.x1 + m && y1 > r.y0 - m && y0 < r.y1 + m;
};
const clear = (pts: Pt[], boxes: Box[]) => pts.slice(1).every((p, i) => boxes.every((r) => !crosses(pts[i], p, r)));

/**
 * The line between two steps, routed so it never runs behind another card. In order: a short curve to the next
 * column; an elbow down the gutter after the step, or the one before the target; over the top of the cards between;
 * a straight drop to the step below; and, when a card is in the way, out of the side and down the gutter.
 */
function edgeGeo(s: FlowNode, t: FlowNode, nodes: FlowNode[], heights: Record<string, number>): EdgeGeo {
  const h = (n: FlowNode) => heights[n.id] ?? 120;
  const boxes: Box[] = nodes.filter((n) => n.id !== s.id && n.id !== t.id).map((n) => ({ x0: n.x, y0: n.y + CARD_TOP - 22, x1: n.x + NODE_W, y1: n.y + h(n) }));
  const sx = s.x + NODE_W, sy = s.y + ANCHOR_Y, ex = t.x, ey = t.y + ANCHOR_Y;

  // Further right: side to side
  if (t.x - s.x >= NODE_W / 2) {
    const dx = ex - sx;
    if (dx <= GUTTER + 1 && Math.abs(ey - sy) <= 80) {
      const d = Math.max(40, dx / 2);
      return cubic([sx, sy], [sx + d, sy], [ex - d, ey], [ex, ey]);
    }
    const after = sx + Math.min(GUTTER, dx) / 2;
    const before = ex - Math.min(GUTTER, dx) / 2;
    const level = Math.abs(ey - sy) < 1 ? [[[sx, sy], [ex, ey]] as Pt[]] : [];
    const tries: Pt[][] = [
      ...level,
      [[sx, sy], [after, sy], [after, ey], [ex, ey]],
      [[sx, sy], [before, sy], [before, ey], [ex, ey]],
    ];
    const hit = tries.find((p) => clear(p, boxes));
    if (hit) return ortho(hit);
    // Over the top of everything between the two columns
    const between = boxes.filter((r) => r.x1 > after && r.x0 < before);
    const lane = Math.min(sy, ey, ...between.map((r) => r.y0)) - 18;
    return ortho([[sx, sy], [after, sy], [after, lane], [before, lane], [before, ey], [ex, ey]]);
  }

  // Same column, below: bottom to top, unless a card is in the way
  if (Math.abs(t.x - s.x) < NODE_W / 2 && t.y + CARD_TOP > s.y + h(s)) {
    const bx = s.x + NODE_W / 2, by = s.y + h(s), tx = t.x + NODE_W / 2, ty = t.y + CARD_TOP;
    if (clear([[bx, by], [bx, ty]], boxes) || Math.abs(bx - tx) > 1) {
      const d = Math.max(16, (ty - by) / 2);
      return cubic([bx, by], [bx, by + d], [tx, ty - d], [tx, ty]);
    }
    const g = Math.max(sx, t.x + NODE_W) + GUTTER / 2;
    return ortho([[sx, sy], [g, sy], [g, ey], [t.x + NODE_W, ey]]);
  }

  // Back to the left, or up the same column: out of the right side, over the cards, and into the left side
  const out = sx + GUTTER / 2, into = ex - GUTTER / 2;
  const between = boxes.filter((r) => r.x1 > Math.min(out, into) && r.x0 < Math.max(out, into));
  const lane = Math.min(sy, ey, s.y + CARD_TOP - 22, t.y + CARD_TOP - 22, ...between.map((r) => r.y0)) - 18;
  return ortho([[sx, sy], [out, sy], [out, lane], [into, lane], [into, ey], [ex, ey]]);
}

/** What the last Validate found */
/** What the last Validate found: how many cards wait for input, and that said by the step-counting rule */
export type Checks = { waiting: number; text: string } | null;

export type CanvasProps = {
  flow: Flow;
  /** Each step's state in the latest test run */
  run?: Record<string, RunState>;
  /** How long each finished step took in it, in ms */
  runMs?: Record<string, number>;
  checks?: Checks;
  simulated?: boolean;
  onValidate?: () => void;
  onSimulate?: () => void;
  simulating?: boolean;
  /** Load a template's sample flow onto the canvas */
  onTemplate?: (t: Template) => void;
};

/** The canvas: summary chips on top, the flow, the minimap and the toolbar floating over it */
export function Canvas({ flow, run = {}, runMs = {}, checks = null, simulated, onValidate, onSimulate, simulating, onTemplate }: CanvasProps) {
  const { graph, selected } = flow;
  const { stages: stageNames, needed: specNeeded, kind: scopeKind } = useScope();
  const kindChanges = scopeKind.changesSystem;
  const viewportRef = useRef<HTMLDivElement>(null);
  const [view, setView] = useState<View>({ x: 40, y: 24, z: 1 });
  const viewRef = useRef(view);
  viewRef.current = view;
  const flowRef = useRef(flow);
  flowRef.current = flow;

  const [heights, setHeights] = useState<Record<string, number>>({});
  const [dropping, setDropping] = useState(false);
  const [panning, setPanning] = useState(false);
  const [spaceDown, setSpaceDown] = useState(false);
  const [wire, setWire] = useState<{ from: string; x: number; y: number } | null>(null);
  const [tool, setTool] = useState<Tool>("select");
  const toolRef = useRef(tool);
  toolRef.current = tool;
  /** Which + has its block picker open: a step's id, or "toolbar" */
  const [picker, setPicker] = useState<string | null>(null);
  const [minimap, setMinimap] = useState(true);
  const [size, setSize] = useState({ w: 0, h: 0 });
  /** The connector picked by a click */
  const [edgeSel, setEdgeSel] = useState<string | null>(null);
  const edgeSelRef = useRef(edgeSel);
  edgeSelRef.current = edgeSel;
  // Picking a step lets go of the connector
  useEffect(() => {
    if (selected) setEdgeSel(null);
  }, [selected]);

  /* ---------- Coordinates ---------- */

  const toWorld = useCallback((clientX: number, clientY: number) => {
    const r = viewportRef.current!.getBoundingClientRect();
    const v = viewRef.current;
    return { x: (clientX - r.left - v.x) / v.z, y: (clientY - r.top - v.y) / v.z };
  }, []);

  const zoomAt = useCallback((z: number, cx?: number, cy?: number) => {
    const r = viewportRef.current?.getBoundingClientRect();
    if (!r) return;
    const px = cx ?? r.width / 2;
    const py = cy ?? r.height / 2;
    setView((v) => {
      const nz = clampZ(z);
      return { z: nz, x: px - ((px - v.x) * nz) / v.z, y: py - ((py - v.y) * nz) / v.z };
    });
  }, []);

  /** The whole flow in view */
  const fit = useCallback(() => {
    const el = viewportRef.current;
    const nodes = flowRef.current.graph.nodes;
    if (!el || !nodes.length) return;
    const minX = Math.min(...nodes.map((n) => n.x));
    const maxX = Math.max(...nodes.map((n) => n.x + NODE_W));
    const minY = Math.min(0, ...nodes.map((n) => n.y));
    const maxY = Math.max(...nodes.map((n) => n.y + (heights[n.id] ?? 140)));
    const pad = 32;
    const padTop = 56; // room for the run-time chips floating at the top
    const fitZ = clampZ(Math.min(1, (el.clientWidth - pad * 2) / (maxX - minX), (el.clientHeight - padTop - 72) / (maxY - minY + 48)));
    const z = fitZ;
    const centred = (el.clientWidth - (maxX - minX) * z) / 2;
    setView({ z, x: Math.max(pad, centred) - minX * z, y: padTop - minY * z });
  }, [heights]);

  const fitRef = useRef(fit);
  fitRef.current = fit;

  // Open at 100%, with the flow's top-left corner just inside the canvas. A small flow that doesn't fit at 100%
  // (a new use case's first steps, spread over the stages) opens zoomed out to show more of it
  useLayoutEffect(() => {
    const nodes = flowRef.current.graph.nodes;
    const el = viewportRef.current;
    if (!nodes.length) return;
    const width = Math.max(...nodes.map((n) => n.x + NODE_W)) - Math.min(...nodes.map((n) => n.x));
    // Zoomed out just enough to show the stages, but never so far the cards can't be read
    const z = el && nodes.length <= 6 && width + 80 > el.clientWidth ? Math.max(0.6, (el.clientWidth - 80) / width) : 1;
    setView({ z, x: 40 - Math.min(...nodes.map((n) => n.x)) * z, y: 56 - Math.min(0, ...nodes.map((n) => n.y)) * z });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // A step selected from elsewhere (Back / Next, the outline) glides into view if it's not already in view
  const [glide, setGlide] = useState(false);
  /** Set when the selection came from the canvas itself (a click or a drag): then the view stays put */
  const pickedHere = useRef(false);
  /** The selection the view last followed (the one the Studio opens with is already in view) */
  const followed = useRef(selected);
  useEffect(() => {
    if (followed.current === selected) return;
    followed.current = selected;
    if (pickedHere.current) {
      pickedHere.current = false;
      return;
    }
    const el = viewportRef.current;
    const n = flowRef.current.graph.nodes.find((x) => x.id === selected);
    if (!el || !n) return;
    const v = viewRef.current;
    const h = heights[n.id] ?? 140;
    const left = n.x * v.z + v.x, top = n.y * v.z + v.y, right = left + NODE_W * v.z, bottom = top + h * v.z;
    const margin = 24;
    if (left >= margin && top >= 48 && right <= el.clientWidth - margin && bottom <= el.clientHeight - 64) return;
    setGlide(true);
    setView({ ...v, x: el.clientWidth / 2 - (n.x + NODE_W / 2) * v.z, y: el.clientHeight / 2 - (n.y + h / 2) * v.z });
    const t = window.setTimeout(() => setGlide(false), 320);
    return () => window.clearTimeout(t);
    // Only when the selection changes – not while a step is dragged or the view moves
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selected]);

  // The canvas's size, for the minimap's view box
  useLayoutEffect(() => {
    const el = viewportRef.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(() => setSize({ w: el.clientWidth, h: el.clientHeight }));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  // A menu opened from a + on the canvas moves with it. affectUI's Popover follows its trigger on scroll, and
  // panning or zooming moves the canvas without a scroll, so tell it. Once the + leaves the canvas, it closes.
  useLayoutEffect(() => {
    if (!picker || picker === "toolbar") return;
    const el = viewportRef.current;
    const btn = el?.querySelector<HTMLElement>(".flow-add [aria-expanded='true']");
    if (!el || !btn) return;
    const a = btn.getBoundingClientRect(), r = el.getBoundingClientRect();
    if (a.bottom < r.top || a.top > r.bottom || a.right < r.left || a.left > r.right) {
      setPicker(null);
      return;
    }
    window.dispatchEvent(new Event("scroll"));
  }, [view, picker]);

  /* ---------- Card heights, for connectors that leave from the bottom ---------- */

  const observer = useMemo(
    () =>
      typeof ResizeObserver === "undefined"
        ? null
        : new ResizeObserver((entries) =>
            setHeights((h) => {
              const next = { ...h };
              for (const e of entries) {
                const id = (e.target as HTMLElement).dataset.nodeId;
                if (id) next[id] = (e.target as HTMLElement).offsetHeight;
              }
              return next;
            }),
          ),
    [],
  );
  useEffect(() => () => observer?.disconnect(), [observer]);
  const measure = useCallback(
    (el: HTMLDivElement | null) => {
      if (!el || !observer) return;
      observer.observe(el);
      return () => observer.unobserve(el);
    },
    [observer],
  );

  /* ---------- Wheel: scroll pans, ⌘/Ctrl + scroll zooms ---------- */

  useEffect(() => {
    const el = viewportRef.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      // A menu open over the canvas (the block picker) scrolls itself; the canvas stays put
      if ((e.target as Element | null)?.closest?.("[popover]")) return;
      e.preventDefault();
      if (e.ctrlKey || e.metaKey) {
        const r = el.getBoundingClientRect();
        zoomAt(viewRef.current.z * Math.exp(-e.deltaY * 0.0025), e.clientX - r.left, e.clientY - r.top);
      } else {
        setView((v) => ({ ...v, x: v.x - e.deltaX, y: v.y - e.deltaY }));
      }
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, [zoomAt]);

  /* ---------- Keyboard ---------- */

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (isTyping(document.activeElement) || isTyping(e.target as Element)) return;
      const f = flowRef.current;
      const mod = e.metaKey || e.ctrlKey;
      if (e.code === "Space") {
        if (e.type === "keydown" && !e.repeat && document.activeElement?.tagName !== "BUTTON") e.preventDefault();
        setSpaceDown(e.type === "keydown");
        return;
      }
      if (e.type !== "keydown") return;
      if (mod && e.key.toLowerCase() === "z") {
        e.preventDefault();
        if (e.shiftKey) f.redo();
        else f.undo();
      } else if (mod && e.key.toLowerCase() === "y") {
        e.preventDefault();
        f.redo();
      } else if ((e.key === "Delete" || e.key === "Backspace") && edgeSelRef.current) {
        e.preventDefault();
        f.disconnect(edgeSelRef.current);
        setEdgeSel(null);
      } else if (e.key === "Escape" && edgeSelRef.current) {
        setEdgeSel(null);
      } else if ((e.key === "Delete" || e.key === "Backspace") && f.selected) {
        e.preventDefault();
        f.remove(f.selected);
      } else if (e.key === "Escape" && f.selected) {
        f.select(null);
      } else if (!mod && !e.altKey && e.key.toLowerCase() === "v") {
        setTool("select");
      } else if (!mod && !e.altKey && e.key.toLowerCase() === "h") {
        setTool("pan");
      } else if (!mod && (e.key === "+" || e.key === "=")) {
        zoomAt(viewRef.current.z * 1.2);
      } else if (!mod && (e.key === "-" || e.key === "_")) {
        zoomAt(viewRef.current.z / 1.2);
      } else if (e.shiftKey && e.code === "Digit1") {
        e.preventDefault();
        fit();
      } else if (e.altKey && f.selected && e.key.startsWith("Arrow")) {
        e.preventDefault();
        const step = e.shiftKey ? 50 : 20;
        const d = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] }[e.key];
        if (d) f.nudge(f.selected, d[0], d[1]);
      }
    };
    window.addEventListener("keydown", onKey);
    window.addEventListener("keyup", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("keyup", onKey);
    };
  }, [fit, zoomAt]);

  /* ---------- Pointer: pan the background ---------- */

  const onBackgroundDown = (e: ReactPointerEvent<HTMLDivElement>) => {
    if (e.button !== 0 && e.button !== 1) return;
    const start = { x: e.clientX, y: e.clientY, vx: viewRef.current.x, vy: viewRef.current.y };
    let moved = false;
    const target = e.currentTarget;
    target.setPointerCapture(e.pointerId);
    setPanning(true);
    const move = (ev: PointerEvent) => {
      const dx = ev.clientX - start.x, dy = ev.clientY - start.y;
      if (Math.abs(dx) + Math.abs(dy) > 3) moved = true;
      setView((v) => ({ ...v, x: start.vx + dx, y: start.vy + dy }));
    };
    const up = () => {
      target.removeEventListener("pointermove", move);
      target.removeEventListener("pointerup", up);
      target.removeEventListener("pointercancel", up);
      setPanning(false);
      if (!moved && toolRef.current === "select") {
        flowRef.current.select(null);
        setEdgeSel(null);
      }
    };
    target.addEventListener("pointermove", move);
    target.addEventListener("pointerup", up);
    target.addEventListener("pointercancel", up);
  };

  /* ---------- Pointer: drag a step ---------- */

  const onNodeDown = (node: FlowNode) => (e: ReactPointerEvent<HTMLDivElement>) => {
    if (spaceDown || tool === "pan" || e.button !== 0) return; // Space + drag (or the hand tool) pans, even over a step
    if ((e.target as Element).closest("[data-no-drag]")) return;
    e.stopPropagation();
    const before: Graph = flowRef.current.graph;
    const start = { x: e.clientX, y: e.clientY, nx: node.x, ny: node.y };
    let moved = false;
    const target = e.currentTarget;
    target.setPointerCapture(e.pointerId);
    const move = (ev: PointerEvent) => {
      const z = viewRef.current.z;
      const dx = (ev.clientX - start.x) / z, dy = (ev.clientY - start.y) / z;
      if (!moved && Math.abs(dx) + Math.abs(dy) < 4) return;
      moved = true;
      flowRef.current.moveLive(node.id, snap(start.nx + dx), snap(start.ny + dy));
    };
    const up = () => {
      target.removeEventListener("pointermove", move);
      target.removeEventListener("pointerup", up);
      target.removeEventListener("pointercancel", up);
      if (moved) flowRef.current.checkpoint(before);
      pickedHere.current = flowRef.current.selected !== node.id;
      flowRef.current.select(node.id);
    };
    target.addEventListener("pointermove", move);
    target.addEventListener("pointerup", up);
    target.addEventListener("pointercancel", up);
  };

  /* ---------- Pointer: drag from a step's output to connect ---------- */

  const onPortDown = (node: FlowNode) => (e: ReactPointerEvent<HTMLButtonElement>) => {
    if (e.button !== 0) return;
    e.stopPropagation();
    e.preventDefault();
    const target = e.currentTarget;
    target.setPointerCapture(e.pointerId);
    let moved = false;
    const startX = e.clientX, startY = e.clientY;
    const move = (ev: PointerEvent) => {
      if (Math.abs(ev.clientX - startX) + Math.abs(ev.clientY - startY) > 4) moved = true;
      if (moved) setWire({ from: node.id, ...toWorld(ev.clientX, ev.clientY) });
    };
    const up = (ev: PointerEvent) => {
      target.removeEventListener("pointermove", move);
      target.removeEventListener("pointerup", up);
      target.removeEventListener("pointercancel", up);
      setWire(null);
      if (!moved) {
        flowRef.current.select(node.id);
        return;
      }
      const hit = document.elementFromPoint(ev.clientX, ev.clientY)?.closest<HTMLElement>("[data-node-id]");
      const to = hit?.dataset.nodeId;
      if (to && to !== node.id) flowRef.current.connect(node.id, to);
    };
    target.addEventListener("pointermove", move);
    target.addEventListener("pointerup", up);
    target.addEventListener("pointercancel", up);
  };

  /* ---------- Drop blocks from the palette ---------- */

  const accepts = (e: DragEvent) => e.dataTransfer.types.includes(DRAG_MIME);
  const onDragOver = (e: DragEvent<HTMLDivElement>) => {
    if (!accepts(e)) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = "copy";
    if (!dropping) setDropping(true);
  };
  const onDragLeave = (e: DragEvent<HTMLDivElement>) => {
    if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setDropping(false);
  };
  const onDrop = (e: DragEvent<HTMLDivElement>) => {
    setDropping(false);
    // "type", or "type|key=value&…" for a block that comes with settings (a gold table from the Data tab)
    const [type, settings] = e.dataTransfer.getData(DRAG_MIME).split("|");
    if (!type || !blockTypes[type]) return;
    e.preventDefault();
    const p = toWorld(e.clientX, e.clientY);
    // It arrives unconnected, so keep it within one stage-width of the flow, where its stub can reach a step
    let x = p.x - NODE_W / 2, y = p.y - ANCHOR_Y;
    if (graph.nodes.length) {
      const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));
      x = clamp(x, Math.min(...graph.nodes.map((n) => n.x)) - COL_W, Math.max(...graph.nodes.map((n) => n.x)) + COL_W);
      y = clamp(y, Math.min(...graph.nodes.map((n) => n.y)) - 220, Math.max(...graph.nodes.map((n) => n.y + (heights[n.id] ?? 140))) + 40);
    }
    flow.addAt(type, x, y, Object.fromEntries(new URLSearchParams(settings ?? "")));
  };

  /* ---------- Derived ---------- */

  const byId = useMemo(() => new Map(graph.nodes.map((n) => [n.id, n])), [graph.nodes]);
  const stageCounts = stageNames.map((_, i) => graph.nodes.filter((n) => isStep(n) && stageIndexOf(n) === i).length);
  const wireFrom = wire ? byId.get(wire.from) : undefined;

  const edges = graph.edges.flatMap((edge: FlowEdge) => {
    const s = byId.get(edge.from);
    const t = byId.get(edge.to);
    if (!s || !t) return [];
    return [{ edge, geo: edgeGeo(s, t, graph.nodes, heights), active: edgeSel === edge.id || selected === s.id || selected === t.id, from: s, to: t }];
  });
  // Which side ports a line actually meets: a connector to the step below leaves the card's bottom and enters the
  // next one's top, so those cards' side dots stay hidden (the out dot shows on hover, as the handle to drag)
  // Steps nothing leads into yet (the trigger aside) get a short dashed stub at their input, until they're connected
  const unlinked = graph.nodes.filter((n) => defOf(n).kind !== "trigger" && !graph.edges.some((e) => e.to === n.id));
  const linkedIn = new Set([...edges.filter(({ geo, to }) => geo.end[0] === to.x).map(({ to }) => to.id), ...unlinked.map((n) => n.id)]);
  const linkedOut = new Set(edges.filter(({ geo, from }) => geo.start[0] === from.x + NODE_W).map(({ from }) => from.id));
  const cls = (edge: FlowEdge, active: boolean) =>
    ["flow-edge", edge.port === "fail" && "flow-edge--fail", active && "flow-edge--active"].filter(Boolean).join(" ");
  const picked = edges.find((x) => x.edge.id === edgeSel);

  const steps = graph.nodes.filter(isStep);
  const ai = steps.filter((n) => defOf(n).kind === "ai").length;
  const approvals = steps.filter((n) => defOf(n).kind === "approval").length;

  /** Steps that lead nowhere yet get a + under them */
  const leaves = graph.nodes.filter((n) => defOf(n).kind !== "exception" && !graph.edges.some((e) => e.from === n.id));

  return (
    <div className="flow-canvas">
      <div
        ref={viewportRef}
        className="flow-viewport"
        data-tool={tool}
        data-dropping={dropping || undefined}
        data-panning={panning || undefined}
        data-space={spaceDown || undefined}
        data-wiring={wire ? true : undefined}
        style={{ backgroundSize: `${20 * view.z}px ${20 * view.z}px`, backgroundPosition: `${view.x}px ${view.y}px` }}
        onPointerDown={onBackgroundDown}
        onDragOver={onDragOver}
        onDragLeave={onDragLeave}
        onDrop={onDrop}
        tabIndex={0}
        role="application"
        aria-label="Flow canvas. Drag blocks in from the library; drag the background to pan; Command or Control and scroll to zoom."
        aria-roledescription="canvas"
      >
        <div className="flow-world" data-glide={glide || undefined} style={{ transform: `translate(${view.x}px, ${view.y}px) scale(${view.z})` }}>
          {stageNames.map((name, i) => (
            <div key={name} className="flow-stage" style={{ transform: `translate(${(i + 1) * COL_W}px, 0px)`, width: NODE_W }}>
              <StageHeader number={i + 1} title={name} steps={stageCounts[i]} />
            </div>
          ))}

          <svg className="flow-edges" aria-hidden>
            {edges.map(({ edge, geo, active }) => (
              <g key={edge.id}>
                {/* A wide, invisible line on top that's easy to click */}
                <path
                  d={geo.d}
                  className="flow-edge__hit"
                  onPointerDown={(e) => {
                    if (spaceDown || tool === "pan" || e.button !== 0) return;
                    e.stopPropagation();
                    flow.select(null);
                    setEdgeSel(edge.id);
                  }}
                />
                <path d={geo.d} className={cls(edge, active)} />
                <circle cx={geo.start[0]} cy={geo.start[1]} r={3.5} className={`${cls(edge, active)} flow-edge__dot`} />
                <circle cx={geo.end[0]} cy={geo.end[1]} r={3.5} className={`${cls(edge, active)} flow-edge__dot`} />
              </g>
            ))}
            {unlinked.map((n) => (
              <path key={`stub-${n.id}`} className="flow-edge flow-edge--stub" d={`M ${n.x - 36} ${n.y + ANCHOR_Y} H ${n.x}`} />
            ))}
            {wireFrom && wire && (
              <path
                className="flow-edge flow-edge--wire"
                d={`M ${wireFrom.x + NODE_W} ${wireFrom.y + ANCHOR_Y} C ${wireFrom.x + NODE_W + 60} ${wireFrom.y + ANCHOR_Y}, ${wire.x - 60} ${wire.y}, ${wire.x} ${wire.y}`}
              />
            )}
          </svg>

          {edges
            .filter(({ edge }) => edge.port === "fail")
            .map(({ edge, geo }) => (
              <div key={edge.id} className="flow-label" style={{ transform: `translate(${geo.mid[0]}px, ${geo.mid[1]}px)` }}>
                <Badge tone="danger">ON FAILURE</Badge>
              </div>
            ))}

          {picked && (
            <div className="flow-label flow-label--action" style={{ transform: `translate(${picked.geo.mid[0]}px, ${picked.geo.mid[1]}px)` }} onPointerDown={(e) => e.stopPropagation()}>
              <IconButton
                variant="secondary"
                size="sm"
                icon={XIcon}
                label={`Remove the connection from “${picked.from.title}” to “${picked.to.title}”`}
                onClick={() => {
                  flow.disconnect(picked.edge.id);
                  setEdgeSel(null);
                }}
              />
            </div>
          )}

          {graph.nodes.map((node) => {
            const needs = needsOf(node, graph);
            return (
              <div
                key={node.id}
                ref={measure}
                data-node-id={node.id}
                className="flow-node"
                data-selected={selected === node.id || undefined}
                data-run={run[node.id]}
                style={{ transform: `translate(${node.x}px, ${node.y}px)`, width: NODE_W }}
                onPointerDown={onNodeDown(node)}
              >
                <StepNode
                  type={node.type}
                  title={node.title}
                  description={node.description}
                  summary={summaryOf(node)}
                  needs={needs}
                  unset={unsetOf(node).length > 0}
                  off={node.off}
                  selected={selected === node.id}
                  run={run[node.id]}
                  runMs={runMs[node.id]}
                  onSelect={() => {
                    pickedHere.current = flow.selected !== node.id;
                    flow.select(node.id);
                  }}
                />
                <span className="flow-node__in" data-linked={linkedIn.has(node.id) || undefined} style={{ top: ANCHOR_Y }} aria-hidden />
                <button
                  type="button"
                  className="flow-node__out"
                  data-linked={linkedOut.has(node.id) || undefined}
                  data-no-drag
                  style={{ top: ANCHOR_Y }}
                  aria-label={`Drag to connect “${node.title}” (${kindLabel[defOf(node).kind]}) to another step`}
                  onPointerDown={onPortDown(node)}
                />
              </div>
            );
          })}

          {leaves.map((node) => (
            <div
              key={node.id}
              className="flow-add"
              // Stays the same size on screen at any zoom, so it's always easy to hit
              style={{ transform: `translate(${node.x + NODE_W / 2}px, ${node.y + (heights[node.id] ?? 120)}px) scale(${1 / view.z}) translateX(-50%)` }}
            >
              <span className="flow-add__stub" aria-hidden />
              <AddButton
                label={`Add a step after “${node.title}”`}
                open={picker === node.id}
                onOpen={() => setPicker(node.id)}
                onClose={() => setPicker(null)}
                onPick={(type) => {
                  setPicker(null);
                  flow.addAfter(type, node.id);
                }}
              />
            </div>
          ))}
        </div>

        {graph.nodes.length === 0 && (
          <div className="flow-empty">
            <EmptyState
              title="Drag a block here to start"
              text="Every flow starts with a trigger, then the steps it runs."
              action={
                <Button variant="secondary" size="sm" onClick={() => flow.addAt("trigger", 0, 60)}>
                  Add a trigger
                </Button>
              }
            />
          </div>
        )}
      </div>

      <div className="flow-overlay flow-overlay--top">
        <div className="canvas-chips">
          <Badge title="Steps are the cards in the stages; the trigger and the failure path aren't counted">{steps.length === 1 ? "1 step" : `${steps.length} steps`}</Badge>
          <Badge tone="purple" title="AI explains the numbers; it never decides or changes data">{`${ai} AI ${ai === 1 ? "step" : "steps"}`}</Badge>
          <Badge title={kindChanges ? "It writes to a target system, only after an approval" : "Read-only: it never changes a system"}>{approvals === 1 ? "1 approval" : `${approvals} approvals`}</Badge>
          <span className="canvas-chips__sep" aria-hidden />
          {/* One readiness chip: the first thing still open. The rest of the state is in its tooltip, and in full under Manage */}
          {(() => {
            const steps = checks == null ? "Not validated" : checks.text;
            const title = [kindChanges ? "Writes after approval" : "Read-only", specNeeded > 0 ? `Spec: ${specNeeded} needed` : "Spec complete", steps, simulating ? "Testing…" : simulated ? "Tested" : "Not tested"].join(" · ");
            return specNeeded > 0 ? (
              <Badge tone="warning" title={`${title}. Fill the spec in the Outline.`}>{`Spec: ${specNeeded} needed`}</Badge>
            ) : checks && checks.waiting > 0 ? (
              <Badge tone="warning" dot title={title}>{steps}</Badge>
            ) : checks == null && !simulating && !simulated ? (
              <Badge title={title}>Not validated</Badge>
            ) : simulating ? (
              <Badge tone="info" dot title={title}>Testing…</Badge>
            ) : simulated ? (
              <Badge tone="success" dot title={title}>Tested</Badge>
            ) : (
              <Badge title={title}>Ready to test</Badge>
            );
          })()}
        </div>
        {onTemplate && (
          <TemplatesMenu
            onPick={(t) => {
              onTemplate(t);
              // Once the new cards are measured, show the whole flow
              window.setTimeout(() => fitRef.current(), 80);
            }}
          />
        )}
      </div>

      {minimap && graph.nodes.length > 0 && size.w > 0 && (
        <Minimap
          nodes={graph.nodes}
          heights={heights}
          selected={selected}
          view={view}
          size={size}
          onCenter={(x, y) => setView((v) => ({ ...v, x: size.w / 2 - x * v.z, y: size.h / 2 - y * v.z }))}
        />
      )}

      <ShortcutsButton />
      <CanvasToolbar
        zoom={view.z}
        minZoom={MIN_Z}
        maxZoom={MAX_Z}
        tool={tool}
        onTool={setTool}
        canUndo={flow.canUndo}
        canRedo={flow.canRedo}
        onUndo={flow.undo}
        onRedo={flow.redo}
        onFit={() => fit()}
        onZoom={(z) => zoomAt(z)}
        minimap={minimap}
        onMinimap={setMinimap}
        adding={picker === "toolbar"}
        onAdding={(open) => setPicker(open ? "toolbar" : null)}
        onAdd={(type) => {
          setPicker(null);
          flow.addAfter(type, flow.selected);
        }}
        addLabel={selected ? "Add a step after the selected one" : "Add a step"}
        onValidate={onValidate}
        onRun={onSimulate}
        running={simulating}
      />
    </div>
  );
}

/** A small overview of the whole flow in the corner, with the part in view outlined. Click or drag to move there */
function Minimap({ nodes, heights, selected, view, size, onCenter }: {
  nodes: FlowNode[];
  heights: Record<string, number>;
  selected: string | null;
  view: View;
  size: { w: number; h: number };
  onCenter: (x: number, y: number) => void;
}) {
  const W = 168, H = 104, PAD = 40;
  const minX = Math.min(...nodes.map((n) => n.x)) - PAD;
  const minY = Math.min(0, ...nodes.map((n) => n.y)) - PAD;
  const maxX = Math.max(...nodes.map((n) => n.x + NODE_W)) + PAD;
  const maxY = Math.max(...nodes.map((n) => n.y + (heights[n.id] ?? 120))) + PAD;
  const k = Math.min(W / (maxX - minX), H / (maxY - minY));
  const vis = { x: -view.x / view.z, y: -view.y / view.z, w: size.w / view.z, h: size.h / view.z };
  // Click to move the view there, or drag the outline around
  const onPointer = (e: ReactPointerEvent<SVGSVGElement>) => {
    if (e.button !== 0) return;
    e.stopPropagation();
    const svg = e.currentTarget;
    const r = svg.getBoundingClientRect();
    const go = (x: number, y: number) => onCenter((x - r.left) / k + minX, (y - r.top) / k + minY);
    go(e.clientX, e.clientY);
    svg.setPointerCapture(e.pointerId);
    const move = (ev: PointerEvent) => go(ev.clientX, ev.clientY);
    const up = () => {
      svg.removeEventListener("pointermove", move);
      svg.removeEventListener("pointerup", up);
      svg.removeEventListener("pointercancel", up);
    };
    svg.addEventListener("pointermove", move);
    svg.addEventListener("pointerup", up);
    svg.addEventListener("pointercancel", up);
  };
  return (
    <div className="flow-minimap" aria-label="Minimap">
      <svg width={W} height={H} onPointerDown={onPointer} role="img" aria-label="Overview of the flow. Click or drag to move the view.">
        {nodes.map((n) => (
          <rect
            key={n.id}
            x={(n.x - minX) * k}
            y={(n.y + CARD_TOP - minY) * k}
            width={NODE_W * k}
            height={((heights[n.id] ?? 120) - CARD_TOP) * k}
            rx={2}
            className={n.id === selected ? "flow-minimap__node flow-minimap__node--selected" : "flow-minimap__node"}
          />
        ))}
        {/* The part in view, kept inside the map so its outline never gets cut off */}
        {(() => {
          const x0 = Math.max(1, (vis.x - minX) * k), y0 = Math.max(1, (vis.y - minY) * k);
          const x1 = Math.min(W - 1, (vis.x + vis.w - minX) * k), y1 = Math.min(H - 1, (vis.y + vis.h - minY) * k);
          return x1 > x0 && y1 > y0 ? <rect x={x0} y={y0} width={x1 - x0} height={y1 - y0} rx={3} className="flow-minimap__view" /> : null;
        })()}
      </svg>
    </div>
  );
}

/** Templates, top right of the canvas: sample flows to start from, grouped by kind – this use case's kind first,
 *  then the others, each under its own name (the tile shows the kind, so rows carry no kind badge). Within a group,
 *  this business area's come first. Loading one replaces the canvas; ⌘Z brings the old flow back */
function TemplatesMenu({ onPick }: { onPick: (t: Template) => void }) {
  const [open, setOpen] = useState(false);
  const { kind, area } = useScope();
  const score = (t: Template) => (t.area === area?.id ? 1 : 0);
  const stepCount = (t: Template) => t.steps.filter((s) => !["trigger", "exception"].includes(blockTypes[s.type]?.kind ?? "")).length;
  // This kind's group first, then the other kinds in their usual order
  const groups = [kind.id, ...kinds.map((k) => k.id).filter((id) => id !== kind.id)]
    .map((id) => ({ kind: kindOf(id), items: templates.filter((t) => t.kind === id).sort((a, b) => score(b) - score(a)) }))
    .filter((g) => g.items.length);
  const row = (t: Template) => {
    const k = kindOf(t.kind);
    const mine = t.area === area?.id;
    return (
      <li key={t.id}>
        <button
          type="button"
          className="template"
          onClick={() => {
            setOpen(false);
            onPick(t);
          }}
        >
          <span className="onb-tile onb-tile--sm" data-kind={k.id} aria-hidden>
            <Icon icon={k.icon} />
          </span>
          <span className="template__text">
            <span className="template__title">{t.title}</span>
            <span className="template__desc">{t.description}</span>
            <span className="template__meta">
              {`${areaOf(t.area)?.name ?? t.area}${mine ? " (your area)" : ""} · ${stepCount(t)} steps`}
              <span className="template__use" aria-hidden>
                Use
                <Icon icon={ArrowRightIcon} size={14} />
              </span>
            </span>
          </span>
        </button>
      </li>
    );
  };
  return (
    <span className="anchor canvas-templates" data-no-drag onPointerDown={(e) => e.stopPropagation()}>
      <Button variant="secondary" size="sm" icon={<Icon icon={LayoutTemplateIcon} />} aria-haspopup="dialog" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        Templates
      </Button>
      <Popover open={open} onClose={() => setOpen(false)} side="bottom" align="end" width={400} aria-label="Templates">
        <div className="templates">
          <div className="templates__head">
            <span className="templates__title">Start from a template</span>
            <span className="templates__note">
              It replaces the canvas. <kbd className="kbd">⌘Z</kbd> brings yours back.
            </span>
          </div>
          {groups.map((g) => (
            <section key={g.kind.id} className="templates__section" aria-label={g.kind.title}>
              <h3 className="eyebrow templates__group">
                {g.kind.title}
                {g.kind.id === kind.id && <span className="templates__yours">Your kind</span>}
              </h3>
              <ul className="templates__list">{g.items.map(row)}</ul>
            </section>
          ))}
        </div>
      </Popover>
    </span>
  );
}
