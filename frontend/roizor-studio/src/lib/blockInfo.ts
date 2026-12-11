/*
 * What the block details in the left panel say about a block: how it runs, what it reads, what it hands on,
 * and about how long it takes in a test run.
 */
import { allSubjectAreas, type SubjectBlockType } from "@/data/taxonomy";
import { blockTypes, outputExamples, type StepKind } from "@/data/studio-mock";

/** How each kind of step behaves in a run */
const byKind: Record<StepKind, string> = {
  trigger: "Starts every run on its schedule, or when you run it by hand. Everything else waits for it.",
  automated: "Runs on its own with the data the step before hands it, then passes its result on.",
  ai: "Recommends and explains in plain words. It never decides and never writes; a check after it confirms every figure it uses.",
  check: "Holds every row to its rule. Rows that pass go on; when it fails, the run takes the failure path instead.",
  approval: "Pauses the run until the approver says yes. A rejected run goes back to the decide step with the reason; nothing is written without a yes.",
  exception: "Only runs when the step before it fails – a safe fallback so the run still ends cleanly.",
};

/** More precise, for blocks whose job is clearer than their kind */
const byType: Record<string, string> = {
  browse: "Reads one gold table, read-only, and hands its rows on. Nothing is written back.",
  "read-kpis": "Reads KPIs that are already computed in the registry, read-only.",
  upload: "Reads a CSV or Excel file you upload once; every run uses that file until you replace it.",
  connect: "Reads from a connected source (Drive, SharePoint, a database) at the start of each run, read-only.",
  breakdown: "Splits the figures by the dimensions you choose, so later steps see where a change came from.",
  compare: "Sets each figure against the baseline you choose and hands on the differences.",
  aggregate: "Totals the rows it gets at the grain you choose and hands the totals on.",
  join: "Links two inputs on a shared key; rows without a match are counted and left out.",
  schedule: "Decides whether a run goes ahead unattended or waits for someone to start it.",
  provenance: "Records what was read, computed and said in this run, so every figure can be traced.",
  render: "Builds the report and dashboard from everything before it.",
  deliver: "Sends the finished report to the recipients, once every check before it has passed.",
  flag: "Sends a short notification by email or Teams when the run has something to report.",
  dashboard: "Publishes the results to a live dashboard that updates after each run.",
  outbox: "Writes the approved change to the target system – as a dry run first, and never without an approval before it.",
};

const bySubjectType: Record<SubjectBlockType, string> = {
  read: "Reads its subject area's gold tables, read-only, and hands the rows on.",
  aggregate: "Totals its subject area's rows at the grain you choose and hands the totals on.",
  compare: "Sets each figure against the baseline you choose and hands on the differences.",
  check: byKind.check,
  ai: byKind.ai,
  approval: byKind.approval,
  deliver: "Sends the results to the recipients once every check before it has passed.",
};

/** Roughly how long a step of this kind takes in a test run (see src/lib/useTestRuns.ts) */
const runTime: Record<StepKind, string> = {
  trigger: "about 10 ms",
  automated: "0.1–0.4 s",
  ai: "1.3–1.6 s",
  check: "0.2–0.35 s",
  approval: "0.5–0.7 s in a test run; in a live run, until the approver answers",
  exception: "only on failure",
};

export type BlockInfo = {
  how: string;
  /** The subject area it comes from, if any */
  from: { name: string; tables: string[] } | null;
  settings: { label: string; required: boolean }[];
  /** What it hands to the next step */
  output: string[];
  runTime: string;
};

export function blockInfo(type: string): BlockInfo {
  const def = blockTypes[type];
  const area = allSubjectAreas.find((s) => s.blocks.some((b) => b.id === type));
  const sb = area?.blocks.find((b) => b.id === type);
  const how = byType[type] ?? (sb ? bySubjectType[sb.type] : byKind[def.kind]);
  const output = Object.keys(outputExamples[type] ?? {});
  return {
    how,
    from: area ? { name: area.name, tables: area.goldTables } : null,
    settings: def.fields.map((f) => ({ label: f.label, required: "required" in f && !!f.required })),
    output: output.length ? output : def.kind === "check" ? ["passed", "flagged"] : def.kind === "ai" ? ["recommendation", "explanation"] : ["rows"],
    runTime: runTime[def.kind],
  };
}
