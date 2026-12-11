/*
 * The Assistant while a use case is being set up (the New use case screen). There's no flow yet, so it reads the
 * setup instead: the kind picked, the business area, and each field with its state (needed, proposed, default).
 *
 * It explains the kinds, the areas and the fields, says what's still needed, and turns a description into a draft.
 * Like the flow's Assistant it runs in the browser with no model, and only proposes: the kind, the area, a field's
 * value, accepting the proposals, drafting from a description or moving on are buttons the person applies.
 */
import { areaOf, businessAreas, kindOf, kinds, type BusinessArea, type IntakeField, type IntakeValue, type Kind, type KindId } from "@/data/taxonomy";
import type { Inspection, Reply } from "@/lib/assistant";
import { countStates, draftFromText, groupFields, statusOf, valueOf } from "@/lib/intake";
import type { Intake } from "@/lib/spec";

export type SetupAction =
  | { type: "kind"; kind: KindId; label: string }
  /** Use a description: start the draft from it (step 1, or a different kind), or fill in the fields it names */
  | { type: "draft"; text: string; mode: "start" | "fill"; label: string }
  | { type: "area"; area: string; label: string }
  | { type: "field"; key: string; value: IntakeValue; label: string }
  /** Accept every proposed value as it is */
  | { type: "accept"; label: string }
  | { type: "step"; step: 1 | 2; label: string }
  | { type: "finish"; label: string }
  | { type: "sample"; label: string };

const plural = (n: number, w: string) => `${n} ${w}${n === 1 ? "" : "s"}`;
const list = (xs: string[]) => (xs.length < 2 ? xs.join("") : `${xs.slice(0, -1).join(", ")} and ${xs.at(-1)}`);
const show = (v: IntakeValue) => (Array.isArray(v) ? v.join(", ") : v) || "nothing yet";

/** An example description: offered before the first question, and it drafts a whole use case */
export const exampleDescription = "Weekly gross margin report for Finance";

const capabilities = ["Which kind fits?", "How does setup work?", "What's still needed?", "Which business area?", "Open the sample use case"];

type Setup = { intake: Intake; kind: Kind | null; area: BusinessArea | null };
const setupOf = (intake: Intake): Setup => ({ intake, kind: intake.kind ? kindOf(intake.kind) : null, area: areaOf(intake.area) });

const fieldsBy = (s: Setup, state: string) => (s.kind ? s.kind.fields.filter((f) => statusOf(f, s.intake.values, s.intake.touched, s.area) === state) : []);

/* ---------- What it checked, shown as tool calls ---------- */

const readSetup = (s: Setup): Inspection => {
  const c = s.kind ? countStates(s.kind, s.intake.values, s.intake.touched, s.area) : null;
  return {
    name: "read_setup",
    summary: `Read the setup: step ${s.intake.step} of 4`,
    args: { step: s.intake.step },
    result: { kind: s.kind?.title ?? null, business_area: s.area?.name ?? null, needed: c ? c.needed + (s.area ? 0 : 1) : null, proposed: c?.proposed ?? null },
  };
};
const readKinds: Inspection = { name: "list_kinds", summary: `Read ${plural(kinds.length, "kind")} of use case`, result: kinds.map((k) => ({ kind: k.title, side_effect: k.sideEffect, switched_on_by: k.switchOn })) };
const readArea = (a: BusinessArea): Inspection => ({
  name: "read_business_area",
  summary: `Read ${a.name}`,
  args: { area: a.id },
  result: { approver: a.approverRole, subject_areas: a.subjectAreas.map((x) => x.name) },
});

const reply = (r: Partial<Reply<SetupAction>> & { intent: string; text: string }): Reply<SetupAction> => ({ steps: [], actions: [], checks: [], ...r, followUps: [...new Set(r.followUps ?? [])].slice(0, 5) });

/* ---------- Reading the question ---------- */

const kindWords: [KindId, RegExp][] = [
  ["analytics", /\banalytics?\b|\breport(ing)?\b|\bmonitor/],
  ["decision", /\bdecision\b/],
  ["process-automation", /\bautomation\b|\bautomate\b/],
  ["process-optimization", /\boptimi[sz]ation\b|\boptimi[sz]e\b/],
];
const kindIn = (q: string) => kindWords.find(([, re]) => re.test(q))?.[0] ?? null;
const areaIn = (q: string) => businessAreas.find((a) => q.includes(a.name.toLowerCase()) || q.includes(a.id)) ?? null;
const fieldIn = (q: string, kind: Kind | null) =>
  kind?.fields.find((f) => q.includes(f.label.toLowerCase()) || new RegExp(`\\b${f.key}\\b`).test(q) || (f.key === "kpis" && /\bkpi/.test(q))) ?? null;

/** Questions that fit where the setup stands, best first */
export function setupSuggestions(intake: Intake): string[] {
  const s = setupOf(intake);
  if (intake.step === 1) return s.kind ? [`Explain ${s.kind.title}`, "What's next?", "Which kind fits?", "What's on this page?"] : ["Which kind fits?", "How does setup work?", "What's on this page?", "Open the sample use case"];
  const needed = fieldsBy(s, "needed");
  const out: string[] = [];
  if (!s.area) out.push("Which business area?");
  if (needed.length) out.push("What's still needed?", `What goes in ${needed[0].label}?`);
  if (fieldsBy(s, "proposed").length) out.push("Accept the proposals");
  out.push("Am I ready to continue?", "How does setup work?");
  return [...[...new Set(out)].slice(0, 4), "What's on this page?"];
}

function explainKind(k: Kind, s: Setup): Reply<SetupAction> {
  const needed = k.fields.filter((f) => f.state === "needed").map((f) => f.label);
  return reply({
    intent: "kind",
    text: `${k.title}: ${k.oneLiner.charAt(0).toLowerCase()}${k.oneLiner.slice(1)}.`,
    points: [
      `Side effect: ${k.sideEffect.charAt(0).toLowerCase()}${k.sideEffect.slice(1)}`,
      `Switched on by: ${k.switchOn.charAt(0).toLowerCase()}${k.switchOn.slice(1)}`,
      `You'll need: ${list(needed)}`,
      `The flow's stages: ${k.stages.join(" → ")}${k.changesSystem ? ", with an approval before anything is written" : ""}`,
    ],
    actions: s.intake.kind === k.id ? [] : [{ type: "kind", kind: k.id, label: `Use ${k.title}` }],
    checks: [readKinds],
    followUps: ["Which kind fits?", s.intake.kind === k.id ? "What's next?" : `What does ${kinds.find((x) => x.id !== k.id)!.title} do?`],
  });
}

function explainArea(a: BusinessArea, s: Setup): Reply<SetupAction> {
  return reply({
    intent: "area",
    text: a.subjectAreas.length
      ? `${a.name}: approvals go to the ${a.approverRole} and the ROI is credited to ${a.name}. It has ${plural(a.subjectAreas.length, "subject area")} to pick from in the Studio.`
      : `${a.name} has no subject areas yet, so it can't own a use case for now.`,
    points: a.subjectAreas.map((x) => `${x.name}: ${list(x.kpis.slice(0, 3))}${x.kpis.length > 3 ? "…" : ""}`),
    actions: a.subjectAreas.length && s.intake.area !== a.id ? [{ type: "area", area: a.id, label: `Set business area to ${a.name}` }] : [],
    checks: [readArea(a)],
    followUps: ["What's still needed?", "Which business area?"],
  });
}

/** What each field is for, in a sentence */
const fieldHelp: Record<string, string> = {
  goal: "the outcome in one sentence: what it does, for whom and how often. The rest is proposed from it.",
  kpis: "the measures it reports on, picked from the KPI registry so everyone means the same thing by them.",
  breakdowns: "how the figures are split, such as by store, region, product or channel.",
  compare: "the baseline the figures are measured against.",
  recipients: "who gets the result: email addresses or a team.",
  channel: "where the result is sent.",
  frequency: "when it runs on its own.",
  cadence: "how often the decision is made.",
  condition: "an optional alert between the scheduled runs, sent as soon as a threshold is crossed.",
  decision: "the choice it recommends, which a person then makes.",
  approver: "the person who approves before anything changes.",
  noResponse: "what happens if nobody responds in time.",
  action: "the change it makes in the target system.",
  target: "the system it writes to.",
  scope: "which records it may touch.",
  changeLimit: "the most it may change in one run.",
  rollback: "how a change is undone if it goes wrong.",
  objective: "the target it tunes towards.",
  guardrails: "limits every run stays inside.",
};

function explainField(f: IntakeField, s: Setup): Reply<SetupAction> {
  const status = statusOf(f, s.intake.values, s.intake.touched, s.area);
  const value = valueOf(f, s.intake.values, s.area);
  const meaning = {
    needed: "It's needed: the use case won't validate without it, but it can wait until the Studio.",
    proposed: "It's proposed: filled in for you; check it, change it or accept it.",
    default: "It has a sensible default; change it only if you need to.",
    set: "You've set it.",
    empty: "It's optional and empty.",
  }[status];
  const actions: SetupAction[] = f.type === "select" ? (f.options ?? []).filter((o) => o !== value).slice(0, 4).map((o) => ({ type: "field", key: f.key, value: o, label: o })) : [];
  return reply({
    intent: "field",
    text: `${f.label}: ${fieldHelp[f.key] ?? f.hint ?? "what this use case needs here."} ${meaning}`,
    points: [`Now: ${show(value)}`, ...(f.options ? [`Choices: ${f.options.join(", ")}`] : []), ...(f.placeholder?.startsWith("e.g.") ? [`For example: ${f.placeholder.slice(5)}`] : [])],
    actions,
    checks: [{ name: "check_field", summary: `Checked ${f.label}`, args: { field: f.key }, result: { status, value } }],
    followUps: ["What's still needed?", "Am I ready to continue?"],
  });
}

function whatsLeft(s: Setup): Reply<SetupAction> {
  const check = readSetup(s);
  if (!s.kind)
    return reply({
      intent: "left",
      text: "First pick a kind: it decides the workflow, the checks and who may switch it on. Or describe the use case in a sentence and I'll draft it.",
      actions: kinds.map((k) => ({ type: "kind", kind: k.id, label: `Use ${k.title}` })),
      checks: [check],
      followUps: ["Which kind fits?", exampleDescription],
    });
  if (s.intake.step === 1)
    return reply({ intent: "left", text: `${s.kind.title} is picked. Next, define it: the business area, then what this kind needs.`, actions: [{ type: "step", step: 2, label: "Continue" }], checks: [check], followUps: [`Explain ${s.kind.title}`] });
  const needed = fieldsBy(s, "needed").map((f) => f.label);
  const missing = [...(s.area ? [] : ["Business area"]), ...needed];
  const proposed = fieldsBy(s, "proposed");
  const actions: SetupAction[] = [];
  if (proposed.length) actions.push({ type: "accept", label: `Accept ${plural(proposed.length, "proposal")}` });
  if (s.area) actions.push({ type: "finish", label: "Continue to the Studio" });
  return reply({
    intent: "left",
    text: !missing.length
      ? `Everything needed is filled in.${proposed.length ? ` ${proposed.length === 1 ? "1 value is" : `${proposed.length} values are`} still proposed: worth a look before you go on.` : ""}`
      : !s.area
        ? `The business area comes first: it's the one thing you can't continue without. ${needed.length ? `Then ${list(needed)}, which can wait until the Studio.` : ""}`
        : `${plural(needed.length, "field")} still needed: ${list(needed)}. They can wait: the use case won't validate until they're filled, and you can fill them in the Studio.`,
    points: missing.length ? missing.map((m) => `${m}: needed`) : proposed.map((f) => `${f.label}: ${show(valueOf(f, s.intake.values, s.area))} (proposed)`),
    actions,
    checks: [check],
    followUps: [...(s.area ? [] : ["Which business area?"]), ...(needed[0] ? [`What goes in ${needed[0]}?`] : [])],
  });
}

function fromDescription(raw: string, s: Setup): Reply<SetupAction> {
  const d = draftFromText(raw);
  const k = kindOf(d.kind);
  const a = areaOf(d.area);
  const sameKind = s.intake.step === 2 && s.kind?.id === k.id;
  const points = [`Kind: ${k.title}`, `Business area: ${a ? a.name : "you pick it"}`];
  for (const f of k.fields) if (f.key !== "goal" && f.key in d.values) points.push(`${f.label}: ${show(d.values[f.key])}`);
  return reply({
    intent: "draft",
    text: `That reads like ${k.title}${a ? ` for ${a.name}` : ""}. I'd fill in ${list(d.found)}; you check the rest.`,
    points,
    actions: sameKind
      ? [{ type: "draft", text: raw, mode: "fill", label: "Fill these in" }]
      : [{ type: "draft", text: raw, mode: "start", label: s.intake.step === 2 && s.kind ? `Switch to ${k.title} and fill in` : "Draft it" }],
    checks: [{ name: "draft_from_text", summary: "Read your description", args: { text: raw }, result: { kind: k.title, business_area: a?.name ?? null, found: d.found } }],
    followUps: ["What's still needed?", `Explain ${k.title}`],
  });
}

/** What the screen is for and what's on it, at the step it's on */
function thisPage(s: Setup): Reply<SetupAction> {
  const k = s.kind;
  if (s.intake.step === 1 || !k)
    return reply({
      intent: "page",
      text: "This is step 1 of 4 in setting up a use case: pick its kind. The kind decides the workflow, the checks and who may switch it on.",
      points: [
        "The kinds, as cards: what each one changes, and who switches it on. Arrow keys move between them.",
        "Or describe it: write the use case in a sentence, and Draft it picks the kind and fills in what it can.",
        "Skip opens the sample use case, a weekly gross margin report for Finance.",
        "On the left, the four steps: pick a kind and define it here, then the subject area and the flow in the Studio.",
      ],
      actions: k ? [{ type: "step", step: 2, label: "Continue" }] : [],
      checks: [readSetup(s)],
      followUps: ["Which kind fits?", exampleDescription, "How does setup work?"],
    });
  const c = countStates(k, s.intake.values, s.intake.touched, s.area);
  const needed = c.needed + (s.area ? 0 : 1);
  return reply({
    intent: "page",
    text: `This is step 2 of 4: define your ${k.title}. Nothing runs from here; it only writes the spec.`,
    points: [
      "Describe it in one go: a sentence fills in the fields it recognises, marked proposed for you to check.",
      `Who owns it: the business area${s.area ? `, set to ${s.area.name}` : ", still needed"}. It decides who approves and which subject areas you can pick.`,
      `Then the fields, in groups: ${list(groupFields(k.fields).filter((g) => g.fields.length).map((g) => `“${g.title}”`))}. Each field says whether it's needed or proposed, and Accept takes a proposed value as it is.`,
      `${plural(needed, "field")} needed and ${c.proposed} proposed right now. Continue to the Studio needs the business area; the rest can be finished in the Studio's Outline.`,
    ],
    checks: [readSetup(s)],
    followUps: ["What's still needed?", "Fill out the example", ...(c.proposed ? ["Accept the proposals"] : [])],
  });
}

/** Answers a question about the setup, from where it stands now */
export function answerSetup(question: string, intake: Intake): Reply<SetupAction> {
  const raw = question.trim();
  const q = raw.toLowerCase().replace(/[’]/g, "'");
  const s = setupOf(intake);
  const words = q.split(/\s+/).filter(Boolean).length;
  const asks = /^(what|which|how|why|who|is|am|can|do|does|should|explain|tell|help)\b|\?$/.test(q);

  if (/\b(this|the|current) (page|screen|step)\b|\bwhat am i (looking at|seeing)\b|\bwhere am i\b|\bwhat (can|do|should) i (do|see) here\b|\bwhat('s| is) (on )?here\b|^what('s| is) this\??$/.test(q)) return thisPage(s);

  if (/^(help|\?|what can you do)/.test(q))
    return reply({ intent: "help", text: "I help you set up the use case: which kind fits, what each field means, what's still needed, and I can draft it all from a sentence.", points: capabilities, checks: [readSetup(s)], followUps: capabilities });

  // "Fill out the example", "use an example", "example please": this kind's example, as a description to fill from
  if (/\bexamples?\b/.test(q) && !/\b(sample|example use case)\b/.test(q)) {
    const k = s.kind;
    const text = k ? (k.fields.find((f) => f.key === "goal")?.placeholder ?? "").replace(/^e\.g\.\s*/i, "") : exampleDescription;
    const fill = s.intake.step === 2 && !!k;
    return reply({
      intent: "example",
      text: `${k ? `An example for ${k.title}` : "An example"}: "${text}". ${fill ? "I'll fill in the fields it names, marked proposed for you to check." : "I'll draft the use case from it."}`,
      actions: [{ type: "draft", text, mode: fill ? "fill" : "start", label: fill ? "Fill in from the example" : "Draft from the example" }],
      checks: [readSetup(s)],
      followUps: ["What's still needed?"],
    });
  }

  if (/\b(sample|example use case)\b/.test(q))
    return reply({
      intent: "sample",
      text: "The sample is a weekly gross margin report for Finance, already composed: a quick way to see a finished flow. Opening it replaces this draft.",
      actions: [{ type: "sample", label: "Open the sample use case" }],
      followUps: ["How does setup work?"],
    });

  if (/how does (setup|this|it) work|what are the steps|steps\b|how long/.test(q))
    return reply({
      intent: "steps",
      text: "Four steps, about three minutes. Nothing runs from here: it only writes the spec, kept as a draft in this browser.",
      points: ["1 Pick a kind: what the use case is allowed to do", "2 Define it: the business area, then the fields the kind needs", "3 Subject area: picked in the Studio's left panel", "4 Compose the flow: on the canvas, or from a template"],
      checks: [readSetup(s)],
      followUps: [s.kind ? "What's next?" : "Which kind fits?"],
    });

  if (/\baccept\b|looks good|use (the )?propos/.test(q)) {
    const proposed = fieldsBy(s, "proposed");
    return reply({
      intent: "accept",
      text: proposed.length ? `${plural(proposed.length, "value")} proposed: ${list(proposed.map((f) => f.label))}. Accept them as they are?` : "Nothing is waiting to be accepted.",
      actions: proposed.length ? [{ type: "accept", label: `Accept ${plural(proposed.length, "proposal")}` }] : [],
      checks: [readSetup(s)],
      followUps: ["What's still needed?"],
    });
  }

  if (asks || words < 5) {
    const field = s.intake.step === 2 ? fieldIn(q, s.kind) : null;
    if (field && !/\bkind\b/.test(q)) return explainField(field, s);
    const area = areaIn(q);
    if (area) return explainArea(area, s);
    const kind = kindIn(q);
    if (kind && !/which kind|what kind|difference/.test(q)) return explainKind(kindOf(kind), s);
    if (/which kind|what kind|differen|kinds|compare|which one|help me (pick|choose)|fits?\b/.test(q))
      return reply({
        intent: "kinds",
        text: "It comes down to what it may do. Analytics only reports. Decision recommends and a person decides. Automation acts on its own within limits. Optimization tunes towards a target. Describe it in a sentence and I'll pick for you.",
        points: kinds.map((k) => `${k.title}: ${k.oneLiner}`),
        actions: kinds.filter((k) => k.id !== intake.kind).map((k) => ({ type: "kind", kind: k.id, label: `Use ${k.title}` })),
        checks: [readKinds],
        followUps: [exampleDescription, "How does setup work?"],
      });
    if (/business area|who approves|approver|\barea\b|credited/.test(q))
      return reply({
        intent: "areas",
        text: `The business area is the function that owns the outcome: it decides who approves, where the ROI is credited and which subject areas you can pick.${s.area ? ` It's set to ${s.area.name}.` : ""}`,
        points: businessAreas.filter((a) => a.subjectAreas.length).map((a) => `${a.name}: approved by the ${a.approverRole}`),
        actions: !s.area && intake.described && draftFromText(intake.described).area ? [{ type: "area", area: draftFromText(intake.described).area!, label: `Set business area to ${areaOf(draftFromText(intake.described).area)!.name}` }] : [],
        checks: [readSetup(s)],
        followUps: ["What's still needed?"],
      });
    if (/missing|needed|need\b|left|ready|continue|next|done|finish|validate/.test(q)) return whatsLeft(s);
    if (field) return explainField(field, s);
  }

  // Anything longer that isn't a question reads as a description of the use case
  if (words >= 5 && !asks) return fromDescription(raw, s);

  return reply({
    intent: "unknown",
    text: "I'm not sure what you mean. Ask about the kinds, a field or what's still needed, or describe the use case in a sentence and I'll draft it.",
    points: capabilities,
    checks: [readSetup(s)],
    followUps: capabilities,
  });
}
