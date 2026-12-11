/*
 * A step on the canvas, and the header above each stage column. Built from affectUI's Card and Badge.
 */
import { fmtMs } from "@/lib/useTestRuns";
import { AlertIcon, DatabaseIcon } from "@/lib/icons";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardFooter, CardHeader } from "@/components/ui/card";
import { blockTypes } from "@/data/studio-mock";
import { kindLabel, kindTone } from "@/lib/flow";
import { Icon } from "./Icon";

/**
 * A block's icon on a soft tile in its kind's colour: an icon-only affectUI Badge, so the pastel comes from
 * affectUI's own tones. Used on the canvas cards and in the library.
 */
export function KindTile({ type, small }: { type: string; small?: boolean }) {
  const def = blockTypes[type];
  return <Badge tone={kindTone[def?.kind ?? "automated"]} size="md" icon={def?.icon ?? DatabaseIcon} className={small ? "kind-tile kind-tile--sm" : "kind-tile"} aria-hidden />;
}

/** Stage heading: a round count Badge, the name and how many steps */
export function StageHeader({ number, title, steps }: { number: number; title: string; steps: number }) {
  return (
    <header className="stage__head">
      <Badge count={number} size="md" />
      <h3 className="stage__title">{title}</h3>
      <Badge>{steps === 1 ? "1 step" : `${steps} steps`}</Badge>
    </header>
  );
}

/** Where a step is in a test run */
export type RunState = "running" | "done" | "skipped";

export type StepNodeProps = {
  type: string;
  title: string;
  description: string;
  /** Its settings as one mono line in the footer */
  summary?: string;
  /** What still has to be set – the first shows in the footer */
  needs?: string[];
  /** A required setting is empty (not just a missing connection) */
  unset?: boolean;
  off?: boolean;
  selected?: boolean;
  /** Set while a test run runs, and after it */
  run?: RunState;
  /** How long it took in that run, in ms */
  runMs?: number;
  /** Called by the title button and by the "Set: …" button */
  onSelect?: () => void;
};

/** A step's status, as its card and its properties show it */
export function StepStatus({ needs = [], unset, off, kind, run, runMs }: { needs?: string[]; unset?: boolean; off?: boolean; kind?: string; run?: RunState; runMs?: number }) {
  if (run === "running") return <Badge tone="info" dot>Running…</Badge>;
  if (run === "done") return <Badge tone="success" dot>{runMs != null ? `Done · ${fmtMs(runMs)}` : "Done"}</Badge>;
  if (run === "skipped") return <Badge dot className="status-skipped">Skipped</Badge>;
  if (off) return <Badge>Off</Badge>;
  if (unset) return <Badge tone="danger">Not configured</Badge>;
  if (needs.length) return <Badge tone="warning">Not connected</Badge>;
  if (kind === "exception") return <Badge tone="danger">On failure</Badge>;
  return <Badge>Ready</Badge>;
}

/**
 * One step on the canvas, laid out like affectUI's Agent Fleet cards. In the white section: the icon, the title with
 * its kind under it, and the status in the top-right corner; then what it does, on one line at the full width. On
 * the tray under it: its settings (or what's missing) on the left and, after a test run, how long it took on the
 * right. Every line is one line, so every card is the same height and nothing jumps when its status changes.
 */
export function StepNode({ type, title, description, summary, needs = [], unset, off, selected, run, runMs, onSelect }: StepNodeProps) {
  const def = blockTypes[type];
  const kind = def?.kind ?? "automated";
  const label = `${kindLabel[kind]}: ${title}${needs.length ? " – needs input" : ""}`;
  const time = run === "done" && runMs != null ? fmtMs(runMs) : null;
  return (
    <div className="step" data-off={off || undefined} data-run={run}>
      <Card interactive selected={selected} as="article">
        <CardHeader
          icon={<KindTile type={type} />}
          title={
            <button type="button" aria-pressed={selected} aria-label={label} title={title} onClick={onSelect}>
              {title}
            </button>
          }
          description={kindLabel[kind]}
          action={<StepStatus needs={needs} unset={unset} off={off} kind={kind} run={run} />}
          titleAs="h4"
        />
        {description && (
          <CardContent className="step__task">
            <span title={description}>{description}</span>
          </CardContent>
        )}
        {(needs.length > 0 || summary || time) && (
          <CardFooter className="step__foot">
            {needs.length > 0 ? (
              <Button variant="secondary" size="sm" icon={<Icon icon={AlertIcon} />} onClick={onSelect} data-no-drag>
                {needs[0]}
              </Button>
            ) : summary ? (
              <code className="step__summary" title={summary}>{summary}</code>
            ) : null}
            {time && <span className="step__time mono small" title="How long it took in the latest test run">{time}</span>}
          </CardFooter>
        )}
      </Card>
    </div>
  );
}
