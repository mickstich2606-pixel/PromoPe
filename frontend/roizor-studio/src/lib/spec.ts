/*
 * The use case being made, kept as a draft in this browser so Back and reloads never lose anything.
 *
 * `intake` is the start screen in progress (pick a kind, then define it). Finishing it turns it into the `spec`,
 * which the Studio opens: the kind, business area, the intake's values, the subject areas picked in the left panel,
 * and the flow on the canvas. Forms edit the spec; the canvas starts from it (src/lib/intake.ts).
 */
import { useSyncExternalStore } from "react";
import type { IntakeValue, KindId } from "@/data/taxonomy";
import type { Graph } from "@/lib/flow";

export type Intake = {
  step: 1 | 2;
  kind: KindId | null;
  area: string | null;
  values: Record<string, IntakeValue>;
  /** Fields the person set or accepted themselves */
  touched: string[];
  /** What was typed into "Describe it" */
  described?: string;
};

/** draft: being designed · sandbox: replayed on recent real data, nothing sent or written · live: runs on its schedule */
export type Stage = "draft" | "sandbox" | "live";

export type Spec = {
  kind: KindId;
  area: string;
  values: Record<string, IntakeValue>;
  touched: string[];
  /** Subject areas picked in the left panel */
  subjects: string[];
  /** The subject areas were confirmed, so the left panel shows their blocks */
  subjectsPicked: boolean;
  title: string;
  owner: string;
  /** The canvas, as last left */
  graph: Graph | null;
  /** Where it is in its life (src/lib/lifecycle.ts); a draft until promoted */
  stage?: Stage;
  /** When it went to the sandbox, and live */
  sandboxAt?: number;
  liveAt?: number;
  /** Live, but its schedule is paused */
  paused?: boolean;
  /** What happened to it, newest last: promoted, paused, switched off */
  history?: { at: number; text: string }[];
  /** When it was set up */
  createdAt?: number;
};

type Store = { intake: Intake | null; spec: Spec | null };

const KEY = "roizor-usecase";
const EMPTY: Store = { intake: null, spec: null };
const listeners = new Set<() => void>();
let cache: { raw: string | null; store: Store } = { raw: null, store: EMPTY };

function read(): Store {
  const raw = localStorage.getItem(KEY);
  if (raw === cache.raw) return cache.store;
  let store = EMPTY;
  try {
    const v = raw ? (JSON.parse(raw) as Partial<Store>) : null;
    if (v && typeof v === "object") store = { intake: v.intake ?? null, spec: v.spec ?? null };
  } catch {
    store = EMPTY;
  }
  cache = { raw, store };
  return store;
}

function write(next: Store) {
  const raw = JSON.stringify(next);
  localStorage.setItem(KEY, raw);
  cache = { raw, store: next };
  listeners.forEach((l) => l());
}

export function useUseCase(): Store {
  return useSyncExternalStore((l) => {
    listeners.add(l);
    return () => listeners.delete(l);
  }, read);
}

export const emptyIntake = (): Intake => ({ step: 1, kind: null, area: null, values: {}, touched: [] });

export function setIntake(f: (i: Intake) => Intake | null) {
  const s = read();
  write({ ...s, intake: f(s.intake ?? emptyIntake()) });
}

export function setSpec(f: (s: Spec) => Spec) {
  const s = read();
  if (s.spec) write({ ...s, spec: f(s.spec) });
}

/** Finishing the start screen: the intake becomes the use case the Studio opens */
export function startUseCase(spec: Spec) {
  write({ intake: null, spec: { createdAt: Date.now(), ...spec } });
}
