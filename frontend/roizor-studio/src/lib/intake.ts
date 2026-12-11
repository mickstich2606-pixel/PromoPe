/*
 * The rules behind the start screen and the Studio's scope:
 * - each intake field's state (needed, proposed, default, or set by you),
 * - "Describe it": a plain-words description read into a kind, a business area and field values (all proposed),
 * - the starter flow generated from the spec, and the flows the templates make,
 * - the scope: which blocks, tables and stages the chosen kind, business area and subject areas allow.
 */
import { createContext, useContext } from "react";
import {
  areaOf,
  businessAreas,
  coreGroups,
  kindOf,
  kinds,
  type BusinessArea,
  type IntakeField,
  type IntakeValue,
  type Kind,
  type KindId,
  type SubjectArea,
  type Template,
} from "@/data/taxonomy";
import { blockTypes, libraryGroups, stages as defaultStages, type PaletteGroup } from "@/data/studio-mock";
import { COL_W, newId, type FlowEdge, type FlowNode, type Graph } from "@/lib/flow";
import type { Spec } from "@/lib/spec";

/* ---------- Field states ---------- */

export type FieldStatus = "needed" | "proposed" | "default" | "set" | "empty";

const isEmpty = (v: IntakeValue | undefined) => v == null || (Array.isArray(v) ? v.length === 0 : !v.trim());

/** A field's value: what was entered, or else its proposed or default value */
export function valueOf(f: IntakeField, values: Record<string, IntakeValue>, area: BusinessArea | null): IntakeValue {
  if (f.key in values) return values[f.key];
  return f.value?.(area) ?? (f.type === "tags" ? [] : "");
}

export function statusOf(f: IntakeField, values: Record<string, IntakeValue>, touched: string[], area: BusinessArea | null): FieldStatus {
  const v = valueOf(f, values, area);
  if (isEmpty(v)) return f.state === "needed" ? "needed" : "empty";
  if (touched.includes(f.key)) return "set";
  // Filled in without being touched: by its preset, or proposed (also what "Describe it" filled in)
  return f.state === "default" && !(f.key in values) ? "default" : "proposed";
}

export function countStates(kind: Kind, values: Record<string, IntakeValue>, touched: string[], area: BusinessArea | null) {
  const c = { needed: 0, proposed: 0, default: 0, set: 0, empty: 0 };
  for (const f of kind.fields) c[statusOf(f, values, touched, area)]++;
  return c;
}

/** Every field's value, presets included, as the spec keeps them */
export function resolvedValues(kind: Kind, values: Record<string, IntakeValue>, area: BusinessArea | null) {
  return Object.fromEntries(kind.fields.map((f) => [f.key, valueOf(f, values, area)]));
}

/* ---------- Describe it ---------- */

const has = (q: string, re: RegExp) => re.test(q);

/** Reads a description into a kind, a business area and field values. Whatever it can't tell stays for you */
export function draftFromText(text: string): { kind: KindId; area: string | null; values: Record<string, IntakeValue>; found: string[] } {
  const q = text.toLowerCase();
  const kind: KindId = has(q, /\b(optimi[sz]e|tune|tuning|towards? (a |the )?target|lift|maximi[sz]e|minimi[sz]e)\b/)
    ? "process-optimization"
    : has(q, /\b(automatically|re-?order|execute|update the|apply the|set the price|unattended)\b/)
      ? "process-automation"
      : has(q, /\b(recommend|decide|decision|suggest|should we|transfer|discount or|choose between)\b/)
        ? "decision"
        : "analytics";
  const area =
    (has(q, /\b(campaign|roas|cac|ad spend|marketing|email|open rate|bounce|traffic|loyalty|social|promo)/) && "marketing") ||
    (has(q, /\b(stock|sell-?through|cover|transfer|markdown|merchandis|assortment)/) && "merchandising") ||
    (has(q, /\b(margin|p&l|finance|revenue|payment|budget variance)/) && "finance") ||
    (has(q, /\b(inventory|supply|replenish|re-?order|warehouse)/) && "inventory") ||
    (has(q, /\b(price|pricing)/) && "pricing") ||
    (has(q, /\b(store ops|footfall|staffing|shift)/) && "stores") ||
    (has(q, /\b(e-?commerce|online|checkout|cart)/) && "ecommerce") ||
    (has(q, /\b(workforce|hr|headcount|rota)/) && "workforce") ||
    null;
  const values: Record<string, IntakeValue> = { goal: text.trim() };
  const found = ["the goal"];
  const freq = has(q, /every (monday|week)|weekly/)
    ? "Every Monday, 07:00"
    : has(q, /every (weekday|day|morning)|daily/)
      ? "Every weekday, 07:00"
      : has(q, /month/)
        ? "First of the month, 07:00"
        : null;
  if (freq) {
    values[kind === "decision" ? "cadence" : "frequency"] = freq;
    found.push("how often");
  }
  const emails = text.match(/[^\s@,;]+@[^\s@,;]+\.[a-z]{2,}/gi) ?? [];
  const team = text.match(/\b(?:to|for) (?:the )?([A-Z][\w&]*(?: [A-Z][\w&]*)? team)\b/);
  const recipients = [...emails, ...(team ? [team[1]] : [])];
  if (recipients.length && kind === "analytics") {
    values.recipients = recipients;
    found.push("who gets it");
  }
  if (kind === "analytics") {
    const kpis = businessAreas.flatMap((a) => a.subjectAreas.flatMap((s) => s.kpis)).filter((k) => q.includes(k.toLowerCase().replace(/ %$/, "")));
    if (kpis.length) {
      values.kpis = [...new Set(kpis)];
      found.push("the KPIs");
    }
    if (has(q, /last year/)) values.compare = "Same period last year";
  }
  if (area) found.push("the business area");
  return { kind, area, values, found };
}

/** A short name for the use case, from its goal */
export function titleFrom(goal: string, kind: Kind) {
  const g = goal
    .trim()
    .replace(/^(every (monday|week|weekday|day|morning|month)|weekly|daily|monthly)[, ]*/i, "")
    .replace(/[.!].*$/, "");
  if (!g) return `New ${kind.title.toLowerCase()}`;
  const words = g.split(/\s+/).slice(0, 7).join(" ");
  return words[0].toUpperCase() + words.slice(1) + (g.split(/\s+/).length > 7 ? "…" : "");
}

/* ---------- Flows ---------- */

const node = (type: string, column: number, y: number, config: FlowNode["config"] = {}, title?: string, description?: string): FlowNode => ({
  id: newId(type),
  type,
  title: title ?? blockTypes[type].title,
  description: description ?? blockTypes[type].description,
  x: column * COL_W,
  y,
  config,
});
const edge = (from: FlowNode, to: FlowNode, port: FlowEdge["port"] = "out"): FlowEdge => ({ id: newId("e"), from: from.id, to: to.id, port });

/** The flow a new use case opens with, from its spec: the trigger, and where its results go. A kind that changes
 *  a target system also gets its approval and its write step, since nothing is written without one */
export function starterGraph(spec: Pick<Spec, "kind" | "values">): Graph {
  const v = spec.values;
  const str = (k: string) => (typeof v[k] === "string" ? (v[k] as string) : "");
  const list = (k: string) => (Array.isArray(v[k]) ? (v[k] as string[]) : []);
  const trigger = node("trigger", 0, 40, { when: str("frequency") || str("cadence") || null });
  if (!kindOf(spec.kind).changesSystem) {
    const channel = str("channel");
    const out =
      channel === "Microsoft Teams"
        ? node("flag", 4, 40, { channel: "Microsoft Teams", to: list("recipients") })
        : channel === "Dashboard only"
          ? node("dashboard", 4, 40)
          : node("deliver", 4, 40, { recipients: list("recipients") });
    return { nodes: [trigger, out], edges: [edge(trigger, out)] };
  }
  const approve = node("approval", 3, 40, { approver: str("approver") || null });
  const rejected = node("exception", 3, 280, {}, "If rejected", "Goes back to the decide step with the approver's reason.");
  const target = str("target").split(" · ")[0] || null;
  const write = node("outbox", 4, 40, { target: target === "Outbox" || target === "ERP" || target === "Pricing engine" ? target : null, dryRun: "Dry run first" });
  return { nodes: [trigger, approve, rejected, write], edges: [edge(trigger, approve), edge(approve, write), edge(approve, rejected, "fail")] };
}

/** A template's flow, with fresh ids so it can be loaded more than once */
export function templateGraph(t: Template): Graph {
  const byId = new Map<string, FlowNode>();
  for (const s of t.steps) byId.set(s.id, node(s.type, s.column, s.y, s.config ?? {}, s.title, s.description));
  return {
    nodes: [...byId.values()],
    edges: t.edges.map(([from, to, port]) => edge(byId.get(from)!, byId.get(to)!, port ?? "out")),
  };
}

/* ---------- Scope ---------- */

export type ScopeGroup = PaletteGroup & { icon?: SubjectArea["icon"]; tables?: string[]; collapsible?: boolean };

export type Scope = {
  kind: Kind;
  area: BusinessArea | null;
  /** The subject area picked (one at a time), as a list so a later version can allow more */
  subjects: SubjectArea[];
  /** What the left panel and the + pickers offer: the subject areas' blocks first, then the ones always there */
  groups: ScopeGroup[];
  stages: string[];
  /** Spec fields still needed */
  needed: number;
};

export function scopeOf(spec: Pick<Spec, "kind" | "area" | "subjects" | "values" | "touched"> | null): Scope {
  if (!spec) return { kind: kinds[0], area: null, subjects: [], groups: libraryGroups, stages: [...defaultStages], needed: 0 };
  const kind = kindOf(spec.kind);
  const area = areaOf(spec.area);
  // One subject area at a time
  const subjects = (area?.subjectAreas ?? []).filter((s) => s.id === spec.subjects[0]);
  const groups: ScopeGroup[] = [
    ...subjects.map((s) => ({ id: s.id, title: s.name, icon: s.icon, tables: s.goldTables, types: s.blocks.map((b) => b.id) })),
    ...coreGroups.map((g) => ({ ...g, collapsible: g.id === "core" })),
    ...(kind.changesSystem ? [{ id: "write", title: "Write", types: ["outbox"] }] : []),
  ];
  return { kind, area, subjects, groups, stages: kind.stages, needed: countStates(kind, spec.values, spec.touched, area).needed };
}

export const ScopeContext = createContext<Scope>(scopeOf(null));
export const useScope = () => useContext(ScopeContext);

/* ---------- KPIs ---------- */

const norm = (k: string) => k.toLowerCase().replace(/[%·]/g, "").replace(/\s+/g, " ").trim();

/** The KPIs of the spec's own list that a subject area covers */
export function covers(subject: SubjectArea, wanted: string[]) {
  const have = subject.kpis.map(norm);
  return wanted.filter((w) => have.some((h) => h === norm(w) || h.includes(norm(w)) || norm(w).includes(h)));
}

/** The subject areas that cover any of the KPIs asked for: what the left panel proposes first */
export function suggestedSubjects(areaId: string | null, values: Record<string, IntakeValue>) {
  const wanted = Array.isArray(values.kpis) ? (values.kpis as string[]) : [];
  return (areaOf(areaId)?.subjectAreas ?? []).filter((s) => covers(s, wanted).length > 0).map((s) => s.id);
}

export type FlowKpi = { name: string; id: string; from: string | null; asked: boolean };

/** Registry id for a KPI name, as the gold layer names it */
export const kpiId = (name: string) => `abb__${norm(name).replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "")}`;

/** The KPIs this use case reports on: the ones asked for first, then the ones the picked subject areas bring */
export function kpisOf(spec: Pick<Spec, "area" | "subjects" | "values"> | null): FlowKpi[] {
  if (!spec) return [];
  const subjects = subjectAreasFor(spec);
  const asked = Array.isArray(spec.values.kpis) ? (spec.values.kpis as string[]) : [];
  const out: FlowKpi[] = asked.map((name) => ({ name, id: kpiId(name), from: subjects.find((s) => covers(s, [name]).length)?.name ?? null, asked: true }));
  for (const s of subjects) for (const k of s.kpis) if (!out.some((o) => norm(o.name) === norm(k))) out.push({ name: k, id: kpiId(k), from: s.name, asked: false });
  return out;
}

const subjectAreasFor = (spec: Pick<Spec, "area" | "subjects">) => (areaOf(spec.area)?.subjectAreas ?? []).filter((s) => s.id === spec.subjects[0]);

/** The sections a kind's fields are grouped in, on the start screen and in the Outline. Anything not listed is part
 *  of what the use case covers */
const fieldGroupOf: Record<string, "delivery" | "safety"> = {
  recipients: "delivery", channel: "delivery", frequency: "delivery", cadence: "delivery", condition: "delivery",
  approver: "safety", noResponse: "safety", target: "safety", guardrails: "safety", changeLimit: "safety", rollback: "safety",
};
export const fieldGroupTitle = { covers: "What it covers", delivery: "When and to whom", safety: "Approval and safety" } as const;
export function groupFields<F extends { key: string }>(fields: F[]) {
  return (["covers", "delivery", "safety"] as const)
    .map((group) => ({ group, title: fieldGroupTitle[group], fields: fields.filter((f) => (fieldGroupOf[f.key] ?? "covers") === group) }))
    .filter((g) => g.fields.length);
}
