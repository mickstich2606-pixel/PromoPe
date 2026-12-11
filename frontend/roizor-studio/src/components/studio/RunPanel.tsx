/*
 * The run panel, docked under the canvas once you start a test run. Five tabs:
 * Payload – the sample data a test run starts with · Triggers – what starts the flow · Errors – what would stop a
 * step from running · Timeline – the latest run, step by step, on a time axis · Runs – every test run, newest first,
 * each opening to its steps as they run. Built from affectUI's SegmentedControl, CodeBlock, Spinner, Badge and Button.
 */
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { CodeBlock } from "@/components/ui/code-block";
import { EmptyState } from "@/components/ui/empty-state";
import { IconButton } from "@/components/ui/icon-button";
import { ScrollArea } from "@/components/ui/scroll-area";
import { SegmentedControl } from "@/components/ui/segmented-control";
import { Spinner } from "@/components/ui/spinner";
import { defOf, kindLabel, kindTone, needsOf, runOrder, type Graph } from "@/lib/flow";
import { AlertIcon, ChevronDownIcon, ChevronRightIcon, CircleCheckIcon, ClockIcon, CodeIcon, ListChecksIcon, PlayIcon, SkipIcon, XIcon, ZapIcon } from "@/lib/icons";
import { kpisOf } from "@/lib/intake";
import type { Spec } from "@/lib/spec";
import { fmtMs, type StepRun, type TestRun } from "@/lib/useTestRuns";
import { Icon } from "./Icon";

export type RunTab = "payload" | "triggers" | "errors" | "timeline" | "runs";

const clock = (t: number) => new Date(t).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });

/** The sample data a test run starts with, from the trigger's settings and the use case's KPIs */
function samplePayload(graph: Graph, title: string, kpis: string[]) {
  const trigger = graph.nodes.find((n) => defOf(n).kind === "trigger");
  const when = trigger?.config.when;
  return JSON.stringify(
    {
      use_case: title,
      trigger: { schedule: typeof when === "string" && when ? when : null, time_zone: trigger?.config.tz ?? null },
      scheduled_for: "2026-12-07T08:00:00Z",
      window: { from: "2026-11-30", to: "2026-12-06" },
      kpis,
      sample: true,
    },
    null,
    2,
  );
}

function StepIcon({ s }: { s: StepRun }) {
  if (s.status === "running") return <Spinner size={14} label="Running" />;
  if (s.status === "done") return <Icon icon={CircleCheckIcon} className="runs__ok" />;
  if (s.status === "skipped") return <Icon icon={SkipIcon} className="runs__skip" />;
  return <span className="runs__queued" aria-hidden />;
}

export function RunRow({ run, open, onToggle, onShowStep }: { run: TestRun; open: boolean; onToggle: () => void; onShowStep: (id: string) => void }) {
  const total = run.steps.length;
  const done = run.steps.filter((s) => s.status === "done").length;
  return (
    <li className="runs__run">
      <button type="button" className="runs__head" aria-expanded={open} onClick={onToggle}>
        <Icon icon={open ? ChevronDownIcon : ChevronRightIcon} />
        {run.status === "running" ? <Spinner size={14} label="Running" /> : <Icon icon={run.status === "passed" ? CircleCheckIcon : SkipIcon} className={run.status === "passed" ? "runs__ok" : "runs__skip"} />}
        <span className="runs__name">{`Test run #${run.n}`}</span>
        <span className="muted small mono">{clock(run.startedAt)}</span>
        <span className="runs__grow" />
        {run.status === "running" ? (
          <Badge tone="info" dot>{`Running · ${done}/${total}`}</Badge>
        ) : run.status === "passed" ? (
          <Badge tone="success" dot>Passed</Badge>
        ) : (
          <Badge tone="warning" dot>Passed with skips</Badge>
        )}
        <span className="muted small mono runs__ms">{run.ms != null ? fmtMs(run.ms) : "–"}</span>
      </button>
      {open && (
        <ol className="runs__steps">
          {run.steps.map((s, i) => (
            <li key={s.id} className="runs__step" data-status={s.status}>
              <StepIcon s={s} />
              <button type="button" className="runs__title" onClick={() => onShowStep(s.id)} title="Go to this step">
                {s.title}
              </button>
              <Badge tone={kindTone[s.kind]} className="kind-chip">{kindLabel[s.kind]}</Badge>
              {s.reason && <span className="muted small runs__reason">{s.reason}</span>}
              <span className="runs__grow" />
              <span className="muted small mono">{`${i + 1}/${total}`}</span>
              <span className="small mono runs__ms">
                {s.status === "running" ? <span className="muted">Running…</span> : s.status === "done" ? fmtMs(s.ms ?? 0) : s.status === "skipped" ? <span className="muted">Skipped</span> : <span className="muted">Queued</span>}
              </span>
            </li>
          ))}
        </ol>
      )}
    </li>
  );
}

function Timeline({ run }: { run: TestRun | undefined }) {
  if (!run) return <EmptyState bare icon={ClockIcon} title="No runs yet" text="Start a test run to see how long each step takes." />;
  const end = Math.max(1, ...run.steps.map((s) => (s.at ?? 0) + (s.ms ?? 0)));
  return (
    <div className="timeline" role="table" aria-label={`Timeline of test run #${run.n}`}>
      {run.steps.map((s) => (
        <div key={s.id} className="timeline__row" role="row" data-status={s.status}>
          <span className="timeline__label" role="cell">
            <StepIcon s={s} />
            <span className="timeline__name">{s.title}</span>
          </span>
          <span className="timeline__track" role="cell">
            {s.at != null && (
              <span
                className="timeline__bar"
                data-kind={s.kind}
                style={{ left: `${(s.at / end) * 100}%`, width: s.status === "done" ? `max(4px, ${((s.ms ?? 0) / end) * 100}%)` : s.status === "running" ? "24px" : "4px" }}
              />
            )}
          </span>
          <span className="muted small mono timeline__ms" role="cell">
            {s.status === "done" ? fmtMs(s.ms ?? 0) : s.status === "skipped" ? "Skipped" : s.status === "running" ? "Running…" : "–"}
          </span>
        </div>
      ))}
      <div className="timeline__row timeline__axis" aria-hidden>
        <span />
        <span className="timeline__ticks">
          <span>0ms</span>
          <span>{fmtMs(Math.round(end / 2))}</span>
          <span>{fmtMs(end)}</span>
        </span>
        <span />
      </div>
    </div>
  );
}

export function RunPanel({ graph, title, spec, runs, running, onStart, onShowStep, onClose, tab, onTab }: {
  graph: Graph;
  title: string;
  spec: Spec | null;
  runs: TestRun[];
  running: boolean;
  onStart: () => void;
  onShowStep: (id: string) => void;
  onClose: () => void;
  tab: RunTab;
  onTab: (t: RunTab) => void;
}) {
  // The newest run opens; any other one opens when clicked
  const [opened, setOpened] = useState<Record<number, boolean>>({});
  const isOpen = (r: TestRun, i: number) => opened[r.n] ?? i === 0;

  const triggers = graph.nodes.filter((n) => defOf(n).kind === "trigger");
  const errors = runOrder(graph)
    .filter((n) => !n.off)
    .map((n) => ({ n, needs: needsOf(n, graph) }))
    .filter((e) => e.needs.length);

  return (
    <div className="runpanel" role="region" aria-label="Test runs">
      <header className="runpanel__head">
        <SegmentedControl<RunTab>
          aria-label="Run panel"
          kind="tabs"
          variant="underline"
          size="sm"
          value={tab}
          onChange={onTab}
          options={[
            { value: "payload", label: "Payload", icon: <Icon icon={CodeIcon} /> },
            { value: "triggers", label: "Triggers", icon: <Icon icon={ZapIcon} /> },
            { value: "errors", label: "Errors", icon: <Icon icon={AlertIcon} />, badge: errors.length ? String(errors.length) : undefined },
            { value: "timeline", label: "Timeline", icon: <Icon icon={ClockIcon} /> },
            { value: "runs", label: "Runs", icon: <Icon icon={ListChecksIcon} />, count: runs.length || undefined },
          ]}
        />
        <IconButton variant="ghost" size="sm" icon={XIcon} label="Close the run panel" onClick={onClose} />
      </header>

      <ScrollArea className="runpanel__body" fade>
        {tab === "payload" && (
          <div className="runpanel__pad">
            <p className="muted small runpanel__label">Test payload</p>
            <CodeBlock code={samplePayload(graph, title, kpisOf(spec).map((k) => k.id))} language="json" copyable />
            <p className="muted small">Test runs use this sample data. Nothing is read from or written to your systems.</p>
          </div>
        )}

        {tab === "triggers" && (
          <ul className="runpanel__list">
            {triggers.length === 0 && <EmptyState bare icon={ZapIcon} title="No trigger" text="Add a Trigger block so the flow knows when to run." />}
            {triggers.map((t) => {
              const when = typeof t.config.when === "string" ? t.config.when : "";
              return (
                <li key={t.id} className="runpanel__item">
                  <Icon icon={ZapIcon} />
                  <span className="runpanel__name">{t.title}</span>
                  <span className="muted small">{when || "No schedule yet"}</span>
                  <span className="runs__grow" />
                  {t.off ? <Badge>Off</Badge> : when ? <Badge tone="success" dot>Active</Badge> : <Badge tone="danger">Not configured</Badge>}
                  <Button variant="secondary" size="sm" onClick={() => onShowStep(t.id)}>
                    Go to
                  </Button>
                </li>
              );
            })}
          </ul>
        )}

        {tab === "errors" && (
          <ul className="runpanel__list">
            {errors.length === 0 && <EmptyState bare icon={CircleCheckIcon} title="No errors" text="Every step that's on has what it needs to run." />}
            {errors.map(({ n, needs }) => (
              <li key={n.id} className="runpanel__item">
                <Icon icon={AlertIcon} className="runs__err" />
                <span className="runpanel__name">{n.title}</span>
                <span className="muted small">{`${needs.join(" · ")} – ${defOf(n).kind === "trigger" ? "test runs use the sample payload; it can't go live without it" : "test runs skip it"}`}</span>
                <span className="runs__grow" />
                <Button variant="secondary" size="sm" onClick={() => onShowStep(n.id)}>
                  Go to
                </Button>
              </li>
            ))}
          </ul>
        )}

        {tab === "timeline" && (
          <div className="runpanel__pad">
            <Timeline run={runs[0]} />
          </div>
        )}

        {tab === "runs" &&
          (runs.length === 0 ? (
            <EmptyState bare icon={PlayIcon} title="No test runs yet" text="A test run walks every step with the sample payload and times each one." />
          ) : (
            <ol className="runs">
              {runs.map((r, i) => (
                <RunRow key={r.n} run={r} open={isOpen(r, i)} onToggle={() => setOpened((o) => ({ ...o, [r.n]: !isOpen(r, i) }))} onShowStep={onShowStep} />
              ))}
            </ol>
          ))}
      </ScrollArea>

      <footer className="runpanel__foot">
        <span className="muted small">{running ? "Running…" : runs[0] ? `Last run ${clock(runs[0].startedAt)}${runs[0].ms != null ? ` · ${fmtMs(runs[0].ms)}` : ""}` : "Sample data only"}</span>
        <Button variant="secondary" size="sm" icon={<Icon icon={PlayIcon} />} loading={running} onClick={onStart}>
          {running ? "Running" : "Start test run"}
        </Button>
      </footer>
    </div>
  );
}
