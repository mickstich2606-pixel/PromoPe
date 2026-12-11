/*
 * A use case's life: a draft you design, a test run on sample data, a sandbox that replays it on recent real data
 * without sending or writing anything, then live on its schedule (pause it, or switch it off back to a draft).
 * What it needs before it can go live is checked here, for Go live in the top bar and for the Manage screen.
 */
import { areaOf, kindOf } from "@/data/taxonomy";
import { defOf, needInputText, needsOf, runOrder, type Graph } from "@/lib/flow";
import { statusOf } from "@/lib/intake";
import { sourcesOf } from "@/lib/report";
import type { Spec, Stage } from "@/lib/spec";

/** Where a blocker or a check takes you to fix it: a step on the canvas, a spec field ("spec:kpis"), or the owner */
export type Fix = string;

/** What stands between the use case and going live */
export type Blocker = { id: string; text: string; stepId?: Fix };

export function blockersOf(graph: Graph, owner: string, spec?: Spec | null): Blocker[] {
  const out: Blocker[] = [];
  if (spec) {
    const kind = kindOf(spec.kind);
    const area = areaOf(spec.area);
    for (const f of kind.fields)
      if (statusOf(f, spec.values, spec.touched, area) === "needed") out.push({ id: `spec:${f.key}`, text: `Spec: ${f.label.toLowerCase()} still needed`, stepId: `spec:${f.key}` });
  }
  out.push(
    ...runOrder(graph)
      .filter((n) => !n.off && needsOf(n, graph).length > 0)
      .map((n) => ({ id: n.id, text: `${n.title}: ${needsOf(n, graph)[0].replace(/^Set: /, "set ").toLowerCase()}`, stepId: n.id })),
  );
  if (spec && kindOf(spec.kind).changesSystem) {
    const s = sourcesOf(graph);
    if (s.write && !s.approval) out.push({ id: "approval", text: "A step writes to a system with no approval before it", stepId: s.write.id });
  }
  if (!owner.trim()) out.push({ id: "owner", text: "The use case has no owner (Outline tab)", stepId: "spec:owner" });
  return out;
}

export type Check = { id: string; label: string; detail: string; ok: boolean; required: boolean; fix?: Fix };

/** Everything Manage checks, in the order it's worth fixing them */
export function readinessOf(spec: Spec, graph: Graph, owner: string, tested: boolean): Check[] {
  const kind = kindOf(spec.kind);
  const area = areaOf(spec.area);
  const needed = kind.fields.filter((f) => statusOf(f, spec.values, spec.touched, area) === "needed");
  const steps = runOrder(graph).filter((n) => !n.off && needsOf(n, graph).length > 0);
  const s = sourcesOf(graph);
  const checks: Check[] = [
    { id: "spec", label: "The spec is complete", detail: needed.length ? `Still needed: ${needed.map((f) => f.label).join(", ")}` : "Every needed field is set", ok: !needed.length, required: true, fix: needed[0] ? `spec:${needed[0].key}` : undefined },
    { id: "subjects", label: "A subject area is picked", detail: areaOf(spec.area)?.subjectAreas.find((x) => x.id === spec.subjects[0])?.name ?? "Pick the data domain it reads", ok: spec.subjects.length > 0, required: false, fix: "subjects" },
    { id: "steps", label: "Every step is set up", detail: steps.length ? `${needInputText(steps)}: ${steps.map((n) => n.title).join(", ")}` : "Nothing is missing", ok: !steps.length, required: true, fix: steps[0]?.id },
    { id: "output", label: kind.changesSystem ? "It writes, or sends its results" : "It sends its results", detail: s.output || s.write ? `${(s.write ?? s.output)!.title}` : "Add Deliver, Notify or Dashboard", ok: !!(s.output || s.write), required: true, fix: "blocks" },
    ...(kind.changesSystem
      ? [{ id: "approval", label: "Nothing is written without an approval", detail: s.approval ? `${s.approval.title} comes first` : "Add an approval before the write step", ok: !s.write || !!s.approval, required: true, fix: s.write?.id }]
      : []),
    ...(s.explain ? [{ id: "checked", label: "The AI narrative is checked", detail: s.check ? `${s.check.title} checks every figure` : "Add a check after the AI step", ok: !!s.check, required: false, fix: s.explain.id }] : []),
    { id: "owner", label: "It has an owner", detail: owner.trim() || "Who answers for it once it's live", ok: !!owner.trim(), required: true, fix: "spec:owner" },
    { id: "tested", label: "A test run passed", detail: tested ? "The latest test run finished" : "Run it once on sample data", ok: tested, required: false, fix: "test" },
  ];
  return checks;
}

export const stageOf = (spec: Spec): Stage => spec.stage ?? "draft";

export const stageLabel: Record<Stage, string> = { draft: "Draft", sandbox: "Sandbox", live: "Live" };

/** The schedule, as its trigger has it */
export const scheduleOf = (graph: Graph) => {
  const t = graph.nodes.find((n) => defOf(n).kind === "trigger");
  return typeof t?.config.when === "string" && t.config.when ? t.config.when : null;
};
