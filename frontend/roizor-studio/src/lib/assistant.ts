/*
 * The Assistant's "brain": it reads a question in plain words, works out what's being asked and about which
 * step, block or setting, inspects the flow, and answers from it.
 *
 * It runs entirely in the browser on the flow as it is now: no model, no network. It proposes changes as
 * actions (set a value, connect two steps, add or remove a step, run Validate…) that the person applies with a
 * button: the Assistant never changes anything by itself.
 */
import { blockTypes, kpis as registryKpis, outputExamples, type FieldDef } from "@/data/studio-mock";
import { defOf, isStep, kindLabel, needInputText, needsOf, runOrder, stageIndexOf, stageNames, summaryOf, type ConfigValue, type FlowNode, type Graph } from "@/lib/flow";

/* ---------- What an answer is made of ---------- */

/** A change or command the person can apply from an answer */
export type AssistantAction =
  | { type: "setConfig"; step: string; key: string; value: ConfigValue; label: string }
  | { type: "connect"; from: string; to: string; label: string }
  | { type: "addAfter"; block: string; after: string | null; label: string }
  | { type: "remove"; step: string; label: string }
  | { type: "setOff"; step: string; off: boolean; label: string }
  | { type: "owner"; value: string; label: string }
  | { type: "rename"; value: string; label: string }
  | { type: "select"; step: string; label: string }
  | { type: "validate"; label: string }
  | { type: "simulate"; label: string }
  | { type: "golive"; label: string };

/** Something the Assistant looked at to answer, shown as a tool call */
export type Inspection = { name: string; summary: string; args?: unknown; result?: unknown };

export type Reply<A = AssistantAction> = {
  /** What it understood the question to be about */
  intent: string;
  text: string;
  /** Bulleted details under the text */
  points?: string[];
  /** Steps the answer names: "Go to" buttons */
  steps: string[];
  /** Changes it proposes; nothing happens until one is applied */
  actions: A[];
  checks: Inspection[];
  /** Questions that make sense next */
  followUps: string[];
};

export type AssistantContext = {
  graph: Graph;
  title: string;
  owner: string;
  /** The step selected on the canvas */
  selected: FlowNode | null;
  /** The page it's open on: Design (the canvas), Report, Runs or Manage. Its first suggestions follow the page */
  page?: "design" | "report" | "runs" | "manage";
  live: boolean;
  /** What stands between it and going live, as Go live and Manage list it (src/lib/lifecycle.ts) */
  blockers?: string[];
  /** It writes to a system (after an approval), rather than only reading */
  writes?: boolean;
  /** The KPIs this use case reports on (src/lib/intake.ts kpisOf) */
  kpis?: { id: string; title: string }[];
};

/* ---------- Reading the question ---------- */

const STOP = new Set(
  "a an the this that these those it its is are was be to of in on for and or with from by at as do does did can could would should will what which who whom how why when where me my we our you your i please step steps flow use case report".split(
    " ",
  ),
);

/** Words that say what to do, not which step: "explain this flow" isn't about the step called "Explains" */
const VERBS = new Set(
  "explain explains explained tell describe show fix fixes add adds remove delete set change make run runs need needs work works check checks send sends use uses".split(" "),
);

const words = (s: string) =>
  s
    .toLowerCase()
    .replace(/[“”"'’`]/g, "")
    .split(/[^a-z0-9@._-]+/)
    .filter(Boolean);

/** Other ways people name the library's blocks */
const blockSynonyms: Record<string, string[]> = {
  browse: ["browse", "existing data", "table", "dataset"],
  upload: ["upload", "file", "spreadsheet", "excel", "csv"],
  connect: ["connect a source", "source", "connector", "database", "snowflake", "postgres", "sharepoint", "google drive"],
  compare: ["compare", "comparison", "baseline", "versus", "vs"],
  aggregate: ["aggregate", "sum", "total", "roll up", "rollup", "group"],
  join: ["join", "merge", "combine"],
  explain: ["explain", "narrative", "commentary", "summary", "summarise", "summarize", "ai step"],
  threshold: ["threshold", "limit", "guardrail", "rule"],
  freshness: ["freshness", "stale", "fresh", "old data"],
  approval: ["approval", "approver", "approve", "sign off", "sign-off", "signoff", "review", "human"],
  flag: ["flag", "alert", "notify", "notification", "teams", "message"],
  dashboard: ["dashboard"],
};

/** The block type a question names, if any */
function blockIn(q: string): string | null {
  // The one named first: in "add an approval after explains" that's the approval
  let best: { type: string; at: number; len: number } | null = null;
  for (const [type, names] of Object.entries(blockSynonyms)) {
    for (const n of [blockTypes[type]?.title.toLowerCase() ?? "", ...names]) {
      const m = n ? new RegExp(`\\b${n.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}\\b`).exec(q) : null;
      if (m && (!best || m.index < best.at || (m.index === best.at && n.length > best.len))) best = { type, at: m.index, len: n.length };
    }
  }
  return best?.type ?? null;
}

/**
 * The steps a question names, best match first: by the step's title, its block's name, or the words they share.
 * "this", "it" and "selected" mean the selected step.
 */
function stepsIn(q: string, ctx: AssistantContext): FlowNode[] {
  const qw = new Set(words(q).filter((w) => !STOP.has(w) && !VERBS.has(w) && w.length > 2));
  const scored = ctx.graph.nodes
    .map((n) => {
      const title = n.title.toLowerCase();
      const block = defOf(n).title.toLowerCase();
      let score = 0;
      // The whole title, as words – unless it's just a verb ("Runs")
      if (!VERBS.has(title) && new RegExp(`\\b${title.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}\\b`).test(q)) score += 10 + title.length / 10;
      else if (block !== "trigger" && q.includes(block)) score += 6;
      if (n.id.length > 3 && qw.has(n.id)) score += 6;
      const tw = words(`${title} ${block}`).filter((w) => !STOP.has(w) && !VERBS.has(w) && w.length > 2);
      for (const w of tw) {
        if (qw.has(w)) score += 3;
        else if ([...qw].some((x) => x.length > 4 && (x.startsWith(w.slice(0, 5)) || w.startsWith(x.slice(0, 5))))) score += 1.5;
      }
      return { n, score };
    })
    .filter((s) => s.score >= 3)
    .sort((a, b) => b.score - a.score)
    .map((s) => s.n);
  const pointsAtSelection = /\b(this|it|selected|current|that one)\b/.test(q) && ctx.selected;
  if (pointsAtSelection && !scored.length) return [ctx.selected!];
  return scored;
}

/* ---------- Facts about the flow ---------- */

const lower = (s: string) => s.replace(/^Set: /, "set ").toLowerCase();
const quote = (n: FlowNode) => `“${n.title}”`;
const noDot = (s: string) => s.replace(/\.+$/, "");
/** "an AI step", "an automated step", "a check step" */
const kindPhrase = (k: FlowNode) => {
  const label = kindLabel[defOf(k).kind].replace(/ step$/i, "");
  return `${/^[aeiou]/i.test(label) ? "an" : "a"} ${label === "AI" ? label : label.toLowerCase()} step`;
};
const list = (xs: string[]) => (xs.length <= 1 ? xs.join("") : `${xs.slice(0, -1).join(", ")} and ${xs.at(-1)}`);
const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
const isEmpty = (v: ConfigValue | undefined) => v == null || v === "" || (Array.isArray(v) && v.length === 0);

function waitingOf(ctx: AssistantContext) {
  return runOrder(ctx.graph).filter((n) => !n.off && needsOf(n, ctx.graph).length);
}

function blockersOf(ctx: AssistantContext): string[] {
  if (ctx.blockers) return ctx.blockers;
  const out = waitingOf(ctx).map((n) => `${n.title}: ${lower(needsOf(n, ctx.graph)[0])}`);
  if (!ctx.owner.trim()) out.push("the use case has no owner");
  return out;
}

const into = (n: FlowNode, g: Graph) => g.edges.filter((e) => e.to === n.id).map((e) => g.nodes.find((x) => x.id === e.from)).filter((x): x is FlowNode => !!x);
const outOf = (n: FlowNode, g: Graph) => g.edges.filter((e) => e.from === n.id).map((e) => g.nodes.find((x) => x.id === e.to)).filter((x): x is FlowNode => !!x);

const readFlow = (ctx: AssistantContext): Inspection => ({
  name: "read_flow",
  summary: `Read ${plural(ctx.graph.nodes.length, "step")} and ${plural(ctx.graph.edges.length, "connection")}`,
  args: { use_case: ctx.title },
  result: { steps: ctx.graph.nodes.length, connections: ctx.graph.edges.length, ai_steps: ctx.graph.nodes.filter((n) => defOf(n).kind === "ai").length },
});

const checkStep = (n: FlowNode, ctx: AssistantContext): Inspection => ({
  name: "check_step",
  summary: `Checked ${quote(n)}`,
  args: { step: n.id },
  result: { kind: defOf(n).kind, on: !n.off, needs: needsOf(n, ctx.graph), settings: summaryOf(n) || null },
});

/** The previous step in its column order: the natural one to connect from */
function connectFromCandidates(n: FlowNode, g: Graph): FlowNode[] {
  return g.nodes
    .filter((x) => x.id !== n.id && x.x < n.x && defOf(x).kind !== "exception")
    .sort((a, b) => b.x - a.x || Math.abs(a.y - n.y) - Math.abs(b.y - n.y))
    .slice(0, 2);
}

/** Proposed fixes for one step: an option button per choice for a select, a connection for a missing link */
function fixesFor(n: FlowNode, ctx: AssistantContext): { actions: AssistantAction[]; notes: string[] } {
  const actions: AssistantAction[] = [];
  const notes: string[] = [];
  for (const f of defOf(n).fields) {
    if (!("required" in f && f.required) || !isEmpty(n.config[f.key])) continue;
    if (f.type === "select") {
      for (const o of f.options) actions.push({ type: "setConfig", step: n.id, key: f.key, value: o, label: `${f.label}: ${o}` });
    } else {
      notes.push(`${n.title} needs ${f.label.toLowerCase()} – ${f.type === "tags" ? "tell me who, e.g. “send it to finance@company.com”, or" : "type it in"} its properties.`);
      actions.push({ type: "select", step: n.id, label: `Open ${n.title}` });
    }
  }
  if (defOf(n).kind !== "trigger" && !ctx.graph.edges.some((e) => e.to === n.id)) {
    for (const c of connectFromCandidates(n, ctx.graph)) actions.push({ type: "connect", from: c.id, to: n.id, label: `Connect ${c.title} → ${n.title}` });
  }
  return { actions, notes };
}

/** The value a "set …" question asks for, matched against a field's choices or pulled out of the words */
function valueFor(f: FieldDef, q: string, raw: string): ConfigValue | null {
  if (f.type === "select") {
    // Everyday words for the schedule's choices
    const said = q.replace(/\bmonthly\b/, "first of the month").replace(/\bdaily\b/, "every weekday").replace(/\bweekly\b/, "every monday").replace(/\bmanual(ly)?\b/, "on demand");
    const qw = new Set(words(said));
    const scored = f.options
      .map((o) => ({ o, s: words(o).filter((w) => !STOP.has(w) && qw.has(w)).length + (said.includes(o.toLowerCase()) ? 5 : 0) }))
      .filter((x) => x.s > 0)
      .sort((a, b) => b.s - a.s);
    return scored[0]?.o ?? null;
  }
  if (f.type === "number") {
    const m = q.match(/(-?\d+(?:\.\d+)?)/);
    return m ? Number(m[1]) : null;
  }
  if (f.type === "tags") {
    const emails = raw.match(/[\w.+-]+@[\w-]+\.[\w.-]+/g);
    if (emails?.length) return emails;
    const m = raw.match(/\b(?:to|is|are|as)\s+(.+?)\s*[.?!]?$/i);
    return m ? m[1].split(/\s*(?:,|\band\b)\s*/).filter(Boolean) : null;
  }
  const m = raw.match(/\b(?:to|is|as|=)\s+[“"']?(.+?)[”"']?\s*[.?!]?$/i);
  return m ? m[1].trim() : null;
}

/** The field a question is about: by its label, its key, or a word they share */
function fieldIn(n: FlowNode, q: string): FieldDef | null {
  const fields = defOf(n).fields;
  const hit =
    fields.find((f) => q.includes(f.label.toLowerCase())) ??
    fields.find((f) => q.includes(f.key.toLowerCase())) ??
    fields.find((f) => words(f.label).some((w) => !STOP.has(w) && w.length > 3 && q.includes(w)));
  if (hit) return hit;
  // "schedule it", "send it to…", "approved by…": the step's one required field
  if (/\b(schedule|every|daily|weekly|monthly|weekday|monday|on demand|manual)\b/.test(q)) return fields.find((f) => f.key === "when") ?? null;
  if (/\b(send|deliver|email|recipient)/.test(q)) return fields.find((f) => f.type === "tags" && "required" in f && f.required) ?? null;
  if (/\b(approv|sign)/.test(q)) return fields.find((f) => f.key === "approver") ?? null;
  return null;
}

/* ---------- Answering ---------- */

const reply = (r: Partial<Reply> & Pick<Reply, "intent" | "text">): Reply => ({
  steps: [],
  actions: [],
  checks: [],
  ...r,
  followUps: [...new Set(r.followUps ?? [])].slice(0, 5),
});

/** What it can do: shown for "help" and when a question doesn't land */
export const capabilities = [
  "Which steps need input?",
  "Fix what's missing",
  "Explain this flow",
  "Is it ready to go live?",
  "What does the AI step do?",
  "Add an approval after Explains",
  "Run every weekday",
  "Start a test run",
];

/** Questions to offer next, from where the flow stands */
export function suggestionsFor(ctx: AssistantContext): string[] {
  const out: string[] = [];
  const s = ctx.selected;
  if (s) {
    if (needsOf(s, ctx.graph).length && !s.off) out.push(`Fix ${s.title}`);
    out.push(`Explain ${s.title}`);
  }
  const waiting = waitingOf(ctx);
  if (waiting.length) out.push("Which steps need input?", "Fix what's missing");
  else out.push("Start a test run");
  out.push("Explain this flow", ctx.live ? "What's live?" : "Is it ready to go live?");
  // Off the canvas, what the page is about comes first: Runs is about running it, Manage about going live
  const first = ctx.page === "runs" ? ["Start a test run"] : ctx.page === "manage" ? [ctx.live ? "What's live?" : "Is it ready to go live?"] : ctx.page === "report" ? ["Explain this flow"] : [];
  // And on every page, what the page itself is for
  return [...[...new Set([...first, ...out])].slice(0, 4), "What's on this page?"];
}

export function answer(question: string, ctx: AssistantContext): Reply {
  const raw = question.trim();
  const q = raw.toLowerCase().replace(/[“”]/g, '"').replace(/[’]/g, "'");
  const g = ctx.graph;
  const order = runOrder(g);
  const steps = order.filter(isStep);
  const named = stepsIn(q, ctx);
  const target = named[0] ?? null;
  const block = blockIn(q);
  const flowCheck = readFlow(ctx);
  const follow = suggestionsFor(ctx);

  if (!raw) return reply({ intent: "empty", text: "Ask me anything about this use case.", followUps: capabilities.slice(0, 4) });

  /* Greetings and thanks */
  if (/^(hi|hello|hey|good (morning|afternoon|evening))\b/.test(q) && q.split(/\s+/).length <= 4)
    return reply({ intent: "greeting", text: `Hi! I've read “${ctx.title}”. Ask me what it does, what's missing, or to change something – I'll propose it and you apply it.`, followUps: follow });
  if (/^(thanks|thank you|thx|great|perfect|ok|okay|cool|nice)\b/.test(q) && q.split(/\s+/).length <= 4)
    return reply({ intent: "thanks", text: "Glad to help. Anything else about the flow?", followUps: follow });

  /* The page: what it's for and what's on it. "What's on the Report page?" asks about another one */
  const otherPage = q.match(/\b(design|canvas|report|runs?|manage)\s+(page|tab|view|screen)\b/)?.[1];
  // A bare "what is this?" with a step selected is about the step
  if (otherPage || (PAGE_QUESTION.test(q) && !(ctx.selected && /^what('s| is) this\??$/.test(q)))) {
    const page: Page = otherPage === "canvas" ? "design" : otherPage === "run" ? "runs" : ((otherPage as Page | undefined) ?? ctx.page ?? "design");
    return pageTour(page, ctx, flowCheck);
  }

  /* Help */
  if (/\b(help|what can you do|how do (i|you) use|what do you know|capabilit)/.test(q))
    return reply({
      intent: "help",
      text: "I read this flow and answer from it. I can:",
      points: [
        "Explain the flow or any step, and what it hands on",
        "Find what's missing and propose fixes you can apply",
        "Add, remove, connect or switch off steps, and change settings",
        "Check whether it's ready to go live, and run Validate or a test run",
        "Tell you about the data, the KPIs and what the AI is allowed to do",
      ],
      followUps: capabilities.slice(0, 5),
    });

  /* Rename the use case */
  const rename = raw.match(/\brename (?:the )?(?:use case|report|this|it)?\s*(?:to|as)\s+[“"']?(.+?)[”"']?\s*[.?!]?$/i);
  if (rename)
    return reply({
      intent: "rename",
      text: `I can rename the use case from “${ctx.title}” to “${rename[1]}”.`,
      actions: [{ type: "rename", value: rename[1], label: `Rename to “${rename[1]}”` }],
      checks: [flowCheck],
    });

  /* Owner */
  if (/\b(owner|owned by|who owns|responsible)\b/.test(q)) {
    const m = raw.match(/\b(?:owner (?:is|to|should be|=)|owned by|set (?:the )?owner (?:to|as)|make)\s+[“"']?(.+?)[”"']?(?:\s+(?:the )?owner)?\s*[.?!]?$/i);
    if (m && !/^(who|what)/i.test(m[1]))
      return reply({ intent: "owner", text: `I can make ${m[1]} the owner of this use case.`, actions: [{ type: "owner", value: m[1], label: `Set owner: ${m[1]}` }], checks: [flowCheck] });
    return reply({
      intent: "owner",
      text: ctx.owner.trim()
        ? `${ctx.owner} owns this use case.`
        : "No one owns this use case yet, and it can't go live without an owner. Tell me who, e.g. “set the owner to Finance ops”, or fill it in the Outline tab.",
      checks: [flowCheck],
      followUps: follow,
    });
  }

  /* Add a step */
  if (/\b(add|insert|include|append|put in|need an?|want an?)\b/.test(q) && (block || /\bstep\b/.test(q))) {
    if (!block)
      return reply({
        intent: "add",
        text: "Which kind of step? These are the ones in the library:",
        actions: ["approval", "threshold", "freshness", "explain", "flag", "dashboard"].map((b) => ({ type: "addAfter" as const, block: b, after: ctx.selected?.id ?? null, label: `Add ${blockTypes[b].title}` })),
        checks: [flowCheck],
      });
    // "after X" / "before X": otherwise after the selected step, or at the end of the main line
    const after = q.match(/\b(after|following|behind)\b/) ? named.find((n) => n.type !== block) ?? ctx.selected : ctx.selected ?? order.filter((n) => defOf(n).kind !== "exception").at(-1) ?? null;
    const def = blockTypes[block];
    return reply({
      intent: "add",
      text: after
        ? `I can add ${/^[aeiou]/i.test(def.title) ? "an" : "a"} ${def.title} step after ${quote(after)} and connect it. ${noDot(def.description)}.`
        : `I can add ${/^[aeiou]/i.test(def.title) ? "an" : "a"} ${def.title} step. ${noDot(def.description)}.`,
      actions: [{ type: "addAfter", block, after: after?.id ?? null, label: `Add ${def.title}${after ? ` after ${after.title}` : ""}` }],
      steps: after ? [after.id] : [],
      checks: [flowCheck, ...(after ? [checkStep(after, ctx)] : [])],
    });
  }

  /* Remove a step */
  if (/\b(remove|delete|drop|get rid of)\b/.test(q)) {
    if (/\b(connection|link|line|edge)\b/.test(q) && named.length >= 2) {
      const [a, b] = named;
      const e = g.edges.find((x) => (x.from === a.id && x.to === b.id) || (x.from === b.id && x.to === a.id));
      if (e) return reply({ intent: "disconnect", text: `Click the line between ${quote(a)} and ${quote(b)} on the canvas, then its ×, or use the × next to it in either step's properties.`, steps: [a.id, b.id], checks: [flowCheck] });
    }
    if (!target)
      return reply({
        intent: "remove",
        text: block ? `There's no ${blockTypes[block].title} step in this flow.` : "Which step should go? Name it, or select it on the canvas and ask again.",
        checks: [flowCheck],
        followUps: follow,
      });
    const downstream = outOf(target, g);
    return reply({
      intent: "remove",
      text: `Removing ${quote(target)} also removes its ${plural(g.edges.filter((e) => e.from === target.id || e.to === target.id).length, "connection")}${downstream.length ? `, so ${list(downstream.map(quote))} would lose ${downstream.length === 1 ? "its input" : "their input"}` : ""}. Undo (⌘Z) brings it back.`,
      actions: [{ type: "remove", step: target.id, label: `Remove ${target.title}` }],
      steps: [target.id],
      checks: [checkStep(target, ctx)],
    });
  }

  /* Switch a step off or on */
  const off = /\b(turn|switch|set)\s+(it\s+|.+\s+)?off\b|\bdisable|\bdeactivate|\bpause|\bskip\b/.test(q);
  const on = /\b(turn|switch|set)\s+(it\s+|.+\s+)?on\b|\benable|\bactivate|\bresume|\bunskip/.test(q);
  if ((off || on) && target)
    return reply({
      intent: "toggle",
      text: off
        ? `With ${quote(target)} off it stays on the canvas, dimmed, and runs skip it.${needsOf(target, g).length ? " That also takes it off the list of things to fix before going live." : ""}`
        : `${quote(target)} will run again${needsOf(target, g).length ? `, but it still needs: ${needsOf(target, g).map(lower).join("; ")}` : ""}.`,
      actions: [{ type: "setOff", step: target.id, off, label: `${off ? "Switch off" : "Switch on"} ${target.title}` }],
      steps: [target.id],
      checks: [checkStep(target, ctx)],
    });

  /* Connect two steps */
  if (/\b(connect|link|wire|hook up|join up)\b/.test(q) && !/connect a source/.test(q)) {
    if (named.length >= 2) {
      // "connect A to B": the one named first runs first
      const [a, b] = [...named.slice(0, 2)].sort((x, y) => q.indexOf(x.title.toLowerCase()) - q.indexOf(y.title.toLowerCase()));
      const exists = g.edges.some((e) => e.from === a.id && e.to === b.id);
      return reply({
        intent: "connect",
        text: exists ? `${quote(a)} already leads into ${quote(b)}.` : `I can connect ${quote(a)} to ${quote(b)}, so ${b.title} runs after ${a.title}.`,
        actions: exists ? [] : [{ type: "connect", from: a.id, to: b.id, label: `Connect ${a.title} → ${b.title}` }],
        steps: [a.id, b.id],
        checks: [checkStep(a, ctx), checkStep(b, ctx)],
      });
    }
    const loose = target ? [target] : g.nodes.filter((n) => defOf(n).kind !== "trigger" && !g.edges.some((e) => e.to === n.id));
    if (!loose.length) return reply({ intent: "connect", text: "Every step already has something leading into it.", checks: [flowCheck], followUps: follow });
    return reply({
      intent: "connect",
      text: loose.length === 1 ? `${quote(loose[0])} could take its input from:` : `${plural(loose.length, "step")} have nothing leading into them. Suggested connections:`,
      actions: loose.flatMap((n) => connectFromCandidates(n, g).map((c) => ({ type: "connect" as const, from: c.id, to: n.id, label: `Connect ${c.title} → ${n.title}` }))),
      steps: loose.map((n) => n.id),
      checks: [flowCheck, ...loose.map((n) => checkStep(n, ctx))],
    });
  }

  /* Run Validate or a test run */
  if (/\b(simulat|dry run|test run|try it|test it|run it once|run a test)/.test(q))
    return reply({
      intent: "simulate",
      text: `A test run walks the trigger and the ${plural(order.filter(isStep).length, "step")} in order with the sample payload and times each one; the run panel under the canvas shows it. ${waitingOf(ctx).length ? `${needInputText(waitingOf(ctx))}, so ${waitingOf(ctx).length === 1 ? "it" : "they"} will be skipped.` : "Every step is ready, so none will be skipped."}`,
      actions: [{ type: "simulate", label: "Start a test run" }],
      checks: [flowCheck],
    });
  if (/\bvalidat|run (the )?checks|check (the |this )?(flow|use case|everything)\b/.test(q))
    return reply({
      intent: "validate",
      text: waitingOf(ctx).length ? `Validate will flag ${plural(waitingOf(ctx).length, "step")} and select the first one.` : "Validate will find nothing missing.",
      actions: [{ type: "validate", label: "Validate now" }],
      checks: [flowCheck],
    });

  /* The AI, and what it may do */
  if (/\b(ai|a\.i\.|llm|model|gpt|claude|hallucinat|safe|safety|trust|govern|risk|decide|decision|read[- ]only|change (the )?data|privacy)\b/.test(q) && !/\b(set|add|remove|delete|turn|switch)\b/.test(q) && (!target || defOf(target).kind === "ai")) {
    const ai = steps.filter((n) => defOf(n).kind === "ai");
    const checksAfter = ai.flatMap((n) => outOf(n, g)).filter((n) => defOf(n).kind === "check");
    return reply({
      intent: "ai",
      text: `${plural(ai.length, "step")} ${ai.length === 1 ? "uses" : "use"} AI${ai.length ? `: ${list(ai.map(quote))}` : ""}. The AI explains the numbers in words; it never decides anything and never changes data.`,
      points: [
        "The whole use case is read-only: it reads KPIs and tables, and writes only the report.",
        checksAfter.length ? `${list(checksAfter.map(quote))} checks every figure the AI writes against the numbers.` : "Nothing checks the AI's figures yet – consider adding a check step after it.",
        g.nodes.some((n) => defOf(n).kind === "exception") ? "If a figure doesn't match, the narrative is held back and the report goes out with the numbers only." : "There's no failure path yet.",
      ],
      steps: [...ai, ...checksAfter].map((n) => n.id),
      checks: [flowCheck, ...ai.map((n) => checkStep(n, ctx))],
      followUps: follow,
    });
  }

  /* Change a setting */
  const wantsSet = /\b(set|change|make|use|switch to|update|schedule|against|versus|vs|run (it )?(every|on|at|daily|weekly|monthly)|send (it )?to|deliver (it )?to|approved by|approver)\b/.test(q);
  if (wantsSet && !/\bowner\b/.test(q)) {
    // The step: named, or the one whose fields the question mentions, or the selected one
    const candidates = target ? [target] : [...(ctx.selected ? [ctx.selected] : []), ...g.nodes];
    for (const n of candidates) {
      const f = fieldIn(n, q);
      if (!f) continue;
      const v = valueFor(f, q, raw);
      if (v == null || (Array.isArray(v) && !v.length)) {
        if (f.type === "select")
          return reply({
            intent: "set",
            text: `${f.label} for ${quote(n)} can be:`,
            actions: f.options.map((o) => ({ type: "setConfig" as const, step: n.id, key: f.key, value: o, label: o })),
            steps: [n.id],
            checks: [checkStep(n, ctx)],
          });
        continue;
      }
      const shown = Array.isArray(v) ? v.join(", ") : String(v);
      return reply({
        intent: "set",
        text: `I can set ${f.label.toLowerCase()} on ${quote(n)} to ${shown}${isEmpty(n.config[f.key]) ? "" : ` (it's ${Array.isArray(n.config[f.key]) ? (n.config[f.key] as string[]).join(", ") : n.config[f.key]} now)`}.`,
        actions: [{ type: "setConfig", step: n.id, key: f.key, value: v, label: `Set ${f.label}: ${shown}` }],
        steps: [n.id],
        checks: [checkStep(n, ctx)],
      });
    }
    // A setting of a block that isn't in the flow: "set the approver to Priya" with no approval step
    if (block && !g.nodes.some((n) => n.type === block))
      return reply({
        intent: "set",
        text: `There's no ${blockTypes[block].title} step in this flow yet. Add one first, then I can set it.`,
        actions: [{ type: "addAfter", block, after: ctx.selected?.id ?? null, label: `Add ${blockTypes[block].title}` }],
        checks: [flowCheck],
      });
    if (/\b(set|change|update)\b/.test(q) && !target)
      return reply({ intent: "set", text: "Which step's setting? Name the step, or select it on the canvas and ask again.", checks: [flowCheck], followUps: follow });
  }

  /* Fix what's missing */
  if (/\b(fix|resolve|sort (it |this )?out|repair|complete|finish|make (it|this) ready|get (it|this) ready|unblock)\b/.test(q)) {
    const scope = target ? [target] : waitingOf(ctx);
    const todo = scope.filter((n) => needsOf(n, g).length && !n.off);
    if (!todo.length)
      return reply({
        intent: "fix",
        text: target ? `${quote(target)} has everything it needs.` : `Nothing is missing in the steps.${ctx.owner.trim() ? "" : " The use case still needs an owner – tell me who."}`,
        checks: [flowCheck],
        followUps: follow,
      });
    const actions: AssistantAction[] = [];
    const points: string[] = [];
    for (const n of todo) {
      const f = fixesFor(n, ctx);
      points.push(`${n.title}: ${needsOf(n, g).map(lower).join("; ")}`);
      actions.push(...f.actions);
    }
    return reply({
      intent: "fix",
      text: `${todo.length === 1 ? `${quote(todo[0])} needs` : `${plural(todo.length, "step")} need`} something. Pick a fix below – nothing changes until you apply it:`,
      points,
      actions,
      steps: todo.map((n) => n.id),
      checks: [flowCheck, ...todo.map((n) => checkStep(n, ctx))],
    });
  }

  /* What's missing */
  if (/\b(need|needs|missing|wrong|problem|issue|error|incomplete|not configured|not connected|blocker|blocking|broken|warning|todo|to do|left)\b/.test(q)) {
    if (target) {
      const needs = needsOf(target, g);
      return reply({
        intent: "needs",
        text: target.off
          ? `${quote(target)} is switched off, so runs skip it.`
          : needs.length
            ? `${quote(target)} needs: ${needs.map(lower).join("; ")}. Until then, runs skip it.`
            : `${quote(target)} has everything it needs.`,
        actions: needs.length && !target.off ? fixesFor(target, ctx).actions : [],
        steps: [target.id],
        checks: [checkStep(target, ctx)],
        followUps: follow,
      });
    }
    const waiting = waitingOf(ctx);
    return reply({
      intent: "needs",
      text: waiting.length ? `${waiting.length === 1 ? "1 step needs" : `${waiting.length} steps need`} something:` : "Every step has what it needs.",
      points: waiting.map((n) => `${n.title}: ${needsOf(n, g).map(lower).join("; ")}`),
      steps: waiting.map((n) => n.id),
      checks: [flowCheck, ...waiting.map((n) => checkStep(n, ctx))],
      followUps: waiting.length ? ["Fix what's missing", ...follow] : follow,
    });
  }

  /* Ready to go live? */
  if (/\b(ready|go live|go-live|golive|publish|launch|deploy|ship|release|live)\b/.test(q)) {
    const blockers = blockersOf(ctx);
    if (ctx.live) return reply({ intent: "live", text: `“${ctx.title}” is live (v1). It runs on its schedule and ${ctx.writes ? "writes only what's approved" : "only reads data"}.`, checks: [flowCheck], followUps: follow });
    return reply({
      intent: "ready",
      text: blockers.length ? `Not yet – ${plural(blockers.length, "thing")} to sort out first:` : `Yes: nothing is missing. Going live starts it on its schedule; ${ctx.writes ? "every change still waits for an approval" : "it only reads data"}.`,
      points: blockers,
      actions: blockers.length ? [] : [{ type: "golive", label: "Go live with v1" }],
      steps: waitingOf(ctx).map((n) => n.id),
      checks: [flowCheck, ...waitingOf(ctx).map((n) => checkStep(n, ctx))],
      followUps: blockers.length ? ["Fix what's missing", ...follow] : follow,
    });
  }

  /* Data and KPIs */
  if (/\b(kpi|kpis|data|source|sources|table|metric|metrics|measure|dataset|numbers)\b/.test(q) && (!target || target.type === "read-kpis") && !/\b(output|hand|produce)/.test(q)) {
    const readers = steps.filter((n) => stageIndexOf(n) === 0);
    const kpis = ctx.kpis ?? registryKpis;
    return reply({
      intent: "data",
      text: `It reads ${plural(kpis.length, "KPI")} from the registry:`,
      points: [...kpis.map((k) => `${k.title} (${k.id})`), readers.length ? `Read by ${list(readers.map(quote))}.` : "Nothing reads data yet."],
      steps: readers.map((n) => n.id),
      checks: [flowCheck, { name: "read_kpis", summary: `Looked up ${plural(kpis.length, "KPI")}`, args: {}, result: kpis.map((k) => k.id) }],
      followUps: follow,
    });
  }

  /* When it runs */
  if (/\b(when|schedule|how often|time zone|timezone|frequency|cadence)\b/.test(q) && (!target || defOf(target).kind === "trigger")) {
    const t = g.nodes.find((n) => defOf(n).kind === "trigger");
    const when = t?.config.when;
    const opts = (defOf(t ?? g.nodes[0]).fields.find((f) => f.key === "when") as Extract<FieldDef, { type: "select" }> | undefined)?.options ?? [];
    return reply({
      intent: "schedule",
      text: when ? `It runs ${String(when).toLowerCase()}${t?.config.tz ? ` (${t.config.tz})` : ""}.` : "It has no schedule yet, so it won't run. Pick one:",
      actions: !when && t ? opts.map((o) => ({ type: "setConfig" as const, step: t.id, key: "when", value: o, label: o })) : [],
      steps: t ? [t.id] : [],
      checks: t ? [checkStep(t, ctx)] : [flowCheck],
      followUps: follow,
    });
  }

  /* Who gets it */
  if (/\b(who (gets|receives|sees)|recipient|recipients|deliver|delivered|email|audience|sent to|send to)\b/.test(q) && !target) {
    const d = g.nodes.find((n) => n.type === "deliver");
    const to = d?.config.recipients as string[] | undefined;
    const audience = g.nodes.find((n) => n.type === "explain")?.config.audience;
    return reply({
      intent: "recipients",
      text: d ? (to?.length ? `${quote(d)} emails it to ${list(to)}.` : `${quote(d)} has no recipients yet – tell me who, e.g. “send it to finance@company.com”.`) : "Nothing delivers the report yet.",
      points: audience ? [`The narrative is written for: ${audience}.`] : [],
      actions: d && !to?.length ? [{ type: "select", step: d.id, label: `Open ${d.title}` }] : [],
      steps: d ? [d.id] : [],
      checks: d ? [checkStep(d, ctx)] : [flowCheck],
      followUps: follow,
    });
  }

  /* Order: what runs before or after a step */
  if (target && /\b(after|before|next|then|previous|feeds|leads|upstream|downstream|depends)\b/.test(q)) {
    const before = into(target, g), after = outOf(target, g);
    return reply({
      intent: "order",
      text: `${before.length ? `${list(before.map(quote))} ${before.length === 1 ? "runs" : "run"} before ${quote(target)}` : `Nothing leads into ${quote(target)}`}. ${after.length ? `After it: ${list(after.map(quote))}.` : "Nothing runs after it."}`,
      steps: [...before, ...after].map((n) => n.id),
      checks: [checkStep(target, ctx)],
      followUps: follow,
    });
  }
  if (/\b(order|sequence|in what order|list (the )?steps|which steps|what steps|all steps)\b/.test(q))
    return reply({
      intent: "order",
      text: `It runs in this order:`,
      points: order.map((n, i) => `${i + 1}. ${n.title}${n.off ? " (off)" : ""}${defOf(n).kind === "exception" ? " – only on failure" : ""}`),
      checks: [flowCheck],
      followUps: follow,
    });

  /* Output of a step */
  if (target && /\b(output|outputs|produce|produces|return|returns|hand|hands|result|schema|gives)\b/.test(q)) {
    const fields = Object.entries(outputExamples[target.type] ?? {});
    return reply({
      intent: "output",
      text: fields.length ? `${quote(target)} hands on:` : `${quote(target)} hands on its run details only.`,
      points: fields.map(([k, [t]]) => `${k} (${t})`),
      steps: [target.id],
      checks: [checkStep(target, ctx)],
      followUps: follow,
    });
  }

  /* Counts */
  if (/\bhow many\b/.test(q)) {
    const by = (k: string) => steps.filter((n) => defOf(n).kind === k).length;
    return reply({
      intent: "count",
      text: `${plural(steps.length, "step")} plus the trigger and the failure path: ${by("automated")} automated, ${by("ai")} AI, ${plural(by("check"), "check")}, ${plural(by("approval"), "approval")}. ${plural(g.edges.length, "connection")}.`,
      checks: [flowCheck],
      followUps: follow,
    });
  }

  /* About one step – unless the question is plainly about the whole flow */
  const aboutFlow = /\b(this|the|whole|entire) (flow|use case|workflow|process|pipeline)\b|\boverall\b/.test(q);
  if (target && !aboutFlow) return explainStep(target, ctx, follow);

  /* About the whole flow */
  if (/\b(explain|summar|overview|describe|what does|what is|how does|tell me about|walk me through|purpose|goal|work)\b/.test(q)) {
    const ai = steps.filter((n) => defOf(n).kind === "ai").length;
    const byStage = stageNames.map((name, i) => ({ name, n: steps.filter((s) => stageIndexOf(s) === i) })).filter((s) => s.n.length);
    return reply({
      intent: "explain-flow",
      text: `“${ctx.title}” runs ${plural(steps.length, "step")} on a schedule. ${ai ? `${plural(ai, "step")} ${ai === 1 ? "uses" : "use"} AI to explain the numbers – it never decides or changes data – and every figure is checked before the report goes out.` : ""}`,
      points: byStage.map((s) => `${s.name}: ${list(s.n.map((n) => n.title.toLowerCase()))}`),
      checks: [flowCheck],
      followUps: follow,
    });
  }

  /* Didn't land */
  return reply({
    intent: "unknown",
    text: "I'm not sure what you're asking. I can explain the flow or a step, find what's missing and propose fixes, or change settings. Try one of these:",
    followUps: capabilities.slice(0, 5),
    checks: [flowCheck],
  });
}

type Page = NonNullable<AssistantContext["page"]>;

/** "What's on this page?", "what am I looking at?", "what can I do here?", "where am I?" */
const PAGE_QUESTION =
  /\b(this|the|current) (page|screen|view|tab)\b|\bwhat am i (looking at|seeing)\b|\bwhere am i\b|\bwhat can i (do|see) here\b|\bwhat('s| is) (on )?here\b|^what('s| is) this\??$|\bwhat (do|should) i (do|look at|check) (here|first)\b/;

/** What a page is for and what's on it, with where this use case stands there */
function pageTour(page: Page, ctx: AssistantContext, flowCheck: Inspection): Reply {
  const title = `“${ctx.title}”`;
  const steps = runOrder(ctx.graph).filter(isStep);
  const waiting = waitingOf(ctx);
  const blockers = blockersOf(ctx);
  const elsewhere = (["design", "report", "runs", "manage"] as const).filter((p) => p !== page).map((p) => `What's on the ${p[0].toUpperCase()}${p.slice(1)} page?`);
  if (page === "report")
    return reply({
      intent: "page",
      text: `This is Report: what each run of ${title} produces. ${ctx.live ? "It's live, so each run fills it with real data." : "It shows sample figures until the use case goes live."}`,
      points: [
        `KPIs${ctx.kpis?.length ? ` (${list(ctx.kpis.map((k) => k.title))})` : ""}: for the week, month or quarter you pick at the top, against the comparison. Export downloads them as a CSV file.`,
        "Trend: the chosen KPI over time, as an area or bars. Compare lays the comparison over it.",
        "Breakdowns: the KPI split by what the spec breaks it down by.",
        "Narrative: the summary the AI step writes, and the step that checks it.",
        ...(ctx.writes ? ["Waiting for approval: each run recommends, a person approves, and only then is anything written."] : []),
        "Delivery & provenance: where it's sent, and which step on the canvas makes each part.",
        ...(blockers.length ? ["While the flow can't produce all of it yet, a note at the top says what's missing."] : []),
      ],
      checks: [flowCheck],
      followUps: ["What data does it use?", "Who receives it?", "Explain this flow", ...elsewhere],
    });
  if (page === "runs")
    return reply({
      intent: "page",
      text: `This is Runs: every run of ${title}, in three tabs.`,
      points: [
        "Test runs: each walks every step on sample data and times it. Start test run is at the top right, and Test run on the canvas adds one here too.",
        `Sandbox runs: replays on real data, with nothing sent${ctx.writes ? " or written" : ""}.`,
        ctx.live ? "Live runs: the runs on its schedule." : "Live runs: empty until the use case goes live.",
      ],
      checks: [flowCheck],
      followUps: ["Start a test run", ctx.live ? "What's live?" : "Is it ready to go live?", ...elsewhere],
    });
  if (page === "manage")
    return reply({
      intent: "page",
      text: `This is Manage: where ${title} is in its life, and what's left before it goes live.`,
      points: [
        `Lifecycle: draft, tested, sandbox, then live. ${ctx.live ? "It's live." : "It isn't live yet."}`,
        `Readiness: the checks Go live runs. ${blockers.length ? `${plural(blockers.length, "thing")} still ${blockers.length === 1 ? "blocks" : "block"} it, starting with ${blockers[0]}.` : "They all pass."}`,
        `Owner: ${ctx.owner.trim() ? ctx.owner.trim() : "not set yet"}, with the schedule, who it goes to and the kind.`,
        "History: everything that changed its stage, newest first.",
      ],
      checks: [flowCheck],
      followUps: [ctx.live ? "What's live?" : "Is it ready to go live?", ...(blockers.length ? ["Fix what's missing"] : []), ...elsewhere],
    });
  return reply({
    intent: "page",
    text: `This is Design: the canvas where ${title} is built, as a flow of ${plural(steps.length, "step")}.`,
    points: [
      "Left panel: Blocks to add to the canvas, Data for the subject area's tables, and Outline for the run order and the spec.",
      "Canvas: drag a block onto it, and drag from the dot on a step's right edge to connect it to the next. Validate and Test run are on the toolbar, and Templates starts from a ready-made flow.",
      ctx.selected ? `Right panel: the settings, connections and output of ${quote(ctx.selected)}, which is selected.` : "Right panel: click a step to see its settings, connections and output.",
      waiting.length ? `${plural(waiting.length, "step")} still ${waiting.length === 1 ? "needs" : "need"} input: ${list(waiting.map(quote))}.` : "Every step that's on has what it needs.",
    ],
    steps: waiting.map((n) => n.id),
    checks: [flowCheck],
    followUps: [...(waiting.length ? ["Fix what's missing"] : ["Start a test run"]), "Explain this flow", ...elsewhere],
  });
}

function explainStep(n: FlowNode, ctx: AssistantContext, follow: string[]): Reply {
  const g = ctx.graph;
  const def = defOf(n);
  const before = into(n, g), after = outOf(n, g);
  const needs = needsOf(n, g);
  const keys = Object.keys(outputExamples[n.type] ?? {});
  const stage = stageIndexOf(n);
  return reply({
    intent: "explain-step",
    text: `${quote(n)} is ${kindPhrase(n)}${stage != null ? ` in ${stageNames[stage]}` : ""}: ${noDot(n.description || def.description)}.`,
    points: [
      before.length ? `Runs after ${list(before.map(quote))}.` : def.kind === "trigger" ? "It starts the flow." : "Nothing leads into it yet.",
      after.length ? `Then ${list(after.map(quote))}.` : "Nothing runs after it.",
      summaryOf(n) ? `Settings: ${summaryOf(n)}.` : "No settings yet.",
      ...(keys.length ? [`Hands on: ${keys.join(", ")}.`] : []),
      n.off ? "It's switched off: runs skip it." : needs.length ? `Needs: ${needs.map(lower).join("; ")}.` : "Ready.",
    ],
    actions: needs.length && !n.off ? fixesFor(n, ctx).actions : [],
    steps: [...before, ...after].map((x) => x.id),
    checks: [checkStep(n, ctx)],
    followUps: follow,
  });
}
